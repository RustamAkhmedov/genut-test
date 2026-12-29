"""„Heute fällig“ über die Routen: Karten aller Projekte, Stand beim Projekt, Fremdes maskiert, 500 Karten unter 2 s."""
from __future__ import annotations

import json
import os
from datetime import date, timedelta

import pytest
from starlette.testclient import TestClient

from genut import server
from genut.funktionen.wiederholung import routen
from genut.projekt import Projekt
from genut.schema import Dokument, Karte, ProjektKopf, Thema

T0 = date(2026, 12, 30)


@pytest.fixture
def k(projekte):
    return TestClient(server.app)


@pytest.fixture
def uhr(monkeypatch):
    stand = {"tag": T0}
    monkeypatch.setattr(routen, "heute", lambda: stand["tag"])
    return stand


def _projekt(name: str, karten: list[tuple[str, str, str]] = (), vokabeln: list[dict] = ()) -> Projekt:
    p = Projekt.anlegen(name)
    p.inhalt_speichern(Dokument(
        projekt=ProjektKopf(titel=name),
        themen=[Thema.model_validate({"id": "t-1", "titel": "Thema", "quelle": "foto", "bloecke": [{"typ": "vokabel", "quelle": "foto", **v} for v in vokabeln]})],
        karten=[Karte(id=i, thema_id="t-1", quelle="foto", vorne_md=v, hinten_md=h) for i, v, h in karten]))
    return p


def _datei(p: Projekt) -> dict:
    return json.loads((p.ordner / "wiederholung.json").read_text(encoding="utf-8"))


def test_runde_ueber_zwei_projekte(k, uhr):
    a = _projekt("Mathe", [("k-1", "Was ist \\(x^2\\)?", "Eine **Parabel**"), ("k-2", "b", "c")])
    b = _projekt("Englisch", vokabeln=[{"id": "b-1", "wort": "tree", "uebersetzung": "Baum", "beispiel": "a *big* tree"}])
    assert k.get("/api/wiederholung/zahl").json() == {"faellig": 0, "neu": 3}
    d = k.get("/api/wiederholung/heute").json()
    assert [(x["projekt_name"], x["id"], x["neu"]) for x in d["karten"]] == [("Englisch", "v-b-1", True), ("Mathe", "k-1", True), ("Mathe", "k-2", True)]
    vokabel, mathe = d["karten"][:2]
    assert "<b>tree</b>" in vokabel["vorne"] and "Baum" in vokabel["hinten"] and "<em>big</em>" in vokabel["hinten"]
    assert "<svg" in mathe["vorne"] and "\\(" not in mathe["vorne"] and "<strong>Parabel</strong>" in mathe["hinten"]
    assert "MJX-SVG-global-cache" in d["zeichen"]
    assert d["projekte"] == [{"slug": "englisch", "name": "Englisch", "aktiv": True, "karten": 1},
                             {"slug": "mathe", "name": "Mathe", "aktiv": True, "karten": 2}]

    r = k.post(f"/api/wiederholung/{a.slug}/k-1", json={"gewusst": True})
    assert r.status_code == 200 and r.json() == {"stufe": 1, "faellig": "2026-12-31", "zuletzt": "2026-12-30"}
    k.post(f"/api/wiederholung/{b.slug}/v-b-1", json={"gewusst": False})
    assert _datei(a) == {"version": 1, "aktiv": True, "neu_am": "2026-12-30", "neu_zahl": 1,
                         "karten": {"k-1": {"stufe": 1, "faellig": "2026-12-31", "zuletzt": "2026-12-30"}}}
    assert k.get("/api/wiederholung/zahl").json() == {"faellig": 0, "neu": 1}
    uhr["tag"] = T0 + timedelta(days=1)
    assert k.get("/api/wiederholung/zahl").json() == {"faellig": 2, "neu": 1}


def test_fertig_nennt_den_naechsten_termin(k, uhr):
    p = _projekt("Bio", [("k-1", "a", "b")])
    k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True})
    d = k.get("/api/wiederholung/heute").json()
    assert d["karten"] == [] and d["naechster"] == "2026-12-31"


def test_abwaehlen_behaelt_den_stand(k, uhr):
    p = _projekt("Bio", [("k-1", "a", "b"), ("k-2", "a", "b")])
    k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True})
    assert k.put(f"/api/wiederholung/{p.slug}/aktiv", json={"aktiv": False}).json() == {"aktiv": False}
    d = k.get("/api/wiederholung/heute").json()
    assert d["karten"] == [] and d["naechster"] is None and d["projekte"][0]["aktiv"] is False
    k.put(f"/api/wiederholung/{p.slug}/aktiv", json={"aktiv": True})
    assert "k-1" in _datei(p)["karten"] and len(k.get("/api/wiederholung/heute").json()["karten"]) == 1


def test_unbekanntes_ist_404_und_schreiben_nur_aus_der_oberflaeche(k, uhr):
    p = _projekt("Bio", [("k-1", "a", "b")])
    assert k.post(f"/api/wiederholung/{p.slug}/k-9", json={"gewusst": True}).status_code == 404
    assert k.post("/api/wiederholung/weg/k-1", json={"gewusst": True}).status_code == 404
    assert k.put("/api/wiederholung/weg/aktiv", json={"aktiv": False}).status_code == 404
    assert k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True}, headers={"X-Genut": ""}).status_code == 403
    assert not (p.ordner / "wiederholung.json").exists()


def test_eintraege_geloeschter_karten_verschwinden_beim_schreiben(k, uhr):
    p = _projekt("Bio", [("k-1", "a", "b"), ("k-2", "a", "b")])
    k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True})
    doc = p.inhalt()
    doc.karten = doc.karten[1:]
    p.inhalt_speichern(doc)
    assert [x["id"] for x in k.get("/api/wiederholung/heute").json()["karten"]] == ["k-2"]
    assert set(_datei(p)["karten"]) == {"k-1"}   # Lesen ändert nichts
    k.post(f"/api/wiederholung/{p.slug}/k-2", json={"gewusst": True})
    assert set(_datei(p)["karten"]) == {"k-2"}


@pytest.mark.parametrize("kaputt", ["{", '{"version": 9}', '{"version": 1, "karten": {"k-1": {"stufe": 99}}}'])
def test_kaputte_datei_beginnt_neu(k, uhr, kaputt):
    p = _projekt("Bio", [("k-1", "a", "b")])
    (p.ordner / "wiederholung.json").write_text(kaputt, encoding="utf-8")
    assert len(k.get("/api/wiederholung/heute").json()["karten"]) == 1
    assert (p.ordner / "wiederholung.json.kaputt").read_text(encoding="utf-8") == kaputt
    assert k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True}).status_code == 200


def test_kaputter_inhalt_haelt_die_anderen_nicht_auf(k, uhr):
    _projekt("Bio", [("k-1", "a", "b")])
    schlecht = _projekt("Chemie", [("k-1", "a", "b")])
    schlecht.inhalt_pfad.write_text('{"karten": [{"id": "k-1"}]}', encoding="utf-8")   # lesbar, aber kein gültiger Inhalt
    d = k.get("/api/wiederholung/heute").json()
    assert [x["projekt"] for x in d["karten"]] == ["bio"]


def test_fremde_inhalte_werden_text(k, uhr):
    boese = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
    _projekt(boese[:20], [("k-1", boese, "[x](javascript:alert(3)) \\(\\href{javascript:alert(4)}{y}\\) `\\(`"), ("k-2", "\\) z", "ok")],
             [{"id": "b-1", "wort": boese, "uebersetzung": boese, "beispiel": boese}])
    d = k.get("/api/wiederholung/heute").json()
    alles = "".join(x["vorne"] + x["hinten"] for x in d["karten"])
    assert len(d["karten"]) == 3 and "<img" not in alles and "<script" not in alles and 'href="javascript' not in alles


def test_nie_in_lernseite_oder_teilen_paket(k, uhr):
    p = _projekt("Bio", [("k-1", "a", "b")])
    k.post(f"/api/wiederholung/{p.slug}/k-1", json={"gewusst": True})
    from genut.pipeline import Pipeline
    Pipeline(p).bauen()
    assert "2026-12-31" not in p.ausgabe.read_text(encoding="utf-8")
    geteilt = k.get(f"/api/austausch/projekte/{p.slug}/download")
    assert geteilt.status_code == 200 and "genutQuelle" in geteilt.text and "neu_zahl" not in geteilt.text


def test_schalter_aus(k, monkeypatch, tmp_path):
    (tmp_path / "config.toml").write_text("[funktionen]\nwiederholung = false\n", encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(tmp_path / "config.toml"))
    assert k.get("/api/wiederholung/zahl").status_code == 404


def test_500_karten_aus_20_projekten_unter_2_sekunden(k, uhr):
    """SC-007. Alle fällig, jede mit eigener Formel."""
    for n in range(20):
        p = _projekt(f"P{n}", [(f"k-{i}", f"Wie groß ist \\(\\int_0^{{{n + 2}}} x^{{{i}}}\\,dx\\)?", f"\\[\\frac{{{n}}}{{{i + 1}}}\\]") for i in range(25)])
        (p.ordner / "wiederholung.json").write_text(json.dumps({"version": 1, "karten": {
            f"k-{i}": {"stufe": 1, "faellig": "2026-12-20", "zuletzt": "2026-12-19"} for i in range(25)}}), encoding="utf-8")
    # Rechenzeit samt Node statt Wanduhr: Neben der übrigen Suite misst die Uhr nur deren Last (allein: 0,55 s)
    rechenzeit = lambda: sum(os.times()[:4])  # noqa: E731
    start = rechenzeit()
    d = k.get("/api/wiederholung/heute").json()
    dauer = rechenzeit() - start
    assert len(d["karten"]) == 500 and dauer < 2, dauer
    start = rechenzeit()
    assert k.get("/api/wiederholung/zahl").json()["faellig"] == 500 and rechenzeit() - start < 0.3
