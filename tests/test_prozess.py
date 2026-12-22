"""Gemeinsame Prozesslogik der CLI-Adapter (Claude, ab 009-Nachtrag auch Codex/Grok/Vibe): `genut/modelle/prozess.py`."""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from genut.modelle import prozess
from genut.modelle.base import ModellFehler
from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf

NUR_POSIX = pytest.mark.skipif(os.name == "nt", reason="Prozessgruppen-Prüfung nur unter POSIX")

# Kleines Programm: schreibt seine eigene PID und die eines Kindprozesses in eine Datei und wartet dann.
SCHLAFEN = (
    "import subprocess, sys, time\n"
    "kind = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3600)'])\n"
    "open(sys.argv[1], 'a').write(f'{kind.pid}\\n')\n"
    "time.sleep(float(sys.argv[2]))\n"
)


def _py(code: str, *args: str) -> list[str]:
    return [sys.executable, "-c", code, *args]


def _ist_beendet(pid: int, frist: float = 3.0) -> bool:
    ende = time.monotonic() + frist
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() > ende:
            return False
        time.sleep(0.05)


def _pids(datei: Path) -> list[int]:
    return [int(z) for z in datei.read_text().split()] if datei.exists() else []


def test_prompt_geht_ueber_stdin_und_ausgabe_kommt_zurueck():
    stdout, stderr, code = prozess.ausfuehren(
        _py("import sys; sys.stdout.write(sys.stdin.read().upper()); sys.stderr.write('warnung')"),
        "grosser Prompt " + "ä" * 500_000, None, None, 30, "Test arbeitet", "Test")
    assert stdout.startswith("GROSSER PROMPT ") and stdout.endswith("Ä")
    assert stderr == "warnung" and code == 0


def test_exit_code_wird_zurueckgegeben_ohne_fehler():
    assert prozess.ausfuehren(_py("raise SystemExit(7)"), "", None, None, 30, "x", "Test")[2] == 7


def test_arbeitsordner_und_umgebung(tmp_path):
    env = {**os.environ, "GENUT_TEST_WERT": "42"}
    stdout, _, _ = prozess.ausfuehren(
        _py("import os; print(os.getcwd()); print(os.environ.get('GENUT_TEST_WERT'))"),
        "", tmp_path, env, 30, "x", "Test")
    zeilen = stdout.split()
    assert Path(zeilen[0]).resolve() == tmp_path.resolve() and zeilen[1] == "42"


def test_programm_fehlt(tmp_path):
    with pytest.raises(ModellFehler) as e:
        prozess.ausfuehren([str(tmp_path / "gibt-es-nicht")], "", None, None, 30, "x", "Codex")
    assert e.value.art == "programm_fehlt" and "Codex nicht gefunden" in str(e.value)


def test_programm_fehlt_eigener_text(tmp_path):
    with pytest.raises(ModellFehler, match=r"Claude-Code-CLI nicht gefunden \(claude\)") as e:
        prozess.ausfuehren([str(tmp_path / "gibt-es-nicht")], "", None, None, 30, "x", "Claude Code",
                           fehlt_text="Claude-Code-CLI nicht gefunden (claude)")
    assert e.value.art == "programm_fehlt"


def test_lebenszeichen_im_takt():
    zeichen = []
    with mit_lauf(Lauf(bei_lebenszeichen=zeichen.append)):
        prozess.ausfuehren(_py("import time; time.sleep(1.6)"), "", None, None, 30, "Codex arbeitet", "Codex")
    assert zeichen and set(zeichen) == {"Codex arbeitet"}


def test_zeitlimit_beendet_den_baum(tmp_path):
    pids = tmp_path / "pids.txt"
    start = time.monotonic()
    with pytest.raises(ModellFehler) as e:
        prozess.ausfuehren(_py(SCHLAFEN, str(pids), "60"), "", None, None, 1, "x", "Testprogramm")
    assert e.value.art == "zeit" and "Testprogramm hat nach 1 s nicht geantwortet" in str(e.value)
    assert time.monotonic() - start < 4.5
    if os.name != "nt":
        assert _pids(pids) and all(_ist_beendet(p) for p in _pids(pids))


@NUR_POSIX
def test_abbruch_beendet_den_baum_in_unter_5_sekunden(tmp_path):
    pids = tmp_path / "pids.txt"
    lf = Lauf()
    zeit = {}

    def abbrechen():
        ende = time.monotonic() + 10
        while not _pids(pids) and time.monotonic() < ende:
            time.sleep(0.02)
        time.sleep(0.3)
        zeit["abbruch"] = time.monotonic()
        lf.abbruch.set()

    t = threading.Thread(target=abbrechen)
    t.start()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        prozess.ausfuehren(_py(SCHLAFEN, str(pids), "60"), "", None, None, 900, "x", "Test")
    t.join()
    assert time.monotonic() - zeit["abbruch"] < 5
    assert all(_ist_beendet(p) for p in _pids(pids))


def test_abbruch_vor_dem_start_startet_nichts(tmp_path, monkeypatch):
    gestartet = []
    monkeypatch.setattr(prozess.subprocess, "Popen", lambda *a, **k: gestartet.append(a))
    lf = Lauf()
    lf.abbruch.set()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        prozess.ausfuehren(_py("pass"), "", None, None, 30, "x", "Test")
    assert gestartet == []


def test_prozessgruppe_unter_posix(monkeypatch):
    kwargs = {}
    echt = prozess.subprocess.Popen

    class Merker(echt):
        def __init__(self, cmd, *a, **k):
            kwargs.update(k)
            super().__init__(cmd, *a, **k)

    monkeypatch.setattr(prozess.subprocess, "Popen", Merker)
    prozess.ausfuehren(_py("pass"), "", None, None, 30, "x", "Test")
    assert kwargs["encoding"] == "utf-8" and kwargs["errors"] == "replace"
    if os.name != "nt":
        assert kwargs["start_new_session"] is True


def test_beenden_eines_schon_beendeten_prozesses():
    proc = prozess.subprocess.Popen(_py("pass"), stdin=prozess.subprocess.PIPE, stdout=prozess.subprocess.PIPE,
                                    stderr=prozess.subprocess.PIPE)
    proc.wait()
    prozess.beenden(proc)   # kein Fehler


def test_grenzen_der_kommandozeile(monkeypatch):
    monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
    kurz, lang = ["codex", "-p", "x" * 20_000], ["codex", "-p", "x" * 40_000]
    assert prozess.zeile_passt(kurz) and prozess.zeile_passt(lang)
    assert not prozess.zeile_passt(["codex", "x" * 130_000])                        # Linux: ein Argument > 128 KiB
    monkeypatch.setattr(prozess.os, "name", "nt")
    assert prozess.zeile_passt(kurz) and not prozess.zeile_passt(lang)              # Windows: 32767 Zeichen
    assert not prozess.zeile_passt(["C:\\npm\\codex.cmd", "-p", "x" * 9_000])       # .cmd läuft über cmd.exe: 8191


class TestBefehlFinden:
    def test_im_suchpfad(self, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: "/usr/bin/" + b)
        assert prozess.befehl_finden("codex") == "codex"

    def test_nicht_gefunden(self, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
        assert prozess.befehl_finden("codex") is None
        assert prozess.befehl_finden("codex", extra=[Path("/gibt/es/nicht")]) is None

    def test_extra_ordner(self, tmp_path, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
        ordner = tmp_path / "npm"
        ordner.mkdir()
        name = "grok.cmd" if os.name == "nt" else "grok"
        (ordner / name).write_text("", encoding="utf-8")
        assert prozess.befehl_finden("grok", extra=[tmp_path / "leer", ordner]) == str(ordner / name)

    def test_extra_ordner_mit_tilde_und_umgebungsvariable(self, tmp_path, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        monkeypatch.setenv("GENUT_NPM", str(tmp_path / "x"))
        for rel in ("a", "x"):
            (tmp_path / rel).mkdir()
        name = "vibe.exe" if os.name == "nt" else "vibe"
        (tmp_path / "a" / name).write_text("", encoding="utf-8")
        assert prozess.befehl_finden("vibe", extra=["~/a"]) == str(tmp_path / "a" / name)
        (tmp_path / "x" / name).write_text("", encoding="utf-8")
        assert prozess.befehl_finden("vibe", extra=["$GENUT_NPM"]) == str(tmp_path / "x" / name)

    def test_ordner_statt_datei_zaehlt_nicht(self, tmp_path, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
        (tmp_path / "codex").mkdir()
        assert prozess.befehl_finden("codex", extra=[tmp_path]) is None

    def test_unaufgeloeste_variable_wird_uebersprungen(self, monkeypatch):
        monkeypatch.setattr(prozess.shutil, "which", lambda b: None)
        monkeypatch.delenv("GENUT_GIBT_ES_NICHT", raising=False)
        assert prozess.befehl_finden("codex", extra=["%GENUT_GIBT_ES_NICHT%\\npm", "$GENUT_GIBT_ES_NICHT/bin"]) is None
