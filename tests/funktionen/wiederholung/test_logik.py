"""Termine der Karten (specs/017-englisch/data-model.md, FR-018): reine Logik mit übergebenem Datum."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from genut.funktionen.wiederholung.logik import NEU_AM_TAG, Eintrag, Stand, auswaehlen, beantworten, naechster_termin

T0 = date(2026, 12, 30)


def tag(n: int) -> date:
    return T0 + timedelta(days=n)


def test_abstaende_1_3_7_14_30():
    s, heute, abstaende = Stand(), T0, []
    for _ in range(7):
        beantworten(s, "k-1", True, heute)
        abstaende.append((s.karten["k-1"].faellig - heute).days)
        heute = s.karten["k-1"].faellig
    assert abstaende == [1, 3, 7, 14, 30, 30, 30] and s.karten["k-1"].stufe == 4


def test_nicht_gewusst_faengt_morgen_von_vorne_an():
    s = Stand(karten={"k-1": Eintrag(stufe=3, faellig=T0, zuletzt=tag(-7))})
    beantworten(s, "k-1", False, T0)
    assert (s.karten["k-1"].stufe, s.karten["k-1"].faellig) == (0, tag(1))
    beantworten(s, "k-1", True, T0)   # zweites Mal in derselben Runde: Der Termin morgen bleibt
    assert (s.karten["k-1"].stufe, s.karten["k-1"].faellig) == (0, tag(1))
    beantworten(s, "k-1", True, tag(1))
    assert (s.karten["k-1"].stufe, s.karten["k-1"].faellig) == (1, tag(2))


def test_am_selben_tag_zaehlt_gewusst_nur_einmal():
    s = Stand()
    for _ in range(3):
        beantworten(s, "k-1", True, T0)
    assert (s.karten["k-1"].stufe, s.karten["k-1"].faellig) == (1, tag(1))
    beantworten(s, "k-1", False, T0)   # doch nicht gewusst: gilt
    assert (s.karten["k-1"].stufe, s.karten["k-1"].faellig) == (0, tag(1))


def test_neue_karten_werden_je_tag_gezaehlt():
    s = Stand()
    beantworten(s, "k-1", True, T0), beantworten(s, "k-1", False, T0), beantworten(s, "k-2", False, T0)
    assert (s.neu_am, s.neu_zahl) == (T0, 2) and s.neue_am(T0) == 2 and s.neue_am(tag(1)) == 0
    beantworten(s, "k-3", True, tag(1))
    assert (s.neu_am, s.neu_zahl) == (tag(1), 1)


def test_uhr_zurueckgestellt():
    s = Stand()
    beantworten(s, "k-1", True, tag(10))
    vorher = s.model_copy(deep=True)
    beantworten(s, "k-1", True, T0)
    beantworten(s, "k-1", False, T0)
    assert s == vorher   # der spätere Termin bleibt
    assert auswaehlen({"a": (["k-1"], s)}, T0) == []


def test_reihenfolge_ueberfaellige_zuerst_projekte_gemischt():
    a = Stand(karten={"a1": Eintrag(stufe=1, faellig=T0, zuletzt=tag(-1)), "a2": Eintrag(stufe=1, faellig=tag(-3), zuletzt=tag(-4)),
                      "a4": Eintrag(stufe=1, faellig=tag(1), zuletzt=T0)})
    b = Stand(karten={"b1": Eintrag(stufe=0, faellig=T0, zuletzt=tag(-1))})
    wahl = auswaehlen({"a": (["a1", "a2", "a3", "a4", "a5"], a), "b": (["b1", "b2"], b)}, T0)
    assert wahl == [("a", "a2", False), ("a", "a1", False), ("b", "b1", False), ("a", "a3", True), ("b", "b2", True), ("a", "a5", True)]


def test_hoechstens_20_neue_ueber_alle_projekte():
    viele = {n: ([f"{n}{i}" for i in range(50)], Stand()) for n in "abc"}
    viele["a"][1].neu_am, viele["a"][1].neu_zahl = T0, 5
    wahl = auswaehlen(viele, T0)
    assert len(wahl) == NEU_AM_TAG - 5 and {p for p, _, _ in wahl} == {"a", "b", "c"}
    assert len(auswaehlen(viele, tag(1))) == NEU_AM_TAG


def test_abgewaehltes_projekt_fehlt_seine_neuen_zaehlen_trotzdem():
    weg = Stand(aktiv=False, neu_am=T0, neu_zahl=18, karten={"b1": Eintrag(stufe=0, faellig=T0, zuletzt=tag(-1))})
    wahl = auswaehlen({"a": ([f"a{i}" for i in range(9)], Stand()), "b": (["b1"], weg)}, T0)
    assert [p for p, _, _ in wahl] == ["a", "a"]


def test_geloeschte_karten_zaehlen_nicht():
    s = Stand(karten={"weg": Eintrag(stufe=0, faellig=T0, zuletzt=tag(-1))})
    assert auswaehlen({"a": ([], s)}, T0) == [] and naechster_termin({"a": ([], s)}, T0) is None


@pytest.mark.parametrize("faellig, neue, erwartet", [([tag(5), tag(2)], 0, tag(2)), ([tag(5)], 30, tag(1)), ([], 0, None)])
def test_naechster_termin(faellig, neue, erwartet):
    s = Stand(karten={f"k{i}": Eintrag(stufe=1, faellig=f, zuletzt=T0) for i, f in enumerate(faellig)}, neu_am=T0, neu_zahl=20)
    ids = [*s.karten, *(f"n{i}" for i in range(neue))]
    assert naechster_termin({"a": (ids, s)}, T0) == erwartet
