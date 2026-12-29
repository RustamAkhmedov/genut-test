"""Was der Status „ok“ bei einem Element wirklich belegt (specs/018-finetuning/research.md R1).

Der Prüfer setzt „ok“ auch, wenn nur ein Graph auswertbar ist oder eine Abfrage läuft. „✓ geprüft“ steht aber nur, wo
genUt die Aussage selbst nachgerechnet hat. Abgeleitet und nie gespeichert, damit alte Projekte stimmen und geteilte Dateien
in älteren Versionen lesbar bleiben. Liegt hier, weil `vorlagen_stand` diesen Ordner beobachtet und alte Seiten neu baut.
Dieselbe Regel für die Vorschau: `nachweis` in `ui/app.js`.
"""
from __future__ import annotations

from ..schema import Aufgabe, Dokument, Frage

_GERECHNET = ("reaktion", "buchungssatz", "struktur")


def nachweis(el) -> str:
    """"gerechnet", "graph", "sql" oder "" (nichts belegt)."""
    if el.pruefung is None or el.pruefung.status != "ok":
        return ""
    if isinstance(el, Aufgabe):
        return "gerechnet" if el.ergebnis.check is not None else ""
    if isinstance(el, Frage):
        return "gerechnet" if el.check is not None else ""
    typ = getattr(el, "typ", None)
    if typ in _GERECHNET:
        return "gerechnet"
    if typ in ("formel", "graph") and el.graph is not None:
        return "graph"
    return "sql" if typ == "sql" else ""


def belegt(doc: Dokument, ids) -> dict[str, int]:
    """Wie viele der Elemente welchen Nachweis tragen, für die Zusammenfassung nach dem Prüfen."""
    from ..pruefer import elemente

    zahl = {"gerechnet": 0, "graph": 0, "sql": 0}
    for i, el in elemente(doc).items():
        if i in ids and (n := nachweis(el)):
            zahl[n] += 1
    return zahl
