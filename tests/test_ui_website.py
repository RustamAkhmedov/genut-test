"""Website im Browser (Feature 015, contracts/website.md Punkt 7 und 8): Breiten, hell/dunkel, ohne JavaScript, Tastatur, Bewegung."""
from __future__ import annotations

import functools
import http.server
import threading
from pathlib import Path

import pytest

from tests import shot

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402

DOCS = Path(__file__).resolve().parents[1] / "docs"
if not (DOCS / "index.html").is_file():
    pytest.skip("docs/ fehlt", allow_module_level=True)
SEITEN = sorted(f.relative_to(DOCS).as_posix() for f in DOCS.rglob("*.html")
                if not f.relative_to(DOCS).as_posix().startswith("schule/") and (f.parent.name != "beispiele" or f.name == "index.html"))


class _Still(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def basis():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Still, directory=str(DOCS)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    pfad = shot.browser_pfad()
    if not pfad:
        pytest.skip("kein Browser")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox", "--disable-gpu"])
        yield b
        b.close()


@pytest.fixture
def seite(browser, basis):
    offen, fehler = [], []

    def neu(pfad="index.html", breite=1280, **extra):
        k = browser.new_context(viewport={"width": breite, "height": 800}, **{"reduced_motion": "reduce", **extra})
        offen.append(k)
        s = k.new_page()
        s.on("pageerror", lambda e: fehler.append(str(e)))
        s.on("request", lambda r: r.url.startswith((basis, "data:")) or fehler.append(f"fremd: {r.url}"))
        s.goto(f"{basis}/{pfad}")
        return s
    yield neu
    for k in offen:
        k.close()
    assert fehler == []


@pytest.mark.parametrize("breite", [320, 375, 1280])
def test_nichts_laeuft_waagrecht_ueber(seite, basis, breite):
    s = seite(breite=breite)
    zu_breit = {}
    for p in SEITEN:
        s.goto(f"{basis}/{p}")
        s.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        ueber = s.evaluate("document.documentElement.scrollWidth - innerWidth")
        if ueber > 0:
            zu_breit[p] = ueber
    assert zu_breit == {}


def test_ziele_am_handy_gross_genug(seite, basis):
    """Knöpfe, Reiter, Menüpunkte, Fragen: mindestens 44 px hoch (Links im Fließtext ausgenommen)."""
    s, klein = seite(breite=375), {}
    for p in SEITEN:
        s.goto(f"{basis}/{p}")
        k = s.evaluate("""() => [...document.querySelectorAll('button, .knopf, summary, input, .liste a, .verzeichnis a')]
            .filter(e => e.offsetParent && e.getBoundingClientRect().height < 43.5).map(e => e.textContent.trim().slice(0, 30) || e.id)""")
        if k:
            klein[p] = k[:4]
    assert klein == {}


def test_ohne_javascript_lesbar(seite):
    s = seite(java_script_enabled=False, breite=375)
    assert s.locator(".systeme .knopf").count() == 3 and s.locator(".systeme .knopf").first.is_visible()
    assert s.get_by_role("link", name="Hilfe", exact=True).first.is_visible()
    assert s.get_by_text("Kontrollieren", exact=True).is_visible()


def test_hilfe_ohne_javascript_und_suche(seite):
    ohne = seite("hilfe.html", java_script_enabled=False)
    assert not ohne.locator("#suche").is_visible() and ohne.locator("[data-suche]").first.is_visible()
    s = seite("hilfe.html")
    alle = s.locator("[data-suche]:visible").count()
    s.fill("#suche", "tageslimit")
    assert 0 < s.locator("[data-suche]:visible").count() < alle / 4
    assert "Eintr" in s.locator("#treffer").inner_text()
    s.fill("#suche", "gibtesnichtxyz")
    assert s.locator("[data-suche]:visible").count() == 0 and "Nichts gefunden" in s.locator("#treffer").inner_text()
    s.fill("#suche", "")
    assert s.locator("[data-suche]:visible").count() == alle


def test_link_auf_ein_problem_klappt_es_auf(seite):
    s = seite("tutorials/gemini.html#p-tageslimit")
    assert s.locator("#p-tageslimit").evaluate("e => e.open") and s.locator("#p-tageslimit ol").is_visible()


def test_szene_mit_der_tastatur(seite):
    s = seite()
    s.focus("#r-lernen")
    s.keyboard.press("ArrowRight")
    assert s.evaluate("document.activeElement.id") == "r-aufgaben"
    assert s.locator("#t-aufgaben").is_visible() and not s.locator("#t-lernen").is_visible()
    for _ in range(3):
        s.locator("#aufdecken").press("Enter")
    assert s.locator("#t-aufgaben").get_by_text("26/3 ≈ 8,667").is_visible() and s.locator("#t-aufgaben .geprueft").is_visible()
    s.focus("#r-aufgaben")
    s.keyboard.press("ArrowRight")
    s.locator(".dreh").press("Enter")
    assert s.locator(".dreh").get_attribute("aria-pressed") == "true"
    s.focus("#r-karten")
    s.keyboard.press("End")
    s.get_by_role("button", name="8/3").press("Enter")
    assert "Stimmt" in s.locator("#antwort").inner_text()


def test_grenze_rechnet_richtig(seite):
    s = seite()
    s.locator("#grenze").evaluate("e => { e.value = 1.5; e.dispatchEvent(new Event('input')) }")
    assert s.locator(".wert-a").inner_text() == "1,125" and s.locator(".wert-b").first.inner_text() in ("1,5", "1.5")


def test_bewegung(seite):
    ruhig = seite()
    assert ruhig.locator(".szene.spielt").count() == 0
    assert ruhig.locator(".demo").evaluate("e => getComputedStyle(e).opacity") == "1"
    s = seite(reduced_motion="no-preference")
    assert s.locator(".szene.spielt").count() == 1
    s.reload()
    assert s.locator(".szene.spielt").count() == 0      # nur einmal je Besuch


def test_menue_am_handy(seite):
    s = seite(breite=375)
    knopf = s.get_by_role("button", name="Menü")
    assert not s.locator("nav a", has_text="Beispiele").first.is_visible()
    knopf.press("Enter")
    assert knopf.get_attribute("aria-expanded") == "true" and s.locator("nav a", has_text="Beispiele").first.is_visible()
    s.keyboard.press("Escape")
    assert knopf.get_attribute("aria-expanded") == "false"


def test_hell_dunkel(seite):
    s = seite(color_scheme="dark")
    farbe = "getComputedStyle(document.body).backgroundColor"
    assert s.evaluate(farbe) == "rgb(26, 25, 22)"
    knopf = s.get_by_role("button", name="Dunkle Ansicht")
    assert knopf.get_attribute("aria-pressed") == "true"
    knopf.click()
    assert s.evaluate(farbe) == "rgb(246, 243, 236)" and knopf.get_attribute("aria-pressed") == "false"
    s.reload()
    assert s.evaluate(farbe) == "rgb(246, 243, 236)"


@pytest.mark.parametrize("agent, system", [("Windows NT 10.0; Win64; x64", "windows"), ("Macintosh; Intel Mac OS X 10_15_7", "macos"), ("X11; Linux x86_64", "linux")])
def test_erkanntes_system_steht_vorne(seite, agent, system):
    s = seite("download.html", user_agent=f"Mozilla/5.0 ({agent}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36")
    assert s.locator(".system").first.get_attribute("data-system") == system
    assert s.locator(".dein:visible").count() == 1


def test_am_handy_steht_der_hinweis(seite):
    s = seite(breite=390, user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Mobile Safari/537.36")
    assert s.locator(".handy").is_visible() and s.locator(".dein:visible").count() == 0


def test_fokus_ist_sichtbar(seite):
    s = seite()
    s.keyboard.press("Tab")
    s.keyboard.press("Tab")
    assert s.evaluate("getComputedStyle(document.activeElement).outlineStyle") != "none"


TEXT_AUF_SCHLAUFE = """() => {
  const rechtecke = [], lauf = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (lauf.nextNode()) {
    const e = lauf.currentNode.parentElement;
    if (!lauf.currentNode.data.trim() || e.closest('.blatt,.demo,.bild,.nochmal,.knopf,script,noscript,svg')) continue;   // eigener Grund
    const r = document.createRange(); r.selectNodeContents(lauf.currentNode);
    for (const b of r.getClientRects()) if (b.width > 1) rechtecke.push([b, lauf.currentNode.data.trim()]);
  }
  const treffer = new Set();
  for (const p of document.querySelectorAll('.schlaufen path')) {
    if (!p.getClientRects().length) continue;
    const m = p.getScreenCTM(), dick = parseFloat(getComputedStyle(p).strokeWidth) * m.a / 2, lang = p.getTotalLength();
    for (let l = 0; l <= lang; l += 12) {
      const q = p.getPointAtLength(l).matrixTransform(m);
      for (const [b, t] of rechtecke) if (q.x > b.left - dick && q.x < b.right + dick && q.y > b.top - dick && q.y < b.bottom + dick) treffer.add(t);
    }
  }
  return [...treffer];
}"""


@pytest.mark.parametrize("pfad", SEITEN)
def test_schlaufen_liegen_nie_hinter_text(seite, pfad):
    s = seite(pfad)
    for breite in (320, 390, 600, 768, 959, 960, 1024, 1100, 1216, 1280, 1440, 1920, 2560):
        s.set_viewport_size({"width": breite, "height": 900})
        assert s.evaluate(TEXT_AUF_SCHLAUFE) == [], breite


def test_schlaufen_sind_angefangen_und_wachsen_beim_scrollen(seite):
    versatz = "parseFloat(getComputedStyle(document.querySelector('.kopf-schlaufen path:last-child')).strokeDashoffset.replace(/[^\\d.]/g, ''))"
    assert seite(reduced_motion="reduce").evaluate(versatz) == 0        # ohne Bewegung: gleich ganz da
    s = seite(reduced_motion="no-preference")
    s.wait_for_timeout(1800)
    anfang = s.evaluate(versatz)
    s.evaluate("scrollTo({top: 200, behavior: 'instant'})")
    s.wait_for_timeout(150)
    mitte = s.evaluate(versatz)
    s.evaluate("scrollTo({top: 700, behavior: 'instant'})")
    s.wait_for_timeout(150)
    assert 1 > anfang > mitte > s.evaluate(versatz) == 0


UEBER_DEN_RAND = """() => [...document.querySelectorAll('body *')].filter(e => {
  if (e.closest('.schlaufen,.szene,pre,.tabelle,[role=tablist],.sprung,.verzeichnis')) return false;
  const r = e.getBoundingClientRect(), stil = getComputedStyle(e);
  return r.width > 1 && stil.clipPath === 'none' && !e.closest('thead') && (r.right > innerWidth + 1 || r.left < -1);
}).map(e => e.tagName + '.' + (e.className.baseVal ?? e.className))"""


@pytest.mark.parametrize("pfad", SEITEN)
def test_nichts_laesst_sich_seitlich_scrollen(seite, pfad):
    """Auch mit laufender Bewegung; `main` schneidet zwar ab, es darf aber nichts abzuschneiden geben."""
    ruhig, bewegt = seite(pfad), seite(pfad, reduced_motion="no-preference")
    for breite in (320, 360, 390, 414, 600, 768, 820, 960, 1024, 1100, 1280, 1920):
        for s in (ruhig, bewegt):
            s.set_viewport_size({"width": breite, "height": 844})
            assert s.evaluate("(scrollTo({left: 500, behavior: 'instant'}), scrollX)") == 0 and s.evaluate("document.documentElement.scrollWidth") <= breite, breite
        assert ruhig.evaluate(UEBER_DEN_RAND) == [], breite


def test_schlaufen_bleiben_ganz_im_bild(seite):
    s = seite()
    for breite in (320, 390, 768, 960, 1440, 2560):
        s.set_viewport_size({"width": breite, "height": 900})
        assert s.evaluate("""() => [...document.querySelectorAll('.schlaufen path')].filter(p => { const r = p.getBoundingClientRect(); return r.width && (r.left < 0 || r.right > innerWidth); }).length""") == 0, breite


@pytest.mark.parametrize("breite", [390, 1440])
def test_auftritt_beim_scrollen(seite, breite):
    s = seite(reduced_motion="no-preference", breite=breite)
    vorher = seite(breite=breite).locator("main").inner_text()
    assert s.locator(".roll, .zeilen").count() > 10
    for y in range(0, s.evaluate("document.body.scrollHeight"), 500):
        s.evaluate(f"scrollTo({{top: {y}, behavior: 'instant'}})")
        s.wait_for_timeout(60)
        assert s.evaluate("""() => [...document.querySelectorAll('.roll:not(.da), .zeilen:not(.da)')]
            .filter(e => { const r = e.getBoundingClientRect(); return r.top > 70 && r.top < innerHeight * .85; }).map(e => e.textContent.trim().slice(0, 40))""") == [], y
    s.wait_for_timeout(2200)
    assert s.locator(".roll, .zeilen, .wort").count() == 0      # aufgeräumt, der alte Inhalt steht wieder da
    assert s.locator("main").inner_text() == vorher


LAGE = """() => [...document.querySelectorAll('.abschnitt h2')].map(h => {
  const l = document.createTreeWalker(h, NodeFilter.SHOW_TEXT), aus = [], oben = h.getBoundingClientRect().top;
  while (l.nextNode()) for (const m of l.currentNode.data.matchAll(/\\S+/g)) {
    const r = document.createRange(); r.setStart(l.currentNode, m.index); r.setEnd(l.currentNode, m.index + m[0].length);
    const b = r.getClientRects()[0]; aus.push([m[0], Math.round(b.left), Math.round(b.top - oben)]);
  }
  return [h.offsetHeight, aus];
})"""


@pytest.mark.parametrize("breite", [320, 390, 1024, 1440])
def test_ueberschriften_springen_nicht(seite, breite):
    """In Wörter zerlegt stehen sie genau dort, wo sie danach stehen bleiben."""
    s, ruhig = seite(reduced_motion="no-preference", breite=breite), seite(breite=breite)
    s.add_style_tag(content=".wort i{transition:none!important;translate:0!important}")
    s.evaluate("dispatchEvent(new Event('beforeprint'))")
    assert s.locator(".zeilen .wort").count() > 20
    for (hoehe_a, a), (hoehe_b, b) in zip(s.evaluate(LAGE), ruhig.evaluate(LAGE), strict=True):
        assert abs(hoehe_a - hoehe_b) <= 1 and len(a) == len(b)
        assert [w for w in zip(a, b) if w[0][0] != w[1][0] or abs(w[0][1] - w[1][1]) > 4 or abs(w[0][2] - w[1][2]) > 2] == []


@pytest.mark.parametrize("breite", [390, 1440])
def test_fotos_legen_sich_beim_scrollen_hin(seite, breite):
    s = seite(reduced_motion="no-preference", breite=breite)
    for foto, ende in ((".ablauf-bild", 0), (".handys .bild:first-child", -1.5), (".handys .bild+.bild", 1.5)):
        werte = []
        s.evaluate("scrollTo({top: 0, behavior: 'instant'})")
        oben = s.evaluate(f"document.documentElement.classList.remove('rollt'), document.querySelector('{foto}').getBoundingClientRect().top + scrollY")
        s.evaluate("document.documentElement.classList.add('rollt')")
        for anteil in (.95, .8, .15):       # Oberkante des Fotos im Fenster, von unten nach oben
            s.evaluate(f"scrollTo({{top: {oben} - innerHeight * {anteil}, behavior: 'instant'}})")
            s.wait_for_timeout(120)
            werte.append(s.locator(foto).evaluate("e => [parseFloat(getComputedStyle(e).rotate), +getComputedStyle(e).opacity]"))
        drehung = [abs(w[0] - ende) for w in werte]
        assert drehung[0] > drehung[1] > drehung[2] and drehung[2] < .05 and werte[2][1] == 1, (foto, werte)


# ---------------------------------------------------------------- Lernraum auf der Startseite (018 US2)

STATIONEN = ["Heftfoto", "Lernseite", "Live-Fragen", "Häufigster Irrtum", "Neue Erklärung", "Neue Version"]


@pytest.mark.parametrize("breite", [360, 1280])
def test_lernraum_kommt_direkt_nach_dem_ersten_abschnitt(seite, breite):
    s = seite(breite=breite)
    assert s.evaluate("[...document.querySelectorAll('main section[aria-labelledby], main .kopf-flaeche')].slice(0, 3).map(e => e.id || e.className)") == ["kopf-flaeche", "lernraum", "laden"]
    assert s.locator(".kreis h3").all_text_contents() == STATIONEN
    text = s.inner_text("#lernraum")
    assert "4/3" in text and "gibt sie frei" in text and "erfunden" in text
    assert s.locator("#lernraum .bild img").get_attribute("alt")


@pytest.mark.parametrize("extra", [{"java_script_enabled": False, "reduced_motion": "no-preference"}, {"reduced_motion": "reduce"}])
def test_kreislauf_steht_ohne_bewegung_fertig_da(seite, extra):
    s = seite(breite=360, **extra)
    for li in s.locator(".kreis li").all():
        assert li.is_visible() and li.evaluate("e => getComputedStyle(e).opacity") == "1"
        assert li.locator(".pfeil path").evaluate("e => parseFloat(getComputedStyle(e).strokeDashoffset)") == 0


def test_kreislauf_erscheint_der_reihe_nach(seite):
    s = seite(reduced_motion="no-preference")
    vorher = s.evaluate("document.body.scrollHeight")
    assert s.locator(".kreis li.roll").count() == 6
    s.evaluate("document.querySelector('.kreis').scrollIntoView({block: 'center', behavior: 'instant'})")
    s.wait_for_selector(".kreis li:nth-child(6).da")
    warten = s.evaluate("[...document.querySelectorAll('.kreis li')].map(e => parseFloat(getComputedStyle(e).transitionDelay))")
    assert warten == sorted(warten) and warten[0] < warten[2] < warten[5]
    s.wait_for_timeout(2600)
    assert s.locator(".kreis .roll").count() == 0 and s.evaluate("document.body.scrollHeight") == vorher     # nichts springt
    assert set(s.evaluate("[...document.querySelectorAll('.kreis .pfeil path')].map(e => parseFloat(getComputedStyle(e).strokeDashoffset))")) == {0}


def test_kreislauf_schliesst_sich(seite):
    """Breit laufen die Stationen im Kreis (1 2 3 / 6 5 4), kein Pfeil liegt auf einer Station."""
    s = seite()
    orte = s.evaluate("[...document.querySelectorAll('.kreis li')].map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; })")
    assert orte[0][0] == orte[5][0] and orte[1][0] == orte[4][0] and orte[2][0] == orte[3][0] and orte[0][1] < orte[5][1]
    for breite in (360, 768, 1024, 1280):
        s.set_viewport_size({"width": breite, "height": 900})
        assert s.evaluate("""() => { const l = [...document.querySelectorAll('.kreis li')].map(e => e.getBoundingClientRect());
            return [...document.querySelectorAll('.kreis .pfeil')].map(e => e.getBoundingClientRect()).filter(p => l.some(r =>
              p.right > r.left && p.left < r.right && p.bottom > r.top && p.top < r.bottom)).length; }""") == 0, breite
