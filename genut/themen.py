"""Umfang (Last) eines Themas, gemeinsam für Lernplaner (Feature 004) und Prüfung (Feature 005).

Ein Thema besteht aus Einheiten in fester Reihenfolge: jeder Block, jede Aufgabe, alle Quizfragen des
Themas als eine Einheit, alle Karten des Themas als eine Einheit (specs/004-lernplaner/research.md Punkt 1 und 2).
"""
from __future__ import annotations

from collections import Counter

from .schema import Dokument

GEWICHT_BLOCK = 1
GEWICHT_AUFGABE = 2
GEWICHT_QUIZ = 0.5
GEWICHT_KARTE = 0.25


def einheiten(doc: Dokument) -> dict[str, list[float]]:
    """Je Thema die Lasten seiner Einheiten in fester Reihenfolge: Blöcke, Aufgaben, Quiz gesamt, Karten gesamt. Ein Durchgang
    für alle Themen, sonst wächst die Rechenzeit mit Themen mal Karten.

    Ein Thema ohne jeden Inhalt ergibt eine leere Liste (der Lernplaner zählt es als eine Einheit der Last 1).
    """
    aufgaben, quiz, karten = (Counter(e.thema_id for e in liste) for liste in (doc.aufgaben, doc.quiz, doc.karten))
    lasten = {}
    for t in doc.themen:
        lasten[t.id] = [float(GEWICHT_BLOCK)] * len(t.bloecke) + [float(GEWICHT_AUFGABE)] * aufgaben[t.id]
        lasten[t.id] += [n * g for n, g in ((quiz[t.id], GEWICHT_QUIZ), (karten[t.id], GEWICHT_KARTE)) if n]
    return lasten


def last(lasten: list[float]) -> float:
    """Last = Blöcke × 1 + Aufgaben × 2 + Quizfragen × 0,5 + Karten × 0,25, mindestens 1."""
    return max(1.0, sum(lasten))
