"""Rolle beim ersten Start und auf der Startseite (Quickstart 8, research R12)."""
import json

import pytest

from .test_ui_raum import HANDY, _bild, _kein_querscroll, leute, server  # noqa: F401  (Fixtures)

ROLLE = "lernen"   # Standard einer Installation


@pytest.fixture
def frisch(server, projekte):  # noqa: F811
    """Wie direkt nach der Installation: kein Hinweis bestätigt, keine Schule gewählt."""
    (projekte / "zustand.json").unlink()
    (projekte / "faecher.json").unlink()
    return server


def _api(pg, pfad):
    return pg.evaluate("p => fetch('/api' + p).then(r => r.json())", pfad)


def test_erster_start_unterrichten(frisch, leute):  # noqa: F811
    pg = leute.neu(HANDY)
    pg.goto(frisch)
    pg.wait_for_selector("text=Verbinden")                       # Standard, solange nichts gewählt ist
    assert pg.locator(".lr-rolle").count() == 0                  # erst der Starthinweis
    pg.click('#hinweis [data-aktion="verstanden"]')
    pg.wait_for_selector(".lr-rolle[open]")
    assert pg.locator("#schuleDlg").count() == 0
    _kein_querscroll(pg)
    _bild(pg, "rolle")
    pg.click(".lr-rolle [data-rolle=unterrichten]")
    pg.wait_for_selector("#schuleDlg[open]")
    assert _api(pg, "/lernraum/rolle") == {"rolle": "unterrichten"}
    assert pg.locator(".lr-start").text_content() == "Unterricht starten"
    pg.reload()
    pg.wait_for_selector("#schuleDlg[open]")
    assert pg.locator(".lr-rolle").count() == 0                  # nur einmal


@pytest.mark.parametrize("weg", ["Escape", "Später"])
def test_erster_start_ohne_wahl_heisst_lernen(frisch, leute, weg):  # noqa: F811
    cfg = leute.neu()
    cfg.goto(frisch)
    cfg.click('#hinweis [data-aktion="verstanden"]')
    cfg.wait_for_selector(".lr-rolle[open]")
    if weg == "Escape":
        cfg.keyboard.press("Escape")
    else:
        cfg.get_by_role("button", name="Später", exact=True).click()
    cfg.wait_for_selector("#schuleDlg[open]")
    assert _api(cfg, "/lernraum/rolle") == {"rolle": "lernen"}


def test_bestehende_installation_ohne_frage(server, leute, projekte):  # noqa: F811
    """Starthinweis schon bestätigt: keine Frage, „Verbinden“ auf der Startseite, umstellbar in den Einstellungen."""
    zustand = json.loads((projekte / "zustand.json").read_text(encoding="utf-8"))
    zustand["tour"] = False
    (projekte / "zustand.json").write_text(json.dumps(zustand), encoding="utf-8")
    pg = leute.neu()
    pg.goto(server)
    knopf = pg.locator(".lr-start")
    knopf.wait_for()
    pg.wait_for_timeout(500)
    assert knopf.text_content() == "Verbinden" and pg.locator(".lr-rolle, #schuleDlg").count() == 0
    pg.goto(server + "/#/einstellungen/daten")
    pg.locator("select").filter(has_text="Unterrichten").select_option("unterrichten")
    pg.wait_for_function("fetch('/api/lernraum/rolle').then(r => r.json()).then(d => d.rolle === 'unterrichten')")
    pg.goto(server + "/#/")
    pg.wait_for_selector("text=Unterricht starten")
