"""Arbeitsblatt über die Routen: Auswahl, Neu mischen, Druckseite ohne fremde Skripte, in der Projektsprache."""
from __future__ import annotations

import json
import re

import pytest
from starlette.testclient import TestClient

from genut import beispiel, server, sprache
from genut.projekt import Projekt
from genut.schema import Dokument


@pytest.fixture
def k(projekte):
    return TestClient(server.app)


def _beispiel(code="de") -> Projekt:
    doc = Dokument.model_validate_json((beispiel.ORDNER / code / "inhalt.json").read_text(encoding="utf-8"))
    p = Projekt.anlegen(doc.projekt.titel)
    p.inhalt_speichern(doc)
    return p


def _pfad(p):
    return f"/api/projekte/{p.slug}/arbeitsblatt"


def test_auswahl_speichern_und_lesen(k):
    p = _beispiel()
    d = k.get(_pfad(p)).json()
    assert d["auswahl"] == {"aufgaben": [], "fragen": []} and d["name"] == "Integralrechnung" and not (p.ordner / "arbeitsblatt.json").exists()
    assert len(d["aufgaben"]) == len(p.inhalt().aufgaben) and len(d["fragen"]) == len(p.inhalt().quiz)
    assert "<svg" in d["aufgaben"][0]["text"] and d["aufgaben"][0]["thema"] and "MJX-SVG-global-cache" in d["zeichen"]
    a, q = [x["id"] for x in d["aufgaben"][:3]], [x["id"] for x in d["fragen"][:2]]
    r = k.put(_pfad(p), json={"titel": "  1.   Übung ", "aufgaben": a, "fragen": [*q, q[0], "q-weg"]}).json()
    assert r["titel"] == "1. Übung" and r["auswahl"] == {"aufgaben": a, "fragen": q}
    assert json.loads((p.ordner / "arbeitsblatt.json").read_text()) == {"version": 1, "titel": "1. Übung", "aufgaben": a, "fragen": q, "startwert": r["startwert"], "gruppen": 2, "loesungen": True}
    neu = k.put(_pfad(p), json={"neu_mischen": True}).json()
    assert neu["startwert"] != r["startwert"] and neu["auswahl"] == r["auswahl"]
    assert k.put(_pfad(p), json={"titel": "x"}).json()["startwert"] == neu["startwert"]   # nur „Neu mischen“ mischt neu


def test_geloeschte_aufgabe_wird_gemeldet(k):
    p = _beispiel()
    doc = p.inhalt()
    k.put(_pfad(p), json={"aufgaben": [a.id for a in doc.aufgaben[:2]]})
    doc.aufgaben = doc.aufgaben[1:]
    p.inhalt_speichern(doc)
    d = k.get(_pfad(p)).json()
    assert d["fehlend"] == 1 and d["auswahl"]["aufgaben"] == [doc.aufgaben[0].id]
    assert k.get(_pfad(p) + "/druck").text.count('data-id="') == 4


def test_hoechstens_30(k):
    p = _beispiel()
    doc = p.inhalt()
    doc.aufgaben = [doc.aufgaben[0].model_copy(update={"id": f"a-{i}"}) for i in range(31)]
    p.inhalt_speichern(doc)
    ids = [a.id for a in doc.aufgaben]
    assert k.put(_pfad(p), json={"aufgaben": ids}).status_code == 422 and k.put(_pfad(p), json={"aufgaben": ids[:30]}).status_code == 200


def test_druckseite(k):
    p = _beispiel()
    doc = p.inhalt()
    k.put(_pfad(p), json={"titel": "<b>1. Übung</b>", "aufgaben": [a.id for a in doc.aufgaben], "fragen": [q.id for q in doc.quiz]})
    r = k.get(_pfad(p) + "/druck")
    assert r.status_code == 200 and '<html lang="de">' in r.text and "&lt;b&gt;1. Übung" in r.text
    assert re.findall(r'<section class="[^"]*" data-(\w+)="(\w)"', r.text) == [("blatt", "A"), ("blatt", "B"), ("loesung", "A"), ("loesung", "B")]
    assert "Name" in r.text and "Datum" in r.text and "\\(" not in r.text and "<svg" in r.text
    csp = r.headers["content-security-policy"]
    assert csp.startswith("default-src 'none'") and "script-src 'sha256-" in csp and "unsafe-eval" not in csp
    assert r.text.count("<script") == 1 and not re.search(r'(?:src|href)="(?!data:|#|https?:)', r.text)
    aufgabenblatt = r.text.split('data-loesung="A"')[0]
    assert "Ergebnis" not in aufgabenblatt and "Stammfunktion</h4>" not in aufgabenblatt


def test_eine_gruppe(k):
    p = _beispiel()
    a = [x.id for x in p.inhalt().aufgaben]
    zwei = k.put(_pfad(p), json={"aufgaben": a}).json()
    assert zwei["gruppen"] == 2                                            # Standard, auch für ältere Dateien ohne das Feld
    folge = lambda t: re.findall(r'data-id="([^"]+)"', t.split('<section class="blatt" data-blatt="A"')[1].split("</section>")[0])  # noqa: E731
    vorher = folge(k.get(_pfad(p) + "/druck").text)
    assert k.put(_pfad(p), json={"gruppen": 1}).json()["gruppen"] == 1 == k.get(_pfad(p)).json()["gruppen"]
    text = k.get(_pfad(p) + "/druck").text
    assert re.findall(r'<section class="[^"]*" data-(\w+)="(\w)"', text) == [("blatt", "A"), ("loesung", "A")]
    assert not re.search(r"Gruppe [AB]", text) and '<p class="gruppe">Lösung</p>' in text and folge(text) == vorher
    assert k.put(_pfad(p), json={"titel": "x"}).json()["gruppen"] == 1
    assert [k.put(_pfad(p), json={"gruppen": n}).status_code for n in (0, 3)] == [422, 422]


def test_ohne_loesungen(k):
    """Zum Freigeben an die Klasse: Im ganzen Dokument steht keine Lösung, auch nicht versteckt."""
    p = _beispiel()
    doc = p.inhalt()
    k.put(_pfad(p), json={"aufgaben": [a.id for a in doc.aufgaben], "fragen": [q.id for q in doc.quiz]})
    assert "data-loesung" in k.get(_pfad(p) + "/druck").text and k.get(_pfad(p)).json()["loesungen"] is True   # Standard
    assert k.put(_pfad(p), json={"loesungen": False}).json()["loesungen"] is False
    text = k.get(_pfad(p) + "/druck").text
    assert re.findall(r'<section class="[^"]*" data-(\w+)="(\w)"', text) == [("blatt", "A"), ("blatt", "B")]
    rumpf = text.split("</style>")[-1]
    assert not re.search(r'Lösung|Ergebnis|class="(?:richtig|weg|schritt)', rumpf)
    k.put(_pfad(p), json={"gruppen": 1})
    assert re.findall(r'<section class="[^"]*" data-(\w+)="(\w)"', k.get(_pfad(p) + "/druck").text) == [("blatt", "A")]


def test_in_der_sprache_des_projekts(k, monkeypatch):
    p = _beispiel("en")
    k.put(_pfad(p), json={"aufgaben": [p.inhalt().aufgaben[0].id]})
    assert '<html lang="en">' in k.get(_pfad(p) + "/druck").text


def test_ohne_auswahl_sagt_die_seite_was_fehlt(k):
    p = _beispiel()
    assert "Wähle Aufgaben oder Quizfragen aus" in k.get(_pfad(p) + "/druck").text
    leer = Projekt.anlegen("Leer")
    d = k.get(_pfad(leer)).json()
    assert d["aufgaben"] == d["fragen"] == [] and k.get(_pfad(leer) + "/druck").status_code == 200


def test_fremde_inhalte_werden_text(k):
    p = _beispiel()
    boese = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
    doc = p.inhalt()
    a, q = doc.aufgaben[0], next(q for q in doc.quiz if q.art == "mc")
    a.titel = a.angabe_md = a.ergebnis.md = q.frage_md = q.erklaerung_md = boese
    q.optionen = [boese] * 4
    p.inhalt_speichern(doc)
    k.put(_pfad(p), json={"titel": boese, "aufgaben": [a.id], "fragen": [q.id]})
    for text in (k.get(_pfad(p) + "/druck").text, json.dumps(k.get(_pfad(p)).json()["aufgaben"][0])):
        assert "<img" not in text and "<script>alert" not in text


def test_kaputte_datei_beginnt_neu(k):
    p = _beispiel()
    (p.ordner / "arbeitsblatt.json").write_text('{"version": 7}', encoding="utf-8")
    assert k.get(_pfad(p)).status_code == 200 and (p.ordner / "arbeitsblatt.json.kaputt").exists()


def test_404_und_schreibschutz(k):
    p = _beispiel()
    assert k.get("/api/projekte/weg/arbeitsblatt").status_code == 404 and k.get("/api/projekte/weg/arbeitsblatt/druck").status_code == 404
    assert k.put(_pfad(p), json={}, headers={"X-Genut": ""}).status_code == 403


def test_alle_blockarten_im_loesungsweg(k, doc):
    """Jede Blockart, auch die interaktiven, ergibt eine Druckseite; SQL und Lückentext zeigen ihre Lösung."""
    p = _beispiel()
    d = p.inhalt()
    bloecke = [b for th in doc.themen for b in th.bloecke]
    d.aufgaben[0].schritte[0].bloecke = bloecke
    p.inhalt_speichern(d)
    k.put(_pfad(p), json={"aufgaben": [d.aufgaben[0].id]})
    r = k.get(_pfad(p) + "/druck")
    assert r.status_code == 200 and "<textarea" not in r.text and "<input" not in r.text and "<canvas" not in r.text
