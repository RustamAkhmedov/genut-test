"""Modul Projekt-Austausch (Feature 007). Entfernbar: Ordner löschen genügt (Constitution 3.0.0)."""
from __future__ import annotations

NAME = "austausch"


def aktiv(cfg: dict) -> bool:
    return bool(cfg.get("funktionen", {}).get(NAME, True))


def einhaengen(app) -> None:
    from .. import dienst_anbieten
    from .anlegen import importieren
    from .einlesen import Abgelehnt, pruefen
    from .paket import importierbar
    from .routen import router

    def einlesen(roh: bytes, dateiname: str) -> dict:
        """`ValueError` mit deutscher Meldung, wenn die Datei keine gültige Lernseite ist."""
        try:
            geprueft = pruefen(roh)
        except Abgelehnt as e:
            raise ValueError(e.meldung) from None
        return importieren(geprueft, dateiname)

    app.include_router(router)
    # Für andere Module, ohne dass sie dieses importieren (Feature 016): Projekt → importierbares HTML und zurück
    dienst_anbieten("austausch.export", importierbar)
    dienst_anbieten("austausch.import", einlesen)
