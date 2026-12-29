"""Oberfläche der Fächerwahl (Feature 014): Dialog „Deine Schule“, „Meine Fächer“, eigene Fächer, „Neues Projekt“."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from tests.test_tool_ui import WURZEL, _frei, _kein_querscroll

STANDARD_NAMEN = 12   # ohne „Allgemein“


class App:
    """Server im eigenen Prozess mit Wegwerf-Projektordner und eine Seite im Browser."""

    def __init__(self, pg, basis: str, projekte: Path):
        self.pg, self.basis, self.projekte = pg, basis, projekte

    def api(self, methode: str, pfad: str, daten=None):
        req = urllib.request.Request(f"{self.basis}/api{pfad}", method=methode,
                                     data=json.dumps(daten).encode() if daten is not None else None,
                                     headers={"Content-Type": "application/json", "X-Genut": "1"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or "null")

    def projekt(self, name: str, fach: str) -> str:
        return self.api("POST", "/projekte", {"name": name, "fach": fach})["slug"]

    def oeffnen(self, adresse: str = "") -> None:
        self.pg.goto("about:blank")   # sonst wäre ein anderer Anker derselben Seite kein Neuladen
        self.pg.goto(f"{self.basis}/ui/{adresse}")

    def einstellungen(self) -> None:
        self.oeffnen("#/einstellungen/faecher")
        self.pg.wait_for_selector(f"{BEREICH} [data-liste=aktiv]")

    def faecher_zur_wahl(self) -> list[str]:
        """Schlüssel im Auswahlfeld von „Neues Projekt“ (Dialog danach wieder zu)."""
        if "einstellungen" in self.pg.url:
            self.pg.click('header.kopf nav a[href="#/"]')
        self.pg.click("#neuBtn")
        self.pg.wait_for_selector("#dlg[open] select[name=fach]")
        keys = self.pg.eval_on_selector_all("#dlg select[name=fach] option", "os => os.map(o => o.value).filter(Boolean)")   # ohne „Fach wählen“
        self.pg.click('#dlg button[value="nein"]')
        return keys


BEREICH = '[data-bereich="einstellungen-faecher"]'
DLG = "#schuleDlg"


@pytest.fixture
def leer(tmp_path, monkeypatch):
    """App ohne gespeicherte Fächerwahl; die Hinweise (010) sind bestätigt. Breite wie am Handy."""
    shot = pytest.importorskip("tests.shot")
    if shot.browser_pfad() is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import sync_playwright

    from tests.conftest import alle_hinweise_bestaetigen

    projekte = tmp_path / "projekte"
    alle_hinweise_bestaetigen(projekte)
    (projekte / "faecher.json").unlink()
    cfg = tmp_path / "config.toml"
    cfg.write_text("[funktionen]\nki_einrichtung = false\n", encoding="utf-8")
    port = _frei()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "genut.server:app", "--host", "127.0.0.1", "--port", str(port),
                             "--log-level", "warning"], cwd=WURZEL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, "GENUT_PROJEKTE": str(projekte), "GENUT_CONFIG": str(cfg)})
    basis = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen(basis + "/api/gruppen", timeout=1).close()
                break
            except OSError:
                assert proc.poll() is None, "Server startet nicht"
                time.sleep(0.2)
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=shot.browser_pfad(), args=["--no-sandbox"])
            pg = b.new_context(viewport={"width": 375, "height": 800}).new_page()
            fehler = []
            pg.on("pageerror", lambda e: fehler.append(str(e)))
            yield App(pg, basis, projekte)
            assert fehler == []
            b.close()
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture
def app(leer):
    """Der Dialog war schon da („Später“): Standard-Fächer."""
    leer.api("POST", "/faecher/auswahl/spaeter")
    return leer


def _waehlen(pg, name: str, wert: str) -> None:
    pg.check(f'{DLG} input[name="{name}"][value="{wert}"]')


def _haken(pg) -> set[str]:
    return set(pg.eval_on_selector_all(f"{DLG} [data-fach]:checked", "es => es.map(e => e.dataset.fach)"))


def _zu(pg, sel: str = DLG) -> None:
    pg.wait_for_selector(sel, state="detached")


# ---------------------------------------------------------------- Dialog beim Start (US1, US5)

def test_erster_start_schule_waehlen(leer):
    pg = leer.pg
    leer.oeffnen()
    pg.wait_for_selector(f"{DLG}[open]")
    assert pg.is_disabled(f"{DLG} [data-aktion=fertig]") and not pg.is_visible(f"{DLG} [data-fach=mathe]")
    _waehlen(pg, "schulform", "hak")
    vorauswahl = leer.api("GET", "/faecher/katalog")["vorauswahl"]["hak"]
    assert _haken(pg) == set(vorauswahl)
    assert not pg.is_visible(f"{DLG} input[name=fachrichtung]")
    pg.uncheck(f"{DLG} [data-fach=englisch]")
    # „Weitere Fächer“ (eingeklappte Gruppen ohne Vorauswahl) gibt es nur, wenn eine Gruppe leer bleibt: bei der HAK seit
    # den 40 Fächern nicht mehr, dort steht „pos“ schon in der sichtbaren Gruppe Informatik.
    if pg.locator(f"{DLG} summary").count():
        pg.click(f"{DLG} summary")
    pg.check(f"{DLG} [data-fach=pos]")
    n = len(vorauswahl)
    assert pg.inner_text(f"{DLG} .schule-zaehler") == f"{n} Fächer gewählt"
    _kein_querscroll(pg)
    pg.click(f"{DLG} [data-aktion=fertig]")
    _zu(pg)
    erwartet = set(vorauswahl) - {"englisch"} | {"pos"}
    assert set(leer.api("GET", "/faecher/auswahl")["aktiv"]) == erwartet
    keys = leer.faecher_zur_wahl()
    assert set(keys) == erwartet | {"sonstiges"} and keys[-1] == "sonstiges"
    pg.reload()                                                  # kommt nicht wieder
    pg.wait_for_selector("#neuBtn")
    pg.wait_for_timeout(500)
    assert pg.locator(DLG).count() == 0


def test_fachrichtung_und_wechsel_der_schulform(leer):
    pg = leer.pg
    leer.oeffnen()
    pg.wait_for_selector(f"{DLG}[open]")
    _waehlen(pg, "schulform", "htl")
    assert "Fachrichtung" in pg.inner_text(f"{DLG} .schule-zaehler") and pg.is_disabled(f"{DLG} [data-aktion=fertig]")
    _waehlen(pg, "fachrichtung", "informatik")
    v = leer.api("GET", "/faecher/katalog")["vorauswahl"]
    assert _haken(pg) == set(v["htl/informatik"])
    _waehlen(pg, "fachrichtung", "bau")                          # ohne eigene Änderung: Haken folgen
    assert _haken(pg) == set(v["htl/bau"])
    pg.uncheck(f"{DLG} [data-fach=physik]")
    _waehlen(pg, "schulform", "hak")                             # mit eigener Änderung: Rückfrage
    pg.wait_for_selector("#dlg[open]")
    pg.click('#dlg button[value="nein"]')
    assert _haken(pg) == set(v["htl/bau"]) - {"physik"}
    _waehlen(pg, "schulform", "andere")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_function(f"document.querySelectorAll('{DLG} [data-fach]:checked').length === 0")
    assert "Meine Fächer" in pg.inner_text(DLG) and pg.is_visible(f"{DLG} [data-fach=mathe]")   # Katalog offen
    pg.click(f"{DLG} [data-aktion=fertig]")
    _zu(pg)
    assert leer.faecher_zur_wahl() == ["sonstiges"]


@pytest.mark.parametrize("weg", ["knopf", "escape"])
def test_spaeter_laesst_die_bisherigen_faecher(leer, weg):
    pg = leer.pg
    leer.oeffnen()
    pg.wait_for_selector(f"{DLG}[open]")
    if weg == "knopf":
        pg.click(f"{DLG} [data-aktion=spaeter]")
    else:
        pg.keyboard.press("Escape")
    _zu(pg)
    keys = leer.faecher_zur_wahl()
    assert len(keys) == STANDARD_NAMEN + 1 and "mathe" in keys
    assert pg.locator("#dlg optgroup").count() == 0              # 12 Fächer: noch flach
    pg.reload()
    pg.wait_for_selector("#neuBtn")
    pg.wait_for_timeout(500)
    assert pg.locator(DLG).count() == 0


def test_update_mit_alten_projekten(leer):
    """Projektordner von vorher ohne `faecher.json`: nichts verschwindet, die Rückfrage nennt die Fächer mit Projekten."""
    pg = leer.pg
    for name, fach in (("Säuren", "chemie"), ("Basen", "chemie"), ("Klassen", "pos"), ("Integrale", "mathe")):
        leer.projekt(name, fach)
    leer.oeffnen()
    pg.wait_for_selector(f"{DLG}[open]")
    assert pg.locator(".karte.projekt").count() == 4
    _waehlen(pg, "schulform", "hlt")                             # HLT hat weder Chemie noch Programmieren (die HAK seit 014 Chemie)
    pg.click(f"{DLG} [data-aktion=fertig]")
    pg.wait_for_selector("#dlg[open]")
    text = pg.inner_text("#dlg")
    assert "Chemie: 2 Projekte" in text and "Software Engineering: 1 Projekt" in text
    assert "Mathematik" not in text and "Physik" not in text     # behält den Haken bzw. hat keine Projekte
    pg.click('#dlg button[value="nein"]')
    assert pg.locator(f"{DLG}[open]").count() == 1 and not leer.api("GET", "/faecher/auswahl")["gesehen"]
    pg.click(f"{DLG} [data-aktion=fertig]")
    pg.click('#dlg button[value="ja"]')
    _zu(pg)
    pg.select_option("#modusSel", "fach")
    pg.wait_for_selector('.gruppe[data-id="chemie"]')
    assert pg.locator(".karte.projekt").count() == 4
    assert pg.inner_text('.gruppe[data-id="chemie"] .gruppe-name') == "Chemie"
    assert "chemie" not in leer.faecher_zur_wahl()


def test_reihenfolge_hinweis_dialog_tour(leer):
    pg = leer.pg
    (leer.projekte / "zustand.json").unlink()                    # wirklich der erste Start
    leer.oeffnen()
    pg.wait_for_selector("dialog#hinweis[open]")
    pg.wait_for_timeout(300)
    assert pg.locator(DLG).count() == 0
    pg.click('dialog#hinweis [data-aktion="verstanden"]')
    pg.click(".lr-rolle [data-rolle=lernen]")                    # Feature 016: zuerst die Rolle
    pg.wait_for_selector(f"{DLG}[open]")
    assert pg.locator(".driver-popover").count() == 0
    pg.click(f"{DLG} [data-aktion=spaeter]")
    pg.wait_for_selector(".driver-popover.genut-tour")


def test_dialog_mit_tastatur_und_namen(leer):
    pg = leer.pg
    leer.oeffnen()
    pg.wait_for_selector(f"{DLG}[open]")
    assert pg.get_attribute(DLG, "aria-labelledby") == "schuleTitel" and pg.inner_text("#schuleTitel") == "Deine Schule"
    assert pg.evaluate("document.activeElement.name") == "schulform"
    pg.keyboard.press("Space")                                   # HTL
    for _ in range(7):                                           # bis „Mittelschule“
        pg.keyboard.press("ArrowDown")
    assert pg.evaluate("document.activeElement.value") == "mittelschule"
    pg.keyboard.press("Tab")
    key = pg.evaluate("document.activeElement.dataset.fach")
    assert key in _haken(pg)
    pg.keyboard.press("Space")
    assert key not in _haken(pg)
    assert pg.get_by_role("radio", name="Mittelschule").is_checked()
    assert pg.get_by_role("checkbox", name="Mathematik").count() == 1
    assert pg.get_by_role("group", name="Schulform").count() == 1
    assert pg.get_attribute(f"{DLG} .schule-zaehler", "aria-live") == "polite"
    for _ in range(40):
        if pg.evaluate("document.activeElement.dataset.aktion") == "fertig":
            break
        pg.keyboard.press("Tab")
    pg.keyboard.press("Enter")
    _zu(pg)
    a = leer.api("GET", "/faecher/auswahl")
    assert a["schulform"] == "mittelschule" and key not in a["aktiv"]


# ---------------------------------------------------------------- „Neues Projekt“

def test_letztes_fach_vorbelegt_und_gruppiert_ab_13(app):
    pg = app.pg
    app.api("POST", "/faecher/eigene", {"name": "Ton <i>&</i> Licht"})
    app.oeffnen()
    pg.click("#neuBtn")
    sel = "#dlg select[name=fach]"
    pg.wait_for_selector(sel)
    assert pg.input_value(sel) == "" and "Fach wählen" in pg.locator(f"{sel} option:checked").text_content()   # beim ersten Mal nichts vorgewählt
    pg.fill("#dlg input[name=name]", "Kinematik")
    pg.click('#dlg button[value="ja"]')
    assert pg.locator("#dlg[open]").count() == 1 and pg.eval_on_selector(sel, "s => s.validationMessage") == "Wähle ein Fach."
    assert pg.locator(f"{sel} optgroup").count() == 5            # 13 aktive Fächer
    assert pg.get_attribute(f"{sel} optgroup >> nth=-1", "label") == "Eigene Fächer"
    assert "Ton <i>&</i> Licht" in pg.locator(f"{sel} optgroup >> nth=-1").inner_text()
    assert pg.eval_on_selector(sel, "s => s.lastElementChild.textContent") == "Allgemein"
    pg.select_option(sel, "physik")
    pg.fill("#dlg input[name=name]", "Kinematik")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_function("location.hash === '#/p/kinematik/fotos'")
    pg.click('header.kopf nav a[href="#/"]')
    pg.click("#neuBtn")
    assert pg.input_value(sel) == "physik"
    pg.click('#dlg button[value="nein"]')
    app.api("PUT", "/faecher/auswahl", {"aktiv": ["mathe", "deutsch"]})   # gilt ohne Neuladen (FR-015)
    pg.click("#neuBtn")
    pg.wait_for_function(f"document.querySelectorAll('{sel} option').length === 4")
    assert pg.input_value(sel) == ""                             # Physik ist weg: neu wählen


# ---------------------------------------------------------------- „Meine Fächer“ (US3)

def _summen(ordner: Path) -> dict[str, str]:
    return {str(f.relative_to(ordner)): hashlib.sha256(f.read_bytes()).hexdigest() for f in ordner.rglob("*") if f.is_file()}


def test_fach_mit_projekt_entfernen_und_wieder_anzeigen(app):
    pg = app.pg
    slug = app.projekt("Säuren", "chemie")
    shutil.copy(WURZEL / "tests" / "fixtures" / "naturwiss" / "inhalt.json", app.projekte / slug / "inhalt.json")
    vorher = _summen(app.projekte / slug)
    app.einstellungen()
    assert pg.locator('.einst-nav a[data-bereich="faecher"][aria-current="page"]').count() == 1
    assert pg.inner_text(f"{BEREICH} [data-schulform]") == "nicht gewählt"
    zeile = f'{BEREICH} [data-liste=aktiv] [data-fach="chemie"]'
    assert "1 Projekt" in pg.inner_text(zeile)
    _kein_querscroll(pg)
    pg.click(f"{zeile} [data-aktion=entfernen]")
    pg.wait_for_selector("#dlg[open]")
    assert "1 Projekt" in pg.inner_text("#dlg") and "bleiben sichtbar" in pg.inner_text("#dlg")
    pg.click('#dlg button[value="nein"]')
    assert pg.locator(zeile).count() == 1
    pg.click(f"{zeile} [data-aktion=entfernen]")
    pg.click('#dlg button[value="ja"]')
    weg = f'{BEREICH} [data-liste=versteckt] [data-fach="chemie"]'
    pg.wait_for_selector(weg)
    pg.click(f'{BEREICH} [data-liste=aktiv] [data-fach="physik"] [data-aktion=entfernen]')   # ohne Projekte: ohne Rückfrage
    pg.wait_for_selector(f'{BEREICH} [data-fach="physik"]', state="detached")
    assert _summen(app.projekte / slug) == vorher                # SC-008: am Projekt ändert sich nichts
    # Das Projekt bleibt sichtbar, trägt seinen Fachnamen und lässt sich bauen
    keys = app.faecher_zur_wahl()
    assert "chemie" not in keys and "physik" not in keys
    assert "Chemie" in pg.inner_text(f'.karte.projekt[href="#/p/{slug}"]')
    pg.click(f'.karte.projekt[href="#/p/{slug}"] h3')
    pg.wait_for_selector(".stepper")
    assert "chemie" in pg.inner_text(".eyebrow").lower() and pg.evaluate("document.documentElement.dataset.profil") == "mathe_nw"
    app.api("POST", f"/projekte/{slug}/neu_bauen")
    assert 'data-profil="mathe_nw"' in (app.projekte / slug / "out" / "index.html").read_text(encoding="utf-8")
    app.einstellungen()
    pg.click(f"{weg} [data-aktion=anzeigen]")
    pg.wait_for_selector(zeile)
    assert "chemie" in app.faecher_zur_wahl()


def test_faecher_aendern_dialog(app):
    pg = app.pg
    eigen = app.api("POST", "/faecher/eigene", {"name": "Ton"})["key"]
    app.einstellungen()
    pg.click(f"{BEREICH} [data-aktion=faecher-aendern]")
    pg.wait_for_selector(f"{DLG}[open]")
    vorher = _haken(pg)
    assert len(vorher) == STANDARD_NAMEN + 1 and pg.is_disabled(f"{DLG} [data-aktion=vorauswahl]")
    _waehlen(pg, "schulform", "hak")
    assert _haken(pg) == vorher                                  # nur die Schulform ändert sich (US3-5)
    pg.click(f"{DLG} [data-aktion=vorauswahl]")
    pg.click('#dlg button[value="ja"]')
    v = set(app.api("GET", "/faecher/katalog")["vorauswahl"]["hak"])
    pg.wait_for_function(f"document.querySelector('{DLG} [data-fach=rechnungswesen]').checked")   # Vorauswahl ist übernommen
    assert _haken(pg) == v | {eigen}                             # eigene Fächer behalten ihren Haken
    pg.click(f"{DLG} [data-aktion=abbrechen]")
    _zu(pg)
    assert app.api("GET", "/faecher/auswahl")["schulform"] is None
    pg.click(f"{BEREICH} [data-aktion=faecher-aendern]")
    pg.wait_for_selector(f"{DLG}[open]")
    _waehlen(pg, "schulform", "ahs_oberstufe")
    _waehlen(pg, "fachrichtung", "gymnasium")
    pg.click(f"{DLG} [data-aktion=fertig]")
    _zu(pg)
    pg.wait_for_function(f"document.querySelector('{BEREICH} [data-schulform]').textContent === 'AHS-Oberstufe · Gymnasium'")
    pg.wait_for_function("document.activeElement.dataset.aktion === 'faecher-aendern'")
    pg.click(f"{BEREICH} [data-aktion=zuruecksetzen]")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_function(f"document.querySelector('{BEREICH} [data-schulform]').textContent === 'nicht gewählt'")
    a = app.api("GET", "/faecher/auswahl")
    assert a["aktiv"] == a["standard"] and [e["key"] for e in a["eigene"]] == [eigen]
    assert pg.locator(f'{BEREICH} [data-liste=versteckt] [data-fach="{eigen}"]').count() == 1


def test_kaputte_datei_meldet_sich_in_den_einstellungen(app):
    (app.projekte / "faecher.json").write_text("{kaputt", encoding="utf-8")
    app.einstellungen()
    assert app.pg.locator(DLG).count() == 0
    assert "nicht lesbar" in app.pg.inner_text(f"{BEREICH} .einst-fehler")
    assert (app.projekte / "faecher.json").read_text(encoding="utf-8") == "{kaputt"


# ---------------------------------------------------------------- Eigenes Fach (US4)

def test_eigenes_fach_anlegen_aendern_loeschen(app):
    pg = app.pg
    name = '<b>x</b> & "Technik"'
    app.einstellungen()
    pg.click(f"{BEREICH} [data-aktion=eigenes-fach]")
    pg.wait_for_selector("#eigenDlg[open]")
    assert pg.input_value("#eigenDlg select[name=profil]") == "wissen"
    assert "Zeitleisten" in pg.inner_text("#eigen-profil-text")
    pg.click("#eigenDlg [data-aktion=speichern]")
    fehler = '#eigenDlg [data-fehler="name"]'
    assert "Namen" in pg.inner_text(fehler) and pg.get_attribute(fehler, "role") == "alert"
    pg.fill("#eigenDlg input[name=name]", " mathematik ")        # Katalogname, andere Schreibweise
    pg.keyboard.press("Enter")
    pg.wait_for_function(f"document.querySelector('{fehler}').textContent.includes('gibt es schon')")
    _kein_querscroll(pg)
    pg.fill("#eigenDlg input[name=name]", name)
    pg.select_option("#eigenDlg select[name=profil]", "programmieren")
    assert "Code" in pg.inner_text("#eigen-profil-text")
    pg.click("#eigenDlg [data-aktion=speichern]")
    _zu(pg, "#eigenDlg")
    [fach] = app.api("GET", "/faecher/auswahl")["eigene"]
    zeile = f'{BEREICH} [data-fach="{fach["key"]}"]'
    pg.wait_for_selector(zeile)
    assert name in pg.inner_text(zeile) and pg.locator(f"{zeile} b").count() == 0
    # Sofort bei „Neues Projekt“, Name überall nur Text
    pg.click('header.kopf nav a[href="#/"]')
    pg.click("#neuBtn")
    pg.select_option("#dlg select[name=fach]", fach["key"])
    pg.fill("#dlg input[name=name]", "Eins")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_function("location.hash === '#/p/eins/fotos'")
    pg.wait_for_selector(".eyebrow")
    assert name in pg.text_content(".eyebrow") and pg.locator(".eyebrow b").count() == 0
    assert pg.evaluate("document.documentElement.dataset.profil") == "programmieren"
    # Mit Projekt: „Ausblenden“ statt „Löschen“
    app.einstellungen()
    pg.click(f"{zeile} [data-aktion=bearbeiten]")
    pg.wait_for_selector("#eigenDlg[open]")
    assert pg.locator("#eigenDlg [data-aktion=loeschen]").count() == 0
    pg.click("#eigenDlg [data-aktion=ausblenden]")
    assert "1 Projekt" in pg.inner_text("#dlg")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_selector(f"{BEREICH} [data-liste=versteckt] [data-fach]")
    # Ohne Projekt: umbenennen, dann löschen
    app.api("DELETE", "/projekte/eins")
    app.einstellungen()
    pg.click(f"{zeile} [data-aktion=bearbeiten]")
    pg.fill("#eigenDlg input[name=name]", "Technik")
    pg.click("#eigenDlg [data-aktion=speichern]")
    _zu(pg, "#eigenDlg")
    pg.wait_for_function(f"document.querySelector('{zeile} strong').textContent === 'Technik'")
    pg.click(f"{zeile} [data-aktion=bearbeiten]")
    pg.click("#eigenDlg [data-aktion=loeschen]")
    pg.click('#dlg button[value="ja"]')
    pg.wait_for_selector(zeile, state="detached")
    assert app.api("GET", "/faecher/auswahl")["eigene"] == []


def test_projekt_mit_fremdem_fach_heisst_allgemein(app):
    slug = app.projekt("Import", "mathe")
    pfad = app.projekte / slug / "projekt.json"
    pfad.write_text(json.dumps({**json.loads(pfad.read_text(encoding="utf-8")), "fach": "eigen-zzzz"}), encoding="utf-8")
    app.oeffnen()
    app.pg.wait_for_selector(".karte.projekt")
    assert "Allgemein" in app.pg.inner_text(".karte.projekt") and "eigen-zzzz" not in app.pg.inner_text("#app")
