"""Schon gebaute Lernseiten nach einem Update und nach dem Umbenennen (Bot-Test Runde 2)."""
import pytest
from fastapi.testclient import TestClient

from genut import pipeline
from genut.pipeline import Pipeline, seite_auffrischen


@pytest.fixture
def client(projekte):
    from genut.server import app

    return TestClient(app)


@pytest.fixture
def gebaut(projekt_mit_inhalt):
    Pipeline(projekt_mit_inhalt).pruefen_bauen()
    return projekt_mit_inhalt


def _veralten(p):
    """Als hätte eine ältere Version gebaut: kein Stempel, alte Seite."""
    p.vorlagen_stand_pfad.unlink()
    p.ausgabe.write_text("alte Vorlage", encoding="utf-8")


@pytest.mark.parametrize("weg", ["seite", "download"])
def test_alte_seite_wird_beim_oeffnen_neu_gebaut(client, gebaut, weg):
    vorher = gebaut.meta().letzter_build
    _veralten(gebaut)
    r = client.get(f"/api/projekte/{gebaut.slug}/{weg}")
    assert r.status_code == 200 and "alte Vorlage" not in r.text and 'id="cardBank"' in r.text
    assert gebaut.meta().letzter_build == vorher   # sonst spränge „zuletzt gebaut“


def test_aktuelle_seite_bleibt(gebaut, monkeypatch):
    monkeypatch.setattr(pipeline, "rendern", lambda *a, **k: pytest.fail("unnötig gebaut"))
    seite_auffrischen(gebaut)


def test_scheitert_das_bauen_bleibt_die_alte_seite(client, gebaut, monkeypatch):
    def kaputt(*a, **k):
        gebaut.ausgabe.write_text("halb", encoding="utf-8")
        raise RuntimeError("Node fehlt")
    _veralten(gebaut)
    monkeypatch.setattr(pipeline, "rendern", kaputt)
    r = client.get(f"/api/projekte/{gebaut.slug}/seite")
    assert r.status_code == 200 and r.text == "alte Vorlage" and not gebaut.vorlagen_stand_pfad.exists()


def test_umbenennen_gilt_auch_fuer_seite_und_datei(client, gebaut):
    slug = gebaut.slug
    r = client.patch(f"/api/projekte/{slug}", json={"name": "Größen <b> & Zahlen"})
    assert r.status_code == 200 and r.json()["slug"] == slug and r.json()["dateiname"] == "groessen-b-zahlen.html"
    assert gebaut.inhalt().projekt.titel == "Größen <b> & Zahlen"
    for weg in ("seite", "download"):
        r = client.get(f"/api/projekte/{slug}/{weg}")
        assert "Größen &lt;b&gt; &amp; Zahlen" in r.text and "Größen <b>" not in r.text.split("<script")[0]
    assert 'filename="groessen-b-zahlen.html"' in r.headers["content-disposition"]


def test_umbenennen_waehrend_eines_vorgangs(client, gebaut, monkeypatch):
    from genut import server

    monkeypatch.setattr(server.JOBS, "laufend", lambda slug: True)
    alt = gebaut.meta().name
    assert client.patch(f"/api/projekte/{gebaut.slug}", json={"name": "Neu"}).status_code == 409
    assert gebaut.meta().name == alt
    assert client.patch(f"/api/projekte/{gebaut.slug}", json={"name": alt}).status_code == 200   # nichts geändert
