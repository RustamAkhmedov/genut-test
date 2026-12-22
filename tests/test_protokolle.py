"""Alte Projekt-Protokolle aufräumen (Feature 013, US6, research R15)."""
import os
import sys
import time

import pytest
from fastapi.testclient import TestClient

from genut import protokolle

TAG = 86400


def _datei(pfad, alter_tage, text="x"):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(text, encoding="utf-8")
    t = time.time() - alter_tage * TAG
    os.utime(pfad, (t, t))
    return pfad


def test_alt_weg_jung_bleibt(tmp_path):
    alt = _datei(tmp_path / "chemie" / "logs" / "a.json", 31)
    alt2 = _datei(tmp_path / "chemie" / "logs" / "vorgaenge" / "20261101-generieren.txt", 40)
    jung = _datei(tmp_path / "chemie" / "logs" / "b.json", 29)
    andere = _datei(tmp_path / "chemie" / "transkripte" / "001.md", 400)
    projekt = _datei(tmp_path / "chemie" / "projekt.json", 400)
    mathe = _datei(tmp_path / "mathe" / "logs" / "c.json", 100)
    lose = _datei(tmp_path / "logs" / "d.json", 1000)   # kein Projekt, sondern ein Ordner mit dem Namen „logs“
    assert protokolle.aufraeumen(tmp_path) == (3, 2)
    assert not alt.exists() and not alt2.exists() and not mathe.exists()
    assert jung.exists() and andere.exists() and projekt.exists() and lose.exists()
    assert alt2.parent.is_dir()


def test_grenze_und_jetzt(tmp_path):
    d = _datei(tmp_path / "p" / "logs" / "a.json", 0)
    t = d.stat().st_mtime
    assert protokolle.aufraeumen(tmp_path, jetzt=t + 30 * TAG) == (0, 0)
    assert protokolle.aufraeumen(tmp_path, jetzt=t + 30 * TAG + 1) == (1, 1)


@pytest.mark.skipif(os.name == "nt", reason="Symlinks brauchen unter Windows Rechte")
def test_symlinks_werden_nie_verfolgt(tmp_path):
    projekte = tmp_path / "projekte"
    aussen = _datei(tmp_path / "aussen" / "wichtig.txt", 400)
    logs = projekte / "p" / "logs"
    logs.mkdir(parents=True)
    (logs / "datei.txt").symlink_to(aussen)
    (logs / "ordner").symlink_to(aussen.parent, target_is_directory=True)
    (projekte / "q").mkdir()
    (projekte / "q" / "logs").symlink_to(aussen.parent, target_is_directory=True)
    assert protokolle.aufraeumen(projekte) == (0, 0)
    assert aussen.exists() and (logs / "datei.txt").is_symlink()


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="braucht Dateirechte")
def test_fehler_stoert_die_anderen_nicht(tmp_path, caplog):
    gesperrt = _datei(tmp_path / "a" / "logs" / "x" / "alt.txt", 50)
    alt = _datei(tmp_path / "b" / "logs" / "alt.txt", 50)
    gesperrt.parent.chmod(0o500)
    try:
        assert protokolle.aufraeumen(tmp_path) == (1, 1)
    finally:
        gesperrt.parent.chmod(0o700)
    assert gesperrt.exists() and not alt.exists() and "alt.txt" in caplog.text


def test_fehlender_projektordner(tmp_path):
    assert protokolle.aufraeumen(tmp_path / "gibtsnicht") == (0, 0)


def _warten(bedingung, frist=5.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return bedingung()


def test_server_start_raeumt_auf(projekte, monkeypatch):
    from genut.server import app

    monkeypatch.delenv(protokolle.ABSCHALTEN)
    alt = _datei(projekte / "p" / "logs" / "alt.json", 31)
    jung = _datei(projekte / "p" / "logs" / "jung.json", 1)
    with TestClient(app):
        assert _warten(lambda: not alt.exists())
    assert jung.exists()


def test_server_start_in_tests_abgeschaltet(projekte):
    """Schutz für Rustams echte Projekte: ohne ausdrückliches Einschalten löscht kein Test etwas."""
    from genut.server import app

    alt = _datei(projekte / "p" / "logs" / "alt.json", 31)
    with TestClient(app) as c:
        assert c.get("/api/jobs").status_code == 200
        time.sleep(0.2)
    assert alt.exists()


def test_kaputter_projektordner_stoppt_den_start_nicht(tmp_path, monkeypatch):
    from genut.server import app

    monkeypatch.delenv(protokolle.ABSCHALTEN)
    datei = tmp_path / "projekte"
    datei.write_text("keine Ordner", encoding="utf-8")
    monkeypatch.setenv("GENUT_PROJEKTE", str(datei))
    with TestClient(app) as c:
        assert c.get("/symbol.svg").status_code == 200


def test_unerwarteter_fehler_beim_start_wird_gefangen(monkeypatch, caplog):
    monkeypatch.delenv(protokolle.ABSCHALTEN)
    monkeypatch.setattr(protokolle, "aufraeumen", lambda *a, **k: 1 / 0)
    protokolle.beim_start().join(5)
    assert "Aufräumen" in caplog.text
