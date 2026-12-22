"""Chrome oder Edge finden und als App-Fenster aufrufen (Feature 013, research R2/R3).

Nur Chrome und Edge: Chromium, Brave, Vivaldi und Opera können die Spracherkennung der Mündlichen Prüfung nicht.
Teile der Ortsliste und der Startschalter nach flaskwebgui (ClimenteA/flaskwebgui, MIT-Lizenz), kein Code übernommen.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

_WURZEL = Path("/")   # Wurzel der festen Orte unter macOS/Linux (Tests: ein Ordner in tmp_path)
CACHE_BYTES = 50 * 1024 * 1024
ERSTE_GROESSE = "1280,860"


@dataclass(frozen=True)
class BrowserFund:
    art: str       # "chrome" | "edge"
    pfad: Path
    quelle: str    # "ort" | "pfad" | "registry" | "flatpak" | "snap" | "umgebung"


# Je Browser: Ordner und Programm unter Windows, Programm unter macOS, Namen im Suchpfad, Flatpak-Name, Snap
_WINDOWS = {"chrome": ("Google/Chrome", "chrome.exe"), "edge": ("Microsoft/Edge", "msedge.exe")}
_MACOS = {"chrome": "Google Chrome", "edge": "Microsoft Edge"}
_LINUX = {"chrome": ("google-chrome-stable", "google-chrome"), "edge": ("microsoft-edge-stable", "microsoft-edge")}
_FLATPAK = {"chrome": "com.google.Chrome", "edge": "com.microsoft.Edge"}
_SNAP = {"chrome": "google-chrome"}


def _registry(programm: str) -> str | None:
    """Pfad aus `App Paths` (deckt abweichende Installationsorte ab); nur unter Windows."""
    if sys.platform != "win32":
        return None
    import winreg

    schluessel = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{programm}"
    for wurzel in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            wert = winreg.QueryValue(wurzel, schluessel)
        except OSError:
            continue
        if wert:
            return wert.strip('"')
    return None


def _windows(art: str, umgebung: Mapping[str, str]) -> Iterator[tuple[Path, str]]:
    ordner, programm = _WINDOWS[art]
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if umgebung.get(variable):
            yield Path(umgebung[variable]) / ordner / "Application" / programm, "ort"
    if treffer := _registry(programm):
        yield Path(treffer), "registry"


def _macos(art: str, umgebung: Mapping[str, str]) -> Iterator[tuple[Path, str]]:
    name = _MACOS[art]
    for basis in (_WURZEL, _heim(umgebung)):
        yield basis / "Applications" / f"{name}.app" / "Contents" / "MacOS" / name, "ort"


def _linux(art: str, umgebung: Mapping[str, str]) -> Iterator[tuple[Path, str]]:
    for name in _LINUX[art]:
        if treffer := shutil.which(name, path=umgebung.get("PATH", "")):
            yield Path(treffer), "pfad"
    for basis in (_WURZEL / "var" / "lib", _heim(umgebung) / ".local" / "share"):
        yield basis / "flatpak" / "exports" / "bin" / _FLATPAK[art], "flatpak"
    for name in _LINUX[art]:   # genut läuft selbst in einem Flatpak
        yield _WURZEL / "run" / "host" / "usr" / "bin" / name, "ort"
    if art in _SNAP:
        yield _WURZEL / "snap" / "bin" / _SNAP[art], "snap"


def _heim(umgebung: Mapping[str, str]) -> Path:
    return Path(umgebung.get("HOME") or Path.home())


def finden(system: str | None = None, umgebung: Mapping[str, str] | None = None) -> BrowserFund | None:
    """Erster Treffer, Chrome vor Edge. `GENUT_BROWSER` (Pfad oder `keiner`) überschreibt die Suche."""
    system = system or sys.platform
    umgebung = os.environ if umgebung is None else umgebung
    if vorgabe := umgebung.get("GENUT_BROWSER"):
        if vorgabe == "keiner":
            return None
        name = Path(vorgabe).name.lower().replace(" ", "-")
        return BrowserFund("edge" if "msedge" in name or "microsoft-edge" in name else "chrome", Path(vorgabe),
                           "umgebung")
    orte = {"win32": _windows, "darwin": _macos}.get(system, _linux)
    for art in ("chrome", "edge"):
        for pfad, quelle in orte(art, umgebung):
            if pfad.is_file() and os.access(pfad, os.X_OK):
                return BrowserFund(art, pfad, quelle)
    return None


def _plaetze(wert) -> Iterator[dict]:
    """Gespeicherte Fensterplätze, egal wie tief: Chrome zerlegt den Schlüssel `127.0.0.1_/` an den Punkten."""
    if isinstance(wert, dict):
        if {"left", "top", "right", "bottom"} <= wert.keys():
            yield wert
        else:
            for w in wert.values():
                yield from _plaetze(w)


def _groesse(profil: Path) -> list[str]:
    """Chrome speichert die Größe des App-Fensters, nimmt sie beim nächsten Start aber nicht und öffnet ein halb so
    breites Fenster (geprüft mit Chrome unter Wayland, 2026-12-22). Deshalb gibt genUt sie ihm mit."""
    try:
        daten = json.loads((profil / "Default" / "Preferences").read_text(encoding="utf-8"))
        platz = next(_plaetze(daten["browser"]["app_window_placement"]))
        if platz.get("maximized"):
            return ["--start-maximized"]
        breite, hoehe = int(platz["right"] - platz["left"]), int(platz["bottom"] - platz["top"])
        if breite >= 300 and hoehe >= 300:
            return [f"--window-size={breite},{hoehe}"]
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        pass
    return [f"--window-size={ERSTE_GROESSE}"]


def startschalter(fund: BrowserFund, url: str, profil: Path, app_id: str) -> list[str]:
    """Vollständiger Aufruf. `--disable-background-mode` und `msEdgeStartupBoost`: sonst läuft der Browser nach dem
    letzten Fenster weiter, und genUt würde nie enden."""
    return [str(fund.pfad), f"--app={url}", f"--user-data-dir={profil}", f"--class={app_id}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", f"--disk-cache-size={CACHE_BYTES}",
            "--disable-background-mode", "--disable-features=msEdgeStartupBoost,Translate", *_groesse(profil),
            *shlex.split(os.environ.get("GENUT_BROWSER_EXTRA", ""), posix=os.name != "nt")]
