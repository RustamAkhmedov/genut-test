"""Routen /api/fenster/… (013 T009, contracts/api.md) und das Verhalten ohne das Modul (FR-034)."""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config, funktionen, hinweise
from genut.funktionen.fenster import routen, start
from genut.funktionen.fenster.browser import BrowserFund
from genut.server import JOBS, app

WURZEL = Path(__file__).resolve().parents[3]
KOPF = {"X-Genut": "1"}


@pytest.fixture
def zustand(monkeypatch):
    z = start.Zustand()
    monkeypatch.setattr(start, "zustand", z)
    return z


@pytest.fixture
def c(zustand, projekte):
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_instanz_beim_terminal_start(c):                                                 # T011
    r = c.get("/api/fenster/instanz").json()
    assert r == {"app": "genut", "kennung": start.kennung(), "modus": "serve"}
    assert len(r["kennung"]) == 16 and str(config.WURZEL) not in str(r)


def test_kennung_haengt_am_ordner(monkeypatch, tmp_path):
    hier = start.kennung()
    monkeypatch.setattr(config, "WURZEL", tmp_path)
    assert start.kennung() != hier


def test_instanz_503_waehrend_des_endes(c, zustand):
    zustand.modus = "fenster"
    zustand.ende.set()
    assert c.get("/api/fenster/instanz").status_code == 503


@pytest.mark.parametrize("pfad", ["puls", "beenden"])
def test_schutz(c, zustand, pfad):
    zustand.modus = "fenster"
    assert c.post(f"/api/fenster/{pfad}").status_code == 403
    assert c.post(f"/api/fenster/{pfad}", headers={**KOPF, "Origin": "http://boese.example"}).status_code == 403
    assert not zustand.ende.is_set()


def test_puls_setzt_die_zeit(c, zustand):
    zustand.letzter_puls = 0.0
    assert c.post("/api/fenster/puls", headers=KOPF).json() == {"ok": True}
    assert zustand.letzter_puls > 0


CHROME = BrowserFund("chrome", Path("/x"), "ort")


@pytest.mark.parametrize("modus, fund, leiste", [
    ("tab", None, True), ("tab", CHROME, False), ("fenster", CHROME, False), ("serve", None, False),
])
def test_leiste(c, zustand, modus, fund, leiste):
    zustand.modus, zustand.browser = modus, fund
    assert c.get("/api/fenster/zustand").json() == {
        "modus": modus, "browser": "chrome" if fund else None, "leiste": leiste,
        "download": "https://www.google.com/chrome/"}


def test_leiste_nicht_mehr_zeigen(c, zustand):
    zustand.modus = "tab"
    assert c.get("/api/hinweise").json()["weitere"]["leiste:browser"]["bestaetigt"] is False
    r = c.post("/api/hinweise/bestaetigen", json={"kennung": "leiste:browser", "version": 1}, headers=KOPF)
    assert r.status_code == 200 and hinweise.bestaetigt("leiste:browser")
    assert c.get("/api/fenster/zustand").json()["leiste"] is False


def test_beenden_im_fenster_gibt_nur_das_signal(c, zustand, monkeypatch):
    monkeypatch.setattr(routen, "_exit", lambda code: pytest.fail("darf nicht hart beenden"))
    zustand.modus = "fenster"
    r = c.post("/api/fenster/beenden", headers=KOPF)
    assert r.status_code == 202 and r.json() == {"ok": True} and zustand.ende.is_set()


def test_beenden_beim_terminal_start(c, monkeypatch, tmp_path):
    folge, fertig = [], threading.Event()
    pid = tmp_path / "server.pid"
    pid.write_text(f"{os.getpid()} 8765\n", encoding="utf-8")
    monkeypatch.setenv("GENUT_PID_DATEI", str(pid))
    monkeypatch.setattr(JOBS, "alle_abbrechen", lambda s: folge.append(("abbrechen", s)))
    monkeypatch.setattr(routen, "_exit", lambda code: (folge.append(("exit", code)), fertig.set()))
    assert c.post("/api/fenster/beenden", headers=KOPF).status_code == 202
    assert fertig.wait(5) and folge == [("abbrechen", 5), ("exit", 0)] and not pid.exists()


def test_modul_immer_an_und_mit_oberflaeche():
    assert "fenster" in funktionen.aktive({"funktionen": {"fenster": False}})
    assert (WURZEL / "ui" / "funktionen" / "fenster.js").is_file()   # sonst meldet die Oberfläche einen Fehler


# Eigener Prozess: nur dort wird der echte Server ohne das Modul gebaut
OHNE = '''
import sys
from genut import funktionen
funktionen.__path__ = [sys.argv[1]]

from fastapi.testclient import TestClient
from genut.__main__ import main
from genut.server import app

c = TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Genut": "1"})
assert c.get("/ui/").status_code == 200 and c.get("/symbol.svg").status_code == 200
for pfad in ("instanz", "zustand"):
    assert c.get(f"/api/fenster/{pfad}").status_code == 404
assert "fenster" not in c.get("/api/ki").json()["module"]
assert "leiste:browser" not in c.get("/api/hinweise").json()["weitere"]
import types
gestartet = []
sys.modules["uvicorn"] = types.SimpleNamespace(run=lambda *a, **k: gestartet.append(k["port"]))
main(["serve"])
assert gestartet == [8799]
try:
    main(["fenster"])
except SystemExit as e:
    assert e.code == 2, e.code
else:
    raise AssertionError("`genut fenster` ist noch bekannt")
assert not [n for n in sys.modules if n.startswith("genut.funktionen.fenster")]
print("OHNE-MODUL-OK")
'''


def test_ohne_modul_fenster(tmp_path):                                                   # T011, FR-034
    ohne = tmp_path / "ohne"
    ohne.mkdir()
    for n in funktionen.vorhanden():
        if n != "fenster":
            (ohne / n).symlink_to(Path(funktionen.__path__[0]) / n, target_is_directory=True)
    cfg = tmp_path / "config.toml"
    cfg.write_text("[server]\nport = 8799\n[funktionen]\nki_einrichtung = false\n", encoding="utf-8")
    env = {**os.environ, "GENUT_CONFIG": str(cfg), "GENUT_PROJEKTE": str(tmp_path / "projekte"),
           "GENUT_PID_DATEI": str(tmp_path / "server.pid")}
    p = subprocess.run([sys.executable, "-c", OHNE, str(ohne)], cwd=WURZEL, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert p.returncode == 0 and "OHNE-MODUL-OK" in p.stdout, p.stdout + p.stderr
