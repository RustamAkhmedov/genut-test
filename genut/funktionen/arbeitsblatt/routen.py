"""Routen des Arbeitsblatts (specs/017-englisch/contracts/module.md)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ... import sprache
from ...projekt import Projekt
from ...render.renderer import stueck, stuecke_rendern
from ...schema import Dokument
from ...schutz import schreibschutz
from ...sprache import tx
from . import druck, logik, stand

router = APIRouter(prefix="/api/projekte/{slug}/arbeitsblatt")


def _projekt(slug: str) -> Projekt:
    try:
        return Projekt.laden(slug)
    except FileNotFoundError:
        raise HTTPException(404, tx("Projekt nicht gefunden"))


def _formeln(fn, *a):
    try:
        return fn(*a)
    except (RuntimeError, OSError) as e:
        raise HTTPException(500, tx("Die Formeln ließen sich nicht umwandeln: {grund}", grund=sprache.roh(e)))


def _antwort(s: stand.Stand, doc: Dokument) -> dict:
    """Gespeicherte Auswahl; `fehlend` zählt, was es nicht mehr gibt."""
    a, q = logik.waehlbar(doc)
    auswahl = {"aufgaben": [i for i in s.aufgaben if i in a], "fragen": [i for i in s.fragen if i in q]}
    return {"titel": s.titel, "auswahl": auswahl, "startwert": s.startwert, "gruppen": s.gruppen, "loesungen": s.loesungen,
            "fehlend": len(s.aufgaben) + len(s.fragen) - sum(map(len, auswahl.values()))}


@router.get("")
def lesen(slug: str):
    p = _projekt(slug)
    doc = p.inhalt()
    aufgaben, fragen = logik.waehlbar(doc)
    themen = {th.id: th.titel for th in doc.themen}
    alle = [*aufgaben.values(), *fragen.values()]
    texte = [x for e in alle for x in (stueck(themen.get(e.thema_id, ""), inline=True),
                                       stueck(e.titel, inline=True) if e.id in aufgaben else stueck(e.frage_md))]
    fertig, zeichen = _formeln(stuecke_rendern, texte) if alle else ([], "")

    def eintrag(i: int, e) -> dict:
        d = {"id": e.id, "thema": fertig[2 * i], "text": fertig[2 * i + 1], "pruefung": e.pruefung.status if e.pruefung else None}
        return d | ({"schwierigkeit": e.schwierigkeit} if e.id in aufgaben else {"art": e.art})

    eintraege = [eintrag(i, e) for i, e in enumerate(alle)]
    return {"name": p.meta().name, "aufgaben": eintraege[:len(aufgaben)], "fragen": eintraege[len(aufgaben):], "zeichen": zeichen,
            "hoechstens": logik.HOECHSTENS, **_antwort(stand.lesen(p), doc)}


class Aenderung(BaseModel):
    titel: str | None = None
    aufgaben: list[str] | None = None
    fragen: list[str] | None = None
    neu_mischen: bool = False
    gruppen: int | None = Field(None, ge=1, le=len(logik.GRUPPEN))
    loesungen: bool | None = None


@router.put("", dependencies=[Depends(schreibschutz)])
def speichern(slug: str, a: Aenderung):
    p = _projekt(slug)
    doc = p.inhalt()
    alle = dict(zip(("aufgaben", "fragen"), logik.waehlbar(doc)))
    with stand.SPERRE:
        s = stand.lesen(p)
        for feld, bekannt in alle.items():
            ids = getattr(a, feld)
            ids = [i for i in dict.fromkeys(getattr(s, feld) if ids is None else ids) if i in bekannt]
            if len(ids) > logik.HOECHSTENS:
                raise HTTPException(422, tx("Auf ein Blatt passen höchstens {anzahl} Aufgaben und {anzahl} Quizfragen.", anzahl=logik.HOECHSTENS))
            setattr(s, feld, ids)
        if a.titel is not None:
            s.titel = " ".join(a.titel.split())[:120]
        if a.gruppen is not None:
            s.gruppen = a.gruppen
        if a.loesungen is not None:
            s.loesungen = a.loesungen
        if a.neu_mischen:
            alt = s.startwert
            while s.startwert == alt:
                s.startwert = stand.neuer_startwert()
        stand.schreiben(p, s)
    return _antwort(s, doc)


@router.get("/druck", response_class=HTMLResponse)
def drucken(slug: str):
    p = _projekt(slug)
    return HTMLResponse(_formeln(druck.seite, p, stand.lesen(p)),
                        headers={"Content-Security-Policy": druck.CSP, "Cache-Control": "no-store"})
