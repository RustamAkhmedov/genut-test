"""Vorschläge für das lokale Modell mit Urteil zum Rechner (research.md R6)."""
from __future__ import annotations

import math
from collections.abc import Iterable

from .daten import Modell, Modellvorschlag, Rechnerprofil, modelle_laden
from ...sprache import tx

RESERVE_GB = 4  # was System und andere Programme vom Arbeits- bzw. gemeinsamen Speicher brauchen
PLATZ_PUFFER_GB = 2


def _gb(wert: float) -> str:
    """Zahl mit höchstens einer Nachkommastelle, deutsch mit Komma. Rundet ab, damit nie
    „braucht 10 GB, du hast 10 GB“ entsteht, obwohl knapp etwas fehlt."""
    return f"{math.floor(wert * 10 + 1e-6) / 10:g}".replace(".", ",")


def _urteil(profil: Rechnerprofil, modell: Modell) -> tuple[str, str]:
    bedarf = modell.bedarf_gb
    if profil.grafik == "apple":
        speicher, vorhanden, noetig = tx("gemeinsamen Speicher"), profil.grafik_gb, bedarf + RESERVE_GB
    else:
        speicher, vorhanden, noetig = tx("Grafikspeicher"), profil.grafik_gb, bedarf
    if profil.grafik != "keine" and vorhanden >= noetig:
        return "gut", tx("Läuft gut: braucht {noetig} GB {speicher}, du hast {vorhanden} GB.",
                         noetig=_gb(noetig), speicher=speicher, vorhanden=_gb(vorhanden))

    ram_noetig = bedarf + RESERVE_GB
    if profil.ram_gb >= ram_noetig:
        if profil.grafik == "keine":
            grund = tx("ohne passende Grafikkarte")
        else:
            grund = tx("braucht {noetig} GB {speicher}, du hast {vorhanden} GB",
                       noetig=_gb(noetig), speicher=speicher, vorhanden=_gb(vorhanden))
        return "langsam", (tx("Läuft langsam: {grund}; dein Arbeitsspeicher reicht ({ram} GB, nötig sind {noetig} GB).",
                              grund=grund, ram=_gb(profil.ram_gb), noetig=_gb(ram_noetig)))

    werte = {"noetig": _gb(ram_noetig), "ram": _gb(profil.ram_gb)}
    if profil.grafik in ("nvidia", "amd"):
        return "zu_gross", tx("Zu groß: braucht {noetig} GB Arbeitsspeicher, du hast {ram} GB (oder {grafik} GB Grafikspeicher, "
                              "du hast {vorhanden} GB).", **werte, grafik=_gb(noetig), vorhanden=_gb(vorhanden))
    return "zu_gross", tx("Zu groß: braucht {noetig} GB Arbeitsspeicher, du hast {ram} GB.", **werte)


def vorschlaege(profil: Rechnerprofil, vorhandene: Iterable[str] = ()) -> list[Modellvorschlag]:
    """Genau drei Vorschläge in der Reihenfolge aus `modelle.toml`, genau einer vorgewählt."""
    vorhandene = set(vorhandene)
    liste = []
    for modell in modelle_laden():
        urteil, begruendung = _urteil(profil, modell)
        liste.append(Modellvorschlag(
            **modell.model_dump(),
            urteil=urteil,
            begruendung=begruendung,
            platz_warnung=(profil.frei_gb is not None
                           and profil.frei_gb < modell.download_gb + PLATZ_PUFFER_GB),
            vorhanden=modell.name in vorhandene,
        ))
    # Die Liste ist nach Bedarf aufsteigend sortiert: das letzte „gut“ ist das größte.
    wahl = next((v for v in reversed(liste) if v.urteil == "gut"), liste[0])
    wahl.vorgewaehlt = True
    return liste


def keins_gut(liste: list[Modellvorschlag]) -> bool:
    """Wahr, wenn kein Vorschlag gut läuft; dann empfiehlt der Dialog Gemini."""
    return all(v.urteil != "gut" for v in liste)
