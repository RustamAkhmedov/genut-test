"""Beispielprojekt (Feature 017, US4): „Beispiel ansehen“ auf der leeren Startseite, ohne KI und ohne Netz."""
from __future__ import annotations

import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.testclient import TestClient

from genut import beispiel, server, sprache
from genut.projekt import Projekt
from genut.pruefer import elemente, pruefe
from genut.schema import Dokument


@pytest.fixture
def k(projekte):
    return TestClient(server.app)


def _roh(code):
    return json.loads((beispiel.ORDNER / code / "inhalt.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Inhalt

@pytest.mark.parametrize("code", ["de", "en"])
def test_schema_und_pruefer(code):
    doc = Dokument.model_validate(_roh(code))
    assert doc.projekt.sprache == code
    ergebnis = pruefe(doc, set(elemente(doc)), beispiel.ORDNER / code / "fotos")
    assert {p.status for p in ergebnis.values()} <= {"ok", "ungeprueft"}
    assert (beispiel.ORDNER / code / "transkript.md").read_text(encoding="utf-8").startswith("# ")


def _geruest(wert):
    """Aufbau ohne Texte: Schlüssel, IDs, Arten, Zahlen und Prüfungen."""
    fest = {"id", "typ", "art", "quelle", "foto", "thema_id", "ausdruck", "erwartet", "gleichungen", "tex", "fach"}
    if isinstance(wert, dict):
        return {k: v if k in fest else _geruest(v) for k, v in wert.items() if k != "sprache"}
    if isinstance(wert, list):
        return [_geruest(v) for v in wert]
    return "…" if isinstance(wert, str) else wert


def test_beide_fassungen_haben_dieselbe_gliederung():
    assert _geruest(_roh("de")) == _geruest(_roh("en"))


def test_englische_fassung_ist_englisch():
    roh = json.dumps(_roh("en"), ensure_ascii=False) + (beispiel.ORDNER / "en" / "transkript.md").read_text(encoding="utf-8")
    assert not [z for z in "äöüßÄÖÜ" if z in roh] and "{,}" not in roh and " und " not in roh


# ---------------------------------------------------------------- Route

def test_anlegen_ohne_ki(k, monkeypatch):
    monkeypatch.setattr(server, "waehlen", lambda *a, **kw: pytest.fail("keine KI"))
    r = k.post("/api/beispiel")
    assert r.status_code == 201
    d = r.json()
    assert d["name"] == "Integralrechnung" and d["hat_seite"] and d["sprache"] == "de"
    assert [f["status"] for f in d["fotos"]] == ["verarbeitet"]
    p = Projekt.laden(d["slug"])
    assert p.transkript("001.jpg") and (p.fotos / "001.jpg").is_file()
    seite = k.get(f"/api/projekte/{p.slug}/seite").text
    assert '<html lang="de"' in seite and "Hauptsatz" in seite and "Skizze aus dem Heft" in seite
    assert any(b.pruefung and b.pruefung.status == "ok" for b in p.inhalt().themen[0].bloecke)


def test_unter_10_sekunden(k):
    """SC-004, allein rund 1 s. Bis zu drei Versuche: Neben der übrigen Suite misst die Uhr auch deren Last."""
    zeiten = []
    while len(zeiten) < 3 and min(zeiten, default=99) >= 10:
        start = time.monotonic()
        slug = k.post("/api/beispiel").json()["slug"]
        zeiten.append(time.monotonic() - start)
        k.delete(f"/api/projekte/{slug}")
    assert min(zeiten) < 10, zeiten


def test_verhaelt_sich_wie_jedes_projekt(k):
    slug = k.post("/api/beispiel").json()["slug"]
    assert k.patch(f"/api/projekte/{slug}", json={"name": "Mein Heft"}).json()["name"] == "Mein Heft"
    assert k.get(f"/api/projekte/{slug}/download").status_code == 200
    assert k.delete(f"/api/projekte/{slug}").status_code == 200
    assert k.post("/api/beispiel").status_code == 201   # die Liste war wieder leer


def test_ist_als_beispiel_gekennzeichnet(k):
    """Bot-Runde 4: Es sah aus wie ein eigenes Projekt. Der Vermerk liegt neben `projekt.json`, damit ältere Versionen sie weiter lesen."""
    slug = k.post("/api/beispiel").json()["slug"]
    eigen = k.post("/api/projekte", json={"name": "Bio"}).json()["slug"]
    assert k.patch(f"/api/projekte/{slug}", json={"name": "Mein Heft"}).json()["beispiel"] is True
    assert k.get(f"/api/projekte/{eigen}").json()["beispiel"] is False
    liste = [p for a in k.get("/api/projektliste").json()["abschnitte"] for p in a["projekte"]]
    assert {p["slug"]: p["beispiel"] for p in liste} == {slug: True, eigen: False}
    assert "beispiel" not in json.loads((Projekt.laden(slug).ordner / "projekt.json").read_text(encoding="utf-8"))


def test_sprache_der_app(k, monkeypatch):
    monkeypatch.setenv("GENUT_SPRACHE", "en")
    d = k.post("/api/beispiel").json()
    assert d["name"] == "Integration" and d["sprache"] == d["einstellungen"]["sprache"] == "en"
    assert "Fundamental theorem" in k.get(f"/api/projekte/{d['slug']}/seite").text


def test_geht_auch_neben_eigenen_projekten(k):
    """Rustam, 2026-12-29: „So geht’s“ zeigt das Beispiel auch später. Ein zweites entsteht nie, auch nicht nach dem Umbenennen."""
    k.post("/api/projekte", json={"name": "Bio"})
    slug = k.post("/api/beispiel").json()["slug"]
    k.patch(f"/api/projekte/{slug}", json={"name": "Mein Heft"})
    assert k.post("/api/beispiel").json()["slug"] == slug and len(Projekt.alle()) == 2


def test_doppelklick_legt_nur_eines_an(k):
    with ThreadPoolExecutor(3) as pool:
        slugs = {r.json()["slug"] for r in pool.map(lambda _: k.post("/api/beispiel"), range(3))}
    assert len(slugs) == len(Projekt.alle()) == 1


def test_scheitert_das_bauen_bleibt_nichts_zurueck(k, monkeypatch, projekte):
    def kaputt(self, *a, **kw):
        raise RuntimeError("prerender.js fehlgeschlagen")
    monkeypatch.setattr(beispiel.Pipeline, "pruefen_bauen", kaputt)
    r = k.post("/api/beispiel")
    assert r.status_code == 500 and "Beispiel" in r.json()["detail"]
    assert Projekt.alle() == [] and not [d for d in projekte.iterdir() if d.is_dir()]


def test_ohne_dateien_eine_meldung(k, monkeypatch, tmp_path):
    shutil.copytree(beispiel.ORDNER, tmp_path / "b")
    (tmp_path / "b" / "de" / "inhalt.json").unlink()
    monkeypatch.setattr(beispiel, "ORDNER", tmp_path / "b")
    assert k.post("/api/beispiel").status_code == 500 and Projekt.alle() == []
