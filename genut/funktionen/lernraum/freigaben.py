"""Lernseiten und Dateien freigeben: immer eine Kopie zum Zeitpunkt der Freigabe (specs/016-lernraum/data-model.md).

Die Kopien liegen unter `.werkzeuge/lernraum/freigaben/<id>/` und verschwinden mit dem Raum. Jeder neue Stand bekommt
eigene Dateinamen: Wer gerade lädt, bekommt den alten fertig, eine halbe Seite erscheint nie.
"""
from __future__ import annotations

import gzip
import secrets
import shutil
from pathlib import Path

from ...funktionen import dienst
from ...hochladen import basisname
from ...pipeline import seite_auffrischen
from ...projekt import Projekt
from . import programm
from .zustand import Abgelehnt, Freigabe, Raum

MAX_DATEI = 25 * 1024 * 1024
MAX_DATEINAME = 120
ENDUNGEN = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx", ".pptx", ".xlsx", ".odt", ".txt")


def ordner() -> Path:
    return programm.ordner() / "freigaben"


def leeren() -> None:
    # Unter Windows lässt sich eine Datei, die gerade jemand lädt, nicht löschen: dann räumt der nächste Start auf
    shutil.rmtree(ordner(), ignore_errors=True)


def _schreiben(pfad: Path, daten: bytes, packen: bool = False) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(daten)
    if packen:
        pfad.with_name(pfad.name + ".gz").write_bytes(gzip.compress(daten, 6))


def _entfernen(*pfade: Path | None) -> None:
    for p in pfade:
        for datei in (p, p.with_name(p.name + ".gz")) if p else ():
            try:
                datei.unlink(missing_ok=True)
            except OSError:
                pass


def _eintragen(raum: Raum, f: Freigabe) -> Freigabe:
    try:
        alt = raum.freigeben(f)
    except Abgelehnt:
        _entfernen(f.ansicht, f.laden)
        raise
    if alt is not None:
        _entfernen(alt.ansicht, alt.laden)
    return f


def _laeuft_vorgang(slug: str) -> bool:
    from ... import server   # erst bei Gebrauch: server.py hängt dieses Modul beim Import ein

    return bool(server.JOBS.laufend(slug))


def projekt(raum: Raum, slug: str) -> Freigabe:
    """Lernseite freigeben oder auf den heutigen Stand bringen. `FileNotFoundError`, wenn es das Projekt nicht gibt."""
    p = Projekt.laden(slug)
    if not p.ausgabe.exists():
        raise Abgelehnt("keine_seite")
    if _laeuft_vorgang(slug):
        raise Abgelehnt("vorgang_laeuft")
    seite_auffrischen(p)   # alte Seiten könnten den Lernfortschritt nicht an den Raum melden (R5)
    seite = p.ausgabe.read_bytes()
    export = dienst("austausch.export")
    laden = export(p).encode("utf-8") if export else seite
    if _laeuft_vorgang(slug):   # eben begonnen: Die gelesene Seite könnte halb sein
        raise Abgelehnt("vorgang_laeuft")
    fid, stand = raum.freigabe_id(slug), secrets.token_hex(4)
    ansicht_pfad, laden_pfad = ordner() / fid / f"{stand}-seite.html", ordner() / fid / f"{stand}-laden.html"
    _schreiben(ansicht_pfad, seite, packen=True)
    _schreiben(laden_pfad, laden, packen=True)
    return _eintragen(raum, Freigabe(fid, "lernseite", p.meta().name, len(laden), laden_pfad, p.dateiname, ansicht_pfad, slug))


def dateiname_pruefen(roh: str) -> str:
    """Name ohne Pfad und Steuerzeichen, höchstens 120 Zeichen, mit erlaubter Endung."""
    name = basisname(roh)
    stamm, endung = Path(name).stem.strip(), Path(name).suffix
    if endung.lower() not in ENDUNGEN or not stamm:
        raise Abgelehnt("endung")
    return stamm[:MAX_DATEINAME - len(endung)] + endung


def datei(raum: Raum, roher_name: str, daten: bytes) -> Freigabe:
    name = dateiname_pruefen(roher_name)
    if not daten:
        raise Abgelehnt("leer")
    if raum.dateien_voll():
        raise Abgelehnt("dateien_voll")
    fid = secrets.token_hex(8)
    pfad = ordner() / fid / "datei"
    _schreiben(pfad, daten)
    return _eintragen(raum, Freigabe(fid, "datei", name, len(daten), pfad, name))


def zuruecknehmen(raum: Raum, fid: str) -> bool:
    f = raum.zuruecknehmen(fid)
    if f is None:
        return False
    _entfernen(f.ansicht, f.laden)
    return True
