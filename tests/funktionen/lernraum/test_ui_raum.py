"""Lernraum im Browser: Lehrperson und mehrere Schüler, jeder in einem eigenen Browserkontext (Quickstart 1 bis 3, 5, 9).

Echter genUt-Server und echter Raum, nur der Tunnel ist eine Attrappe. GENUT_BILDER=<ordner> legt Bildschirmfotos ab."""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

from genut.pipeline import Pipeline
from genut.schema import Dokument

WURZEL = Path(__file__).resolve().parents[3]
FREMD = "<b onclick=x()>Eva</b>"
HANDY, LAPTOP = {"width": 360, "height": 740}, {"width": 1280, "height": 800}


@contextmanager
def genut_server(ordner: Path, projekte: Path, rolle: str = "unterrichten", ausgabe=subprocess.DEVNULL, prozess: list | None = None):
    """Eigener genUt-Server mit eigenem Projektordner; liefert die Adresse. `prozess` bekommt den Prozess, `ausgabe` alles,
    was er schreibt."""
    from tests.conftest import alle_hinweise_bestaetigen

    projekte.mkdir(parents=True, exist_ok=True)
    alle_hinweise_bestaetigen(projekte)
    cfg = ordner / "config.toml"
    cfg.write_text(f'[funktionen]\nki_einrichtung = false\npruefung = false\n[app]\nrolle = "{rolle}"\n', encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "tests.funktionen.lernraum.server_mit_attrappe", str(port)], cwd=WURZEL,
                            env={**os.environ, "GENUT_PROJEKTE": str(projekte), "GENUT_CONFIG": str(cfg)},
                            stdout=ausgabe, stderr=ausgabe)
    if prozess is not None:
        prozess.append(proc)
    basis = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen(basis + "/api/gruppen", timeout=1).close()
                break
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("Server startet nicht")
                time.sleep(0.1)
        yield basis
    finally:
        proc.terminate()
        try:
            proc.wait(12)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture
def server(tmp_path, projekte, request):
    with genut_server(tmp_path, projekte, getattr(request.module, "ROLLE", "unterrichten")) as basis:
        yield basis


class Leute:
    """Je Person ein Browserkontext: eigener Speicher wie ein eigenes Gerät."""

    def __init__(self, browser):
        self.browser, self.fehler = browser, []

    def neu(self, groesse=HANDY, **kw):
        pg = self.browser.new_context(viewport=groesse, accept_downloads=True, **{"locale": "de-AT", **kw}).new_page()
        pg.set_default_timeout(12000)
        pg.on("pageerror", lambda e: self.fehler.append(str(e)))
        # „Failed to load resource“ gehört dazu: 403 nach dem Entfernen, tote Adresse nach dem Ende
        pg.on("console", lambda m: self.fehler.append(m.text) if m.type == "error" and "Failed to load" not in m.text else None)
        return pg

    def schueler(self, link, name, **kw):
        pg = self.neu(**kw)
        pg.goto(link)
        pg.fill("#name", name)
        pg.click("#formular button")
        pg.wait_for_selector("#raum:not([hidden])")
        return pg


@pytest.fixture
def leute():
    pfad = pytest.importorskip("tests.shot").browser_pfad()
    if pfad is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"])
        l_ = Leute(b)
        yield l_
        b.close()
    assert l_.fehler == []


def _bild(pg, name):
    if ordner := os.environ.get("GENUT_BILDER"):
        pg.screenshot(path=str(Path(ordner) / f"{name}.png"))


def _kein_querscroll(pg):
    assert pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _unterricht(leute, server, **kw):
    """Lehrperson mit laufendem Raum; (Seite, Link)."""
    pg = leute.neu(LAPTOP, **kw)
    pg.goto(server + "/#/unterricht")
    pg.click("text=Unterricht starten >> visible=true")
    pg.wait_for_selector(".lr-link")
    return pg, pg.input_value(".lr-link")


@contextmanager
def _hoechstens(sekunden):
    start = time.monotonic()
    yield
    assert time.monotonic() - start < sekunden


# ---------------------------------------------------------------- US1

def test_starten_beitreten_absperren_entfernen_beenden(server, leute, projekte):
    zustand = json.loads((projekte / "zustand.json").read_text(encoding="utf-8"))
    del zustand["hinweise"]["lernraum"]
    (projekte / "zustand.json").write_text(json.dumps(zustand), encoding="utf-8")

    l_ = leute.neu(LAPTOP)
    l_.goto(server)
    l_.click(".kopfzeile >> text=Unterricht starten")
    los = l_.locator(".lr-wege .btn.primary")
    los.click()
    l_.click("#hinweis >> text=Abbrechen")                        # ohne Bestätigung startet nichts
    assert l_.locator(".lr-link").count() == 0
    _bild(l_, "lehrer-start")
    los.click()
    l_.click("#hinweis >> text=Verstanden")
    l_.wait_for_selector(".lr-link")
    link = l_.input_value(".lr-link")
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/r/[\w-]{32}", link)

    with _hoechstens(20):
        a = leute.schueler(link, FREMD)
    b = leute.schueler(link, "Ben", groesse=LAPTOP)
    _kein_querscroll(a)
    namen = l_.locator(".lr-klasse .lr-name")
    l_.wait_for_function("document.querySelectorAll('.lr-klasse .lr-name').length === 2", timeout=4000)
    assert namen.all_text_contents() == [FREMD, "Ben"]             # bleibt Text
    assert l_.locator(".lr-klasse b").count() == 0 and a.locator("#ich").text_content() == FREMD
    assert l_.text_content(".lr-zahl") == "2"
    _bild(l_, "lehrer-raum")
    _bild(a, "schueler-raum")

    l_.click(".lr-qr")
    assert l_.locator(".lr-gross-link").text_content() == link
    _bild(l_, "lehrer-gross")
    l_.click(".lr-gross >> text=Schließen")

    # Absperren: Neue sehen es sofort, wer drin ist, kommt nach dem Neuladen wieder
    l_.click("text=Raum absperren")
    l_.wait_for_selector(".lr-zustand.warn")
    c = leute.neu()
    c.goto(link)
    c.wait_for_selector("text=Der Raum ist geschlossen")
    _bild(c, "schueler-geschlossen")
    a.reload()
    a.wait_for_selector("#raum:not([hidden])")
    assert a.locator("#ich").text_content() == FREMD
    l_.click("text=Raum öffnen")
    c.wait_for_selector("#beitritt:not([hidden])")                 # geht von selbst weiter
    _bild(c, "schueler-beitritt")

    # Entfernen
    l_.locator(".lr-klasse li", has_text="Ben").get_by_role("button", name="Ben entfernen").click()
    l_.click("#dlg >> button[value=ja]")
    b.wait_for_selector("text=Du bist nicht mehr im Raum")
    b.reload()
    b.fill("#name", "Ben")
    b.click("#formular button")
    b.wait_for_selector("text=Du bist nicht mehr im Raum")

    # Andere Seite: Leiste mit Rückweg; Neuladen fragt nach und lässt den Raum stehen
    l_.click(".kopf >> text=Projekte")
    l_.wait_for_selector("text=Unterricht läuft, 1 im Raum.")
    gefragt = []
    l_.once("dialog", lambda d: (gefragt.append(d.type), d.accept()))
    l_.reload()
    assert gefragt == ["beforeunload"]
    l_.click("text=Zum Unterricht")
    assert l_.input_value(".lr-link") == link

    l_.click("text=Unterricht beenden")
    l_.click("#dlg >> button[value=ja]")
    a.wait_for_selector("text=Der Unterricht ist beendet", timeout=6000)
    _bild(a, "schueler-beendet")
    assert a.evaluate("[...Object.keys(localStorage), ...Object.keys(sessionStorage)].filter(k => k.startsWith('genut-raum')).length") == 0
    l_.wait_for_selector(".lr-wege")
    with pytest.raises(OSError):
        urllib.request.urlopen(link + "/da", timeout=2)


def test_adresse_kommt_spaet_dann_wlan(tmp_path, projekte, leute, monkeypatch):
    monkeypatch.setenv("GENUT_ADRESSE_SPAET", "1")
    with genut_server(tmp_path, projekte) as basis:
        l_ = leute.neu(LAPTOP)
        l_.goto(basis + "/#/unterricht")
        assert "15 Minuten" in l_.text_content(".lr-wege")        # rechtzeitig starten
        l_.click(".lr-wege .btn.primary")
        l_.wait_for_selector(".lr-warten")
        assert l_.locator(".lr-ausweg").is_hidden()
        l_.wait_for_selector(".lr-ausweg:not([hidden])")
        assert "Cloudflare" in l_.text_content(".lr-schritt")
        _kein_querscroll(l_)
        _bild(l_, "lehrer-adresse-spaet")
        l_.click(".lr-ausweg >> text=Im selben WLAN starten")
        l_.wait_for_selector(".lr-link")
        leute.schueler(l_.input_value(".lr-link"), "Anna")


def test_zu_viele_raeume_aus_diesem_netz(tmp_path, projekte, leute, monkeypatch):
    verhalten = tmp_path / "verhalten"
    verhalten.write_text("limit")
    monkeypatch.setenv("GENUT_ATTRAPPE_DATEI", str(verhalten))
    with genut_server(tmp_path, projekte) as basis:
        l_ = leute.neu(LAPTOP)
        l_.goto(basis + "/#/unterricht")
        l_.click(".lr-wege .btn.primary")
        text = l_.text_content(".lr-fehler")
        assert "bis zu einer Stunde" in text and "Hotspot" in text and "vermutlich" not in text
        _kein_querscroll(l_)
        _bild(l_, "lehrer-limit")
        verhalten.write_text("faellt_um")
        l_.click("text=Nochmal versuchen")
        l_.wait_for_selector(".lr-link")
        verhalten.write_text("limit")   # der Tunnel bricht in der Stunde ab, und Cloudflare gibt keinen neuen her
        l_.wait_for_selector(".lr-meldungen >> text=alle 10 Minuten")
        _bild(l_, "lehrer-limit-im-raum")


def test_verbindung_weg(server, leute):
    """Kurz weg: unterbrochen. Über 60 s: vermutlich beendet. Kommt der Laptop zurück, geht es ohne Anmeldung weiter."""
    l_, link = _unterricht(leute, server)
    a = leute.neu()
    a.clock.install()
    a.goto(link)
    a.fill("#name", "Anna")
    a.click("#formular button")
    a.wait_for_selector("#raum:not([hidden])")

    def vorspulen(bis, hoechstens):
        for _ in range(hoechstens):
            a.clock.run_for(2500)
            time.sleep(0.05)
            if a.locator("#leiste").text_content().startswith(bis):
                return
        pytest.fail(f"„{bis}“ kommt nicht")

    a.route("**/stand*", lambda r: r.fulfill(status=530, body="origin"))
    vorspulen("Verbindung unterbrochen", 6)
    vorspulen("Verbindung weg, der Unterricht ist vermutlich beendet", 40)
    a.unroute("**/stand*")
    vorspulen("", 1)
    for _ in range(20):
        a.clock.run_for(2500)
        time.sleep(0.05)
        if a.locator("#leiste").is_hidden():
            break
    assert a.locator("#leiste").is_hidden() and a.locator("#raum").is_visible()


def test_unerwarteter_fehler_beim_beitreten_nennt_den_status(server, leute):
    """Am 2026-12-26 stand am Handy nur „Das hat nicht geklappt“, niemand konnte sagen, wer abgelehnt hat."""
    _, link = _unterricht(leute, server)
    a = leute.neu()
    a.goto(link)
    a.fill("#name", "Anna")
    for antwort, soll in (({"status": 502, "body": "origin"}, "(Fehler 502)"),
                          ({"status": 422, "content_type": "application/json", "body": '{"fehler":"form"}'}, "(Fehler 422 form)"),
                          ({"status": 409, "content_type": "application/json", "body": '{"fehler":"voll"}'}, "Der Raum ist voll.")):
        a.route("**/beitreten", lambda r, _anfrage, antwort=antwort: r.fulfill(**antwort))
        a.click("#formular button")
        a.wait_for_function("t => document.querySelector('#meldung').textContent.includes(t)", arg=soll, timeout=4000)
        a.unroute("**/beitreten")
    a.click("#formular button")
    a.wait_for_selector("#raum:not([hidden])")


def test_raum_folgt_der_sprache_des_geraets(server, leute):
    """Ein Raum, ein deutsches und ein englisches Handy. Die englische Fassung kommt erst mit 017 T035, hier steht dafür
    jeder Text in eckigen Klammern."""
    _lehrer, link = _unterricht(leute, server)
    probe = """const probe = (w) => typeof w === 'string' ? `[${w}]` : typeof w === 'function' ? (...a) => `[${w(...a)}]`
      : Array.isArray(w) ? w.map(probe) : Object.fromEntries(Object.entries(w).map(([k, v]) => [k, probe(v)]));
      const EN = probe(DE);"""

    def texte(route):
        antwort = route.fetch()
        assert "const EN = {" in antwort.text()
        route.fulfill(response=antwort, body=re.sub(r"const EN = \{.*?\};", lambda _m: probe, antwort.text(), flags=re.S))

    for geraet, sprache, titel in (("de-AT", "de", "Komm in den Lernraum"), ("en-US", "en", "[Komm in den Lernraum]"),
                                   ("fr-FR", "en", "[Komm in den Lernraum]")):
        pg = leute.neu(locale=geraet)
        pg.route("**/texte.js", texte)
        pg.goto(link)
        pg.wait_for_selector("#beitritt:not([hidden])")
        assert pg.inner_text("#beitritt h1") == titel
        assert pg.evaluate("document.documentElement.lang") == sprache
        pg.fill("#name", "Ada")
        pg.click("#formular button")
        pg.wait_for_selector("#raum:not([hidden])")
        assert pg.inner_text("#chatTitel").startswith("[") == (sprache == "en")
    pg = leute.neu(locale="en-US")   # ohne englische Fassung bleibt es deutsch, auch für die Sprachausgabe
    pg.goto(link)
    pg.wait_for_selector("#beitritt:not([hidden])")
    assert pg.inner_text("#beitritt h1") == "Komm in den Lernraum" and pg.evaluate("document.documentElement.lang") == "de"


def test_dunkel_und_handyformat_der_lehrerseite(server, leute):
    l_, link = _unterricht(leute, server, color_scheme="dark")
    _bild(l_, "lehrer-raum-dunkel")
    l_.set_viewport_size(HANDY)
    _kein_querscroll(l_)
    _bild(l_, "lehrer-raum-schmal")
    a = leute.schueler(link, "Anna", color_scheme="dark")
    _kein_querscroll(a)


# ---------------------------------------------------------------- US2

@pytest.fixture
def gebaut(projekt_mit_inhalt):
    """Die Integral-Seite (Formeln, Graphen, Karten), dazu eine Quizfrage: die fehlt in der Vorlage."""
    d = json.loads(projekt_mit_inhalt.inhalt_pfad.read_text(encoding="utf-8"))
    d["quiz"] = [{"id": "q1", "thema_id": d["themen"][0]["id"], "quelle": "ki", "art": "mc", "frage_md": "Was ist $1+1$?",
                  "optionen": ["1", "2", "3", "4"], "richtig": 1, "erklaerung_md": "Zwei."}]
    projekt_mit_inhalt.inhalt_speichern(Dokument.model_validate(d))
    Pipeline(projekt_mit_inhalt).pruefen_bauen()
    return projekt_mit_inhalt


def test_freigeben_ansehen_laden_zuruecknehmen(gebaut, server, leute):
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, "Anna")
    assert a.locator("#materialLeer").is_visible()

    l_.wait_for_selector(".lr-projekt select:not([disabled])")
    l_.click(".lr-projekt .btn")
    with _hoechstens(3.5):                                         # SC-003
        a.wait_for_selector("#freigaben .karte")
    assert a.locator("#freigaben .chip").text_content() == "neu"
    _bild(a, "schueler-material")

    # Die Lernseite funktioniert im Rahmen und kommt nicht an den Raum
    a.click("#freigaben >> text=Öffnen")
    rahmen = a.wait_for_selector("#rahmen iframe").content_frame()
    rahmen.wait_for_selector(".view:not([hidden])")
    assert rahmen.locator("mjx-container svg").count() > 3         # Formeln
    assert rahmen.locator("mjx-container use").count() == 0 or rahmen.evaluate(
        "[...document.querySelectorAll('mjx-container use')].every(u => document.querySelector(u.getAttribute('xlink:href') || u.getAttribute('href')))")
    _bild(a, "schueler-lernseite")
    zugriff = rahmen.evaluate("""async (basis) => {
      const r = {};
      for (const [n, f] of Object.entries({ speicher: () => localStorage.length, sitzung: () => sessionStorage.length,
        eltern: () => parent.document.title, kekse: () => document.cookie })) { try { f(); r[n] = 'offen'; } catch (e) { r[n] = 'zu'; } }
      for (const [n, typ] of [['json', 'application/json'], ['text', 'text/plain']]) {
        try { const a = await fetch(basis + '/beitreten', { method: 'POST', headers: { 'Content-Type': typ }, body: JSON.stringify({ name: 'Boese', geraet: 'x'.repeat(20) }) }); r[n] = a.type; }
        catch (e) { r[n] = 'zu'; }
      }
      return r;
    }""", link)
    assert zugriff == {"speicher": "zu", "sitzung": "zu", "eltern": "zu", "kekse": "zu", "json": "zu", "text": "zu"}
    leute.fehler[:] = [f for f in leute.fehler if "CORS policy" not in f]
    l_.wait_for_timeout(2300)
    assert l_.locator(".lr-klasse .lr-name").all_text_contents() == ["Anna"]
    rahmen.evaluate("location.hash = 'quiz'")
    rahmen.locator("#quizKarte .qz-opt[data-i='1']").click()
    rahmen.wait_for_selector("#quizKarte .qz-opt.richtig")
    rahmen.evaluate("location.hash = 'karten'")
    rahmen.wait_for_selector("[data-view=karten]:not([hidden])")
    rahmen.evaluate("location.hash = document.querySelector('.graph-blk').closest('.view').dataset.view")
    rahmen.wait_for_function("""[...document.querySelectorAll('.graph-blk canvas')].some(c => c.getBoundingClientRect().width > 200
      && new Set(new Uint32Array(c.getContext('2d').getImageData(0, 0, c.width, c.height).data.buffer)).size > 5)""")   # Graph gezeichnet

    # Lernfortschritt bleibt nach dem Neuladen, nur im Browser des Schülers
    rahmen.evaluate("location.hash = 'lernen'")
    rahmen.locator("[data-gelesen]:visible").first.click()
    a.wait_for_function("Object.keys(localStorage).some(k => k.includes(':stand:'))")
    a.click("#zurueck")
    assert a.locator("#blatt").is_hidden() and a.locator("#freigaben .chip").count() == 0
    a.reload()
    a.click("#freigaben >> text=Öffnen")
    rahmen = a.wait_for_selector("#rahmen iframe").content_frame()
    rahmen.wait_for_selector(".view:not([hidden])")
    rahmen.evaluate("location.hash = 'lernen'")
    assert rahmen.locator("[data-gelesen]:visible").first.get_attribute("aria-pressed") == "true"

    # Fremde, falsche und zu große Nachrichten werden verworfen
    stand = "Object.entries(localStorage).find(([k]) => k.includes(':stand:'))[1]"
    vorher = a.evaluate(stand)
    a.evaluate("window.postMessage({ art: 'genut-stand', stand: { boese: 1 } }, '*')")
    rahmen.evaluate("""() => { const s = (d) => parent.postMessage(d, '*');
      s({ art: 'anderes', stand: { boese: 1 } }); s({ art: 'genut-stand', stand: 'text' }); s({ art: 'genut-stand' }); s(null);
      s({ art: 'genut-stand', stand: { boese: 'x'.repeat(200001) } }); }""")
    a.wait_for_timeout(200)
    assert a.evaluate(stand) == vorher
    rahmen.evaluate("parent.postMessage({ art: 'genut-stand', stand: { gelesen: { x: true } } }, '*')")
    a.wait_for_function(f"{stand} === '{{\"gelesen\":{{\"x\":true}}}}'")

    # Neuer Stand: anbieten, nicht wechseln
    l_.click(".lr-freigaben >> text=Neuen Stand freigeben")
    a.click("#neuerStand")
    a.wait_for_selector("#neuerStand", state="hidden")

    # Zurücknehmen schließt die Lernseite, ihr Link ist tot
    ziel = a.locator("#rahmen iframe").get_attribute("src")
    l_.click(".lr-freigaben >> text=Zurücknehmen")
    a.wait_for_selector("#materialLeer")
    assert a.locator("#blatt").is_hidden() and a.locator("#leiste").text_content().startswith("Die Lehrperson hat")
    assert a.request.get(link.split("/r/")[0] + ziel).status == 404


def test_datei_freigeben_und_laden(server, leute):
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, "Anna")
    l_.set_input_files(".lr-datei input", {"name": "Übungsblatt 1.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7 x"})
    a.wait_for_selector("text=Übungsblatt 1.pdf")
    with a.expect_download() as d:
        a.click("#freigaben >> text=Herunterladen")
    assert d.value.suggested_filename == "Übungsblatt 1.pdf" and Path(d.value.path()).read_bytes() == b"%PDF-1.7 x"

    # Ab 5 MB kommt vorher der Hinweis auf die Ladezeit
    gross = {"name": "gross.pdf", "mimeType": "application/pdf", "buffer": b"x" * (5 * 1024 * 1024 + 1)}
    l_.set_input_files(".lr-datei input", gross)
    l_.wait_for_selector("text=Große Datei freigeben?")
    l_.click("#dlg >> button[value=nein]")
    l_.set_input_files(".lr-datei input", {"name": "seite.html", "mimeType": "text/html", "buffer": b"<p>"})
    l_.wait_for_selector("#toast.fehler >> text=Diese Art von Datei geht nicht")
    assert l_.locator(".lr-freigaben strong").all_text_contents() == ["Übungsblatt 1.pdf"]
    l_.set_input_files(".lr-datei input", gross)
    l_.click("#dlg >> button[value=ja]")
    a.wait_for_selector("text=gross.pdf")
    _bild(l_, "lehrer-freigaben")
    l_.locator(".lr-freigaben li", has_text="Übungsblatt").get_by_text("Zurücknehmen").click()
    a.wait_for_selector("text=Übungsblatt 1.pdf", state="detached")
