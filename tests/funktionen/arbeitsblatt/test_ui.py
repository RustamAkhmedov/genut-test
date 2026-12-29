"""Arbeitsblatt im Browser: wählen, Vorschau, Neu mischen, Druck als PDF, 360 px hell/dunkel."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

from genut import beispiel
from tests.test_tool_ui import _api, _kein_querscroll, _tool_server
from tests.test_ui_sprache import pw  # noqa: F401  (Browser)


@pytest.fixture
def tool(tmp_path, monkeypatch):
    with _tool_server(tmp_path, monkeypatch, "-m", "uvicorn", "genut.server:app") as (basis, _, projekte):
        for p in projekte:
            _api(basis, "DELETE", f"/projekte/{p['slug']}")
        slug = _api(basis, "POST", "/beispiel")["slug"]
        yield basis, slug, tmp_path / "projekte" / slug


def _bild(pg, name):
    if ziel := os.environ.get("GENUT_BILDER"):
        pg.screenshot(path=f"{ziel}/{name}.png", full_page=True)


@pytest.mark.parametrize("breite, farbe", [(360, "light"), (360, "dark"), (1280, "light")])
def test_blatt_zusammenstellen(tool, pw, breite, farbe):  # noqa: F811
    basis, slug, ordner = tool
    pg = pw.new_context(viewport={"width": breite, "height": 900}, color_scheme=farbe).new_page()
    fehler = []
    pg.on("pageerror", lambda e: fehler.append(str(e)))
    pg.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)   # auch Verstöße gegen die CSP
    pg.goto(f"{basis}/ui/#/p/{slug}/vorschau")
    pg.locator(".stepper a", has_text="Arbeitsblatt").click()
    blatt = pg.frame_locator(".ab-vorschau iframe")
    blatt.get_by_text("Noch nichts ausgewählt").wait_for()
    drucken, mischen = pg.get_by_role("button", name="Drucken", exact=True), pg.get_by_role("button", name="Neu mischen")
    assert drucken.is_disabled() and mischen.is_disabled()

    pg.fill(".ab-auswahl input[type=text]", "1. Übung")
    pg.locator(".ab-zeile input").nth(0).check()
    pg.locator(".ab-zeile input").nth(1).check()
    pg.locator(".ab-feld", has_text="Quizfragen").get_by_role("button", name="Alle").click()
    pg.wait_for_function("!document.querySelector('.schritt-kopf .btn.primary').disabled")
    assert blatt.locator("[data-blatt]").count() == 2 and blatt.locator("[data-loesung]").count() == 2
    assert blatt.locator("[data-blatt=A] h1").inner_text() == "1. Übung" and blatt.locator("[data-blatt=A] article").count() == 10
    assert not blatt.locator("#drucken").is_visible()       # in der Vorschau druckt der Knopf der App
    _kein_querscroll(pg)
    assert pg.frames[-1].evaluate("document.documentElement.scrollWidth <= innerWidth")
    _bild(pg, f"ab-{breite}-{farbe}")

    folge = lambda: [a.get_attribute("data-id") for a in blatt.locator("[data-blatt=A] article").all()]  # noqa: E731
    vorher, start = folge(), json.loads((ordner / "arbeitsblatt.json").read_text())["startwert"]
    mischen.click()
    pg.wait_for_function("!document.querySelector('.schritt-kopf .btn.primary').disabled")
    assert json.loads((ordner / "arbeitsblatt.json").read_text())["startwert"] != start and sorted(folge()) == sorted(vorher)

    pg.locator(".ab-auswahl select").select_option("1")   # eine Gruppe: ein Blatt, eine Lösung
    blatt.locator("[data-blatt=B]").wait_for(state="detached")
    pg.wait_for_function("!document.querySelector('.schritt-kopf .btn.primary').disabled")
    assert blatt.locator("[data-blatt]").count() == 1 and blatt.locator("[data-loesung]").count() == 1
    pg.get_by_label("Lösungen mitdrucken").uncheck()
    blatt.locator("[data-loesung]").wait_for(state="detached")
    pg.wait_for_function("!document.querySelector('.schritt-kopf .btn.primary').disabled")
    assert blatt.locator("[data-blatt]").count() == 1
    _kein_querscroll(pg)
    _bild(pg, f"ab-eine-{breite}-{farbe}")

    stand = folge()
    pg.reload()                                             # Auswahl und Mischung bleiben
    blatt.locator("[data-blatt=A]").wait_for()
    assert pg.locator(".ab-auswahl select").input_value() == "1" and not pg.get_by_label("Lösungen mitdrucken").is_checked()
    assert folge() == stand and pg.locator(".ab-zeile input:checked").count() == 10
    pg.evaluate("document.querySelector('.ab-vorschau iframe').contentWindow.print = () => { window.gedruckt = true; }")
    drucken.click()
    assert pg.evaluate("window.gedruckt === true")
    assert fehler == []


def test_druck_als_pdf(tool, pw):  # noqa: F811
    """A4, jedes Blatt beginnt auf einer neuen Seite, der eigene Knopf druckt nicht mit."""
    basis, slug, ordner = tool
    d = _api(basis, "GET", f"/projekte/{slug}/arbeitsblatt")
    _api(basis, "PUT", f"/projekte/{slug}/arbeitsblatt", {"titel": "Übung 1", "aufgaben": [a["id"] for a in d["aufgaben"]],
                                                       "fragen": [q["id"] for q in d["fragen"]]})
    pg = pw.new_page()
    pg.goto(f"{basis}/api/projekte/{slug}/arbeitsblatt/druck")
    assert pg.locator("#drucken").is_visible()
    pdf = ordner / "blatt.pdf"
    pg.pdf(path=str(pdf), prefer_css_page_size=True)
    if ziel := os.environ.get("GENUT_BILDER"):
        shutil.copy(pdf, f"{ziel}/blatt.pdf")
    assert re.search(rb"/MediaBox \[0 0 59[45][.\d]* 84[12][.\d]*\]", pdf.read_bytes())
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext fehlt")
    texte = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout.split("\f")[:-1]
    koepfe = [m.group(0) for s in texte for m in [re.search(r"(Lösung )?Gruppe [AB]", s)] if m]
    assert koepfe == ["Gruppe A", "Gruppe B", "Lösung Gruppe A", "Lösung Gruppe B"]
    assert "Drucken" not in "".join(texte)
    # Bot-Runde 4: Jeder Lösungsweg bleibt samt „Ergebnis“ auf einer Seite
    loesung = "\f".join(texte).split("Lösung Gruppe A")[1].split("\f")
    je_seite = [(len(re.findall(r"^ *\d+\. ", s.split("Fragen")[0], re.M)), s.count("Ergebnis")) for s in loesung]
    assert sum(e for _, e in je_seite) == 2 * len(d["aufgaben"]) and all(titel == e for titel, e in je_seite if e), je_seite


def test_langer_loesungsweg_im_druck(tool, pw):  # noqa: F811
    """Passt ein Lösungsweg auf keine Seite, bleibt wenigstens der letzte Schritt beim Ergebnis."""
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext fehlt")
    basis, slug, ordner = tool
    roh = json.loads((ordner / "inhalt.json").read_text(encoding="utf-8"))
    a = roh["aufgaben"][0]
    pg = pw.new_page()
    pdf = ordner / "lang.pdf"
    for schritte in range(24, 44):   # irgendwo dazwischen fiele das Ergebnis allein auf die nächste Seite
        a["schritte"] = [{"titel": f"Schritt {n}", "quelle": "ki", "bloecke": [{"id": f"b-{n}", "typ": "text", "quelle": "ki", "md": "Zeile"}]} for n in range(schritte)]
        (ordner / "inhalt.json").write_text(json.dumps(roh), encoding="utf-8")
        _api(basis, "PUT", f"/projekte/{slug}/arbeitsblatt", {"titel": "", "aufgaben": [a["id"]], "fragen": []})
        pg.goto(f"{basis}/api/projekte/{slug}/arbeitsblatt/druck")
        pg.pdf(path=str(pdf), prefer_css_page_size=True)
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        seiten = [s for s in text.split("\f") if "Ergebnis" in s]
        assert len(seiten) == 2 and all(f"Schritt {schritte - 1}\n" in s for s in seiten), schritte


def test_projekt_ohne_material(tool, pw):  # noqa: F811
    basis, slug, ordner = tool
    roh = json.loads((ordner / "inhalt.json").read_text(encoding="utf-8"))
    roh["aufgaben"] = roh["quiz"] = []
    (ordner / "inhalt.json").write_text(json.dumps(roh), encoding="utf-8")
    pg = pw.new_page()
    pg.goto(f"{basis}/ui/#/p/{slug}/arbeitsblatt")
    pg.get_by_role("heading", name="Noch keine Aufgaben").wait_for()
