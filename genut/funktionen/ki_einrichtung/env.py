"""Gemini-Schlüssel in `.env` speichern (für `ki gemini-pruefen` und die Route, research.md R10).
Geschrieben wird dieselbe Datei, die `genut.modelle.gemini.schluessel()` liest. Die Logik für `.env`-Zeilen steckt in
`genut/env_datei.py` (gemeinsam mit den API-Profilen)."""
from __future__ import annotations

from pathlib import Path

from ... import env_datei
from ...config import daten_ordner
from ...modelle import gemini as _gemini
from ...sprache import tx

MAX_LAENGE = 200


def env_pfad() -> Path:
    return daten_ordner(_gemini.WURZEL) / ".env"


def schluessel_gueltig(schluessel: str) -> bool:
    """Taugt der Text als Schlüssel (Form, nicht ob Google ihn annimmt)?"""
    return env_datei.gueltig(schluessel, MAX_LAENGE)


def schluessel_speichern(schluessel: str) -> None:
    """Trägt `GEMINI_API_KEY=…` in `.env` ein (atomar, Rechte 0600); vorhandene Zeilen dafür werden ersetzt,
    alle anderen bleiben bytegleich. ValueError bei unbrauchbarer Form (die Meldung nennt den Schlüssel nie).
    An die erste Schlüsselzeile: `gemini.schluessel()` nimmt die erste, auch `GOOGLE_API_KEY`."""
    if not schluessel_gueltig(schluessel):
        raise ValueError(tx("Schlüssel hat eine unzulässige Form"))
    env_datei.setzen("GEMINI_API_KEY", schluessel, env_pfad(), maximum=MAX_LAENGE, gleichrangig=("GOOGLE_API_KEY",))
