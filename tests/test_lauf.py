import asyncio
import threading

import pytest

from genut.modelle import lauf as modul
from genut.modelle.lauf import STILL, Abgebrochen, Lauf, aktuell, mit_lauf


def test_ohne_lauf_still():
    assert aktuell() is STILL
    STILL.pruefen()
    STILL.lebenszeichen("x")
    STILL.hinweis("x")
    STILL.verbrauch(1, 2)


def test_still_warten_schlaeft(monkeypatch):
    pausen = []
    monkeypatch.setattr(modul.time, "sleep", pausen.append)
    STILL.warten(3, "text")
    assert pausen == [3]


def test_warten_endet_bei_abbruch_in_anderem_thread():
    hinweise = []
    lauf = Lauf(bei_hinweis=hinweise.append)
    threading.Timer(0.05, lauf.abbruch.set).start()
    with pytest.raises(Abgebrochen):
        lauf.warten(30, "Warte 30 s")
    assert hinweise == ["Warte 30 s"]


def test_warten_ohne_abbruch_kehrt_zurueck():
    Lauf().warten(0.01, "kurz")


def test_pruefen_nach_abbruch():
    lauf = Lauf()
    lauf.pruefen()
    lauf.abbruch.set()
    with pytest.raises(Abgebrochen):
        lauf.pruefen()


def test_kontext_in_asyncio_run_und_zuruecksetzen():
    lauf = Lauf()

    async def innen():
        return aktuell()

    with mit_lauf(lauf):
        assert asyncio.run(innen()) is lauf
    assert aktuell() is STILL


def test_kontext_ist_pro_thread():
    lauf = Lauf()
    gesehen = []
    with mit_lauf(lauf):
        t = threading.Thread(target=lambda: gesehen.append(aktuell()))
        t.start()
        t.join()
    assert gesehen == [STILL]


def test_lebenszeichen_gedrosselt(monkeypatch):
    zeit = [100.0]
    monkeypatch.setattr(modul.time, "monotonic", lambda: zeit[0])
    erhalten = []
    lauf = Lauf(bei_lebenszeichen=erhalten.append)
    lauf.lebenszeichen("a")
    zeit[0] += 0.5
    lauf.lebenszeichen("b")
    zeit[0] += 0.6
    lauf.lebenszeichen("c")
    assert erhalten == ["a", "c"]


def test_verbrauch_und_hinweis_werden_weitergegeben():
    v, h = [], []
    lauf = Lauf(bei_verbrauch=lambda e, a: v.append((e, a)), bei_hinweis=h.append)
    lauf.verbrauch(5, None)
    lauf.hinweis("hallo")
    assert v == [(5, None)] and h == ["hallo"]
