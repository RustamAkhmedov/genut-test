"""Markierungen im Transkript (Feature 012).

Die KI kennzeichnet beim Abschreiben, was auf dem Papier hervorgehoben ist, mit `<mark>…</mark>`:
inline im Text oder als Block (eine Zeile nur `<mark>`, Inhalt, eine Zeile nur `</mark>`).
In Code-Zäunen, Inline-Code und TeX ist `<mark>` normaler Text und zählt nicht.

Zwilling in `ui/markierung.js`. Beide arbeiten dieselben Fälle aus `tests/fixtures/markierungen.json` ab.
"""
from __future__ import annotations

import re

from .textstellen import geschuetzt

_PLATZ = "\ue000"          # ersetzt geschützte Zeichen (Code, TeX); Zeilenumbrüche bleiben
_TAG = re.compile(r"</?mark>", re.I)
_BLOCK_AUF = re.compile(r"[ \t\r]*<mark>[ \t\r]*", re.I)
_BLOCK_ZU = re.compile(r"[ \t\r]*</mark>[ \t\r]*", re.I)


def _platzhalter(text: str) -> str:
    return re.sub(r"[^\r\n]", _PLATZ, text)


def _maske(md: str) -> str:
    """Wie `md`, aber Code-Zäune, Inline-Code und TeX bestehen nur aus Platzhalterzeichen (gleiche Länge)."""
    zeilen = md.split("\n")
    im_zaun = False
    for i, z in enumerate(zeilen):
        if z.strip().startswith("```"):
            im_zaun = not im_zaun
            zeilen[i] = _platzhalter(z)
        elif im_zaun:
            zeilen[i] = _platzhalter(z)
    text, teile, pos = "\n".join(zeilen), [], 0
    for von, bis in geschuetzt(text):
        teile += [text[pos:von], _platzhalter(text[von:bis])]
        pos = bis
    return "".join(teile) + text[pos:]


def _inline(zeile: str) -> list[str]:
    """Inhalt aller Paare `<mark>…</mark>` einer Zeile, vom ersten offenen Kennzeichen bis zum nächsten Ende."""
    aus, offen = [], None
    for m in _TAG.finditer(zeile):
        if m.group(0)[1] != "/":
            offen = m.end() if offen is None else offen
        elif offen is not None:
            aus.append(zeile[offen:m.start()])
            offen = None
    return aus


def anzahl(md: str) -> int:
    """Zahl der zählenden Markierungen: vollständige Paare mit nicht leerem Inhalt, nicht in Code oder TeX."""
    n = 0
    offen = None
    zeilen = _maske(md).split("\n")
    for i, z in enumerate(zeilen):
        if _BLOCK_AUF.fullmatch(z):
            if offen is None:
                offen = i
        elif _BLOCK_ZU.fullmatch(z):
            if offen is not None:
                if any(_TAG.sub("", x).strip() for x in zeilen[offen + 1:i]):
                    n += 1
                offen = None
        else:
            n += sum(1 for x in _inline(z) if _TAG.sub("", x).strip())
    return n


def ohne_kennzeichen(md: str) -> str:
    """Entfernt alle Kennzeichen außerhalb von Code und TeX: Zeilen, die nur aus Kennzeichen bestehen, ganz,
    sonst die Tags selbst. Unpaarige Tags werden auch entfernt. Wiederholen ändert nichts mehr."""
    ausgabe = []
    for z, m in zip(md.split("\n"), _maske(md).split("\n")):
        treffer = list(_TAG.finditer(m))
        if not treffer:
            ausgabe.append(z)
        elif _TAG.sub("", m).strip():
            teile, pos = [], 0
            for t in treffer:
                teile.append(z[pos:t.start()])
                pos = t.end()
            teile.append(z[pos:])
            ausgabe.append("".join(teile))
    return "\n".join(ausgabe)


def ohne_kennzeichen_zeile(text: str) -> str:
    """Für Überschriftstexte: Tags weg, Rand bereinigt."""
    treffer = list(_TAG.finditer(_maske(text)))
    teile, pos = [], 0
    for t in treffer:
        teile.append(text[pos:t.start()])
        pos = t.end()
    teile.append(text[pos:])
    return "".join(teile).strip()


def zustand(art: str, nur_markiert: bool, md: str, ausgeschlossen: list[str]) -> str:
    """Wirksamer Zustand eines Eintrags: `ganz`, `nur_markiert` oder `nichts` (siehe data-model.md)."""
    from .einlesen import abschnitte_filtern
    if art != "foto" or not nur_markiert or anzahl(md) == 0:
        return "ganz"
    if anzahl(abschnitte_filtern(md, ausgeschlossen)) == 0:
        return "nichts"
    return "nur_markiert"


__all__ = ["anzahl", "ohne_kennzeichen", "ohne_kennzeichen_zeile", "zustand"]
