"""Lauf: Abbruch und Rückmeldungen eines laufenden Vorgangs, für KI-Adapter (siehe 008 contracts/adapter.md)."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar

LEBENSZEICHEN_ABSTAND = 1.0


class Abgebrochen(Exception):
    """Der Vorgang wurde vom Nutzer abgebrochen."""


class Lauf:
    def __init__(
        self,
        bei_lebenszeichen: Callable[[str], None] | None = None,
        bei_hinweis: Callable[[str], None] | None = None,
        bei_verbrauch: Callable[[int | None, int | None], None] | None = None,
    ):
        self.abbruch = threading.Event()
        self._bei_lebenszeichen = bei_lebenszeichen
        self._bei_hinweis = bei_hinweis
        self._bei_verbrauch = bei_verbrauch
        self._letztes_zeichen: float | None = None
        self._sperre = threading.Lock()

    def pruefen(self) -> None:
        if self.abbruch.is_set():
            raise Abgebrochen()

    def warten(self, sekunden: float, text: str) -> None:
        self.hinweis(text)
        if self.abbruch.wait(sekunden):
            raise Abgebrochen()

    def lebenszeichen(self, text: str) -> None:
        if self._bei_lebenszeichen is None:
            return
        jetzt = time.monotonic()
        with self._sperre:
            if self._letztes_zeichen is not None and jetzt - self._letztes_zeichen < LEBENSZEICHEN_ABSTAND:
                return
            self._letztes_zeichen = jetzt
        self._bei_lebenszeichen(text)

    def hinweis(self, text: str) -> None:
        if self._bei_hinweis is not None:
            self._bei_hinweis(text)

    def verbrauch(self, eingabe: int | None, ausgabe: int | None) -> None:
        if self._bei_verbrauch is not None:
            self._bei_verbrauch(eingabe, ausgabe)


class _Still(Lauf):
    """Standard: nie abgebrochen, keine Rückmeldungen, warten schläft normal."""

    def warten(self, sekunden: float, text: str) -> None:
        time.sleep(sekunden)


STILL: Lauf = _Still()
_AKTUELL: ContextVar[Lauf] = ContextVar("genut_lauf", default=STILL)


def aktuell() -> Lauf:
    return _AKTUELL.get()


@contextmanager
def mit_lauf(lauf: Lauf):
    token = _AKTUELL.set(lauf)
    try:
        yield lauf
    finally:
        _AKTUELL.reset(token)
