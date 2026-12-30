"""Routen /api/fenster/… (Feature 013, specs/013-app-fenster/contracts/api.md)."""
from __future__ import annotations

import os
import threading
import time

from fastapi import APIRouter, Depends, HTTPException

from ... import funktionen, hinweise, installation, zugang
from ...schutz import schreibschutz
from . import start
from ...sprache import tx

router = APIRouter(prefix="/api/fenster")
_SCHUTZ = [Depends(schreibschutz)]
DOWNLOAD = "https://www.google.com/chrome/"
LEISTE = hinweise.Hinweis("leiste:browser", 1, "2026-12", tx("Hinweis zum Browser"), ())   # Text steht in der Leiste

_exit = os._exit   # Tests


@router.get("/instanz")
def instanz(frage: str = ""):
    """Ohne Zugang erreichbar: Damit erkennt ein zweiter Start diese Installation, `beweis` zeigt ihm, dass hier kein anderes
    Programm antwortet (`zugang.py`). Kein Pfad, keine Version, keine Projekte."""
    if start.zustand.ende.is_set():
        raise HTTPException(503, tx("genUt wird gerade beendet"))
    return {"app": "genut", "kennung": start.kennung(), "modus": start.zustand.modus,
            **({"beweis": zugang.aktueller().beweis(frage)} if 0 < len(frage) <= 100 else {})}


@router.post("/puls", dependencies=_SCHUTZ)
def puls():
    start.zustand.puls()
    return {"ok": True}


@router.get("/zustand")
def zustand_lesen():
    z = start.zustand
    return {"modus": z.modus, "browser": z.browser.art if z.browser else None,
            "leiste": z.modus == "tab" and z.browser is None and not hinweise.bestaetigt(LEISTE.kennung),
            "download": DOWNLOAD}


def _serve_beenden() -> None:
    """Terminal-Start: dort wartet niemand auf `zustand.ende`."""
    from ... import server

    time.sleep(0.3)   # die Antwort ist dann beim Aufrufer
    server.JOBS.alle_abbrechen(start.ABBRUCHFRIST_S)
    funktionen.beenden_alle()   # `_exit` überspringt das Herunterfahren des Servers
    installation.pid_datei_loeschen()
    zugang.loeschen()
    _exit(0)


@router.post("/beenden", status_code=202, dependencies=_SCHUTZ)
def beenden():
    serve = start.zustand.modus == "serve"
    start.zustand.ende.set()   # sonst übernimmt `start.starten` das Abbrechen und Beenden
    if serve:
        threading.Thread(target=_serve_beenden, name="beenden", daemon=True).start()
    return {"ok": True}
