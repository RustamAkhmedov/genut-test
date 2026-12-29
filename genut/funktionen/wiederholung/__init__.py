"""Modul „Heute fällig“ (Feature 017, US5): Karteikarten und Vokabeln aller Projekte in wachsenden Abständen.
Entfernbar: Ordner löschen genügt (Constitution V).

`logik.py` rechnet Termine (ohne Dateien), `stand.py` liest und schreibt `<projekt>/wiederholung.json`, `routen.py` antwortet.
"""
from __future__ import annotations

NAME = "wiederholung"


def aktiv(cfg: dict) -> bool:
    return bool(cfg.get("funktionen", {}).get(NAME, True))


def einhaengen(app) -> None:
    from .routen import router

    app.include_router(router)
