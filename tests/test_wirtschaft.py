"""Profil „Wirtschaft“ (Feature 014): Blöcke, Prüfart `buchung`, Schema-Filter, Beispiel, End-to-end."""
import json

import pytest
from pydantic import ValidationError

from genut import faecher
from genut.pruefer import pruefe
from genut.pruefer.sandbox import ARBEITER
from genut.schema import (BuchungssatzBlock, CheckBuchung, Dokument, KalkulationBlock, Patch, ProjektKopf, ki_schema)


def p(konto, betrag):
    return {"konto": konto, "betrag": betrag}


def buchung(soll, haben):
    return ARBEITER.ausfuehren("check_buchung", soll, haben)


# ---------------------------------------------------------------- Schema (T014)

def test_bloecke_und_check_validieren():
    b = BuchungssatzBlock.model_validate({
        "typ": "buchungssatz", "quelle": "foto", "text": "Wareneinkauf auf Ziel",
        "soll": [p("3010 Wareneinkauf", "1000,00"), p("2500 Vorsteuer", "200,00")],
        "haben": [p("3300 Verbindlichkeiten aus Lieferungen", "1200,00")]})
    assert b.beleg == "" and b.soll[1].konto == "2500 Vorsteuer"
    k = KalkulationBlock.model_validate({
        "typ": "kalkulation", "quelle": "foto", "titel": "Vorwärtskalkulation",
        "zeilen": [{"bezeichnung": "Selbstkosten", "betrag": "100,00"},
                   {"bezeichnung": "Gewinn", "prozent": "20 %", "betrag": "20,00", "rechenweg": "100 · 0,2"},
                   {"bezeichnung": "Nettoverkaufspreis", "betrag": "120,00", "ergebnis": True}]})
    assert [z.ergebnis for z in k.zeilen] == [False, False, True]
    c = CheckBuchung.model_validate({"art": "buchung", "soll": [p("2800 Bank", "5,00")], "haben": [p("4000 Erlöse", "5,00")]})
    assert c.art == "buchung"


def test_unbekannte_felder_werden_abgelehnt():
    with pytest.raises(ValidationError):
        BuchungssatzBlock.model_validate({"typ": "buchungssatz", "quelle": "ki", "text": "x", "soll": [], "haben": [], "foo": 1})


def test_ki_schema_nur_im_profil_wirtschaft():
    wirt = json.dumps(ki_schema(Patch, "rechnungswesen"))
    assert "BuchungssatzBlock" in wirt and "KalkulationBlock" in wirt and "CheckBuchung" in wirt
    assert "CheckNumerisch" in wirt and "CheckGleich" in wirt and "CheckSql" not in wirt
    for fach in ("mathe", "pos", "englisch", "sonstiges"):
        s = json.dumps(ki_schema(Patch, fach))
        assert "BuchungssatzBlock" not in s and "KalkulationBlock" not in s and "CheckBuchung" not in s, fach
    assert "BuchungssatzBlock" in json.dumps(ki_schema(Patch))     # ohne Fach: alles


def test_profil_wirtschaft():
    pr = faecher.PROFILE["wirtschaft"]
    assert pr.bloecke == {"buchungssatz", "kalkulation"} and pr.checks == {"buchung", "numerisch", "gleich"}
    assert pr.beschreibung and "nachrechnen" in pr.transkript


# ---------------------------------------------------------------- Prüfart `buchung` (T015)

@pytest.mark.parametrize("soll,haben", [
    ([p("2800 Bank", "100,00")], [p("4000 Erlöse", "100,00")]),
    ([p("2800 Bank", "100.5")], [p("4000 Erlöse", "100,50")]),                       # Punkt und Komma gleichwertig
    ([p("3010 Wareneinkauf", "1000"), p("2500 Vorsteuer", "200")], [p("3300 Verbindlichkeiten", "1200,00")]),
    ([p("a", "0,10"), p("b", "0,20")], [p("c", "0,30")]),                          # exakt, kein Gleitkomma-Fehler
])
def test_buchung_ok(soll, haben):
    assert buchung(soll, haben) == (True, "")


def test_buchung_ungleich():
    ok, m = buchung([p("2800 Bank", "1200,00")], [p("4000 Erlöse", "1000,00"), p("3500 USt", "100,00")])
    assert ok is False and "Soll 1.200,00" in m and "Haben 1.100,00" in m and "Differenz 100,00" in m


@pytest.mark.parametrize("soll,haben,teil", [
    ([], [p("a", "1")], "Soll: kein Posten"),
    ([p("a", "1")], [], "Haben: kein Posten"),
    ([p("", "1")], [p("a", "1")], "Konto fehlt"),
    ([p("a", "viel")], [p("b", "1")], "keine Dezimalzahl"),
    ([p("a", "")], [p("b", "1")], "keine Dezimalzahl"),
    ([p("a", "1.250,00")], [p("b", "1250")], "keine Dezimalzahl"),                   # Tausenderpunkt abgelehnt
    ([p("a", "1.250")], [p("b", "1250")], "keine Dezimalzahl"),                      # mehrdeutig
    ([p("a", "1,234")], [p("b", "1,234")], "keine Dezimalzahl"),                     # 3 Nachkommastellen
    ([p("a", "100 €")], [p("b", "100")], "keine Dezimalzahl"),
    ([p("a", "-5")], [p("b", "5")], "keine Dezimalzahl"),
    ([p("a", "0,00")], [p("b", "0,00")], "größer als 0"),
    ([p("a", "١٢٣")], [p("b", "123")], "keine Dezimalzahl"),                          # nur ASCII-Ziffern
    ([p("a", "9" * 40)], [p("b", "9" * 40)], "keine Dezimalzahl"),                   # riesige Zahl
    ([p("a", "1e5")], [p("b", "100000")], "keine Dezimalzahl"),
])
def test_buchung_nicht_bestaetigt(soll, haben, teil):
    ok, m = buchung(soll, haben)
    assert ok is False and teil in m


def _doc(fach, bloecke=(), aufgaben=(), quiz=()):
    return Dokument.model_validate({"projekt": {"titel": "T", "fach": fach}, "themen": [
        {"id": "t-00000001", "titel": "Thema", "quelle": "foto", "bloecke": [dict(b, id=f"b-0000000{i}") for i, b in enumerate(bloecke, 1)]}],
        "aufgaben": list(aufgaben), "quiz": list(quiz)})


def _satz(soll, haben):
    return {"typ": "buchungssatz", "quelle": "foto", "text": "Fall", "soll": soll, "haben": haben}


def test_block_wird_immer_geprueft():
    doc = _doc("rechnungswesen", [_satz([p("2800 Bank", "10,00")], [p("4000 Erlöse", "10,00")]),
                                   _satz([p("2800 Bank", "10,00")], [p("4000 Erlöse", "11,00")]),
                                   _satz([p("2800 Bank", "zehn")], [p("4000 Erlöse", "10,00")])])
    erg = pruefe(doc, {"b-00000001", "b-00000002", "b-00000003"})
    assert erg["b-00000001"].status == "ok"
    assert erg["b-00000002"].status == "fehler" and "Differenz 1,00" in erg["b-00000002"].meldungen[0]
    assert erg["b-00000003"].status == "fehler" and "Buchungssatz" in erg["b-00000003"].meldungen[0]
    assert doc.themen[0].bloecke[0].gesperrt and not doc.themen[0].bloecke[2].gesperrt


def test_kalkulation_bleibt_ungeprueft():
    doc = _doc("rechnungswesen", [{"typ": "kalkulation", "quelle": "foto", "titel": "Kalk", "zeilen": [
        {"bezeichnung": "Selbstkosten", "betrag": "100,00"}, {"bezeichnung": "Ergebnis", "betrag": "999", "ergebnis": True}]}])
    erg = pruefe(doc, {"b-00000001"})
    assert erg["b-00000001"].status == "ungeprueft"


def test_check_in_aufgabe_und_quiz():
    aufgabe = {"id": "a-00000001", "art": "probe", "titel": "Buche", "quelle": "ki", "angabe_md": "Wareneinkauf 1000 netto, 20 % USt.",
               "rechenaufgabe": True, "schritte": [], "ergebnis": {"md": "3010 und 2500 an 3300", "check": {
                   "art": "buchung", "soll": [p("3010 Wareneinkauf", "1000,00"), p("2500 Vorsteuer", "200,00")],
                   "haben": [p("3300 Verbindlichkeiten", "1200,00")]}}}
    falsch = dict(aufgabe, id="a-00000002", ergebnis={"md": "x", "check": {
        "art": "buchung", "soll": [p("3010 Wareneinkauf", "1000,00")], "haben": [p("3300 Verbindlichkeiten", "1200,00")]}})
    frage = {"id": "q-00000001", "thema_id": "t-00000001", "quelle": "ki", "art": "wahrfalsch",
             "frage_md": "Soll und Haben sind gleich.", "wahr": True, "erklaerung_md": "Ja.",
             "check": {"art": "buchung", "soll": [p("2800 Bank", "5,00")], "haben": [p("4000 Erlöse", "5,00")]}}
    doc = _doc("rechnungswesen", aufgaben=[aufgabe, falsch], quiz=[frage])
    erg = pruefe(doc, {"a-00000001", "a-00000002", "q-00000001"})
    assert erg["a-00000001"].status == "ok" and erg["q-00000001"].status == "ok"
    assert erg["a-00000002"].status == "fehler" and "Ergebnis falsch" in erg["a-00000002"].meldungen[0]


def test_projektkopf_mit_neuem_fach_laedt():
    assert ProjektKopf(titel="x", fach="rechnungswesen").fach == "rechnungswesen"


# ---------------------------------------------------------------- End-to-end mit Fake-Modell (T022)

class _Modell:
    name = "fake"

    def __init__(self, patch):
        self.patch, self.prompts = patch, []

    def text(self, prompt, bilder):
        self.prompts.append(prompt)
        return "# Heft"

    def json(self, prompt, schema, bilder):
        self.prompts.append(prompt)
        if "Fehlerhafte Elemente" in prompt:
            return {}                      # die „KI“ korrigiert nichts
        if "## Auftrag: Fehlende Inhalte nachliefern" in prompt:
            return {}
        return self.patch


def _projekt(fach, patch):
    from genut.pipeline import Pipeline, fotos_hinzufuegen
    from genut.projekt import Projekt
    from tests.conftest import FIX

    p = Projekt.anlegen("E2E", fach=fach)
    fotos_hinzufuegen(p, [("heft.jpg", (FIX / "fotos" / "001.jpg").read_bytes())])
    m = _Modell(patch)
    pl = Pipeline(p, modell=m)
    pl.transkribieren()
    pl.foto_status("001.jpg", "kontrolliert")
    return p, pl, m


def test_rechnungswesen_ungleicher_buchungssatz_bleibt_markiert(projekte):
    patch = {"neue_themen": [{"ref": "T1", "titel": "Buchen", "quelle": "foto", "bloecke": [
        {"typ": "buchungssatz", "quelle": "foto", "text": "Warenverkauf", "soll": [p("2800 Bank", "120,00")],
         "haben": [p("4000 Erlöse", "100,00")]},
        {"typ": "buchungssatz", "quelle": "foto", "text": "Wareneinkauf", "soll": [p("5010 Wareneinsatz", "100,00"), p("2500 Vorsteuer", "20,00")],
         "haben": [p("3300 Verbindlichkeiten", "120,00")]}]}]}
    pr, pl, m = _projekt("rechnungswesen", patch)
    pl.generieren()
    assert "buchungssatz" in m.prompts[1] or "Buchungssätze" in m.prompts[1]      # Profil-Regeln im Anreichern-Prompt
    assert any("Fehlerhafte Elemente" in x for x in m.prompts)                   # es gab eine Korrekturrunde
    schlecht, gut = pr.inhalt().themen[0].bloecke
    assert schlecht.pruefung.status == "fehler" and "Differenz 20,00" in schlecht.pruefung.meldungen[0]
    assert gut.pruefung.status == "ok"
    h = pr.ausgabe.read_text(encoding="utf-8")
    assert "⚠ Konnte nicht bestätigt werden" in h and 'data-profil="wirtschaft"' in h


def test_latein_prompt_hat_die_zielsprache_regel(projekte):
    pr, pl, m = _projekt("latein", {"neue_themen": [{"ref": "T1", "titel": "A", "quelle": "foto", "bloecke": []}]})
    pl.generieren()
    anreichern = m.prompts[1]
    assert "Zielsprache ist Latein" in anreichern and "Stammformen" in anreichern
    assert faecher.profil_von("latein") == "sprachen" and "Fremdsprachige Texte" in m.prompts[0]


def test_biologie_laeuft_auf_wissen(projekte):
    patch = {"neue_themen": [{"ref": "T1", "titel": "Zelle", "quelle": "foto", "bloecke": [
        {"typ": "definition", "quelle": "foto", "begriff": "Zelle", "md": "Kleinste Einheit des Lebens."}]}]}
    pr, pl, m = _projekt("biologie", patch)
    pl.generieren()
    assert faecher.profil_von("biologie") == "wissen"
    assert "Stoffkreisläufe als Diagramm" in m.prompts[1]
    assert "BuchungssatzBlock" not in json.dumps(ki_schema(Patch, "biologie"))
    assert pr.inhalt().themen[0].bloecke[0].pruefung is not None
    assert 'data-profil="wissen"' in pr.ausgabe.read_text(encoding="utf-8")
