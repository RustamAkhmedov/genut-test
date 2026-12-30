"""Knopf „genUt deinstallieren“: Skript losgelöst starten, Bericht benennen, Server beenden (011, research R5/R6).

Ablauf in der Route: `bericht = bericht_pfad()`, `starten(projekte, zip_pfad, bericht)`, `beenden_spaeter()`.
Das Skript läuft ohne Fenster und ohne Terminal, wartet, bis der Server (`--warte-auf <pid>`) weg ist, und löscht
dann den genut-Ordner. Das Arbeitsverzeichnis liegt nie im genut-Ordner (Windows könnte ihn sonst nicht löschen).

Stirbt das Skript sofort wieder, gibt es einen `StartFehler` und genUt bleibt offen. Seine Ausgabe steht in
`<Temp>/genut-deinstallieren-*.log`.

Testhaken: `_popen`, `_exit`, `_jetzt`, `_pid_loeschen`, `_windows`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from ... import config, funktionen, installation, sprache
from ...prozess import CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW, ohne_fenster
from . import sicherung
from ...sprache import tx

CREATE_BREAKAWAY_FROM_JOB = 0x01000000   # als Zahl: `subprocess` kennt den Namen nur unter Windows

PROJEKTE_WERTE = ("behalten", "loeschen")
PROBE_S = 1.5   # so lange muss das Skript mindestens laufen: Es wartet ja noch auf das Ende des Servers


class StartFehler(Exception):
    """Das Deinstallationsskript ließ sich nicht starten (Klartext für den Dialog, genUt bleibt)."""


_popen: Callable[..., subprocess.Popen] = subprocess.Popen
_exit: Callable[[int], None] = os._exit
_jetzt: Callable[[], datetime] = datetime.now
_pid_loeschen: Callable[[], None] = installation.pid_datei_loeschen


def _windows() -> bool:
    return os.name == "nt"


def _temp_ordner() -> Path:
    return Path(os.environ.get("TEMP") or tempfile.gettempdir())


def _fehler(grund: str) -> StartFehler:
    return StartFehler(tx("Die Deinstallation konnte nicht gestartet werden: {grund}. genUt bleibt installiert. Du "
                          "kannst das Deinstallationsskript im genUt-Ordner selbst starten.", grund=grund))


def _protokoll():
    """Datei für die Ausgabe des Skripts (außerhalb des genut-Ordners); ohne Schreibrecht verworfen."""
    try:
        return tempfile.NamedTemporaryFile(prefix="genut-deinstallieren-", suffix=".log", dir=_temp_ordner(), delete=False)
    except OSError:
        return open(os.devnull, "wb")


def _laeuft(prozess: subprocess.Popen) -> None:
    """`StartFehler`, wenn das Skript gleich wieder endet; sonst ginge genUt zu, und nichts würde entfernt."""
    try:
        code = prozess.wait(timeout=PROBE_S)
    except subprocess.TimeoutExpired:
        return
    raise _fehler(tx("das Skript hat sich sofort wieder beendet (Code {code})", code=code))


def _schalter_unix(projekte: str, zip_pfad: str | None, bericht: str, pid: int) -> list[str]:
    zip_teil = ["--zip-vorhanden", str(zip_pfad)] if zip_pfad is not None else ["--kein-zip"]
    return ["--ja", "--projekte", projekte, "--warte-auf", str(pid), "--bericht", str(bericht), *zip_teil]


def _schalter_windows(projekte: str, zip_pfad: str | None, bericht: str, pid: int) -> list[str]:
    zip_teil = ["-ZipVorhanden", str(zip_pfad)] if zip_pfad is not None else ["-KeinZip"]
    return ["-Ja", "-Projekte", projekte, "-WarteAuf", str(pid), "-Bericht", str(bericht), *zip_teil, "-OhnePause"]


def _umgebung() -> dict[str, str]:
    """Skript und Sicherung melden sich in der Sprache der App (017); ihre Kennwörter auf stdout bleiben deutsch."""
    return {**os.environ, "GENUT_SPRACHE": sprache.aktuell()}


def _starten_unix(wurzel: Path, schalter: list[str]) -> None:
    skript = wurzel / "deinstallieren.sh"
    if not skript.is_file():
        raise _fehler(tx("deinstallieren.sh fehlt im genUt-Ordner ({wurzel})", wurzel=wurzel))
    try:
        with _protokoll() as aus:
            prozess = _popen(["bash", str(skript), *schalter], cwd=str(Path.home()), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=aus, stderr=subprocess.STDOUT, env=_umgebung(),
                             **ohne_fenster())
    except FileNotFoundError:
        raise _fehler(tx("das Programm bash wurde nicht gefunden")) from None
    except OSError as e:
        raise _fehler(tx("bash ließ sich nicht starten ({grund})", grund=e.strerror or type(e).__name__)) from None
    _laeuft(prozess)


def _starten_windows(wurzel: Path, schalter: list[str]) -> None:
    temp = _temp_ordner()
    ordner = None
    try:
        # neuer Ordner mit Zufallsnamen
        ordner = Path(tempfile.mkdtemp(prefix="genut-deinstallieren-", dir=temp))
        kopie = ordner / "deinstallieren.ps1"
        shutil.copy2(wurzel / "deinstallieren.ps1", kopie)
    except OSError as e:
        if ordner:
            shutil.rmtree(ordner, ignore_errors=True)
        raise _fehler(tx("deinstallieren.ps1 ließ sich nicht in den Temp-Ordner kopieren ({grund})",
                         grund=e.strerror or type(e).__name__)) from None
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
           "-File", str(kopie), "-Wurzel", str(wurzel), *schalter]
    # Nie DETACHED_PROCESS: PowerShell bekommt damit gar keine Konsole und endet, ohne das Skript auszuführen
    # (Rustams Windows-Probe, 2026-12-23). CREATE_NO_WINDOW gibt ihm eine unsichtbare; es überlebt genUt auch so.
    flags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB
    try:
        with _protokoll() as aus:
            kw = dict(cwd=str(temp), close_fds=True, stdin=subprocess.DEVNULL, stdout=aus, stderr=subprocess.STDOUT,
                      env=_umgebung())
            try:
                prozess = _popen(cmd, creationflags=flags, **kw)
            except OSError:  # auch PermissionError: der Job verbietet das Ausbrechen → ohne BREAKAWAY nochmal
                try:
                    prozess = _popen(cmd, creationflags=flags & ~CREATE_BREAKAWAY_FROM_JOB, **kw)
                except FileNotFoundError:
                    raise _fehler(tx("das Programm powershell.exe wurde nicht gefunden")) from None
                except OSError as e:
                    raise _fehler(tx("PowerShell ließ sich nicht starten ({grund})", grund=e.strerror or type(e).__name__)) from None
        _laeuft(prozess)
    except StartFehler:
        shutil.rmtree(ordner, ignore_errors=True)
        raise


def starten(projekte: str, zip_pfad: str | None, bericht: str, pid: int | None = None) -> None:
    """Startet das Deinstallationsskript losgelöst; es wartet auf `pid` (Standard: dieser Server)."""
    if projekte not in PROJEKTE_WERTE:
        raise ValueError(f"projekte muss behalten oder loeschen sein, nicht {projekte!r}")
    pid = os.getpid() if pid is None else int(pid)
    wurzel = Path(config.WURZEL)
    if _windows():
        _starten_windows(wurzel, _schalter_windows(projekte, zip_pfad, bericht, pid))
    else:
        _starten_unix(wurzel, _schalter_unix(projekte, zip_pfad, bericht, pid))


def bericht_pfad(jetzt: datetime | None = None) -> Path:
    """`<Schreibtisch>/genut-entfernt-JJJJ-MM-TT.txt`; belegt → `…-HHMMSS.txt`; belegt → `… (2).txt` … (nicht angelegt)."""
    jetzt = jetzt or _jetzt()
    ordner = Path(sicherung.schreibtisch())
    kandidat = ordner / f"genut-entfernt-{jetzt:%Y-%m-%d}.txt"
    if not os.path.lexists(kandidat):
        return kandidat
    stamm = f"genut-entfernt-{jetzt:%Y-%m-%d-%H%M%S}"
    kandidat = ordner / f"{stamm}.txt"
    n = 2
    while os.path.lexists(kandidat):
        kandidat = ordner / f"{stamm} ({n}).txt"
        n += 1
    return kandidat


def _beenden() -> None:
    try:
        funktionen.beenden_alle()   # ein laufender Lernraum hielte Dateien im genUt-Ordner offen
        _pid_loeschen()
    except BaseException:  # noqa: BLE001  nichts darf das Beenden verhindern
        pass
    _exit(0)


def beenden_spaeter(sekunden: float = 1.0) -> threading.Timer:
    """Beendet den Server nach `sekunden` (PID-Datei vorher löschen); die Antwort an den Browser ist dann draußen."""
    timer = threading.Timer(sekunden, _beenden)
    timer.daemon = True
    timer.start()
    return timer
