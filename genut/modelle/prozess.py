"""Gemeinsame Prozesslogik der CLI-Adapter: Claude Code (`claude_code.py`) und die Abo-Programme (`cli_programm.py`).

Herausgezogen aus `claude_code.py` (009-Nachtrag CLI, T030), Verhalten und Texte unverändert:
Der Prozess läuft in eigener Prozessgruppe, `communicate` mit 1 s Takt; bei Abbruch oder Zeitgrenze endet der ganze
Prozessbaum (die Programme starten selbst Kindprozesse; unter Windows läuft eine npm-Installation über `x.cmd` →
cmd.exe → node). Prompt und Schema gehen nie als Argument, sondern über stdin oder Dateien.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path

from ..prozess import CREATE_NEW_PROCESS_GROUP, ohne_fenster
from . import lauf
from .base import ModellFehler
from .lauf import Abgebrochen
from ..sprache import tx

BEENDEN_FRIST = 3  # Sekunden zwischen SIGTERM und SIGKILL


def zeile_passt(cmd: list[str]) -> bool:
    """Passt die Kommandozeile sicher unter die Grenzen des Systems? (sonst Errno 7 „Argument list too long“)
    Linux: 128 KiB je Argument, rund 2 MB für alle zusammen. Windows: 32767 Zeichen für die ganze Zeile,
    bei einer .cmd/.bat (npm-Installation, läuft über cmd.exe) nur 8191."""
    if os.name == "nt":
        programm = (shutil.which(cmd[0]) or cmd[0]).lower()
        grenze = 8000 if programm.endswith((".cmd", ".bat")) else 32000
        return len(subprocess.list2cmdline(cmd)) < grenze
    laengen = [len(a.encode("utf-8")) + 1 for a in cmd]
    return max(laengen) < 120_000 and sum(laengen) < 1_000_000


def befehl_finden(befehl: str, extra: Iterable[str | Path] = ()) -> str | None:
    """Sucht `befehl` im Suchpfad (dann gilt der Name selbst), sonst in den bekannten Orten `extra` (z. B.
    `~/.local/bin`, `%APPDATA%\\npm`; `~` und Umgebungsvariablen werden aufgelöst). Gibt den Befehl bzw. den
    vollen Pfad zurück, sonst `None`. Dieselbe Suche für „bereit“, Erkennung und Aufruf, damit sie nie auseinanderlaufen."""
    if shutil.which(befehl):
        return befehl
    namen = [befehl + ".exe", befehl + ".cmd", befehl] if os.name == "nt" else [befehl]
    for ort in extra:
        if isinstance(ort, Path):
            ordner = ort
        else:
            aufgeloest = os.path.expandvars(os.path.expanduser(ort))
            if "%" in aufgeloest or "$" in aufgeloest:   # Variable gibt es auf diesem System nicht (z. B. %APPDATA%)
                continue
            ordner = Path(aufgeloest)
        for name in namen:
            kandidat = ordner / name
            if kandidat.is_file():
                return str(kandidat)
    return None


def beenden(proc: subprocess.Popen) -> None:
    """Beendet den ganzen Prozessbaum und wartet auf das Ende."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           **ohne_fenster())
        else:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=BEENDEN_FRIST)
            except subprocess.TimeoutExpired:
                pass
            # Auch Kindprozesse, die SIGTERM überlebt haben (die Gruppe besteht, solange ein Mitglied lebt)
            os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    for strom in (proc.stdin, proc.stdout, proc.stderr):
        try:
            if strom:
                strom.close()
        except OSError:
            pass


def ausfuehren(cmd: list[str], eingabe: str, cwd: Path | str | None, env: dict[str, str] | None,
               zeitlimit: float, lebenszeichen: str, programm: str,
               fehlt_text: str | None = None) -> tuple[str, str, int]:
    """Startet das Programm, schickt `eingabe` über stdin (danach ist stdin zu: fragt das Programm zurück, bekommt es
    EOF statt zu hängen) und wartet im 1-s-Takt: prüft dabei Abbruch und Zeitgrenze und meldet `lebenszeichen`,
    solange der Prozess lebt. Gibt (stdout, stderr, Exit-Code) zurück.

    Fehler: `ModellFehler(art="programm_fehlt")`, wenn es das Programm nicht gibt (`fehlt_text` ersetzt den
    Standardtext), `ModellFehler(art="zeit")` nach `zeitlimit` Sekunden, `Abgebrochen` bei Abbruch."""
    aktuell = lauf.aktuell()
    aktuell.pruefen()
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", cwd=cwd, env=env,
                                start_new_session=os.name != "nt", **ohne_fenster(CREATE_NEW_PROCESS_GROUP))
    except FileNotFoundError as e:
        raise ModellFehler(fehlt_text or tx("{programm} nicht gefunden ({cmd})", programm=programm, cmd=cmd[0]), art="programm_fehlt") from e
    start = time.monotonic()
    rest: str | None = eingabe
    try:
        while True:
            try:
                stdout, stderr = proc.communicate(rest, timeout=1)
                break
            except subprocess.TimeoutExpired:
                # Erneut aufrufen verliert nichts; der Rest der Eingabe wird weitergeschrieben.
                rest = None
            aktuell.pruefen()
            if time.monotonic() - start >= zeitlimit:
                beenden(proc)
                raise ModellFehler(tx("{programm} hat nach {zeitlimit} s nicht geantwortet",
                                      programm=programm, zeitlimit=f"{zeitlimit:g}"), art="zeit")
            aktuell.lebenszeichen(lebenszeichen)
    except Abgebrochen:
        beenden(proc)
        raise
    except ModellFehler:
        raise
    except BaseException:
        beenden(proc)
        raise
    return stdout or "", stderr or "", proc.returncode
