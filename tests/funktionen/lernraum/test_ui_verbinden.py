"""„Verbinden“ mit zwei genUt: eine Person unterrichtet, die andere übernimmt die Lernseite (Quickstart 6, research R10)."""
import json
import urllib.request

import pytest

from .test_ui_raum import (LAPTOP, _bild, _kein_querscroll, _unterricht, gebaut, genut_server, leute,  # noqa: F401
                           server)


@pytest.fixture
def zweites(tmp_path):
    ordner = tmp_path / "zweites"
    ordner.mkdir()
    with genut_server(ordner, ordner / "projekte", "lernen") as basis:
        yield basis


def _projekte(basis):
    with urllib.request.urlopen(basis + "/api/projekte", timeout=5) as r:
        return [p["name"] for p in json.load(r)]


def _verbinden(pg, link):
    pg.fill("input[name=link]", link)
    pg.click(".lr-verbinden form button")


def test_verbinden_und_uebernehmen(gebaut, server, zweites, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    pg = leute.neu(LAPTOP)
    pg.goto(zweites)
    pg.click(".lr-start >> text=Verbinden")
    _verbinden(pg, "https://evil.example/r/" + "a" * 32)
    pg.wait_for_selector(".lr-verbinden-fehler >> text=kein Link zu einem Unterricht")
    _verbinden(pg, link[:-1] + ("a" if link[-1] != "a" else "b"))
    pg.wait_for_selector(".lr-verbinden-fehler >> text=läuft gerade kein Unterricht")
    _bild(pg, "verbinden")
    _verbinden(pg, link)

    raum = pg.frame_locator(".lr-im-raum iframe")
    raum.locator("#name").fill("Mia")
    raum.locator("#formular button").click()
    l_.wait_for_selector(".lr-klasse >> text=Mia", timeout=6000)
    l_.locator(".lr-freigeben select:not([disabled])").wait_for()
    l_.click(".lr-freigeben .btn.primary")
    knopf = raum.locator("text=In genUt übernehmen")
    knopf.wait_for(timeout=8000)

    # Ohne Klick, aus einem anderen Fenster oder mit fremder Form passiert nichts
    pg.evaluate("window.postMessage({art: 'genut-uebernehmen', id: 'x', abruf: 'y'}, '*')")
    pg.wait_for_timeout(300)
    assert pg.text_content(".lr-raum-meldung") == "" and _projekte(zweites) == []

    knopf.click()
    pg.wait_for_selector(".lr-raum-meldung >> text=ist jetzt in deinen Projekten", timeout=30000)
    _bild(pg, "verbinden-raum")
    _kein_querscroll(pg)
    assert _projekte(zweites) == ["Test Integral"]

    # Nach einem Seitenwechsel und nach dem Neuladen ist man gleich wieder drin
    pg.click(".lr-raum-meldung a")
    pg.wait_for_selector(".projekt-kopf >> text=Test Integral")
    pg.goto(zweites + "/#/verbinden")
    raum.locator("#ich", has_text="Mia").wait_for()
    pg.click("text=Trennen")
    pg.wait_for_selector("input[name=link]")
    assert pg.input_value("input[name=link]") == link + "/"
    pg.reload()
    pg.wait_for_selector("input[name=link]")
    assert pg.locator("iframe").count() == 0


def test_im_normalen_browser_ohne_uebernehmen(gebaut, server, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, "Ada")
    l_.locator(".lr-freigeben select:not([disabled])").wait_for()
    l_.click(".lr-freigeben .btn.primary")
    a.wait_for_selector("text=Herunterladen", timeout=8000)
    assert a.locator("text=In genUt übernehmen").count() == 0
