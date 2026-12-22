"""Pipeline mit einem Fake-Modell: Korrekturschleife (M3) und Fotos ergänzen (M5)."""
import shutil

import pytest

from genut.pipeline import Pipeline, fotos_hinzufuegen
from genut.projekt import Projekt
from genut.pruefer import elemente
from tests.conftest import FIX


class FakeModell:
    name = "fake"

    def __init__(self, texte=(), jsons=()):
        self.texte, self.jsons = list(texte), list(jsons)
        self.prompts = []

    def text(self, prompt, bilder):
        self.prompts.append(prompt)
        return self.texte.pop(0)

    def json(self, prompt, schema, bilder):
        self.prompts.append(prompt)
        if not self.jsons and "## Auftrag: Fehlende Inhalte nachliefern" in prompt:
            return {}            # Nachforderung ohne vorbereitete Antwort: nichts nachliefern
        return self.jsons.pop(0)


def aufgabe(erwartet, titel="Fläche"):
    return {"art": "foto", "quelle": "foto", "foto": "001.jpg", "titel": titel, "angabe_md": r"\(\int_0^2 x^2\,dx\)",
            "schritte": [{"titel": "Stammfunktion", "quelle": "ki", "bloecke": [{"typ": "text", "quelle": "ki", "md": r"\(x^3/3\)"}]}],
            "ergebnis": {"md": erwartet, "check": {"art": "gleich", "ausdruck": "integrate(x**2, (x, 0, 2))", "erwartet": erwartet}}}


def projekt(projekte):
    p = Projekt.anlegen("Pipeline Test")
    fotos_hinzufuegen(p, [("heft.jpg", (FIX / "fotos" / "001.jpg").read_bytes())])
    return p


def test_ganzer_lauf_mit_korrektur(projekte):
    p = projekt(projekte)
    patch = {"projekt": {"titel": "Integrale"},
             "neue_themen": [{"ref": "T1", "titel": "Fläche", "quelle": "foto",
                              "bloecke": [{"typ": "formel", "quelle": "foto", "tex": r"\int_a^b f\,dx", "spick": True}]}],
             "neue_aufgaben": [{**aufgabe("4/3"), "thema_ref": "T1"}],
             "neue_karten": [{"thema_ref": "T1", "quelle": "ki", "vorne_md": "?", "hinten_md": "!"}]}
    m = FakeModell(texte=["# Heft\n\\(x^2\\)"], jsons=[patch, None])
    pl = Pipeline(p, modell=m)
    pl.transkribieren()
    assert p.transkript("001.jpg").startswith("# Heft")
    pl.foto_status("001.jpg", "kontrolliert")
    aid = None

    # die Korrektur-Antwort braucht die vergebene ID → nachträglich einsetzen
    orig = m.json

    def json_mit_id(prompt, schema, bilder):
        nonlocal aid
        if "Fehlerhafte Elemente" in prompt:
            aid = p.inhalt().aufgaben[0].id
            assert "SymPy berechnet 8/3" in prompt
            return {"aufgaben": [{"id": aid, "aufgabe": aufgabe("8/3")}]}
        return orig(prompt, schema, bilder)

    m.json = json_mit_id
    z = pl.generieren()
    assert z["runden"] == 1
    doc = p.inhalt()
    assert doc.aufgaben[0].id == aid and doc.aufgaben[0].pruefung.status == "ok"
    assert doc.aufgaben[0].thema_id == doc.themen[0].id
    assert p.meta().fotos[0].status == "verarbeitet"
    assert p.ausgabe.exists()


def test_ungueltige_antwort_wird_einmal_wiederholt(projekte):
    p = projekt(projekte)
    p.transkript_speichern("001.jpg", "x")
    gut = {"neue_themen": [{"ref": "T1", "titel": "A", "quelle": "foto", "bloecke": []}]}
    m = FakeModell(jsons=[{"neue_themen": [{"titel": "ohne ref"}]}, gut])
    pl = Pipeline(p, modell=m)
    pl.foto_status("001.jpg", "kontrolliert")
    pl.generieren()
    assert "Deine letzte Antwort war ungültig" in m.prompts[1]          # 2. Versuch (danach ggf. Nachfordern)
    assert p.inhalt().themen[0].titel == "A"


def test_fotos_ergaenzen_aendert_bestand_nicht(projekte):
    p = Projekt.anlegen("Ergänzen")
    shutil.copy(FIX / "fotos" / "001.jpg", p.fotos / "001.jpg")
    from genut.schema import Dokument
    doc = Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8"))
    p.inhalt_speichern(doc)
    m0 = p.meta()
    from genut.schema import FotoEintrag
    m0.fotos.append(FotoEintrag(datei="001.jpg", original="alt.jpg", status="verarbeitet"))
    p.meta_speichern(m0)
    Pipeline(p).pruefen_bauen()
    vorher = {i: el.model_dump_json() for i, el in elemente(p.inhalt()).items()}

    neu = fotos_hinzufuegen(p, [("neu.png", (FIX / "fotos" / "001.jpg").read_bytes())])
    assert neu[0].datei == "002.jpg"
    patch = {"neue_bloecke": [{"thema_id": "t-00000002", "block": {"typ": "definition", "quelle": "foto", "foto": "002.jpg", "begriff": "Bogen", "md": "Kurvenstück"}}]}
    m = FakeModell(texte=["Bogen = Kurvenstück"], jsons=[patch])
    pl = Pipeline(p, modell=m)
    assert pl.transkribieren() == ["002.jpg"]            # nur das neue Foto
    pl.foto_status("002.jpg", "kontrolliert")
    pl.generieren()
    assert "t-00000002" in m.prompts[-1]                  # Bestand im Prompt
    nachher = {i: el.model_dump_json() for i, el in elemente(p.inhalt()).items()}
    for i, js in vorher.items():
        assert nachher[i] == js, f"{i} verändert"
    assert len(nachher) == len(vorher) + 1


# ---------- Ereignisse: Plan, Schritte, Details (008) ----------

def ereignisse(p, modell):
    ev = []
    return ev, Pipeline(p, modell=modell, log=lambda typ, **k: ev.append({"typ": typ, **k}))


def verlauf(ev):
    """Plan + Schrittgrenzen als kurze Zeichenfolgen."""
    return [f"{e['nr']}:{e['zustand']}" for e in ev if e["typ"] == "schritt"]


def test_transkribieren_plan_und_ein_schritt_je_foto(projekte):
    p = projekt(projekte)
    ev, pl = ereignisse(p, FakeModell(texte=["# Heft"]))
    pl.transkribieren()
    assert ev[0]["typ"] == "plan" and len(ev[0]["schritte"]) == 1
    assert verlauf(ev) == ["0:laeuft", "0:fertig"]
    assert not any(e["typ"] == "fortschritt" for e in ev)
    # fertig erst nach gespeichertem Transkript und Status
    assert p.transkript("001.jpg").startswith("# Heft") and p.meta().fotos[0].status == "transkribiert"


def test_generieren_reihenfolge_der_ereignisse(projekte):
    p = projekt(projekte)
    p.transkript_speichern("001.jpg", "x")
    patch = {"neue_themen": [{"ref": "T1", "titel": "A", "quelle": "foto", "bloecke": []}]}
    ev, pl = ereignisse(p, FakeModell(jsons=[patch]))
    pl.foto_status("001.jpg", "kontrolliert")
    pl.generieren()
    assert ev[0]["typ"] == "plan" and len(ev[0]["schritte"]) == 3
    assert verlauf(ev) == ["0:laeuft", "0:fertig", "1:laeuft", "1:fertig", "2:laeuft", "2:fertig"]
    assert not any(e["typ"] == "fortschritt" for e in ev)


def test_pruefen_bauen_reihenfolge(projekte):
    p = projekt(projekte)
    from genut.schema import Dokument
    p.inhalt_speichern(Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8")))
    ev, pl = ereignisse(p, None)
    pl.pruefen_bauen()
    assert len(ev[0]["schritte"]) == 2
    assert verlauf(ev) == ["0:laeuft", "0:fertig", "1:laeuft", "1:fertig"]


def test_element_neu_reihenfolge(projekte):
    p = projekt(projekte)
    from genut.schema import Dokument
    p.inhalt_speichern(Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8")))
    doc = p.inhalt()
    k = doc.karten[0]
    antwort = {"karte": {"quelle": "ki", "vorne_md": "Neu?", "hinten_md": "Neu!"}}
    ev, pl = ereignisse(p, FakeModell(jsons=[antwort]))
    pl.element_neu(k.id, "")
    assert ev[0]["typ"] == "plan" and len(ev[0]["schritte"]) == 3
    assert verlauf(ev) == ["0:laeuft", "0:fertig", "1:laeuft", "1:fertig", "2:laeuft", "2:fertig"]


def test_ungueltige_antwort_meldet_detail(projekte):
    p = projekt(projekte)
    p.transkript_speichern("001.jpg", "x")
    gut = {"neue_themen": [{"ref": "T1", "titel": "A", "quelle": "foto", "bloecke": []}]}
    ev, pl = ereignisse(p, FakeModell(jsons=[{"neue_themen": [{"titel": "ohne ref"}]}, gut]))
    pl.foto_status("001.jpg", "kontrolliert")
    pl.generieren()
    d = [e for e in ev if e["typ"] == "detail" and e["text"] == "Antwort unvollständig, neuer Versuch"]
    assert len(d) == 1 and d[0]["art"] == "warnung" and d[0]["nr"] == 0
    assert any(e["typ"] == "log" and "neuer Versuch" in e["text"] for e in ev)  # Logzeile bleibt


def test_korrekturrunden_als_details(projekte):
    p = projekt(projekte)
    patch = {"neue_themen": [{"ref": "T1", "titel": "Fläche", "quelle": "foto",
                              "bloecke": [{"typ": "formel", "quelle": "foto", "tex": r"\int_a^b f\,dx", "spick": True}]}],
             "neue_aufgaben": [{**aufgabe("4/3"), "thema_ref": "T1"}],
             "neue_karten": [{"thema_ref": "T1", "quelle": "ki", "vorne_md": "?", "hinten_md": "!"}]}
    m = FakeModell(texte=["# Heft"], jsons=[patch])
    ev, pl = ereignisse(p, m)
    pl.transkribieren()
    pl.foto_status("001.jpg", "kontrolliert")
    orig = m.json

    def json_mit_id(prompt, schema, bilder):
        if "Fehlerhafte Elemente" in prompt:
            return {"aufgaben": [{"id": p.inhalt().aufgaben[0].id, "aufgabe": aufgabe("8/3")}]}
        return orig(prompt, schema, bilder)

    m.json = json_mit_id
    ev.clear()
    pl.generieren()
    d = [e for e in ev if e["typ"] == "detail" and e["text"].startswith("Korrekturrunde")]
    assert [(e["text"], e["art"], e["nr"]) for e in d] == [("Korrekturrunde 1: 1 Elemente", "info", 1)]


def test_abbruch_vor_ki_aufruf_wird_nicht_geschluckt(projekte):
    import pytest
    from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf
    p = projekt(projekte)
    m = FakeModell(texte=["# Heft"])
    lauf = Lauf()
    lauf.abbruch.set()
    with mit_lauf(lauf), pytest.raises(Abgebrochen):
        Pipeline(p, modell=m).transkribieren()
    assert m.prompts == [] and p.meta().fotos[0].status == "hochgeladen"


# ---------------------------------------------------------------- 012 Nur Markiertes

LEER = {"neue_themen": [{"ref": "T1", "titel": "A", "quelle": "foto", "bloecke": []}]}
MIT = "## Redox\nAufgabe 1\n<mark>\nAufgabe 2\n</mark>\nDie <mark>Konstante</mark> gilt.\n"
OHNE = "## Redox\nAufgabe 1\nAufgabe 2\nDie Konstante gilt.\n"


def projekt_mit_fotos(projekte, transkripte: dict[str, str], markiert=(), kontrolliert=True):
    """Projekt mit Fotos 001, 002, … (Transkripte wie angegeben); `markiert` = Dateien mit Schalter an."""
    p = Projekt.anlegen("Markiert")
    bild = (FIX / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", bild) for i in range(len(transkripte))])
    m = p.meta()
    for f, (datei, md) in zip(m.fotos, transkripte.items()):
        assert f.datei == datei
        p.transkript_speichern(datei, md)
        f.status = "kontrolliert" if kontrolliert else "transkribiert"
        f.nur_markiert = datei in markiert
    p.meta_speichern(m)
    return p


def generiere(p, **kw):
    m = FakeModell(jsons=[LEER])
    Pipeline(p, modell=m).generieren()
    return m.prompts[0]


def test_transkriptions_auftrag_enthaelt_die_markierungsregel(projekte):
    p = projekt(projekte)
    m = FakeModell(texte=["# Heft"])
    Pipeline(p, modell=m).transkribieren()
    assert len(m.prompts) == 1                       # SC-004: weiterhin ein Aufruf je Foto
    prompt = m.prompts[0]
    assert "<mark>" in prompt and "</mark>" in prompt
    assert "Unterstrichene Überschriften sind **keine** Markierung" in prompt
    assert "8. Gib **nur** das Markdown aus" in prompt


def test_neu_transkribieren_laesst_den_schalter(projekte):
    p = projekt(projekte)
    m = p.meta()
    m.fotos[0].nur_markiert = True
    p.meta_speichern(m)
    Pipeline(p, modell=FakeModell(texte=["# Heft\n<mark>x</mark>"])).transkribieren(dateien=["001.jpg"])
    assert p.meta().fotos[0].nur_markiert is True and p.meta().fotos[0].status == "transkribiert"


def test_schalter_an_sendet_kennzeichen_und_regel(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": MIT}, markiert={"001.jpg"})
    prompt = generiere(p)
    assert '<transkript datei="001.jpg" nur_markiert="ja">' in prompt
    assert "<mark>\nAufgabe 2\n</mark>" in prompt and "Die <mark>Konstante</mark> gilt." in prompt
    assert "### Nur Markiertes" in prompt and prompt.count("### Nur Markiertes") == 1


def test_schalter_aus_ist_zeichengleich_mit_kennzeichenfreiem_transkript(projekte):
    """SC-002: Schalter aus = keine Wirkung, der Auftrag gleicht dem für ein Transkript ohne Kennzeichen."""
    mit = generiere(projekt_mit_fotos(projekte, {"001.jpg": MIT}))
    ohne = generiere(projekt_mit_fotos(projekte, {"001.jpg": OHNE}))
    assert mit == ohne
    assert "<mark>" not in mit.split("## Neue Transkripte")[1].split("## Bestehender Inhalt")[0]
    assert "### Nur Markiertes" not in mit and "nur_markiert" not in mit


def test_schalter_an_ohne_kennzeichen_wirkt_nicht(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": OHNE}, markiert={"001.jpg"})
    prompt = generiere(p)
    assert prompt == generiere(projekt_mit_fotos(projekte, {"001.jpg": OHNE}))
    assert "nur_markiert" not in prompt


def test_gemischt_ein_tag_mit_attribut_regel_einmal(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": MIT, "002.jpg": MIT}, markiert={"001.jpg"})
    prompt = generiere(p)
    assert prompt.count('nur_markiert="ja">') == 1 and '<transkript datei="001.jpg" nur_markiert="ja">' in prompt
    assert '<transkript datei="002.jpg">' in prompt
    zwei = prompt.split('<transkript datei="002.jpg">')[1].split("</transkript>")[0]
    assert "<mark>" not in zwei and "Aufgabe 2" in zwei
    assert prompt.count("### Nur Markiertes") == 1


def test_nichts_uebrig_foto_fehlt_wird_aber_verarbeitet(projekte):
    abgewaehlt = "## Redox\n<mark>Wichtig</mark>\n## Säuren\nText\n"
    p = projekt_mit_fotos(projekte, {"001.jpg": abgewaehlt, "002.jpg": "## Basen\nNormal\n"}, markiert={"001.jpg"})
    m = p.meta()
    m.fotos[0].ausgeschlossen = ["Redox"]
    p.meta_speichern(m)
    prompt = generiere(p)
    assert 'datei="001.jpg"' not in prompt and 'datei="002.jpg"' in prompt and "### Nur Markiertes" not in prompt
    assert [f.status for f in p.meta().fotos] == ["verarbeitet", "verarbeitet"]


def test_nur_nichts_uebrig_bricht_ab_ohne_aenderung(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": "## Redox\n<mark>Wichtig</mark>\n"}, markiert={"001.jpg"})
    m = p.meta()
    m.fotos[0].ausgeschlossen = ["Redox"]
    p.meta_speichern(m)
    vorher = (p.inhalt_pfad.read_bytes() if p.inhalt_pfad.exists() else None)
    modell = FakeModell(jsons=[LEER])
    with pytest.raises(ValueError, match="alle Markierungen sind abgewählt"):
        Pipeline(p, modell=modell).generieren()
    assert modell.prompts == []
    assert p.meta().fotos[0].status == "kontrolliert"
    assert (p.inhalt_pfad.read_bytes() if p.inhalt_pfad.exists() else None) == vorher


def test_nachfordern_enthaelt_dieselbe_regel(projekte):
    from tests.test_nachfordern import thema
    p = projekt_mit_fotos(projekte, {"001.jpg": MIT}, markiert={"001.jpg"})
    m = p.meta()
    m.einstellungen.quiz_pro_thema = 2
    p.meta_speichern(m)
    modell = FakeModell(jsons=[{"neue_themen": [thema()]}, {}])
    Pipeline(p, modell=modell).generieren()
    assert len(modell.prompts) == 2 and "## Auftrag: Fehlende Inhalte nachliefern" in modell.prompts[1]
    for prompt in modell.prompts:
        assert '<transkript datei="001.jpg" nur_markiert="ja">' in prompt and "### Nur Markiertes" in prompt


def test_ergaenzen_mit_nur_markiert_hat_den_zusatz(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": MIT}, markiert={"001.jpg"})
    m = FakeModell(jsons=[LEER])
    Pipeline(p, modell=m).ergaenzen("Bitte Aufgabe 1 auch")
    assert "Ausnahme zu „Nur Markiertes“" in m.prompts[0] and "Bitte Aufgabe 1 auch" in m.prompts[0]
    p2 = projekt_mit_fotos(projekte, {"001.jpg": MIT})
    m2 = FakeModell(jsons=[LEER])
    Pipeline(p2, modell=m2).ergaenzen("Bitte Aufgabe 1 auch")
    assert "Ausnahme zu „Nur Markiertes“" not in m2.prompts[0] and "<mark>" not in m2.prompts[0].split("## Neue Transkripte")[1].split("## Bestehender")[0]


def test_ergaenzen_laesst_nichts_foto_weg(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": "## Redox\n<mark>W</mark>\n", "002.jpg": "## Basen\nNormal\n"},
                          markiert={"001.jpg"})
    m = p.meta()
    m.fotos[0].ausgeschlossen = ["Redox"]
    p.meta_speichern(m)
    modell = FakeModell(jsons=[LEER])
    Pipeline(p, modell=modell).ergaenzen("etwas")
    assert 'datei="001.jpg"' not in modell.prompts[0] and 'datei="002.jpg"' in modell.prompts[0]


def test_dokument_mit_getipptem_kennzeichen_wird_bereinigt(projekte):
    p = projekt_mit_fotos(projekte, {"001.jpg": "# Dok\nEin <mark>Wort</mark> hier\n"})
    m = p.meta()
    m.fotos[0].art = "dokument"
    m.fotos[0].nur_markiert = True            # bei Dokumenten ohne Wirkung
    p.meta_speichern(m)
    prompt = generiere(p)
    assert "Ein Wort hier" in prompt and "<mark>" not in prompt.split("## Neue Transkripte")[1].split("## Bestehender")[0]
    assert "nur_markiert" not in prompt


# ---------- Lernseite ganz neu erzeugen ----------

def _mit_seite(projekte):
    from genut.schema import Dokument
    p = projekt_mit_fotos(projekte, {"001.jpg": "Alter Text", "002.jpg": "Zweiter"})
    m = p.meta()
    m.fotos[0].status = "verarbeitet"
    p.meta_speichern(m)
    p.inhalt_speichern(Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8")))
    return p


def test_ganz_neu_nimmt_alle_texte_und_nicht_den_bestand(projekte):
    p = _mit_seite(projekte)
    m = FakeModell(jsons=[LEER])
    Pipeline(p, modell=m).generieren(neu=True)
    assert "Alter Text" in m.prompts[0] and "Zweiter" in m.prompts[0] and "t-00000002" not in m.prompts[0]
    assert "t-00000002" not in elemente(p.inhalt()) and "t-00000002" not in {t.id for t in p.inhalt().themen}
    assert list((p.ordner / "verlauf").glob("inhalt.*.json"))      # die alte Fassung ist noch da


def test_ganz_neu_scheitert_und_die_alte_seite_bleibt(projekte):
    p = _mit_seite(projekte)
    vorher = p.inhalt_pfad.read_bytes()

    class Kaputt(FakeModell):
        def json(self, prompt, schema, bilder):
            raise RuntimeError("weg")
    with pytest.raises(RuntimeError), p.sicherung():
        Pipeline(p, modell=Kaputt()).generieren(neu=True)
    assert p.inhalt_pfad.read_bytes() == vorher and p.meta().fotos[1].status == "kontrolliert"
