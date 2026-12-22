"""Lernseite im Browser: Texte aus importierten Projekten dürfen nie als HTML in der Seite landen."""
import pytest

from genut.render.renderer import html_bauen, rendern
from genut.schema import Frage

# Als Entity geschrieben: Der Filter `striptags` im Template macht daraus wieder echtes HTML
BOSE = "Thema &lt;img src=x onerror=\"window.__eingeschleust=1\"&gt;"


def test_quiz_zeigt_thementitel_nur_als_text(doc, tmp_path):
    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    doc.themen[0].titel = BOSE
    doc.quiz = [Frage(id="q-1", thema_id=doc.themen[0].id, quelle="ki", art="wahrfalsch",
                      frage_md="Stimmt das?", wahr=True, erklaerung_md="Ja.")]
    ziel = tmp_path / "index.html"
    rendern(doc, None, "test", ziel)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto(ziel.as_uri() + "#quiz")
        pg.wait_for_selector("#quizKarte .qz-top")
        pg.wait_for_timeout(500)
        assert pg.evaluate("window.__eingeschleust") is None
        assert pg.evaluate("document.querySelectorAll('#quizKarte img').length") == 0
        assert "<img" in pg.inner_text("#quizKarte .qz-top")  # als Text sichtbar
        b.close()


def test_data_schema_nur_aus_fester_liste(doc):
    """Manipulierte projekt.json (farbschema mit Anführungszeichen/Skript) landet nie im Attribut."""
    import re
    from genut.render.renderer import html_bauen
    from genut.schema import Einstellungen

    h = html_bauen(doc, None, "t", None, '"><script>alert(1)</script>')
    assert re.search(r'<html[^>]*data-schema="(fach|terrakotta|ozean|wald|lavendel|graphit|kontrast)"', h)
    assert '"><script>alert(1)' not in h
    # und schon das Datenmodell macht daraus „standard“
    assert Einstellungen(farbschema='"><script>').farbschema == "standard"


def test_wirtschaft_blocke_zeigen_fremde_texte_nur_als_text(tmp_path):
    """Buchungssatz und Kalkulation (Feature 014): Konto, Betrag, Beleg, Text, Bezeichnung, Prozent, Rechenweg und Titel
    kommen aus importierten Projekten und dürfen nie als HTML oder Skript in der Seite landen."""
    from genut.schema import Dokument

    boese = '<img src=x onerror="window.__eingeschleust=1"><script>window.__eingeschleust=2</script>'
    doc = Dokument.model_validate({"projekt": {"titel": "T", "fach": "rechnungswesen"}, "themen": [
        {"id": "t-1", "titel": "A", "quelle": "ki", "bloecke": [
            {"id": "b-1", "typ": "buchungssatz", "quelle": "ki", "text": boese, "beleg": boese,
             "soll": [{"konto": boese, "betrag": boese}], "haben": [{"konto": boese, "betrag": boese}]},
            {"id": "b-2", "typ": "kalkulation", "quelle": "ki", "titel": boese, "zeilen": [
                {"bezeichnung": boese, "prozent": boese, "betrag": boese, "rechenweg": boese, "ergebnis": True}]}]}]})
    h = html_bauen(doc, None, "t")
    for block in h.split('id="el-b-1"')[1].split('id="v-')[0:1]:
        assert "<img src=x" not in block and "<script>window.__eingeschleust" not in block
        assert "&lt;img src=x" in block and "&lt;script&gt;" in block

    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    ziel = tmp_path / "index.html"
    rendern(doc, None, "t", ziel)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        pg = b.new_page()
        pg.goto(ziel.as_uri() + "#thema-t-1")
        pg.wait_for_timeout(500)
        assert pg.evaluate("window.__eingeschleust") is None
        assert pg.evaluate("document.querySelectorAll('#el-b-1 img, #el-b-2 img, #el-b-1 script, #el-b-2 script').length") == 0
        assert "<img" in pg.inner_text("#el-b-1") and "<img" in pg.inner_text("#el-b-2")   # als Text sichtbar
        b.close()
