"""Abo-Programme erkennen (009-Nachtrag CLI, nachtrag-cli-plan.md „HTTP“): ist Codex, Grok Build oder Mistral Vibe
installiert, in welcher Version und angemeldet? Alles lokal, ohne Kontingent und ohne ein Wort an einen Anbieter.

Die Antwort enthält nie einen Pfad und nie den Inhalt einer Anmeldedatei: genut prüft nur, ob die Dateien da sind
(oder fragt den Statusbefehl des Programms), und liest sie nie (Constitution VI). Das Ergebnis liegt `GUELTIG_S`
Sekunden im Zwischenspeicher, `programme(neu=True)` prüft neu.

Testhaken: `_jetzt` (Uhr), `vergessen()` (Zwischenspeicher leeren).
"""
from __future__ import annotations

import threading
import time

from ...modelle import cli_profile, cli_programm, prozess
from ...modelle.base import ModellFehler
from ...modelle.cli_vorlagen import VORLAGEN, CliVorlage
from ...modelle.lauf import Abgebrochen
from ...sprache import tx

GUELTIG_S = 30.0
VERSION_ZEITLIMIT_S = 10.0
HINWEIS_UNBEKANNT = tx("Vermutlich angemeldet. Der Verbindungstest zeigt es sicher.")

_sperre = threading.Lock()
_speicher: tuple[float, list[dict]] | None = None


def _jetzt() -> float:
    return time.monotonic()


def vergessen() -> None:
    """Zwischenspeicher leeren (Tests)."""
    global _speicher
    with _sperre:
        _speicher = None


def _version(v: CliVorlage, pfad: str) -> str | None:
    """Erste Zeile von `<programm> --version`, höchstens 80 Zeichen; None, wenn es nicht antwortet."""
    try:
        aus, _, code = prozess.ausfuehren([pfad, "--version"], "", None, cli_programm.umgebung(v), VERSION_ZEITLIMIT_S,
                                          "", v.name)
    except (ModellFehler, Abgebrochen, OSError):
        return None
    zeilen = aus.strip().splitlines()
    return zeilen[0].strip()[:80] if code == 0 and zeilen else None


def _vorhanden(v: CliVorlage, namen: tuple[str, ...]) -> bool:
    ordner = cli_programm.home_ordner(v)
    try:
        return any((ordner / n).exists() for n in namen)
    except OSError:
        return False


def _eintrag(v: CliVorlage, system: str) -> dict:
    pfad = cli_programm.befehl(v)
    installiert = pfad is not None
    angemeldet = cli_programm.anmeldung(v, pfad) if installiert else "unbekannt"
    # Ohne Statusbefehl (Grok, Vibe) heißt „unbekannt“: die Anmeldedatei ist da, ob sie noch gilt, zeigt der Test.
    hinweis = HINWEIS_UNBEKANNT if installiert and angemeldet == "unbekannt" else None
    return {
        "vorlage": v.kennung,
        "name": v.name,
        "installiert": installiert,
        "version": _version(v, pfad) if installiert else None,
        "angemeldet": angemeldet,
        "anmeldung_hinweis": hinweis,
        "problem": v.sperrhinweis if v.sperrdateien and _vorhanden(v, v.sperrdateien) else None,
        "warnung": v.warnhinweis if v.warndateien and _vorhanden(v, v.warndateien) else None,
        "befehle": {"installieren": v.installieren.get(system), "anmelden": v.anmelden,
                    "installieren_hinweis": v.installieren_hinweis},
        "agb": {"einstufung": v.agb[0], "link": v.agb[1], "hinweis": v.agb[2]},
        "alter": {"text": v.alter[0], "link": v.alter[1]},
        "training": {"text": v.training[0], "link": v.training[1]},
        "hinweise": dict(v.hinweise),
    }


def programme(neu: bool = False) -> list[dict]:
    """Die drei Abo-Programme in fester Reihenfolge (codex, grok, vibe) mit Zustand, Befehlen und Hinweisen."""
    global _speicher
    with _sperre:
        if not neu and _speicher is not None and _jetzt() - _speicher[0] < GUELTIG_S:
            return _speicher[1]
        system = cli_profile.aktuelles_system()
        liste = [_eintrag(v, system) for v in VORLAGEN.values()]
        _speicher = (_jetzt(), liste)
        return liste
