"""Sprache eines Projekts (Feature 017, T014): Anlegen, Umstellen, Teilen, Importieren."""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from genut import server, sprache
from genut.projekt import Projekt
from genut.schema import Einstellungen

NUR = {"X-Genut": "1"}


@pytest.fixture
def k(projekte):
    return TestClient(server.app, base_url="http://127.0.0.1", headers=NUR)


def _app_sprache(monkeypatch, code):
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", True)
    monkeypatch.setenv("GENUT_SPRACHE", code)


def test_unbekannte_sprache_wird_deutsch():
    assert Einstellungen().sprache == "de"
    assert Einstellungen(sprache="en").sprache == "en"
    for wert in ("fr", "", None, 3):
        assert Einstellungen(sprache=wert).sprache == "de"


def test_neues_projekt_nimmt_die_sprache_der_app(k, monkeypatch):
    assert k.post("/api/projekte", json={"name": "Bio"}).json()["sprache"] == "de"
    _app_sprache(monkeypatch, "en")
    neu = k.post("/api/projekte", json={"name": "Bio", "einstellungen": {"quiz_pro_thema": 4}}).json()
    assert neu["sprache"] == neu["einstellungen"]["sprache"] == "en" and neu["einstellungen"]["quiz_pro_thema"] == 4
    assert k.post("/api/projekte", json={"name": "Bio", "sprache": "de"}).json()["sprache"] == "de"
    assert k.post("/api/projekte", json={"name": "Bio", "sprache": "fr"}).status_code == 422


def test_neues_dokument_uebernimmt_die_wahl(k):
    slug = k.post("/api/projekte", json={"name": "Bio", "sprache": "en"}).json()["slug"]
    p = Projekt.laden(slug)
    assert not p.hat_inhalt() and p.inhalt().projekt.sprache == "en"


def test_umstellen_schreibt_beide_und_laesst_neu_bauen(k, projekt_mit_inhalt):
    p = projekt_mit_inhalt
    p.vorlagen_stand_pfad.write_text("x", encoding="utf-8")
    r = k.patch(f"/api/projekte/{p.slug}", json={"sprache": "en"})
    assert r.status_code == 200 and r.json()["sprache"] == "en"
    assert p.inhalt().projekt.sprache == p.meta().einstellungen.sprache == "en"
    assert not p.vorlagen_stand_pfad.exists()
    # Andere Einstellungen und der Name lassen sie stehen; dieselbe Sprache baut nicht neu
    p.vorlagen_stand_pfad.write_text("x", encoding="utf-8")
    k.patch(f"/api/projekte/{p.slug}", json={"einstellungen": {"quiz_pro_thema": 3}, "sprache": "en"})
    k.patch(f"/api/projekte/{p.slug}", json={"einstellungen": {"quiz_pro_thema": 2}})
    assert p.meta().einstellungen.sprache == "en" and p.meta().einstellungen.quiz_pro_thema == 2
    assert p.vorlagen_stand_pfad.exists()
    k.patch(f"/api/projekte/{p.slug}", json={"name": "Neu"})
    assert p.inhalt().projekt.sprache == "en" and p.inhalt().projekt.titel == "Neu"


def test_umstellen_vor_dem_ersten_erzeugen(k):
    slug = k.post("/api/projekte", json={"name": "Bio"}).json()["slug"]
    k.patch(f"/api/projekte/{slug}", json={"sprache": "en"})
    p = Projekt.laden(slug)
    assert not p.hat_inhalt() and p.inhalt().projekt.sprache == "en"


def test_waehrend_eines_vorgangs_nicht(k, projekt_mit_inhalt, monkeypatch):
    monkeypatch.setattr(server.JOBS, "laufend", lambda _slug: True)
    pfad = f"/api/projekte/{projekt_mit_inhalt.slug}"
    assert k.patch(pfad, json={"sprache": "en"}).status_code == 409
    assert k.patch(pfad, json={"sprache": "de"}).status_code == 200   # ändert nichts
    assert projekt_mit_inhalt.inhalt().projekt.sprache == "de"
