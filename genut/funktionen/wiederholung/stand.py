"""Stand je Projekt in `<projekt>/wiederholung.json` und die Karten aus `inhalt.json`.

Der Stand liegt im Projektordner, geht also mit ihm in Sicherung und Papierkorb. In die Lernseite und die geteilte Datei
kommt er nie: Beide entstehen nur aus `inhalt.json` und `projekt.json`.
"""
from __future__ import annotations

import json
import logging
import threading

from pydantic import ValidationError

from ...projekt import Projekt, atomar_schreiben
from .logik import Stand

SPERRE = threading.RLock()   # Lesen, Ändern und Schreiben gehören zusammen
_log = logging.getLogger("genut.wiederholung")
_ids: dict[str, tuple[tuple, list[str]]] = {}   # Pfad von inhalt.json -> (Änderungsstand, IDs)


def _pfad(p: Projekt):
    return p.ordner / "wiederholung.json"


def lesen(p: Projekt) -> Stand:
    pfad = _pfad(p)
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
    atomar_schreiben(_pfad(p), stand.model_dump_json(indent=1, exclude_none=True))


def karten_ids(p: Projekt) -> list[str]:
    """IDs aller Karteikarten und Vokabeln in der Reihenfolge der Lernseite. Nur die IDs und gemerkt, solange sich
    `inhalt.json` nicht ändert: Die Startseite fragt bei jedem Öffnen danach."""
    try:
        s = p.inhalt_pfad.stat()
        stand, schluessel = (s.st_mtime_ns, s.st_size), str(p.inhalt_pfad)
        if (alt := _ids.get(schluessel)) and alt[0] == stand:
            return alt[1]
        doc = json.loads(p.inhalt_pfad.read_bytes())
        ids = [k["id"] for k in doc.get("karten", [])]
        ids += [f"v-{b['id']}" for th in doc.get("themen", []) for b in th.get("bloecke", []) if b.get("typ") == "vokabel"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):   # kein Inhalt oder kaputt: keine Karten
        return []
    _ids[schluessel] = (stand, ids)
    return ids


def alle() -> dict[str, tuple[list[str], Stand]]:
    """Alle Projekte mit Karten. Ein kaputtes hält die anderen nicht auf."""
    ergebnis = {}
    for p in Projekt.alle():
        if ids := karten_ids(p):
            try:
                ergebnis[p.slug] = (ids, lesen(p))
            except OSError as e:
                _log.warning("Stand von %s nicht lesbar: %s", p.slug, e.strerror)
    return ergebnis
