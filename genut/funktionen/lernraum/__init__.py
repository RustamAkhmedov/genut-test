"""Modul Lernraum (Feature 016): Unterricht vom Laptop der Lehrperson. Entfernbar: Ordner löschen genügt (Constitution 4.0.0).

Von außen erreichbar ist nur `raum_app` auf einem eigenen Port, nie der genUt-Server (specs/016-lernraum/research.md R3).
`routen.py` ist die Seite der Lehrperson, `betrieb.py` hält den einen laufenden Raum.
"""
from __future__ import annotations

NAME = "lernraum"


def aktiv(cfg: dict) -> bool:
    return bool(cfg.get("funktionen", {}).get(NAME, True))


def einhaengen(app) -> None:
    from ... import hinweise
    from .routen import HINWEIS, HINWEIS_EIGEN, router

    app.include_router(router)
    hinweise.eintragen(HINWEIS, modul=NAME)
    hinweise.eintragen(HINWEIS_EIGEN, modul=NAME)


def beenden() -> None:
    """genUt fährt herunter: den Raum schließen, damit kein Zugang von außen offen bleibt."""
    from . import betrieb

    betrieb.BETRIEB.herunterfahren()
