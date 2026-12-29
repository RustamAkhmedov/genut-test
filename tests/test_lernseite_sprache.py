"""Sprache der Lernseite (Feature 017, T015): folgt dem Dokument, nicht der App; Deutsch bleibt, wie es war."""
from __future__ import annotations

import json
import re

import pytest

from genut import sprache
from genut.pruefer import elemente, pruefe
from genut.render import renderer
from genut.schema import Dokument, Pruefung
from tests.conftest import FIX

ALLE = sorted(d.parent.name for d in FIX.parent.glob("*/inhalt.json"))
JS = (renderer.ASSETS / "seite.js").read_text(encoding="utf-8")


def dokument(name: str, code: str = "de") -> Dokument:
    doc = Dokument.model_validate_json((FIX.parent / name / "inhalt.json").read_text(encoding="utf-8"))
    doc.projekt.sprache = code
    return doc


def seite(doc: Dokument) -> str:
    return renderer.html_bauen(doc, None, "x")


@pytest.fixture
def englisch(monkeypatch, tmp_path):
    """Jeder Text heißt auf Englisch „EN:<Text>“, so ist erkennbar, was durch `t` lief."""
    from werkzeuge import texte

    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", True)
    monkeypatch.setenv("GENUT_SPRACHE", "de")   # die App ist deutsch, die Seite richtet sich nach dem Dokument
    monkeypatch.setattr(sprache, "TEXTE_PFAD", tmp_path / "en.json")
    (tmp_path / "en.json").write_text(json.dumps({k: "EN:" + k.split(sprache.TRENNER)[0] for k in texte.schluessel(texte.sammeln())}), encoding="utf-8")
    sprache._texte.cache_clear()
    sprache._vorlagen.cache_clear()
    yield
    sprache._texte.cache_clear()
    sprache._vorlagen.cache_clear()


def test_deutsche_seite_traegt_keine_texte():
    s = seite(dokument("wirtschaft"))
    assert '<html lang="de"' in s and "<script>window.GENUT_TEXTE" not in s
    assert '<html lang="de"' in seite(dokument("wirtschaft", "fr"))   # Unbekanntes zählt als Deutsch


@pytest.mark.parametrize("name", ALLE)
def test_englische_seite_ohne_deutsche_reste(englisch, name):
    """Der App-Rahmen ist übersetzt, der Inhalt bleibt, wie er ist."""
    leer = dokument(name, "en")
    leer.themen, leer.aufgaben, leer.karten, leer.quiz = [], [], [], []
    for doc in (dokument(name, "en"), leer):
        for el in elemente(doc).values():
            el.pruefung = Pruefung(status="fehler", meldungen=["x"])
        s = seite(doc)
        assert '<html lang="en"' in s and "<script>window.GENUT_TEXTE" in s
        assert "EN:Zum Inhalt springen" in s and "EN:Spickzettel" in s
        rest = re.sub(r"EN:[^<\"]*", "", re.sub(r"<(script|style)\b.*?</\1>", "", s, flags=re.S))
        for wort in ("Aufgaben", "Lösungsweg", "Kopieren", "nachrechnen", "Alle Themen", "Nochmal", "Zurücksetzen"):
            assert f">{wort}<" not in rest and f'="{wort}"' not in rest, wort


def test_seitentexte_sind_genau_die_benutzten(englisch):
    s = seite(dokument("integral", "en"))
    texte = json.loads(re.search(r"window\.GENUT_TEXTE = (.*?);</script>", s)[1])
    assert texte["Nächster Schritt"] == "EN:Nächster Schritt" and "Speichern" not in texte
    # Ein t(…) mit anderen Anführungszeichen fände renderer.py nicht
    assert len(renderer._JS_TEXT.findall(JS)) == len(re.findall(r"(?<![\w.$])t\((?!text)", JS))


def test_zahlen_folgen_der_sprache(englisch):
    de, en = dokument("wissen"), dokument("wissen", "en")
    for doc in (de, en):
        b = next(b for t in doc.themen for b in t.bloecke if b.typ == "klimadiagramm")
        b.temperatur[0] = 1.5
    assert "J: 1,5 °C" in seite(de) and "J: 1.5 °C" in seite(en)
    b = next(b for t in dokument("wirtschaft").themen for b in t.bloecke if b.typ == "buchungssatz")
    del b.soll[1:], b.haben[1:]
    b.soll[0].betrag, b.haben[0].betrag = "1.234,50", "600"
    assert renderer.betrag("600", b) == "600,00"
    b.soll[0].betrag = "1,234.50"
    assert renderer.betrag("600", b) == "600"
    with sprache.mit_sprache("en"):
        assert renderer.betrag("600", b) == "600.00"


def test_meldung_des_pruefers(englisch):
    """Gespeichert wird deutsch, die Beträge darin stehen schon in der Sprache der Seite, die Seite übersetzt den Satz."""
    for code, betrag in (("de", "1.334,50"), ("en", "1,334.50")):
        doc = dokument("wirtschaft", code)
        b = next(b for t in doc.themen for b in t.bloecke if b.typ == "buchungssatz")
        b.soll[0].betrag = "1.334,50" if code == "de" else "1,334.50"
        meldung = " ".join(pruefe(doc, {b.id})[b.id].meldungen)
        assert betrag in meldung and "EN:" not in meldung, meldung
        b.pruefung = Pruefung(status="fehler", meldungen=[meldung])
        assert ("<li>EN:" in seite(doc)) == (code == "en")


def test_formeln_und_vorlagen_kennen_die_sammlung():
    """Eine neue Übersetzung lässt alte Seiten neu bauen."""
    assert sprache.TEXTE_PFAD.is_file()
    assert "TEXTE_PFAD" in (renderer.HIER / "renderer.py").read_text(encoding="utf-8")
