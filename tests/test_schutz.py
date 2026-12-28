"""Gemeinsamer Schreibschutz (genut/schutz.py), unabhängig von den entfernbaren Funktionsmodulen."""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from genut.schutz import schreibschutz

APP = FastAPI()


@APP.post("/schreiben", dependencies=[Depends(schreibschutz)])
def _schreiben():
    return {"ok": True}


def _post(kopf: dict):
    # Der TestClient meldet den Port aus `base_url` als gebundenen Port
    return TestClient(APP, base_url="http://127.0.0.1:80").post("/schreiben", headers=kopf)


GUT = {"X-Genut": "1", "Host": "127.0.0.1:80"}


@pytest.mark.parametrize("kopf", [
    GUT,
    {**GUT, "Origin": "http://127.0.0.1:80"},
    {**GUT, "Host": "localhost:80"},
    {**GUT, "Host": "localhost:80", "Origin": "http://localhost:80"},
])
def test_eigene_oberflaeche_darf(kopf):
    r = _post(kopf)
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.parametrize("kopf", [
    {"Host": "127.0.0.1:80"},
    {**GUT, "X-Genut": "0"},
    {**GUT, "Host": "evil.example:80"},
    {**GUT, "Host": "127.0.0.1:9999"},
    {**GUT, "Origin": "http://evil.example"},
], ids=["ohne-kopfzeile", "kopfzeile-0", "fremder-host", "falscher-port", "fremder-origin"])
def test_alles_andere_ist_403(kopf):
    assert _post(kopf).status_code == 403


# ---------------------------------------------------------------- Türsteher vor der ganzen App (2026-12-28)

EIGEN = "http://127.0.0.1:8765"
KOPF = {"X-Genut": "1"}
FREMD = {"Host": "boese.example:8765"}


@pytest.fixture
def genut_client(projekte):
    from genut.server import app

    return TestClient(app, base_url=EIGEN)


def _schreibrouten():
    from genut.server import app

    return [(m.upper(), pfad) for pfad, methoden in app.openapi()["paths"].items() for m in methoden
            if m in ("post", "put", "patch", "delete")]


def test_jede_schreibende_route_lehnt_fremde_ab(genut_client):
    """Gilt für alle Routen, auch für solche, die erst später dazukommen."""
    routen = _schreibrouten()
    assert len(routen) > 50
    for methode, pfad in routen:
        for kopf in ({}, {**KOPF, "Origin": "https://boese.example"}, {**KOPF, "Origin": "null"}, {**KOPF, **FREMD}):
            r = genut_client.request(methode, pfad, headers=kopf)
            assert r.status_code == 403 and "genUt-Oberfläche" in r.json()["detail"], (methode, pfad, kopf)


@pytest.mark.parametrize("pfad", ["/api/projekte", "/api/einstellungen", "/ui/", "/ui/app.js", "/", "/api/docs", "/gibtsnicht"])
def test_lesen_unter_fremdem_namen_geht_nicht(genut_client, pfad):
    # DNS-Rebinding: eine fremde Adresse zeigt plötzlich auf 127.0.0.1, der Browser hält alles für dieselbe Seite
    assert genut_client.get(pfad, headers=FREMD).status_code == 403


def test_fremde_seite_kann_nichts_hochladen(genut_client, projekte):
    p = genut_client.post("/api/projekte", json={"name": "Probe", "fach": "mathe"}, headers=KOPF).json()
    r = genut_client.post(f"/api/projekte/{p['slug']}/fotos", files={"dateien": ("a.txt", b"x", "text/plain")},
                          headers={"Origin": "https://boese.example"})
    assert r.status_code == 403
    assert genut_client.get(f"/api/projekte/{p['slug']}").json()["fotos"] == []


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "LOCALHOST:8765", "[::1]:8765"])
def test_eigene_adressen_gehen(genut_client, host):
    kopf = {"Host": host, "Origin": f"http://{host}", **KOPF}
    assert genut_client.get("/api/projekte", headers={"Host": host}).status_code == 200
    assert genut_client.post("/api/gruppen", json={"name": host}, headers=kopf).status_code < 300


@pytest.mark.parametrize("host", ["127.0.0.1:9999", "127.0.0.1", "127.0.0.1.boese.example:8765", "", "0.0.0.0:8765"])
def test_fast_richtige_adressen_gehen_nicht(genut_client, host):
    assert genut_client.get("/api/projekte", headers={"Host": host}).status_code == 403
