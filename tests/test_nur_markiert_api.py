"""POST /api/projekte/{slug}/nur_markiert und die berechneten Felder der Übersicht (Feature 012, T007)."""
import pytest
from fastapi.testclient import TestClient

from genut.pipeline import fotos_hinzufuegen
from genut.projekt import Projekt
from genut.server import JOBS, app
from tests.conftest import FIX
from tests.test_einlesen import pptx_bytes

MIT = "## Redox\n<mark>Wichtig</mark>\n## Säuren\nText\n"
OHNE = "## Basen\nNormal\n"


@pytest.fixture
def api(projekte):
    c = TestClient(app)
    p = Projekt.anlegen("Markiert API")
    bild = (FIX / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [("a.jpg", bild), ("b.jpg", bild), ("c.jpg", bild)])
    m = p.meta()
    p.transkript_speichern("001.jpg", MIT)
    p.transkript_speichern("002.jpg", OHNE)
    m.fotos[0].status = "kontrolliert"
    m.fotos[1].status = "transkribiert"          # 003.jpg bleibt „hochgeladen“
    p.meta_speichern(m)
    return c, p.slug, p


def setzen(c, slug, dateien, an=True):
    return c.post(f"/api/projekte/{slug}/nur_markiert", json={"dateien": dateien, "an": an})


def fotos(c, slug):
    return {f["datei"]: f for f in c.get(f"/api/projekte/{slug}").json()["fotos"]}


def test_erfolg_fuer_zwei_dateien_ohne_vorgang(api):
    c, slug, p = api
    r = setzen(c, slug, ["001.jpg", "002.jpg"])
    assert r.status_code == 200
    f = {x["datei"]: x for x in r.json()["fotos"]}
    assert f["001.jpg"]["nur_markiert"] is True and f["002.jpg"]["nur_markiert"] is True
    assert p.meta().fotos[0].nur_markiert and p.meta().fotos[1].nur_markiert
    assert not JOBS.laufend(slug) and not [j for j in JOBS.jobs.values() if j.slug == slug]   # SC-003: keine KI, kein Vorgang
    assert setzen(c, slug, ["001.jpg"], an=False).json()["fotos"][0]["nur_markiert"] is False
    assert p.meta().fotos[1].nur_markiert is True      # unverändert


@pytest.mark.parametrize("dateien,code,text", [
    (["001.jpg", "gibts.jpg"], 404, "Foto nicht gefunden: gibts.jpg"),
    ([], 400, "Keine Fotos angegeben"),
    (["003.jpg"], 400, "Noch nicht transkribiert: 003.jpg"),
])
def test_fehler_aendern_nichts(api, dateien, code, text):
    c, slug, p = api
    r = setzen(c, slug, dateien)
    assert r.status_code == code and r.json()["detail"] == text
    assert not any(f.nur_markiert for f in p.meta().fotos)


def test_dokument_und_verarbeitet(api):
    c, slug, p = api
    r = c.post(f"/api/projekte/{slug}/fotos", files=[("dateien", ("praes.pptx", pptx_bytes(), "application/octet-stream"))])
    assert r.status_code == 200
    dok = next(f.datei for f in p.meta().fotos if f.art == "dokument")
    r = setzen(c, slug, ["001.jpg", dok])
    assert r.status_code == 400 and r.json()["detail"] == f"Nur bei Fotos möglich: {dok}"
    m = p.meta()
    m.fotos[0].status = "verarbeitet"
    p.meta_speichern(m)
    r = setzen(c, slug, ["001.jpg"])
    assert r.status_code == 400 and r.json()["detail"] == "Schon verarbeitet: 001.jpg"
    assert not any(f.nur_markiert for f in p.meta().fotos)


def test_unbekanntes_projekt(api):
    c, *_ = api
    assert setzen(c, "gibt-es-nicht", ["001.jpg"]).status_code == 404


def test_laufender_vorgang_gibt_409(api, monkeypatch):
    c, slug, p = api
    monkeypatch.setattr(JOBS, "laufend", lambda s: "abc" if s == slug else None)
    r = setzen(c, slug, ["001.jpg"])
    assert r.status_code == 409 and r.json()["detail"] == "Auftrag läuft noch"
    assert not p.meta().fotos[0].nur_markiert


def test_uebersicht_felder_fuer_alle_zustaende(api):
    c, slug, p = api
    f = fotos(c, slug)
    assert (f["001.jpg"]["markiert"], f["001.jpg"]["markiert_wirksam"]) == (True, "ganz")      # Schalter aus
    assert (f["002.jpg"]["markiert"], f["002.jpg"]["markiert_wirksam"]) == (False, "ganz")     # nichts markiert
    assert (f["003.jpg"]["markiert"], f["003.jpg"]["markiert_wirksam"]) == (False, "ganz")     # nicht transkribiert
    setzen(c, slug, ["001.jpg"])
    assert fotos(c, slug)["001.jpg"]["markiert_wirksam"] == "nur_markiert"
    m = p.meta()
    m.fotos[0].ausgeschlossen = ["Redox"]
    p.meta_speichern(m)
    assert fotos(c, slug)["001.jpg"]["markiert_wirksam"] == "nichts"


def test_uebersicht_bei_dokument(api):
    c, slug, p = api
    c.post(f"/api/projekte/{slug}/fotos", files=[("dateien", ("praes.pptx", pptx_bytes(), "application/octet-stream"))])
    dok = next(f for f in fotos(c, slug).values() if f["art"] == "dokument")
    assert dok["markiert"] is False and dok["markiert_wirksam"] == "ganz"


def test_projektliste_ohne_die_felder_und_ohne_transkripte(api, monkeypatch):
    c, slug, p = api
    gelesen = []
    orig = Projekt.transkript
    monkeypatch.setattr(Projekt, "transkript", lambda self, d: gelesen.append(d) or orig(self, d))
    for url in ("/api/projekte", "/api/projektliste"):
        r = c.get(url)
        assert r.status_code == 200
    assert gelesen == []
    liste = c.get("/api/projekte").json()
    assert all("markiert" not in f and "markiert_wirksam" not in f for pr in liste for f in pr["fotos"])
    assert "markiert" in c.get(f"/api/projekte/{slug}").json()["fotos"][0]


def test_transkript_get_liefert_schalter_und_put_aendert_ihn_nicht(api):
    c, slug, p = api
    setzen(c, slug, ["001.jpg"])
    t = c.get(f"/api/projekte/{slug}/transkripte/001.jpg").json()
    assert t["nur_markiert"] is True
    assert [u["text"] for u in t["ueberschriften"]] == ["Redox", "Säuren"]
    r = c.put(f"/api/projekte/{slug}/transkripte/001.jpg", json={"md": "## <mark>Redox</mark>\nNeu", "kontrolliert": True})
    assert r.status_code == 200
    assert p.meta().fotos[0].nur_markiert is True
    assert [u["text"] for u in c.get(f"/api/projekte/{slug}/transkripte/001.jpg").json()["ueberschriften"]] == ["Redox"]
