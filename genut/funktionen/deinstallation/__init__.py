"""Modul Deinstallation (Feature 011). Entfernbar: Ordner löschen genügt (Constitution 3.0.0).

Der Knopf „genut deinstallieren“ ist kein „Modul ein/aus“-Fall: `aktiv` ist immer `True` (research R11). Die
Schul-Version löscht das Modul (Nachtrag beim Nachziehen von 006). `sicherung.py` läuft auch eigenständig
(nur Standardbibliothek), die Deinstallationsskripte rufen sie direkt auf.
"""
from __future__ import annotations

NAME = "deinstallation"


def aktiv(cfg: dict) -> bool:
    return True


def einhaengen(app) -> None:
    from .routen import router

    app.include_router(router)
