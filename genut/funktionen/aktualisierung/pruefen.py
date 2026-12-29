"""Versionsprüfung: Quelle, Takt und Vergleich (Feature 015, research R7/R8). Fehler bleiben still.

Der Stand liegt in `<projekte>/zustand.json` unter `aktualisierung`: `geprueft`, `neueste`, `weggeklickt`.
"""
from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime, timedelta

import httpx

from ... import config, hinweise, installation
from ...sprache import aktuell, tx

NAME = "aktualisierung"
TAKT = timedelta(hours=24)
NACH_FEHLER_S = 3600   # ohne Netz nicht bei jedem Öffnen wieder 5 s warten
ZEITLIMIT_S = 5

_TAG = re.compile(r"genut-v(\d{1,6}\.\d{1,6}\.\d{1,6})")
_VERSION = re.compile(r"\d{1,6}\.\d{1,6}\.\d{1,6}")
_sperre = threading.Lock()
_gescheitert: float | None = None


def _jetzt() -> datetime:
    return datetime.now()


def _teile(version) -> tuple[int, ...] | None:
    """`X.Y.Z` als Zahlen; alles andere (Vorabversion, „unbekannt“) ist `None` und damit nie neuer."""
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        return None
    return tuple(int(t) for t in version.split("."))


def ist_neuer(neueste, installiert) -> bool:
    a, b = _teile(neueste), _teile(installiert)
    return a is not None and b is not None and a > b


def quelle() -> str:
    """Adresse der Release-API; `GENUT_RELEASE_QUELLE` ersetzt sie (Tests; leer = gar nicht fragen)."""
    return os.environ.get("GENUT_RELEASE_QUELLE", config.laden()[NAME]["quelle"])


def _holen(adresse: str) -> str | None:
    """Version des neuesten Releases; `None`, wenn es nur eine Vorabversion oder einen fremden Tag gibt."""
    r = httpx.get(adresse, timeout=ZEITLIMIT_S, follow_redirects=True,
                  headers={"Accept": "application/vnd.github+json", "User-Agent": "genut"})
    r.raise_for_status()
    daten = r.json()
    if daten.get("draft") or daten.get("prerelease"):
        return None
    treffer = _TAG.fullmatch(str(daten.get("tag_name", "")))
    return treffer[1] if treffer else None


def _faellig(stand: dict) -> bool:
    if _gescheitert is not None and time.monotonic() - _gescheitert < NACH_FEHLER_S:
        return False
    try:
        alter = _jetzt() - datetime.fromisoformat(stand["geprueft"])
    except (KeyError, TypeError, ValueError):
        return True
    return not timedelta(0) <= alter < TAKT   # auch, wenn die Uhr zurückgestellt wurde


def stand() -> dict:
    """Antwort von `GET /api/aktualisierung`; fragt vorher nach, wenn die letzte Prüfung einen Tag her ist."""
    global _gescheitert
    with _sperre:
        z = hinweise.modul_zustand(NAME)
        adresse = quelle()
        if adresse and _faellig(z):
            try:
                neueste = _holen(adresse)
                _gescheitert = None
                z = hinweise.modul_zustand_setzen(NAME, geprueft=_jetzt().isoformat(timespec="seconds"), neueste=neueste)
            except Exception:  # kein Netz, Limit, kaputte Antwort, Ordner nicht beschreibbar: still, später nochmal
                _gescheitert = time.monotonic()
    neueste = z.get("neueste")
    if not ist_neuer(neueste, installation.genut_version()) or z.get("weggeklickt") == neueste:
        return {"neu": False}
    seite = config.laden()[NAME]["seite"]
    if aktuell() == "en" and seite == config.STANDARD[NAME]["seite"]:   # eine eigene Adresse bleibt, wie sie ist
        seite = seite.replace("/download.html", "/en/download.html")
    return {"neu": True, "version": neueste, "url": seite}


def spaeter(version: str) -> None:
    """„Später“: diese Version nicht mehr melden, die nächste schon."""
    if _teile(version) is None:
        raise ValueError(tx("Keine Version"))
    with _sperre:
        hinweise.modul_zustand_setzen(NAME, weggeklickt=version)
