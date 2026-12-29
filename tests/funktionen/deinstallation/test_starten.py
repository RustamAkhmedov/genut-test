"""Deinstallationsskript losgelöst starten, Bericht benennen, Server beenden (011 T018, research R5/R6).

Nie die echte Wurzel: `config.WURZEL` zeigt immer auf tmp_path. `_popen`/`_exit` sind Attrappen, außer im einen
Ende-zu-Ende-Test unter Linux, der eine Wegwerf-Installation (Fixture aus test_deinstallieren_sh.py) wirklich
entfernt.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest

from genut import config
from genut.funktionen.deinstallation import sicherung, starten
from tests.test_deinstallieren_sh import baum, installation  # noqa: F401  (Fixture)

JETZT = datetime(2026, 12, 19, 14, 5, 9)
BREAKAWAY = 0x01000000
ALLE_FLAGS = 0x08000000 | 0x00000200 | BREAKAWAY   # ohne DETACHED_PROCESS (0x8): damit läuft PowerShell nicht los


class Laeuft:
    """Prozess, der nach der Probezeit noch läuft."""

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("x", timeout)


class Beendet:
    def wait(self, timeout=None):
        return 1


class Aufrufe:
    """Gefälschtes Popen: merkt sich Befehl und Schlüsselwörter, wirft auf Wunsch der Reihe nach Fehler."""

    def __init__(self, *fehler):
        self.liste: list[tuple[list, dict]] = []
        self.fehler = list(fehler)

    def __call__(self, cmd, **kw):
        self.liste.append((list(cmd), kw))
        if self.fehler:
            f = self.fehler.pop(0)
            if f is not None:
                raise f
        return Laeuft()


@pytest.fixture
def wurzel(tmp_path, monkeypatch):
    monkeypatch.setattr(starten, "_temp_ordner", lambda: Path(os.environ.get("TEMP") or tmp_path))
    w = tmp_path / "genut"
    w.mkdir()
    (w / "deinstallieren.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    (w / "deinstallieren.ps1").write_text("# ps1\n", encoding="utf-8")
    monkeypatch.setattr(config, "WURZEL", w)
    monkeypatch.setattr(starten, "_jetzt", lambda: JETZT)
    return w


@pytest.fixture
def linux(wurzel, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(starten, "_windows", lambda: False)
    aufrufe = Aufrufe()
    monkeypatch.setattr(starten, "_popen", aufrufe)
    return aufrufe, home


@pytest.fixture
def windows(wurzel, tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("TEMP", str(temp))
    monkeypatch.setattr(starten, "_windows", lambda: True)
    aufrufe = Aufrufe()
    monkeypatch.setattr(starten, "_popen", aufrufe)
    return aufrufe, temp


# ---------------------------------------------------------------- Linux/macOS


@pytest.mark.parametrize("projekte", ["behalten", "loeschen"])
def test_linux_mit_zip(linux, wurzel, projekte):
    aufrufe, home = linux
    starten.starten(projekte, "/x/genut-Projekte.zip", "/d/bericht.txt", pid=4711)
    (cmd, kw), = aufrufe.liste
    assert cmd == ["bash", str(wurzel / "deinstallieren.sh"), "--ja", "--projekte", projekte, "--warte-auf", "4711",
                   "--bericht", "/d/bericht.txt", "--zip-vorhanden", "/x/genut-Projekte.zip"]
    assert Path(kw["cwd"]) == home
    assert kw["start_new_session"] is True
    assert kw["stdin"] == subprocess.DEVNULL and kw["stderr"] == subprocess.STDOUT
    assert Path(kw["stdout"].name).suffix == ".log"
    assert kw["env"] == {**os.environ, "GENUT_SPRACHE": "de"}


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_skript_endet_sofort(request, monkeypatch, system):
    """Genau so blieb genUt unter Windows still installiert: Das Skript war weg, bevor es etwas tat."""
    request.getfixturevalue(system)
    monkeypatch.setattr(starten, "_popen", lambda *a, **k: Beendet())
    with pytest.raises(starten.StartFehler, match="sofort wieder beendet"):
        starten.starten("behalten", None, "/d/b.txt", pid=1)


@pytest.mark.parametrize("projekte", ["behalten", "loeschen"])
def test_linux_ohne_zip(linux, wurzel, projekte):
    aufrufe, _ = linux
    starten.starten(projekte, None, "/d/bericht.txt", pid=12)
    (cmd, _kw), = aufrufe.liste
    assert cmd[0] == "bash"
    assert cmd[-1] == "--kein-zip" and "--zip-vorhanden" not in cmd
    assert cmd[cmd.index("--projekte") + 1] == projekte


def test_pid_standard_ist_eigene(linux):
    aufrufe, _ = linux
    starten.starten("behalten", None, "/d/b.txt")
    cmd = aufrufe.liste[0][0]
    assert cmd[cmd.index("--warte-auf") + 1] == str(os.getpid())


@pytest.mark.parametrize("wert", ["löschen", "", "alles", None])
def test_ungueltige_projekte(linux, wert):
    aufrufe, _ = linux
    with pytest.raises(ValueError):
        starten.starten(wert, None, "/d/b.txt", pid=1)
    assert aufrufe.liste == []


@pytest.mark.parametrize("fehler", [FileNotFoundError(2, "No such file", "bash"), OSError(8, "Exec format error"),
                                    PermissionError(13, "Permission denied")])
def test_linux_popen_fehler(linux, monkeypatch, fehler):
    monkeypatch.setattr(starten, "_popen", Aufrufe(fehler))
    with pytest.raises(starten.StartFehler) as e:
        starten.starten("behalten", None, "/d/b.txt", pid=1)
    text = str(e.value)
    assert "Deinstallation" in text and "Traceback" not in text


def test_linux_skript_fehlt(linux, wurzel):
    aufrufe, _ = linux
    (wurzel / "deinstallieren.sh").unlink()
    with pytest.raises(starten.StartFehler, match="deinstallieren.sh"):
        starten.starten("behalten", None, "/d/b.txt", pid=1)
    assert aufrufe.liste == []


# ---------------------------------------------------------------- Windows


def test_windows_befehl(windows, wurzel):
    aufrufe, temp = windows
    starten.starten("loeschen", r"C:\D\genut-Projekte.zip", r"C:\D\bericht.txt", pid=99)
    (cmd, kw), = aufrufe.liste
    kopien = list(temp.glob("genut-deinstallieren-*.ps1"))
    assert len(kopien) == 1
    kopie = kopien[0]
    assert kopie.name == "genut-deinstallieren-20261219-140509.ps1"
    assert kopie.read_text(encoding="utf-8") == "# ps1\n"
    assert cmd[:8] == ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                       "-File", str(kopie)]
    rest = cmd[8:]
    assert rest[rest.index("-Wurzel") + 1] == str(wurzel)
    assert rest[rest.index("-Projekte") + 1] == "loeschen"
    assert rest[rest.index("-WarteAuf") + 1] == "99"
    assert rest[rest.index("-Bericht") + 1] == r"C:\D\bericht.txt"
    assert rest[rest.index("-ZipVorhanden") + 1] == r"C:\D\genut-Projekte.zip"
    assert "-Ja" in rest and "-OhnePause" in rest and "-KeinZip" not in rest
    assert kw["creationflags"] == ALLE_FLAGS
    assert Path(kw["cwd"]) == temp
    assert not Path(kw["cwd"]).resolve().is_relative_to(wurzel.resolve())
    assert kw["close_fds"] is True
    assert kw["stdin"] == subprocess.DEVNULL and kw["stderr"] == subprocess.STDOUT
    assert Path(kw["stdout"].name).suffix == ".log"


def test_windows_ohne_zip(windows):
    aufrufe, _ = windows
    starten.starten("behalten", None, r"C:\D\b.txt", pid=1)
    cmd = aufrufe.liste[0][0]
    assert "-KeinZip" in cmd and "-ZipVorhanden" not in cmd


@pytest.mark.parametrize("fehler", [PermissionError(5, "Zugriff verweigert"), OSError(87, "falscher Parameter")])
def test_windows_rueckfall_ohne_breakaway(windows, monkeypatch, fehler):
    aufrufe = Aufrufe(fehler, None)
    monkeypatch.setattr(starten, "_popen", aufrufe)
    starten.starten("behalten", None, r"C:\D\b.txt", pid=1)
    assert len(aufrufe.liste) == 2
    erst, zweit = aufrufe.liste[0][1]["creationflags"], aufrufe.liste[1][1]["creationflags"]
    assert erst == ALLE_FLAGS
    assert zweit == ALLE_FLAGS & ~BREAKAWAY
    assert aufrufe.liste[0][0] == aufrufe.liste[1][0]


def test_windows_beide_scheitern(windows, monkeypatch):
    monkeypatch.setattr(starten, "_popen", Aufrufe(PermissionError(5, "x"), FileNotFoundError(2, "powershell.exe")))
    with pytest.raises(starten.StartFehler) as e:
        starten.starten("behalten", None, r"C:\D\b.txt", pid=1)
    assert "Deinstallation" in str(e.value)


def test_windows_kopieren_scheitert(windows, wurzel):
    aufrufe, _ = windows
    (wurzel / "deinstallieren.ps1").unlink()
    with pytest.raises(starten.StartFehler):
        starten.starten("behalten", None, r"C:\D\b.txt", pid=1)
    assert aufrufe.liste == []


def test_windows_kopieren_scheitert_copy2(windows, monkeypatch):
    aufrufe, _ = windows

    def kaputt(*a, **k):
        raise PermissionError(13, "kein Schreibrecht")

    monkeypatch.setattr(shutil, "copy2", kaputt)
    with pytest.raises(starten.StartFehler):
        starten.starten("behalten", None, r"C:\D\b.txt", pid=1)
    assert aufrufe.liste == []


# ---------------------------------------------------------------- Berichtsname


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    d = tmp_path / "Desktop"
    d.mkdir()
    monkeypatch.setattr(sicherung, "schreibtisch", lambda: d)
    return d


def test_bericht_standard(desktop):
    p = starten.bericht_pfad(JETZT)
    assert p == desktop / "genut-entfernt-2026-12-19.txt"
    assert not os.path.lexists(p)


def test_bericht_belegt_mit_uhrzeit(desktop):
    (desktop / "genut-entfernt-2026-12-19.txt").write_text("alt", encoding="utf-8")
    p = starten.bericht_pfad(JETZT)
    assert p == desktop / "genut-entfernt-2026-12-19-140509.txt"
    assert not os.path.lexists(p)


def test_bericht_auch_uhrzeit_belegt(desktop):
    (desktop / "genut-entfernt-2026-12-19.txt").write_text("alt", encoding="utf-8")
    (desktop / "genut-entfernt-2026-12-19-140509.txt").symlink_to(desktop / "fehlt")  # toter Link zählt als belegt
    assert starten.bericht_pfad(JETZT) == desktop / "genut-entfernt-2026-12-19-140509 (2).txt"
    (desktop / "genut-entfernt-2026-12-19-140509 (2).txt").write_text("", encoding="utf-8")
    p = starten.bericht_pfad(JETZT)
    assert p == desktop / "genut-entfernt-2026-12-19-140509 (3).txt"
    assert not os.path.lexists(p)


def test_bericht_ohne_zeit_nimmt_jetzt(desktop, monkeypatch):
    monkeypatch.setattr(starten, "_jetzt", lambda: JETZT)
    assert starten.bericht_pfad() == desktop / "genut-entfernt-2026-12-19.txt"


# ---------------------------------------------------------------- Server beenden


def test_beenden_reihenfolge(monkeypatch):
    folge = []
    monkeypatch.setattr(starten, "_pid_loeschen", lambda: folge.append("pid"))
    monkeypatch.setattr(starten, "_exit", lambda code: folge.append(("exit", code)))
    timer = starten.beenden_spaeter(60)
    try:
        assert timer.daemon is True
        assert timer.interval == 60
        assert folge == []
        timer.function()
        assert folge == ["pid", ("exit", 0)]
    finally:
        timer.cancel()


def test_beenden_exit_trotz_fehler(monkeypatch):
    folge = []

    def kaputt():
        folge.append("pid")
        raise RuntimeError("kaputt")

    monkeypatch.setattr(starten, "_pid_loeschen", kaputt)
    monkeypatch.setattr(starten, "_exit", lambda code: folge.append(("exit", code)))
    timer = starten.beenden_spaeter(60)
    try:
        timer.function()
        assert folge == ["pid", ("exit", 0)]
    finally:
        timer.cancel()


def test_beenden_laeuft_wirklich_ab(monkeypatch):
    folge = []
    monkeypatch.setattr(starten, "_pid_loeschen", lambda: folge.append("pid"))
    monkeypatch.setattr(starten, "_exit", lambda code: folge.append(("exit", code)))
    timer = starten.beenden_spaeter(0.01)
    timer.join(5)
    assert folge == ["pid", ("exit", 0)]


@pytest.mark.parametrize("eigene", [True, False])
def test_pid_loeschen_echter_import(tmp_path, monkeypatch, eigene):
    datei = tmp_path / "w" / "server.pid"
    datei.parent.mkdir()
    pid = os.getpid() if eigene else os.getpid() + 100000
    datei.write_text(f"{pid} 8765\n", encoding="utf-8")
    monkeypatch.setenv("GENUT_PID_DATEI", str(datei))
    starten._pid_loeschen()
    assert datei.exists() is not eigene


# ---------------------------------------------------------------- Ende zu Ende (Linux/macOS)


@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="braucht bash (macOS/Linux)")
def test_ende_zu_ende_linux(installation, monkeypatch):  # noqa: F811
    inst = installation()
    projekte_vorher = baum(inst.projekte)
    for k, v in inst.env.items():
        monkeypatch.setenv(k, v)
    if "GENUT_PROJEKTE" not in inst.env:
        monkeypatch.delenv("GENUT_PROJEKTE", raising=False)
    monkeypatch.delenv("GENUT_PID_DATEI", raising=False)
    monkeypatch.setattr(config, "WURZEL", inst.wurzel)
    monkeypatch.setattr(starten, "_temp_ordner", lambda: inst.home)
    bericht = inst.home / "Desktop" / "genut-entfernt-test.txt"
    server = subprocess.Popen(["sleep", "3"])
    try:
        starten.starten("behalten", None, str(bericht), pid=server.pid)
        server.wait(timeout=10)  # abholen, sonst bleibt ein Zombie und das Skript wartet bis zur Frist
        ende = time.monotonic() + 30
        while time.monotonic() < ende:
            if (sorted(p.name for p in inst.wurzel.iterdir()) == ["LIESMICH.txt", "projekte"]
                    and bericht.is_file() and bericht.stat().st_size > 0):
                break
            time.sleep(0.2)
        assert sorted(p.name for p in inst.wurzel.iterdir()) == ["LIESMICH.txt", "projekte"]
        assert baum(inst.projekte) == projekte_vorher
        assert bericht.is_file() and bericht.stat().st_size > 0
    finally:
        if server.poll() is None:
            server.kill()
        server.wait(timeout=10)
