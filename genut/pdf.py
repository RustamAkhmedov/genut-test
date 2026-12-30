"""PDFs lesen (Feature 021): Übersicht mit Kapiteln, Zeichen je Seite, einzelne Seiten. Ohne KI, mit pdfium.

pdfium verträgt keine zwei Aufrufe zugleich, die Routen laufen aber in mehreren Threads: Jeder Zugriff geht durch `_SPERRE`, und
zwar je Seite, damit ein langes Skript andere Anfragen nur kurz warten lässt. Seiten zählen ab 1 und meinen die Datei, nicht die
aufgedruckten Zahlen. Inhaltsverzeichnis und Titel sind fremde Daten: begrenzt, bereinigt und überall nur Text.
"""
from __future__ import annotations

import itertools
import math
import re
import threading
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable, Iterator, NamedTuple

from PIL import Image

from . import einlesen, sprache
from .bilder import MAX_SEITE
from .sprache import tx

MAX_SEITEN = 5000
MAX_KAPITEL = 2000        # Lesezeichen, die angesehen werden
MAX_EBENEN = 3
MAX_TITEL = 200
OBEN = 0.3                # beginnt ein Kapitel tiefer als dieser Anteil der Seite, steht darüber noch das vorige
SCAN, KAPUTT = -1, -2     # statt der Zeichenzahl
_SPERRE = threading.RLock()


class Seite(NamedTuple):
    nr: int
    zeichen: int                        # wie in `zeichen()`
    md: str                             # nur bei Seiten mit Text
    bild: Callable[[], Image.Image]     # nur bei Scans und nur, bis die nächste Seite dran ist


@contextmanager
def _offen(quelle: bytes | Path):
    import pypdfium2 as pdfium
    with _SPERRE:
        try:
            datei = pdfium.PdfDocument(quelle)
        except Exception as e:  # noqa: BLE001
            raise einlesen.EinleseFehler(tx("PDF nicht lesbar ({grund})", grund=sprache.roh(e))) from e
    try:
        yield datei
    finally:
        with _SPERRE:
            datei.close()


def _titel(marke) -> str:
    try:
        roh = marke.get_title()
    except (UnicodeDecodeError, ValueError):
        roh = ""
    sauber = "".join(" " if unicodedata.category(z).startswith("C") else z for z in roh[:MAX_TITEL * 4])
    return " ".join(sauber.split())[:MAX_TITEL] or "–"


def _marken(datei, seiten: int) -> tuple[list[dict], bool]:
    """Lesezeichen mit gültigem Ziel in der Reihenfolge der Datei; `mitten`: Das Kapitel beginnt nicht oben auf der Seite."""
    gelesen = list(itertools.islice(datei.get_toc(max_depth=MAX_EBENEN), MAX_KAPITEL + 1))
    out = []
    for m in gelesen[:MAX_KAPITEL]:
        try:
            ziel = m.get_dest()
            i = ziel.get_index() if ziel else None
            if i is None or not 0 <= i < seiten:
                continue
            _, werte = ziel.get_view()
            hoehe = datei.get_page_size(i)[1]
            mitten = len(werte) == 3 and 0 < werte[1] < hoehe * (1 - OBEN)
        except Exception:  # noqa: BLE001 – ein kaputtes Lesezeichen kostet nur sich selbst
            continue
        out.append({"ebene": m.level, "titel": _titel(m), "von": i + 1, "mitten": mitten})
    return out, len(gelesen) > MAX_KAPITEL


def uebersicht(quelle: bytes | Path) -> tuple[int, list[dict], bool]:
    """(Seitenzahl, Kapitel mit `ebene`, `titel`, `von`, `bis`, Verzeichnis gekürzt?), ohne eine Seite zu lesen."""
    with _SPERRE, _offen(quelle) as datei:
        seiten = len(datei)
        if seiten > MAX_SEITEN:
            raise einlesen.EinleseFehler(tx("Die PDF hat {anzahl} Seiten, höchstens {max} gehen. Teile sie auf.", anzahl=seiten, max=MAX_SEITEN))
        marken, gekuerzt = _marken(datei, seiten)
    naechste: list[dict | None] = [None] * MAX_EBENEN    # je Ebene: das nächste gleich hohe oder höhere Kapitel
    for m in reversed(marken):
        n = naechste[m["ebene"]]
        ende = seiten if n is None else n["von"] if n["mitten"] else n["von"] - 1
        m["bis"] = max(m["von"], ende)
        naechste[m["ebene"]:] = [m] * (MAX_EBENEN - m["ebene"])
    for m in marken:
        del m["mitten"]
    return seiten, marken, gekuerzt


def _scan_bild(seite) -> Image.Image:
    """Die Seitengröße steht in der Datei, ein Plakat hätte sonst Hunderte Megapixel."""
    with _SPERRE:
        flaeche = seite.render(scale=min(2, MAX_SEITE / max(1, *seite.get_size())))
        try:
            return flaeche.to_pil().convert("RGB")
        finally:
            flaeche.close()


def _text(seite) -> str:
    textseite = seite.get_textpage()
    try:
        return textseite.get_text_range()
    finally:
        textseite.close()


def _einordnen(seite, text: str, leere_als_scan: bool) -> int:
    """Zeichenzahl oder `SCAN`. Wenig Text heißt nur dann Scan, wenn sonst etwas zu sehen ist: Leere Seiten und
    Zwischentitel brauchen keine KI-Anfrage."""
    import pypdfium2.raw as pdfium_c
    n = len(text.strip())
    if n >= einlesen.SCAN_MIN_ZEICHEN:
        return n
    if leere_als_scan or any(o.type != pdfium_c.FPDF_PAGEOBJ_TEXT or not n for o in seite.get_objects()):
        return SCAN
    return n


def _markdown(seite, nr: int, text: str, sammler) -> str:
    import pypdfium2.raw as pdfium_c
    text = re.sub(r"(\w)-\r?\n(\w)", r"\1\2", text)          # Silbentrennung am Zeilenende
    teile = [f"## Seite {nr}\n\n{text.replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10)).strip()}"]
    for obj in seite.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        try:
            if len(sammler.bilder) >= einlesen.MAX_BILDER or math.prod(obj.get_px_size()) > einlesen.MAX_BILD_PIXEL:
                continue
            marke = sammler.add(obj.get_bitmap(render=True).to_pil().convert("RGB"))
        except Exception:  # noqa: BLE001
            marke = ""
        if marke:
            teile.append(marke.strip())
    return "\n\n".join(teile)


def lesen(quelle: bytes | Path, seiten: Iterable[int] | None = None, sammler=None, leere_als_scan: bool = False) -> Iterator[Seite]:
    """Liest Seite für Seite. Ohne `sammler` bleibt `md` leer (nur zählen). Scans rendert erst `bild()`, so liegt nie mehr als
    eine Seite im Speicher."""
    with _offen(quelle) as datei:
        for nr in range(1, len(datei) + 1) if seiten is None else seiten:
            seite, md = None, ""
            try:
                with _SPERRE:
                    try:
                        seite = datei[nr - 1]
                        text = _text(seite)
                        n = _einordnen(seite, text, leere_als_scan)
                        if n > 0 and sammler is not None:
                            md = _markdown(seite, nr, text, sammler)
                    except Exception:  # noqa: BLE001 – eine kaputte Seite kostet nicht das ganze Skript
                        n = KAPUTT
                yield Seite(nr, n, md, lambda s=seite: _scan_bild(s))
            finally:
                if seite is not None:
                    with _SPERRE:
                        seite.close()


def zeichen(quelle: bytes | Path) -> list[int]:
    """Je Seite die Zahl der Zeichen, `SCAN`, `KAPUTT` oder 0 für leer."""
    return [s.zeichen for s in lesen(quelle)]
