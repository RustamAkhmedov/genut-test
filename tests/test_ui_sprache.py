"""Sprache der Oberfläche im Browser (Feature 017, T012 und T013).

Probe-Sprache: Jeder Text steht in ⟦…⟧. Was ohne Klammern sichtbar ist, lief nicht durch `t()` und bliebe auf Englisch deutsch.
Dazu der Umschalter: ohne `ENGLISCH_FERTIG` nirgends, mit `GENUT_ENGLISCH=1` im ersten Fenster und unter „Aussehen“."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from tests.conftest import FIX
from tests.test_tool_ui import _api, _kein_querscroll, _tool_server

PROBE_JS = Path(__file__).with_name("probesprache.js")
# Eigene Namen, Marken, Dateien und Kürzel von Fächern sind keine Texte von genUt
ERLAUBT = re.compile(r"""^\W*(genUt|Claude|Gemini|Ollama|GitHub|English|Deutsch|Sprache\ /\ Language|Schularbeit\ Jänner|Alpha\ Test|Zellen
    |Integrale|Test\ Integral|Bestimmtes\ Integral|Bogenlänge|Oberstufe|\d+\.jpg|[A-ZÄÖÜ]{3,5}|\S+\.(toml|html|pdf|zip|json)
    |v?\d[\w.+-]*|(\S+/)+\S*|Physik|Chemie|Hauptsatz\ der\ Differential-\ und\ Integralrechnung)\W*$""", re.X)


# fertig, wenn keine Anfrage mehr läuft und sich 250 ms nichts ändert
ZAEHLER = """(() => { const alt = window.fetch; window.__offen = 0;
    window.fetch = (...a) => { window.__offen++; return alt(...a).finally(() => { window.__offen--; }); }; })();"""
RUHE = """() => new Promise((fertig) => { let uhr;
    const neu = () => { clearTimeout(uhr); uhr = setTimeout(() => { if (window.__offen) { neu(); return; } b.disconnect(); fertig(); }, 250); };
    const b = new MutationObserver(neu); b.observe(document.body, { childList: true, subtree: true, attributes: true }); neu(); })"""


@pytest.fixture
def pw():
    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        yield b
        b.close()


def _projekt_fuellen(ordner: Path, slug: str) -> None:
    """Fertiges Projekt mit einem Foto je Zustand."""
    from genut.projekt import Projekt
    from genut.schema import Dokument, FotoEintrag

    p = Projekt.laden(slug)
    m = p.meta()
    for nr, status in enumerate(("hochgeladen", "transkribiert", "kontrolliert", "verarbeitet"), 1):
        shutil.copy(FIX / "fotos" / "001.jpg", p.fotos / f"00{nr}.jpg")
        m.fotos.append(FotoEintrag(datei=f"00{nr}.jpg", original=f"00{nr}.jpg", status=status))
        if nr > 1:
            p.transkript_speichern(f"00{nr}.jpg", "<!-- 001.jpg -->\n")
    p.meta_speichern(m)
    p.inhalt_speichern(Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("breite", [360, 1280])
def test_jeder_text_laeuft_durch_t(tmp_path, monkeypatch, pw, breite):
    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, _, projekte):
        voll, leer = projekte[0]["slug"], projekte[1]["slug"]
        _projekt_fuellen(tmp_path / "projekte", voll)
        _api(basis, "POST", f"/projekte/{voll}/neu_bauen")   # sonst zeigt die Vorschau nur den Leerhinweis
        funde: dict[tuple[str, str], str] = {}
        ktx = pw.new_context(viewport={"width": breite, "height": 800}, color_scheme="light")
        ktx.set_default_timeout(8000)

        def fund(quelle, zeile):
            if quelle["frame"] != quelle["page"].main_frame:   # die Lernseite in der Vorschau: test_lernseite_sprache.py
                return
            text, art, weg, wo = json.loads(zeile)
            if not ERLAUBT.match(text):
                funde.setdefault((text, art), f"{wo} {weg}")

        ktx.expose_binding("__fund", fund)
        ktx.add_init_script(path=str(PROBE_JS))
        ktx.add_init_script(ZAEHLER)
        pg = ktx.new_page()
        fehler = []
        pg.on("pageerror", lambda e: fehler.append(str(e)))
        pg.goto(basis + "/ui/")
        pg.wait_for_selector(".karte.projekt")

        def ansehen():
            pg.evaluate(RUHE)
            pg.evaluate("window.__probe()")
            _kein_querscroll(pg)

        def dialog(knopf: str, danach=None):
            pg.click(knopf)
            pg.wait_for_selector("dialog[open]")
            if danach:
                danach()
            ansehen()
            pg.keyboard.press("Escape")
            pg.wait_for_function("!document.querySelector('dialog[open]')")

        ansehen()
        dialog("#neuBtn", lambda: pg.evaluate("document.querySelectorAll('dialog[open] details').forEach(d => d.open = true)"))
        ziele = [f"#/p/{s}/{t}" for s in (voll, leer) for t in ("fotos", "transkripte", "generieren", "vorschau", "formelsammlung", "arbeitsblatt", "export")]
        ziele += [f"#/einstellungen/{b}" for b in ("ki", "faecher", "aussehen", "standards", "daten")]
        ziele += ["#/lernplan", "#/wiederholung", "#/unterricht", "#/verbinden", "#/p/gibt-es-nicht/fotos"]
        for ziel in ziele:
            pg.evaluate("h => { location.hash = h; }", ziel)
            ansehen()
            if ziel == f"#/p/{voll}/fotos":
                dialog("#einstBtn")
                dialog("#delBtn")
            if ziel == f"#/p/{voll}/vorschau":
                assert pg.locator("iframe").count() == 1
            if ziel == "#/einstellungen/aussehen":
                assert pg.locator(".einst-aussehen").count() >= 4
        # Fehler vom Server kommen als fertiger Satz
        for methode, pfad, daten in (("GET", "/projekte/gibt-es-nicht", None), ("POST", f"/projekte/{leer}/formelsammlung", {}),
                                     ("POST", "/projekte", {"name": "   "}), ("POST", "/gruppen", {"name": ""})):
            satz = pg.evaluate("""async ([m, p, d]) => { const r = await fetch('/api' + p, { method: m, body: d ? JSON.stringify(d) : null,
                headers: { 'X-Genut': '1', 'Content-Type': 'application/json' } }); return [r.status, (await r.json()).detail]; }""", [methode, pfad, daten])
            assert satz[0] >= 400 and str(satz[1]).startswith("⟦"), (pfad, satz)
        assert fehler == []
        assert not funde, "\n".join(f"{t!r} ({a}) {w}" for (t, a), w in funde.items())


# ---------------------------------------------------------------- Umschalter

def test_umschalter_bleibt_versteckt(tmp_path, monkeypatch, pw):
    """Bis Englisch fertig ist, ist nirgends etwas davon zu sehen."""
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, *_):
        pg = pw.new_page()
        pg.goto(basis + "/ui/#/einstellungen/aussehen")
        pg.wait_for_selector(".einst-aussehen")
        assert pg.get_by_text("English").count() == 0
        pg.goto(basis + "/ui/#/")
        pg.click("#neuBtn")
        pg.wait_for_selector("dialog[open]")
        assert pg.locator("dialog[open] select[name=sprache]").count() == 0
        pg.evaluate("fetch('/api/projekte')")


def test_umschalten_und_sprache_des_projekts(tmp_path, monkeypatch, pw):
    monkeypatch.setenv("GENUT_ENGLISCH", "1")
    monkeypatch.delenv("GENUT_SPRACHE")
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, _, projekte):
        _api(basis, "PATCH", "/einstellungen", {"app.sprache": "de"})
        ktx = pw.new_context(viewport={"width": 360, "height": 800}, locale="de-AT")
        pg = ktx.new_page()
        pg.goto(basis + "/ui/#/einstellungen/aussehen")
        pg.wait_for_selector(".einst-aussehen")
        assert pg.evaluate("document.documentElement.lang") == "de"
        with pg.expect_navigation():
            pg.get_by_text("English", exact=True).click()
        pg.wait_for_selector(".einst-aussehen")
        assert pg.evaluate("document.documentElement.lang") == "en"
        _kein_querscroll(pg)
        assert _api(basis, "GET", "/einstellungen")["werte"]["app.sprache"] == "en"
        # Neues Projekt schlägt die Sprache der App vor, bestehende behalten ihre
        pg.goto(basis + "/ui/#/")
        pg.click("#neuBtn")
        pg.wait_for_selector("dialog[open] select[name=sprache]", state="attached")
        assert pg.locator("dialog[open] select[name=sprache]").input_value() == "en"
        assert _api(basis, "GET", f"/projekte/{projekte[0]['slug']}")["sprache"] == "de"
