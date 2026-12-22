"""Browser-Suche und Startschalter (013 T006, research R2/R3)."""
import json
import os
from pathlib import Path

import pytest

from genut.funktionen.fenster import browser
from genut.funktionen.fenster.browser import BrowserFund


@pytest.fixture
def rechner(tmp_path, monkeypatch):
    """Leerer Rechner in tmp_path: absolute Orte (`/Applications`, `/snap` …) liegen unter `wurzel`."""
    wurzel, heim, bin_ = tmp_path / "wurzel", tmp_path / "heim", tmp_path / "bin"
    for o in (wurzel, heim, bin_):
        o.mkdir()
    monkeypatch.setattr(browser, "_WURZEL", wurzel)
    monkeypatch.setattr(browser, "_registry", lambda name: None)
    r = type("Rechner", (), {})()
    r.wurzel, r.heim, r.bin = wurzel, heim, bin_
    r.umgebung = {"HOME": str(heim), "PATH": str(bin_)}
    return r


def programm(pfad: Path) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text("#!/bin/sh\n", encoding="utf-8")
    pfad.chmod(0o755)
    return pfad


def test_nichts_gefunden(rechner):
    for system in ("linux", "darwin", "win32"):
        assert browser.finden(system, rechner.umgebung) is None


def test_linux_chrome_vor_edge(rechner):
    edge = programm(rechner.bin / "microsoft-edge-stable")
    assert browser.finden("linux", rechner.umgebung) == BrowserFund("edge", edge, "pfad")
    chrome = programm(rechner.bin / "google-chrome")
    assert browser.finden("linux", rechner.umgebung) == BrowserFund("chrome", chrome, "pfad")
    stable = programm(rechner.bin / "google-chrome-stable")
    assert browser.finden("linux", rechner.umgebung).pfad == stable


def test_linux_andere_browser_zaehlen_nicht(rechner):
    for name in ("chromium", "chromium-browser", "brave", "brave-browser", "vivaldi", "opera", "firefox"):
        programm(rechner.bin / name)
    assert browser.finden("linux", rechner.umgebung) is None


@pytest.mark.parametrize("ort, art, quelle", [
    ("w:var/lib/flatpak/exports/bin/com.google.Chrome", "chrome", "flatpak"),
    ("h:.local/share/flatpak/exports/bin/com.google.Chrome", "chrome", "flatpak"),
    ("w:run/host/usr/bin/google-chrome-stable", "chrome", "ort"),
    ("w:snap/bin/google-chrome", "chrome", "snap"),
    ("w:var/lib/flatpak/exports/bin/com.microsoft.Edge", "edge", "flatpak"),
    ("h:.local/share/flatpak/exports/bin/com.microsoft.Edge", "edge", "flatpak"),
    ("w:run/host/usr/bin/microsoft-edge", "edge", "ort"),
])
def test_linux_feste_orte(rechner, ort, art, quelle):
    basis = rechner.wurzel if ort[0] == "w" else rechner.heim
    pfad = programm(basis / ort[2:])
    assert browser.finden("linux", rechner.umgebung) == BrowserFund(art, pfad, quelle)


def test_macos(rechner):
    edge = programm(rechner.wurzel / "Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
    assert browser.finden("darwin", rechner.umgebung) == BrowserFund("edge", edge, "ort")
    chrome = programm(rechner.heim / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    assert browser.finden("darwin", rechner.umgebung) == BrowserFund("chrome", chrome, "ort")


@pytest.mark.parametrize("variable", ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"])
def test_windows_drei_wurzeln(rechner, tmp_path, variable):
    rechner.umgebung[variable] = str(tmp_path / "win")
    edge = programm(tmp_path / "win" / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    assert browser.finden("win32", rechner.umgebung) == BrowserFund("edge", edge, "ort")
    chrome = programm(tmp_path / "win" / "Google" / "Chrome" / "Application" / "chrome.exe")
    assert browser.finden("win32", rechner.umgebung) == BrowserFund("chrome", chrome, "ort")


def test_windows_registry(rechner, tmp_path, monkeypatch):
    chrome = programm(tmp_path / "anders" / "chrome.exe")
    monkeypatch.setattr(browser, "_registry", lambda name: str(chrome) if name == "chrome.exe" else None)
    assert browser.finden("win32", rechner.umgebung) == BrowserFund("chrome", chrome, "registry")


@pytest.mark.skipif(os.name == "nt", reason="Ausführrecht gibt es nur unter POSIX")
def test_nicht_ausfuehrbar_zaehlt_nicht(rechner):
    programm(rechner.wurzel / "snap/bin/google-chrome").chmod(0o644)
    assert browser.finden("linux", rechner.umgebung) is None


@pytest.mark.parametrize("wert, art", [
    ("/x/msedge.exe", "edge"), ("/x/microsoft-edge-stable", "edge"), ("/x/Microsoft Edge", "edge"),
    ("/x/google-chrome", "chrome"), ("/edge/irgendwas", "chrome"),
])
def test_umgebung_ueberschreibt(rechner, wert, art):
    programm(rechner.bin / "google-chrome-stable")
    fund = browser.finden("linux", {**rechner.umgebung, "GENUT_BROWSER": wert})
    assert fund == BrowserFund(art, Path(wert), "umgebung")


def test_umgebung_keiner(rechner):
    programm(rechner.bin / "google-chrome-stable")
    assert browser.finden("linux", {**rechner.umgebung, "GENUT_BROWSER": "keiner"}) is None


def test_startschalter(monkeypatch, tmp_path):
    monkeypatch.delenv("GENUT_BROWSER_EXTRA", raising=False)
    fund = BrowserFund("chrome", Path("/opt/chrome"), "ort")
    profil = tmp_path / "mein profil"
    befehl = browser.startschalter(fund, "http://127.0.0.1:8765/", profil, "genut-genut")
    assert befehl == [str(fund.pfad), "--app=http://127.0.0.1:8765/", f"--user-data-dir={profil}",
                      "--class=genut-genut", "--no-first-run", "--no-default-browser-check", "--disable-sync",
                      "--disk-cache-size=52428800", "--disable-background-mode",
                      "--disable-features=msEdgeStartupBoost,Translate", "--window-size=1280,860"]
    monkeypatch.setenv("GENUT_BROWSER_EXTRA", "--headless=new --lang=de")
    assert browser.startschalter(fund, "u", profil, "x")[-2:] == ["--headless=new", "--lang=de"]


@pytest.mark.parametrize("platz,erwartet", [
    ({"left": 10, "top": 20, "right": 1010, "bottom": 720, "maximized": False}, "--window-size=1000,700"),
    ({"left": 0, "top": 0, "right": 900, "bottom": 700, "maximized": True}, "--start-maximized"),
    ({"left": 0, "top": 0, "right": 5, "bottom": 5}, "--window-size=1280,860"),
    ({"left": "x", "top": 0, "right": 5, "bottom": 5}, "--window-size=1280,860"),
    (None, "--window-size=1280,860"),
])
def test_fenstergroesse_aus_dem_profil(tmp_path, platz, erwartet):
    (tmp_path / "Default").mkdir()
    # so verschachtelt legt Chrome den Schlüssel „127.0.0.1_/“ ab
    daten = {"browser": {"app_window_placement": {"127": {"0": {"0": {"1_/": platz}}}}}}
    (tmp_path / "Default" / "Preferences").write_text(json.dumps(daten), encoding="utf-8")
    befehl = browser.startschalter(BrowserFund("chrome", Path("/opt/chrome"), "ort"), "u", tmp_path, "x")
    assert [s for s in befehl if "window-size" in s or "maximized" in s] == [erwartet]
    (tmp_path / "Default" / "Preferences").write_text("kaputt", encoding="utf-8")
    assert "--window-size=1280,860" in browser.startschalter(BrowserFund("chrome", Path("/opt/chrome"), "ort"), "u", tmp_path, "x")
