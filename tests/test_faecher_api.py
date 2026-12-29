"""Routen `/api/faecher/*` (Feature 014, contracts/api.md)."""
import json

import pytest
from fastapi.testclient import TestClient

from genut import faecher, faecherwahl
from genut.projekt import Projekt
from genut.server import app

BASIS = "http://127.0.0.1:8765"


@pytest.fixture
def client(projekte):
    projekte.mkdir(parents=True)
    return TestClient(app, base_url=BASIS, headers={"X-Genut": "1"})


def felder(client) -> dict:
    return {f["key"]: f for f in client.get("/api/faecher").json()}


def test_kurzname_wie_der_name_wird_uebersetzt(client, monkeypatch):
    """„Physics (Physik)“ stand in der englischen Fachliste (Bot-Runde 5); echte Kürzel bleiben."""
    monkeypatch.setenv("GENUT_SPRACHE", "en")
    f = felder(client)
    assert (f["physik"]["name"], f["physik"]["kurz"]) == ("Physics", "Physics") and f["chemie"]["kurz"] == "Chemistry"
    assert f["mathe"]["kurz"] == "AM"


def test_liste_ohne_wahl(client):
    liste = client.get("/api/faecher").json()
    assert [f["name"] for f in liste] == [
        "Chemie", "Data Science und Artificial Intelligence", "Datenbanken und Informationssysteme", "Deutsch", "Englisch",
        "Geographie", "Mathematik", "Netzwerksysteme und Cybersecurity", "Physik", "Programmieren und Software Engineering",
        "Systemplanung und Projektentwicklung", "Web- und Mobile Computing", "Allgemein"]
    assert liste[6] == {"key": "mathe", "name": "Mathematik", "kurz": "AM", "profil": "mathe_nw",
                        "profil_name": "Mathematik & Naturwissenschaften", "bereich": "naturtechnik",
                        "bereich_name": "Naturwissenschaft und Technik", "aktiv": True, "eigen": False, "projekte": 0}


def test_liste_zeigt_abgewaehlte_nur_mit_projekten(client):
    slug = client.post("/api/projekte", json={"name": "Säuren", "fach": "chemie"}).json()["slug"]
    client.put("/api/faecher/auswahl", json={"aktiv": ["mathe"]})
    eigen = client.post("/api/faecher/eigene", json={"name": "Ton"}).json()["key"]
    client.put("/api/faecher/auswahl", json={"aktiv": ["mathe"]})
    f = felder(client)
    assert list(f) == ["chemie", "mathe", eigen, "sonstiges"]
    assert not f["chemie"]["aktiv"] and f["chemie"]["projekte"] == 1
    assert not f[eigen]["aktiv"] and f[eigen]["eigen"] and f["sonstiges"]["aktiv"]
    # Projekt in einem abgewählten Fach: weiter in beiden Listen, lesbar und änderbar
    assert [p["slug"] for p in client.get("/api/projekte").json()] == [slug]
    [a] = client.get("/api/projektliste?modus=fach").json()["abschnitte"]
    assert a["titel"] == "Chemie"
    assert client.patch(f"/api/projekte/{slug}", json={"name": "Basen"}).json()["fach"] == "chemie"


def test_projekt_mit_unbekanntem_fach_zaehlt_bei_allgemein(client):
    Projekt.anlegen("Import", fach="eigen-zzzz")
    assert felder(client)["sonstiges"]["projekte"] == 1
    assert client.get("/api/projekte/import").json()["fach"] == "eigen-zzzz"


def test_katalog(client):
    k = client.get("/api/faecher/katalog").json()
    assert k["schulformen"][0]["key"] == "htl" and k["schulformen"][-1] == {"key": "andere", "name": "Andere Schule",
                                                                            "fachrichtungen": []}
    assert {"key": "informatik", "name": "Informatik"} in k["schulformen"][0]["fachrichtungen"]
    assert k["bereiche"][0] == {"key": "sprachen", "name": "Sprachen"}
    assert {f["key"] for f in k["faecher"]} == set(faecher.FAECHER) and "hinweis" not in k["faecher"][0]
    assert "pos" in k["vorauswahl"]["htl/informatik"] and "hak" in k["vorauswahl"]
    assert {p["key"] for p in k["profile"]} == set(faecher.PROFILE) and all(p["beschreibung"] for p in k["profile"])
    assert k["fehler"] == []


def test_auswahl_lesen_setzen_spaeter_zuruecksetzen(client):
    leer = client.get("/api/faecher/auswahl").json()
    assert leer == {"gesehen": False, "schulform": None, "fachrichtung": None, "aktiv": list(faecherwahl.STANDARD),
                    "eigene": [], "standard": list(faecherwahl.STANDARD), "meldung": ""}
    assert client.post("/api/faecher/auswahl/spaeter").json() == {**leer, "gesehen": True}
    r = client.put("/api/faecher/auswahl", json={"schulform": "htl", "fachrichtung": "bau", "aktiv": ["mathe", "sonstiges"]})
    assert r.status_code == 200
    assert r.json() == {**leer, "gesehen": True, "schulform": "htl", "fachrichtung": "bau", "aktiv": ["mathe"]}
    assert client.get("/api/faecher/auswahl").json() == r.json()
    assert client.post("/api/faecher/auswahl/zuruecksetzen").json() == {**leer, "gesehen": True}


@pytest.mark.parametrize("body, text", [
    ({"schulform": "zauberschule", "aktiv": []}, "zauberschule"),
    ({"schulform": "hak", "fachrichtung": "bau", "aktiv": []}, "bau"), ({"aktiv": ["alchemie"]}, "alchemie"),
])
def test_auswahl_mit_unbekannten_werten(client, body, text):
    r = client.put("/api/faecher/auswahl", json=body)
    assert r.status_code == 400 and text in r.json()["detail"]
    assert not client.get("/api/faecher/auswahl").json()["gesehen"]


def test_eigenes_fach_ganzer_ablauf(client):
    r = client.post("/api/faecher/eigene", json={"name": "Signale und Systeme", "kurz": "", "profil": "mathe_nw"})
    assert r.status_code == 201
    fach = r.json()
    assert fach == {"key": fach["key"], "name": "Signale und Systeme", "kurz": "SuS", "profil": "mathe_nw"}
    assert client.get("/api/faecher/auswahl").json()["eigene"] == [fach] and felder(client)[fach["key"]]["aktiv"]
    p = client.post("/api/projekte", json={"name": "Fourier", "fach": fach["key"]})
    assert p.status_code == 200 and p.json()["fach"] == fach["key"]
    # Ändern gilt sofort für die Projekte
    assert client.patch(f"/api/faecher/eigene/{fach['key']}", json={"name": "Signale"}).json()["name"] == "Signale"
    assert client.get("/api/projektliste?modus=fach").json()["abschnitte"][0]["titel"] == "Signale"
    # mit Projekt: nur ausblenden
    r = client.delete(f"/api/faecher/eigene/{fach['key']}")
    assert r.status_code == 409 and r.json()["projekte"] == 1 and "1 Projekt" in r.json()["detail"]
    client.delete("/api/projekte/fourier")
    r = client.delete(f"/api/faecher/eigene/{fach['key']}")
    assert r.status_code == 204 and r.content == b""
    assert fach["key"] not in felder(client)
    assert client.post("/api/projekte", json={"name": "X", "fach": fach["key"]}).status_code == 400


@pytest.mark.parametrize("body, text", [
    ({"name": " "}, "Namen"), ({"name": "x" * 61}, "60"), ({"name": "MATHEMATIK"}, "gibt es schon"),
    ({"name": "Neu", "profil": "zaubern"}, "zaubern"), ({"name": "Neu", "kurz": "neunzeich"}, "8"),
])
def test_eigenes_fach_ungueltig(client, body, text):
    r = client.post("/api/faecher/eigene", json=body)
    assert r.status_code == 400 and text in r.json()["detail"]
    assert client.get("/api/faecher/auswahl").json()["eigene"] == []


def test_eigenes_fach_unbekannt_404(client):
    for key in ("mathe", "eigen-zzzz"):
        assert client.patch(f"/api/faecher/eigene/{key}", json={"name": "Neu"}).status_code == 404
        assert client.delete(f"/api/faecher/eigene/{key}").status_code == 404


def test_projekt_neu_ohne_ruecksicht_auf_aktiv(client):
    client.put("/api/faecher/auswahl", json={"aktiv": []})
    assert client.post("/api/projekte", json={"name": "A", "fach": "chemie"}).status_code == 200
    for fach in ("alchemie", "eigen-zzzz", "A B", ""):
        r = client.post("/api/projekte", json={"name": "B", "fach": fach})
        assert r.status_code == 400 and "Unbekanntes Fach" in r.json()["detail"]


def test_kaputte_datei_standard_und_meldung(client, projekte):
    (projekte / "faecher.json").write_text("{kaputt", encoding="utf-8")
    a = client.get("/api/faecher/auswahl").json()
    assert a["aktiv"] == a["standard"] and "nicht lesbar" in a["meldung"] and str(projekte) not in a["meldung"]
    assert (projekte / "faecher.json").read_text(encoding="utf-8") == "{kaputt"
    a = client.put("/api/faecher/auswahl", json={"aktiv": ["mathe"]}).json()
    assert a["meldung"] == "" and (projekte / "faecher.json.kaputt").read_text(encoding="utf-8") == "{kaputt"
    assert json.loads((projekte / "faecher.json").read_text(encoding="utf-8"))["aktiv"] == ["mathe"]


@pytest.mark.parametrize("methode, pfad, body", [
    ("PUT", "auswahl", {"aktiv": []}), ("POST", "auswahl/spaeter", None), ("POST", "auswahl/zuruecksetzen", None),
    ("POST", "eigene", {"name": "Neu"}), ("PATCH", "eigene/eigen-aaaa", {"name": "Neu"}), ("DELETE", "eigene/eigen-aaaa", None),
])
def test_schreibschutz(client, projekte, methode, pfad, body):
    fremd = TestClient(app, base_url=BASIS)
    assert fremd.request(methode, f"/api/faecher/{pfad}", json=body).status_code == 403
    assert client.request(methode, f"/api/faecher/{pfad}", json=body, headers={"Origin": "https://boese.example"}).status_code == 403
    assert not (projekte / "faecher.json").exists()
