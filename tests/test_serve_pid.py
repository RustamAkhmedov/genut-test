"""PID-Datei von `python -m genut serve` (011 T003, research R4)."""
from __future__ import annotations

import atexit
import os
import sys
import types

import pytest

import genut.__main__ as hauptprogramm
from genut import config, installation


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[server]\nhost = "127.0.0.1"\nport = 8799\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    pid = tmp_path / "w" / "server.pid"
    monkeypatch.setenv("GENUT_PID_DATEI", str(pid))
    config.laden.cache_clear()
    beim_ende = []
    monkeypatch.setattr(atexit, "register", lambda fn, *a, **k: beim_ende.append(fn) or fn)
    yield pid, beim_ende
    config.laden.cache_clear()


def test_pfad_standard(monkeypatch):
    monkeypatch.delenv("GENUT_PID_DATEI", raising=False)
    assert installation.pid_datei() == config.WURZEL / ".werkzeuge" / "server.pid"


def test_serve_schreibt_und_loescht_pid_datei(umgebung, monkeypatch):
    pid, beim_ende = umgebung
    gesehen = {}

    def run(app, host, port, **kw):
        gesehen["inhalt"] = pid.read_text(encoding="utf-8")
        gesehen["port"] = port

    monkeypatch.setitem(sys.modules, "uvicorn", types.SimpleNamespace(run=run))
    hauptprogramm._serve(None)
    assert gesehen["inhalt"] == f"{os.getpid()} 8799\n" and gesehen["port"] == 8799
    assert pid.exists() and beim_ende
    for fn in beim_ende:
        fn()
    assert not pid.exists()


def test_fremde_pid_wird_nicht_geloescht(umgebung):
    pid, _ = umgebung
    pid.parent.mkdir(parents=True)
    pid.write_text("1 8765\n", encoding="utf-8")
    installation.pid_datei_loeschen()
    assert pid.read_text(encoding="utf-8") == "1 8765\n"


def test_loeschen_ohne_datei_ohne_fehler(umgebung):
    pid, _ = umgebung
    installation.pid_datei_loeschen()
    assert not pid.exists()


def test_nicht_lokaler_host_schreibt_keine_datei(umgebung, tmp_path, monkeypatch):
    pid, _ = umgebung
    (tmp_path / "config.toml").write_text('[server]\nhost = "0.0.0.0"\nport = 8799\n', encoding="utf-8")
    config.laden.cache_clear()
    monkeypatch.setitem(sys.modules, "uvicorn", types.SimpleNamespace(run=lambda *a, **k: None))
    with pytest.raises(SystemExit):
        hauptprogramm._serve(None)
    assert not pid.exists()


def test_lesen(umgebung):
    pid, _ = umgebung
    assert installation.pid_datei_lesen() is None
    installation.pid_datei_schreiben(8799)
    assert installation.pid_datei_lesen() == (os.getpid(), 8799)
    pid.write_text("kaputt\n", encoding="utf-8")
    assert installation.pid_datei_lesen() is None


def test_kaputte_konfiguration_bricht_erst_im_befehl_ab(umgebung, tmp_path, capsys):
    """`python -m genut fenster` muss auch dann starten, um den Fehler als Systemmeldung zu zeigen (013, US1.7)."""
    (tmp_path / "config.toml").write_text("[server\nport = ", encoding="utf-8")
    config.laden.cache_clear()
    config._stand.update(letzter=None, letzter_pfad=None)
    with pytest.raises(SystemExit) as e:
        hauptprogramm.main(["--help"])
    assert e.value.code == 0 and "serve" in capsys.readouterr().out
    with pytest.raises(config.tomllib.TOMLDecodeError):
        hauptprogramm.main(["serve"])
