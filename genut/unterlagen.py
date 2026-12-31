"""Gespeicherte PDFs eines Projekts (Feature 021): Auswahl nach Seiten, später „Weitere Seiten“.

`<projekt>/unterlagen/` enthält je PDF `<kennung>.pdf` und dazu `unterlagen.json`: Name, Seiten, Kapitel und welcher Eintrag
(`FotoEintrag.datei`) aus welchen Seiten kommt. Ein eigenes Register, weil ältere Versionen neue Felder in `projekt.json` ablehnen.
Die PDFs sind oft urheberrechtlich geschützt: Keine Route liefert sie aus, und kein Export liest diesen Ordner.
"""
from __future__ import annotations

import hashlib
import re
import threading
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel, Field

from . import einlesen, pdf
from .projekt import Projekt, atomar_schreiben, bytes_atomar
from .schema import FotoEintrag, ProjektMeta
from .sprache import t, tx

LANG_AB = 30              # Seiten: ab hier fragt genUt nach dem Hochladen, welche Seiten
REGISTER = "unterlagen.json"
_SPERREN: defaultdict[Path, threading.RLock] = defaultdict(threading.RLock)     # je Projekt ein Schreibender


class Kapitel(BaseModel):
    ebene: int = Field(ge=0, lt=pdf.MAX_EBENEN)
    titel: str
    von: int = Field(ge=1)
    bis: int = Field(ge=1)


class Unterlage(BaseModel):
    id: str = Field(pattern=r"^pdf-\d{3,6}$")
    name: str
    sha256: str
    seiten: int = Field(ge=0, le=pdf.MAX_SEITEN)
    kapitel: list[Kapitel] = []
    gekuerzt: bool = False
    zeichen: list[int] | None = None                 # je Seite, siehe `pdf.zeichen`
    eintraege: dict[str, list[int]] = {}             # Datei des Eintrags → Seiten


class Register(BaseModel):
    unterlagen: list[Unterlage] = []


# ---------------------------------------------------------------- „1–20, 45“ (gleiche Regeln in ui/seitenwahl.js)

_BEREICH = re.compile(r"([0-9]{1,9})(?:\s*[-–—]\s*([0-9]{1,9}))?")


def seiten_lesen(text: str, anzahl: int) -> list[int]:
    """Aufsteigend, ohne Doppelte. `ValueError` mit verständlichem Text bei allem, was die PDF nicht hat."""
    out: set[int] = set()
    for teil in re.split(r"[,;]", text):
        if not (teil := teil.strip()):
            continue
        m = _BEREICH.fullmatch(teil)
        if not m:
            raise ValueError(tx("„{teil}“ ist keine Seitenangabe. Schreib zum Beispiel 1–20, 45.", teil=teil[:30]))
        von, bis = sorted((int(m[1]), int(m[2] or m[1])))
        if von < 1 or bis > anzahl:
            raise ValueError(tx("„{teil}“ geht nicht: Die PDF hat die Seiten 1 bis {anzahl}.", teil=teil[:30], anzahl=anzahl))
        if len(out) < anzahl:       # sonst sind schon alle dabei
            out.update(range(von, bis + 1))
    return sorted(out)


def seiten_text(seiten: list[int]) -> str:
    teile: list[list[int]] = []
    for s in sorted(seiten):
        if teile and s == teile[-1][1] + 1:
            teile[-1][1] = s
        else:
            teile.append([s, s])
    return ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in teile)


def _beschriftung(u: Unterlage, seiten: list[int]) -> str:
    if len(seiten) == u.seiten:
        return u.name
    if len(seiten) == 1:
        return f"{u.name} ({t('Seite {nr}', nr=seiten[0])})"
    bereich = seiten_text(seiten)
    if len(bereich) > 60:
        bereich = bereich[:60].rsplit(",", 1)[0] + " …"
    return f"{u.name} ({t('Seiten {bereich}', bereich=bereich)})"


# ---------------------------------------------------------------- Register

def liste(p: Projekt) -> list[Unterlage]:
    """Ein fehlendes oder kaputtes Register heißt nur: keine gespeicherten PDFs."""
    try:
        return Register.model_validate_json((p.unterlagen / REGISTER).read_text(encoding="utf-8")).unterlagen
    except (OSError, ValueError):
        return []


def holen(p: Projekt, id_: str) -> Unterlage:
    u = next((u for u in liste(p) if u.id == id_), None)
    if u is None or not _pfad(p, u).is_file():
        raise FileNotFoundError(id_)
    return u


def fuer_eintrag(p: Projekt, datei: str) -> Unterlage | None:
    return next((u for u in liste(p) if datei in u.eintraege), None)


def _pfad(p: Projekt, u: Unterlage) -> Path:
    return p.unterlagen / f"{u.id}.pdf"


def _speichern(p: Projekt, u: Unterlage | None, weg: str = "") -> None:
    """Ersetzt oder ergänzt einen Eintrag des Registers; `weg`: diese Kennung entfernen."""
    alle = [x for x in liste(p) if x.id != weg]
    if u is not None:
        i = next((i for i, x in enumerate(alle) if x.id == u.id), len(alle))
        alle[i:i + 1] = [u]
    if alle or (p.unterlagen / REGISTER).exists():
        atomar_schreiben(p.unterlagen / REGISTER, Register(unterlagen=alle).model_dump_json())


def dabei(u: Unterlage, meta: ProjektMeta) -> set[int]:
    """Seiten, die schon in einem Eintrag des Projekts stecken."""
    da = {f.datei for f in meta.fotos}
    return {s for datei, seiten in u.eintraege.items() if datei in da for s in seiten}


def _aenderbar(u: Unterlage, meta: ProjektMeta) -> bool:
    """„Seiten ändern“ (A4): noch nichts in der Lernseite, höchstens ein Textblock."""
    eigene = [f for f in meta.fotos if f.datei in u.eintraege]
    return bool(eigene) and all(f.status != "verarbeitet" for f in eigene) and sum(f.art == "dokument" for f in eigene) <= 1


def uebersicht(p: Projekt, meta: ProjektMeta) -> list[dict]:
    """Für die Projektseite."""
    out = []
    for u in liste(p):
        if _pfad(p, u).is_file():
            schon = dabei(u, meta)
            out.append({"id": u.id, "name": u.name, "seiten": u.seiten, "dabei": seiten_text(list(schon)),
                        "alle": len(schon) == u.seiten, "aenderbar": _aenderbar(u, meta),
                        "eintraege": [f.datei for f in meta.fotos if f.datei in u.eintraege]})
    return out


# ---------------------------------------------------------------- Anlegen, zählen, löschen

def anlegen(p: Projekt, name: str, daten: bytes) -> tuple[Unterlage, bool]:
    """Speichert die PDF; gibt sie und „neu?“ zurück. Dieselbe lange PDF noch einmal hochgeladen ist die gespeicherte (A7)."""
    seiten, kapitel, gekuerzt = pdf.uebersicht(daten)
    pdf.vorpruefen(daten)
    summe = hashlib.sha256(daten).hexdigest()
    with _SPERREN[p.ordner]:
        alle = liste(p)
        for u in alle:
            if u.sha256 == summe and seiten >= LANG_AB and _pfad(p, u).is_file():
                return u, False
        nummern = [int(m[1]) for x in [*(u.id for u in alle), *(f.stem for f in p.unterlagen.glob("pdf-*.pdf"))]
                   if (m := re.fullmatch(r"pdf-(\d{3,6})", x))]
        u = Unterlage(id=f"pdf-{max(nummern, default=0) + 1:03d}", name=name, sha256=summe, seiten=seiten,
                      kapitel=[Kapitel(**k) for k in kapitel], gekuerzt=gekuerzt)
        try:
            bytes_atomar(_pfad(p, u), daten)
        except OSError as e:
            raise ValueError(tx("Die PDF ließ sich nicht speichern. Ist noch genug Platz frei?")) from e
        _speichern(p, u)
    return u, True


def zeichen(p: Projekt, u: Unterlage) -> list[int]:
    """Zeichen je Seite; beim ersten Mal gezählt, dann aus dem Register."""
    if u.zeichen is None or len(u.zeichen) != u.seiten:
        gezaehlt = pdf.zeichen(_pfad(p, u))
        with _SPERREN[p.ordner]:
            frisch = next((x for x in liste(p) if x.id == u.id), None)
            if frisch:
                frisch.zeichen = gezaehlt
                _speichern(p, frisch)
        u.zeichen = gezaehlt
    return u.zeichen


def entfernen(p: Projekt, id_: str) -> None:
    """Nur die PDF. Was daraus übernommen wurde, bleibt."""
    with _SPERREN[p.ordner]:
        u = holen(p, id_)
        try:
            _pfad(p, u).unlink(missing_ok=True)
        except OSError as e:        # Windows: wird gerade gelesen
            raise ValueError(tx("Die PDF wird gerade gelesen. Versuch es gleich noch einmal.")) from e
        _speichern(p, None, weg=id_)


def eintrag_geloescht(p: Projekt, datei: str) -> None:
    """Nach dem Löschen eines Eintrags: Seine Seiten sind wieder frei. War es der letzte, geht die PDF mit (A2)."""
    with _SPERREN[p.ordner]:
        u = fuer_eintrag(p, datei)
        if u is None:
            return
        u.eintraege.pop(datei)
        _speichern(p, u)
        if not dabei(u, p.meta()) and _pfad(p, u).is_file():
            entfernen(p, u.id)


# ---------------------------------------------------------------- Seiten übernehmen

def _dateien_weg(p: Projekt, datei: str) -> None:
    (p.fotos / datei).unlink(missing_ok=True)
    p.transkript_pfad(datei).unlink(missing_ok=True)
    for b in p.fotos.glob(f"{Path(datei).stem}-b*.jpg"):
        b.unlink()


def _text_lesen(p: Projekt, u: Unterlage, nr: int, seiten: list[int]) -> tuple[str, list[int]]:
    """Text der Seiten als Transkript, Bilder darin gleich als `<nr>-bNN.jpg`; dazu die Seiten, die sich nicht lesen ließen."""
    from .pipeline import bild_name, bild_speichern, platzhalter_ersetzen
    sammler = einlesen._Sammler(lambda i, im: bild_speichern(im, p.fotos / bild_name(nr, i)))
    teile, kaputt = [], []
    for s in pdf.lesen(_pfad(p, u), seiten, sammler):
        if s.md:
            teile.append(s.md)
        elif s.zeichen == pdf.KAPUTT:
            kaputt.append(s.nr)
    return platzhalter_ersetzen(einlesen._aufraeumen("\n\n".join(teile)), nr, sammler.bilder), kaputt


def eintraege_erzeugen(p: Projekt, u: Unterlage, seiten: list[int], nr: int, kuerzen: bool = False
                       ) -> list[tuple[FotoEintrag, list[int]]]:
    """Liest die Seiten ein und legt die Dateien an; `projekt.json` und Register schreibt der Aufrufer. `nr`: letzte
    vergebene Nummer. `kuerzen`: bei zu vielen Scans die ersten nehmen und es dazusagen, statt abzulehnen."""
    from .pipeline import bild_speichern
    z = zeichen(p, u)
    scans = [s for s in seiten if z[s - 1] == pdf.SCAN]
    text = [s for s in seiten if z[s - 1] != pdf.SCAN]
    fehlen = max(0, len(scans) - einlesen.MAX_SCANS)
    if fehlen and not kuerzen:
        raise ValueError(tx("Von den gewählten Seiten sind {scans} gescannt, höchstens {max} gehen auf einmal. Nimm weniger Seiten und hol den Rest danach.",
                            scans=len(scans), max=einlesen.MAX_SCANS))
    scans = scans[:einlesen.MAX_SCANS]
    if not scans and not any(z[s - 1] > 0 for s in text):
        raise ValueError(tx("Auf diesen Seiten wurde kein Text gefunden."))
    hinweise = [einlesen.SCAN_HINWEIS] if scans else []
    if fehlen:
        hinweise.append(tx("Nur die ersten {max} gescannten Seiten sind dabei, {fehlen} fehlen. Den Rest holst du über „Weitere Seiten“.",
                           max=einlesen.MAX_SCANS, fehlen=fehlen))
    neu: list[tuple[FotoEintrag, list[int]]] = []
    angefangen: list[str] = []
    try:
        if any(z[s - 1] > 0 for s in text):
            nr += 1
            angefangen.append(f"{nr:03d}.pdf")
            md, kaputt = _text_lesen(p, u, nr, text)
            if kaputt:
                hinweise.append(tx("Diese Seiten ließen sich nicht lesen: {seiten}", seiten=seiten_text(kaputt)))
            p.transkript_speichern(angefangen[-1], md)
            sichtbar = seiten if len(seiten) == u.seiten else text
            neu.append((FotoEintrag(datei=angefangen[-1], original=_beschriftung(u, sichtbar), status="transkribiert", art="dokument",
                                    hinweise=hinweise), text))
        rest = [] if neu else text           # nur Scans: leere Seiten gelten beim ersten als übernommen
        for s in pdf.lesen(_pfad(p, u), scans):
            nr += 1
            angefangen.append(f"{nr:03d}.jpg")
            bild_speichern(s.bild(), p.fotos / angefangen[-1])
            neu.append((FotoEintrag(datei=angefangen[-1], original=f"{u.name} ({t('Seite {nr}', nr=s.nr)})",
                                    hinweise=[] if neu else hinweise), [s.nr, *rest]))
            rest = []
    except BaseException:
        for datei in angefangen:
            _dateien_weg(p, datei)
        raise
    return neu


def merken(p: Projekt, u: Unterlage, neu: list[tuple[FotoEintrag, list[int]]]) -> None:
    with _SPERREN[p.ordner]:
        u.eintraege.update({f.datei: seiten for f, seiten in neu})
        _speichern(p, u)


def uebernehmen(p: Projekt, id_: str, angabe: str) -> list[FotoEintrag]:
    """Neue Einträge aus den Seiten, die noch nicht dabei sind (A1)."""
    from .pipeline import naechste_nr
    with _SPERREN[p.ordner]:
        u = holen(p, id_)
        gewaehlt = seiten_lesen(angabe, u.seiten)
        if not gewaehlt:
            raise ValueError(tx("Wähle mindestens eine Seite."))
        meta = p.meta()
        schon = dabei(u, meta)
        seiten = [s for s in gewaehlt if s not in schon]
        if not seiten:
            raise ValueError(tx("Diese Seiten sind schon dabei."))
        neu = eintraege_erzeugen(p, u, seiten, naechste_nr(p, meta))
        merken(p, u, neu)
        meta = p.meta()             # frisch: Inzwischen kann ein Vorgang einen Status geändert haben
        meta.fotos += [f for f, _ in neu]
        p.meta_speichern(meta)
    return [f for f, _ in neu]


def aendern(p: Projekt, id_: str, angabe: str) -> list[FotoEintrag]:
    """Ersetzt die bisherige Auswahl (A4). Scans, die bleiben, behalten ihr Transkript."""
    from .pipeline import naechste_nr
    with _SPERREN[p.ordner]:
        u = holen(p, id_)
        seiten = set(seiten_lesen(angabe, u.seiten))
        if not seiten:
            raise ValueError(tx("Wähle mindestens eine Seite."))
        meta = p.meta()
        if not _aenderbar(u, meta):
            raise ValueError(tx("Aus dieser PDF steckt schon etwas in der Lernseite. Nimm „Weitere Seiten“."))
        z = zeichen(p, u)
        alt = {f.datei: f for f in meta.fotos if f.datei in u.eintraege}
        bleibt = {d for d, f in alt.items() if f.art == "foto" and u.eintraege[d][0] in seiten}
        scans_da = {u.eintraege[d][0] for d in bleibt}
        text_alt = next((d for d, f in alt.items() if f.art == "dokument"), None)
        text = {s for s in seiten if z[s - 1] != pdf.SCAN}
        if text_alt and set(u.eintraege[text_alt]) == text:
            bleibt.add(text_alt)
            text = set()
        if sum(z[s - 1] == pdf.SCAN for s in seiten) > einlesen.MAX_SCANS:
            scans_da = set()        # die Grenze gilt für die ganze Auswahl, `eintraege_erzeugen` lehnt ab
        fehlt = sorted(text | {s for s in seiten if z[s - 1] == pdf.SCAN and s not in scans_da})
        neu = eintraege_erzeugen(p, u, fehlt, naechste_nr(p, meta)) if any(z[s - 1] for s in fehlt) else []
        weg = set(alt) - bleibt
        if not neu and not bleibt:
            raise ValueError(tx("Auf diesen Seiten wurde kein Text gefunden."))
        for d in weg:
            u.eintraege.pop(d)
        merken(p, u, neu)
        meta = p.meta()
        stelle = min(i for i, f in enumerate(meta.fotos) if f.datei in alt)
        vorne = [f for f in meta.fotos[:stelle] if f.datei not in weg]
        hinten = [f for f in meta.fotos[stelle:] if f.datei not in weg]
        meta.fotos = [*vorne, *(f for f, _ in neu), *hinten]
        p.meta_speichern(meta)
        for d in weg:
            _dateien_weg(p, d)
    return [f for f, _ in neu]


def neu_einlesen(p: Projekt, u: Unterlage, datei: str) -> list[str]:
    """Der Text eines Eintrags noch einmal aus denselben Seiten; gibt die Hinweise dazu zurück."""
    if not _pfad(p, u).is_file():
        raise ValueError(tx("Die PDF ist nicht mehr gespeichert. Lade sie noch einmal hoch."))
    md, kaputt = _text_lesen(p, u, int(Path(datei).stem), u.eintraege[datei])
    p.transkript_speichern(datei, md)
    return [tx("Diese Seiten ließen sich nicht lesen: {seiten}", seiten=seiten_text(kaputt))] if kaputt else []
