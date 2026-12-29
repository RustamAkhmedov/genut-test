"""Routen /api/aktualisierung (Feature 015)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...schutz import schreibschutz
from ...sprache import roh
from . import pruefen

router = APIRouter(prefix="/api/aktualisierung")


class Spaeter(BaseModel):
    version: str


@router.get("")
def lesen():
    return pruefen.stand()


@router.post("/spaeter", dependencies=[Depends(schreibschutz)])
def spaeter(daten: Spaeter):
    try:
        pruefen.spaeter(daten.version)
    except ValueError as e:
        raise HTTPException(422, roh(e)) from e
    return {"ok": True}
