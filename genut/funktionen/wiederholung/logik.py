"""Wann kommt welche Karte dran? Rein und ohne Dateien, das Datum kommt immer von außen (data-model.md, FR-018)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Literal, Mapping

from pydantic import BaseModel, Field

ABSTAENDE = (1, 3, 7, 14, 30)   # Tage nach „gewusst“, je Stufe
NEU_AM_TAG = 20                 # über alle Projekte zusammen


class Eintrag(BaseModel):
    stufe: int = Field(ge=0, lt=len(ABSTAENDE))
    faellig: date
    zuletzt: date


class Stand(BaseModel):
    """`<projekt>/wiederholung.json`. Karten ohne Eintrag sind neu."""
    version: Literal[1] = 1
    aktiv: bool = True
    neu_am: date | None = None
    neu_zahl: int = Field(0, ge=0)
    karten: dict[str, Eintrag] = {}

    def neue_am(self, tag: date) -> int:
        return self.neu_zahl if self.neu_am == tag else 0


Projekte = Mapping[str, tuple[list[str], Stand]]   # Slug -> (IDs der heutigen Karten in Seitenreihenfolge, Stand)


def beantworten(stand: Stand, karte: str, gewusst: bool, heute: date) -> None:
    alt = stand.karten.get(karte)
    if alt is None:
        stand.neu_zahl, stand.neu_am = stand.neue_am(heute) + 1, heute
    elif alt.zuletzt > heute or (gewusst and alt.zuletzt == heute):
        return   # Uhr zurückgestellt, oder heute schon beantwortet: Der Termin bleibt
    morgen = heute + timedelta(days=1)
    if not gewusst:
        stand.karten[karte] = Eintrag(stufe=0, faellig=morgen, zuletzt=heute)
        return
    stufe = alt.stufe if alt else 0
    stand.karten[karte] = Eintrag(stufe=min(stufe + 1, len(ABSTAENDE) - 1), faellig=heute + timedelta(days=ABSTAENDE[stufe]),
                                  zuletzt=heute)


def _aktive(projekte: Projekte):
    return [(slug, ids, stand) for slug, (ids, stand) in projekte.items() if stand.aktiv]


def auswaehlen(projekte: Projekte, heute: date) -> list[tuple[str, str, bool]]:
    """(Projekt, Karte, neu) für heute: am längsten überfällige zuerst, dann neue; Projekte wechseln sich ab."""
    faellig, neu = [], []
    for slug, ids, stand in _aktive(projekte):
        je_tag: dict[date, int] = {}
        frisch = 0
        for k in ids:
            if (e := stand.karten.get(k)) is None:
                neu.append((frisch, slug, k))
                frisch += 1
            elif e.faellig <= heute:
                faellig.append((e.faellig, je_tag.get(e.faellig, 0), slug, k))
                je_tag[e.faellig] = je_tag.get(e.faellig, 0) + 1
    frei = max(0, NEU_AM_TAG - sum(stand.neue_am(heute) for _, stand in projekte.values()))
    return [(s, k, False) for _, _, s, k in sorted(faellig)] + [(s, k, True) for _, s, k in sorted(neu)[:frei]]


def naechster_termin(projekte: Projekte, heute: date) -> date | None:
    """Der nächste Tag nach heute mit Karten. Warten noch neue, ist das morgen."""
    tage = []
    for _, ids, stand in _aktive(projekte):
        for k in ids:
            e = stand.karten.get(k)
            tage.append(e.faellig if e and e.faellig > heute else heute + timedelta(days=1))
    return min(tage, default=None)
