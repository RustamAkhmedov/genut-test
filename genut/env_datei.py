"""Einträge in der `.env` im Projektordner lesen, setzen und entfernen (gemeinsam für Gemini und API-Profile).

Die Datei bleibt bytegleich bis auf die betroffene Zeile; geschrieben wird atomar mit Rechten 0600. Gelesen wird zuerst
die Umgebung, dann die Datei (wie bisher bei `gemini.schluessel()`).
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from . import config
from .sprache import tx

MAX_LAENGE = 300


def pfad() -> Path:
    return config.daten_ordner() / ".env"


def gueltig(wert: str, maximum: int = MAX_LAENGE) -> bool:
    """Taugt der Text als Wert (Form, nicht ob ein Anbieter ihn annimmt)? Sichtbare ASCII-Zeichen ohne " ' #."""
    return re.fullmatch(rf"""(?:(?!["'#])[!-~]){{1,{maximum}}}""", wert) is not None


def _zeile(name: str) -> re.Pattern[str]:
    return re.compile(rf"\s*(?:export\s+)?{re.escape(name)}\s*=")


def lesen(name: str, datei: Path | None = None) -> str | None:
    """Wert aus der Umgebung, sonst aus der ersten passenden Zeile der `.env` (sonst None)."""
    wert = os.environ.get(name)
    if wert and wert.strip():
        return wert.strip()
    datei = datei or pfad()
    if datei.exists():
        muster = re.compile(rf"""\s*(?:export\s+)?{re.escape(name)}\s*=\s*['"]?([^'"\s#]+)""")
        for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
            m = muster.match(zeile)
            if m:
                return m.group(1)
    return None


def _schreiben(datei: Path, zeilen: list[str]) -> None:
    datei.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=datei.parent, prefix=".env.")  # entsteht mit 0600
    try:
        with os.fdopen(fd, "wb") as f:
            f.write("".join(zeilen).encode("utf-8", "surrogateescape"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, datei)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _lesen_zeilen(datei: Path) -> tuple[list[str], str]:
    text = datei.read_bytes().decode("utf-8", "surrogateescape") if datei.exists() else ""
    text = text.removeprefix("﻿")  # mit BOM würde die erste Zeile nicht gelesen
    return re.findall(r"[^\n]*\n|[^\n]+$", text), ("\r\n" if "\r\n" in text else "\n")


def setzen(name: str, wert: str, datei: Path | None = None, *, maximum: int = MAX_LAENGE,
           gleichrangig: tuple[str, ...] = ()) -> None:
    """Trägt `NAME=wert` ein (atomar, 0600). Vorhandene Zeilen dieses Namens werden ersetzt, alle anderen bleiben
    bytegleich. `gleichrangig`: andere Namen, die ein Leser gleichwertig und vor/neben `name` liest (Gemini:
    `GOOGLE_API_KEY`); steht eine solche Zeile vor der ersten eigenen, kommt die neue davor. ValueError bei
    unbrauchbarer Form (die Meldung nennt den Wert nie)."""
    if not gueltig(wert, maximum):
        raise ValueError(tx("Der Wert hat eine unzulässige Form"))
    datei = (datei or pfad()).resolve()  # ein Symlink bleibt erhalten
    zeilen, ende = _lesen_zeilen(datei)
    namen = (name, *gleichrangig)
    treffer = {i: n for i, z in enumerate(zeilen) for n in namen if _zeile(n).match(z)}
    eigene = [i for i, n in treffer.items() if n == name]
    neu = f"{name}={wert}"
    if treffer:
        stelle = min(treffer)
        if stelle in eigene:
            alt = zeilen[stelle]
            zeilen[stelle] = neu + alt[len(alt.rstrip("\r\n")):]
        for i in reversed(eigene):
            if i != stelle:
                del zeilen[i]
        if stelle not in eigene:
            zeilen.insert(stelle, neu + ende)
    else:
        if zeilen and not zeilen[-1].endswith("\n"):
            zeilen[-1] += ende
        zeilen.append(neu + ende)
    _schreiben(datei, zeilen)


def entfernen(name: str, datei: Path | None = None) -> bool:
    """Entfernt alle Zeilen dieses Namens (atomar). True, wenn etwas entfernt wurde; ohne Treffer bleibt die Datei
    unberührt."""
    datei = (datei or pfad()).resolve()
    if not datei.exists():
        return False
    zeilen, _ = _lesen_zeilen(datei)
    muster = _zeile(name)
    rest = [z for z in zeilen if not muster.match(z)]
    if len(rest) == len(zeilen):
        return False
    _schreiben(datei, rest)
    return True
