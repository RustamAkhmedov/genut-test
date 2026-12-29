"""Modul Arbeitsblatt (Feature 017, US8): aus Aufgaben und Quizfragen eines Projekts Blatt A und B (oder nur eines) mit Lösungen zum Drucken.
Ohne KI. Entfernbar: Ordner löschen genügt (Constitution V).

`logik.py` mischt, `stand.py` liest und schreibt `<projekt>/arbeitsblatt.json`, `druck.py` baut die Druckseite aus
`oberflaeche/`, `routen.py` antwortet.
"""
from __future__ import annotations

NAME = "arbeitsblatt"


def aktiv(cfg: dict) -> bool:
    return bool(cfg.get("funktionen", {}).get(NAME, True))


def einhaengen(app) -> None:
    from .routen import router

    app.include_router(router)
