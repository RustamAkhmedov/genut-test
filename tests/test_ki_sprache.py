"""Ausgabesprache der KI, Formelsammlung und mündliche Prüfung (Feature 017, T016 und T017). Deutsche Aufträge bleiben gleich."""
from __future__ import annotations

import hashlib
import json
import re

import pytest

from genut import formelsammlung, pipeline, sprache
from genut.config import PAKET, WURZEL
from genut.funktionen.pruefung import logik
from genut.schema import Einstellungen
from tests.funktionen.pruefung import fake
from tests.test_pipeline import FakeModell, projekt

ORDNER = {**{n: PAKET / "prompts" / f"{n}.md" for n in ("anreichern", "block_neu", "korrigieren")},
          **{n: logik.PROMPTS / f"{n}.md" for n in ("plan", "zug", "bewertung")}}
#: Prüfsumme je deutschem Auftrag ohne die Sprachregel, Stand vor Feature 017. Ändert sich ein Auftrag mit Absicht, hier die
#: neue Summe eintragen; sonst hat die englische Fassung die deutsche verändert.
STAND = {"anreichern": "689380342b336e7c", "block_neu": "1baddf12ff0ff2e7", "korrigieren": "e14e8ba8c63bf741",
         "plan": "39538b38634bd107", "zug": "4fb16fe7f9678358", "bewertung": "e7933d0a1e158700"}


@pytest.mark.parametrize("name", STAND)
def test_deutscher_auftrag_ist_unveraendert(name):
    text = ORDNER[name].read_text(encoding="utf-8")
    if text.startswith("<!--"):
        text = text.split("-->", 1)[1].lstrip("\n")
    assert text.endswith("{{sprache_regel}}\n") and text.count("{{sprache_regel}}") == 1   # letzte Anweisung
    assert hashlib.sha256(text.replace("{{sprache_regel}}", "").encode()).hexdigest()[:16] == STAND[name]


def test_regel_nur_auf_englisch_und_zielsprache_nur_in_sprachfaechern():
    for code in ("de", "fr", "", None):
        assert pipeline.sprache_regel(code, "mathe") == ""
    mathe, englisch = pipeline.sprache_regel("en", "mathe"), pipeline.sprache_regel("en", "englisch")
    assert "Dezimalpunkt" in mathe and "Sprachfach" not in mathe
    assert englisch.startswith(mathe) and "bleibt in der Sprache, die gelernt wird" in englisch
    assert "{{" not in englisch
    for fest in ("`foto`", "`ki`", "`falle`"):
        assert fest in mathe


@pytest.mark.parametrize("code", ["de", "en"])
def test_jeder_auftrag_der_pipeline_traegt_die_regel(projekte, code):
    p = projekt(projekte)
    m = p.meta()
    m.einstellungen = Einstellungen(sprache=code, max_korrekturrunden=0)
    p.meta_speichern(m)
    doc = p.inhalt()
    assert doc.projekt.sprache == code
    pl = pipeline.Pipeline(p, FakeModell())
    regel = pipeline.sprache_regel("en", m.fach).strip()
    auftraege = [pl._anreichern_prompt(doc, "x", "Zusatz")]
    pl._ki_json = lambda schritt, prompt, *a, **k: auftraege.append(prompt)
    pl._korrektur(doc, set())
    for a in auftraege:
        assert "{{sprache" not in a and (a.rstrip().endswith(regel) if code == "en" else "Sprache der Ausgabe" not in a)


def test_formelsammlung_in_der_projektsprache(projekte, monkeypatch):
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", True)
    monkeypatch.setattr(sprache, "_texte", lambda: {"Formelsammlung {projekt}": "Formula sheet {projekt}", "ungeprüft": "unchecked",
                                                    "Seite {nr} von {anzahl}": "Page {nr} of {anzahl}"})
    p = projekt(projekte)
    formel = {"id": "b-1", "thema_id": "t-1", "thema": "Ableitung", "titel": "Regel", "tex": "x", "variablen": [],
              "erklaerung_md": None, "spick": True, "pruefung": "nicht_pruefbar"}
    wahl = [(formel, formelsammlung.AuswahlEintrag(block_id="b-1"))]
    de = formelsammlung._eingabe(p, wahl)
    assert de["texte"] == {"titel": f"Formelsammlung {p.meta().name}", "seite": "Seite {nr} von {anzahl}"}
    assert de["themen"][0]["formeln"][0]["kennzeichen"] == "ungeprüft" and re.fullmatch(r"\d\d\.\d\d\.\d{4}", de["datum"])
    doc = p.inhalt()
    doc.projekt.sprache = "en"
    p.inhalt_speichern(doc)
    en = formelsammlung._eingabe(p, wahl)
    assert en["texte"] == {"titel": f"Formula sheet {p.meta().name}", "seite": "Page {nr} of {anzahl}"}
    assert en["themen"][0]["formeln"][0]["kennzeichen"] == "unchecked" and "." not in en["datum"]
    assert en["themen"][0]["titel"] == "Ableitung"          # Inhalt bleibt
    json.dumps(en)


def test_meldungen_des_pdf_baus_haben_eine_vorlage():
    js = (WURZEL / "node" / "formelsammlung.js").read_text(encoding="utf-8")
    vorlagen = " ".join(m.vorlage for m in formelsammlung.PDF_MELDUNGEN)
    for text in re.findall(r"new FormelFehler\('([^']+?)(?::? ?)'", js):
        assert text in vorlagen, text
    for ort in re.findall(r"(?:, gr|GROESSE\.text), '([^']+)'", js):
        assert ort in vorlagen, ort


def test_pruefung_in_der_sprache_des_projekts(projekt_mit_inhalt, monkeypatch):
    p = projekt_mit_inhalt
    doc = p.inhalt()
    doc.projekt.sprache = "en"
    p.inhalt_speichern(doc)
    f = fake.einsetzen(monkeypatch)
    pr = logik.starten(p, [t.id for t in doc.themen], 3)
    doc.projekt.sprache = "de"          # mitten in der Prüfung umgestellt: sie bleibt englisch
    p.inhalt_speichern(doc)
    assert logik.zustand(pr, p)["sprache"] == "en"
    while pr.status == "laeuft":
        pr = logik.antworten(p, pr.id, "Eine ausführliche Antwort zum Stoff der Frage, die lang genug ist.")
    regel = pipeline.sprache_regel("en", p.meta().fach).strip()
    for art in ("plan", "zug", "bewertung"):
        assert f.prompts(art) and all(a.rstrip().endswith(regel) for a in f.prompts(art)), art


def test_weiss_nicht_auf_englisch():
    assert logik.ist_leer("I don't know.") and logik.ist_leer("Not sure") and not logik.ist_leer("I know the rule")
