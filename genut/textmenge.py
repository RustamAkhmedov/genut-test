"""Wie viel Text eine Anfrage an die KI enthält (Feature 021). genUt warnt, wenn es für eine Lernseite zu viel wird, und empfiehlt,
kapitelweise vorzugehen. Es blockiert nichts und teilt nichts selbst auf.

Die Grenze steht als `text_grenze` am Adapter der KI, begründet in specs/021-lange-pdfs/spec.md.
"""
from __future__ import annotations

from .modelle.base import TEXT_GRENZE as STANDARD
from .modelle.base import ModellFehler, waehlen
from .projekt import Projekt
from .schema import FotoEintrag

SCAN_GESCHAETZT = 2000    # Zeichen eines Fotos, das noch nicht abgeschrieben ist


def grenze(ki: str) -> int:
    try:
        return getattr(waehlen(ki), "text_grenze", STANDARD)
    except (ModellFehler, ValueError):      # Profil fehlt: Das meldet der Start des Auftrags
        return STANDARD


def _zeichen(p: Projekt, eintraege: list[FotoEintrag]) -> int:
    from .pipeline import Pipeline
    return len(Pipeline(p)._transkripte(eintraege)[0])


def wartet(p: Projekt, eintraege: list[FotoEintrag]) -> int:
    """Text, der noch nicht in der Lernseite ist und mit der nächsten Anfrage mitginge."""
    return (_zeichen(p, [f for f in eintraege if f.status in ("transkribiert", "kontrolliert")]) +
            SCAN_GESCHAETZT * sum(f.status == "hochgeladen" for f in eintraege))


def auftrag(p: Projekt, art: str, neu: bool = False) -> int:
    """Dieselbe Auswahl wie `Pipeline.generieren` und `Pipeline.ergaenzen`; andere Aufträge schicken keine Transkripte."""
    if art not in ("generieren", "ergaenzen"):
        return 0
    status = {"kontrolliert"} | ({"verarbeitet"} if neu or art == "ergaenzen" else set())
    return _zeichen(p, [f for f in p.meta().fotos if f.status in status])
