"""Hinweis auf neue Versionen (Feature 015 T018, research R7/R8). Nie echtes Netz: `httpx.get` ist ersetzt."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from genut import config, einstellungen, funktionen, hinweise, installation
from genut.funktionen.aktualisierung import DATENSCHUTZ, pruefen
from genut.server import app

WURZEL = Path(__file__).resolve().parents[3]
SEITE = config.STANDARD["aktualisierung"]["seite"]


class GitHub:
    """Antwortet statt der Release-API und zählt mit."""

    def __init__(self):
        self.antwort = {"tag_name": "genut-v0.5.0", "draft": False, "prerelease": False}
        self.status, self.fehler, self.anfragen = 200, None, []

    def get(self, adresse, **kw):
        self.anfragen.append((adresse, kw))
        if self.fehler:
            raise self.fehler
        return httpx.Response(self.status, json=self.antwort, request=httpx.Request("GET", adresse))


@pytest.fixture
def github(monkeypatch, tmp_path):
    g = GitHub()
    cfg = tmp_path / "config.toml"
    cfg.write_text("[server]\nport = 8765\n", encoding="utf-8")   # alte Datei ohne [aktualisierung]
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    monkeypatch.setenv("GENUT_PROJEKTE", str(tmp_path / "projekte"))
    monkeypatch.delenv("GENUT_RELEASE_QUELLE")
    monkeypatch.setattr(pruefen.httpx, "get", g.get)
    monkeypatch.setattr(pruefen, "_gescheitert", None)
    monkeypatch.setattr(installation, "genut_version", lambda: "0.4.9")
    config.laden.cache_clear()
    g.cfg, g.zustand = cfg, tmp_path / "projekte" / "zustand.json"
    yield g
    config.laden.cache_clear()


@pytest.fixture
def c(github):
    return TestClient(app, base_url="http://127.0.0.1:8765")


def fragen(c):
    r = c.get("/api/aktualisierung")
    assert r.status_code == 200
    return r.json()


def test_neue_version(c, github):
    assert fragen(c) == {"neu": True, "version": "0.5.0", "url": SEITE}
    [(adresse, kw)] = github.anfragen
    assert adresse == "https://api.github.com/repos/RustamAkhmedov/genut-test/releases/latest"
    assert kw["timeout"] == 5 and set(kw["headers"]) == {"Accept", "User-Agent"} and kw["headers"]["User-Agent"] == "genut"
    gemerkt = json.loads(github.zustand.read_text())["aktualisierung"]
    assert gemerkt["neueste"] == "0.5.0" and datetime.fromisoformat(gemerkt["geprueft"])


def test_download_seite_in_der_sprache_der_app(c, monkeypatch):
    monkeypatch.setenv("GENUT_SPRACHE", "en")
    config.laden.cache_clear()
    assert fragen(c)["url"] == SEITE.replace("/download.html", "/en/download.html")


@pytest.mark.parametrize("neueste, installiert, neuer", [
    ("0.5.0", "0.5.0", False), ("0.4.0", "0.5.0", False), ("0.10.0", "0.9.9", True), ("1.0.0", "0.99.99", True),
    ("0.5.0-rc1", "0.4.0", False), (None, "0.4.0", False), ("0.5.0", "unbekannt", False), ("0.5", "0.4.0", False),
])
def test_vergleich_wie_der_installer(neueste, installiert, neuer):
    assert pruefen.ist_neuer(neueste, installiert) is neuer


@pytest.mark.parametrize("antwort", [
    {"tag_name": "genut-v0.5.0", "prerelease": True}, {"tag_name": "genut-v0.5.0", "draft": True},
    {"tag_name": "genut-v0.5.0-beta"}, {"tag_name": "v9.9.9"}, {}, [], "Unsinn",
])
def test_vorabversion_und_unsinn_melden_nichts(c, github, antwort):
    github.antwort = antwort
    assert fragen(c) == {"neu": False}


def test_hoechstens_einmal_am_tag(c, github, monkeypatch):
    start = datetime(2027, 2, 1, 9, 0)
    for stunden, anfragen in ((0, 1), (1, 1), (23, 1), (25, 2), (26, 2), (-48, 3)):   # zuletzt: Uhr zurückgestellt
        monkeypatch.setattr(pruefen, "_jetzt", lambda h=stunden: start + timedelta(hours=h))
        assert fragen(c)["neu"] is True and len(github.anfragen) == anfragen, stunden


@pytest.mark.parametrize("fehler, status", [(httpx.ConnectError("kein Netz"), 200), (httpx.ReadTimeout("lahm"), 200), (None, 403), (None, 500)])
def test_fehler_still_und_nicht_sofort_nochmal(c, github, monkeypatch, fehler, status):
    github.fehler, github.status = fehler, status
    assert fragen(c) == fragen(c) == {"neu": False}
    assert len(github.anfragen) == 1 and not github.zustand.exists()
    github.fehler, github.status = None, 200
    monkeypatch.setattr(pruefen, "_gescheitert", pruefen._gescheitert - pruefen.NACH_FEHLER_S)
    assert fragen(c)["neu"] is True


def test_spaeter_gilt_nur_fuer_diese_version(c, github):
    fragen(c)
    assert c.post("/api/aktualisierung/spaeter", json={"version": "0.5.0"}).status_code == 403   # fremde Seite
    kopf = {"X-Genut": "1"}
    assert c.post("/api/aktualisierung/spaeter", json={"version": "<b>"}, headers=kopf).status_code == 422
    assert c.post("/api/aktualisierung/spaeter", json={"version": "0.5.0"}, headers=kopf).status_code == 200
    assert fragen(c) == {"neu": False}
    z = json.loads(github.zustand.read_text())
    z["aktualisierung"]["neueste"] = "0.6.0"
    github.zustand.write_text(json.dumps(z))
    assert fragen(c)["version"] == "0.6.0"


def test_zustand_ueberlebt_hinweise_und_tour(github):
    hinweise.modul_zustand_setzen("aktualisierung", weggeklickt="0.5.0")
    hinweise.tour_gesehen()
    hinweise.bestaetigen("start", hinweise.START.version)
    assert hinweise.modul_zustand("aktualisierung") == {"weggeklickt": "0.5.0"}
    assert hinweise.tour_erledigt() and hinweise.bestaetigt("start")


def test_schalter_aus(c, github):
    assert "aktualisierung" in c.get("/api/ki").json()["module"]
    einstellungen.aendern({"aktualisierung.pruefen": False})
    assert c.get("/api/aktualisierung").status_code == 404 and not github.anfragen
    assert "aktualisierung" not in c.get("/api/ki").json()["module"]


def test_datenschutz_hinweis_nennt_die_pruefung(c):
    assert DATENSCHUTZ in c.get("/api/hinweise").json()["start"]["absaetze"][0]["text"]
    assert DATENSCHUTZ not in hinweise.START.absaetze[0][1]


def test_vorlage_schaltet_die_pruefung_ein():
    assert "[aktualisierung]\npruefen = true" in (WURZEL / "versionen" / "genut.toml").read_text(encoding="utf-8")


# Eigener Prozess: nur dort wird der echte Server ohne das Modul gebaut
OHNE = '''
import sys
from genut import funktionen
funktionen.__path__ = [sys.argv[1]]

from fastapi.testclient import TestClient
from genut import einstellungen
from genut.server import app

c = TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Genut": "1"})
assert c.get("/ui/").status_code == 200
assert c.get("/api/aktualisierung").status_code == 404
assert "aktualisierung" not in c.get("/api/ki").json()["module"]
assert "aktualisierung.pruefen" not in {e.id for e in einstellungen.sichtbar()}
assert "GitHub" not in c.get("/api/hinweise").json()["start"]["absaetze"][0]["text"]
assert not [n for n in sys.modules if n.startswith("genut.funktionen.aktualisierung")]
print("OHNE-MODUL-OK")
'''


def test_ohne_modul(tmp_path):
    ohne = tmp_path / "ohne"
    ohne.mkdir()
    for n in funktionen.vorhanden():
        if n != "aktualisierung":
            (ohne / n).symlink_to(Path(funktionen.__path__[0]) / n, target_is_directory=True)
    cfg = tmp_path / "config.toml"
    cfg.write_text("[funktionen]\nki_einrichtung = false\n", encoding="utf-8")
    env = {**os.environ, "GENUT_CONFIG": str(cfg), "GENUT_PROJEKTE": str(tmp_path / "projekte")}
    p = subprocess.run([sys.executable, "-c", OHNE, str(ohne)], cwd=WURZEL, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert p.returncode == 0 and "OHNE-MODUL-OK" in p.stdout, p.stdout + p.stderr
