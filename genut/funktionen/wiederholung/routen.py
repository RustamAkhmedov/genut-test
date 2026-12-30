"""Routen von „Heute fällig“ (specs/017-englisch/contracts/module.md)."""
from __future__ import annotations

import logging
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError

from ...projekt import Projekt
from ...render.renderer import stueck, stuecke_rendern
from ...schema import Dokument
from ...schutz import schreibschutz
from ...sprache import tx
from . import logik, stand

router = APIRouter(prefix="/api/wiederholung")
schreibend = [Depends(schreibschutz)]
HERKUNFT = "herkunft.json"   # legt das Modul `austausch` in übernommene Projekte
_log = logging.getLogger("genut.wiederholung")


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


FRIST = 20      # Sekunden je Lauf; 500 Karten brauchen eine halbe


def _formeln(karten: dict[str, dict[str, tuple[str, str]]]) -> tuple[dict[str, dict[str, tuple[str, str]]], str]:
    """Formeln aller Karten setzen: (je Projekt die fertigen Karten, Zeichenvorrat). Die eigenen Projekte teilen sich einen Lauf,
    jedes übernommene bekommt einen eigenen: Mit `\\def` könnte es sonst die Formeln der anderen ändern. Scheitert ein Lauf,
    fehlen nur dessen Projekte."""
    fertig, vorrat = {}, []

    def lauf(slugs: list[str]) -> bool:
        stellen = [(s, k) for s in slugs for k in karten[s]]
        try:
            html, zeichen = stuecke_rendern([x for s, k in stellen for x in karten[s][k]], FRIST)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            _log.warning("Formeln der Karten nicht umgewandelt (%s): %s", ", ".join(slugs), str(e)[:300])
            return False
        for i, (s, k) in enumerate(stellen):
            fertig.setdefault(s, {})[k] = (html[2 * i], html[2 * i + 1])
        vorrat.append(zeichen)
        return True

    fremd = [s for s in karten if (Projekt.laden(s).ordner / HERKUNFT).exists()]
    eigene = [s for s in karten if s not in fremd]
    if eigene and not lauf(eigene) and len(eigene) > 1:
        fremd = eigene + fremd
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda s: lauf([s]), fremd))
    return fertig, "".join(vorrat)


@router.get("/zahl")
def zahl():
    wahl = logik.auswaehlen(stand.alle(), heute())
    neu = sum(1 for *_, n in wahl if n)
    return {"faellig": len(wahl) - neu, "neu": neu}


@router.get("/heute")
def karten_heute():
    """Alle Karten für heute fertig gerendert, der Zeichenvorrat gehört auf dieselbe Seite. `ohne` nennt Projekte, deren
    Formeln sich nicht umwandeln ließen."""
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
    fertig, zeichen = _formeln({s: {k: seiten[s][k] for s2, k, _ in wahl if s2 == s} for s in dict.fromkeys(s for s, *_ in wahl)})
    ohne = [namen[s] for s in dict.fromkeys(s for s, *_ in wahl) if s not in fertig]
    wahl = [(s, k, n) for s, k, n in wahl if s in fertig]
    termin = logik.naechster_termin(projekte, tag)
    return {"karten": [{"projekt": s, "projekt_name": namen[s], "id": k, "vorne": fertig[s][k][0], "hinten": fertig[s][k][1],
                        "neu": n} for s, k, n in wahl],
            "zeichen": zeichen, "ohne": ohne,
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
