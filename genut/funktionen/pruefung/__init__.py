"""Modul Mündliche Prüfung (Feature 005). Entfernbar: Ordner löschen genügt (Constitution 3.0.0)."""
from __future__ import annotations

from ...sprache import tx

NAME = "pruefung"


def aktiv(cfg: dict) -> bool:
    # "auto" gilt als an. Der KI-Zustand wird hier bewusst nicht abgefragt (specs/005b-ein-genut/research.md R3),
    # das tun die Routen bei jeder Anfrage.
    wert = cfg.get("funktionen", {}).get(NAME, False)
    return wert is True or wert == "auto"


def einhaengen(app) -> None:
    from ... import hinweise
    from .routen import router, verfuegbar_router

    hinweise.eintragen(hinweise.Hinweis(
        "mikrofon", 1, "2026-12", tx("Spracherkennung: wohin deine Stimme geht"),
        ((None, tx("Wenn du sprichst, schickt der Browser deine Stimme zur Erkennung an seinen Hersteller: Chrome an Google, "
                   "Edge an Microsoft. genUt selbst speichert keine Aufnahme.")),
         (None, tx("Du kannst deine Antwort auch einfach tippen.")))), modul=NAME)
    app.include_router(router)
    app.include_router(verfuegbar_router)
