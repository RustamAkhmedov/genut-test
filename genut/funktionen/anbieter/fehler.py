"""Fehler der Modul-Logik mit HTTP-Status; die Routen machen daraus `{"detail": meldung}`."""
from __future__ import annotations


class Fehler(Exception):
    def __init__(self, status: int, meldung: str):
        super().__init__(meldung)
        self.status = status
        self.meldung = meldung
