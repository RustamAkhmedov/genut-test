"""Importierte Datei prüfen, nur im Speicher, ohne Plattenzugriff (research.md R4–R7).

Die Datei kommt von fremden Leuten (Prinzip VI): Jeder Fehler endet als `Abgelehnt` mit deutscher Meldung,
fremde Texte erscheinen darin nur gekürzt.
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import math
import re
import unicodedata
import warnings
from dataclasses import dataclass
from html.parser import HTMLParser

from PIL import Image
from pydantic import ValidationError

from ...schema import Dokument, FormelBlock, GraphBlock, SqlBlock
from .schema import FORMAT, Paket, bild_bloecke
from ...sprache import roh, tx

KENNUNG = "genutQuelle"
MAX_BILDER = 500
MAX_BILD_BYTES = 5 * 1024 * 1024
MAX_PIXEL = 25_000_000
MAX_PIXEL_GESAMT = 400_000_000   # jedes Bild wird dekodiert und neu gespeichert, das sind rund 40 s
MAX_ELEMENTE = 5000              # Blöcke, Aufgaben, Fragen und Karten; ehrliche Projekte haben ein paar Hundert
MAX_MARKE = 2000                 # Zeichen in einem `<script …>`
MAX_TIEFE = 64        # ehrliche Pakete sind etwa 12 Ebenen tief
MAX_ZAHL = 100        # Zeichen je Zahl im JSON (ehrlich: höchstens etwa 40)
MAX_MELDUNG = 200
MAX_STUECK = 60       # Zeichen je fremdem Textstück in Meldungen

KEINE_DATEN = (tx("Diese Datei enthält keine Projektdaten. Bitte den Absender, sie mit dem Haken "
                  "„Zum Importieren für Freunde“ neu herunterzuladen."))
NEUER = tx("Diese Datei stammt aus einer neueren genUt-Version. Bitte genUt aktualisieren.")
KEIN_HTML = tx("Die Datei ist keine genUt-Lernseite (keine lesbare HTML-Datei).")
MEHRERE = tx("Die Datei enthält mehrere Datenblöcke und wird nicht importiert.")
UNGUELTIG = tx("Die Datei enthält keine gültigen Projektdaten: {stelle}: {grund}")
ZU_VIELE = tx("Die Datei enthält zu viele Bilder (höchstens {max}).", max=MAX_BILDER)

DATA_URI = re.compile(r"data:image/(webp|png|jpeg);base64,")
BASE64 = re.compile(r"[A-Za-z0-9+/]+=*")
FORMATE = {"webp": "WEBP", "png": "PNG", "jpeg": "JPEG"}

# Pydantic-Fehlerarten → deutscher Grund (Pydantic-Meldungen können fremde Werte enthalten)
GRUENDE = {
    "missing": tx("fehlt"), "extra_forbidden": tx("unbekanntes Feld"), "literal_error": tx("unbekannter Wert"),
    "fach_schluessel": tx("ungültiger Schlüssel"),
    "union_tag_invalid": tx("unbekannter Typ"), "union_tag_not_found": tx("Typangabe fehlt"),
    "string_type": tx("kein Text"), "int_type": tx("keine ganze Zahl"), "int_parsing": tx("keine ganze Zahl"),
    "int_from_float": tx("keine ganze Zahl"), "float_type": tx("keine Zahl"), "float_parsing": tx("keine Zahl"),
    "finite_number": tx("keine endliche Zahl"), "bool_type": tx("kein Wahrheitswert"), "bool_parsing": tx("kein Wahrheitswert"),
    "list_type": tx("keine Liste"), "dict_type": tx("kein Objekt"), "model_type": tx("kein Objekt"),
    "model_attributes_type": tx("kein Objekt"), "greater_than_equal": tx("Wert zu klein"), "less_than_equal": tx("Wert zu groß"),
}


class Abgelehnt(Exception):
    """Die Datei wird nicht importiert; `meldung` ist für die Oberfläche (400)."""

    def __init__(self, meldung: str):
        super().__init__(meldung)
        self.meldung = meldung


@dataclass
class Geprueft:
    paket: Paket
    bilder: list[tuple[str, str, bytes]]  # (Block-Kennung, Dateiname, neu kodierte Bytes)
    doc: Dokument                         # mit neuen Bildnamen, ohne Prüfstatus


# ---------------------------------------------------------------- Meldungen

def _kurz(text) -> str:
    """Fremder Text für Meldungen: höchstens 60 Zeichen, ohne Steuer-, Format- und Ersatzzeichen."""
    s = str(text)[:MAX_STUECK + 1]
    s = "".join("?" if unicodedata.category(c).startswith("C") else c for c in s)
    return s if len(s) <= MAX_STUECK else s[:MAX_STUECK - 1] + "…"


def _ungueltig(stelle: str, grund: str) -> Abgelehnt:
    text = tx(UNGUELTIG, stelle=stelle, grund=grund)
    return Abgelehnt(text if len(text) <= MAX_MELDUNG else text[:MAX_MELDUNG - 1] + "…")


def _stelle(pfad) -> str:
    return ".".join(_kurz(teil) for teil in pfad) or tx("Datenblock")


# ---------------------------------------------------------------- Block herauslösen

def _attribute(marke: str) -> dict[str, str | None]:
    werte: dict[str, str | None] = {}

    class Marke(HTMLParser):
        def handle_starttag(self, _tag, attrs):
            for k, v in attrs:
                werte.setdefault(k, v)  # wie im Browser zählt das erste Vorkommen

    Marke().feed(marke)
    return werte


_KOMMENTAR_ODER_SKRIPT = re.compile(r"<!--|<script(?=[\s/>])", re.I)
_SKRIPT_MARKE = re.compile(r"""<script(?:[^>"']|"[^"]*"|'[^']*')*>""", re.I)
_SKRIPT_ENDE = re.compile(r"</script(?=[\s/>])", re.I)


def _skripte(html: str):
    """Nur die Skripte, in einem Durchgang."""
    stelle = 0
    while m := _KOMMENTAR_ODER_SKRIPT.search(html, stelle):
        if m.group() == "<!--":
            ende = html.find("-->", m.end())
            if ende < 0:
                return
            stelle = ende + 3
            continue
        marke = _SKRIPT_MARKE.match(html[m.start():m.start() + MAX_MARKE])
        if marke is None:
            raise ValueError(KEIN_HTML)
        inhalt = m.start() + marke.end()
        zu = _SKRIPT_ENDE.search(html, inhalt)
        yield marke.group(), html[inhalt:zu.start() if zu else len(html)]
        if zu is None:
            return
        stelle = zu.end()


def block_finden(html: str) -> str:
    """Text des einen Datenblocks `genutQuelle`; sonst `Abgelehnt`."""
    if KENNUNG not in html:  # schneller Weg für Seiten ohne Projektdaten
        raise Abgelehnt(KEINE_DATEN)
    bloecke = []
    try:
        for marke, inhalt in _skripte(html):
            werte = _attribute(marke) if KENNUNG in marke else {}
            if werte.get("id") == KENNUNG:
                bloecke.append((werte.get("type"), inhalt))
    except Exception:  # keine lesbare Seite
        raise Abgelehnt(KEIN_HTML) from None
    if not bloecke:
        raise Abgelehnt(KEINE_DATEN)
    if len(bloecke) > 1:
        raise Abgelehnt(MEHRERE)
    typ, inhalt = bloecke[0]
    if (typ or "").strip().lower() != "application/json":
        raise _ungueltig(tx("Datenblock"), tx("type ist nicht application/json"))
    return inhalt


# ---------------------------------------------------------------- JSON

class _Zahl(ValueError):
    pass


def _ganzzahl(s: str) -> int:
    if len(s) > MAX_ZAHL:
        raise _Zahl(tx("Zahl mit zu vielen Ziffern"))
    return int(s)


def _kommazahl(s: str) -> float:
    if len(s) > MAX_ZAHL:
        raise _Zahl(tx("Zahl mit zu vielen Ziffern"))
    f = float(s)
    if not math.isfinite(f):
        raise _Zahl(tx("Zahl zu groß"))
    return f


def _konstante(s: str):
    raise _Zahl(tx("{zahl} ist keine erlaubte Zahl", zahl=s))


def _json(text: str):
    try:
        return json.loads(text, parse_int=_ganzzahl, parse_float=_kommazahl, parse_constant=_konstante)
    except json.JSONDecodeError as e:
        raise _ungueltig(tx("JSON (Zeile {lineno}, Spalte {colno})", lineno=e.lineno, colno=e.colno), _kurz(e.msg)) from None
    except _Zahl as e:
        raise _ungueltig("JSON", roh(e)) from None
    except RecursionError:
        raise _ungueltig("JSON", tx("zu tief verschachtelt")) from None
    except ValueError as e:
        raise _ungueltig("JSON", _kurz(e)) from None


def _vorpruefen(obj) -> None:
    """Art und Formatversion vor dem Schema: Neuere Dateien sollen nicht als kaputt gelten (R5)."""
    if not isinstance(obj, dict):
        raise _ungueltig(tx("Datenblock"), tx("kein Objekt"))
    if obj.get("art") != "genut-projekt":
        raise _ungueltig("art", tx("kein genUt-Projekt"))
    f = obj.get("format")
    if type(f) is not int or f < 1:  # kein bool, keine Zeichenkette, keine Kommazahl
        raise _ungueltig("format", tx("fehlt oder ungültig"))
    if f > FORMAT:
        raise Abgelehnt(NEUER)


def _text_pruefen(s: str, pfad) -> None:
    # Einzelne Surrogate (aus \ud800 im JSON) ließen sich später nicht als UTF-8 speichern
    if not s.isascii():
        try:
            s.encode("utf-8")
        except UnicodeEncodeError:
            raise _ungueltig(_stelle(pfad), tx("ungültiges Zeichen")) from None


def _roh_pruefen(obj: dict) -> None:
    """Ohne Rekursion: Tiefe begrenzen, Texte prüfen und in `inhalt` jeden Schlüssel `pruefung` entfernen (R7)."""
    pfad: list = []
    stapel = [(iter(obj.items()), False)]
    while stapel:
        kinder, im_inhalt = stapel[-1]
        for k, v in kinder:
            if isinstance(k, str):
                _text_pruefen(k, pfad + [k])
            if isinstance(v, str):
                _text_pruefen(v, pfad + [k])
            elif isinstance(v, (dict, list)):
                if len(stapel) >= MAX_TIEFE:
                    raise _ungueltig(_stelle(pfad[:8] + ["…"]), tx("zu tief verschachtelt"))
                innen = im_inhalt or (len(stapel) == 1 and k == "inhalt")
                if isinstance(v, dict):
                    if innen:
                        v.pop("pruefung", None)
                    weiter = iter(v.items())
                else:
                    weiter = enumerate(v)
                pfad.append(k)
                stapel.append((weiter, innen))
                break
        else:
            stapel.pop()
            if pfad:
                pfad.pop()


def _schema(obj: dict) -> Paket:
    try:
        return Paket.model_validate(obj)
    except ValidationError as e:
        fehler = e.errors(include_url=False, include_input=False)[0]
        grund = GRUENDE.get(fehler["type"]) or _kurz(fehler["msg"])
        if fehler["type"] == "string_too_long":
            grund = tx("zu lang (höchstens {max} Zeichen)", max=fehler.get('ctx', {}).get('max_length'))
        raise _ungueltig(_stelle(fehler["loc"]), grund) from None
    except Exception:  # z. B. TypeError aus einem Validator bei einer Liste statt eines Textes
        raise _ungueltig(tx("Datenblock"), tx("falscher Aufbau")) from None


# ---------------------------------------------------------------- Bilder

def _neu_kodieren(im: Image.Image, art: str) -> bytes:
    """Nur die Pixel bleiben: keine Metadaten, keine angehängten Bytes (FR-020)."""
    alpha = im.has_transparency_data
    if art == "foto":
        bild = im.convert("RGBA" if alpha else "RGB")
    elif alpha:
        rgba = im.convert("RGBA")
        bild = Image.new("RGB", im.size, (255, 255, 255))
        bild.paste(rgba, mask=rgba.getchannel("A"))
    else:
        bild = im.convert("RGB")
    bild.info.clear()
    buf = io.BytesIO()
    if art == "foto":
        bild.save(buf, "WEBP", quality=85)
    else:
        bild.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def _bild(kennung: str, art: str, daten: str, pixel: list[int]) -> bytes:
    """Data-URI prüfen, vollständig dekodieren und neu kodieren (R6). `pixel` zählt über alle Bilder mit."""
    def fehler(grund: str) -> Abgelehnt:
        return Abgelehnt(tx("Bild zu {kennung} ist ungültig: {grund}", kennung=_kurz(kennung), grund=grund))

    m = DATA_URI.match(daten)
    if not m:
        raise fehler(tx("kein WebP, PNG oder JPEG"))
    koerper = daten[m.end():]
    if len(koerper) > (MAX_BILD_BYTES // 3 + 1) * 4:  # vor dem Dekodieren
        raise fehler(tx("größer als 5 MB"))
    if not BASE64.fullmatch(koerper):
        raise fehler(tx("ungültiges Base64"))
    try:
        roh = base64.b64decode(koerper, validate=True)
    except (binascii.Error, ValueError):
        raise fehler(tx("ungültiges Base64")) from None
    if len(roh) > MAX_BILD_BYTES:
        raise fehler(tx("größer als 5 MB"))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(roh), formats=list(FORMATE.values())) as im:
                if im.format != FORMATE[m.group(1)]:
                    raise fehler(tx("Format passt nicht zur Angabe"))
                breite, hoehe = im.size
                if breite * hoehe > MAX_PIXEL:  # vor load()
                    raise fehler(tx("mehr als 25 Megapixel"))
                if getattr(im, "n_frames", 1) != 1:
                    raise fehler(tx("animierte Bilder sind nicht erlaubt"))
                pixel[0] += breite * hoehe
                if pixel[0] > MAX_PIXEL_GESAMT:
                    raise Abgelehnt(tx("Die Bilder in der Datei sind zusammen zu groß."))
                im.load()
                return _neu_kodieren(im, art)
    except Abgelehnt:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise fehler(tx("mehr als 25 Megapixel")) from None
    except Exception:
        raise fehler(tx("lässt sich nicht lesen")) from None


# ---------------------------------------------------------------- Gesamtprüfung

def _server_felder_leeren(doc: Dokument) -> None:
    """Felder, die sonst nur der Server berechnet: `ausdruck_js` landet in der Seite in `new Function`,
    darf also nie aus einer fremden Datei kommen. Das lokale Prüfen berechnet beides neu."""
    bloecke = [b for t in doc.themen for b in t.bloecke]
    bloecke += [b for a in doc.aufgaben for s in a.schritte for b in s.bloecke]
    for b in bloecke:
        if isinstance(b, (FormelBlock, GraphBlock)) and b.graph is not None:
            for f in b.graph.funktionen:
                f.ausdruck_js = None
        if isinstance(b, SqlBlock):
            b.ergebnis = None


# Kennungen stehen später in Adressen (`…/elemente/<id>`), erlaubt ist darum nur dieser Zeichensatz. Selbst vergibt genUt `b-1a2b3c4d`.
ID_MUSTER = re.compile(r"[A-Za-z0-9_-]*")


def _kennungen_pruefen(doc: Dokument) -> None:
    elemente = [*doc.themen, *doc.aufgaben, *doc.karten, *doc.quiz]
    elemente += [b for t in doc.themen for b in t.bloecke]
    elemente += [b for a in doc.aufgaben for s in a.schritte for b in s.bloecke]
    for e in elemente:
        for kennung in (e.id, getattr(e, "thema_id", "")):
            if not ID_MUSTER.fullmatch(kennung):
                raise _ungueltig(tx("Kennung {kennung}", kennung=_kurz(kennung)), tx("nicht erlaubte Zeichen"))


def pruefen(roh: bytes) -> Geprueft:
    """Die hochgeladene Datei vollständig prüfen; Ergebnis nur im Speicher, sonst `Abgelehnt`."""
    try:
        html = roh.decode("utf-8")
    except UnicodeDecodeError:
        raise Abgelehnt(KEIN_HTML) from None
    obj = _json(block_finden(html))
    _vorpruefen(obj)
    _roh_pruefen(obj)
    paket = _schema(obj)

    doc = paket.inhalt
    _kennungen_pruefen(doc)
    if sum(len(t.bloecke) for t in doc.themen) + len(doc.themen) + len(doc.aufgaben) + len(doc.quiz) + len(doc.karten) > MAX_ELEMENTE:
        raise Abgelehnt(tx("Das Projekt in der Datei ist zu groß (höchstens {max} Blöcke, Aufgaben, Fragen und Karten).", max=MAX_ELEMENTE))
    bloecke = bild_bloecke(doc)
    if len(paket.bilder) > MAX_BILDER or len(bloecke) > MAX_BILDER:
        raise Abgelehnt(ZU_VIELE)
    gesehen: set[str] = set()
    for b in bloecke:
        if b.id in gesehen:
            raise _ungueltig(tx("Bild-Block {kennung}", kennung=_kurz(b.id)), tx("Kennung doppelt"))
        gesehen.add(b.id)
        if b.id not in paket.bilder:
            raise Abgelehnt(tx("Bild-Block {kennung} hat kein Bild in der Datei.", kennung=_kurz(b.id)))
    for k in paket.bilder:
        if k not in gesehen:
            raise Abgelehnt(tx("Bild {kennung} gehört zu keinem Bild-Block.", kennung=_kurz(k)))

    bilder: list[tuple[str, str, bytes]] = []
    pixel = [0]
    for nr, b in enumerate(bloecke, 1):
        bild = paket.bilder[b.id]
        if not bild.daten:
            name = f"fehlt-{nr:03d}.webp"
        else:
            name = f"import-{nr:03d}.webp" if bild.art == "foto" else f"import-{nr:03d}-b1.jpg"
            bilder.append((b.id, name, _bild(b.id, bild.art, bild.daten, pixel)))
        b.foto = name  # Name aus der Datei wird nie als Pfad benutzt
        b.bbox = [0.0, 0.0, 1.0, 1.0]
    _server_felder_leeren(doc)
    return Geprueft(paket=paket, bilder=bilder, doc=doc)
