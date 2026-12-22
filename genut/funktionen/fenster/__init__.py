"""Modul App-Fenster (Feature 013). Entfernbar: Ordner löschen genügt (Constitution 3.0.0), schule hat es nicht.

`python -m genut fenster` startet genut in einem eigenen Chrome-/Edge-Fenster und beendet es mit dem Fenster,
`python -m genut beenden` beendet die laufende Instanz. Kein „Modul ein/aus“-Fall: `aktiv` ist immer `True`.
"""
from __future__ import annotations

NAME = "fenster"


def aktiv(cfg: dict) -> bool:
    return True


def einhaengen(app) -> None:
    from ... import hinweise
    from .routen import LEISTE, router

    app.include_router(router)
    hinweise.eintragen(LEISTE, modul=NAME)


def _fenster(args) -> None:
    from . import start

    start.verlassen(start.starten())


def _beenden(args) -> None:
    from . import start

    start.verlassen(start.beenden())


def befehle(subparsers) -> None:
    subparsers.add_parser("fenster", help="genut als App-Fenster starten (endet mit dem Fenster)").set_defaults(
        fn=_fenster)
    subparsers.add_parser("beenden", help="laufendes genut dieser Installation beenden").set_defaults(fn=_beenden)
