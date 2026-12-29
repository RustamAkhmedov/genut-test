"""Modul Aktualisierung (Feature 015, research R8). Entfernbar: Ordner löschen genügt; schule soll es nicht haben.

Fragt höchstens einmal am Tag bei GitHub, ob es eine neuere Version gibt, und zeigt dann eine Leiste mit dem Weg zur
Download-Seite. Installiert nie etwas selbst. Aus: `[aktualisierung] pruefen = false` bzw. Schalter in den Einstellungen.
"""
from __future__ import annotations

from ...sprache import tx

NAME = "aktualisierung"
DATENSCHUTZ = (tx("Einmal am Tag fragt genUt bei GitHub nach, ob es eine neue Version gibt. Dabei wird nichts über dich oder "
                  "deine Projekte gesendet. Abschalten kannst du das unter Einstellungen → Daten, Module und Info."))


def aktiv(cfg: dict) -> bool:
    return cfg.get("aktualisierung", {}).get("pruefen", True) is True


def einhaengen(app) -> None:
    from ... import hinweise
    from .routen import router

    app.include_router(router)
    hinweise.datenschutz_ergaenzen(DATENSCHUTZ, modul=NAME)
