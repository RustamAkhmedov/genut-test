"""Stellen mit Anfang und Ende in fremdem Text finden (TeX, Inline-Code), in einem Durchgang.

Die Suche merkt sich, wo das nächste Ende steht oder dass keines
mehr kommt. Die Ergebnisse sind dieselben wie mit den Mustern (`tests/test_textstellen.py` vergleicht beides).

Zwilling für die Oberfläche: `texStellen` und `geschuetzt` in `ui/markierung.js`.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

TEX = (("\\(", "\\)"), ("\\[", "\\]"))   # im Text, abgesetzt
_LEERZEILE = re.compile(r"\n[ \t]*\n")
_CODE = re.compile(r"`+")


class Stelle(NamedTuple):
    von: int
    bis: int
    art: int        # Nummer des Paars
    inhalt: str


class Suche:
    """Nächstes Vorkommen ab einer Position. Die Positionen je Suchtext dürfen nur wachsen."""

    def __init__(self, text: str):
        self.text = text
        self._stand: dict[object, int] = {}

    def ab(self, was: str | re.Pattern, pos: int) -> int:
        """Position oder -1."""
        p = self._stand.get(was, 0)
        if p == -1 or (was in self._stand and p >= pos):
            return p
        if isinstance(was, str):
            p = self.text.find(was, pos)
        else:
            m = was.search(self.text, pos)
            p = m.start() if m else -1
        self._stand[was] = p
        return p


def klammern(text: str, paare: tuple[tuple[str, str], ...] = TEX) -> list[Stelle]:
    """Alle Stellen `auf … zu` mit mindestens einem Zeichen Inhalt, auch über Zeilen hinweg, von links nach rechts."""
    suche, aus, pos = Suche(text), [], 0
    while True:
        anfang = [(p, i) for i, (auf, _) in enumerate(paare) if (p := suche.ab(auf, pos)) >= 0]
        if not anfang:
            return aus
        von, art = min(anfang)
        auf, zu = paare[art]
        ende = suche.ab(zu, von + len(auf) + 1)
        if ende < 0:
            pos = von + 1
            continue
        aus.append(Stelle(von, ende + len(zu), art, text[von + len(auf):ende]))
        pos = ende + len(zu)


def ersetzen(text: str, stellen: list[Stelle], neu: Callable[[Stelle], str]) -> str:
    teile, pos = [], 0
    for s in stellen:
        teile += [text[pos:s.von], neu(s)]
        pos = s.bis
    return "".join(teile) + text[pos:]


def geschuetzt(text: str) -> list[tuple[int, int]]:
    """Bereiche, in denen Kennzeichen normaler Text sind: TeX in einer Zeile, abgesetztes TeX bis höchstens zur nächsten
    Leerzeile, Inline-Code mit einem oder zwei Backticks in einer Zeile."""
    suche, aus, pos = Suche(text), [], 0
    laeufe = [(m.start(), m.end() - m.start()) for m in _CODE.finditer(text)]
    naechster: list[int] = [-1] * len(laeufe)      # der nächste gleich lange Lauf
    letzter: dict[int, int] = {}
    for i in range(len(laeufe) - 1, -1, -1):
        naechster[i] = letzter.get(laeufe[i][1], -1)
        letzter[laeufe[i][1]] = i
    lauf = 0
    while True:
        while lauf < len(laeufe) and (laeufe[lauf][0] < pos or laeufe[lauf][1] > 2):
            lauf += 1
        anfang = [(p, was) for was in ("\\(", "\\[") if (p := suche.ab(was, pos)) >= 0]
        if lauf < len(laeufe):
            anfang.append((laeufe[lauf][0], "`"))
        if not anfang:
            return aus
        von, was = min(anfang)
        bis = -1
        if was == "\\(":
            ende, zeile = suche.ab("\\)", von + 2), suche.ab("\n", von + 2)
            if ende >= 0 and not 0 <= zeile < ende:
                bis = ende + 2
        elif was == "\\[":
            ende, leer = suche.ab("\\]", von + 2), suche.ab(_LEERZEILE, von + 2)
            if ende >= 0 and not 0 <= leer < ende:
                bis = ende + 2
        elif naechster[lauf] >= 0:
            start, laenge = laeufe[naechster[lauf]]
            zeile = suche.ab("\n", von + laenge)
            if not 0 <= zeile < start:
                bis = start + laenge
        if bis < 0:
            pos = von + 1
        else:
            aus.append((von, bis))
            pos = bis
