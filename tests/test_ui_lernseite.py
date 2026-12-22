"""Lernseite im Browser: Karteikarten, Hell/Dunkel über Seiten hinweg, Kopfzeile, Spickzettel (Bot-Test Runde 2)."""
import http.server
import threading
from functools import partial

import pytest

from genut.pipeline import Pipeline
from tests import shot


@pytest.fixture
def adresse(projekt_mit_inhalt, tmp_path):
    p = projekt_mit_inhalt
    Pipeline(p).pruefen_bauen()
    (p.ausgabe.parent / "zweite.html").write_bytes(p.ausgabe.read_bytes().replace(p.slug.encode(), b"anderes-projekt"))

    class Still(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(Still, directory=str(p.ausgabe.parent)))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()
    s.server_close()


@pytest.fixture
def pg(adresse):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shot.browser_pfad(), args=["--no-sandbox"])
        seite = b.new_page(viewport={"width": 1000, "height": 800})
        fehler = []
        seite.on("pageerror", lambda e: fehler.append(str(e)))
        seite.goto(f"{adresse}/index.html")
        yield seite
        b.close()
        assert not fehler


def test_karten_abschluss_und_von_vorn(pg):
    pg.evaluate("location.hash = 'karten'")
    pg.wait_for_selector("#cardOk")
    n = pg.locator("#cardBank .fc").count()
    assert n
    for i in range(n):
        pg.click("#cardOk")
    assert "Geschafft" in pg.inner_text("#cardFront") and pg.is_hidden("#cardOk")
    assert pg.inner_text("#cardKnown") == f"{n} gewusst"
    assert pg.evaluate("getComputedStyle(document.querySelector('#flash .front .hint')).visibility") == "hidden"
    pg.click("#flash")   # hinter dem Abschluss liegt keine Rückseite
    assert not pg.evaluate("document.querySelector('#flash').classList.contains('flipped')")
    pg.click("#cardAgain")
    assert pg.inner_text("#cardKnown") == "0 gewusst" and pg.is_visible("#cardOk")
    for i in range(n):
        assert pg.inner_text("#cardKnown") == f"{i} gewusst"
        pg.click("#cardOk")
    assert "Geschafft" in pg.inner_text("#cardFront")
    pg.reload()   # alles gewusst: nach dem Neuladen steht der Abschluss da, nicht „1 / 5 · 5 gewusst“
    pg.evaluate("location.hash = 'karten'")
    assert "Geschafft" in pg.inner_text("#cardFront") and pg.inner_text("#cardAgain") == "Von vorn"


def test_hell_dunkel_gilt_fuer_die_naechste_seite(pg, adresse):
    pg.click("#themeBtn")   # Auto → Hell
    pg.click("#themeBtn")   # → Dunkel
    pg.goto(f"{adresse}/zweite.html")
    assert pg.evaluate("document.documentElement.dataset.theme") == "dark"
    pg.click("#themeBtn")   # → Auto
    pg.goto(f"{adresse}/index.html")
    assert pg.evaluate("document.documentElement.dataset.theme") is None


@pytest.mark.parametrize("breite", [360, 390, 700, 768, 899, 900, 1023, 1280])
def test_kopfzeile_passt(pg, breite):
    pg.set_viewport_size({"width": breite, "height": 800})
    assert pg.evaluate("document.documentElement.scrollWidth") <= breite
    for titel in ("Integralrechnung", "Reaktionen und Moleküle", "Umsatzsteuer und Kalkulation"):
        assert pg.evaluate("""titel => { const t = document.querySelector('.topbar .brand-t'); t.textContent = titel;
            return t.scrollWidth <= t.clientWidth && t.scrollHeight <= t.clientHeight + 1 }""", titel), titel
