"""HTTP-Routen des Projekt-Austauschs (Feature 007). Der Schalter wird von der
gemeinsamen Abhängigkeit aus `genut.funktionen` je Anfrage geprüft."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from ...hochladen import datei_lesen
from ...pipeline import seite_auffrischen
from ...projekt import Projekt
from ...schutz import schreibschutz
from .anlegen import alle_herkuenfte, importieren
from .einlesen import Abgelehnt, pruefen
from .paket import importierbar
from ... import sprache
from ...sprache import tx

MAX_DATEI = 30 * 1024 * 1024
ZU_GROSS = tx("Die Datei ist größer als 30 MB.")
KEINE_DATEI = tx("Keine Datei übergeben.")

router = APIRouter(prefix="/api/austausch")


# Bewusst ohne UploadFile-Parameter und ohne Depends, siehe genut/hochladen.py
@router.post("/import")
async def import_(request: Request):
    schreibschutz(request)
    roh, dateiname = await datei_lesen(request, MAX_DATEI, ZU_GROSS, KEINE_DATEI)
    try:
        geprueft = await run_in_threadpool(pruefen, roh)
        return await run_in_threadpool(importieren, geprueft, dateiname)
    except Abgelehnt as e:
        raise HTTPException(400, e.meldung) from None
    except RuntimeError as e:
        raise HTTPException(500, sprache.roh(e)) from None


@router.get("/herkunft")
def herkunft():
    return {"projekte": alle_herkuenfte()}


@router.get("/projekte/{slug}/download")
def download(slug: str):
    try:
        p = Projekt.laden(slug)
    except FileNotFoundError:
        raise HTTPException(404, tx("Projekt nicht gefunden"))
    if not p.ausgabe.exists():
        raise HTTPException(404, tx("Noch keine Seite gebaut"))
    seite_auffrischen(p)
    return Response(importierbar(p), media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{p.dateiname}"'})
