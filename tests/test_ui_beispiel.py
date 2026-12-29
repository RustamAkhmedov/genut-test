"""„Beispiel ansehen“ im Browser (Feature 017, US4): Knopf, Lernseite, Löschen, wieder da."""
from __future__ import annotations

import re

import pytest

from tests.test_tool_ui import _api, _kein_querscroll, _tool_server
from tests.test_ui_sprache import pw  # noqa: F401  (Browser)


@pytest.mark.parametrize("breite", [360, 1280])
def test_beispiel_ansehen_bis_zum_loeschen(tmp_path, monkeypatch, pw, breite):  # noqa: F811
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, gruppe, projekte):
        pg = pw.new_page(viewport={"width": breite, "height": 800})
        fehler = []
        pg.on("pageerror", lambda e: fehler.append(str(e)))
        pg.goto(basis + "/ui/")
        pg.wait_for_selector(".karte.projekt")
        assert pg.get_by_text("Beispiel ansehen").count() == 0   # es gibt schon Projekte
        for p in projekte:
            _api(basis, "DELETE", f"/projekte/{p['slug']}")
        pg.reload()
        knopf = pg.get_by_role("button", name="Beispiel ansehen")
        knopf.wait_for()   # auch neben einer leeren Gruppe
        assert pg.locator(".gruppe").count() >= 1
        _kein_querscroll(pg)
        knopf.click()
        seite = pg.frame_locator("#ifr")
        seite.locator("h1", has_text="Integralrechnung").first.wait_for()
        assert re.fullmatch(r"#/p/integralrechnung/vorschau", pg.evaluate("location.hash"))
        _kein_querscroll(pg)
        pg.evaluate("location.hash = '#/'")
        pg.wait_for_selector(".karte.projekt")
        assert pg.get_by_text("Beispiel ansehen").count() == 0
        pg.click(".karte.projekt h3")
        pg.click("#delBtn")
        pg.click('#dlg button[value="ja"]')
        knopf.wait_for()
        assert fehler == []
        pg.close()
