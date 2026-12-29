"""CLI-Profile: Abo-Programme (Codex, Grok Build, Mistral Vibe) als eingerichtete KI (009-Nachtrag CLI, data-model „CLI-Profil“).

Ein CLI-Profil steht in `config.toml` als Tabelle `[cli.<kennung>]` (`name`, `vorlage`, `modell`, `getestet`), nie mit
Geheimnissen: die Anmeldung liegt beim Programm, genut fasst sie nicht an. Die KI-Kennung in Projekten ist
`cli:<kennung>`. Gemeinsamer Code für alle Versionen wie `api_profile`: `waehlen` und die Fehlertexte brauchen ihn auch
dort, wo das Einrichten (Modul `anbieter`) fehlt, und ohne `[cli.*]` ändert er nichts.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from .. import config
from . import prozess
from .base import ModellFehler
from .cli_vorlagen import VORLAGEN, CliVorlage
from ..sprache import tx

MUSTER = re.compile(r"cli:([a-z0-9-]{1,32})")
KENNUNG = re.compile(r"[a-z0-9-]{1,32}")
# Das Modell landet als eigenes Argument in der Befehlszeile (nie über eine Shell): keine Leer- und Steuerzeichen
_MODELL = re.compile(r"[^\s\x00-\x1f\x7f]{0,200}")


def modell_gueltig(modell: object) -> bool:
    """Das Modell eines CLI-Profils: leer (= Standard des Programms) oder 1–200 Zeichen ohne Leer- und Steuerzeichen."""
    return isinstance(modell, str) and _MODELL.fullmatch(modell) is not None


@dataclass(frozen=True)
class CliProfil:
    kennung: str
    name: str
    vorlage: str
    modell: str = ""
    getestet: str | None = None


def kennung_von(ki: str | None) -> str | None:
    """`cli:<kennung>` → `<kennung>`; alles andere → None."""
    m = MUSTER.fullmatch(ki or "")
    return m.group(1) if m else None


def aktuelles_system() -> str:
    """`linux`, `macos` oder `windows` (die Schlüssel von `CliVorlage.installieren`)."""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _profil(kennung: str, werte: object) -> CliProfil | None:
    if not KENNUNG.fullmatch(kennung) or not isinstance(werte, dict):
        return None
    vorlage, name, modell, getestet = werte.get("vorlage"), werte.get("name"), werte.get("modell", ""), werte.get("getestet")
    if not isinstance(vorlage, str) or vorlage not in VORLAGEN:
        return None
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        return None
    if not modell_gueltig(modell.strip() if isinstance(modell, str) else modell):
        return None
    return CliProfil(kennung=kennung, name=name.strip(), vorlage=vorlage, modell=modell.strip(),
                     getestet=getestet if isinstance(getestet, str) else None)


def alle() -> list[CliProfil]:
    """Alle gültigen CLI-Profile aus `[cli.*]`; ungültige Einträge (Kennung, Vorlage, Name, Modell) werden übersprungen."""
    tabelle = config.laden().get("cli") or {}
    if not isinstance(tabelle, dict):
        return []
    return [p for k, w in tabelle.items() if (p := _profil(k, w)) is not None]


def holen(ki_oder_kennung: str) -> CliProfil | None:
    kennung = kennung_von(ki_oder_kennung) or ki_oder_kennung
    return next((p for p in alle() if p.kennung == kennung), None)


def vorlage_von(profil: CliProfil) -> CliVorlage:
    return VORLAGEN[profil.vorlage]


def programm_pfad(vorlage: CliVorlage) -> str | None:
    """Der Befehl bzw. volle Pfad des Programms (Suchpfad, dann die bekannten Orte der Vorlage), sonst None."""
    return prozess.befehl_finden(vorlage.befehl, vorlage.orte)


def bereit(ki: str) -> bool:
    """Gibt es das CLI-Profil, und wird sein Programm gefunden? (Die Anmeldung prüft der Adapter vor dem ersten Aufruf.)"""
    profil = holen(ki)
    return profil is not None and programm_pfad(vorlage_von(profil)) is not None


def anzeige(ki: str) -> str:
    """Name des CLI-Profils; ist es weg, die KI-Kennung selbst."""
    profil = holen(ki)
    return profil.name if profil else ki


def adapter(ki: str):
    """Adapter zu `cli:<kennung>`; `ModellFehler(art="profil_fehlt")`, wenn es das CLI-Profil nicht gibt."""
    from .cli_programm import CliProgramm

    profil = holen(ki)
    if profil is None:
        raise ModellFehler(tx("Das Profil dieses Projekts gibt es nicht mehr."), art="profil_fehlt")
    return CliProgramm(f"cli:{profil.kennung}", profil.name, vorlage_von(profil), profil.modell)
