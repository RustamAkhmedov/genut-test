"""Live-Fragen und „Wo hakt die Klasse?“ im Browser: eine Lehrperson, drei Schüler (Quickstart 6)."""
import json

import pytest

from genut.schema import Dokument, FotoEintrag

from .test_fragen import mc, wf
from .test_ui_raum import HANDY, _bild, _kein_querscroll, _unterricht, leute, server  # noqa: F401  (Fixtures)

BOESE = "<img src=x onerror=window.boese=1>"


@pytest.fixture
def quiz(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    d = json.loads(p.inhalt_pfad.read_text(encoding="utf-8"))
    d["quiz"] = [mc("q-1", r"Was ist \(\int_0^1 x^2\,dx\)? " + BOESE, (r"\(\frac{1}{3}\)", r"\(\frac{1}{2}\)", r"\(\pi\)", "0"), 0,
                    r"Stammfunktion \(\frac{x^3}{3}\), also LOESUNGSTEXT."),
                 wf("q-2", True, "Ein Integral kann negativ sein."), mc("q-3", "Nicht gestellt")]
    p.inhalt_speichern(Dokument.model_validate(d))
    return p


def _stellen(l_, *nummern):
    l_.click(".lr-fragen >> text=Fragen wählen")
    l_.wait_for_selector(".lr-wahl[open]")
    los = l_.locator(".lr-wahl .btn.primary")
    assert los.is_disabled()
    for n in nummern:
        l_.locator(".lr-wahl-frage input").nth(n).check()
    los.click()
    l_.wait_for_selector(".lr-wahl", state="detached")


def _antworten(pg, *stellen):
    for i in stellen:
        pg.locator(".option").nth(i).click()
        pg.wait_for_selector(".auskunft")
        pg.click(".schritte .btn.primary")


def test_fragen_mit_drei_schuelern(quiz, server, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    a, b, c = (leute.schueler(link, n) for n in ("Ada", "Ben", "Cem"))
    l_.wait_for_selector(".lr-fragen select:not([disabled])")
    _stellen(l_, 0, 1)
    l_.wait_for_selector("text=Wo hakt die Klasse?")
    _bild(l_, "fragen-lehrer-offen")

    # Schüler: eine Frage nach der anderen, die Lösung erst nach der eigenen Antwort
    a.wait_for_selector(".option", timeout=6000)
    assert a.text_content("#fragenStand") == "Frage 1 von 2" and "LOESUNGSTEXT" not in a.content()
    assert a.locator(".frage svg").count() > 0 and a.locator(".frage img").count() == 0
    _kein_querscroll(a)
    _bild(a, "fragen-schueler")
    a.locator(".option").nth(1).click()
    a.wait_for_selector(".auskunft.nok >> text=LOESUNGSTEXT")
    assert "falsch" in a.locator(".option").nth(1).get_attribute("class")
    assert "richtig" in a.locator(".option").nth(0).get_attribute("class")
    assert a.locator(".option:not([disabled])").count() == 0
    _kein_querscroll(a)
    _bild(a, "fragen-schueler-antwort")

    # Neu laden: weiter bei der ersten offenen Frage, die alte Antwort bleibt
    a.reload()
    a.wait_for_selector("text=Frage 2 von 2")
    a.click(".schritte >> text=Zurück")
    a.wait_for_selector(".auskunft.nok")
    a.click(".schritte >> text=Weiter")
    _antworten(a, 0)
    a.wait_for_selector("text=1 von 2 richtig")
    _antworten(b, 1, 0)
    _antworten(c, 0)                                                   # Cem lässt die zweite Frage offen

    # Lehrperson: schwerste zuerst, Zahlen live, Warnung bei wenigen
    l_.wait_for_function("document.querySelector('.lr-geantwortet')?.textContent.startsWith('3 ')", timeout=6000)
    erste = l_.locator(".lr-hakt>li").nth(0)
    assert "67 % falsch" in erste.text_content() and "von 3 Antworten" in erste.text_content()
    assert "0 % falsch" in l_.locator(".lr-hakt>li").nth(1).text_content()
    assert l_.locator(".lr-anzahl").all_text_contents()[:4] == ["1", "2", "0", "0"]
    assert "häufigste falsche Antwort" in erste.locator(".haeufig").text_content()
    assert l_.is_visible(".lr-wenige")
    for name in ("Ada", "Ben", "Cem"):
        assert name not in l_.locator(".lr-fragen").text_content()     # nur Summen (FR-020)
    erste.locator("summary").click()
    _bild(l_, "fragen-lehrer-live")

    # Beamer: ohne Lösung, solange offen
    l_.click(".lr-fragen >> text=Groß zeigen")
    gross = l_.locator(".lr-gross-fragen")
    assert gross.locator(".richtig, .haeufig, details").count() == 0 and "LOESUNGSTEXT" not in gross.text_content()
    _bild(l_, "fragen-gross-offen")
    gross.locator("button").click()

    l_.click("text=Fragen schließen")
    c.wait_for_selector("text=Die Lehrperson hat die Fragen geschlossen.")
    c.wait_for_function("[...document.querySelectorAll('.option')].every((o) => o.disabled)")
    l_.click(".lr-fragen >> text=Groß zeigen")
    l_.wait_for_selector(".lr-gross-fragen .richtig")
    _bild(l_, "fragen-gross-zu")
    l_.locator(".lr-gross-fragen button").click()

    # Noch einmal stellen: neues Paket, alle fangen vorne an
    l_.click("text=Noch einmal stellen")
    a.wait_for_selector("text=Frage 1 von 2")
    a.wait_for_selector(".option:not([disabled])")
    assert a.locator(".auskunft").count() == 0

    # Beenden: Auswertung bleibt, lässt sich ansehen und löschen
    l_.click("text=Unterricht beenden >> visible=true")
    l_.locator("#dlg button[value=ja]").click()
    l_.wait_for_selector(".lr-fruehere", timeout=15000)
    _bild(l_, "auswertungen-liste")
    l_.click(".lr-fruehere >> text=Ansehen")
    l_.wait_for_selector(".lr-hakt")
    assert "67 % falsch" in l_.locator(".lr-hakt>li").nth(0).text_content() and l_.locator(".lr-hakt svg").count() > 0
    _bild(l_, "auswertung")
    l_.set_viewport_size(HANDY)
    _kein_querscroll(l_)
    l_.click("text=Auswertung löschen")
    l_.locator("#dlg button[value=ja]").click()
    l_.wait_for_selector(".lr-wege")
    assert l_.locator(".lr-fruehere").count() == 0
    for pg in (l_, a, b, c):
        assert pg.evaluate("window.boese") is None


def test_ohne_fotos_erklaert_die_app_warum(quiz, server, leute):  # noqa: F811
    """Neue Erklärung geht nur mit Fotos oder Dateien, z. B. nicht bei einem importierten Projekt (FR-021)."""
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, "Ada")
    l_.wait_for_selector(".lr-fragen select:not([disabled])")
    _stellen(l_, 0)
    a.wait_for_selector(".option", timeout=6000)
    assert l_.locator(".lr-neu").is_hidden()                            # erst wenn jemand falsch liegt
    _antworten(a, 1)
    l_.wait_for_selector(".lr-neu:not([hidden])", timeout=6000)
    l_.click(".lr-neu")
    l_.wait_for_selector("#toast.fehler >> text=Dieses Projekt hat keine")


def test_neue_erklaerung_dann_freigeben(quiz, server, leute):  # noqa: F811
    """Vorhandenes Ergänzen mit Fake-KI; die Klasse sieht erst nach „Neuen Stand freigeben“ etwas (FR-021)."""
    m = quiz.meta()
    m.fotos = [FotoEintrag(datei="001.jpg", original="001.jpg", status="verarbeitet")]
    quiz.meta_speichern(m)
    quiz.transkript_speichern("001.jpg", "# Heft\nIntegral")
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, "Ada")
    l_.wait_for_selector(".lr-fragen select:not([disabled])")
    _stellen(l_, 0)
    a.wait_for_selector(".option", timeout=6000)
    _antworten(a, 1)
    l_.click(".lr-neu", timeout=6000)
    l_.locator("#dlg button[value=ja]").click()
    l_.wait_for_selector(".lr-neu-fertig", timeout=30000)
    assert "Bestimmtes Integral" in l_.text_content(".lr-neu-fertig") and a.locator("#material li").count() == 0
    _bild(l_, "neue-erklaerung")
    assert quiz.inhalt().themen[0].bloecke[-1].md == "Denk an Kuchenstücke."
    l_.click(".lr-neu-fertig >> text=Neuen Stand freigeben")
    a.wait_for_selector("text=Test Integral", timeout=8000)
