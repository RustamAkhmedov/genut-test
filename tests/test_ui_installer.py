"""Oberfläche des Installers im echten Browser (Feature 015 T017): Der gebaute Installer läuft im Testmodus gegen das
Mini-Release aus `installer/testdaten/`, dessen Setup dieselben Fragen stellt wie das echte."""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from tests import shot  # noqa: E402

WURZEL = Path(__file__).resolve().parents[1]
GO = shutil.which("go") or next((str(p) for p in [Path.home() / ".local/share/go-sdk/go/bin/go"] if p.exists()), None)
pytestmark = pytest.mark.skipif(GO is None or sys.platform == "win32", reason="Go fehlt oder Windows")

_spec = importlib.util.spec_from_file_location("mini_release", WURZEL / "installer" / "testdaten" / "server.py")
mini_release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mini_release)


@pytest.fixture(scope="module")
def programm(tmp_path_factory):
    ziel = tmp_path_factory.mktemp("bau") / "genut-installer"
    subprocess.run([GO, "build", "-ldflags", "-X main.version=9.9.9", "-o", str(ziel), "."], cwd=WURZEL / "installer", check=True, timeout=300)
    return ziel


def komplett_bauen(tmp: Path, version: str = "0.5.0") -> Path:
    """Der Komplett-Installer mit dem Mini-Release statt des echten Pakets (auch für werkzeuge/screenshots.py)."""
    (tmp / "paket.zip").write_bytes(mini_release.mini_zip(version, {".werkzeuge/mitgebracht/umgebung/marke.txt": "mitgebracht"}))
    subprocess.run([sys.executable, "installer/bauen.py", "linux", "--version", version, "--aus", str(tmp), "--komplett", str(tmp / "paket.zip"),
                    "--go", GO], cwd=WURZEL, check=True, timeout=300)
    assert not (WURZEL / "installer/internal/mitgebracht/paket.zip").exists()
    with tarfile.open(tmp / "genUt-Installer-komplett-linux-x64.tar.gz") as t:
        t.extractall(tmp, filter="data")
    return tmp / "genUt-Installer" / "genut-installer"


@pytest.fixture(scope="module")
def komplett(tmp_path_factory):
    return komplett_bauen(tmp_path_factory.mktemp("komplett"))


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=shot.browser_pfad(), args=["--no-sandbox", "--disable-gpu"])
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"Kein Browser: {e}")
        yield b
        b.close()


class Installer:
    """Ein laufender Installer; statt eines Fensters schreibt der „Öffner“ jede Adresse in eine Datei."""

    def __init__(self, programm: Path, browser, tmp: Path, version: str = "0.5.0", ziel: Path | None = None, umgebung: dict | None = None,
                 sprache: str | None = "de", locale: str = "de-AT", argumente: list[str] | None = None):
        self.tmp, self.ziel = tmp, ziel or tmp / "Lea Müller" / "genUt"
        self.release = mini_release.MiniRelease(version=version)
        threading.Thread(target=self.release.serve_forever, daemon=True).start()
        self.offen, self.fehler = tmp / "geoeffnet.txt", tmp / "fehler"
        oeffner = tmp / "oeffner.sh"
        oeffner.write_text(f'#!/bin/sh\necho "$1" >> "{self.offen}"\n')
        oeffner.chmod(0o755)
        env = {**os.environ, "GENUT_INSTALLER_TEST": "1", "GENUT_INSTALLER_BROWSER": "keiner", "GENUT_INSTALLER_OEFFNER": str(oeffner),
               "GENUT_INSTALLER_SPERRE": str(tmp / "sperre"), "GENUT_MINI_FEHLER": str(self.fehler), **(umgebung or {})}
        env.pop("GENUT_SPRACHE", None)
        if sprache:
            env["GENUT_SPRACHE"] = sprache
        self.prozess = subprocess.Popen([str(programm), "--ziel", str(self.ziel), "--quelle", self.release.adresse, *(argumente or [])], env=env)
        self.kontext = browser.new_context(viewport={"width": 760, "height": 780}, locale=locale, permissions=["clipboard-read", "clipboard-write"])
        self.s = self.kontext.new_page()
        self.s.set_default_timeout(10000)
        self.konsole: list[str] = []
        self.s.on("console", lambda m: self.konsole.append(m.text) if m.type == "error" else None)
        self.s.on("pageerror", lambda e: self.konsole.append(str(e)))
        self.s.goto(self.geoeffnet()[0])

    def geoeffnet(self) -> list[str]:
        ende = time.monotonic() + 10
        while not self.offen.exists() and time.monotonic() < ende:
            time.sleep(0.02)
        return self.offen.read_text().split()

    def titel(self, text: str) -> None:
        expect(self.s.locator("h1:visible")).to_have_text(text, timeout=15000)

    def knopf(self, name: str):
        return self.s.get_by_role("button", name=name, exact=True)

    def lesen(self, name: str) -> str:
        return (self.ziel / name).read_text(encoding="utf-8")

    def ende(self) -> None:
        self.kontext.close()
        self.prozess.terminate()
        try:
            self.prozess.wait(10)
        finally:
            self.prozess.kill()
            self.release.shutdown()
            self.release.server_close()


@pytest.fixture
def bauen(programm, browser, tmp_path):
    laufende: list[Installer] = []

    def neu(programm=programm, **mehr) -> Installer:
        tmp = tmp_path / str(len(laufende))
        tmp.mkdir()
        laufende.append(Installer(programm, browser, tmp, **mehr))
        return laufende[-1]

    yield neu
    for i in laufende:
        i.ende()


def bild(i: Installer, name: str) -> None:
    """Bilder für die Sichtprüfung: GENUT_BILDER=<ordner>, je hell und dunkel."""
    if ordner := os.environ.get("GENUT_BILDER"):
        for modus in ("light", "dark"):
            i.s.emulate_media(color_scheme=modus)
            i.s.wait_for_timeout(450)
            i.s.screenshot(path=f"{ordner}/{name}-{modus}.png")
        i.s.emulate_media(color_scheme="light")


def test_neuinstallation(bauen):
    i = bauen()
    s = i.s
    i.titel("genUt installieren")
    assert "t=" not in s.url, "Token bleibt nicht in der Adresszeile"
    expect(s.locator("#pfad")).to_have_text(str(i.ziel))
    expect(s.get_by_text("auch Python und Node.js, falls sie fehlen")).to_be_visible()
    expect(s.get_by_text("braucht kein Internet")).to_be_hidden()
    bild(i, "1-willkommen")
    i.knopf("Installieren").click()

    dialog = s.get_by_role("dialog")
    expect(dialog).to_contain_text("genUt braucht Chrome oder Edge.")
    expect(dialog).to_contain_text("Download-Seite jetzt öffnen?")
    expect(i.knopf("Nein")).to_be_focused()   # Standard des Setups
    s.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    bild(i, "2-frage")
    i.knopf("Ja").click()

    i.titel("genUt ist eingerichtet")
    assert i.geoeffnet()[1:] == ["https://www.google.com/chrome/"]
    expect(s.locator("#ergebnis")).to_contain_text("Welche KI genUt benutzt, wählst du beim ersten Öffnen.")
    expect(s.locator("#wo")).to_contain_text("Du findest genUt ab jetzt in der App-Suche.")
    bild(i, "6-fertig")
    assert i.lesen("antworten.txt").split() == ["py_holen=j", "browser=j", "starten=n"]
    s.locator("#technik summary").click()
    expect(s.locator("#protokoll")).to_contain_text("Antwort browser_laden: j")
    i.knopf("Technische Details kopieren").click()
    s.wait_for_timeout(200)
    assert "genUt-Installer 9.9.9" in s.evaluate("navigator.clipboard.readText()")

    i.knopf("genUt öffnen").click()
    i.titel("genUt öffnet sich")
    assert i.prozess.wait(10) == 0
    assert i.lesen("gestartet.txt").strip() == f"{i.ziel} -m genut fenster"
    assert not i.konsole


def test_alter_eintrag_bleibt(bauen):
    """Bot-Runde 4: Nach „Nein“ stand trotzdem „in der App-Suche“, dort startete aber das alte genUt."""
    i = bauen(umgebung={"GENUT_MINI_FREMDER_EINTRAG": "1", "GENUT_MINI_OHNE_FRAGE": "1"})
    i.titel("genUt installieren")
    i.knopf("Installieren").click()
    expect(i.s.get_by_role("dialog")).to_contain_text("Ersetzen?")
    i.knopf("Nein").click()
    i.titel("genUt ist eingerichtet")
    expect(i.s.locator("#ergebnis")).to_contain_text("Eintrag nicht angelegt")
    expect(i.s.locator("#wo")).to_contain_text("Zum Starten öffnest du start.sh im genUt-Ordner.")
    expect(i.s.locator("#wo")).not_to_contain_text("App-Suche")
    bild(i, "6-fertig-ohne-eintrag")
    assert not i.konsole


def test_komplett_braucht_kein_netz(bauen, komplett):
    i = bauen(programm=komplett)
    i.release.fehler = "weg"
    i.titel("genUt installieren")
    expect(i.s.get_by_text("braucht kein Internet")).to_be_visible()
    expect(i.s.get_by_text("falls sie fehlen")).to_be_hidden()
    bild(i, "1-komplett")
    i.knopf("Installieren").click()
    expect(i.s.get_by_role("dialog")).to_be_visible()
    assert i.s.locator("#schritte li").evaluate_all("l => l.filter(e => !e.hidden).map(e => e.textContent)") == ["Entpacken", "Einrichten"]
    i.knopf("Nein").click()
    i.titel("genUt ist eingerichtet")
    assert i.lesen(".venv/marke.txt") == "mitgebracht" and not i.konsole


def test_alle_texte_sind_uebersetzbar(bauen):
    """Feste Texte im Fenster laufen über denselben Weg wie in genUt: deutscher Satz als Schlüssel (017 T042)."""
    i = bauen()
    i.titel("genUt installieren")
    ohne = i.s.evaluate("""[...document.querySelectorAll('main *, dialog *')].filter(e => !e.closest('noscript') && !e.matches('[data-t]')
        && [...e.childNodes].some(k => k.nodeType === 3 && /[A-Za-zÄÖÜäöü]{3}/.test(k.data))).map(e => e.id || e.textContent.trim())""")
    assert set(ohne) <= {"arbeit-titel", "pfad", "genUt ist eingerichtet", "Installieren", "protokoll"}, ohne


def test_fehler_und_nochmal(bauen):
    i = bauen()
    i.fehler.touch()
    i.titel("genUt installieren")
    i.knopf("Installieren").click()
    i.titel("Das hat nicht geklappt")
    expect(i.s.locator("#fehler-text")).to_have_text("Das Einrichten ist fehlgeschlagen: pip install ist fehlgeschlagen.")
    bild(i, "7-fehler")
    i.fehler.unlink()
    i.knopf("Nochmal versuchen").click()
    expect(i.s.get_by_role("dialog")).to_contain_text("Download-Seite")
    expect(i.s.locator("#arbeit-titel")).to_have_text("genUt wird installiert")


def test_abgeschossen_und_weitermachen(bauen):
    """Ein Virenscanner beendet den Installer beim Einrichten (2026-12-24): Dateien und Protokoll bleiben, der nächste macht weiter."""
    i = bauen()
    i.titel("genUt installieren")
    i.knopf("Installieren").click()
    expect(i.s.locator("#dialog")).to_be_visible()
    i.prozess.kill()
    i.prozess.wait(10)
    assert "FRAGE browser_laden" in i.lesen(".werkzeuge/installer.log")

    n = bauen(ziel=i.ziel)
    n.titel("Installation fortsetzen")
    bild(n, "8-fortsetzen")
    n.knopf("Weitermachen").click()
    expect(n.s.locator("#arbeit-titel")).to_have_text("genUt wird installiert")
    dialog = n.s.locator("#dialog")
    expect(dialog).to_contain_text("Download-Seite")
    n.knopf("Nein").click()
    n.titel("genUt ist eingerichtet")
    assert "FRAGE browser_laden" in n.lesen(".werkzeuge/installer-vorher.log")
    fertig = bauen(ziel=i.ziel)
    fertig.titel("genUt reparieren")


def test_abbrechen_raeumt_auf(bauen):
    i = bauen()
    i.titel("genUt installieren")
    i.knopf("Installieren").click()
    dialog = i.s.locator("#dialog")
    expect(dialog).to_be_visible()
    i.knopf("Installation abbrechen").click()
    i.knopf("Weitermachen").click()
    expect(dialog).to_be_visible()
    i.knopf("Installation abbrechen").click()
    i.s.locator("#abbruch-ja").click()
    i.titel("Abgebrochen")
    assert not i.ziel.exists() and not (i.ziel.parent / ".genut-installer-temp").exists()
    i.knopf("Von vorne").click()
    i.knopf("Installieren").click()
    expect(dialog).to_be_visible()
    # Fenster zu, während das Setup fragt: der Installer räumt auf und endet
    i.prozess.terminate()
    assert i.prozess.wait(15) == 0
    assert not i.ziel.exists() and not (i.ziel.parent / ".genut-installer-temp").exists()
    i.titel("Der Installer ist beendet")


def test_update(bauen, tmp_path):
    i = bauen()
    i.titel("genUt installieren")
    i.knopf("Installieren").click()
    i.knopf("Nein").click()
    i.titel("genUt ist eingerichtet")
    (i.ziel / "projekte" / "mathe").mkdir(parents=True)
    (i.ziel / "projekte" / "mathe" / "dokument.json").write_text("{}")

    n = bauen(version="0.6.0", ziel=i.ziel)
    n.titel("genUt aktualisieren")
    expect(n.s.locator("[data-ansicht=aktualisieren]")).to_contain_text("Version 0.5.0 ist installiert, 0.6.0 ist da.")
    bild(n, "8-update")
    n.s.evaluate("""window.titel = []; new MutationObserver(() => titel.push(document.querySelector('#arbeit-titel').textContent))
        .observe(document.querySelector('#arbeit-titel'), {childList: true})""")
    n.knopf("Aktualisieren").click()
    n.knopf("Nein").click()
    n.titel("genUt ist aktualisiert")
    assert n.s.evaluate("titel.at(-1)") == "genUt wird aktualisiert"
    expect(n.s.locator("#ergebnis")).not_to_contain_text("wählst du beim ersten Öffnen")
    assert "0.6.0" in n.lesen("pyproject.toml") and n.lesen("projekte/mathe/dokument.json") == "{}"


def test_fremder_ordner_und_kein_netz(bauen, tmp_path):
    voll = tmp_path / "voll"
    voll.mkdir()
    (voll / "urlaub.jpg").touch()
    i = bauen(ziel=voll)
    i.titel("Das hat nicht geklappt")
    expect(i.s.locator("#fehler-text")).to_contain_text("In diesem Ordner liegt schon etwas anderes.")
    bild(i, "9-ordner")
    i.release.fehler = "weg"
    i.s.get_by_label("Anderer Ordner").fill(str(tmp_path / "neu"))
    i.knopf("Ordner übernehmen").click()
    expect(i.s.locator("#fehler-text")).to_contain_text("Keine Verbindung zu GitHub.")
    i.release.fehler = ""
    i.knopf("Nochmal versuchen").click()
    i.titel("genUt installieren")
    expect(i.s.locator("#pfad")).to_have_text(str(tmp_path / "neu"))


def test_schmal_und_grosse_schrift(bauen):
    i = bauen()
    i.titel("genUt installieren")
    passt = "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
    for breite in (375, 360, 320):
        i.s.set_viewport_size({"width": breite, "height": 700})
        i.s.locator("#erweitert").evaluate("e => e.open = true")
        assert i.s.evaluate(passt), breite
    bild(i, "10-schmal")
    i.knopf("Installieren").click()
    expect(i.s.locator("#dialog")).to_be_visible()
    assert i.s.evaluate(passt)
    zu_klein = i.s.evaluate("[...document.querySelectorAll('#dialog button')].filter(b => b.getBoundingClientRect().height < 44).length")
    assert zu_klein == 0
    bild(i, "11-schmal-dialog")


def test_kontrast():
    """Kontrast AA für alle Textfarben auf allen Flächen, hell und dunkel."""
    from genut.farbschemata import kontrast

    css = (WURZEL / "installer" / "ui" / "installer.css").read_text(encoding="utf-8")
    for block in re.findall(r"--bg:[^}]*?color-scheme", css, re.S):
        f = dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", block))
        for grund in ("bg", "surface"):
            for text in ("ink", "text", "muted", "accent", "ok", "warn", "err"):
                assert kontrast(f[text], f[grund]) >= 4.5, (text, grund)
            assert kontrast(f["rand-feld"], f[grund]) >= 3, grund
        assert kontrast(f["on-accent"], f["accent"]) >= 4.5


# ---------------------------------------------------------------- Englisch (017 T042)

DEUTSCH = re.compile(r"[äöüßÄÖÜ„]|\b(ist|wird|nicht|und|oder|Ordner|Schritt|Fertig|Abbrechen)\b")


def _nur_englisch(i: Installer) -> None:
    text = i.s.evaluate("""() => [document.title, ...[...document.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label')),
        document.body.innerText].join('\\n')""").replace(str(i.ziel), "")
    assert not DEUTSCH.search(text), DEUTSCH.search(text)[0] + "\n" + text


def test_fenster_in_der_sprache_des_browsers(bauen):
    """Nichts gewählt: Der Browser bestimmt, das Setup und das neue genUt bekommen dieselbe Sprache."""
    i = bauen(sprache=None, locale="en-GB")
    i.titel("Install genUt")
    assert i.s.evaluate("document.documentElement.lang") == "en"
    _nur_englisch(i)
    bild(i, "en-1-willkommen")
    i.knopf("Install").click()
    dialog = i.s.get_by_role("dialog")
    expect(dialog).to_contain_text("Open the download page now?")
    _nur_englisch(i)
    bild(i, "en-2-frage")
    i.knopf("Yes").click()
    i.titel("genUt is set up")
    expect(i.s.locator("#wo")).to_contain_text("From now on you will find genUt in the app search.")
    _nur_englisch(i)
    bild(i, "en-6-fertig")
    i.s.locator("#technik summary").click()
    protokoll = i.s.locator("#protokoll")
    expect(protokoll).to_contain_text("STEP ")   # auch die technischen Details (Bot-Runde 5)
    assert not re.search(r"\b(Ziel|Einrichten|Entpacken|Prüfen|Fertig|SCHRITT|FRAGE|Antwort)\b", protokoll.inner_text()), protokoll.inner_text()
    i.knopf("Open genUt").click()
    i.titel("genUt is opening")
    assert i.prozess.wait(10) == 0 and not i.konsole


def test_deutscher_browser_auf_englischem_system(bauen):
    i = bauen(sprache=None, locale="de-AT", umgebung={"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"})
    i.titel("genUt installieren")


def test_gewaehlte_sprache_geht_vor_und_fehler_auf_englisch(bauen, tmp_path):
    voll = tmp_path / "full"
    voll.mkdir()
    (voll / "holiday.jpg").touch()
    i = bauen(sprache=None, locale="de-AT", argumente=["--sprache", "en"], ziel=voll)
    i.titel("That didn’t work")
    _nur_englisch(i)
    i.fehler.touch()
    i.s.locator("#ziel").fill(str(tmp_path / "new"))
    i.s.locator("#ordner-form button[type=submit]").click()
    i.titel("Install genUt")
    i.ziel = tmp_path / "new"
    i.knopf("Install").click()
    i.titel("That didn’t work")
    expect(i.s.locator("#fehler-text")).to_have_text("Setting up failed: pip install failed.")
    _nur_englisch(i)
    bild(i, "en-7-fehler")


def test_alter_eintrag_bleibt_englisch(bauen):
    i = bauen(sprache="en", umgebung={"GENUT_MINI_FREMDER_EINTRAG": "1", "GENUT_MINI_OHNE_FRAGE": "1"})
    i.titel("Install genUt")
    i.knopf("Install").click()
    i.knopf("No").click()
    i.titel("genUt is set up")
    expect(i.s.locator("#ergebnis")).to_contain_text("Entry not created")
    expect(i.s.locator("#wo")).to_contain_text("start.sh")
