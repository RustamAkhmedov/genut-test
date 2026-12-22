"""Alte Projekt-Protokolle aufräumen (Feature 013, research R15). Gemeinsamer Code, gilt in allen Versionen.

Protokolle der KI-Aufrufe enthalten den vollen Text der Mitschriften und wachsen sonst für immer. Beim Start des
Servers löscht genut in jedem `<projekte>/<slug>/logs/` alle Dateien, die älter als 30 Tage sind, und sonst nichts.
"""
from __future__ import annotations

import logging
import os
import stat
import threading
import time
from pathlib import Path

from . import config

TAGE = 30
ABSCHALTEN = "GENUT_OHNE_AUFRAEUMEN"   # gesetzt: kein Aufräumen beim Start (alle Tests, siehe tests/conftest.py)

_log = logging.getLogger("genut.protokolle")


def aufraeumen(projekte: Path, tage: int = TAGE, jetzt: float | None = None) -> tuple[int, int]:
    """Löscht zu alte Protokolldateien; Rückgabe (Dateien, Projekte). Folgt keinen Symlinks, lässt Ordner stehen,
    meldet Fehler einzeln und macht weiter."""
    grenze = (time.time() if jetzt is None else jetzt) - tage * 86400
    try:
        ordner = sorted(p for p in Path(projekte).iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return 0, 0
    dateien = betroffen = 0
    for projekt in ordner:
        logs = projekt / "logs"
        if logs.is_symlink() or not logs.is_dir():
            continue
        geloescht = 0
        for wurzel, _, namen in os.walk(logs, followlinks=False, onerror=_melden):
            for name in namen:
                datei = Path(wurzel) / name
                try:
                    st = datei.lstat()
                    if stat.S_ISREG(st.st_mode) and st.st_mtime < grenze:
                        datei.unlink()
                        geloescht += 1
                except OSError as e:
                    _melden(e)
        dateien += geloescht
        betroffen += bool(geloescht)
    _log.info("Protokolle aufgeräumt: %d Dateien in %d Projekten", dateien, betroffen)
    return dateien, betroffen


def _melden(fehler: OSError) -> None:
    _log.warning("Protokoll nicht aufgeräumt: %s", fehler)


def beim_start() -> threading.Thread | None:
    """Räumt im Hintergrund auf: der Start des Servers wartet nie darauf und scheitert nie daran."""
    if os.environ.get(ABSCHALTEN):
        return None

    def arbeit() -> None:
        try:
            aufraeumen(config.projekte_ordner())
        except Exception:  # noqa: BLE001
            _log.warning("Aufräumen der Protokolle fehlgeschlagen", exc_info=True)

    faden = threading.Thread(target=arbeit, name="protokolle", daemon=True)
    faden.start()
    return faden
