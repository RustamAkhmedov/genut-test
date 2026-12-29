"""Mischen für Gruppe A und B: rein und wiederholbar (data-model.md, FR-024).

Die Reihenfolge entsteht aus Prüfsummen statt aus `random`: Derselbe Startwert ergibt in jeder Python-Version dasselbe
Blatt, und eine weggelassene Aufgabe wirft die übrigen nicht durcheinander."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from itertools import count
from typing import Iterable, TypeVar

from ...render.renderer import quiz_brauchbar
from ...schema import Aufgabe, Dokument, Frage

HOECHSTENS = 30   # je Aufgaben und Fragen
GRUPPEN = ("A", "B")
T = TypeVar("T", str, int)


def _mischen(dinge: list[T], *salz) -> list[T]:
    return sorted(dinge, key=lambda d: hashlib.sha256("|".join(map(str, (*salz, d))).encode()).digest())


def reihenfolgen(dinge: Iterable[T], startwert: int, wofuer: str) -> dict[str, list[T]]:
    """Je Gruppe eine Reihenfolge. Ab zwei Einträgen ist B nie gleich A."""
    dinge = list(dict.fromkeys(dinge))
    a = _mischen(dinge, startwert, wofuer, "A")
    for versuch in count():
        b = _mischen(dinge, startwert, wofuer, "B", versuch)
        if b != a or len(dinge) < 2:
            return {"A": a, "B": b}


@dataclass(frozen=True)
class GemischteFrage:
    frage: Frage
    optionen: list[str]   # in der Reihenfolge des Blatts, bei wahr/falsch leer
    richtig: int | None   # Stelle der richtigen Antwort auf dem Blatt

    @property
    def buchstabe(self) -> str:
        return "" if self.richtig is None else chr(65 + self.richtig)


@dataclass(frozen=True)
class Blatt:
    gruppe: str
    aufgaben: list[Aufgabe]
    fragen: list[GemischteFrage]


def waehlbar(doc: Dokument) -> tuple[dict[str, Aufgabe], dict[str, Frage]]:
    return {a.id: a for a in doc.aufgaben}, {q.id: q for q in doc.quiz if quiz_brauchbar(q)}


def blaetter(doc: Dokument, aufgaben: list[str], fragen: list[str], startwert: int, gruppen: int = len(GRUPPEN)) -> list[Blatt]:
    """Blatt A und B, bei einer Gruppe nur A. IDs, die es nicht mehr gibt, fehlen einfach."""
    alle_a, alle_q = waehlbar(doc)
    ra = reihenfolgen([i for i in aufgaben if i in alle_a], startwert, "aufgaben")
    rq = reihenfolgen([i for i in fragen if i in alle_q], startwert, "fragen")

    def frage(q: Frage, gruppe: str) -> GemischteFrage:
        if q.art != "mc":
            return GemischteFrage(q, [], None)
        folge = reihenfolgen(range(len(q.optionen)), startwert, f"optionen {q.id}")[gruppe]
        return GemischteFrage(q, [q.optionen[i] for i in folge], folge.index(q.richtig))

    return [Blatt(g, [alle_a[i] for i in ra[g]], [frage(alle_q[i], g) for i in rq[g]]) for g in GRUPPEN[:gruppen]]
