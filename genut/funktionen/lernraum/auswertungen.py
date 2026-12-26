"""„Wo hakt die Klasse?“ auf der Platte: nur Summen, ohne Namen und Uhrzeit (specs/016-lernraum/data-model.md, FR-024).

Eine Datei je Unterricht, `<projekte>/.lernraum/<datum>-<kennung>.json`. Die Texte der Fragen stehen nicht darin, sie
kommen beim Ansehen aus dem Projekt.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...config import projekte_ordner
from ...projekt import atomar_schreiben
from .zustand import Raum

TAKT_S = 2   # höchstens so oft wird während des Unterrichts geschrieben
_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[0-9a-f]{8}\.json")
_log = logging.getLogger("genut.lernraum")


class _Frage(BaseModel):
    id: str
    thema_id: str = ""
    antworten: list[int] = Field(min_length=2, max_length=20)
    richtig: int = Field(ge=0)

    @model_validator(mode="after")
    def _passt(self):
        if self.richtig >= len(self.antworten) or min(self.antworten) < 0:
            raise ValueError("Zahlen")
        return self


class _Paket(BaseModel):
    projekt: str
    titel: str
    teilnehmer: int = Field(ge=0)
    fragen: list[_Frage]


class Auswertung(BaseModel):
    format: Literal[1]
    beendet: date
    pakete: list[_Paket]


def ordner() -> Path:
    return projekte_ordner() / ".lernraum"


class Ablage:
    """Schreibt die Summen eines laufenden Raums: `melden` nach jeder Antwort (gesammelt), `jetzt` am Ende."""

    def __init__(self, raum: Raum):
        self._raum, self._tag = raum, date.today().isoformat()
        self.pfad = ordner() / f"{self._tag}-{raum.kennung}.json"
        self._sperre = threading.Lock()
        self._wecker: threading.Timer | None = None

    def melden(self) -> None:
        with self._sperre:
            if self._wecker is None:
                self._wecker = threading.Timer(TAKT_S, self.jetzt)
                self._wecker.daemon = True
                self._wecker.start()

    def jetzt(self) -> None:
        with self._sperre:
            if self._wecker is not None:
                self._wecker.cancel()
                self._wecker = None
            pakete = self._raum.zum_speichern()
            if not pakete:
                return
            try:
                atomar_schreiben(self.pfad, json.dumps({"format": 1, "beendet": self._tag, "pakete": pakete},
                                                       ensure_ascii=False, indent=1))
            except OSError as e:   # der Unterricht geht weiter, die nächste Antwort versucht es wieder
                _log.warning("Die Auswertung ließ sich nicht speichern: %s", e.strerror)


# ---------------------------------------------------------------- Gespeicherte

def lesen(name: str) -> Auswertung | None:
    """`None`, wenn es sie nicht gibt oder die Datei nicht lesbar ist."""
    if not _NAME.fullmatch(name):
        return None
    try:
        return Auswertung.model_validate_json((ordner() / name).read_bytes())
    except (OSError, ValidationError):
        return None


def liste() -> list[dict]:
    """Neueste zuerst."""
    if not ordner().is_dir():
        return []
    namen = sorted((p.name for p in ordner().iterdir()), reverse=True)
    return [{"datei": n, "datum": a.beendet.isoformat(),
             "pakete": [{"titel": p.titel, "teilnehmer": p.teilnehmer, "fragen": len(p.fragen)} for p in a.pakete]}
            for n in namen if (a := lesen(n)) is not None]


def loeschen(name: str) -> bool:
    if not _NAME.fullmatch(name):
        return False
    try:
        (ordner() / name).unlink()
    except FileNotFoundError:
        return False
    return True
