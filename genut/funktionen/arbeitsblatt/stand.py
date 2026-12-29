"""`<projekt>/arbeitsblatt.json`: Titel, Auswahl und Startwert. Reihenfolge und Antworten stehen nicht darin, sie entstehen
aus Startwert und Gruppe (`logik.py`)."""
from __future__ import annotations

import logging
import secrets
import threading
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from ...projekt import Projekt, atomar_schreiben
from .logik import GRUPPEN, HOECHSTENS

SPERRE = threading.RLock()
_log = logging.getLogger("genut.arbeitsblatt")


def neuer_startwert() -> int:
    return secrets.randbelow(999_999) + 1


class Stand(BaseModel):
    version: Literal[1] = 1
    titel: str = Field("", max_length=120)
    aufgaben: list[str] = Field([], max_length=HOECHSTENS)
    fragen: list[str] = Field([], max_length=HOECHSTENS)
    startwert: int = Field(default_factory=neuer_startwert)
    gruppen: int = Field(len(GRUPPEN), ge=1, le=len(GRUPPEN))
    loesungen: bool = True


def lesen(p: Projekt) -> Stand:
    pfad = p.ordner / "arbeitsblatt.json"
    with SPERRE:
        try:
            return Stand.model_validate_json(pfad.read_bytes())
        except FileNotFoundError:
            return Stand()
        except ValidationError:
            _log.warning("%s ist nicht lesbar und liegt jetzt als .kaputt daneben", pfad)
            pfad.replace(pfad.with_name(pfad.name + ".kaputt"))
            return Stand()


def schreiben(p: Projekt, stand: Stand) -> None:
    atomar_schreiben(p.ordner / "arbeitsblatt.json", stand.model_dump_json(indent=1))
