"""y-Achse der Graphen (specs/018-finetuning, FR-005): Die Startkurve ist groß zu sehen, die Achse steht beim Schieben."""
import pytest

from genut.pruefer import elemente, pruefe
from genut.render.renderer import html_bauen
from genut.schema import Dokument

shot = pytest.importorskip("tests.shot")


def _g(ausdruck, regler=(), **kw):
    return {"x_min": -1, "x_max": 3, "funktionen": [{"ausdruck": ausdruck, "label": "f"}],
            "parameter": [{"name": n, "min": a, "max": b, "schritt": 0.1, "start": s} for n, a, b, s in regler], **kw}


GRAPHEN = {
    "b-streck": _g("a*x**2", [("a", -2, 2, 1)]),
    "b-flach": _g("a*x**2", [("a", 0, 2, 0)]),             # Startkurve ist die x-Achse
    "b-fest": _g("a*x**2", [("a", -2, 2, 1)], y_min=-20, y_max=20),
    "b-halb": _g("a*x**2", [("a", -2, 2, 1)], y_min=-1),
    "b-klein": _g("a*x**2", [("a", 0.8, 1.2, 1)]),         # alle Stellungen passen ohnehin
    "b-ohne": _g("x**2"),
}

# Oberste und unterste Zeile der Kurve als Anteil der Zeichenfläche (12 px oben, 26 px unten sind Rand)
LAGE = """(plot) => { const cv = plot.querySelector('canvas'), kurve = (""" + shot.KURVE_JS + """)(plot)[0].filter(y => y >= 0);
  const d = cv.width / cv.clientWidth, h = cv.height / d - 38;
  return kurve.length ? [(Math.min(...kurve) / d - 12) / h, (Math.max(...kurve) / d - 12) / h] : null; }"""


@pytest.fixture(scope="module")
def seite(tmp_path_factory):
    if shot.browser_pfad() is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    doc = Dokument.model_validate({
        "projekt": {"titel": "T", "fach": "mathe"}, "aufgaben": [], "karten": [], "quiz": [],
        "themen": [{"id": "t-1", "titel": "A", "quelle": "foto", "bloecke": [
            {"id": i, "typ": "graph", "quelle": "foto", "titel": i, "graph": g} for i, g in GRAPHEN.items()]}]})
    pruefe(doc, set(elemente(doc)))
    datei = tmp_path_factory.mktemp("achse") / "s.html"
    datei.write_text(html_bauen(doc, None, "t"), encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shot.browser_pfad(), args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1000, "height": 900})
        pg.goto(datei.as_uri() + "#thema-t-1")
        pg.wait_for_timeout(200)
        yield pg
        b.close()


def _lage(seite, id_, wert=None):
    plot = seite.query_selector(f".view:not([hidden]) .plot[data-graph='{id_}']")
    plot.scroll_into_view_if_needed()
    if wert is not None:
        plot.query_selector("input[type=range]").evaluate(
            "(e, w) => { e.value = w; e.dispatchEvent(new Event('input', {bubbles: true})); }", str(wert))
    return plot.evaluate(LAGE)


@pytest.mark.parametrize("id_", ["b-streck", "b-klein", "b-ohne", "b-halb"])
def test_startkurve_fuellt_die_haelfte(seite, id_):
    oben, unten = _lage(seite, id_)
    assert unten - oben >= 0.5, (id_, oben, unten)


def test_achse_steht_beim_schieben(seite):
    """Halb so steil heißt halb so hoch: Zöge die Achse mit, bliebe die Kurve gleich groß."""
    oben, unten = _lage(seite, "b-streck", 1)
    oben_halb, unten_halb = _lage(seite, "b-streck", 0.5)
    assert unten_halb == pytest.approx(unten, abs=0.02)                       # Scheitel bleibt auf der x-Achse
    assert unten_halb - oben_halb == pytest.approx((unten - oben) / 2, abs=0.03)
    assert _lage(seite, "b-streck", 1) == pytest.approx([oben, unten], abs=0.01)


def test_flache_startkurve_zeigt_alle_stellungen(seite):
    oben, unten = _lage(seite, "b-flach")
    assert unten - oben < 0.02
    oben, unten = _lage(seite, "b-flach", 2)
    assert unten - oben > 0.7 and oben > 0.02                                 # die steilste Kurve passt ganz hinein


def test_vorgegebene_achse_bleibt(seite):
    oben, unten = _lage(seite, "b-fest")
    assert (oben, unten) == pytest.approx(((20 - 9) / 40, 0.5), abs=0.03)
