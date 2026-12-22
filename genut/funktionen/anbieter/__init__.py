"""Modul „anbieter“ (Feature 009): API-Profile einrichten – Vorlagen, Modellliste, Verbindungstest, Speichern.

Entfernbar: Ordner löschen genügt (Constitution V). Adapter, `api_profile.py` und die Vorlagen liegen im gemeinsamen Code
(`genut/modelle/`), weil `waehlen` und die Schul-Version sie brauchen.
"""
from __future__ import annotations

NAME = "anbieter"


def aktiv(cfg: dict) -> bool:
    return cfg["funktionen"].get(NAME, True) is not False


def einhaengen(app) -> None:
    from .routen import router

    app.include_router(router)
