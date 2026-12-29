"""Projektseite des Tools im Browser: 360 px ohne Querscrollen, Gruppe zuweisen, Ansicht bleibt (hell und dunkel)."""
import contextlib
import json
import shutil
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ki_menue(pg, ziel: str = "") -> str:
    """Klappt die KI-Auswahl auf (wenn sie zu ist); liefert den Selektor für `ziel` darin."""
    pg.wait_for_selector(".ki-wahl[data-stand]")   # gezeichnet
    if pg.locator(".ki-feld").is_hidden():
        pg.click(".ki-wahl")
    return f".ki-feld {ziel}"


def _api(basis: str, methode: str, pfad: str, daten: dict | None = None):
    req = urllib.request.Request(basis + "/api" + pfad, method=methode,
                                 data=json.dumps(daten).encode() if daten is not None else None,
                                 headers={"Content-Type": "application/json", "X-Genut": "1"})
    with urllib.request.urlopen(req, timeout=60) as r:   # neben der übrigen Suite dauert das Bauen länger
        return json.loads(r.read() or "null")


@pytest.fixture
def tool(tmp_path, monkeypatch):
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as t:
        yield t


@contextlib.contextmanager
def _tool_server(tmp_path, monkeypatch, *start):
    """Server im eigenen Prozess (`python <start> --host … --port …`) mit einer Gruppe und drei Projekten."""
    port = _frei()
    # Hinweis-Popup und KI-Hinweise (Feature 010) gelten als gelesen; Tests des Popups fangen /api/hinweise ab
    from tests.conftest import alle_hinweise_bestaetigen
    monkeypatch.setenv("GENUT_PROJEKTE", str(tmp_path / "projekte"))
    alle_hinweise_bestaetigen()
    # ohne KI-Erkennung: der Server im eigenen Prozess darf keine echte CLI und nicht Google fragen (Constitution VII)
    cfg = tmp_path / "config.toml"
    cfg.write_text("[funktionen]\nki_einrichtung = false\n", encoding="utf-8")
    env = {**os.environ, "GENUT_PROJEKTE": str(tmp_path / "projekte"), "GENUT_CONFIG": str(cfg)}
    proc = subprocess.Popen([sys.executable, *start, "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"], cwd=WURZEL, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    basis = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(basis + "/api/gruppen", timeout=1).close()
                break
            except Exception:
                if proc.poll() is not None:
                    pytest.fail("Server startet nicht")
                time.sleep(0.2)
        else:
            pytest.fail("Server startet nicht")
        gruppe = _api(basis, "POST", "/gruppen", {"name": "Schularbeit Jänner"})
        projekte = [_api(basis, "POST", "/projekte", {"name": n, "fach": f})
                    for n, f in (("Integrale", "mathe"), ("Zellen", "chemie"), ("Alpha Test", "mathe"))]
        yield basis, gruppe, projekte
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(params=["light", "dark"])
def seite(request, tool):
    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    basis, gruppe, projekte = tool
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        ktx = b.new_context(viewport={"width": 360, "height": 800}, color_scheme=request.param)
        pg = ktx.new_page()
        fehler = []
        pg.on("pageerror", lambda e: fehler.append(str(e)))
        pg.goto(basis + "/ui/")
        pg.wait_for_selector(".karte.projekt")
        yield pg, gruppe, projekte, request.param
        assert fehler == []
        b.close()


def _kein_querscroll(pg):
    assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_360px_ohne_querscrollen(seite):
    pg, gruppe, projekte, schema = seite
    assert pg.evaluate("window.matchMedia('(prefers-color-scheme: %s)').matches" % schema)
    assert pg.evaluate("window.innerWidth") == 360
    _kein_querscroll(pg)
    pg.select_option("#modusSel", "fach")
    pg.wait_for_selector(".gruppe")
    _kein_querscroll(pg)


def test_gruppe_zuweisen(seite):
    pg, gruppe, projekte, _ = seite
    slug = projekte[0]["slug"]
    sel = pg.locator(f'.gruppen-wahl select[data-slug="{slug}"]')
    sel.select_option(gruppe["id"])
    pg.wait_for_selector(f'.gruppe[data-id="{gruppe["id"]}"] .karte.projekt')
    assert pg.locator(f'.gruppe[data-id="{gruppe["id"]}"] .karte.projekt').count() == 1
    assert pg.evaluate("location.hash") in ("", "#/", "#")
    assert _api(pg.url.split("/ui/")[0], "GET", f"/projekte/{slug}")["gruppe"] == gruppe["id"]
    pg.reload()
    pg.wait_for_selector(f'.gruppe[data-id="{gruppe["id"]}"] .karte.projekt')
    assert pg.locator(f'select[data-slug="{slug}"]').input_value() == gruppe["id"]
    _kein_querscroll(pg)


def test_ansicht_bleibt_nach_neuladen(seite):
    pg, *_ = seite
    pg.select_option("#modusSel", "fach")
    pg.wait_for_selector("#modusSel")
    pg.select_option("#sortSel", "name")
    pg.wait_for_function("JSON.parse(localStorage.getItem('genut.ansicht')).sortierung === 'name'")
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator("#modusSel").input_value() == "fach"
    assert pg.locator("#sortSel").input_value() == "name"
    a = json.loads(pg.evaluate("localStorage.getItem('genut.ansicht')"))
    assert a["modus"] == "fach" and a["sortierung"] == "name"
    for abschnitt in pg.locator(".gruppe").all():
        namen = abschnitt.locator(".karte.projekt h3").all_inner_texts()
        assert namen == sorted(namen, key=str.lower)
    _kein_querscroll(pg)


def test_projekte_suchen(seite, tmp_path):
    pg, gruppe, projekte, schema = seite
    pg.locator(f'.gruppen-wahl select[data-slug="{projekte[0]["slug"]}"]').select_option(gruppe["id"])
    pg.wait_for_selector(f'.gruppe[data-id="{gruppe["id"]}"] .karte.projekt')
    sichtbar = lambda: sorted(pg.locator(".karte.projekt h3 >> visible=true").all_inner_texts())  # noqa: E731
    pg.click(f'.gruppe[data-id="{gruppe["id"]}"] .gruppe-titel')          # zugeklappt
    assert sichtbar() == ["Alpha Test", "Zellen"]
    pg.fill("#projektSuche", "INTEGRÁL")                                  # Groß/klein und Akzente egal, klappt auf
    assert sichtbar() == ["Integrale"]
    assert pg.locator(".gruppe >> visible=true").count() == 1
    assert pg.locator(".gruppe-zaehler >> visible=true").inner_text() == "1"
    pg.screenshot(path=str(tmp_path / f"suche-{schema}.png"))
    _kein_querscroll(pg)
    pg.fill("#projektSuche", "test mathe")                                # mehrere Wörter, auch im Fach
    assert sichtbar() == ["Alpha Test"]
    pg.fill("#projektSuche", "jänner")                                    # Name der Gruppe
    assert sichtbar() == ["Integrale"]
    pg.fill("#projektSuche", "<b>nix")
    assert sichtbar() == [] and "<b>nix" in pg.locator("#sucheLeer").inner_text()
    pg.fill("#projektSuche", "alpha")
    pg.select_option("#sortSel", "name")                                  # neu gezeichnet: Suche bleibt
    pg.wait_for_function("JSON.parse(localStorage.getItem('genut.ansicht')).sortierung === 'name'")
    pg.wait_for_function("document.querySelector('#sortSel').value === 'name' && document.querySelector('#projektSuche').value === 'alpha'")
    assert sichtbar() == ["Alpha Test"]
    pg.press("#projektSuche", "Escape")
    assert pg.input_value("#projektSuche") == "" and sichtbar() == ["Alpha Test", "Zellen"]   # wieder zugeklappt


def test_beschaedigtes_projekt_als_hinweis(seite, tmp_path):
    pg, _, projekte, _ = seite
    kaputt, heil = projekte[0]["slug"], projekte[1]["slug"]
    treffer = [p for p in tmp_path.rglob("projekt.json") if p.parent.name == kaputt]
    treffer[0].write_text('{"name": "<img src=x>', encoding="utf-8")
    pg.reload()
    pg.wait_for_selector("[data-beschaedigt]")
    text = pg.locator("[data-beschaedigt]").inner_text()
    assert "Ein Projekt lässt sich nicht öffnen." in text and kaputt in text and "projekt.json" in text
    assert pg.locator(f'select[data-slug="{heil}"]').count() == 1
    assert pg.locator(f'select[data-slug="{kaputt}"]').count() == 0
    _kein_querscroll(pg)
    pg.screenshot(path=str(tmp_path / "beschaedigt.png"))


def test_enter_im_gruppendialog_legt_an(seite):
    pg, *_ = seite
    basis = pg.url.split("/ui/")[0]
    pg.click("#gruppeNeuBtn")
    pg.get_by_role("button", name="Abbrechen").click()   # auch mit leerem Pflichtfeld (Bot-Runde 5)
    assert not pg.locator("#dlg").is_visible()
    pg.click("#gruppeNeuBtn")
    pg.fill("#gruppeName", "Enter Gruppe")
    pg.press("#gruppeName", "Enter")
    pg.wait_for_selector('.gruppe-name:text-is("Enter Gruppe")')
    assert "Enter Gruppe" in [g["name"] for g in _api(basis, "GET", "/gruppen")]


def test_formelsammlung_schritt(seite, tmp_path):
    if not (WURZEL / "node" / "paket").exists():
        pytest.skip("node/paket fehlt")
    pg, *_ = seite
    basis = pg.url.split("/ui/")[0]
    p = _api(basis, "POST", "/projekte", {"name": "Formeln", "fach": "mathe"})
    ordner = tmp_path / "projekte" / p["slug"]
    shutil.copy(WURZEL / "tests" / "fixtures" / "integral" / "inhalt.json", ordner / "inhalt.json")
    (ordner / "out").mkdir(exist_ok=True)
    (ordner / "out" / "index.html").write_text("<html></html>", encoding="utf-8")

    pg.goto(f"{basis}/ui/#/p/{p['slug']}/formelsammlung")
    pg.wait_for_selector(".fs-zeile")
    _kein_querscroll(pg)

    # Häkchen und Schalter per Tastatur: Fokus auf das erste Häkchen, Leertaste wählt aus
    erste = pg.locator(".fs-zeile").first
    wahl = erste.locator(".fs-wahl input")
    wahl.focus()
    war = wahl.is_checked()
    pg.keyboard.press("Space")
    assert wahl.is_checked() != war
    schalter = erste.locator("[data-w]:not([disabled])")
    assert schalter.count() >= 1
    erster = schalter.first
    vorher = erster.is_checked()
    for _ in range(5):  # per Tab zum ersten Schalter dieser Zeile
        pg.keyboard.press("Tab")
        if erster.evaluate("e => e === document.activeElement"):
            break
    assert erster.evaluate("e => e === document.activeElement")
    pg.keyboard.press("Space")
    assert erster.is_checked() != vorher
    _kein_querscroll(pg)

    # PDF erstellen -> Herunterladen-Link
    pg.click("#fsPdf")
    pg.wait_for_selector('.fs-ergebnis a:has-text("Herunterladen")', timeout=60000)
    _kein_querscroll(pg)


HOOK_MODUL = """
export function start(hooks) {
  window.testHooks = { erlaubt: false, auftraege: [] };
  hooks.kiSchalter((knoepfe, status) => {
    const b = knoepfe[status.standard];
    b.classList.add('test-ki');
    b.onclick = () => { window.testHooks.geklickt = status.standard; };
  });
  hooks.vorAuftrag(async (a) => { window.testHooks.auftraege.push(a); return window.testHooks.erlaubt; });
  hooks.bereich('kopf-hinweis', (el) => {
    const p = document.createElement('p'); p.className = 'test-hinweis'; p.textContent = 'Test-Hinweis'; el.append(p);
  });
  hooks.bereich('test-stelle', (el, daten) => { el.textContent = daten.text; });
  const probe = document.createElement('div');
  hooks.bereichFuellen('test-stelle', probe, { text: 'gefüllt' });
  window.testHooks.probe = probe;
}
"""


def test_hooks_fuer_module(seite, tmp_path):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    p = projekte[0]
    shutil.copy(WURZEL / "tests" / "fixtures" / "integral" / "inhalt.json",
                tmp_path / "projekte" / p["slug"] / "inhalt.json")

    def ki(route):
        if route.request.method != "GET":
            return route.continue_()
        antwort = route.fetch()
        daten = antwort.json()
        daten["module"] = [*daten.get("module", []), "testhooks"]
        route.fulfill(response=antwort, json=daten)

    pg.route("**/api/ki", ki)
    pg.route("**/ui/funktionen/testhooks.js",
             lambda r: r.fulfill(content_type="text/javascript", body=HOOK_MODUL))
    posts = []

    def jobs(route):  # kein echter Auftrag: mitschneiden und ablehnen
        posts.append(route.request.post_data_json)
        route.fulfill(status=400, json={"detail": "Test: nicht gestartet"})

    pg.route("**/api/projekte/*/jobs", jobs)
    pg.goto(f"{basis}/ui/#/p/{p['slug']}/generieren")
    pg.reload()
    pg.wait_for_selector("#bauen:not([disabled])")

    # Schalter-Knopf bekommt eine Klasse, der Klick lässt sich ersetzen
    pg.wait_for_selector(".ki-schalter button.test-ki", state="attached")
    pg.click(_ki_menue(pg, "button.test-ki"))
    assert pg.evaluate("window.testHooks.geklickt")
    assert pg.evaluate("window.testHooks.probe.textContent") == "gefüllt"
    pg.wait_for_selector('[data-bereich="kopf-hinweis"] .test-hinweis')

    # vorAuftrag mit false: kein POST, keine Meldung, Oberfläche wie vorher
    pg.click("#bauen")
    pg.wait_for_function("window.testHooks.auftraege.length === 1")
    pg.wait_for_selector("#bauen:not([disabled])")
    assert posts == []
    assert pg.locator("#toast").is_hidden() and pg.locator("#vg").is_hidden()
    assert pg.evaluate("window.testHooks.auftraege[0]") == {"art": "pruefen_bauen", "slug": p["slug"],
                                                           "modell": p["modell"]}

    # Gegenprobe mit true: der POST geht raus
    pg.evaluate("window.testHooks.erlaubt = true")
    pg.click("#bauen")
    pg.wait_for_selector('#toast:has-text("Test: nicht gestartet")')
    assert posts == [{"art": "pruefen_bauen"}]

    # nach einem Seitenwechsel wird die Stelle neu gefüllt, nicht doppelt
    pg.evaluate("location.hash = '#/'")
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator('[data-bereich="kopf-hinweis"] .test-hinweis').count() == 1
    _kein_querscroll(pg)


BEREICH_MODUL = """
export function start(hooks) {
  window.testBereiche = { zeichnen: typeof hooks.diagrammeZeichnen };
  const marke = (el, name) => {
    const s = document.createElement('span'); s.className = 'marke-' + name; s.textContent = 'Marke'; el.append(s);
  };
  hooks.bereich('projektliste-aktionen', (el, { liste }) => {
    window.testBereiche.liste = liste.classList.contains('uebersicht') && liste.parentElement.id === 'app' && liste.contains(el);
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'btn marke-projektliste-aktionen'; b.textContent = 'Importieren'; el.append(b);
  });
  hooks.bereich('projekt-chips', (el, p) => {
    marke(el, 'projekt-chips'); el.lastChild.dataset.passt = String(p.slug === el.dataset.slug);
  });
  hooks.bereich('export-herunterladen', async (el, { p, link }) => {
    window.testBereiche.link = link.id === 'dlLink' && link.getAttribute('href').includes(p.slug);
    marke(el, 'export-herunterladen');
  });
  hooks.bereich('fotos-hinweis', () => { throw new Error('absichtlich kaputt'); });
  hooks.bereich('fotos-hinweis', (el, p) => { marke(el, 'fotos-hinweis'); el.lastChild.dataset.slug = p.slug; });
}
"""


def test_bereiche_fuer_module(seite, tmp_path):
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    ordner = tmp_path / "projekte" / slug
    shutil.copy(WURZEL / "tests" / "fixtures" / "integral" / "inhalt.json", ordner / "inhalt.json")
    (ordner / "out").mkdir(exist_ok=True)
    (ordner / "out" / "index.html").write_text("<html></html>", encoding="utf-8")

    def ki(route):
        if route.request.method != "GET":
            return route.continue_()
        antwort = route.fetch()
        daten = antwort.json()
        daten["module"] = ["testmodul"]  # echte Module belegen dieselben Stellen und verschöben das Layout
        route.fulfill(response=antwort, json=daten)

    anfragen = []
    pg.on("request", lambda r: anfragen.append(r)
          if r.resource_type == "fetch" and "/api/projekte" in r.url else None)
    pg.route("**/api/ki", ki)
    pg.route("**/ui/funktionen/testmodul.js",
             lambda r: r.fulfill(content_type="text/javascript", body=BEREICH_MODUL))
    pg.reload()

    # Projektliste: Knopf neben „Neues Projekt“ (auch bei 360 px), je Karte ein Marker
    pg.wait_for_selector(".kopfzeile .marke-projektliste-aktionen")
    pg.wait_for_selector(".karte.projekt .marke-projekt-chips")
    assert pg.evaluate("window.testBereiche.liste")
    assert pg.evaluate("window.testBereiche.zeichnen") == "function"
    assert pg.locator(".karte.projekt .reihe .marke-projekt-chips[data-passt='true']").count() == len(projekte)
    a = pg.locator(".marke-projektliste-aktionen").bounding_box()
    b = pg.locator("#neuBtn").bounding_box()
    assert abs(a["y"] - b["y"]) < 2 and a["x"] + a["width"] <= b["x"]
    _kein_querscroll(pg)

    # Fotos: ein Fehler wird gemeldet, die nächste Funktion und die Ansicht laufen weiter
    pg.evaluate(f"location.hash = '#/p/{slug}/fotos'")
    marke = f'[data-bereich="fotos-hinweis"] .marke-fotos-hinweis[data-slug="{slug}"]'
    pg.wait_for_selector(marke)
    pg.wait_for_selector('#toast.fehler:has-text("Modul: absichtlich kaputt")')
    assert pg.locator("#drop").is_visible()
    # nach dem Hochladen zeichnet der Tab neu und füllt wieder
    pg.set_input_files("#datei", files=[{"name": "notiz.md", "mimeType": "text/markdown", "buffer": b"# Notiz\n\nText"}])
    pg.wait_for_selector(".foto")
    pg.wait_for_selector(marke)
    assert pg.locator(".marke-fotos-hinweis").count() == 1
    _kein_querscroll(pg)

    pg.evaluate(f"location.hash = '#/p/{slug}/export'")
    pg.wait_for_selector('[data-bereich="export-herunterladen"] .marke-export-herunterladen')
    assert pg.evaluate("window.testBereiche.link")
    _kein_querscroll(pg)

    assert anfragen
    assert all(r.headers.get("x-genut") == "1" for r in anfragen), [(r.method, r.url) for r in anfragen]


def test_tool_formeln_ohne_links_und_fremdes_css(seite):
    """Formeln aus importierten Projekten dürfen auch in der Oberfläche nichts einschleusen (ui/tex_sicher.js)."""
    pg, *_ = seite
    pg.wait_for_function("window.MathJax && MathJax.typesetPromise")
    html = pg.evaluate(r"""async () => {
        const el = document.createElement('div');
        el.textContent = ['\\href{javascript:alert(1)}{a}', '\\mmlToken{mi}[href="javascript:alert(2)"]{b}',
          '\\require{html}\\href{javascript:alert(3)}{c}', '\\style{background:url(https://evil.example/a)}{d}',
          '\\colorbox{url(https://evil.example/b)}{e}', '\\cssId{app}{f}', '\\color{red}{g}'].map((t) => `\\(${t}\\)`).join(' ');
        document.body.appendChild(el);
        await MathJax.typesetPromise([el]);
        return [...el.querySelectorAll('*')].flatMap((k) => [...k.attributes]
          .filter((a) => a.name !== 'aria-label').map((a) => `${a.name}=${a.value}`)).join('\n');
    }""")
    assert "javascript:" not in html
    assert "evil.example" not in html
    assert "id=app" not in html.splitlines()
    assert "red" in html  # harmlose Farbe bleibt, Formeln wurden wirklich gesetzt


# ---------------------------------------------------------------- Feature 008: Fortschrittsanzeige

import http.server
import threading

_JOB = "vgtest0001"


def _sse(*ereignisse) -> str:
    return "".join(f"data: {json.dumps(e)}\n\n" for e in ereignisse)


_LAUFEND = (
    {"typ": "hallo", "t_jetzt": 12.0, "zustand": "laeuft", "art": "transkribieren", "slug": "x"},
    {"typ": "plan", "t": 0.0, "schritte": [
        {"text": "Foto 1 von 3 wird gelesen", "gewicht": 6, "lang_nach_s": 600},
        {"text": "Foto 2 von 3 wird gelesen", "gewicht": 3, "lang_nach_s": 600},
        {"text": "Foto 3 von 3 wird gelesen", "gewicht": 1, "lang_nach_s": 600}]},
    {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"},
    {"typ": "log", "t": 0.5, "text": "GEHEIMLOGZEILE anreichern: Antwort"},
    {"typ": "pruefung", "t": 0.6, "id": "b-1", "status": "fehler", "meldungen": [], "text": "GEHEIMPRUEFUNG b-1"},
    {"typ": "schritt", "t": 4.0, "nr": 0, "zustand": "fertig"},
    {"typ": "schritt", "t": 5.0, "nr": 1, "zustand": "laeuft"},
    {"typ": "detail", "t": 6.0, "nr": 1, "text": "Gemini ist ausgelastet, neuer Versuch in 30 s", "art": "warten"},
    {"typ": "lebenszeichen", "t": 10.0, "text": "KI arbeitet"},
)


@pytest.fixture
def sse_halter():
    """Kleiner Server, der den vorbereiteten SSE-Text liefert und die Verbindung offen hält (wie ein laufender Job)."""
    zustand = {"body": "", "offen": True}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                self.wfile.write(zustand["body"].encode())
                self.wfile.flush()
                for _ in range(300):
                    if not zustand["offen"]:
                        break
                    time.sleep(0.1)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    zustand["url"] = f"http://127.0.0.1:{srv.server_address[1]}/events"
    try:
        yield zustand
    finally:
        zustand["offen"] = False
        srv.shutdown()
        srv.server_close()


def _vorgang_einrichten(pg, slug, sse_url, *, laeuft=False, protokoll="Protokoll-Text"):
    """Foto im Projekt vortäuschen (Transkribieren-Knopf aktiv), Job-Routen abfangen."""
    def projekt(route):
        antwort = route.fetch()
        if route.request.method != "GET":
            return route.fulfill(response=antwort)
        daten = antwort.json()
        daten["fotos"] = [{"datei": "f1.jpg", "original": "f1.jpg", "status": "hochgeladen", "art": "foto", "hinweise": []}]
        if laeuft:
            daten["laeuft"] = _JOB
        route.fulfill(response=antwort, json=daten)

    pg.route(f"**/api/projekte/{slug}", projekt)
    pg.route("**/api/projekte/*/fotos/*", lambda r: r.fulfill(status=404))
    pg.route(f"**/api/projekte/{slug}/jobs", lambda r: r.fulfill(json={"job_id": _JOB}))
    pg.route(f"**/api/jobs/{_JOB}/events", lambda r: r.continue_(url=sse_url))
    pg.route(f"**/api/jobs/{_JOB}/protokoll", lambda r: r.fulfill(body=protokoll, content_type="text/plain"))


def test_vorgang_schritte_balken_uhr_leben(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[0]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_LAUFEND)
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    # alle Ereignisse abwarten (bis das Lebenszeichen beim laufenden Schritt steht), sonst ist die Prüfung zeitabhängig
    pg.wait_for_selector(".vorgang .vg-schritte li[data-zustand='laeuft'] .vg-leben:not([hidden])")

    schritte = pg.locator(".vg-schritte > li")
    assert schritte.count() == 3
    assert [schritte.nth(i).get_attribute("data-zustand") for i in range(3)] == ["fertig", "laeuft", "kommend"]
    assert "✓ Foto 1 von 3 wird gelesen" in schritte.nth(0).inner_text()
    assert "Foto 3 von 3 wird gelesen" in schritte.nth(2).inner_text()
    assert pg.get_attribute(".vorgang", "data-zustand") == "laeuft"
    # Balken nach Gewichten: 6 von 10 fertig
    assert pg.get_attribute(".vg-balken", "aria-valuenow") == "60"
    assert pg.evaluate("document.querySelector('.vg-balken span').style.width") == "60%"
    # fertiger Schritt zeigt seine Dauer (4,0 - 0,1 s -> 0:03)
    assert pg.locator(".vg-schritte > li").nth(0).locator(".vg-zeit").inner_text() == "0:03"
    # Detail unter dem laufenden Schritt
    assert "Gemini ist ausgelastet" in schritte.nth(1).locator(".vg-details li").inner_text()
    # Lebenszeichen sichtbar, nur beim laufenden Schritt
    leben = schritte.nth(1).locator(".vg-leben")
    assert leben.is_visible() and "geprüft" in leben.inner_text()
    assert schritte.nth(0).locator(".vg-leben").count() == 0
    # Uhr läuft: Start bei t=5, jetzt 12 -> ab 0:07, tickt weiter
    uhr1 = schritte.nth(1).locator(".vg-zeit").inner_text()
    assert uhr1.startswith("0:0")
    pg.wait_for_function(
        "u => document.querySelectorAll('.vg-schritte > li')[1].querySelector('.vg-zeit').textContent !== u", arg=uhr1,
        timeout=3000)
    # SC-001: keine Konsole, keine Log-/Prüfzeilen
    assert pg.locator(".log, #log").count() == 0
    text = pg.inner_text("body")
    assert "GEHEIMLOGZEILE" not in text and "GEHEIMPRUEFUNG" not in text
    assert pg.locator(".vg-abbrechen").is_visible()
    _kein_querscroll(pg)


def test_vorgang_wiederaufnahme_nach_neuladen(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[1]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_LAUFEND)
    _vorgang_einrichten(pg, slug, sse_halter["url"], laeuft=True)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    # alle Ereignisse abwarten (Lebenszeichen beim laufenden Schritt), sonst ist die Prüfung zeitabhängig (Last, xdist)
    fertig = ".vorgang .vg-schritte li[data-zustand='laeuft'] .vg-leben:not([hidden])"
    pg.wait_for_selector(fertig)
    erst = pg.locator(".vg-schritte").inner_text().split("\n")
    erst = [z for z in erst if z.strip() and not z.strip()[0].isdigit()]
    assert any("Foto 2 von 3 wird gelesen" in z for z in erst)
    pg.reload()
    pg.wait_for_selector(fertig)
    assert pg.locator(".vg-schritte > li").count() == 3
    assert pg.locator(".vg-schritte > li").nth(0).get_attribute("data-zustand") == "fertig"
    assert pg.locator(".vg-schritte > li").nth(1).get_attribute("data-zustand") == "laeuft"
    assert pg.get_attribute(".vg-balken", "aria-valuenow") == "60"
    assert pg.locator("#tkBtn").is_disabled()
    assert pg.locator(".log, #log").count() == 0
    _kein_querscroll(pg)


def test_vorgang_ende_fertig_und_360px(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(
        {"typ": "hallo", "t_jetzt": 30.0, "zustand": "fertig", "art": "transkribieren", "slug": slug},
        {"typ": "plan", "t": 0.0, "schritte": [{"text": "Foto 1 von 1 wird gelesen", "gewicht": 1, "lang_nach_s": 600}]},
        {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"},
        {"typ": "schritt", "t": 20.0, "nr": 0, "zustand": "fertig"},
        {"typ": "fertig", "t": 21.0, "ergebnis": {}, "text": "Fertig"})
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang[data-zustand='fertig']")
    assert pg.get_attribute(".vg-balken", "aria-valuenow") == "100"
    assert "Fotos gelesen" in pg.inner_text(".vg-ende")
    assert pg.locator(".vg-abbrechen").is_hidden()
    assert pg.locator(".vg-details-kopieren").is_visible()
    assert pg.inner_text(".vg-details-kopieren") == "Technische Details"
    assert pg.evaluate("window.innerWidth") == 360
    _kein_querscroll(pg)


def _fertig_mit(sse_halter, slug, **extra):
    sse_halter["body"] = _sse(
        {"typ": "hallo", "t_jetzt": 30.0, "zustand": "fertig", "art": "transkribieren", "slug": slug},
        {"typ": "plan", "t": 0.0, "schritte": [{"text": "Foto 1 von 1 wird gelesen", "gewicht": 1, "lang_nach_s": 600}]},
        {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"},
        {"typ": "schritt", "t": 20.0, "nr": 0, "zustand": "fertig"},
        {"typ": "fertig", "t": 21.0, "ergebnis": {}, "text": "Fertig", **extra})


def test_vorgang_verbrauch(seite, sse_halter):
    """009 T017: Zeile „Verbrauch“ nur bei vorhandenen Zahlen, fehlende Teile entfallen."""
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    _vorgang_einrichten(pg, slug, sse_halter["url"])

    _fertig_mit(sse_halter, slug, verbrauch={"eingabe": 20000, "ausgabe": 9800, "aufrufe": 2})
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang[data-zustand='fertig']")
    assert pg.inner_text(".vg-verbrauch") == "Verbrauch: 20.000 Eingabe-Token, 9.800 Ausgabe-Token (2 Anfragen)"

    # nur die Ausgabe bekannt, eine Anfrage
    _fertig_mit(sse_halter, slug, verbrauch={"eingabe": None, "ausgabe": 7, "aufrufe": 1})
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.reload()
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang[data-zustand='fertig']")
    assert pg.inner_text(".vg-verbrauch") == "Verbrauch: 7 Ausgabe-Token (1 Anfrage)"

    # ohne Verbrauch oder ohne beide Zahlen keine Zeile
    for extra in ({}, {"verbrauch": {"eingabe": None, "ausgabe": None, "aufrufe": 3}}):
        _fertig_mit(sse_halter, slug, **extra)
        pg.reload()
        pg.click("#tkBtn")
        pg.wait_for_selector(".vorgang[data-zustand='fertig']")
        assert pg.locator(".vg-verbrauch").count() == 0
    _kein_querscroll(pg)


def test_vorgang_ende_fehler_klartext_und_details_kopieren(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(
        {"typ": "hallo", "t_jetzt": 30.0, "zustand": "fehler", "art": "transkribieren", "slug": slug},
        {"typ": "plan", "t": 0.0, "schritte": [{"text": "Foto 1 von 1 wird gelesen", "gewicht": 1, "lang_nach_s": 600}]},
        {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"},
        {"typ": "schritt", "t": 9.0, "nr": 0, "zustand": "fehler"},
        {"typ": "fehler", "t": 9.5, "fehler_art": "absturz", "titel": "Die KI ist abgestürzt.",
         "tipp": "Versuche es in ein paar Minuten noch einmal.",
         "text": "ORIGINALFEHLER Traceback (most recent call last)"})
    _vorgang_einrichten(pg, slug, sse_halter["url"], protokoll="PROTOKOLL-INHALT Schritt 1\nORIGINALFEHLER Traceback")
    pg.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=basis)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang[data-zustand='fehler']")
    assert pg.inner_text(".vg-titel") == "Die KI ist abgestürzt."
    assert pg.evaluate("getComputedStyle(document.querySelector('.vg-titel')).fontWeight") in ("700", "600", "bold")
    assert pg.inner_text(".vg-tipp") == "Versuche es in ein paar Minuten noch einmal."
    assert "ORIGINALFEHLER" not in pg.inner_text(".vorgang")
    assert pg.locator(".vg-details-kopieren").is_visible()
    assert pg.inner_text(".vg-details-kopieren") == "Technische Details kopieren"
    pg.wait_for_timeout(500)  # Protokoll ist vorgeladen
    pg.click(".vg-details-kopieren")
    pg.wait_for_function("document.querySelector('#toast') && !document.querySelector('#toast').hidden")
    assert "Technische Details kopiert" in pg.inner_text("#toast")
    assert pg.evaluate("navigator.clipboard.readText()") == "PROTOKOLL-INHALT Schritt 1\nORIGINALFEHLER Traceback"
    _kein_querscroll(pg)


def _jobliste_abfangen(pg, liste):
    pg.route("**/api/jobs", lambda r: r.fulfill(json=liste["daten"]) if r.request.method == "GET" else r.continue_())


def _job(zustand="laeuft", prozent=63, vor_s=0, jid="kopf0001", slug="chemie", name="Chemie", art="generieren"):
    return {"id": jid, "slug": slug, "name": name, "art": art, "zustand": zustand, "prozent": prozent, "vor_s": vor_s}


def test_vorgang_kopfzeile_hinweis_link_und_eigenes_projekt(seite):
    pg, gruppe, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    liste = {"daten": [_job()]}
    _jobliste_abfangen(pg, liste)
    pg.goto(f"{basis}/ui/#/")
    pg.reload()
    pg.wait_for_selector("a.vg-kopf, .vg-kopf:not([hidden])")
    assert pg.inner_text(".vg-kopf") == "⏳ Chemie 63 %"
    assert pg.get_attribute(".vg-kopf a", "href") == "#/p/chemie"
    # kein Querscrollen im Kopf
    assert pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    pg.click(".vg-kopf a")
    assert pg.evaluate("location.hash") == "#/p/chemie"
    # im Projekt selbst kein Hinweis
    pg.wait_for_selector(".vg-kopf[hidden]", state="attached")
    assert not pg.locator(".vg-kopf").is_visible()


_VERLASSEN = """() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e);
                         return e.defaultPrevented; }"""


def test_rueckfrage_beim_schliessen_nur_bei_laufendem_vorgang(seite):
    """013 US2: `beforeunload` als Ereignis auslösen, das Fenster nicht wirklich schließen."""
    pg, *_ = seite
    liste = {"daten": [_job("fertig", 100, 5)]}
    _jobliste_abfangen(pg, liste)
    with pg.expect_response("**/api/jobs"):
        pg.reload()
    pg.wait_for_selector(".karte.projekt")
    assert pg.evaluate(_VERLASSEN) is False
    liste["daten"] = [_job("laeuft", 10)]
    pg.wait_for_selector(".vg-kopf:not([hidden])", timeout=8000)
    assert pg.evaluate(_VERLASSEN) is True
    liste["daten"] = [_job("abgebrochen", 10)]
    pg.wait_for_selector(".vg-kopf[hidden]", state="attached", timeout=8000)
    assert pg.evaluate(_VERLASSEN) is False


def test_rueckfrage_sofort_nach_dem_start_eines_vorgangs(seite, sse_halter):
    """Ohne laufenden Vorgang fragt die Kopfzeile nur alle 15 s nach: Ein neuer Vorgang muss sofort zählen."""
    pg, gruppe, projekte, _ = seite
    slug = projekte[0]["slug"]
    sse_halter["body"] = _sse(*_LAUFEND)
    liste = {"daten": []}
    _jobliste_abfangen(pg, liste)
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    with pg.expect_response("**/api/jobs"):
        pg.reload()
    pg.goto(pg.url.split("/ui/")[0] + f"/ui/#/p/{slug}/fotos")
    pg.wait_for_selector("#tkBtn:not([disabled])")
    assert pg.evaluate(_VERLASSEN) is False
    liste["daten"] = [_job("laeuft", 0, jid=_JOB, slug=slug)]
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang")
    pg.wait_for_timeout(1000)
    assert pg.evaluate(_VERLASSEN) is True


def test_vorgang_kopfzeile_ende_toast_einmal_pro_tab(seite):
    pg, gruppe, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    liste = {"daten": [_job("laeuft", 40), _job("fertig", 100, 5, jid="alt0001", name="DBI", art="transkribieren")]}
    _jobliste_abfangen(pg, liste)
    pg.evaluate("sessionStorage.clear()")
    pg.reload()
    pg.wait_for_selector(".vg-kopf:not([hidden])")
    # beim ersten Laden schon beendete Vorgänge: nur markiert, kein Toast
    assert pg.locator("#toast").is_hidden()
    liste["daten"] = [_job("fertig", 100, 3), _job("fertig", 100, 5, jid="alt0001", name="DBI", art="transkribieren")]
    pg.wait_for_selector("#toast:not([hidden])", timeout=8000)
    assert pg.inner_text("#toast") == "Chemie: Lernseite fertig"
    assert pg.get_attribute("#toast", "class") in ("", None)
    pg.wait_for_selector("#toast", state="hidden", timeout=6000)
    pg.wait_for_selector(".vg-kopf[hidden]", state="attached")
    # nach Neuladen im selben Tab kein zweites Mal
    pg.reload()
    pg.wait_for_timeout(1500)
    assert pg.locator("#toast").is_hidden()


def test_vorgang_kopfzeile_fehler_toast(seite):
    pg, gruppe, projekte, _ = seite
    liste = {"daten": [_job("laeuft", 10)]}
    _jobliste_abfangen(pg, liste)
    pg.evaluate("sessionStorage.clear()")
    pg.reload()
    pg.wait_for_selector(".vg-kopf:not([hidden])")
    liste["daten"] = [_job("fehler", 10, 1)]
    pg.wait_for_selector("#toast:not([hidden])", timeout=8000)
    assert pg.inner_text("#toast") == "Chemie: Fehler beim Generieren"
    assert pg.get_attribute("#toast", "class") == "fehler"


# ---------------------------------------------------------------- Feature 008: Abbrechen (T020)

def _abbruch_ereignisse(slug, art):
    return (
        {"typ": "hallo", "t_jetzt": 30.0, "zustand": "laeuft", "art": art, "slug": slug},
        {"typ": "plan", "t": 0.0, "schritte": [{"text": "Foto 4 von 8 wird gelesen", "gewicht": 1, "lang_nach_s": 600}]},
        {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"})


def _abbruch_anfragen(pg):
    """Sammelt POSTs auf /abbrechen und beantwortet sie."""
    gesendet = []

    def abbrechen(route):
        gesendet.append(route.request.method)
        route.fulfill(json={"zustand": "abbrechend"})

    pg.route(f"**/api/jobs/{_JOB}/abbrechen", abbrechen)
    return gesendet


def test_vorgang_abbrechen_transkribieren_ohne_rueckfrage(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_abbruch_ereignisse(slug, "transkribieren"))
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    gesendet = _abbruch_anfragen(pg)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vg-abbrechen:visible")
    pg.click(".vg-abbrechen")
    assert pg.locator("#dlg[open]").count() == 0
    pg.wait_for_function("document.querySelector('.vg-abbrechen').disabled")
    assert pg.inner_text(".vg-abbrechen") == "Wird abgebrochen …"
    for _ in range(50):
        if gesendet:
            break
        pg.wait_for_timeout(100)
    assert gesendet == ["POST"]


def test_vorgang_abbrechen_ende_anzeige_und_startknopf_frei(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(
        *_abbruch_ereignisse(slug, "transkribieren"),
        {"typ": "abgebrochen", "t": 40.0, "erhalten": "3 von 8 Fotos gelesen"})
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang[data-zustand='abgebrochen']")
    text = pg.inner_text(".vg-ende")
    assert "Abgebrochen" in text and "3 von 8 Fotos gelesen" in text
    assert pg.locator(".vg-abbrechen").is_hidden()
    pg.wait_for_function("!document.querySelector('#tkBtn').disabled")
    pg.wait_for_selector("#toast:not([hidden])")
    assert pg.inner_text("#toast") == "Abgebrochen"
    assert pg.locator("#toast.fehler").count() == 0


def test_vorgang_abbrechen_generieren_mit_rueckfrage(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_abbruch_ereignisse(slug, "generieren"))
    _vorgang_einrichten(pg, slug, sse_halter["url"])

    def projekt(route):
        antwort = route.fetch()
        if route.request.method != "GET":
            return route.fulfill(response=antwort)
        daten = antwort.json()
        daten["fotos"] = [{"datei": "f1.jpg", "original": "f1.jpg", "status": "kontrolliert", "art": "foto", "hinweise": []}]
        route.fulfill(response=antwort, json=daten)

    pg.route(f"**/api/projekte/{slug}", projekt)
    gesendet = _abbruch_anfragen(pg)
    pg.goto(f"{basis}/ui/#/p/{slug}/generieren")
    pg.click("#gen")
    pg.wait_for_selector(".vg-abbrechen:visible")
    # Nein: nichts passiert
    pg.click(".vg-abbrechen")
    pg.wait_for_selector("#dlg[open]")
    assert "Wirklich abbrechen?" in pg.inner_text("#dlg")
    pg.click("#dlg button[value='nein']")
    pg.wait_for_selector("#dlg[open]", state="detached")
    pg.wait_for_timeout(300)
    assert gesendet == []
    assert pg.locator(".vg-abbrechen").is_enabled()
    # Ja: POST, Knopf gesperrt
    pg.click(".vg-abbrechen")
    pg.wait_for_selector("#dlg[open]")
    pg.click("#dlg button[value='ja']")
    pg.wait_for_function("document.querySelector('.vg-abbrechen').disabled")
    for _ in range(50):
        if gesendet:
            break
        pg.wait_for_timeout(100)
    assert gesendet == ["POST"]
    assert pg.inner_text(".vg-abbrechen") == "Wird abgebrochen …"


# ---------------------------------------------------------------- Feature 008: lange Dauer (T022)

def _lang_ereignisse(slug, *schritt_ereignisse):
    return (
        {"typ": "hallo", "t_jetzt": 30.0, "zustand": "laeuft", "art": "transkribieren", "slug": slug},
        {"typ": "plan", "t": 0.0, "schritte": [
            {"text": "Foto 1 von 2 wird gelesen", "gewicht": 1, "lang_nach_s": 1},
            {"text": "Foto 2 von 2 wird gelesen", "gewicht": 1, "lang_nach_s": 1}]},
        *schritt_ereignisse)


def test_vorgang_lang_weiter_warten_pro_schritt(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_lang_ereignisse(slug, {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"}))
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vg-lang:visible")
    assert "Das dauert länger als üblich" in pg.inner_text(".vg-lang")
    pg.click(".vg-weiter")
    assert pg.locator(".vg-lang").is_hidden()
    pg.wait_for_timeout(2500)  # Uhr tickt weiter: im selben Schritt kommt die Frage nicht wieder
    assert pg.locator(".vg-lang").is_hidden()
    assert pg.evaluate(f"sessionStorage.getItem('vg-weiter:{_JOB}:0')") == "1"

    # nächster Schritt läuft: Frage wieder möglich (Schlüssel von Schritt 0 bleibt gesetzt)
    sse_halter["body"] = _sse(*_lang_ereignisse(
        slug,
        {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "fertig"},
        {"typ": "schritt", "t": 0.2, "nr": 1, "zustand": "laeuft"}))
    pg.reload()
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang .vg-schritte li[data-zustand='laeuft']")
    pg.wait_for_selector(".vg-lang:visible")
    assert pg.evaluate(f"sessionStorage.getItem('vg-weiter:{_JOB}:1')") is None


def test_vorgang_lang_abbrechen_sendet_post(seite, sse_halter):
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    sse_halter["body"] = _sse(*_lang_ereignisse(slug, {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"}))
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    gesendet = _abbruch_anfragen(pg)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vg-lang:visible")
    pg.click(".vg-abbrechen-lang")
    for _ in range(50):
        if gesendet:
            break
        pg.wait_for_timeout(100)
    assert gesendet == ["POST"]
    assert pg.inner_text(".vg-abbrechen") == "Wird abgebrochen …"


# ---------------------------------------------------------------- Weitere Anbieter (API): Einrichten-Dialog (009 T015)

AN_SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"


def _an_programme(**aenderungen):
    """Antwort von /api/anbieter/programme: Codex bereit, Grok nicht installiert, Vibe nicht angemeldet.
    `aenderungen`: {vorlage: {feld: wert}} ändert einzelne Felder."""
    def eintrag(vorlage, name, **kw):
        e = {"vorlage": vorlage, "name": name, "installiert": True, "version": f"{vorlage} 1.2.3", "angemeldet": "ja",
             "anmeldung_hinweis": None, "problem": None, "warnung": None,
             "befehle": {"installieren": f"npm install -g {vorlage}", "anmelden": f"{vorlage} login", "installieren_hinweis": None},
             "agb": {"einstufung": "dokumentiert", "link": f"https://beispiel.at/{vorlage}/agb", "hinweis": f"Bedingungen von {name}."},
             "alter": {"text": f"Alter bei {name}: ab 13 Jahren.", "link": f"https://beispiel.at/{vorlage}/alter"},
             "training": {"text": f"Training bei {name}: Opt-out.", "link": f"https://beispiel.at/{vorlage}/training"},
             "hinweise": {"sicherheit": "SICHERHEITSSATZ.", "verbrauch": "VERBRAUCHSSATZ.", "personen": "PERSONENSATZ."}}
        e.update(kw)
        e.update(aenderungen.get(vorlage, {}))
        return e
    return [eintrag("codex", "Codex (ChatGPT-Abo)"),
            eintrag("grok", "Grok Build (SuperGrok)", installiert=False, version=None, angemeldet="unbekannt"),
            eintrag("vibe", "Mistral Vibe", angemeldet="nein",
                    agb={"einstufung": "unklar", "link": "https://beispiel.at/vibe/agb", "hinweis": "AGB UNKLAR."})]


class _AnbieterMock:
    """Fängt /api/anbieter/… und /api/ki im Browser ab: kein Netz, kein echter Anbieter."""

    def __init__(self, pg, *, test_ablauf=None):
        self.posts = {}                  # Pfad -> Liste der gesendeten Bodies
        self.profile = []                # API-Profile, die /api/ki liefert
        self.cli_profile = []            # CLI-Profile (Abo-Programme), die /api/ki liefert
        self.programme = _an_programme()  # Antwort von /api/anbieter/programme
        self.programme_abfragen = []     # Abfragen (True = mit ?neu=1)
        self.test_art = "api"
        self.standard = None
        self.abfragen = 0
        self.gruende = {}                # Punktname -> Grund, wird bei Zustand „fehler“ mitgeschickt
        self.modelle_antwort = None      # ersetzt die Standardantwort von /api/anbieter/modelle
        self.test_ablauf = test_ablauf or [
            ("laeuft", ["laeuft", "wartet", "wartet"]),
            ("laeuft", ["ok", "laeuft", "wartet"]),
            ("bestanden", ["ok", "ok", "ok"])]
        pg.route("**/api/ki", self._ki)
        pg.route("**/api/anbieter/programme*", self._programme)
        pg.route("**/api/anbieter/modelle", self._modelle)
        pg.route("**/api/anbieter/test", self._test_start)
        pg.route("**/api/anbieter/test/*", self._test_zustand)
        pg.route("**/api/anbieter/profile", self._profil)

    def _body(self, route):
        try:
            return route.request.post_data_json
        except Exception:
            return None

    def _ki(self, route):
        if route.request.method != "GET":
            return route.continue_()
        antwort = route.fetch()
        daten = antwort.json()
        daten["api_profile"] = self.profile
        daten["cli_profile"] = self.cli_profile
        if self.standard:
            daten["standard"] = self.standard
        route.fulfill(response=antwort, json=daten)

    def _programme(self, route):
        self.programme_abfragen.append("neu=1" in route.request.url)
        route.fulfill(json={"programme": self.programme})

    def _modelle(self, route):
        self.posts.setdefault("modelle", []).append(self._body(route))
        if self.modelle_antwort is not None:
            return route.fulfill(json=self.modelle_antwort)
        route.fulfill(json={"modelle": [
            {"id": "gpt-6-luna", "bilder": True, "empfohlen": True, "versteckt": False},   # der Server sortiert
            {"id": "alt-modell", "bilder": None, "empfohlen": False, "versteckt": False},
            {"id": "whisper-1", "bilder": None, "empfohlen": False, "versteckt": True}],
            "frei_eingeben": False, "warnung": None})

    def _test_start(self, route):
        body = self._body(route)
        self.posts.setdefault("test", []).append(body)
        self.test_art = (body or {}).get("art", "api")
        self.abfragen = 0
        route.fulfill(status=202, json={"test": "at-0123456789abcdef"})

    def _test_zustand(self, route):
        stufe = self.test_ablauf[min(self.abfragen, len(self.test_ablauf) - 1)]
        self.abfragen += 1
        punkte = [{"name": n, "zustand": z, "grund": self.gruende.get(n) if z == "fehler" else None,
                   "dauer_s": 1.2 if z == "ok" else None}
                  for n, z in zip(("programm" if self.test_art == "cli" else "text", "bild", "json"), stufe[1])]
        route.fulfill(json={"test": "at-0123456789abcdef", "zustand": stufe[0], "punkte": punkte,
                            "vorschlag_name": "Codex" if self.test_art == "cli" else "OpenAI gpt-6-luna", "json_stufe": 1})

    def _profil(self, route):
        body = self._body(route)
        self.posts.setdefault("profile", []).append(body)
        if self.test_art == "cli":
            ki = "cli:codex-1"
            self.cli_profile = [{"ki": ki, "kennung": "codex-1", "name": body["name"], "vorlage": "codex",
                                 "modell": "", "bereit": True}]
            if body.get("fuer") == "standard":
                self.standard = ki
            return route.fulfill(status=201, json={"ki": ki, "kennung": "codex-1", "name": body["name"], "modell": "",
                                                   "vorlage": "codex"})
        ki = "api:openai-1"
        self.profile = [{"ki": ki, "kennung": "openai-1", "name": body["name"], "vorlage": "openai",
                         "modell": "gpt-6-luna", "bereit": True}]
        if body.get("fuer") == "standard":
            self.standard = ki
        route.fulfill(status=201, json={"ki": ki, "kennung": "openai-1", "name": body["name"], "modell": "gpt-6-luna",
                                        "vorlage": "openai", "maske": "sk-…cdef"})


def test_anbieter_einrichten_ablauf(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    # ohne Profile öffnet der Knopf direkt den Dialog
    knopf = pg.locator(_ki_menue(pg, '[data-ki="api"]'))
    assert knopf.inner_text().strip() == "Weitere Anbieter" and pg.locator(".ki-api-wahl").count() == 0
    knopf.click()
    pg.wait_for_selector(".an-dlg")
    pg.wait_for_selector('[data-vorlage="openai"]')
    assert [pg.locator("[data-vorlage]").nth(i).get_attribute("data-vorlage") for i in range(8)] == [
        "openai", "xai", "openrouter", "mistral", "groq", "deepseek", "lmstudio", "eigen"]
    _kein_querscroll(pg)
    pg.click('[data-vorlage="openai"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-dlg :text('ChatGPT-Plus-Abo')")
    assert "Jede Lernseite kostet bei OpenAI" in pg.inner_text(".an-dlg")
    _kein_querscroll(pg)
    pg.click("text=Verstanden")
    assert pg.get_attribute("#anSchluessel", "type") == "password" and pg.get_attribute("#anSchluessel", "autocomplete") == "off"
    assert pg.get_attribute("text=Wo bekomme ich einen Schlüssel?", "href") == "https://platform.openai.com/api-keys"
    pg.fill("#anSchluessel", AN_SCHLUESSEL)
    pg.click("#anWeiter")
    pg.wait_for_selector("[data-modell]")
    # der Schlüssel steht nach dem Weitergehen nicht mehr im DOM
    assert pg.locator("input[type=password]").count() == 0 and AN_SCHLUESSEL not in pg.content()
    assert mock.posts["modelle"] == [{"vorlage": "openai", "schluessel": AN_SCHLUESSEL}]
    modelle = [pg.locator("[data-modell]").nth(i).get_attribute("data-modell") for i in range(pg.locator("[data-modell]").count())]
    assert modelle == ["gpt-6-luna", "alt-modell"] and pg.locator("[data-modell] .an-empfohlen").count() == 1
    assert pg.locator('[data-modell="gpt-6-luna"] .an-bild').count() == 1
    assert pg.get_attribute('[data-modell="gpt-6-luna"]', "aria-checked") == "true"   # Empfehlung vorgewählt
    pg.check("#anAlle")
    assert pg.locator('[data-modell="whisper-1"]').count() == 1
    pg.fill("#anSuche", "alt")
    assert [pg.locator("[data-modell]").nth(i).get_attribute("data-modell") for i in range(pg.locator("[data-modell]").count())] == ["alt-modell"]
    pg.fill("#anSuche", "")
    _kein_querscroll(pg)
    pg.click("#anTesten")
    pg.wait_for_selector("[data-punkt=text]")
    assert pg.locator("[data-punkt]").count() == 3 and pg.locator("#anTestAbbrechen").count() == 1
    _kein_querscroll(pg)
    pg.wait_for_selector("#anName", timeout=15000)   # alle Punkte ok → Namensschritt
    assert mock.posts["test"] == [{"vorlage": "openai", "modell": "gpt-6-luna", "schluessel": AN_SCHLUESSEL}]
    assert pg.input_value("#anName") == "OpenAI gpt-6-luna"
    assert pg.locator("#anFuerProjekt").count() == 0   # nur im Projekt
    pg.fill("#anName", "Mein ChatGPT")
    pg.check("#anFuerStandard")
    _kein_querscroll(pg)
    pg.click("#anSpeichern")
    pg.wait_for_selector(".an-dlg", state="detached")
    assert mock.posts["profile"] == [{"test": "at-0123456789abcdef", "name": "Mein ChatGPT", "fuer": "standard"}]
    assert AN_SCHLUESSEL not in json.dumps(mock.posts["profile"])
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert pg.locator(".ki-api-wahl option:checked").inner_text() == "Mein ChatGPT"
    assert pg.get_attribute('.ki-schalter [data-ki="api"]', "aria-checked") == "true"
    assert [o for o in pg.locator(".ki-api-wahl option").all_inner_texts()] == ["Mein ChatGPT", "+ Neue KI einrichten"]
    _kein_querscroll(pg)


def test_anbieter_lmstudio_ohne_kostenhinweis_und_optionaler_schluessel(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.click('[data-vorlage="lmstudio"]')
    pg.click("#anWeiter")
    text = pg.inner_text(".an-dlg")
    assert "Alles bleibt auf deinem Rechner, es kostet nichts." in text
    assert "ChatGPT-Plus-Abo" not in text and "etwas Geld" not in text
    pg.click("text=Verstanden")
    assert "Leer lassen, wenn dein Anbieter keinen verlangt." in pg.inner_text(".an-dlg")
    assert pg.locator("text=Wo bekomme ich einen Schlüssel?").count() == 0
    pg.click("#anWeiter")   # leer lassen genügt
    pg.wait_for_selector("[data-modell]")
    assert mock.posts["modelle"] == [{"vorlage": "lmstudio"}]


def test_anbieter_kreuz_bricht_in_jedem_schritt_ab(seite):
    pg, _, _, _ = seite
    _AnbieterMock(pg)
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.wait_for_selector('[data-vorlage="lmstudio"]')
    kreuz = pg.locator(".an-dlg #anX")
    assert kreuz.count() == 1 and kreuz.get_attribute("aria-label")
    _kein_querscroll(pg)
    kreuz.click()                                    # Schritt 1
    pg.wait_for_selector(".an-dlg", state="detached")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.click('[data-vorlage="lmstudio"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-dlg :text('Verstanden')")
    assert pg.locator(".an-dlg #anX").count() == 1   # auch in späteren Schritten
    pg.click(".an-dlg #anX")
    pg.wait_for_selector(".an-dlg", state="detached")


def test_anbieter_schliessen_waehrend_des_tests_bricht_ab(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg, test_ablauf=[("laeuft", ["laeuft", "wartet", "wartet"])])
    abbrueche = []
    pg.route("**/api/anbieter/test/*/abbrechen", lambda r: (abbrueche.append(r.request.url), r.fulfill(json={}))[1])
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.click('[data-vorlage="lmstudio"]')
    pg.click("#anWeiter")
    pg.click("text=Verstanden")
    pg.click("#anWeiter")
    pg.wait_for_selector("[data-modell]")
    pg.click("[data-modell]")
    pg.click("#anTesten")
    pg.wait_for_selector("[data-punkt=text][data-zustand=laeuft]")
    pg.keyboard.press("Escape")
    pg.wait_for_selector(".an-dlg", state="detached")
    assert len(abbrueche) == 1 and abbrueche[0].endswith("/api/anbieter/test/at-0123456789abcdef/abbrechen")


def test_anbieter_knopf_mit_profilen_zeigt_auswahlfeld_und_neu_einrichten(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    mock.profile = [
        {"ki": "api:openai-1", "kennung": "openai-1", "name": "<b>Mein</b> ChatGPT", "vorlage": "openai",
         "modell": "gpt-6-luna", "bereit": True},
        {"ki": "api:eigen-1", "kennung": "eigen-1", "name": "Ohne Schlüssel", "vorlage": "openai", "modell": "m",
         "bereit": False}]
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator(".ki-api-wahl").count() == 0   # erst nach dem Klick auf „API“
    puts = []
    pg.route("**/api/ki", lambda r: (puts.append(r.request.post_data_json), r.fulfill(json={}))[1]
             if r.request.method == "PUT" else _AnbieterMock._ki(mock, r))
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert puts == [{"standard": "api:openai-1"}]   # erstes bereites API-Profil gewählt
    texte = pg.locator(".ki-api-wahl option").all_inner_texts()
    assert texte == ["<b>Mein</b> ChatGPT", "Ohne Schlüssel (kein Schlüssel)", "+ Neue KI einrichten"]   # nur Text, kein HTML
    assert pg.locator(".ki-api-wahl option").nth(1).is_disabled()
    assert pg.locator(".ki-schalter b").count() == 0
    pg.select_option(".ki-api-wahl", "+neu")
    pg.wait_for_selector(".an-dlg")
    _kein_querscroll(pg)


def test_anbieter_profil_fehlt_im_projekt(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    p = projekte[0]
    _api(basis, "PATCH", f"/projekte/{p['slug']}", {"modell": "claude_code"})
    _AnbieterMock(pg)
    pg.route(f"**/api/projekte/{p['slug']}", lambda r: r.fulfill(json={**r.fetch().json(), "modell": "api:weg-1"})
             if r.request.method == "GET" else r.continue_())
    pg.goto(f"{basis}/ui/#/p/{p['slug']}")
    pg.reload()
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert pg.get_attribute('.ki-schalter [data-ki="api"]', "aria-checked") == "true"
    assert pg.locator(".ki-api-wahl option:checked").inner_text() == "⚠ Profil fehlt"
    assert "Wähle eine andere KI" in pg.get_attribute(".ki-api-wahl", "title")
    assert pg.locator(".ki-api-wahl option:checked").is_disabled()


# ---------------------------------------------------------------- Mehrere API-Profile (009 T019), ungeeignetes Modell (T020), eigener Anbieter (T021)

def _zwei_profile(mock):
    mock.profile = [
        {"ki": "api:eigen-1", "kennung": "eigen-1", "name": "Mein eigen-1", "vorlage": "eigen", "modell": "m1", "bereit": True},
        {"ki": "api:eigen-2", "kennung": "eigen-2", "name": "Mein eigen-2", "vorlage": "eigen", "modell": "m2", "bereit": True}]


def test_anbieter_projekt_mit_zweitem_profil_und_wechsel(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    slug = projekte[0]["slug"]
    mock = _AnbieterMock(pg)
    _zwei_profile(mock)
    projekt = {"modell": "api:eigen-2"}
    puts, patches = [], []

    def ki(route):
        if route.request.method == "PUT":
            puts.append(route.request.post_data_json)
            return route.fulfill(json={})
        mock._ki(route)

    def proj(route):
        if route.request.method == "PATCH":
            patches.append(route.request.post_data_json)
            projekt.update(route.request.post_data_json)
            return route.fulfill(json={})
        route.fulfill(response=route.fetch(), json={**route.fetch().json(), "modell": projekt["modell"]})

    pg.route("**/api/ki", ki)
    pg.route(f"**/api/projekte/{slug}", proj)
    pg.goto(f"{basis}/ui/#/p/{slug}")
    pg.reload()
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert pg.get_attribute('.ki-schalter [data-ki="api"]', "aria-checked") == "true"
    assert pg.locator(".ki-api-wahl option:checked").inner_text() == "Mein eigen-2"
    pg.select_option(".ki-api-wahl", "api:eigen-1")
    for _ in range(50):
        if patches:
            break
        pg.wait_for_timeout(100)
    assert puts == [{"standard": "api:eigen-1"}] and patches == [{"modell": "api:eigen-1"}]
    pg.wait_for_function("document.querySelector('.ki-api-wahl option:checked')?.textContent === 'Mein eigen-1'")
    _kein_querscroll(pg)


def _bis_modellwahl(pg):
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.click('[data-vorlage="openai"]')
    pg.click("#anWeiter")
    pg.click("text=Verstanden")
    pg.fill("#anSchluessel", AN_SCHLUESSEL)
    pg.click("#anWeiter")
    pg.wait_for_selector("[data-modell]")


def test_anbieter_durchgefallener_test_anderes_modell_waehlen(seite):
    pg, _, _, _ = seite
    grund = "Dieses Modell kann keine Bilder lesen. genUt braucht das, um deine Fotos abzuschreiben. Wähle ein anderes Modell."
    mock = _AnbieterMock(pg, test_ablauf=[("durchgefallen", ["ok", "fehler", "wartet"])])
    mock.gruende = {"bild": grund}
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    _bis_modellwahl(pg)
    pg.click("#anTesten")
    pg.wait_for_selector("#anAnderes")
    assert pg.get_attribute("[data-punkt=bild]", "data-zustand") == "fehler"
    assert grund in pg.inner_text("[data-punkt=bild]")
    assert pg.get_attribute("[data-punkt=json]", "data-zustand") == "wartet"
    assert pg.locator("#anSpeichern").count() == 0 and pg.locator("#anName").count() == 0
    assert AN_SCHLUESSEL not in pg.content()
    _kein_querscroll(pg)
    pg.click("#anAnderes")
    pg.wait_for_selector("[data-modell]")
    assert "OpenAI: Modell wählen" in pg.inner_text(".an-dlg")           # Vorlage unverändert
    assert pg.locator("input[type=password]").count() == 0 and AN_SCHLUESSEL not in pg.content()   # Schlüssel nicht im DOM
    mock.test_ablauf = [("bestanden", ["ok", "ok", "ok"])]
    pg.click('[data-modell="alt-modell"]')
    pg.click("#anTesten")
    pg.wait_for_selector("#anName", timeout=15000)
    assert mock.posts["test"] == [
        {"vorlage": "openai", "modell": "gpt-6-luna", "schluessel": AN_SCHLUESSEL},
        {"vorlage": "openai", "modell": "alt-modell", "schluessel": AN_SCHLUESSEL}]
    assert mock.posts["modelle"] == [{"vorlage": "openai", "schluessel": AN_SCHLUESSEL}]   # kein zweiter Abruf nötig


def test_anbieter_eigener_anbieter_adresse_warnung_und_freies_modell(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    mock.modelle_antwort = {"modelle": [], "frei_eingeben": True, "warnung": "unverschluesselt"}
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.click('[data-vorlage="eigen"]')
    assert pg.is_disabled("#anWeiter")
    for ungueltig in ("", "ftp://x", "beispiel.at/v1", "http://"):
        pg.fill("#anUrl", ungueltig)
        assert pg.is_disabled("#anWeiter"), ungueltig
    pg.fill("#anUrl", "http://beispiel.at/v1")
    assert not pg.is_disabled("#anWeiter")
    pg.click("#anWeiter")
    assert "diesem Anbieter" in pg.inner_text(".an-dlg")
    pg.click("text=Verstanden")
    assert "Schlüssel (kann leer bleiben)" in pg.inner_text(".an-dlg")
    pg.click("#anWeiter")       # Schlüssel leer lassen
    pg.wait_for_selector("#anTrotzdem")
    assert mock.posts["modelle"] == [{"vorlage": "eigen", "url": "http://beispiel.at/v1"}]
    assert "nicht verschlüsselt" in pg.inner_text(".an-dlg") and pg.locator(".an-aktionen .primary").is_disabled()
    pg.check("#anTrotzdem")
    pg.click(".an-aktionen .primary")
    pg.wait_for_selector("#anModellFrei")                                 # Anbieter liefert keine Liste → freie Eingabe
    assert pg.is_disabled("#anTesten")
    pg.fill("#anModellFrei", "mein-modell")
    pg.click("#anTesten")
    pg.wait_for_selector("[data-punkt=text]")
    assert mock.posts["test"] == [{"vorlage": "eigen", "url": "http://beispiel.at/v1", "modell": "mein-modell"}]
    _kein_querscroll(pg)



# ---------------------------------------------------------------- Weitere Anbieter: Abo-Programme (009 T040–T042)

def _cli_oeffnen(pg, mock):
    """Dialog öffnen (ohne Profile öffnet der Knopf direkt den Dialog) und warten, bis die Programme da sind."""
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.wait_for_selector(".an-dlg")
    pg.wait_for_selector("[data-programm]")


def test_anbieter_cli_gruppe_zeigt_drei_programme(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    _cli_oeffnen(pg, mock)
    ueberschriften = pg.locator(".an-dlg h3.an-gruppe").all_inner_texts()
    assert ueberschriften == ["Mit API-Schlüssel", "Mit deinem Abo-Programm"]
    assert [pg.locator("[data-programm]").nth(i).get_attribute("data-programm") for i in range(3)] == ["codex", "grok", "vibe"]
    assert pg.locator('[data-programm="codex"] .chip').count() == 1 and pg.locator('[data-programm="grok"] .chip').count() == 0
    assert pg.is_disabled("#anWeiter")
    pg.click('[data-programm="codex"]')
    assert pg.get_attribute('[data-programm="codex"]', "aria-checked") == "true" and not pg.is_disabled("#anWeiter")
    pg.click('[data-vorlage="openai"]')          # nur eine Auswahl über beide Gruppen
    assert pg.get_attribute('[data-programm="codex"]', "aria-checked") == "false"
    _kein_querscroll(pg)


def test_anbieter_cli_einrichten_ablauf(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    _cli_oeffnen(pg, mock)
    pg.click('[data-programm="codex"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-programm")
    text = pg.inner_text(".an-programm")
    assert "Programm gefunden (codex 1.2.3)" in text and "Angemeldet" in text
    for satz in ("SICHERHEITSSATZ.", "VERBRAUCHSSATZ.", "PERSONENSATZ.", "Bedingungen von Codex (ChatGPT-Abo).",
                 "Alter bei Codex (ChatGPT-Abo): ab 13 Jahren.", "Training bei Codex (ChatGPT-Abo): Opt-out."):
        assert satz in text, satz
    hrefs = pg.eval_on_selector_all(".an-hinweise a", "a => a.map(x => x.href)")
    assert hrefs == ["https://beispiel.at/codex/agb", "https://beispiel.at/codex/alter", "https://beispiel.at/codex/training"]
    assert pg.locator(".an-befehl").count() == 0 and pg.locator("#anTesten").is_enabled()
    assert pg.locator("details.an-erweitert[open]").count() == 0
    _kein_querscroll(pg)
    pg.click("details.an-erweitert summary")
    pg.fill("#anCliModell", "gpt-6-luna")
    pg.click("#anTesten")
    pg.wait_for_selector("[data-punkt=programm]")
    assert [pg.locator("[data-punkt]").nth(i).get_attribute("data-punkt") for i in range(3)] == ["programm", "bild", "json"]
    assert "Programm und Anmeldung" in pg.inner_text(".an-punkte")
    _kein_querscroll(pg)
    pg.wait_for_selector("#anName", timeout=15000)
    assert mock.posts["test"] == [{"art": "cli", "vorlage": "codex", "modell": "gpt-6-luna"}]
    assert pg.input_value("#anName") == "Codex"
    pg.check("#anFuerStandard")
    pg.click("#anSpeichern")
    pg.wait_for_selector(".an-dlg", state="detached")
    assert mock.posts["profile"] == [{"test": "at-0123456789abcdef", "name": "Codex", "fuer": "standard"}]
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert pg.locator(".ki-api-wahl option:checked").inner_text() == "Codex (Abo)"      # Schalter zeigt „Codex (Abo)“
    assert pg.get_attribute('.ki-schalter [data-ki="api"]', "aria-checked") == "true"
    _kein_querscroll(pg)


def test_anbieter_cli_nicht_installiert_befehl_sichtbar_weiter_gesperrt(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    _cli_oeffnen(pg, mock)
    pg.click('[data-programm="grok"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-programm")
    assert "Programm nicht gefunden" in pg.inner_text(".an-programm")
    assert pg.inner_text('[data-befehl="installieren"] code') == "npm install -g grok"
    assert pg.inner_text('[data-befehl="anmelden"] code') == "grok login"
    assert pg.locator("#an-kopieren-installieren").count() == 1
    assert pg.is_disabled("#anTesten")                                   # „Weiter“ gesperrt
    _kein_querscroll(pg)
    # installiert und angemeldet → „Erneut prüfen“ holt den neuen Stand (?neu=1) und gibt den Test frei
    mock.programme = _an_programme(grok={"installiert": True, "version": "grok 9", "angemeldet": "ja"})
    pg.click("#anNeuPruefen")
    pg.wait_for_selector("#anTesten:not([disabled])")
    assert mock.programme_abfragen[-1] is True and "Programm gefunden (grok 9)" in pg.inner_text(".an-programm")
    assert pg.locator('[data-befehl="installieren"]').count() == 0


def test_anbieter_cli_kein_befehl_fuer_das_system(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    mock.programme = _an_programme(grok={"befehle": {"installieren": None, "anmelden": "grok login", "installieren_hinweis": None}})
    _cli_oeffnen(pg, mock)
    pg.click('[data-programm="grok"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-programm")
    assert "Für dein System gibt es Grok Build (SuperGrok) nicht." in pg.inner_text(".an-programm")
    assert pg.locator("[data-befehl]").count() == 0 and pg.is_disabled("#anTesten")
    _kein_querscroll(pg)


def test_anbieter_cli_vibe_agb_hinweis_nicht_angemeldet_und_sperre(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    _cli_oeffnen(pg, mock)
    pg.click('[data-programm="vibe"]')
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-programm")
    assert "Nicht angemeldet" in pg.inner_text(".an-programm")
    assert pg.get_attribute('[data-hinweis="agb"]', "class") == "an-warnung"      # Einstufung „unklar“ fällt auf
    assert "AGB UNKLAR." in pg.inner_text('[data-hinweis="agb"]')
    assert pg.inner_text('[data-befehl="anmelden"] code') == "vibe login"
    assert pg.is_disabled("#anTesten")                                          # nicht angemeldet
    # „unbekannt“ erlaubt den Test; eine nicht abschaltbare Hooks-Datei sperrt ihn wieder
    mock.programme = _an_programme(vibe={"angemeldet": "unbekannt", "anmeldung_hinweis": "Vermutlich angemeldet."})
    pg.click("#anNeuPruefen")
    pg.wait_for_selector("#anTesten:not([disabled])")
    assert "Vermutlich angemeldet." in pg.inner_text(".an-programm")
    mock.programme = _an_programme(vibe={"angemeldet": "ja", "problem": "Hooks <b>aktiv</b>"})
    pg.click("#anNeuPruefen")
    pg.wait_for_selector('[data-hinweis="problem"]')
    assert pg.inner_text('[data-hinweis="problem"]') == "Hooks <b>aktiv</b>" and pg.locator(".an-programm b").count() == 0
    assert pg.is_disabled("#anTesten")
    _kein_querscroll(pg)


def test_anbieter_cli_test_durchgefallen_zurueck_zum_programm(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg, test_ablauf=[("durchgefallen", ["ok", "fehler", "wartet"])])
    mock.gruende = {"bild": "Dieses Modell kann keine Bilder lesen."}
    _cli_oeffnen(pg, mock)
    pg.click('[data-programm="codex"]')
    pg.click("#anWeiter")
    pg.click("#anTesten")
    pg.wait_for_selector("[data-punkt=bild][data-zustand=fehler]")
    assert "kann keine Bilder lesen" in pg.inner_text(".an-punkte")
    assert pg.locator("#anNochmal").count() == 1
    pg.click("#anAnderes")
    pg.wait_for_selector(".an-programm")


def test_anbieter_cli_schalter_zeigt_abo_und_fehlendes_programm(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    mock.cli_profile = [
        {"ki": "cli:codex-1", "kennung": "codex-1", "name": "<i>Mein</i> Codex", "vorlage": "codex", "modell": "", "bereit": True},
        {"ki": "cli:vibe-1", "kennung": "vibe-1", "name": "Vibe", "vorlage": "vibe", "modell": "", "bereit": False}]
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    puts = []
    pg.route("**/api/ki", lambda r: (puts.append(r.request.post_data_json), r.fulfill(json={}))[1]
             if r.request.method == "PUT" else _AnbieterMock._ki(mock, r))
    pg.click(_ki_menue(pg, '[data-ki="api"]'))
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert puts == [{"standard": "cli:codex-1"}]
    assert pg.get_attribute(".ki-api-wahl", "aria-label") == "Weitere Anbieter"
    assert pg.locator(".ki-api-wahl option").all_inner_texts() == [
        "<i>Mein</i> Codex (Abo)", "Vibe (Abo) (Programm fehlt)", "+ Neue KI einrichten"]
    assert pg.locator(".ki-api-wahl option").nth(1).is_disabled() and pg.locator(".ki-schalter i").count() == 0
    _kein_querscroll(pg)


def test_anbieter_cli_projekt_ohne_profil_zeigt_profil_fehlt(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    p = projekte[0]
    _api(basis, "PATCH", f"/projekte/{p['slug']}", {"modell": "claude_code"})
    _AnbieterMock(pg)
    pg.route(f"**/api/projekte/{p['slug']}", lambda r: r.fulfill(json={**r.fetch().json(), "modell": "cli:weg-1"})
             if r.request.method == "GET" else r.continue_())
    pg.goto(f"{basis}/ui/#/p/{p['slug']}")
    pg.reload()
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    assert pg.get_attribute('.ki-schalter [data-ki="api"]', "aria-checked") == "true"
    assert pg.locator(".ki-api-wahl option:checked").inner_text() == "⚠ Profil fehlt"
    assert pg.locator(".ki-api-wahl option:checked").is_disabled()


# ---------------------------------------------------------------- Einstellungen: Standards, Daten, Geduld (010 T013–T016)

def _einst_oeffnen(pg, bereich):
    pg.evaluate(f"location.hash = '#/einstellungen/{bereich}'")
    pg.wait_for_selector(f'.einst-nav a[data-bereich="{bereich}"][aria-current="page"]')
    pg.wait_for_selector(".einst-karte")


def _feld(pg, id):
    return pg.locator(f'[data-einst="{id}"]:not(.einst-status)')


def _einst_status(pg, id):
    return pg.locator(f'.einst-status[data-einst="{id}"]')


def test_einst_standards_gelten_fuer_neue_projekte(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    _einst_oeffnen(pg, "standards")
    assert "Gilt nur für neue Projekte" in pg.inner_text(".einst")
    feld = _feld(pg, 'standards.quiz_pro_thema')
    feld.fill("8")
    pg.wait_for_function("document.querySelector('.einst-status[data-einst=\"standards.quiz_pro_thema\"]').textContent.includes('Gespeichert')")
    _kein_querscroll(pg)
    pg.evaluate("location.hash = '#/'")
    pg.wait_for_selector("#neuBtn")
    pg.click("#neuBtn")
    pg.click("#dlg .mehr-optionen > summary")
    pg.wait_for_selector("#dlg[open] select[name=karten]")
    assert pg.locator('#dlg input[name="quiz"]').input_value() == "8"
    assert pg.locator('#dlg select[name="farbschema"] option').first.inner_text() == "Wie Standard (Nach Fach)"
    assert pg.locator('#dlg select[name="farbschema"] option').count() == 8   # „Wie Standard“ + sieben Schemata
    assert pg.locator('#dlg select[name="karten"] option').count() == 11      # automatisch + 1 bis 10
    _kein_querscroll(pg)
    # zu langer Name: Meldung am Feld statt stillem Kürzen
    pg.fill('#dlg input[name="name"]', "x" * 121)
    assert pg.eval_on_selector('#dlg input[name="name"]', "e => e.validationMessage") == "Höchstens 120 Zeichen, das sind 121."
    pg.fill('#dlg input[name="name"]', "Mit Standards")
    pg.select_option('#dlg select[name="fach"]', "mathe")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_function("location.hash.startsWith('#/p/')")
    slug = pg.evaluate("location.hash").split("/")[2]
    assert _api(basis, "GET", f"/projekte/{slug}")["einstellungen"]["quiz_pro_thema"] == 8
    # bestehende Projekte bleiben unverändert
    assert _api(basis, "GET", f"/projekte/{projekte[0]['slug']}")["einstellungen"]["quiz_pro_thema"] == 5


def test_einst_ungueltiger_wert_zeigt_fehler_und_springt_zurueck(seite):
    pg, _, _, _ = seite
    _einst_oeffnen(pg, "standards")
    feld = _feld(pg, 'standards.quiz_pro_thema')
    feld.fill("50")
    status = _einst_status(pg, "standards.quiz_pro_thema")
    pg.wait_for_function("document.querySelector('.einst-status[data-einst=\"standards.quiz_pro_thema\"]').textContent.includes('erlaubt')")
    assert "0 bis 10" in status.inner_text() and status.get_attribute("role") == "alert"
    assert feld.input_value() == "5"


def test_einst_lernplan_aus_laedt_neu_und_blendet_menue_aus(seite):
    pg, _, _, _ = seite
    assert pg.locator('header.kopf nav a', has_text="Lernplan").count() == 1
    _einst_oeffnen(pg, "daten")
    with pg.expect_navigation():
        _feld(pg, 'funktionen.lernplan').uncheck()
    pg.wait_for_selector(".einst-karte")
    assert pg.locator('header.kopf nav a', has_text="Lernplan").count() == 0
    assert not _feld(pg, 'funktionen.lernplan').is_checked()
    # Zustand zurückstellen, damit andere Läufe desselben Servers nichts merken
    with pg.expect_navigation():
        _feld(pg, 'funktionen.lernplan').check()


def test_einst_daten_ordner_info_und_port_hinweis(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    _einst_oeffnen(pg, "daten")
    stand = _api(basis, "GET", "/einstellungen")
    assert pg.inner_text("[data-ordner]") == stand["daten"]["projekte_ordner"]
    assert f"{len(projekte)} Projekte" in pg.inner_text(".einst-daten")
    assert pg.inner_text('[data-info="version"]') == stand["info"]["version"]
    assert pg.inner_text('[data-info="config"]') == stand["info"]["config_pfad"]
    assert pg.locator('[data-aktion="kopieren"]').count() == 1
    assert pg.locator('[data-aktion="ordner-oeffnen"]').count() == (1 if stand["daten"]["ordner_oeffnen"] else 0)
    assert pg.locator('[data-aktion="hinweise-lesen"]').count() == 1 and pg.locator('[data-aktion="tour-starten"]').count() == 1
    # Port: Neustart-Hinweis mit dem tatsächlichen Port
    aktiv = stand["server_port_aktiv"]
    neu = 20000 if aktiv != 20000 else 20001
    _feld(pg, 'server.port').fill(str(neu))
    pg.wait_for_function(f"document.querySelector('[data-neustart=\"server.port\"]').textContent.includes('{aktiv}')")
    assert "Neustart" in pg.inner_text('[data-neustart="server.port"]')
    _kein_querscroll(pg)


def test_einst_lesefehler_zeigt_kasten_und_sperrt_felder(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    pfad = Path(_api(basis, "GET", "/einstellungen")["info"]["config_pfad"])
    vorher = pfad.read_text(encoding="utf-8")
    try:
        pfad.write_text(vorher + "\n[kaputt\n", encoding="utf-8")
        _einst_oeffnen(pg, "standards")
        pg.wait_for_selector(".einst-fehler")
        assert "fehlerhaft" in pg.inner_text(".einst-fehler")
        assert _feld(pg, 'standards.quiz_pro_thema').is_disabled()
        _kein_querscroll(pg)
    finally:
        pfad.write_text(vorher, encoding="utf-8")


@pytest.mark.parametrize("bereich", ["ki", "aussehen", "standards", "daten"])
def test_einst_360px_und_tastatur(seite, bereich):
    pg, _, _, _ = seite
    _einst_oeffnen(pg, bereich)
    _kein_querscroll(pg)
    ids = pg.eval_on_selector_all(".einst-karte [data-einst]:not(.einst-status)", "els => els.map(e => e.dataset.einst)")
    erreicht = set()
    pg.locator(".einst-nav a").first.focus()
    for _ in range(60):
        pg.keyboard.press("Tab")
        erreicht.add(pg.evaluate("(document.activeElement.dataset || {}).einst || (document.activeElement.closest('[data-einst]') || {dataset: {}}).dataset.einst || ''"))
    assert set(ids) <= erreicht, set(ids) - erreicht


def test_vorgang_geduld_nie_fragt_nicht(seite, sse_halter):
    """Plan mit lang_nach_s: null (Geduld „nie“): auch nach mehr als 2 s keine Frage (T015)."""
    pg, gruppe, projekte, _ = seite
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    ereignisse = list(_lang_ereignisse(slug, {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"}))
    ereignisse[1] = {"typ": "plan", "t": 0.0, "schritte": [
        {"text": "Foto 1 von 2 wird gelesen", "gewicht": 1, "lang_nach_s": None},
        {"text": "Foto 2 von 2 wird gelesen", "gewicht": 1, "lang_nach_s": None}]}
    sse_halter["body"] = _sse(*ereignisse)
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector(".vorgang .vg-schritte li[data-zustand='laeuft']")
    pg.wait_for_timeout(2500)
    assert pg.locator(".vg-lang").is_hidden()


# ---------------------------------------------------------------- Einstellungen: KI verwalten (010 T018–T020, T043, T044)

def _config_pfad(pg) -> Path:
    return Path(_api(pg.url.split("/ui/")[0], "GET", "/einstellungen")["info"]["config_pfad"])


API_PROFIL = ('\n[api.eigen-1]\nname = "<b>Mein</b> Anbieter"\nvorlage = "openai"\nurl = "https://api.openai.com/v1"\n'
              'modell = "gpt-6-luna"\n')
CLI_PROFIL = '\n[cli.codex-1]\nname = "Mein Codex"\nvorlage = "codex"\nmodell = ""\n'


def _profile_schreiben(pg, *texte):
    pfad = _config_pfad(pg)
    pfad.write_text(pfad.read_text(encoding="utf-8") + "".join(texte), encoding="utf-8")


def _zustaende_abfangen(pg, **zustand):
    """/api/ki/zustaende, das Modul ki_einrichtung und der Test der eingebauten KIs ohne echte Erkennung."""
    z = {"claude_code": ("bereit", ""), "gemini": ("nicht_eingerichtet", "Kein Schlüssel"), "ollama": ("problem", "Ollama läuft nicht")}
    z.update(zustand)
    pg.route("**/api/ki/zustaende*", lambda r: r.fulfill(json={"zustaende": [
        {"name": n, "zustand": a, "ursache": u, "aktion": "", "geprueft": 0, "auftrag": None} for n, (a, u) in z.items()],
        "keine_bereit": False}))
    pg.route("**/api/modelle/*/test", lambda r: r.fulfill(json={"ok": r.request.url.split("/")[-2] == "claude_code",
                                                                  "fehler": "Keine Verbindung"}))


def _ki_bereich(pg):
    pg.evaluate("location.hash = '#/einstellungen/ki'")
    pg.wait_for_selector('.einst-nav a[data-bereich="ki"][aria-current="page"]')
    pg.wait_for_selector("[data-ki-karte]")


def _auswahl_wird(pg, basis: str, erwartet: list[str]) -> None:
    """Wartet auf die gespeicherte Auswahl: Das Häkchen selbst ist schon vor der Antwort des Servers gesetzt."""
    for _ in range(50):
        if _api(basis, "GET", "/ki")["auswahl"] == erwartet:
            break
        pg.wait_for_timeout(100)
    assert _api(basis, "GET", "/ki")["auswahl"] == erwartet


def test_einst_ki_karten_zustaende_testen_und_schalter(seite):
    pg, _, _, _ = seite
    _zustaende_abfangen(pg)
    pg.route("**/api/ki", lambda r: r.fulfill(response=r.fetch(), json={**r.fetch().json(), "module": [*r.fetch().json()["module"], "ki_einrichtung"]})
             if r.request.method == "GET" else r.continue_())
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    _ki_bereich(pg)
    pg.wait_for_function("document.querySelector('[data-zustand=\"claude_code\"]').textContent.includes('bereit')")
    assert "nicht eingerichtet" in pg.inner_text('[data-zustand="gemini"]')
    assert "Problem" in pg.inner_text('[data-zustand="ollama"]')
    # „Einrichten“ kommt vom Modul: nicht bei bereitem Claude, ja bei Gemini
    pg.wait_for_selector('[data-ki-karte="gemini"] [data-aktion="einrichten"]')
    assert pg.locator('[data-ki-karte="claude_code"] [data-aktion="einrichten"]').count() == 0
    assert "Nur eingerichtete KIs sind wählbar" in pg.inner_text(".einst")
    pg.click('[data-aktion="testen"][data-ki="claude_code"]')
    pg.wait_for_function("document.querySelector('[data-test=\"claude_code\"]').textContent.includes('antwortet')")
    pg.click('[data-aktion="testen"][data-ki="ollama"]')
    pg.wait_for_function("document.querySelector('[data-test=\"ollama\"]').textContent.includes('Keine Verbindung')")
    _kein_querscroll(pg)
    # Standardmäßig im Schalter: Claude und Gemini. Gemini lösen → Claude bleibt als Letzter gesperrt.
    assert pg.locator('[data-pin="claude_code"]').is_checked() and pg.locator('[data-pin="gemini"]').is_checked()
    assert not pg.locator('[data-pin="ollama"]').is_checked()
    pg.locator('[data-pin="gemini"]').uncheck()
    pg.wait_for_function("document.querySelector('[data-pin=\"gemini\"]')?.checked === false && document.querySelector('[data-pin=\"claude_code\"]')?.disabled")
    basis = pg.url.split("/ui/")[0]
    assert _api(basis, "GET", "/ki")["auswahl"] == ["claude_code"]
    pg.locator('[data-pin="ollama"]').check()
    _auswahl_wird(pg, basis, ["claude_code", "ollama"])
    _kein_querscroll(pg)


def test_einst_ki_api_profil_umbenennen_loeschen_und_409(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    _profile_schreiben(pg, API_PROFIL)
    # ein Projekt nutzt das Profil (Modell direkt in der Datei: ohne Schlüssel lässt der Server es nicht zu)
    ordner = Path(_api(basis, "GET", "/einstellungen")["daten"]["projekte_ordner"])
    datei = ordner / projekte[0]["slug"] / "projekt.json"
    meta = json.loads(datei.read_text(encoding="utf-8")); meta["modell"] = "api:eigen-1"
    datei.write_text(json.dumps(meta), encoding="utf-8")
    _ki_bereich(pg)
    pg.wait_for_selector('[data-profil="api:eigen-1"]')
    zeile = pg.locator('[data-profil="api:eigen-1"]')
    assert zeile.locator("strong").inner_text() == "<b>Mein</b> Anbieter" and pg.locator(".an-verwaltung b").count() == 0
    assert "Wird von 1 Projekt benutzt" in zeile.inner_text()
    _kein_querscroll(pg)
    # Umbenennen: 409 des Servers erscheint im Dialog
    pg.route("**/api/anbieter/profile/eigen-1", lambda r: r.fulfill(status=409, json={"detail": "Dieses API-Profil wird gerade benutzt. Warte, bis der Vorgang fertig ist, oder brich ihn ab."})
             if r.request.method == "PATCH" else r.continue_())
    zeile.locator('[data-aktion="umbenennen"]').click()
    pg.fill("#anUmbName", "Neuer Name")
    pg.click("#anUmbSpeichern")
    pg.wait_for_selector(".an-dlg .an-fehler")
    assert "wird gerade benutzt" in pg.inner_text(".an-dlg .an-fehler")
    pg.unroute("**/api/anbieter/profile/eigen-1")
    pg.click("#anUmbSpeichern")
    pg.wait_for_selector(".an-dlg", state="detached")
    pg.wait_for_selector('[data-profil="api:eigen-1"] strong:text("Neuer Name")')
    assert _api(basis, "GET", "/anbieter/profile")["api_profile"][0]["name"] == "Neuer Name"
    # Löschen: Rückfrage nennt die Projektzahl
    pg.locator('[data-profil="api:eigen-1"] [data-aktion="loeschen"]').click()
    pg.wait_for_selector("#dlg[open]")
    assert "1 Projekt nutzt dieses Profil" in pg.inner_text("#dlg") and "Profil fehlt" in pg.inner_text("#dlg")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_selector('[data-profil="api:eigen-1"]', state="detached")
    assert _api(basis, "GET", "/anbieter/profile")["api_profile"] == []
    assert "Noch keine weiteren Anbieter" in pg.inner_text(".an-verwaltung")


def test_einst_ki_schluessel_tauschen_im_modus_ziel(seite):
    pg, _, _, _ = seite
    _profile_schreiben(pg, API_PROFIL)
    tests = []
    pg.route("**/api/anbieter/test", lambda r: (tests.append(r.request.post_data_json), r.fulfill(status=202, json={"test": "at-1"}))[1])
    pg.route("**/api/anbieter/test/at-1", lambda r: r.fulfill(json={"test": "at-1", "zustand": "laeuft", "vorschlag_name": "x", "json_stufe": 1,
                                                                      "punkte": [{"name": n, "zustand": "laeuft" if n == "text" else "wartet", "grund": None, "dauer_s": None}
                                                                                 for n in ("text", "bild", "json")]}))
    _ki_bereich(pg)
    pg.click('[data-profil="api:eigen-1"] [data-aktion="schluessel"]')
    pg.wait_for_selector("#anSchluessel")
    assert "neuer Schlüssel" in pg.inner_text(".an-dlg")
    _kein_querscroll(pg)
    pg.fill("#anSchluessel", AN_SCHLUESSEL)
    pg.click("#anWeiter")
    pg.wait_for_selector(".an-punkt")
    assert tests == [{"vorlage": "openai", "modell": "gpt-6-luna", "schluessel": AN_SCHLUESSEL, "ziel": "eigen-1"}]
    assert AN_SCHLUESSEL not in pg.content() and pg.locator("#anSchluessel").count() == 0   # nach dem Weitergehen nicht im DOM


def test_einst_ki_modell_wechseln_nimmt_gespeicherten_schluessel(seite):
    pg, _, _, _ = seite
    _profile_schreiben(pg, API_PROFIL)
    modelle = []
    pg.route("**/api/anbieter/modelle", lambda r: (modelle.append(r.request.post_data_json), r.fulfill(json={
        "modelle": [{"id": "gpt-6-luna", "bilder": True, "empfohlen": True, "versteckt": False},
                    {"id": "gpt-6-sol", "bilder": True, "empfohlen": False, "versteckt": False}],
        "frei_eingeben": False, "warnung": None}))[1])
    _ki_bereich(pg)
    pg.click('[data-profil="api:eigen-1"] [data-aktion="modell"]')
    pg.wait_for_selector("[data-modell]")
    assert modelle == [{"vorlage": "openai", "ziel": "eigen-1"}]   # kein Schlüssel im Body
    assert pg.locator('[data-modell="gpt-6-luna"]').get_attribute("aria-checked") == "true"
    assert pg.locator("#anSchluessel").count() == 0
    _kein_querscroll(pg)


def test_einst_ki_cli_profil_umbenennen_testen_loeschen(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    _profile_schreiben(pg, CLI_PROFIL)
    mock_programme = _an_programme()
    pg.route("**/api/anbieter/programme*", lambda r: r.fulfill(json={"programme": mock_programme}))
    tests = []
    pg.route("**/api/anbieter/test", lambda r: (tests.append(r.request.post_data_json), r.fulfill(status=202, json={"test": "at-1"}))[1])
    pg.route("**/api/anbieter/test/at-1", lambda r: r.fulfill(json={"test": "at-1", "zustand": "laeuft", "vorschlag_name": "x", "json_stufe": 1,
                                                                      "punkte": [{"name": n, "zustand": "laeuft" if n == "programm" else "wartet", "grund": None, "dauer_s": None}
                                                                                 for n in ("programm", "bild", "json")]}))
    _ki_bereich(pg)
    zeile = pg.locator('[data-profil="cli:codex-1"]')
    pg.wait_for_selector('[data-profil="cli:codex-1"]')
    assert "Mein Codex" in zeile.inner_text() and "Abo" in zeile.inner_text() and zeile.locator('[data-aktion="schluessel"]').count() == 0
    zeile.locator('[data-aktion="umbenennen"]').click()
    pg.fill("#anUmbName", "Codex privat")
    pg.click("#anUmbSpeichern")
    pg.wait_for_selector('[data-profil="cli:codex-1"] strong:text("Codex privat")')
    assert _api(basis, "GET", "/anbieter/profile")["cli_profile"][0]["name"] == "Codex privat"
    # Erneut testen: Dialog im Modus ziel, beginnt bei „Programm und Anmeldung“
    pg.locator('[data-profil="cli:codex-1"] [data-aktion="programm"]').click()
    pg.wait_for_selector("#anTesten")
    assert "Programm und Anmeldung" in pg.inner_text(".an-dlg")
    pg.click("#anTesten")
    pg.wait_for_selector(".an-punkt")
    assert tests == [{"art": "cli", "vorlage": "codex", "modell": "", "ziel": "codex-1"}]
    pg.click(".an-x")
    pg.locator('[data-profil="cli:codex-1"] [data-aktion="loeschen"]').click()
    pg.wait_for_selector("#dlg[open]")
    assert "Kein Projekt nutzt dieses Profil" in pg.inner_text("#dlg")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_selector('[data-profil="cli:codex-1"]', state="detached")
    assert _api(basis, "GET", "/anbieter/profile")["cli_profile"] == []


def test_kopf_angepinnte_kis_in_einem_feld_ohne_querscroll(seite):
    pg, _, _, _ = seite
    mock = _AnbieterMock(pg)
    mock.profile = [{"ki": f"api:eigen-{i}", "kennung": f"eigen-{i}", "name": f"Mein Anbieter {i}", "vorlage": "openai", "modell": "x", "bereit": True} for i in (1, 2)]
    mock.standard = "api:eigen-1"
    pg.reload()
    pg.wait_for_selector(_ki_menue(pg, ".ki-weitere .ki-anheften"))
    fest = pg.locator(".ki-gruppe.ki-fest [data-ki]")
    assert fest.count() >= 2 and pg.locator('.ki-fest [data-ki="api"]').count() == 0     # „Weitere Anbieter“ steht daneben
    assert pg.locator('.ki-weitere [data-ki="api"]').count() == 1
    pg.wait_for_selector('header.kopf nav a[href="#/"][aria-current="page"]')
    for breite in (360, 800, 1024, 1280):
        pg.set_viewport_size({"width": breite, "height": 800})
        _kein_querscroll(pg)
        ueber = pg.evaluate("""[...document.querySelectorAll('.ki-gruppe, header.kopf nav')].filter(g => {
            const a = g.getBoundingClientRect(); return a.right > innerWidth || a.left < 0 || [...g.children].some(k => k.getBoundingClientRect().right > a.right + 1); }).length""")
        assert ueber == 0, breite     # nichts ragt aus seinem Feld


def _viele_kis(pg):
    """Acht KIs in der Auswahl: drei eingebaute und fünf angeheftete Profile, gewählt ist eines mit langem Namen."""
    mock = _AnbieterMock(pg)
    mock.profile = [{"ki": f"api:eigen-{i}", "kennung": f"eigen-{i}", "name": f"Mein ziemlich langer Anbietername {i}", "vorlage": "openai",
                     "modell": "x", "bereit": i != 5} for i in range(1, 6)]
    mock.standard = "api:eigen-1"
    pg.route("**/api/ki", lambda r: r.fulfill(json={**_api(pg.url.split("/ui/")[0], "GET", "/ki"), "standard": mock.standard,
             "auswahl": ["claude_code", "gemini", "ollama", *[p["ki"] for p in mock.profile]], "api_profile": mock.profile})
             if r.request.method == "GET" else r.fallback())
    pg.reload()
    pg.wait_for_selector(".ki-wahl[data-stand]")
    pg.wait_for_selector('.ki-feld [data-ki="api:eigen-5"]', state="attached")
    return mock


def test_kopf_einzeilig_mit_acht_kis(seite):
    pg, _, _, _ = seite
    _viele_kis(pg)
    assert "Mein ziemlich langer Anbietername 1" in pg.inner_text(".ki-wahl")
    assert pg.get_attribute(".ki-wahl", "aria-label") == "KI: Mein ziemlich langer Anbietername 1, bereit"
    for breite in (900, 1024, 1280):
        pg.set_viewport_size({"width": breite, "height": 800})
        mitten = pg.evaluate("""['.marke', '.ki-schalter', 'header.kopf nav'].map(w => { const r = document.querySelector(w).getBoundingClientRect(); return (r.top + r.bottom) / 2; })""")
        assert max(mitten) - min(mitten) < 8, (breite, mitten)
        _kein_querscroll(pg)
    pg.set_viewport_size({"width": 360, "height": 640})
    _ki_menue(pg)
    r = pg.locator(".ki-feld").bounding_box()
    assert r["x"] >= 0 and r["x"] + r["width"] <= 360 and r["y"] + r["height"] <= 640
    _kein_querscroll(pg)


def test_ki_menue_mit_der_tastatur(seite):
    pg, _, _, _ = seite
    _viele_kis(pg)
    aktiv = "document.activeElement.dataset.ki || document.activeElement.className"
    pg.focus(".ki-wahl")
    pg.keyboard.press("Enter")
    assert pg.get_attribute(".ki-wahl", "aria-expanded") == "true" and pg.evaluate(aktiv) == "api:eigen-1"   # Gewähltes zuerst
    pg.keyboard.press("ArrowUp")
    assert pg.evaluate(aktiv) == "ollama"
    pg.keyboard.press("Home")
    assert pg.evaluate(aktiv) == "claude_code"
    pg.keyboard.press("Escape")
    assert pg.locator(".ki-feld").is_hidden() and pg.evaluate(aktiv) == "ki-wahl"
    pg.keyboard.press("Enter")
    pg.keyboard.press("Tab")
    while pg.evaluate("document.querySelector('.ki-feld').contains(document.activeElement)"):
        pg.keyboard.press("Tab")
    assert pg.locator(".ki-feld").is_hidden()          # hinausgewandert: zu
    _ki_menue(pg)
    pg.mouse.click(5, 500)
    assert pg.locator(".ki-feld").is_hidden()


def test_einst_ki_anheften_profil_im_schalter(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    _profile_schreiben(pg, API_PROFIL, CLI_PROFIL)
    mock = _AnbieterMock(pg)
    mock.profile = [{"ki": "api:eigen-1", "kennung": "eigen-1", "name": "Mein Anbieter", "vorlage": "openai", "modell": "gpt-6-luna", "bereit": True}]
    mock.cli_profile = [{"ki": "cli:codex-1", "kennung": "codex-1", "name": "Mein Codex", "vorlage": "codex", "modell": "", "bereit": True}]
    pg.route("**/api/anbieter/profile", lambda r: r.continue_())   # die Liste der Verwaltung kommt vom echten Server
    mock.standard = "api:eigen-1"   # die gewählte KI ist ein Profil, das nicht angeheftet ist
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    # nicht angeheftet: nur der Knopf „Weitere“; Auswahlfeld mit Anheften-Knopf
    assert pg.locator('.ki-schalter [data-ki="api:eigen-1"]').count() == 0
    pg.wait_for_selector(_ki_menue(pg, ".ki-api-wahl"))
    pg.wait_for_selector(".ki-anheften")
    pg.click(".ki-anheften")
    pg.wait_for_selector('.ki-schalter [data-ki="api:eigen-1"]')
    assert "api:eigen-1" in _api(basis, "GET", "/ki")["auswahl"]
    assert pg.locator('.ki-schalter [data-ki="api:eigen-1"]').inner_text() == "Mein Anbieter"
    assert pg.locator('.ki-schalter [data-ki="api:eigen-1"]').get_attribute("aria-checked") == "true"
    assert pg.locator(".ki-api-wahl option", has_text="Mein Anbieter").count() == 0   # Angeheftetes steht nicht mehr im Auswahlfeld
    # in KI verwalten lösen und das Abo-Programm anheften
    _ki_bereich(pg)
    pg.wait_for_selector('[data-pin="api:eigen-1"]')
    assert pg.locator('[data-pin="api:eigen-1"]').is_checked() and not pg.locator('[data-pin="cli:codex-1"]').is_checked()
    pg.locator('[data-pin="cli:codex-1"]').check()
    _auswahl_wird(pg, basis, ["claude_code", "gemini", "api:eigen-1", "cli:codex-1"])
    pg.locator('[data-pin="api:eigen-1"]').uncheck()
    _auswahl_wird(pg, basis, ["claude_code", "gemini", "cli:codex-1"])
    _kein_querscroll(pg)


# ---------------------------------------------------------------- Hinweise: Popup und KI-Hinweis (010 T021, T022)

def _hinweise_json(start_ok=True, gemini_ok=True, tour=True):
    absaetze = [{"titel": t, "text": f"Text zu {t}"} for t in
                ("Deine Daten", "Die KI kann Fehler machen", "Fotos von Unterlagen und Teilen", "Hobbyprojekt ohne Haftung")]
    return {"start": {"kennung": "start", "version": 1, "geprueft": "2026-12", "titel": "Bevor du loslegst",
                      "absaetze": absaetze, "bestaetigt": start_ok},
            "ki": {"ki:gemini": {"kennung": "ki:gemini", "version": 1, "geprueft": "2026-12",
                                 "titel": "Gemini: was mit deinen Daten passiert", "absaetze": [{"text": "<b>Fremder</b> Text"}],
                                 "link": {"text": "Bedingungen von Google", "url": "https://aistudio.google.com/docs/terms"},
                                 "bestaetigt": gemini_ok}},
            "zuordnung": {"gemini": "ki:gemini"}, "tour": tour}


class _HinweisMock:
    """Fängt /api/hinweise ab: `antwort()` liefert den Stand, Bestätigungen werden gemerkt und gelten danach."""

    def __init__(self, pg, **stand):
        self.stand = {"start_ok": True, "gemini_ok": True, "tour": True, **stand}
        self.bestaetigt = []
        self.gets = 0
        self.nach_dem_ersten_get = None    # Stand ab dem zweiten GET (für den 409-Fall)
        pg.route("**/api/hinweise", self._lesen)
        pg.route("**/api/hinweise/bestaetigen", self._bestaetigen)

    def _lesen(self, route):
        self.gets += 1
        if self.gets > 1 and self.nach_dem_ersten_get:
            self.stand.update(self.nach_dem_ersten_get); self.nach_dem_ersten_get = None
        route.fulfill(json=_hinweise_json(self.stand["start_ok"], self.stand["gemini_ok"], self.stand["tour"]))

    def _bestaetigen(self, route):
        body = route.request.post_data_json
        self.bestaetigt.append(body)
        self.stand["start_ok" if body["kennung"] == "start" else "gemini_ok"] = True
        route.fulfill(json={"ok": True})


def test_hinweis_popup_beim_ersten_start(seite):
    pg, _, _, _ = seite
    mock = _HinweisMock(pg, start_ok=False, tour=False)
    pg.reload()
    pg.wait_for_selector("dialog#hinweis[open]")
    assert pg.locator("dialog#hinweis h3").count() == 4
    assert "Stand Dezember 2026" in pg.inner_text("dialog#hinweis")
    assert pg.locator('dialog#hinweis button:visible').all_inner_texts() == ["Deutsch", "English", "Verstanden"]
    # Der Knopf steht in einer eigenen Leiste unter dem Text: gleiche Farbe, ganze Breite, nur der Text scrollt
    lage = pg.evaluate("""() => { const d = document.querySelector('dialog#hinweis'), t = d.querySelector('.hinweis-text'), l = d.querySelector('.hinweis-aktionen');
      const r = e => e.getBoundingClientRect(), farbe = e => { while (e && getComputedStyle(e).backgroundColor === 'rgba(0, 0, 0, 0)') e = e.parentElement; return getComputedStyle(e).backgroundColor; };
      return { farben: [farbe(t), farbe(l)], links: r(l).left - r(d).left, rechts: r(d).right - r(l).right, unten: r(d).bottom - r(l).bottom, luecke: r(l).top - r(t).bottom,
               scrollt: [d.scrollHeight - d.clientHeight, l.scrollHeight - l.clientHeight] }; }""")
    assert lage["farben"][0] == lage["farben"][1] and lage["scrollt"] == [0, 0], lage
    assert max(abs(lage[k]) for k in ("links", "rechts", "unten", "luecke")) <= 1.5, lage
    _kein_querscroll(pg)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(200)
    assert pg.locator("dialog#hinweis[open]").count() == 1   # Escape wirkt nicht
    pg.mouse.click(2, 2)   # Klick daneben auch nicht
    assert pg.locator("dialog#hinweis[open]").count() == 1
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector("dialog#hinweis[open]", state="detached")
    assert mock.bestaetigt == [{"kennung": "start", "version": 1}]


def test_hinweis_bestaetigt_zeigt_nichts(seite):
    pg, _, _, _ = seite
    _HinweisMock(pg)
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.wait_for_timeout(300)
    assert pg.locator("dialog#hinweis[open]").count() == 0


def _gemini_projekt(pg, projekte, sse_halter):
    """Projekt mit Gemini und einem Foto; /jobs wird mitgezählt und beantwortet."""
    slug = projekte[2]["slug"]
    basis = pg.url.split("/ui/")[0]
    _api(basis, "PATCH", f"/projekte/{slug}", {"modell": "gemini"})
    sse_halter["body"] = _sse(*_lang_ereignisse(slug, {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"}))
    _vorgang_einrichten(pg, slug, sse_halter["url"])
    jobs = []

    def job(route):
        jobs.append(route.request.method)
        route.fulfill(json={"job_id": _JOB})
    pg.route(f"**/api/projekte/{slug}/jobs", job)
    return slug, basis, jobs


def test_hinweis_ki_vor_dem_ersten_vorgang_abbrechen_dann_verstanden(seite, sse_halter):
    pg, _, projekte, _ = seite
    mock = _HinweisMock(pg, gemini_ok=False)
    slug, basis, jobs = _gemini_projekt(pg, projekte, sse_halter)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector("dialog#hinweis[open]")
    assert "Gemini: was mit deinen Daten passiert" in pg.inner_text("dialog#hinweis h2")
    assert "<b>Fremder</b> Text" in pg.inner_text("dialog#hinweis")   # Text, kein HTML
    assert pg.locator("dialog#hinweis b").count() == 0
    link = pg.locator("dialog#hinweis a")
    assert link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel")
    _kein_querscroll(pg)
    pg.click('dialog#hinweis [data-aktion="abbrechen"]')
    pg.wait_for_selector("dialog#hinweis[open]", state="detached")
    pg.wait_for_timeout(300)
    assert jobs == [] and mock.bestaetigt == []
    pg.click("#tkBtn")
    pg.wait_for_selector("dialog#hinweis[open]")
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector(".vorgang")
    assert mock.bestaetigt == [{"kennung": "ki:gemini", "version": 1}] and jobs == ["POST"]


def test_hinweis_server_409_zeigt_hinweis_und_startet_danach_neu(seite, sse_halter):
    pg, _, projekte, _ = seite
    # die Oberfläche glaubt, alles sei bestätigt (zweiter Browser-Tab); der Server sagt 409
    mock = _HinweisMock(pg)
    mock.nach_dem_ersten_get = {"gemini_ok": False}
    slug, basis, _ = _gemini_projekt(pg, projekte, sse_halter)
    versuche = []

    def job(route):
        versuche.append(1)
        if len(versuche) == 1:
            return route.fulfill(status=409, json={"detail": "Bitte lies zuerst den Hinweis.", "hinweis": "ki:gemini"})
        route.fulfill(json={"job_id": _JOB})
    pg.route(f"**/api/projekte/{slug}/jobs", job)
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.click("#tkBtn")
    pg.wait_for_selector("dialog#hinweis[open]")
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector(".vorgang")
    assert len(versuche) == 2 and mock.bestaetigt == [{"kennung": "ki:gemini", "version": 1}]


def test_hinweis_nochmal_lesen_aendert_nichts(seite):
    pg, _, _, _ = seite
    mock = _HinweisMock(pg)
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector('[data-aktion="hinweise-lesen"]')
    pg.click('[data-aktion="hinweise-lesen"]')
    pg.wait_for_selector("dialog#hinweis[open]")
    text = pg.inner_text("dialog#hinweis")
    assert "Bevor du loslegst" in text and "Gemini: was mit deinen Daten passiert" in text
    assert pg.locator("dialog#hinweis button").count() == 1
    _kein_querscroll(pg)
    pg.click("dialog#hinweis button")
    pg.wait_for_selector("dialog#hinweis[open]", state="detached")
    assert mock.bestaetigt == []


# ---------------------------------------------------------------- Einstellungen: Aussehen (010 T023–T025)

def _akzent(pg) -> str:
    return pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")


def _aussehen_oeffnen(pg):
    pg.evaluate("location.hash = '#/einstellungen/aussehen'")
    pg.wait_for_selector(".schema-wahl")


def test_einst_aussehen_schema_modus_schrift_sofort_und_dauerhaft(seite):
    pg, _, _, modus = seite
    basis = pg.url.split("/ui/")[0]
    _aussehen_oeffnen(pg)
    vorher = _akzent(pg)
    assert pg.locator('[data-einst="aussehen.schema"] [data-schema="terrakotta"]').get_attribute("aria-checked") == "true"
    gespeichert = []
    pg.on("request", lambda r: gespeichert.append(r.post_data_json) if r.method == "PATCH" and r.url.endswith("/api/einstellungen") else None)
    pg.click('[data-einst="aussehen.schema"] [data-schema="ozean"]')
    pg.wait_for_function("document.documentElement.dataset.schema === 'ozean'")   # ohne Neuladen
    assert _akzent(pg) != vorher
    pg.click('[data-einst="aussehen.modus"] [data-wert="dunkel"]')
    pg.wait_for_function("document.documentElement.dataset.theme === 'dark'")
    pg.click('[data-einst="aussehen.schrift"] [data-wert="sehr_gross"]')
    pg.wait_for_function("document.documentElement.dataset.schrift === 'sehr_gross'")
    pg.wait_for_function("document.querySelector('.einst-status[data-einst=\"aussehen.schrift\"]').textContent.includes('Gespeichert')")
    assert pg.evaluate("getComputedStyle(document.documentElement).fontSize") == "20px"   # 125 % von 16 px
    assert {"aussehen.schema": "ozean"} in gespeichert and {"aussehen.modus": "dunkel"} in gespeichert
    assert _api(basis, "GET", "/einstellungen")["werte"]["aussehen.schema"] == "ozean"
    gesetzt = _akzent(pg)
    pg.reload()   # der Server liefert die Attribute schon in der Seite: gleich nach dem Neuladen
    pg.wait_for_selector(".schema-wahl")
    assert pg.evaluate("document.documentElement.dataset.schema") == "ozean" and _akzent(pg) == gesetzt
    assert pg.locator('[data-einst="aussehen.schema"] [data-schema="ozean"]').get_attribute("aria-checked") == "true"
    _kein_querscroll(pg)


def test_einst_aussehen_fehler_setzt_zurueck(seite):
    pg, _, _, _ = seite
    _aussehen_oeffnen(pg)
    vorher = _akzent(pg)
    pg.route("**/api/einstellungen", lambda r: r.fulfill(status=409, json={"detail": "config.toml ist fehlerhaft"})
             if r.request.method == "PATCH" else r.continue_())
    pg.click('[data-einst="aussehen.schema"] [data-schema="wald"]')
    pg.wait_for_selector('.einst-status[data-einst="aussehen.schema"][role="alert"]')
    assert pg.evaluate("document.documentElement.dataset.schema") == "terrakotta" and _akzent(pg) == vorher
    assert pg.locator('[data-einst="aussehen.schema"] [data-schema="terrakotta"]').get_attribute("aria-checked") == "true"


def test_einst_aussehen_tastatur_in_der_kachelgruppe(seite):
    pg, _, _, _ = seite
    _aussehen_oeffnen(pg)
    gruppe = '[data-einst="aussehen.schema"]'
    pg.locator(f'{gruppe} [data-schema="terrakotta"]').focus()
    assert pg.locator(f'{gruppe} [role="radio"][tabindex="0"]').count() == 1   # nur der gewählte ist per Tab erreichbar
    pg.keyboard.press("ArrowRight")
    pg.wait_for_function("document.documentElement.dataset.schema === 'ozean'")
    assert pg.evaluate("document.activeElement.dataset.schema") == "ozean"
    pg.keyboard.press("ArrowLeft"); pg.keyboard.press("ArrowLeft")   # von Terrakotta zurück zum letzten („Nach Fach“)
    pg.wait_for_function("document.documentElement.dataset.schema === 'fach'")
    pg.keyboard.press("ArrowRight")
    pg.wait_for_function("document.documentElement.dataset.schema === 'terrakotta'")


def test_einst_aussehen_nach_fach_nimmt_das_profil_des_projekts(seite):
    pg, _, projekte, modus = seite
    basis = pg.url.split("/ui/")[0]
    info = _api(basis, "POST", "/projekte", {"name": "Programmieren", "fach": "pos"})
    _aussehen_oeffnen(pg)
    pg.click('[data-einst="aussehen.schema"] [data-schema="fach"]')
    pg.wait_for_function("document.documentElement.dataset.schema === 'fach'")
    pg.wait_for_function("document.querySelector('.einst-status[data-einst=\"aussehen.schema\"]').textContent.includes('Gespeichert')")
    ohne_profil = _akzent(pg)
    assert pg.evaluate("document.documentElement.dataset.profil") is None
    pg.evaluate(f"location.hash = '#/p/{info['slug']}/fotos'")
    pg.wait_for_function("document.documentElement.dataset.profil === 'programmieren'")
    akzent = _akzent(pg)
    assert akzent != ohne_profil
    if modus == "light":
        assert akzent == "#2f5f8f"
    pg.evaluate("location.hash = '#/'")
    pg.wait_for_function("document.documentElement.dataset.profil === undefined")


def test_einst_aussehen_sehr_gross_bei_360px_ohne_querscrollen(seite):
    pg, _, projekte, _ = seite
    _aussehen_oeffnen(pg)
    pg.click('[data-einst="aussehen.schrift"] [data-wert="sehr_gross"]')
    pg.wait_for_function("document.documentElement.dataset.schrift === 'sehr_gross'")
    pg.wait_for_function("document.querySelector('.einst-status[data-einst=\"aussehen.schrift\"]').textContent.includes('Gespeichert')")
    for hash_ in ("#/", f"#/p/{projekte[0]['slug']}/fotos", f"#/p/{projekte[0]['slug']}/vorschau", "#/einstellungen/ki",
                  "#/einstellungen/aussehen", "#/einstellungen/standards", "#/einstellungen/daten"):
        pg.evaluate(f"location.hash = '{hash_}'")
        pg.wait_for_timeout(500)
        assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), hash_


# ---------------------------------------------------------------- Lernseite: Farbschema (010 T030)

@pytest.fixture
def lernseite(doc, tmp_path):
    """Gebaute Testseite (Fixture `integral` mit Graph und einem gezeichneten Diagramm) als Datei."""
    from genut.pruefer import elemente, pruefe
    from genut.render.renderer import diagramm_hash, rendern
    from genut.schema import DiagrammBlock
    from tests.conftest import FIX

    mermaid = "flowchart LR\n  A --> B"
    d = tmp_path / "diagramme"
    d.mkdir()
    h = diagramm_hash(mermaid)
    for art in ("hell", "dunkel"):
        (d / f"{h}-{art}.svg").write_text((FIX.parent / f"diagramm_{art}.svg").read_text(encoding="utf-8"), encoding="utf-8")
    doc.themen[0].bloecke.append(DiagrammBlock(id="b-dg000001", typ="diagramm", quelle="ki", mermaid=mermaid))
    pruefe(doc, set(elemente(doc)), FIX / "fotos")
    ziel = tmp_path / "out" / "index.html"
    rendern(doc, FIX / "fotos", "integral", ziel, d, "wald")
    return ziel


def _seite_oeffnen(lernseite, kontext_args=None):
    shot = pytest.importorskip("tests.shot")
    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright
    p = sync_playwright().start()
    b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
    ktx = b.new_context(color_scheme="light", viewport={"width": 900, "height": 900}, **(kontext_args or {}))
    return p, b, ktx


def test_seite_schema_start_wechsel_diagramm_plot_offline(lernseite):
    from genut import farbschemata
    p, b, ktx = _seite_oeffnen(lernseite)
    try:
        extern, fehler = [], []
        ktx.on("request", lambda r: extern.append(r.url) if r.url.startswith(("http://", "https://")) else None)
        pg = ktx.new_page()
        pg.on("pageerror", lambda e: fehler.append(str(e)))
        pg.goto(lernseite.as_uri() + "#thema-t-00000001")
        pg.wait_for_selector(".plot canvas", state="visible")
        pg.wait_for_selector(".dg-hell svg")
        akzent = lambda: pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")  # noqa: E731
        assert pg.evaluate("document.documentElement.dataset.schema") == "wald"            # Start im Projektschema
        assert pg.input_value("#schemaWahl") == "wald"
        assert akzent() == farbschemata.werte("wald", "hell")["accent"]
        plot_vorher = pg.evaluate("document.querySelector('.plot canvas').toDataURL()")
        dg_vorher = pg.evaluate("[...document.querySelectorAll('.dg-hell svg rect, .dg-hell svg path')].map(e => getComputedStyle(e).fill).join()")
        pg.select_option("#schemaWahl", "kontrast")
        assert akzent() == farbschemata.werte("kontrast", "hell")["accent"] != farbschemata.werte("wald", "hell")["accent"]
        assert pg.evaluate("document.querySelector('.plot canvas').toDataURL()") != plot_vorher           # Plot neu gezeichnet
        dg_nachher = pg.evaluate("[...document.querySelectorAll('.dg-hell svg rect, .dg-hell svg path')].map(e => getComputedStyle(e).fill).join()")
        assert dg_nachher != dg_vorher                                                                     # Diagramm folgt var(--accent)
        assert pg.evaluate("document.querySelector('meta[name=theme-color][data-schema-meta]').content") == \
            farbschemata.werte("kontrast", "hell")["bg"]
        pg.reload()                                                                                          # Wahl bleibt (localStorage)
        pg.wait_for_selector("#schemaWahl")
        assert pg.input_value("#schemaWahl") == "kontrast" and akzent() == farbschemata.werte("kontrast", "hell")["accent"]
        assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert extern == [] and fehler == []   # offline: nichts von außen
    finally:
        b.close(); p.stop()


def test_seite_schema_360px_und_dunkel(lernseite):
    from genut import farbschemata
    p, b, ktx = _seite_oeffnen(lernseite)
    try:
        ktx.close()
        ktx = b.new_context(color_scheme="dark", viewport={"width": 360, "height": 800})
        pg = ktx.new_page()
        pg.goto(lernseite.as_uri())
        pg.wait_for_selector("#schemaWahl")
        assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        pg.select_option("#schemaWahl", "graphit")
        assert pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == \
            farbschemata.werte("graphit", "dunkel")["accent"]
        assert pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert pg.locator("#schemaWahl").bounding_box()["x"] + pg.locator("#schemaWahl").bounding_box()["width"] <= 360
    finally:
        b.close(); p.stop()


def test_seite_schema_manipulierter_speicher_faellt_zurueck(lernseite):
    """Ein fremder Wert im localStorage (nicht aus der Liste) wird nie ins Attribut übernommen."""
    p, b, ktx = _seite_oeffnen(lernseite)
    try:
        pg = ktx.new_page()
        pg.goto(lernseite.as_uri())
        pg.evaluate("""localStorage.setItem('genut:integral', JSON.stringify({schema: '"><script>x'}))""")
        pg.reload()
        pg.wait_for_selector("#schemaWahl")
        assert pg.evaluate("document.documentElement.dataset.schema") == "wald"
    finally:
        b.close(); p.stop()


# ---------------------------------------------------------------- Einstellungen: Lernseiten neu bauen (010 T029/T030)

def test_einst_neubauen_listet_nur_passende_und_sendet_nur_ausgewaehlte(seite):
    pg, _, _, _ = seite
    projekte = [
        {"slug": "a", "name": "Folgt Standard", "hat_seite": True, "laeuft": None, "einstellungen": {"farbschema": "standard"}},
        {"slug": "b", "name": "Eigenes Schema", "hat_seite": True, "laeuft": None, "einstellungen": {"farbschema": "wald"}},
        {"slug": "c", "name": "Ohne Seite", "hat_seite": False, "laeuft": None, "einstellungen": {"farbschema": "standard"}},
        {"slug": "d", "name": "Läuft gerade", "hat_seite": True, "laeuft": "job-1", "einstellungen": {"farbschema": "standard"}},
        {"slug": "e", "name": "Abgewählt", "hat_seite": True, "laeuft": None, "einstellungen": {"farbschema": "standard"}},
    ]
    gebaut = []

    def route(r):
        if r.request.method == "GET":
            r.fulfill(json=projekte)
        else:
            r.continue_()

    def bauen(r):
        gebaut.append(r.request.url.split("/projekte/")[1].split("/")[0])
        r.fulfill(status=409 if gebaut[-1] == "e" else 200, json={"detail": "Kaputt"} if gebaut[-1] == "e" else {"ok": True})

    pg.route("**/api/projekte", route)
    pg.route("**/api/projekte/*/neu_bauen", bauen)
    _aussehen_oeffnen(pg)
    pg.click("#neuBauenBtn")
    pg.wait_for_selector("#neuBauenDlg[open] .neubauen-liste")
    namen = pg.locator("#neuBauenDlg .neubauen-liste li label span").all_inner_texts()
    assert namen == ["Folgt Standard", "Läuft gerade", "Abgewählt"]
    assert pg.locator("#neuBauenDlg input[value=d]").is_disabled() and not pg.locator("#neuBauenDlg input[value=d]").is_checked()
    assert "läuft gerade" in pg.locator("#neuBauenDlg li").nth(1).inner_text()
    assert pg.locator("#neuBauenDlg input[value=a]").is_checked()
    _kein_querscroll(pg)
    pg.uncheck("#neuBauenDlg input[value=e]")
    pg.click('#neuBauenDlg [data-aktion="neu-bauen"]')
    pg.wait_for_function("document.querySelector('#neuBauenDlg .muted').textContent.includes('erledigt')")
    assert gebaut == ["a"]                                      # nur die ausgewählten
    assert pg.locator("#neuBauenDlg li").first.locator(".neubauen-ergebnis").inner_text() == "✓"
    pg.click('#neuBauenDlg [data-aktion="schliessen"]')
    pg.wait_for_selector("#neuBauenDlg[open]", state="detached")


def test_einst_neubauen_fehler_je_projekt_und_leer(seite):
    pg, _, _, _ = seite
    pg.route("**/api/projekte", lambda r: r.fulfill(json=[
        {"slug": "a", "name": "Eins", "hat_seite": True, "laeuft": None, "einstellungen": {"farbschema": "standard"}}])
        if r.request.method == "GET" else r.continue_())
    pg.route("**/api/projekte/a/neu_bauen", lambda r: r.fulfill(status=409, json={"detail": "Für dieses Projekt läuft gerade ein Vorgang."}))
    _aussehen_oeffnen(pg)
    pg.click("#neuBauenBtn")
    pg.wait_for_selector("#neuBauenDlg .neubauen-liste")
    pg.click('#neuBauenDlg [data-aktion="neu-bauen"]')
    pg.wait_for_function("document.querySelector('#neuBauenDlg .neubauen-ergebnis').textContent.includes('läuft gerade')")
    pg.click('#neuBauenDlg [data-aktion="schliessen"]')
    pg.unroute("**/api/projekte")
    pg.route("**/api/projekte", lambda r: r.fulfill(json=[]) if r.request.method == "GET" else r.continue_())
    pg.click("#neuBauenBtn")
    pg.wait_for_selector("#neuBauenDlg .leer")
    assert "Keine Lernseite folgt dem Standard." in pg.inner_text("#neuBauenDlg .leer")


def test_einst_neubauen_knopf_wird_nach_aenderung_hervorgehoben(seite):
    pg, _, _, _ = seite
    _aussehen_oeffnen(pg)
    assert "primary" not in (pg.get_attribute("#neuBauenBtn", "class") or "")
    pg.click('[data-einst="aussehen.lernseiten"] [data-schema="ozean"]')
    pg.wait_for_selector("#neuBauenBtn.primary")


# ---------------------------------------------------------------- Hilfe-Symbole und leere Ansichten (010 T031–T033)

def _ohne_hilfe_fehler(pg):
    """Sammelt Konsolenfehler, die „Hilfe“ erwähnen (unbekannte Kennungen u. ä.)."""
    fehler = []
    pg.on("console", lambda m: fehler.append(m.text) if m.type == "error" and "Hilfe" in m.text else None)
    return fehler


def _felder_ohne_symbol(pg, wurzel: str) -> list[str]:
    return pg.evaluate("""(w) => [...document.querySelectorAll(w + ' label.feld')]
        .filter(l => !l.querySelector('.hilfe-q'))
        .filter(l => !l.hidden && l.id !== 'gruppeNeuFeld')
        .map(l => l.innerText.split('\\n')[0].trim())""", wurzel)


def test_hilfe_jedes_feld_der_projektdialoge_und_einstellungen(seite):
    pg, _, projekte, _ = seite
    fehler = _ohne_hilfe_fehler(pg)
    # „Neues Projekt“
    pg.click("#neuBtn")
    pg.wait_for_selector("#dlg[open] input[name=name]")
    pg.wait_for_selector("#dlg .hilfe-q")
    assert pg.locator("#dlg label.feld").count() >= 8
    assert _felder_ohne_symbol(pg, "#dlg") == []
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#dlg[open]", state="detached")
    # „Projekt-Einstellungen“
    pg.evaluate(f"location.hash = '#/p/{projekte[0]['slug']}'")
    pg.wait_for_selector("#einstBtn")
    pg.click("#einstBtn")
    pg.wait_for_selector("#dlg[open] select[name=farbschema]")
    pg.wait_for_selector("#dlg .hilfe-q")
    assert _felder_ohne_symbol(pg, "#dlg") == []
    assert pg.locator("#dlg [data-hilfe]:not(.hilfe)").count() == 0       # kein Platzhalter bleibt übrig
    pg.click('#dlg button[value="nein"]')
    # jede Einstellungsseite
    for bereich in ("ki", "aussehen", "standards", "daten"):
        pg.evaluate(f"location.hash = '#/einstellungen/{bereich}'")
        pg.wait_for_selector(f'.einst-nav a[data-bereich="{bereich}"][aria-current="page"]')
        pg.wait_for_timeout(300)
        assert _felder_ohne_symbol(pg, "#app") == [], bereich
        assert pg.locator("#app [data-hilfe]:not(.hilfe)").count() == 0, bereich
    assert fehler == []


def test_hilfe_pflichtknoepfe_und_ki_schalter_haben_symbole(seite):
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    basis = pg.url.split("/ui/")[0]
    # Inhalt, damit Generieren/Vorschau/Export/Formelsammlung nicht leer sind
    from genut.projekt import Projekt
    import tests.conftest as c
    # Server und Test teilen sich den Projektordner über GENUT_PROJEKTE
    p = Projekt.laden(slug)
    shutil.copy(c.FIX / "fotos" / "001.jpg", p.fotos / "001.jpg")
    from genut.schema import Dokument
    p.inhalt_speichern(Dokument.model_validate_json((c.FIX / "inhalt.json").read_text(encoding="utf-8")))
    _api(basis, "POST", f"/projekte/{slug}/neu_bauen")
    pg.evaluate("location.reload()")
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator('header.kopf .ki-schalter .hilfe-q').count() == 1            # KI-Schalter
    erwartet = {"fotos": "knopf.transkribieren", "generieren": "knopf.generieren", "vorschau": "knopf.ergaenzen",
                "formelsammlung": "knopf.formelsammlung", "export": "knopf.export"}
    for tab, kennung in erwartet.items():
        pg.evaluate(f"location.hash = '#/p/{slug}/{tab}'")
        pg.wait_for_selector(f'#inhalt .hilfe[data-hilfe="{kennung}"] .hilfe-q', state="attached", timeout=8000)
    pg.evaluate(f"location.hash = '#/p/{slug}/generieren'")
    pg.wait_for_selector('#inhalt .hilfe[data-hilfe="knopf.pruefen_bauen"]')
    pg.evaluate(f"location.hash = '#/p/{slug}/vorschau'")
    pg.wait_for_selector('#inhalt .hilfe[data-hilfe="knopf.element_neu"]', state="attached")


def test_hilfe_bedienung_tastatur_escape_und_kein_feldeffekt(seite):
    pg, _, _, _ = seite
    pg.click("#neuBtn")
    pg.click("#dlg .mehr-optionen > summary")
    pg.wait_for_selector("#dlg .hilfe-q")
    knopf = pg.locator('#dlg .hilfe[data-hilfe="feld.quiz"] .hilfe-q')
    feld = pg.locator('#dlg input[name=quiz]')
    wert = feld.input_value()
    knopf.focus()
    pg.keyboard.press("Enter")
    assert knopf.get_attribute("aria-expanded") == "true"
    text = pg.locator('#dlg .hilfe[data-hilfe="feld.quiz"] .hilfe-text')
    assert text.is_visible() and "Quizfragen" in text.inner_text()
    pg.keyboard.press("Escape")                                       # schließt nur die Hilfe, der Dialog bleibt
    assert knopf.get_attribute("aria-expanded") == "false" and not text.is_visible()
    assert pg.evaluate("document.querySelector('#dlg').open")
    knopf.click()                                                      # Klick auf „?“ fokussiert/ändert das Feld nicht
    assert knopf.get_attribute("aria-expanded") == "true"
    assert feld.input_value() == wert and pg.evaluate("document.activeElement.name") != "quiz"
    pg.click("#dlg h2")                                                 # Klick außerhalb schließt
    assert knopf.get_attribute("aria-expanded") == "false"
    knopf.click(); knopf.click()                                        # zweiter Klick schließt
    assert knopf.get_attribute("aria-expanded") == "false"
    _kein_querscroll(pg)


def test_hilfe_leere_ansichten_zeigen_titel_text_und_knopf(seite):
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]                                        # frisch angelegt: keine Fotos, kein Inhalt
    fehler = _ohne_hilfe_fehler(pg)

    def pruefen(hash_, titel, knopf=None):
        pg.evaluate(f"location.hash = '{hash_}'")
        # auf den Titel dieser Ansicht warten, nicht nur auf irgendein `.leer` (die vorige Ansicht steht noch kurz da)
        pg.wait_for_function("t => (document.querySelector('#app .leer h2')?.textContent || '').includes(t)", arg=titel, timeout=8000)
        assert pg.locator("#app .leer p").inner_text().strip()
        if knopf:
            assert pg.locator("#app .leer button").inner_text() == knopf
        _kein_querscroll(pg)

    pruefen(f"#/p/{slug}/fotos", "Noch keine Fotos", "Fotos auswählen")
    pruefen(f"#/p/{slug}/transkripte", "Noch keine Transkripte", "Zu den Fotos")
    pruefen(f"#/p/{slug}/generieren", "Noch nichts zum Generieren", "Zu den Transkripten")
    pruefen(f"#/p/{slug}/vorschau", "Noch keine Lernseite", "Zum Generieren")
    pruefen(f"#/p/{slug}/formelsammlung", "Noch keine Lernseite", "Zum Generieren")
    pruefen(f"#/p/{slug}/export", "Noch keine Lernseite", "Zum Generieren")
    pruefen("#/lernplan", "Noch kein Plan", "Neuer Plan")
    pruefen(f"#/p/{slug}/pruefung", "Keine KI bereit", "KI einrichten")
    pruefen("#/einstellungen/ki", "Noch keine weiteren Anbieter")
    # Aktion führt zum passenden Schritt
    pg.evaluate(f"location.hash = '#/p/{slug}/vorschau'")
    pg.wait_for_selector("#app .leer button")
    pg.click("#app .leer button")
    pg.wait_for_function(f"location.hash === '#/p/{slug}/generieren'")
    assert fehler == []


def test_hilfe_leere_projektliste_mit_knopf(seite):
    pg, _, _, _ = seite
    pg.route("**/api/projektliste*", lambda r: r.fulfill(json={"abschnitte": [{"id": "alle", "titel": "Alle", "art": "alle", "projekte": []}]}))
    pg.route("**/api/gruppen", lambda r: r.fulfill(json=[]) if r.request.method == "GET" else r.continue_())
    pg.evaluate("location.hash = '#/einstellungen'")
    pg.wait_for_selector(".einst-nav")
    pg.evaluate("location.hash = '#/'")
    pg.wait_for_selector("#neuBtn")
    pg.wait_for_selector("#app .leer h2")
    assert "Noch keine Projekte" in pg.inner_text("#app .leer h2")
    pg.click("#app .leer button")
    pg.wait_for_selector("#dlg[open] input[name=name]")
    # „So geht’s“ steht auf der Projektliste (Ziel der Tour)
    assert pg.locator('[data-tour="schritte"] li').count() == 4 and pg.locator('[data-tour="neu"]').count() == 1


def test_so_gehts_laesst_sich_zuklappen_und_merkt_es_sich(seite):
    pg, _, _, _ = seite
    pg.wait_for_selector("details.so-gehts")
    offen = lambda: pg.evaluate("document.querySelector('details.so-gehts').open")  # noqa: E731
    assert offen() and pg.locator(".so-gehts li").first.is_visible()
    pg.click(".so-gehts summary")
    gemerkt = lambda wert: pg.wait_for_function(f"localStorage.getItem('genut.so-gehts') === '{wert}'")  # noqa: E731
    gemerkt("zu")
    assert not offen() and not pg.locator(".so-gehts li").first.is_visible()
    pg.reload()
    pg.wait_for_selector("details.so-gehts")
    assert not offen()                      # bleibt zu, auch nach dem Neuladen
    pg.focus(".so-gehts summary")
    pg.keyboard.press("Enter")              # und geht mit der Tastatur wieder auf
    gemerkt("auf")
    assert offen()
    pg.reload()
    pg.wait_for_selector("details.so-gehts")
    assert offen()


def test_schritte_ohne_querscroll_und_aktueller_schritt_sichtbar(seite):
    """Am Handy passt jeder Schritt in die Breite, und die Leiste zeigt den aktuellen Schritt (auch den letzten)."""
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    pg.set_viewport_size({"width": 390, "height": 800})
    for schritt in ("fotos", "transkripte", "generieren", "vorschau", "export"):
        pg.evaluate(f"location.hash = '#/p/{slug}/{schritt}'")
        pg.wait_for_selector(f'.stepper a[aria-current="step"][href$="/{schritt}"]')
        pg.wait_for_timeout(250)
        _kein_querscroll(pg)
        lage = pg.evaluate("(() => { const r = document.querySelector('.stepper a[aria-current]').getBoundingClientRect(); return [r.left, r.right, innerWidth]; })()")
        assert lage[0] >= 0 and lage[1] <= lage[2], (schritt, lage)
    pg.evaluate("location.hash = '#/'")
    pg.click("#neuBtn")
    pg.wait_for_selector("#dlg[open]")
    pg.click("#dlg .mehr-optionen > summary")
    _kein_querscroll(pg)
    assert pg.evaluate("[...document.querySelectorAll('#dlg select, #dlg input')].every(e => e.getBoundingClientRect().right <= document.querySelector('#dlg').getBoundingClientRect().right)")


# ---------------------------------------------------------------- Tour (010 T034/T035)

def _tour_mock(pg, **stand):
    mock = _HinweisMock(pg, **stand)
    mock.tour_posts = []
    pg.route("**/api/hinweise/tour", lambda r: (mock.tour_posts.append(1), r.fulfill(json={"ok": True})))
    return mock


def _schritte_erwartet(pg) -> int:
    """Zahl der Schritte: fünf, wenn der KI-Schalter sichtbar ist, sonst vier (Schritt entfällt)."""
    return 5 if pg.locator(".ki-schalter").is_visible() else 4


def test_tour_nach_dem_ersten_verstanden_escape_meldet_gesehen(seite):
    pg, _, _, _ = seite
    extern = []
    pg.on("request", lambda r: extern.append(r.url) if not r.url.startswith(("http://127.0.0.1", "data:", "blob:")) else None)
    mock = _tour_mock(pg, start_ok=False, tour=False)
    pg.reload()
    pg.wait_for_selector("dialog#hinweis[open]")
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector(".lr-rolle[open]")            # Feature 016: davor die Frage nach der Rolle
    pg.keyboard.press("Escape")
    pg.wait_for_selector(".driver-popover.genut-tour")
    n = _schritte_erwartet(pg)
    assert f"1 von {n}" in pg.inner_text(".driver-popover")
    assert mock.tour_posts == []                       # erst am Ende
    pg.keyboard.press("Escape")
    pg.wait_for_selector(".driver-popover", state="detached")
    for _ in range(20):
        if mock.tour_posts:
            break
        pg.wait_for_timeout(100)
    assert mock.tour_posts == [1]
    assert extern == []                                 # alle Anfragen der Tour gehen an 127.0.0.1


def test_tour_nicht_wieder_wenn_schon_gesehen(seite):
    pg, _, _, _ = seite
    mock = _tour_mock(pg, start_ok=False, tour=True)    # z. B. erneutes Popup wegen neuer Version
    pg.reload()
    pg.wait_for_selector("dialog#hinweis[open]")
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector("dialog#hinweis[open]", state="detached")
    pg.wait_for_timeout(1200)
    assert pg.locator(".driver-popover").count() == 0 and mock.tour_posts == []
    # Neuladen mit gesehener Tour und bestätigtem Start: keine Tour
    mock.stand["start_ok"] = True
    pg.reload()
    pg.wait_for_selector(".karte.projekt")
    pg.wait_for_timeout(600)
    assert pg.locator(".driver-popover").count() == 0


def test_tour_starten_unter_einstellungen_beginnt_auf_der_projektliste(seite):
    pg, _, _, _ = seite
    mock = _tour_mock(pg, start_ok=True, tour=True)
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector('[data-aktion="tour-starten"]')
    pg.click('[data-aktion="tour-starten"]')
    pg.wait_for_selector(".driver-popover.genut-tour")
    assert pg.evaluate("location.hash") in ("#/", "")
    assert f"1 von {_schritte_erwartet(pg)}" in pg.inner_text(".driver-popover")
    pg.click(".driver-popover .driver-popover-next-btn")
    pg.wait_for_function(f"document.querySelector('.driver-popover-progress-text').textContent.startsWith('2 von {_schritte_erwartet(pg)}')")
    pg.click(".driver-popover .genut-ueberspringen")      # „Überspringen“ = gesehen
    pg.wait_for_selector(".driver-popover", state="detached")
    for _ in range(20):
        if mock.tour_posts:
            break
        pg.wait_for_timeout(100)
    assert mock.tour_posts == [1]


def test_tour_popover_bleibt_im_bild_bei_360px(seite):
    pg, _, _, _ = seite
    _tour_mock(pg, start_ok=True, tour=True)
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector('[data-aktion="tour-starten"]')
    pg.click('[data-aktion="tour-starten"]')
    pg.wait_for_selector(".driver-popover.genut-tour")
    n = _schritte_erwartet(pg)
    for i in range(n):
        pg.wait_for_function(f"document.querySelector('.driver-popover-progress-text')?.textContent.startsWith('{i + 1} von')")
        pg.wait_for_timeout(250)                           # Übergang abwarten
        box = pg.locator(".driver-popover").bounding_box()
        assert box["x"] >= -1 and box["x"] + box["width"] <= 361, (i, box)
        assert box["y"] >= -1 and box["y"] + box["height"] <= 801, (i, box)
        for knopf in pg.locator(".driver-popover button").all():      # auch die Knöpfe bleiben im Popover
            if knopf.is_visible():
                kb = knopf.bounding_box()
                assert kb["x"] >= box["x"] - 1 and kb["x"] + kb["width"] <= box["x"] + box["width"] + 1, (i, kb, box)
        _kein_querscroll(pg)
        if i < n - 1:
            pg.click(".driver-popover .driver-popover-next-btn")
    pg.click(".driver-popover .driver-popover-next-btn")   # „Fertig“
    pg.wait_for_selector(".driver-popover", state="detached")


def test_tour_startet_nicht_bei_offenem_dialog(seite):
    pg, _, _, _ = seite
    _tour_mock(pg, start_ok=True, tour=True)
    pg.click("#neuBtn")
    pg.wait_for_selector("#dlg[open]")
    gestartet = pg.evaluate("import('/ui/tour.js?v=19').then(m => m.tourStarten())")
    assert gestartet is False and pg.locator(".driver-popover").count() == 0


# ---------------------------------------------------------------- Deinstallation (011 T020)

_DEINST_JOB = "sich0001"
_DEINST_ZIP = "/home/lea/Schreibtisch/genut-Projekte-2026-12-19.zip"
_DEINST_BERICHT = "/home/lea/Schreibtisch/genut-entfernt-2026-12-19.txt"


def _deinst_zustand(**aenderungen) -> dict:
    z = {"moeglich": True, "grund": None, "wurzel": "/home/lea/genut",
         "projekte": {"pfad": "/home/lea/genut/projekte", "innen": True, "anzahl": 3},
         "schreibtisch": "/home/lea/Schreibtisch",
         "entfernt_wird": ["/home/lea/genut", "/home/lea/Schreibtisch/gen_Ut.lnk"],
         "fremd": [{"programm": "claude", "vom_setup": True}, {"programm": "uv", "vom_setup": False}],
         "von_hand": {"datei": "/home/lea/genut/deinstallieren.sh", "befehl": "cd '/home/lea/genut' && ./deinstallieren.sh"},
         "laeuft": None}
    z.update(aenderungen)
    return z


class _DeinstMock:
    """Fängt /api/deinstallation… und die Jobliste im Browser ab: nie eine echte Sicherung oder Deinstallation."""

    def __init__(self, pg, sse_url=None, **zustand):
        self.zustand = _deinst_zustand(**zustand)
        self.jobs = []                       # Antwort von GET /api/jobs
        self.posts = {"sicherung": [], "starten": []}
        self.sicherung_antwort = (200, {"job": _DEINST_JOB})
        self.starten_antwort = (200, {"bericht": _DEINST_BERICHT, "beendet_in_ms": 1000})
        self.anfragen = []                   # alle /api/-Anfragen mit Zeitstempel (Zeit in s)
        self.t0 = time.monotonic()
        pg.on("request", lambda r: self.anfragen.append((time.monotonic() - self.t0, r.method, r.url))
              if "/api/" in r.url else None)
        pg.route("**/api/deinstallation", lambda r: r.fulfill(json=self.zustand))
        pg.route("**/api/deinstallation/sicherung", lambda r: self._post(r, "sicherung", self.sicherung_antwort))
        pg.route("**/api/deinstallation/starten", lambda r: self._post(r, "starten", self.starten_antwort))
        pg.route("**/api/jobs", lambda r: r.fulfill(json=self.jobs) if r.request.method == "GET" else r.continue_())
        if sse_url:
            pg.route(f"**/api/jobs/{_DEINST_JOB}/events", lambda r: r.continue_(url=sse_url))
            pg.route(f"**/api/jobs/{_DEINST_JOB}/protokoll", lambda r: r.fulfill(body="", content_type="text/plain"))
            pg.route(f"**/api/jobs/{_DEINST_JOB}/abbrechen", lambda r: r.fulfill(json={"zustand": "abbrechend"}))

    def _post(self, route, name, antwort):
        self.posts[name].append(json.loads(route.request.post_data or "null"))
        status, daten = antwort
        route.fulfill(status=status, json=daten)


def _deinst_sse(*ende, art="sicherung"):
    return _sse({"typ": "hallo", "t_jetzt": 3.0, "zustand": "laeuft", "art": art, "slug": None},
                {"typ": "plan", "t": 0.0, "schritte": [
                    {"text": "Projekte zählen", "gewicht": 1, "lang_nach_s": None},
                    {"text": "Projekte packen", "gewicht": 8, "lang_nach_s": None},
                    {"text": "Zip prüfen", "gewicht": 1, "lang_nach_s": None}]},
                {"typ": "schritt", "t": 0.1, "nr": 0, "zustand": "laeuft"},
                *ende)


_DEINST_FERTIG = (
    {"typ": "schritt", "t": 0.5, "nr": 0, "zustand": "fertig"},
    {"typ": "schritt", "t": 0.6, "nr": 1, "zustand": "laeuft"},
    {"typ": "detail", "t": 0.7, "nr": 1, "text": "Projekt 1 von 3: Integrale", "art": "info"},
    {"typ": "schritt", "t": 2.0, "nr": 1, "zustand": "fertig"},
    {"typ": "schritt", "t": 2.1, "nr": 2, "zustand": "fertig"},
    {"typ": "fertig", "t": 2.2, "ergebnis": {"zip": _DEINST_ZIP, "groesse": 1234, "projekte": 3}, "text": "Fertig"})


def _deinst_offen(pg, mock):
    """Einstellungen → Daten öffnen und den Dialog aufmachen."""
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector("#deinst-start")
    pg.click("#deinst-start")
    pg.wait_for_selector("dialog#deinstallation[open][data-schritt='fragen']")


def _deinst_passt(pg):
    """Dialog und Seite laufen bei 360 px nicht über; alle Knöpfe liegen im sichtbaren Bereich."""
    _kein_querscroll(pg)
    assert pg.evaluate("""(() => { const d = document.querySelector('dialog#deinstallation');
      if (!d) return true;
      if (d.scrollWidth > d.clientWidth) return false;
      return [...d.querySelectorAll('button')].every(b => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth; }); })()""")


def _deinst_sse_start(sse_halter, *ende):
    sse_halter["body"] = _deinst_sse(*ende)
    return sse_halter["url"]


def test_deinst_abschnitt_je_grund(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg, wurzel="/home/lea/<b>x</b>/genut")
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector("#deinst-start")
    assert pg.inner_text("#deinst-start") == "genUt deinstallieren"
    assert "btn gefahr" in pg.get_attribute("#deinst-start", "class")
    assert "Entfernt genUt von diesem Rechner" in pg.inner_text(".deinst-abschnitt")
    assert pg.locator(".deinst-abschnitt .hilfe-q").count() == 1       # Hilfe-Symbol aus hooks.hilfe
    assert pg.locator(".deinst-git").count() == 0
    for grund, sichtbar in (("git", "Git-Arbeitsordner"), ("kein_skript", "Deinstallationsskript fehlt"),
                            ("projektordner_ungueltig", "Benutzerordner")):
        mock.zustand.update(moeglich=False, grund=grund)
        pg.evaluate("location.hash = '#/einstellungen/aussehen'")
        pg.wait_for_selector(".schema-wahl")
        pg.evaluate("location.hash = '#/einstellungen/daten'")
        pg.wait_for_selector(".deinst-abschnitt")
        assert pg.locator("#deinst-start").count() == 0, grund
        assert sichtbar in pg.inner_text(".deinst-abschnitt"), grund
        if grund == "git":
            assert pg.locator(".deinst-git").count() == 1
            assert pg.inner_text(".deinst-abschnitt code") == "/home/lea/<b>x</b>/genut"   # nur Text, nie HTML
            assert pg.locator(".deinst-abschnitt b").count() == 0
    mock.zustand.update(moeglich=False, grund="schule")
    pg.evaluate("location.hash = '#/einstellungen/aussehen'")
    pg.wait_for_selector(".schema-wahl")
    pg.evaluate("location.hash = '#/einstellungen/daten'")
    pg.wait_for_selector("[data-aktion='kopieren']")
    pg.wait_for_timeout(300)
    assert pg.locator(".deinst-abschnitt").count() == 0                 # die Schul-Version zeigt nichts
    _kein_querscroll(pg)


def test_deinst_dialog_erklaert_und_fokus_auf_abbrechen(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    _deinst_offen(pg, mock)
    assert pg.evaluate("document.activeElement.id") == "deinst-abbrechen"
    text = pg.inner_text("dialog#deinstallation")
    assert "Das wird entfernt" in text and "Das bleibt" in text
    assert "/home/lea/genut" in text and "gen_Ut.lnk" in text
    assert "Claude, uv: wird nie automatisch entfernt." in text
    assert "genUt beendet sich dabei. Danach findest du einen Bericht in /home/lea/Schreibtisch." in text
    assert "Der Ordner mit deinen Projekten bleibt erhalten" in text
    assert pg.is_checked("#deinst-zip")
    assert pg.input_value("#deinst-ziel") == "/home/lea/Schreibtisch"
    assert pg.is_checked("[name=deinst-projekte][value=behalten]")
    assert not pg.is_checked("[name=deinst-projekte][value=loeschen]")
    assert pg.locator(".deinst-warnung").is_hidden() and pg.locator(".deinst-laeuft").is_hidden()
    assert pg.is_enabled("#deinst-weiter")
    _deinst_passt(pg)
    pg.click("#deinst-abbrechen")
    pg.wait_for_selector("dialog#deinstallation", state="detached")
    assert mock.posts == {"sicherung": [], "starten": []}
    # Esc schließt ebenfalls, ohne etwas zu senden
    pg.click("#deinst-start")
    pg.wait_for_selector("dialog#deinstallation[open]")
    pg.keyboard.press("Escape")
    pg.wait_for_selector("dialog#deinstallation", state="detached")
    assert mock.posts == {"sicherung": [], "starten": []}


def test_deinst_loeschen_zeigt_projekte_in_der_liste(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    _deinst_offen(pg, mock)
    assert "Deine Projekte in /home/lea/genut/projekte" in pg.inner_text("[data-liste=bleibt]")
    pg.check("[name=deinst-projekte][value=loeschen]")
    assert "Deine Projekte (3) in /home/lea/genut/projekte" in pg.inner_text("[data-liste=entfernt]")
    assert "Deine Projekte in" not in pg.inner_text("[data-liste=bleibt]")
    assert "Der Ordner mit deinen Projekten bleibt erhalten" not in pg.inner_text("dialog#deinstallation")


def test_deinst_laufender_vorgang_sperrt_weiter(seite):
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    mock = _DeinstMock(pg, laeuft="jobx0001")
    mock.jobs = [{"id": "jobx0001", "slug": slug, "name": "Integrale", "art": "generieren", "zustand": "laeuft",
                  "prozent": 40, "vor_s": 0}]
    _deinst_offen(pg, mock)
    assert "Gerade läuft ein Vorgang. Warte, bis er fertig ist, oder brich ihn ab." in pg.inner_text(".deinst-laeuft")
    assert pg.is_disabled("#deinst-weiter")
    pg.wait_for_selector(f".deinst-laeuft a[href='#/p/{slug}']")
    # Der Vorgang endet: „Weiter“ wird von selbst frei (der Dialog fragt alle paar Sekunden nach)
    mock.zustand["laeuft"] = None
    mock.jobs = []
    pg.wait_for_function("!document.querySelector('#deinst-weiter').disabled", timeout=8000)
    assert pg.locator(".deinst-laeuft").is_hidden()
    _deinst_passt(pg)


def test_deinst_link_zum_projekt_schliesst_den_dialog(seite):
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    mock = _DeinstMock(pg, laeuft="jobx0001")
    mock.jobs = [{"id": "jobx0001", "slug": slug, "name": "Integrale", "art": "generieren", "zustand": "laeuft",
                  "prozent": 40, "vor_s": 0}]
    _deinst_offen(pg, mock)
    pg.click(f".deinst-laeuft a[href='#/p/{slug}']")
    pg.wait_for_selector("dialog#deinstallation", state="detached")
    assert pg.evaluate("location.hash") == f"#/p/{slug}"


def test_deinst_loeschen_ohne_zip_verlangt_die_bestaetigung(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    _deinst_offen(pg, mock)
    pg.uncheck("#deinst-zip")
    assert pg.locator("#deinst-ziel").is_hidden()
    assert pg.locator(".deinst-warnung").is_hidden() and pg.is_enabled("#deinst-weiter")   # behalten ohne Zip: erlaubt
    pg.check("[name=deinst-projekte][value=loeschen]")
    assert pg.locator(".deinst-warnung").is_visible()
    assert "unwiderruflich weg" in pg.inner_text(".deinst-warnung")
    assert pg.is_disabled("#deinst-weiter")
    pg.check("#deinst-ohne-zip")
    assert pg.is_enabled("#deinst-weiter")
    pg.uncheck("#deinst-ohne-zip")
    assert pg.is_disabled("#deinst-weiter")
    pg.check("#deinst-zip")                                        # mit Zip entfällt die Warnung
    assert pg.locator(".deinst-warnung").is_hidden() and pg.is_enabled("#deinst-weiter")
    assert pg.locator("#deinst-ziel").is_visible()
    pg.fill("#deinst-ziel", "  ")
    assert pg.is_disabled("#deinst-weiter")                        # leeres Ziel
    _deinst_passt(pg)


def test_deinst_loeschen_ohne_sicherung_sendet_die_bestaetigung(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    _deinst_offen(pg, mock)
    pg.uncheck("#deinst-zip")
    pg.check("[name=deinst-projekte][value=loeschen]")
    pg.check("#deinst-ohne-zip")
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='bestaetigen']")
    assert mock.posts["sicherung"] == []
    text = pg.inner_text("dialog#deinstallation")
    assert "Deine Projekte (3) werden gelöscht." in text and "Keine Sicherung." in text
    assert "genUt wird entfernt aus /home/lea/genut." in text
    assert pg.evaluate("document.activeElement.id") == "deinst-abbrechen-3"
    pg.click("#deinst-los")
    pg.wait_for_selector(".deinst-ende")
    assert mock.posts["starten"] == [{"projekte": "loeschen", "sicherung": None, "ohne_sicherung": True}]


def test_deinst_ohne_projekte_gibt_es_keine_projektwahl(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg, projekte={"pfad": "/home/lea/genut/projekte", "innen": True, "anzahl": 0})
    _deinst_offen(pg, mock)
    assert pg.locator("#deinst-zip").count() == 0 and pg.locator("[name=deinst-projekte]").count() == 0
    assert "Es gibt keine Projekte." in pg.inner_text("[data-liste=bleibt]")
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='bestaetigen']")
    pg.click("#deinst-los")
    pg.wait_for_selector(".deinst-ende")
    assert mock.posts["starten"] == [{"projekte": "behalten", "sicherung": None, "ohne_sicherung": False}]
    assert mock.posts["sicherung"] == []


def test_deinst_sicherung_bis_fertig_dann_deinstallieren_und_letzte_seite(seite, sse_halter):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    mock = _DeinstMock(pg, _deinst_sse_start(sse_halter, *_DEINST_FERTIG))
    mock.jobs = [{"id": "andere01", "slug": "x", "name": "X", "art": "generieren", "zustand": "fertig",
                  "prozent": 100, "vor_s": 5000}]               # nicht leer: die Kopfzeile fragt alle 3 s nach
    pg.reload()                                                     # die erste Abfrage der Kopfzeile geht an die Attrappe
    pg.wait_for_selector(".karte.projekt")
    pg.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=basis)
    _deinst_offen(pg, mock)
    pg.fill("#deinst-ziel", "/home/lea/Stick")
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='sichern']")
    pg.wait_for_selector("#deinst-vorgang .vorgang[data-zustand='fertig']")
    assert mock.posts["sicherung"] == [{"ziel": "/home/lea/Stick"}]
    assert pg.inner_text("#deinst-vorgang .vg-zusammenfassung") == f"Zip gespeichert: {_DEINST_ZIP}"
    assert pg.inner_text("#deinst-vorgang .vg-zusammenfassung code") == _DEINST_ZIP
    assert pg.locator("#deinst-vorgang .vg-abbrechen").is_hidden()
    _deinst_passt(pg)
    pg.click("#deinst-pfad-kopieren")
    assert pg.evaluate("navigator.clipboard.readText()") == _DEINST_ZIP
    pg.click("#deinst-weiter-2")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='bestaetigen']")
    text = pg.inner_text("dialog#deinstallation")
    assert "Deine Projekte bleiben in /home/lea/genut/projekte." in text
    assert f"Sicherung: {_DEINST_ZIP}" in text
    assert pg.evaluate("document.activeElement.id") == "deinst-abbrechen-3"
    assert mock.posts["starten"] == []                              # bis hierher nichts entfernt
    _deinst_passt(pg)
    # Die Kopfzeile fragt regelmäßig nach; vor dem Start muss das noch laufen (sonst beweist das Ende nichts)
    vorher = [a for a in mock.anfragen if a[2].endswith("/api/jobs")]
    pg.wait_for_timeout(3300)
    assert len([a for a in mock.anfragen if a[2].endswith("/api/jobs")]) > len(vorher), "Kopfzeile fragt nicht mehr nach"
    pg.click("#deinst-los")
    pg.wait_for_selector(".deinst-ende")
    assert mock.posts["starten"] == [{"projekte": "behalten", "sicherung": _DEINST_JOB, "ohne_sicherung": False}]
    assert pg.locator("dialog#deinstallation").count() == 0
    ende = pg.inner_text(".deinst-ende")
    assert "genUt wird entfernt." in ende and "Du kannst dieses Fenster jetzt schließen." in ende
    assert pg.inner_text(".deinst-ende code") == _DEINST_BERICHT
    assert pg.locator("#app > *").count() == 1                      # der ganze Inhalt ist ersetzt
    assert pg.evaluate("document.querySelector('header.kopf').inert")
    _deinst_passt(pg)
    # Danach keine einzige Anfrage mehr an den Server (der ist bald weg): weder Kopfzeile noch EventSource
    n = len(mock.anfragen)
    pg.wait_for_timeout(3500)
    assert mock.anfragen[n:] == []
    pg.evaluate("location.hash = '#/einstellungen/ki'")            # auch ein Seitenwechsel zeichnet nichts neu
    pg.wait_for_timeout(300)
    assert pg.locator(".deinst-ende").count() == 1 and mock.anfragen[n:] == []


@pytest.mark.parametrize("ereignis,erwartet", [
    ({"typ": "abgebrochen", "t": 1.0, "erhalten": None}, "Die Sicherung wurde abgebrochen. Es wurde nichts entfernt."),
    ({"typ": "fehler", "t": 1.0, "fehler_art": "kein_platz", "titel": "Auf dem Ziel ist zu wenig Platz.",
      "tipp": "Wähle einen anderen Ordner.", "text": "ORIGINAL 12 MB"},
     "Auf dem Ziel ist zu wenig Platz. Wähle einen anderen Ordner. Es wurde nichts entfernt."),
])
def test_deinst_sicherung_abgebrochen_oder_fehler_zurueck_zu_schritt_1(seite, sse_halter, ereignis, erwartet):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg, _deinst_sse_start(sse_halter, ereignis))
    _deinst_offen(pg, mock)
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='fragen'] .deinst-meldung")
    assert pg.inner_text(".deinst-meldung") == erwartet
    assert "ORIGINAL" not in pg.inner_text("dialog#deinstallation")
    assert pg.evaluate("document.activeElement.id") == "deinst-abbrechen"
    assert pg.is_enabled("#deinst-weiter")                          # man darf es noch einmal versuchen
    assert mock.posts["starten"] == []
    _deinst_passt(pg)


def test_deinst_sicherung_abbrechen_knopf_sendet_post_ohne_rueckfrage(seite, sse_halter):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg, _deinst_sse_start(sse_halter))           # läuft weiter, endet nicht
    abbrueche = []
    pg.route(f"**/api/jobs/{_DEINST_JOB}/abbrechen",
             lambda r: (abbrueche.append(r.request.method), r.fulfill(json={"zustand": "abbrechend"})))
    _deinst_offen(pg, mock)
    pg.click("#deinst-weiter")
    pg.wait_for_selector("#deinst-vorgang .vorgang[data-zustand='laeuft']")
    pg.keyboard.press("Escape")                                     # Esc schließt den Dialog nicht mitten im Vorgang
    pg.wait_for_timeout(300)
    assert pg.locator("dialog#deinstallation[open]").count() == 1
    pg.click("#deinst-vorgang .vg-abbrechen")
    pg.wait_for_function("document.querySelector('#deinst-vorgang .vg-abbrechen').disabled")
    assert abbrueche == ["POST"]
    assert pg.locator("dialog#dlg[open]").count() == 0              # keine Rückfrage


def test_deinst_sicherung_start_abgelehnt_bleibt_in_schritt_1(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    mock.sicherung_antwort = (400, {"detail": "Diesen Ordner gibt es nicht."})
    _deinst_offen(pg, mock)
    pg.click("#deinst-weiter")
    pg.wait_for_selector(".deinst-meldung")
    assert pg.inner_text(".deinst-meldung") == "Diesen Ordner gibt es nicht."
    assert pg.get_attribute("dialog#deinstallation", "data-schritt") == "fragen"
    assert pg.is_enabled("#deinst-weiter")
    assert mock.posts["starten"] == []


def test_deinst_startfehler_500_zurueck_mit_befehl_von_hand(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    mock = _DeinstMock(pg)
    meldung = "Die Deinstallation konnte nicht gestartet werden: bash wurde nicht gefunden. genUt bleibt installiert. <b>x</b>"
    mock.starten_antwort = (500, {"detail": meldung, "von_hand": mock.zustand["von_hand"]})
    pg.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=basis)
    _deinst_offen(pg, mock)
    pg.uncheck("#deinst-zip")
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='bestaetigen']")
    pg.click("#deinst-los")
    pg.wait_for_selector("#deinst-fehler")
    assert pg.get_attribute("dialog#deinstallation", "data-schritt") == "bestaetigen"
    fehler = pg.inner_text("#deinst-fehler")
    assert fehler.count("konnte nicht gestartet werden") == 1 and "bash wurde nicht gefunden" in fehler
    assert "<b>x</b>" in fehler and pg.locator("#deinst-fehler b").count() == 0       # nur Text
    assert pg.inner_text("#deinst-fehler code") == "cd '/home/lea/genut' && ./deinstallieren.sh"
    assert pg.locator(".deinst-ende").count() == 0
    assert pg.is_enabled("#deinst-los") and pg.is_enabled("#deinst-abbrechen-3")      # der Server läuft ja weiter
    assert pg.evaluate("document.activeElement.id") == "deinst-abbrechen-3"
    pg.click("#deinst-befehl-kopieren")
    assert pg.evaluate("navigator.clipboard.readText()") == "cd '/home/lea/genut' && ./deinstallieren.sh"
    _deinst_passt(pg)


def test_deinst_anderer_fehler_beim_start_bekommt_den_satz_davor(seite):
    pg, _, _, _ = seite
    mock = _DeinstMock(pg)
    mock.starten_antwort = (409, {"detail": "Es läuft gerade ein Vorgang. Warte, bis er fertig ist, oder brich ihn ab."})
    _deinst_offen(pg, mock)
    pg.uncheck("#deinst-zip")
    pg.click("#deinst-weiter")
    pg.wait_for_selector("dialog#deinstallation[data-schritt='bestaetigen']")
    pg.click("#deinst-los")
    pg.wait_for_selector("#deinst-fehler")
    assert pg.inner_text("#deinst-fehler p").startswith("Die Deinstallation konnte nicht gestartet werden: Es läuft gerade")
    assert "genUt bleibt installiert." in pg.inner_text("#deinst-fehler p")


def test_deinst_kopfzeile_nennt_die_sicherung_und_fuehrt_zu_den_einstellungen(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    mock = _DeinstMock(pg)
    mock.jobs = [{"id": _DEINST_JOB, "slug": None, "name": "Sicherung", "art": "sicherung", "zustand": "laeuft",
                  "prozent": 30, "vor_s": 0}]
    pg.reload()
    pg.wait_for_selector(".vg-kopf:not([hidden])")
    assert pg.inner_text(".vg-kopf") == "⏳ Sicherung 30 %"
    assert pg.get_attribute(".vg-kopf a", "href") == "#/einstellungen/daten"
    _kein_querscroll(pg)


# ---------------------------------------------------------------- 012 Nur Markiertes: ui/markierung.js

def test_markierung_js_falltabelle_wie_python(seite):
    """Dieselben Fälle wie tests/test_markierung.py: das JS-Zwillingsmodul liefert gleiche Ergebnisse."""
    pg, *_ = seite
    faelle = json.loads((WURZEL / "tests" / "fixtures" / "markierungen.json").read_text(encoding="utf-8"))
    ergebnis = pg.evaluate("""async (faelle) => {
        const m = await import('/ui/markierung.js');
        return faelle.map(f => ({name: f.name, anzahl: m.anzahl(f.md), ohne: m.ohneKennzeichen(f.md)}));
    }""", faelle)
    assert len(ergebnis) == len(faelle) >= 20
    for f, e in zip(faelle, ergebnis):
        assert e["anzahl"] == f["anzahl"], f["name"]
        assert e["ohne"] == f["ohne"], f["name"]


def test_markierung_js_ueberschriftszeile(seite):
    pg, *_ = seite
    e = pg.evaluate("""async () => {
        const m = await import('/ui/markierung.js');
        return [m.ohneKennzeichenZeile('<mark>Redox</mark>'), m.ohneKennzeichenZeile(' <MARK>Säuren</MARK> und Basen '),
                m.ohneKennzeichenZeile('Das Tag `<mark>` erklärt')];
    }""")
    assert e == ["Redox", "Säuren und Basen", "Das Tag `<mark>` erklärt"]


UMSCHALTEN = [
    # (name, text, anfang, ende, erwartet: None oder (text, auswahl))
    ("inline_setzen", "Die Konstante gilt", 4, 13, ("Die <mark>Konstante</mark> gilt", "Konstante")),
    ("inline_leerraum_am_rand", "Die Konstante gilt", 3, 14, ("Die <mark>Konstante</mark> gilt", "Konstante")),
    ("inline_rueckwaerts_ausgewaehlt", "Die Konstante gilt", 13, 4, ("Die <mark>Konstante</mark> gilt", "Konstante")),
    ("nur_leerraum", "A   B", 1, 4, None),
    ("mehrzeilig_erweitert", "A\nBB\nCC\nD", 3, 6, ("A\n<mark>\nBB\nCC\n</mark>\nD", "BB\nCC")),
    ("mehrzeilig_ganze_zeilen_bis_zeilenanfang", "A\nB\nC", 0, 4, ("<mark>\nA\nB\n</mark>\nC", "A\nB")),
    ("mehrzeilig_leere_randzeilen_weg", "A\n\nB\n\nC", 2, 5, ("A\n\n<mark>\nB\n</mark>\n\nC", "B")),
    ("inline_entfernen_cursor", "Die <mark>Konstante</mark> gilt", 10, 10, ("Die Konstante gilt", None)),
    ("inline_entfernen_auswahl_darin", "Die <mark>Konstante</mark> gilt", 8, 12, ("Die Konstante gilt", None)),
    ("block_entfernen", "A\n<mark>\nB\n</mark>\nC", 9, 9, ("A\nB\nC", None)),
    ("block_entfernen_am_ende", "A\n<mark>\nB\n</mark>", 8, 8, ("A\nB", None)),
    ("block_entfernen_am_anfang", "<mark>\nB\n</mark>\nC", 7, 7, ("B\nC", None)),
    ("ohne_auswahl_draussen", "Hallo Welt", 2, 2, None),
    ("im_code_zaun", "```\nx = 1\n```", 4, 5, None),
    ("im_inline_code", "Der Befehl `ls -la` listet", 13, 15, None),
    ("mehrzeilig_aus_dem_zaun_heraus", "```\na\nb\n```", 4, 7, None),
    ("block_um_code_zaun_ist_moeglich", "A\n```\nx\n```\nB", 0, 11, ("<mark>\nA\n```\nx\n```\n</mark>\nB", None)),
]


@pytest.mark.parametrize("fall", UMSCHALTEN, ids=[f[0] for f in UMSCHALTEN])
def test_markierung_js_umschalten(seite, fall):
    pg, *_ = seite
    _, text, a, e, erwartet = fall
    r = pg.evaluate("""async ([t, a, e]) => (await import('/ui/markierung.js')).umschalten(t, a, e)""", [text, a, e])
    if erwartet is None:
        assert r is None
        return
    neu, auswahl = erwartet
    assert r["text"] == neu
    if auswahl is not None:
        assert r["text"][r["anfang"]:r["ende"]] == auswahl
    assert 0 <= r["anfang"] <= r["ende"] <= len(r["text"])


def test_markierung_js_setzen_und_entfernen_ist_umkehrbar(seite):
    """Markieren und gleich wieder entfernen ergibt den Ausgangstext; `ohneKennzeichen` ebenso."""
    pg, *_ = seite
    r = pg.evaluate("""async () => {
        const m = await import('/ui/markierung.js');
        const text = 'Titel\\nDie Konstante gilt\\nZweite Zeile\\n\\nDritte';
        const aus = [];
        for (const [a, e] of [[11, 20], [6, 30], [0, text.length]]) {
          const s = m.umschalten(text, a, e);
          const zurueck = m.umschalten(s.text, s.anfang, s.anfang);
          aus.push({anzahl: m.anzahl(s.text), ohne: m.ohneKennzeichen(s.text) === text, zurueck: zurueck && zurueck.text === text});
        }
        return aus;
    }""")
    assert r == [{"anzahl": 1, "ohne": True, "zurueck": True}] * 3


# ---------------------------------------------------------------- 012 Nur Markiertes: Tab Transkripte / Generieren

MARK_MD = "## Redox\nAufgabe 1\n<mark>Aufgabe 2</mark>\n## Säuren\nText"


def _markierte_fotos(slug: str, transkripte: dict[str, str], status: str = "transkribiert") -> None:
    """Legt Fotos mit diesen Transkripten an. Der Testprozess teilt sich den Projektordner mit dem Server."""
    from genut.pipeline import fotos_hinzufuegen
    from genut.projekt import Projekt
    p = Projekt.laden(slug)
    bild = (WURZEL / "tests" / "fixtures" / "integral" / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", bild) for i in range(len(transkripte))])
    m = p.meta()
    for f, (datei, md) in zip(m.fotos, transkripte.items()):
        assert f.datei == datei
        p.transkript_speichern(datei, md)
        f.status = status
    p.meta_speichern(m)


def _transkript_seite(pg, datei="001.jpg"):
    slug = pg.slug
    pg.goto(f"{pg.url.split('/ui/')[0]}/ui/#/p/{slug}/transkripte/{datei}")
    pg.wait_for_selector("#md")
    pg.wait_for_function("document.querySelector('#md').value.length > 0")


@pytest.fixture
def mseite(seite):
    pg, gruppe, projekte, schema = seite
    pg.slug = projekte[0]["slug"]
    return pg, pg.slug


def test_foto_am_handy_sichtbar(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    pg.set_viewport_size({"width": 390, "height": 800})
    _transkript_seite(pg)
    pg.wait_for_selector("#viewer", state="attached")
    assert pg.evaluate("document.querySelector('#viewer').offsetHeight") >= 200
    _kein_querscroll(pg)


def test_markiert_hinweis_erscheint_und_verschwindet_live(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    assert pg.locator("#markiertHinweis").count() == 0
    assert pg.locator(".chip-markiert").count() == 0
    pg.fill("#md", MARK_MD)
    pg.wait_for_selector("#markiertHinweis")                      # ohne Speichern
    assert pg.locator("#markiertZahl").inner_text() == "1"
    assert pg.locator("#status").inner_text() == "ungespeichert"
    pg.fill("#md", MARK_MD + "\n<mark>noch eins</mark>")
    assert pg.locator("#markiertZahl").inner_text() == "2"
    pg.fill("#md", "## Redox\nAufgabe 1")
    pg.wait_for_selector("#markiertHinweis", state="detached")
    _kein_querscroll(pg)


def test_markiert_schalter_speichert_sofort_und_bleibt_nach_neuladen(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": MARK_MD})
    _transkript_seite(pg)
    pg.wait_for_selector("#markiertHinweis")
    assert not pg.locator("#nurMarkiert").is_checked()
    pg.locator("#nurMarkiert").check()
    pg.wait_for_function(f"fetch('/api/projekte/{slug}').then(r => r.json()).then(p => p.fotos[0].nur_markiert)")
    assert _api(pg.url.split("/ui/")[0], "GET", f"/projekte/{slug}")["fotos"][0]["markiert_wirksam"] == "nur_markiert"
    assert pg.locator(".tk-liste .chip-markiert").count() == 1
    assert pg.locator("#status").inner_text() == ""               # kein „ungespeichert“
    pg.reload()
    pg.wait_for_selector("#markiertHinweis")
    assert pg.locator("#nurMarkiert").is_checked()
    assert pg.locator(".tk-liste .chip-markiert").count() == 1
    pg.locator("#nurMarkiert").uncheck()
    pg.wait_for_function("document.querySelectorAll('.tk-liste .chip-markiert').length === 0")
    assert _api(pg.url.split("/ui/")[0], "GET", f"/projekte/{slug}")["fotos"][0]["nur_markiert"] is False
    _kein_querscroll(pg)


def test_markiert_verarbeitetes_foto_nur_lesend(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": MARK_MD}, status="verarbeitet")
    _transkript_seite(pg)
    pg.wait_for_selector("#markiertHinweis")
    assert pg.locator("#nurMarkiert").is_disabled()
    assert "schon verarbeitet" in pg.locator("#markiertHinweis").inner_text()


def test_markiert_dokument_bekommt_nie_einen_hinweis(mseite):
    pg, slug = mseite
    from genut.pipeline import fotos_hinzufuegen
    from genut.projekt import Projekt
    from tests.test_einlesen import pptx_bytes
    p = Projekt.laden(slug)
    (eintrag,) = fotos_hinzufuegen(p, [("praes.pptx", pptx_bytes())])
    p.transkript_speichern(eintrag.datei, "# Folie\nEin <mark>Wort</mark>")
    _transkript_seite(pg, eintrag.datei)
    assert pg.locator("#markiertHinweis").count() == 0 and pg.locator("#markieren").count() == 0
    pg.fill("#md", "# Folie\nNoch <mark>eins</mark>")
    pg.wait_for_timeout(450)
    assert pg.locator("#markiertHinweis").count() == 0


def test_markiert_abgewaehlte_markierung_zeigt_hinweise_und_sperrt_generieren(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": MARK_MD})
    _transkript_seite(pg)
    pg.wait_for_selector("#markiertHinweis")
    pg.locator("#nurMarkiert").check()
    pg.wait_for_function(f"fetch('/api/projekte/{slug}').then(r => r.json()).then(p => p.fotos[0].nur_markiert)")
    assert pg.locator("#markiertNichts").is_hidden()
    pg.click("#themenWahl summary")
    pg.locator('#themenListe input[data-thema="0"]').uncheck()   # „Redox“ enthält die einzige Markierung
    assert pg.locator("#markiertNichts").is_visible()
    assert "Alle Markierungen sind abgewählt" in pg.locator("#markiertNichts").inner_text()
    pg.locator('#themenListe input[data-thema="0"]').check()
    assert pg.locator("#markiertNichts").is_hidden()
    pg.locator('#themenListe input[data-thema="0"]').uncheck()
    pg.click("#ok")                                               # speichern, kontrolliert
    pg.wait_for_function(f"fetch('/api/projekte/{slug}').then(r => r.json()).then(p => p.fotos[0].status === 'kontrolliert')")
    pg.wait_for_function("document.querySelector('#toast').textContent === 'Als kontrolliert markiert'")
    pg.wait_for_function("document.querySelector('#ok') && document.querySelector('#ok').textContent.includes('speichern')")   # Ansicht neu gezeichnet
    pg.goto(f"{pg.url.split('/ui/')[0]}/ui/#/p/{slug}/generieren")
    pg.wait_for_selector("#gen")
    assert pg.locator(".markiert-leer").count() == 2
    assert "daraus entsteht nichts" in pg.locator(".markiert-leer").first.inner_text()
    assert pg.locator("#gen").is_disabled()
    _kein_querscroll(pg)


def test_markiert_generieren_bleibt_frei_wenn_etwas_uebrig_ist(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": MARK_MD, "002.jpg": "## Basen\nNormal"}, status="kontrolliert")
    from genut.projekt import Projekt
    p = Projekt.laden(slug)
    m = p.meta()
    m.fotos[0].nur_markiert = True
    m.fotos[0].ausgeschlossen = ["Redox"]
    p.meta_speichern(m)
    pg.goto(f"{pg.url.split('/ui/')[0]}/ui/#/p/{slug}/generieren")
    pg.wait_for_selector("#gen")
    assert pg.locator(".markiert-leer").count() == 1             # nur der Hinweis zu Foto 1
    assert pg.locator("#gen").is_enabled()


# ---------------------------------------------------------------- 012: Vorschau und Knopf „Markieren“

def _auswahl(pg, anfang, ende):
    pg.evaluate("([a, e]) => { const t = document.querySelector('#md'); t.focus(); t.setSelectionRange(a, e); }", [anfang, ende])


def test_markieren_inline_hebt_in_der_vorschau_hervor(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    pg.fill("#md", "Die Konstante gilt")
    _auswahl(pg, 4, 13)
    pg.click("#markieren")
    assert pg.input_value("#md") == "Die <mark>Konstante</mark> gilt"
    assert pg.evaluate("document.querySelector('#md').value.slice(document.querySelector('#md').selectionStart, document.querySelector('#md').selectionEnd)") == "Konstante"
    pg.wait_for_selector("#vs mark.markiert")                       # Vorschau zieht nach (300 ms)
    assert pg.locator("#vs mark.markiert").inner_text() == "Konstante"
    assert pg.locator("#markiertZahl").inner_text() == "1"
    assert pg.locator("#status").inner_text() == "ungespeichert"
    # Cursor hinein + Knopf → Kennzeichen weg
    _auswahl(pg, 10, 10)
    pg.click("#markieren")
    assert pg.input_value("#md") == "Die Konstante gilt"
    pg.wait_for_selector("#vs mark.markiert", state="detached")
    assert pg.locator("#markiertHinweis").count() == 0


def test_markieren_mehrere_zeilen_als_block(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    text = "Titel\nAufgabe 1\n- eins\n- zwei\nSchluss"
    pg.fill("#md", text)
    _auswahl(pg, 8, 25)                                             # von „Aufgabe 1“ bis in „- zwei“
    pg.click("#markieren")
    assert pg.input_value("#md") == "Titel\n<mark>\nAufgabe 1\n- eins\n- zwei\n</mark>\nSchluss"
    pg.wait_for_selector("#vs .markiert-block")
    block = pg.locator("#vs .markiert-block")
    assert "Aufgabe 1" in block.inner_text() and block.locator("li").count() == 2
    assert "Schluss" not in block.inner_text() and "Titel" not in block.inner_text()
    assert "&lt;mark" not in pg.inner_html("#vs") and "&lt;/mark" not in pg.inner_html("#vs")
    _auswahl(pg, 16, 16)                                            # Cursor im Block
    pg.click("#markieren")
    assert pg.input_value("#md") == text
    _kein_querscroll(pg)


def test_markieren_ohne_auswahl_zeigt_hinweis(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    _auswahl(pg, 3, 3)
    pg.click("#markieren")
    assert pg.locator("#toast").inner_text() == "Wähle zuerst den Text aus, der markiert werden soll."
    assert pg.input_value("#md") == "## Redox\nAufgabe 1"


def test_markieren_knopf_fehlt_bei_verarbeitet_und_dokument(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "x"}, status="verarbeitet")
    _transkript_seite(pg)
    assert pg.locator("#markieren").count() == 0


def test_vorschau_markierung_ist_nur_text_nie_html(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    pg.fill("#md", "<mark><img src=x onerror=alert(1)></mark>\n\n<mark>\n<img src=y onerror=alert(2)>\n</mark>\n\n"
                   "`<mark>` bleibt Text und [?unleserlich?]")
    pg.wait_for_selector("#vs mark.markiert")
    assert pg.locator("#vs img").count() == 0
    assert "<img" in pg.locator("#vs mark.markiert").first.inner_text()          # als Text sichtbar
    assert pg.locator("#vs .markiert-block").count() == 1
    assert pg.locator("#vs code").inner_text() == "<mark>"                        # in Inline-Code kein Kennzeichen
    assert pg.locator("#vs mark.unsicher").inner_text() == "unleserlich"          # eigene Darstellung


def test_vorschau_code_zaun_bleibt_text(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nAufgabe 1"})
    _transkript_seite(pg)
    pg.fill("#md", "Vor\n```html\n<mark>wichtig</mark>\n<mark>\nx\n</mark>\n```\nNach")
    pg.wait_for_selector("#vs pre.code")
    assert "<mark>wichtig</mark>" in pg.locator("#vs pre.code").inner_text()
    assert pg.locator("#vs mark").count() == 0 and pg.locator("#vs .markiert-block").count() == 0
    assert pg.locator("#markiertHinweis").count() == 0


def test_markiert_hilfetexte_sind_angebunden(mseite):
    pg, slug = mseite
    fehler = []
    pg.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
    _markierte_fotos(slug, {"001.jpg": MARK_MD, "002.jpg": MARK_MD}, status="kontrolliert")
    _transkript_seite(pg)
    pg.wait_for_selector("#markiertHinweis .hilfe-q")
    pg.click(".tk-werkzeug .hilfe-q")
    text = pg.locator(".tk-werkzeug .hilfe-text").inner_text()
    assert text.startswith("Wähle Text im Transkript aus") and "<mark> und </mark>" in text
    assert pg.locator("#markieren").inner_text() == "Markieren"                 # der Knopf selbst bleibt erhalten
    pg.click("#markiertHinweis .hilfe-q")
    assert pg.locator("#markiertHinweis .hilfe-text").inner_text().startswith("Ist das an, wird aus diesem Foto nur das Markierte")
    assert not [f for f in fehler if "Hilfe" in f]


# ---------------------------------------------------------------- 012: Sammelschalter im Tab Generieren

def test_sammelschalter_nur_wenn_markierungen_da_sind(mseite):
    pg, slug = mseite
    _markierte_fotos(slug, {"001.jpg": "## Redox\nOhne Markierung"}, status="kontrolliert")
    pg.goto(f"{pg.url.split('/ui/')[0]}/ui/#/p/{slug}/generieren")
    pg.wait_for_selector("#gen")
    assert pg.locator("#nurMarkiertAlle").count() == 0 and pg.locator(".markiert-alle").count() == 0


def test_sammelschalter_gemischt_und_setzt_alle(mseite):
    pg, slug = mseite
    basis = pg.url.split("/ui/")[0]
    _markierte_fotos(slug, {"001.jpg": MARK_MD, "002.jpg": MARK_MD, "003.jpg": "## Basen\nNormal"}, status="kontrolliert")
    _api(basis, "POST", f"/projekte/{slug}/nur_markiert", {"dateien": ["001.jpg"], "an": True})
    pg.goto(f"{basis}/ui/#/p/{slug}/generieren")
    pg.wait_for_selector("#nurMarkiertAlle")
    assert "2 Fotos haben Markierungen" in pg.locator(".markiert-alle").inner_text()
    assert pg.evaluate("document.querySelector('#nurMarkiertAlle').indeterminate")
    assert pg.locator("#nurMarkiertStand").inner_text() == "(bei 1 von 2 an)"
    pg.locator("#nurMarkiertAlle").click()
    # der Haken sitzt sofort, der Text daneben erst nach der Antwort des Servers (Neuzeichnen)
    pg.wait_for_function("document.querySelector('#nurMarkiertAlle').checked && !document.querySelector('#nurMarkiertStand').textContent")
    fotos = {f["datei"]: f["nur_markiert"] for f in _api(basis, "GET", f"/projekte/{slug}")["fotos"]}
    assert fotos == {"001.jpg": True, "002.jpg": True, "003.jpg": False}          # das dritte Foto bleibt unberührt
    assert pg.locator("#nurMarkiertStand").inner_text() == ""
    with pg.expect_response("**/nur_markiert"):
        pg.locator("#nurMarkiertAlle").click()
    pg.wait_for_function("!document.querySelector('#nurMarkiertAlle').checked")
    fotos = {f["datei"]: f["nur_markiert"] for f in _api(basis, "GET", f"/projekte/{slug}")["fotos"]}
    assert fotos == {"001.jpg": False, "002.jpg": False, "003.jpg": False}
    pg.click(".markiert-alle .hilfe-q")
    assert pg.locator(".markiert-alle .hilfe-text").inner_text().startswith("Schaltet ‚Nur Markiertes verwenden‘")
    _kein_querscroll(pg)


# ---------------------------------------------------------------- Feature 013: Browser-Leiste und Puls

LEISTE_TEXT = "Mit Chrome oder Edge bekommst du ein eigenes Fenster und die Spracherkennung."
# wie `python -m genut fenster` ohne Chrome und Edge, nur ohne den Browser zu öffnen
SERVER_TAB = ("import sys, uvicorn\nfrom genut.funktionen.fenster import start\nstart.zustand.modus = 'tab'\n"
              "uvicorn.main(['genut.server:app', *sys.argv[1:]])")


@contextlib.contextmanager
def _seiten(shot, farben="light", breite=360):
    from playwright.sync_api import sync_playwright

    pfad = shot.browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        yield lambda: b.new_context(viewport={"width": breite, "height": 800}, color_scheme=farben).new_page()
        b.close()


@pytest.mark.parametrize("farben", ["light", "dark"])
def test_browser_leiste_im_ersatz_tab(tmp_path, monkeypatch, farben):
    shot = pytest.importorskip("tests.shot")
    with _tool_server(tmp_path, monkeypatch, "-c", SERVER_TAB) as (basis, *_), _seiten(shot, farben) as neu:
        zustand = tmp_path / "projekte" / "zustand.json"
        daten = json.loads(zustand.read_text(encoding="utf-8"))
        daten["hinweise"].pop("leiste:browser", None)      # `alle_hinweise_bestaetigen` hat sie mit bestätigt
        zustand.write_text(json.dumps(daten), encoding="utf-8")
        pg = neu()
        with pg.expect_request("**/api/fenster/puls") as puls:
            pg.goto(basis + "/ui/")
        assert puls.value.method == "POST" and puls.value.headers["x-genut"] == "1"
        leiste = pg.get_by_role("region", name="Hinweis zum Browser")
        leiste.wait_for()
        assert LEISTE_TEXT in leiste.inner_text()
        assert pg.evaluate("document.body.firstElementChild.classList.contains('fen-leiste')")   # über der Kopfzeile
        link = leiste.get_by_role("link", name="Chrome herunterladen")
        assert link.get_attribute("href").startswith("https://www.google.com/chrome")
        assert link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener"
        assert pg.evaluate("[...document.querySelectorAll('.fen-leiste a, .fen-leiste button')].map(e => e.textContent)") == [
            "Chrome herunterladen", "Nicht mehr zeigen", "×"]
        _kein_querscroll(pg)
        # „×“: nur für diese Sitzung, auch nach Neuladen weg; ein neuer Tab zeigt sie wieder
        leiste.get_by_role("button", name="Hinweis schließen").click()
        assert leiste.count() == 0
        with pg.expect_request("**/api/fenster/puls"):
            pg.reload()
        pg.wait_for_selector(".karte.projekt")
        assert leiste.count() == 0
        assert "leiste:browser" not in json.loads(zustand.read_text(encoding="utf-8"))["hinweise"]
        # „Nicht mehr zeigen“: dauerhaft
        pg = neu()
        pg.goto(basis + "/ui/")
        leiste = pg.get_by_role("region", name="Hinweis zum Browser")
        leiste.get_by_role("button", name="Nicht mehr zeigen").click()
        leiste.wait_for(state="detached")
        assert json.loads(zustand.read_text(encoding="utf-8"))["hinweise"]["leiste:browser"] == 1
        pg = neu()
        with pg.expect_response("**/api/fenster/zustand") as antwort:
            pg.goto(basis + "/ui/")
        assert antwort.value.json()["leiste"] is False
        pg.wait_for_selector(".karte.projekt")
        assert pg.locator(".fen-leiste").count() == 0


def test_browser_leiste_nicht_beim_terminal_start(seite):
    pg, *_ = seite
    with pg.expect_response("**/api/fenster/zustand") as antwort:
        pg.reload()
    assert antwort.value.json()["leiste"] is False
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator(".fen-leiste").count() == 0


@pytest.mark.parametrize("plattform, linux", [("Linux", True), ("Windows", False), ("macOS", False)])
def test_browser_leiste_paketverwaltung_nur_unter_linux(seite, plattform, linux):
    pg, *_ = seite
    pg.add_init_script("Object.defineProperty(navigator, 'userAgentData', {value: {platform: '%s'}})" % plattform)
    pg.route("**/api/fenster/zustand", lambda r: r.fulfill(json={
        "modus": "tab", "browser": None, "leiste": True, "download": "https://www.google.com/chrome/"}))
    pg.reload()
    pg.wait_for_selector(".fen-leiste")
    assert ("Oder über die Paketverwaltung deines Systems." in pg.inner_text(".fen-leiste")) is linux


def test_hinweise_nochmal_lesen_mit_spracherkennung(seite):
    """013 US7: Hinweise der Module sind nachlesbar; die Leiste hat keinen eigenen Text und fehlt dort."""
    pg, *_ = seite
    pg.evaluate("import('/ui/hinweise.js?v=19').then(m => { m.hinweiseLesen(); })")
    pg.wait_for_selector("#hinweis[open]")
    text = pg.inner_text("#hinweis")
    assert "Spracherkennung: wohin deine Stimme geht" in text and "Hinweis zum Browser" not in text


def _neues_projekt(pg):
    pg.click("#neuBtn")
    pg.wait_for_selector("#dlg[open] input[name=name]")
    return pg.evaluate("[...document.querySelectorAll('#dlg input, #dlg select')].filter(e => e.checkVisibility()).map(e => e.name)")


def _angelegt(pg, basis) -> dict:
    pg.wait_for_function("location.hash.startsWith('#/p/')")
    return _api(basis, "GET", f"/projekte/{pg.evaluate('location.hash').split('/')[2]}")


def test_neues_projekt_nur_name_und_fach_dann_eingabetaste(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    assert _neues_projekt(pg) == ["name", "fach"]
    assert pg.evaluate("document.activeElement.name") == "name"
    pg.keyboard.press("Enter")                                   # ohne Namen bleibt der Dialog offen
    assert pg.locator("#dlg[open]").count() == 1 and pg.locator("#dlg .mehr-optionen[open]").count() == 0
    pg.keyboard.type("Schnell")
    pg.keyboard.press("Enter")                                   # beim ersten Projekt ist kein Fach vorgewählt
    assert pg.locator("#dlg[open]").count() == 1 and pg.evaluate("document.activeElement.name") == "fach"
    pg.select_option("#dlg select[name=fach]", "mathe")
    pg.focus("#dlg input[name=name]")
    pg.keyboard.press("Enter")
    p = _angelegt(pg, basis)
    ohne_dialog = _api(basis, "POST", "/projekte", {"name": "Vergleich", "fach": p["fach"], "modell": p["modell"]})
    assert p["name"] == "Schnell" and p["einstellungen"] == ohne_dialog["einstellungen"]


def test_neues_projekt_mehr_optionen_gelten_auch_zugeklappt(seite):
    pg, _, _, _ = seite
    basis = pg.url.split("/ui/")[0]
    _neues_projekt(pg)
    pg.fill("#dlg input[name=name]", "Mit Werten")
    pg.select_option("#dlg select[name=fach]", "mathe")
    pg.click("#dlg .mehr-optionen > summary")
    pg.fill("#dlg input[name=quiz]", "7")
    pg.select_option("#dlg select[name=stil]", "ausfuehrlich")
    pg.click("#dlg .mehr-optionen > summary")
    pg.click('#dlg button[value="ja"]')
    e = _angelegt(pg, basis)["einstellungen"]
    assert e["quiz_pro_thema"] == 7 and e["erklaerstil"] == "ausfuehrlich"


def test_neues_projekt_ungueltiger_wert_klappt_auf(seite):
    pg, _, _, _ = seite
    _neues_projekt(pg)
    pg.fill("#dlg input[name=name]", "Zu viel")
    pg.select_option("#dlg select[name=fach]", "mathe")
    pg.click("#dlg .mehr-optionen > summary")
    pg.fill("#dlg input[name=quiz]", "99")
    pg.click("#dlg .mehr-optionen > summary")
    pg.click('#dlg button[value="ja"]')
    assert pg.locator("#dlg[open] .mehr-optionen[open]").count() == 1
    assert pg.evaluate("document.activeElement.name") == "quiz"


def test_neues_projekt_passt_in_den_dialog(seite):
    """Lange Fächer- und Schemanamen dürfen die zweite Spalte nicht aus dem Dialog schieben."""
    pg, _, _, _ = seite
    pg.set_viewport_size({"width": 1240, "height": 800})
    pg.click("#neuBtn")
    pg.click("#dlg .mehr-optionen > summary")
    pg.wait_for_selector("#dlgForm select[name=karten]")
    ueber = pg.evaluate("""() => { const d = document.querySelector('#dlg');
      return [d.scrollWidth - d.clientWidth, ...[...d.querySelectorAll('select,input')].map(e => e.getBoundingClientRect().right - d.getBoundingClientRect().right)]; }""")
    assert max(ueber) <= 0


def test_foto_im_transkript_eingepasst_auch_wenn_es_vor_dem_text_da_ist(seite):
    """Das Foto lädt schneller als das Transkript: es muss trotzdem in den Rahmen eingepasst werden."""
    import io

    from PIL import Image
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    puffer = io.BytesIO()
    Image.new("RGB", (900, 1200), "white").save(puffer, "JPEG")

    def projekt(route):
        antwort = route.fetch()
        daten = antwort.json()
        daten["fotos"] = [{"datei": "001.jpg", "original": "001.jpg", "status": "transkribiert", "art": "foto", "hinweise": [], "ausgeschlossen": []}]
        route.fulfill(response=antwort, json=daten)

    def text(route):
        pg.wait_for_function("document.querySelector('#bild')?.complete")
        route.fulfill(json={"md": "# Text", "hinweise": [], "ausgeschlossen": [], "bilder": []})

    pg.set_viewport_size({"width": 1240, "height": 800})
    pg.route(f"**/api/projekte/{slug}", projekt)
    pg.route(f"**/api/projekte/{slug}/fotos/001.jpg", lambda r: r.fulfill(body=puffer.getvalue(), content_type="image/jpeg"))
    pg.route(f"**/api/projekte/{slug}/transkripte/001.jpg", text)
    pg.evaluate(f"location.hash = '#/p/{slug}/transkripte'")
    pg.wait_for_function("document.querySelector('#md')?.value === '# Text'")
    pg.wait_for_timeout(200)
    breiten = pg.evaluate("[document.querySelector('#bild').getBoundingClientRect().width, document.querySelector('#viewer').clientWidth]")
    assert breiten[0] <= breiten[1] + 1


# ---------------------------------------------------------------- Funde der Testversion (2026-12-22)

def _warten(bedingung, sekunden=8):
    ende = time.monotonic() + sekunden
    while not bedingung():
        assert time.monotonic() < ende, "nicht rechtzeitig eingetreten"
        time.sleep(0.1)


def test_projekt_umbenennen(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    slug = projekte[0]["slug"]
    pg.goto(f"{basis}/ui/#/p/{slug}")
    pg.click("#einstBtn")
    feld = pg.locator("#dlgForm input[name=name]")
    feld.fill("   ")
    pg.locator("#dlgForm button[value=ok], #dlgForm button.primary").first.click()
    assert feld.is_visible()                                      # nur Leerzeichen: Dialog bleibt offen
    feld.fill("Integrale 2")
    pg.locator("#dlgForm button[value=ok], #dlgForm button.primary").first.click()
    _warten(lambda: _api(basis, "GET", f"/projekte/{slug}")["name"] == "Integrale 2")


def test_fortschritt_kommt_nach_neuem_profil_zurueck(seite):
    pg, _, projekte, _ = seite
    basis = pg.url.split("/ui/")[0]
    slug = projekte[0]["slug"]
    pg.goto(f"{basis}/ui/")
    pg.wait_for_selector(".karte.projekt")
    # eine Lernseite in einem anderen Fenster speichert
    pg.evaluate("""slug => { const f = document.createElement('iframe'); f.src = '/symbol.svg'; document.body.append(f);
        return new Promise(ok => { f.onload = () => { f.contentWindow.localStorage.setItem('genut:' + slug, '{"gelesen":["a"]}'); ok(); }; }); }""", slug)
    _warten(lambda: _api(basis, "GET", "/fortschritt")[slug] == {"gelesen": ["a"]})
    pg.evaluate("localStorage.clear()")                           # wie ein neues Browserprofil
    pg.reload()
    pg.wait_for_function("slug => localStorage.getItem('genut:' + slug) === '{\"gelesen\":[\"a\"]}'", arg=slug, timeout=8000)
    # Projekt im laufenden Betrieb zurückkopiert: schon der nächste Seitenwechsel holt den Stand, auch wenn die Lernseite
    # offen war und einen leeren angelegt hat. Der leere überschreibt die Sicherung nie.
    pg.evaluate("""slug => { localStorage.setItem('genut:' + slug, '{"gelesen":{},"quiz":{},"letztesThema":"t"}'); location.hash = '#/p/' + slug; }""", slug)
    pg.wait_for_function("slug => localStorage.getItem('genut:' + slug) === '{\"gelesen\":[\"a\"]}'", arg=slug, timeout=8000)
    assert _api(basis, "GET", "/fortschritt")[slug] == {"gelesen": ["a"]}


def test_ganz_neu_erzeugen_fragt_vorher(mseite):
    pg, slug = mseite
    from genut.projekt import Projekt
    from genut.schema import Dokument
    _markierte_fotos(slug, {"001.jpg": "Text"}, status="verarbeitet")
    fix = Path(__file__).parent / "fixtures" / "integral" / "inhalt.json"
    Projekt.laden(slug).inhalt_speichern(Dokument.model_validate_json(fix.read_text(encoding="utf-8")))
    auftraege = []
    pg.route("**/jobs", lambda r: r.continue_() if r.request.method != "POST" else (
        auftraege.append(r.request.post_data_json), r.fulfill(status=409, json={"detail": "Probe"})))
    pg.goto(pg.url.split("#")[0] + f"#/p/{slug}/generieren")
    pg.reload()
    pg.click("#genNeu")
    assert "Übungsfortschritt" in pg.inner_text("#dlgForm")
    pg.locator("#dlgForm button", has_text="Abbrechen").click()
    assert auftraege == []
    pg.click("#genNeu")
    pg.locator("#dlgForm button", has_text="Neu erzeugen").click()
    pg.wait_for_function("document.querySelector('#genNeu') && !document.querySelector('#genNeu').disabled")
    assert auftraege == [{"art": "generieren", "neu": True}]


def test_textmarker_und_zeichnung_nur_wo_sie_hingehoeren(seite):
    """018 FR-015: Marker genau am Titel des aktuellen Schritts, Zeichnung nur auf leeren Ansichten und stumm."""
    pg, gruppe, projekte, _ = seite
    slug = projekte[0]["slug"]
    basis = pg.url.split("/ui/")[0]
    pg.wait_for_selector(".karte.projekt")
    assert pg.locator(".zeichnung").count() == 0 and pg.locator(".marker").count() == 0
    pg.goto(f"{basis}/ui/#/p/{slug}/fotos")
    pg.wait_for_selector(".schritt-kopf .marker")
    assert pg.locator(".marker").count() == 1 and pg.inner_text(".marker") == "Fotos"
    for p in projekte:
        _api(basis, "DELETE", f"/projekte/{p['slug']}")
    _api(basis, "DELETE", f"/gruppen/{gruppe['id']}")
    pg.goto(basis + "/ui/#/")
    pg.wait_for_selector(".leer .zeichnung", timeout=8000)
    assert pg.get_attribute(".leer .zeichnung", "aria-hidden") == "true" and pg.locator(".zeichnung text").count() == 0


def test_jede_leere_ansicht_hat_eine_zeichnung(seite):
    """018 T011: jede Ansicht mit `leereAnsicht` hat ihre eigene Zeichnung, stumm, ohne Text und ohne feste Farben."""
    pg, _, projekte, _ = seite
    slug = projekte[0]["slug"]
    basis = pg.url.split("/ui/")[0]
    quelle = (Path(__file__).parents[1] / "ui" / "app.js").read_text(encoding="utf-8")
    namen = set(re.findall(r"leereAnsicht\('(\w+)'", quelle))
    bilder = pg.evaluate("async () => (await import('/ui/zeichnungen.js?v=19')).ZEICHNUNG")
    assert set(bilder) == namen and len(set(bilder.values())) == len(namen) == 7
    for name, svg in bilder.items():
        assert 'aria-hidden="true"' in svg and "<text" not in svg and "style=" not in svg and "#" not in svg, name
    for schritt in ("fotos", "transkripte", "generieren", "vorschau", "export"):
        pg.evaluate("document.querySelectorAll('.leer').forEach(e => e.remove())")   # sonst zählt noch die vorige Ansicht
        pg.goto(f"{basis}/ui/#/p/{slug}/{schritt}")
        pg.wait_for_function("s => document.querySelector('.schritt-kopf .marker, .leer') && location.hash.endsWith(s)", arg=schritt)
        pg.wait_for_selector(".leer .zeichnung", timeout=8000)
        assert pg.locator(".leer .zeichnung").count() == 1, schritt
