"""„Heute fällig“ im Browser: Runde per Tastatur und Klick, abwählen, fertig, Zahl auf der Startseite, 360 px hell/dunkel."""
from __future__ import annotations

import json
import os

import pytest

from genut import beispiel
from tests.test_tool_ui import _kein_querscroll, _tool_server
from tests.test_ui_sprache import pw  # noqa: F401  (Browser)


@pytest.fixture
def tool(tmp_path, monkeypatch):
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, _, projekte):
        ordner = {p["name"]: tmp_path / "projekte" / p["slug"] for p in projekte}
        roh = json.loads((beispiel.ORDNER / "de" / "inhalt.json").read_text(encoding="utf-8"))
        roh["karten"] = [{**k, "id": f"k-{i}"} for i, k in enumerate(roh["karten"][:3])]
        (ordner["Integrale"] / "inhalt.json").write_text(json.dumps(roh), encoding="utf-8")
        roh["karten"] = [{"id": "k-x", "thema_id": roh["themen"][0]["id"], "quelle": "ki", "vorne_md": "Was macht ein **Ribosom**?", "hinten_md": "Es baut Eiweiße."}]
        (ordner["Zellen"] / "inhalt.json").write_text(json.dumps(roh), encoding="utf-8")
        yield basis, ordner


def _bild(pg, name):
    if ziel := os.environ.get("GENUT_BILDER"):
        pg.screenshot(path=f"{ziel}/{name}.png", full_page=True)


@pytest.mark.parametrize("breite, farbe", [(360, "light"), (360, "dark"), (1280, "light")])
def test_runde(tool, pw, breite, farbe):  # noqa: F811
    basis, ordner = tool
    pg = pw.new_context(viewport={"width": breite, "height": 800}, color_scheme=farbe).new_page()
    fehler = []
    pg.on("pageerror", lambda e: fehler.append(str(e)))
    pg.goto(basis + "/ui/")
    start = pg.locator(".wh-start")
    start.wait_for()
    assert start.locator(".wh-zahl").inner_text() == "4"
    _kein_querscroll(pg)
    _bild(pg, f"wh-start-{breite}-{farbe}")
    start.click()

    karte = pg.locator(".wh-karte")
    karte.wait_for()
    assert pg.locator('header.kopf nav a[aria-current="page"]').inner_text() == "Heute fällig"
    assert "0 von 4 geschafft" in pg.inner_text(".wh-stand") and pg.locator(".wh-hinten").count() == 0
    _bild(pg, f"wh-vorne-{breite}-{farbe}")
    erste = karte.locator(".wh-vorne").inner_text()
    pg.click(".wh-knoepfe button")                          # umdrehen
    assert pg.evaluate("document.activeElement.className").endswith("wh-hinten")
    _kein_querscroll(pg)
    pg.get_by_role("button", name="Nicht gewusst").click()  # kommt am Ende noch einmal
    for n in (1, 2, 3):                                     # der Rest mit der Tastatur
        pg.wait_for_function("([t, n]) => document.querySelector('.wh-vorne').innerText !== t || n > 1", arg=[erste, n])
        pg.wait_for_selector(".wh-hinten", state="detached")
        pg.keyboard.press("2")                              # vor dem Umdrehen zählt nichts
        pg.keyboard.press("Space")
        pg.wait_for_selector(".wh-hinten")
        if n == 2:
            _kein_querscroll(pg)
            assert pg.locator(".wh-karte svg use").count() > 0
            _bild(pg, f"wh-hinten-{breite}-{farbe}")
        pg.keyboard.press("2")
        pg.wait_for_function("n => document.querySelector('.wh-stand').innerText.includes(`${n} von 4`)", arg=n)
    assert karte.locator(".wh-vorne").inner_text() == erste and karte.locator(".chip").inner_text() == "noch einmal"
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".wh-hinten")
    pg.keyboard.press("2")
    pg.wait_for_selector(".leer")
    assert "Für heute fertig" in pg.inner_text(".leer h2") and "Die nächsten Karten kommen am" in pg.inner_text(".leer p")
    _kein_querscroll(pg)
    _bild(pg, f"wh-fertig-{breite}-{farbe}")
    karten = json.loads((ordner["Integrale"] / "wiederholung.json").read_text())["karten"] | \
        json.loads((ordner["Zellen"] / "wiederholung.json").read_text())["karten"]
    assert sorted(e["stufe"] for e in karten.values()) == [0, 1, 1, 1]

    pg.evaluate("location.hash = '#/'")
    pg.wait_for_selector(".karte.projekt")
    pg.wait_for_load_state("networkidle")
    assert start.count() == 0                               # nichts mehr fällig
    assert fehler == []


def test_projekt_abwaehlen(tool, pw):  # noqa: F811
    basis, _ = tool
    pg = pw.new_page()
    pg.goto(basis + "/ui/#/wiederholung")
    pg.wait_for_selector(".wh-karte")
    pg.click(".wh-projekte summary")
    pg.get_by_role("checkbox", name="Integrale").uncheck()
    pg.wait_for_function("document.querySelector('.wh-stand').innerText.includes('0 von 1')")
    assert "Ribosom" in pg.inner_text(".wh-vorne") and "1 von 2" in pg.inner_text(".wh-projekte summary")
    pg.keyboard.press("Space")                              # Fokus ist auf dem Haken: dreht keine Karte um
    pg.wait_for_function("document.querySelector('.wh-stand').innerText.includes('0 von 4')")
    assert pg.locator(".wh-hinten").count() == 0
    pg.get_by_role("checkbox", name="Integrale").uncheck()
    pg.wait_for_function("document.querySelector('.wh-stand').innerText.includes('0 von 1')")
    pg.get_by_role("checkbox", name="Zellen").uncheck()
    pg.wait_for_selector(".leer")
    assert "Alle Projekte abgewählt" in pg.inner_text(".leer h2")


def test_offenes_fenster_zeigt_die_neue_zahl(tool, pw):  # noqa: F811
    """Bot-Runde 5: In einem Fenster gelernt, im anderen blieb auf der Startseite die alte Zahl stehen."""
    basis, _ = tool
    ctx = pw.new_context()
    start, lernen = ctx.new_page(), ctx.new_page()
    start.goto(basis + "/ui/")
    assert start.locator(".wh-start .wh-zahl").inner_text() == "4"
    lernen.goto(basis + "/ui/#/wiederholung")
    lernen.wait_for_selector(".wh-karte")
    lernen.keyboard.press("Space")
    with lernen.expect_response(lambda r: r.request.method == "POST" and "/wiederholung/" in r.url):
        lernen.keyboard.press("2")
    start.evaluate("window.dispatchEvent(new Event('focus'))")
    start.wait_for_function("document.querySelector('.wh-start .wh-zahl')?.innerText === '3'")
    assert start.locator(".wh-start").count() == 1
