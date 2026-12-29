"""Routen von „Heute fällig“ (specs/017-englisch/contracts/module.md)."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError

from ... import sprache
from ...projekt import Projekt
from ...render.renderer import stueck, stuecke_rendern
from ...schema import Dokument
from ...schutz import schreibschutz
from ...sprache import tx
from . import logik, stand

router = APIRouter(prefix="/api/wiederholung")
schreibend = [Depends(schreibschutz)]


def heute() -> date:
    """Das heutige Datum (in Tests ersetzbar)."""
    return date.today()


def _html(doc: Dokument) -> dict[str, tuple[str, str]]:
    """Vorder- und Rückseite je Karte als HTML mit rohem TeX, wie auf der Lernseite (`seite.html.j2`)."""
    seiten = {k.id: (stueck(k.vorne_md), stueck(k.hinten_md)) for k in doc.karten}
    for th in doc.themen:
        for b in th.bloecke:
            if b.typ == "vokabel":
                beispiel = f'<p class="wh-beispiel">{stueck(b.beispiel, inline=True)}</p>' if b.beispiel else ""
                seiten[f"v-{b.id}"] = (f"<p><b>{stueck(b.wort, inline=True)}</b></p>",
                                       f"<p>{stueck(b.uebersetzung, inline=True)}</p>{beispiel}")
    return seiten


@router.get("/zahl")
def zahl():
    wahl = logik.auswaehlen(stand.alle(), heute())
    neu = sum(1 for *_, n in wahl if n)
    return {"faellig": len(wahl) - neu, "neu": neu}


@router.get("/heute")
def karten_heute():
    """Alle Karten für heute fertig gerendert: ein Lauf für die Formeln, der Zeichenvorrat gehört auf dieselbe Seite."""
    tag, projekte = heute(), stand.alle()
    wahl = logik.auswaehlen(projekte, tag)
    namen, seiten = {}, {}
    for slug in projekte:
        p = Projekt.laden(slug)
        try:
            namen[slug] = p.meta().name
            if any(s == slug for s, *_ in wahl):
                seiten[slug] = _html(p.inhalt())
        except (OSError, ValidationError):   # beschädigt: Die Startseite meldet es, hier fehlt es nur
            continue
    wahl = [(s, k, n) for s, k, n in wahl if k in seiten.get(s, {})]
    fertig, zeichen = [], ""
    if wahl:
        try:
            fertig, zeichen = stuecke_rendern([x for s, k, _ in wahl for x in seiten[s][k]])
        except (RuntimeError, OSError) as e:
            raise HTTPException(500, tx("Die Formeln ließen sich nicht umwandeln: {grund}", grund=sprache.roh(e)))
    termin = logik.naechster_termin(projekte, tag)
    return {"karten": [{"projekt": s, "projekt_name": namen[s], "id": k, "vorne": fertig[2 * i], "hinten": fertig[2 * i + 1],
                        "neu": n} for i, (s, k, n) in enumerate(wahl)],
            "zeichen": zeichen,
            "projekte": [{"slug": s, "name": namen[s], "aktiv": st.aktiv, "karten": len(ids)}
                         for s, (ids, st) in projekte.items() if s in namen],
            "naechster": termin.isoformat() if termin else None}


def _projekt(slug: str) -> Projekt:
    try:
        return Projekt.laden(slug)
    except FileNotFoundError:
        raise HTTPException(404, tx("Projekt nicht gefunden"))


class Antwort(BaseModel):
    gewusst: bool


class Aktiv(BaseModel):
    aktiv: bool


@router.post("/{slug}/{karte}", dependencies=schreibend)
def beantworten(slug: str, karte: str, a: Antwort):
    p = _projekt(slug)
    with stand.SPERRE:
        ids = set(stand.karten_ids(p))
        if karte not in ids:
            raise HTTPException(404, tx("Diese Karte gibt es nicht mehr."))
        s = stand.lesen(p)
        logik.beantworten(s, karte, a.gewusst, heute())
        s.karten = {k: e for k, e in s.karten.items() if k in ids}   # Einträge gelöschter Karten
        stand.schreiben(p, s)
    return s.karten[karte].model_dump(mode="json")


@router.put("/{slug}/aktiv", dependencies=schreibend)
def aktiv_setzen(slug: str, a: Aktiv):
    p = _projekt(slug)
    with stand.SPERRE:
        s = stand.lesen(p)
        s.aktiv = a.aktiv
        stand.schreiben(p, s)
    return {"aktiv": s.aktiv}
