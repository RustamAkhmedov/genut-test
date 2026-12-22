import re

from genut.pruefer import elemente, pruefe
from genut.render.renderer import html_bauen, md, rendern
from tests.conftest import FIX


def test_md_schuetzt_tex():
    out = str(md(r"a_b und \(x_1 * y_2\) und **fett**"))
    assert r"\(x_1 * y_2\)" in out and "<strong>fett</strong>" in out


def test_md_escaped_html():
    assert "<script>" not in str(md("<script>alert(1)</script>"))


def test_html_enthaelt_alles(doc):
    pruefe(doc, set(elemente(doc)), FIX / "fotos")
    h = html_bauen(doc, FIX / "fotos", "integral")
    for i in ("v-start", "v-aufgaben", "v-karten", "v-spick", "v-thema-t-00000001"):
        assert f'id="{i}"' in h
    assert "data:image/webp;base64," in h                      # bild-Ausschnitt eingebettet
    assert 'data-graph="b-00000003"' in h                       # Graph mit geprüftem JS
    assert 'data-graph="b-00000014"' not in h                   # kaputter Graph nicht
    assert "⚠ Konnte nicht bestätigt werden" in h               # fehler-Kasten
    assert "✓ geprüft" in h and "⚠ ungeprüft" in h
    spick = h.split('id="v-spick"')[1]
    assert spick.count('class="blk ') == sum(1 for t in doc.themen for b in t.bloecke if b.spick)
    assert "<script src=" not in h and not re.search(r"<link(?![^>]*href=\"data:)", h)  # offline


def test_rendern_offline(doc, tmp_path):
    doc.karten = [k for k in doc.karten if k.id != "k-00000008"]  # absichtlich kaputtes TeX
    pruefe(doc, set(elemente(doc)), FIX / "fotos")
    ziel = tmp_path / "index.html"
    info = rendern(doc, FIX / "fotos", "integral", ziel)
    h = ziel.read_text(encoding="utf-8")
    assert info["bytes"] < 3 * 1024 * 1024
    assert "mjx-container" in h
    assert not re.search(r"\\\(", h.split("<script")[0])  # alle Inline-Formeln vorgerendert
    assert not re.search(r"https?://(?!www\.w3\.org)", h.replace("http://www.w3.org", ""))


def test_seite_im_browser(doc, tmp_path):
    """375/1280 px, hell/dunkel: kein Overflow, keine JS-Fehler, Schieberegler, Fortschritt (offline)."""
    import pytest

    shot = pytest.importorskip("tests.shot")
    if shot.browser_pfad() is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    pruefe(doc, set(elemente(doc)), FIX / "fotos")
    ziel = tmp_path / "index.html"
    rendern(doc, FIX / "fotos", "integral", ziel)
    assert shot.pruefen(ziel) == []


def test_tex_sonderzeichen_nicht_doppelt_escaped():
    """Formeln mit <, > und & (Ungleichungen, Matrizen, Reaktionspfeile) dürfen nur einfach escaped sein."""
    from genut.schema import Dokument
    doc = Dokument.model_validate({"projekt": {"titel": "T", "fach": "chemie"}, "themen": [{"id": "t-1", "titel": "A", "quelle": "ki", "bloecke": [
        {"id": "b-1", "typ": "formel", "quelle": "ki", "tex": "a < b \\\\ \\begin{pmatrix} 1 & 2 \\end{pmatrix}"},
        {"id": "b-2", "typ": "reaktion", "quelle": "ki", "gleichung": "2H2 + O2 -> 2H2O"}]}]})
    h = html_bauen(doc, None, "t")
    assert "&amp;lt;" not in h and "&amp;gt;" not in h and "&amp;amp;" not in h
    assert "a &lt; b" in h and "1 &amp; 2" in h and "-&gt; 2H2O" in h


def test_datenblock_der_seite_ohne_kleiner_zeichen(doc):
    import json
    import re

    from genut.render.renderer import html_bauen
    from genut.schema import GraphBlock

    g = next(b for t in doc.themen for b in t.bloecke if isinstance(b, GraphBlock))
    g.graph.funktionen[0].label = "<!--<script>"
    for f in g.graph.funktionen:
        f.ausdruck_js = "x"
    html = html_bauen(doc, None, "test", None)
    block = re.search(r'id="genutDaten"[^>]*>(.*?)</script>', html, re.S).group(1)
    assert "<" not in block
    assert "<!--<script>" in json.dumps(json.loads(block), ensure_ascii=False)


# ---------- Farbschema der Lernseite (Feature 010, US5) ----------

def _schema_im_kopf(h: str) -> str:
    return re.search(r'<html[^>]*data-schema="([^"]*)"', h).group(1)


def test_seite_startschema_projektwahl_und_standard(doc, tmp_path, monkeypatch):
    from genut import config
    monkeypatch.setattr(config, "laden", lambda: {"aussehen": {"lernseiten": "ozean"}})
    monkeypatch.setattr("genut.render.renderer.laden", config.laden)
    assert _schema_im_kopf(html_bauen(doc, None, "t", None, "wald")) == "wald"        # Projektwahl
    assert _schema_im_kopf(html_bauen(doc, None, "t", None, "standard")) == "ozean"   # globaler Standard
    assert _schema_im_kopf(html_bauen(doc, None, "t", None, "unbekannt")) == "ozean"  # ungültig → Standard
    monkeypatch.setattr("genut.render.renderer.laden", lambda: {"aussehen": {"lernseiten": "quatsch"}})
    assert _schema_im_kopf(html_bauen(doc, None, "t", None, "standard")) == "fach"    # nichts Gültiges → fach


def test_seite_enthaelt_alle_schemata_ohne_externe_verweise(doc):
    from genut import farbschemata
    h = html_bauen(doc, None, "t", None, "wald")
    for k in farbschemata.KENNUNGEN:
        assert f'<option value="{k}"' in h
        if k not in ("terrakotta", "fach"):
            assert f':root[data-schema="{k}"]' in h
    assert 'id="schemaWahl"' in h and "--rand-feld" in h
    # keine Verweise auf Stylesheets/Skripte von außen (Constitution IV)
    assert not re.search(r'<link[^>]+rel="stylesheet"', h)
    assert not re.search(r'<script[^>]+src=', h)
    assert not re.search(r'(?:href|src)="https?://', h)
    # Farben stehen nur noch einmal im Dokument (aus farbschemata), nicht mehr zusätzlich in seite.css
    assert h.count(":root[data-profil=") == 0


def test_seite_groessenzuwachs_der_schemata_klein(doc):
    from genut import farbschemata
    assert len(farbschemata.css().encode()) <= 12 * 1024      # SC-004


def test_pages_index_nutzt_standardschema(monkeypatch):
    from genut.render import pages_index
    monkeypatch.setattr(pages_index, "laden", lambda: {"aussehen": {"lernseiten": "graphit"}})
    h = pages_index.index_html([{"slug": "a", "titel": "A"}])
    assert 'data-schema="graphit"' in h and "<select" not in h


def test_diagramm_folgt_dem_schema_original_bleibt(doc, tmp_path):
    """Beim Einbetten werden Terrakotta-Farben zu var(--…); die gespeicherten SVGs im Projekt bleiben unverändert."""
    from genut.render.renderer import diagramm_hash
    from genut.schema import DiagrammBlock

    mermaid = "flowchart LR\n  A --> B"
    d = tmp_path / "diagramme"
    d.mkdir()
    h = diagramm_hash(mermaid)
    hell = (FIX.parent / "diagramm_hell.svg").read_text(encoding="utf-8")
    dunkel = (FIX.parent / "diagramm_dunkel.svg").read_text(encoding="utf-8")
    (d / f"{h}-hell.svg").write_text(hell, encoding="utf-8")
    (d / f"{h}-dunkel.svg").write_text(dunkel, encoding="utf-8")
    doc.themen[0].bloecke.append(DiagrammBlock(id="b-dg000001", typ="diagramm", quelle="ki", mermaid=mermaid))
    seite = html_bauen(doc, None, "t", d)
    assert "var(--accent" in seite
    assert (d / f"{h}-hell.svg").read_text(encoding="utf-8") == hell
    assert (d / f"{h}-dunkel.svg").read_text(encoding="utf-8") == dunkel


# ---------- Profil „Wirtschaft“: Buchungssatz und Kalkulation (Feature 014, T016) ----------

def _wirtschaft_doc():
    from pathlib import Path

    from genut.schema import Dokument
    return Dokument.model_validate_json((Path(__file__).parent / "fixtures" / "wirtschaft" / "inhalt.json").read_text(encoding="utf-8"))


def test_wirtschaft_blocke_im_html():
    doc = _wirtschaft_doc()
    pruefe(doc, set(elemente(doc)))
    h = html_bauen(doc, None, "wirtschaft")
    assert 'data-profil="wirtschaft"' in h
    # Buchungssatz: Soll links, „an“, Haben rechts; Beträge und Konten stehen als Text da
    satz = h.split('id="el-b-00000702"')[1].split('id="el-b-00000703"')[0]
    assert 'class="formel buchung"' in satz and "✓ geprüft" in satz and "ER 2026/014" in satz
    assert satz.index("5010 Handelswareneinsatz") < satz.index('class="bs-an"') < satz.index("3300 Verbindlichkeiten")
    assert '<span class="bs-betrag">1200,00</span>' in satz and '<div class="bs-kopf">Soll</div>' in satz and '<div class="bs-kopf">Haben</div>' in satz
    # Kalkulation: Ergebniszeile hervorgehoben, Prozent- und Rechenweg-Spalte nur, wenn es etwas gibt
    kalk = h.split('id="el-b-00000704"')[1].split('id="el-b-00000705"')[0]
    assert kalk.count('class="kalk-erg"') == 1 and "Nettoverkaufspreis" in kalk and "Rechenweg" in kalk and ">%<" in kalk
    # Soll ≠ Haben: Fehlerkasten statt Häkchen
    falsch = h.split('id="el-b-00000705"')[1]
    assert "Konnte nicht bestätigt werden" in falsch and "Differenz 10,00" in falsch
    assert "✓ geprüft" not in falsch.split("</figure>")[0]


def test_kalkulation_ohne_prozent_und_rechenweg_hat_nur_zwei_spalten():
    from genut.schema import Dokument
    doc = Dokument.model_validate({"projekt": {"titel": "T", "fach": "rechnungswesen"}, "themen": [
        {"id": "t-1", "titel": "A", "quelle": "ki", "bloecke": [
            {"id": "b-1", "typ": "kalkulation", "quelle": "ki", "titel": "Kurz", "zeilen": [
                {"bezeichnung": "Netto", "betrag": "10,00"}, {"bezeichnung": "Brutto", "betrag": "12,00", "ergebnis": True}]}]}]})
    h = html_bauen(doc, None, "t")
    tabelle = h.split('class="kalk-t"')[1].split("</table>")[0]
    assert tabelle.count("<th ") == 2 + 2 and "Rechenweg" not in tabelle and ">%<" not in tabelle   # Kopf: Position, Betrag + 2 Zeilenköpfe


def test_wirtschaft_seite_im_browser_handy_hell_dunkel(tmp_path):
    """Lange Konten und Rechenwege: die Seite scrollt nie waagrecht, nur die Tabelle im Block; Akzent hell/dunkel."""
    import pytest

    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    doc = _wirtschaft_doc()
    lang = "Verbindlichkeiten aus Lieferungen und Leistungen gegenüber inländischen Lieferanten (Unterkonto 3300/17)"
    doc.themen[0].bloecke[1].haben[0].konto = lang
    doc.themen[0].bloecke[3].zeilen[1].rechenweg = "Bezugspreis 100,00 mal Handlungskostenzuschlag von 25 Prozent laut Kalkulationsschema"
    pruefe(doc, set(elemente(doc)))
    ziel = tmp_path / "index.html"
    rendern(doc, None, "wirtschaft", ziel)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        for modus, akzent in (("light", "#8e3b4a"), ("dark", "#e0929f")):
            pg = b.new_page(viewport={"width": 375, "height": 800}, color_scheme=modus)
            pg.goto(ziel.as_uri() + "#thema-t-00000701")
            assert pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == akzent
            assert pg.evaluate("document.documentElement.scrollWidth") <= 375, modus
            assert pg.evaluate("document.querySelectorAll('#el-b-00000702 .bs-wrap, #el-b-00000704 .tbl-wrap').length") == 2
            # Kalkulation: die Tabelle ist breiter als ihr Block und scrollt dort
            assert pg.evaluate("(() => { const w = document.querySelector('#el-b-00000704 .tbl-wrap'); return w.scrollWidth > w.clientWidth; })()")
            pg.close()
        b.close()
