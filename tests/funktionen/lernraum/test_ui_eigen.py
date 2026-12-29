"""Eigene Adresse im Browser: einrichten, testen, starten, ausweichen, entfernen (Feature 019). Tunnel ist die Attrappe."""
import json
import time
from pathlib import Path

import httpx
import pytest

from .hilfen import freier_port, geraet, schluessel
from .test_spuren import _treffer
from .test_ui_raum import HANDY, LAPTOP, _bild, _kein_querscroll, genut_server, leute, server  # noqa: F401

KEY = schluessel()
KARTE = ".lr-eigen"


@pytest.fixture
def ports(monkeypatch):
    aussen, port = freier_port(), freier_port()
    monkeypatch.setenv("GENUT_ATTRAPPE_EIGEN", f"{aussen}:{port}")
    monkeypatch.delenv("GENUT_LERNRAUM_TOKEN", raising=False)
    return aussen, port


def test_karte_nur_beim_unterrichten(server, leute):  # noqa: F811
    """Rustam, 2026-12-29: Lernende brauchen die Karte nie. Umschalten wirkt sofort."""
    pg = leute.neu(LAPTOP)
    pg.goto(server + "/#/einstellungen/daten")
    wahl = pg.locator("[id='einst-app.rolle']")
    wahl.wait_for()
    pg.wait_for_timeout(500)
    zeigt = wahl.input_value() == "unterrichten"
    assert pg.locator(KARTE).count() == int(zeigt)
    wahl.select_option("unterrichten")
    pg.wait_for_selector(KARTE)
    wahl.select_option("lernen")
    pg.wait_for_selector(KARTE, state="detached")


def test_einrichten_testen_starten(tmp_path, projekte, leute, ports, monkeypatch):  # noqa: F811
    aussen, port = ports
    verhalten = tmp_path / "verhalten"
    verhalten.write_text("gut")
    monkeypatch.setenv("GENUT_ATTRAPPE_DATEI", str(verhalten))
    with genut_server(tmp_path, projekte) as basis:
        zustand = json.loads((projekte / "zustand.json").read_text(encoding="utf-8"))
        zustand["hinweise"].pop("lernraum_eigen", None)
        (projekte / "zustand.json").write_text(json.dumps(zustand), encoding="utf-8")
        l_ = leute.neu(LAPTOP)
        l_.goto(basis + "/#/unterricht")
        l_.wait_for_selector(".lr-wege")
        assert l_.locator(".lr-wege .block").count() == 2                # ohne Eintrag wie bisher

        l_.goto(basis + "/#/einstellungen/daten")
        l_.wait_for_selector(KARTE)
        assert "Noch nicht mit einer echten Domain getestet" in l_.text_content(KARTE)
        l_.click(f"{KARTE} >> text=Eigene Adresse einrichten")
        l_.fill("input[name=adresse]", "drucker.local")
        l_.fill("input[name=schluessel]", f"cloudflared.exe service install {KEY}")
        l_.fill("input[name=port]", str(port))
        assert f"http://localhost:{port}" in l_.text_content(KARTE)
        l_.click(f"{KARTE} button[type=submit]")
        l_.click("#hinweis >> text=Verstanden")
        l_.wait_for_selector(".lr-eigen-status.fehler >> text=keine Adresse einer eigenen Domain")
        _bild(l_, "eigen-formular")
        l_.fill("input[name=adresse]", "https://unterricht.schule.at/")
        l_.click(f"{KARTE} button[type=submit]")
        l_.wait_for_selector(f"{KARTE} >> text=Eingetragen: https://unterricht.schule.at")
        assert KEY not in l_.content()

        l_.click(f"{KARTE} >> text=Testen")
        l_.wait_for_selector(".lr-eigen-status.gut")
        _bild(l_, "eigen-getestet")
        verhalten.write_text("schluessel_falsch")
        l_.click(f"{KARTE} >> role=button[name='Testen']")
        l_.wait_for_selector(".lr-eigen-status.fehler >> text=nimmt den Schlüssel nicht an")

        # Starten scheitert: Grund und beide anderen Wege, der Gratis-Tunnel geht
        l_.goto(basis + "/#/unterricht")
        l_.click(".lr-wege .btn.primary")
        l_.wait_for_selector(".lr-fehler >> text=nimmt den Schlüssel nicht an")
        assert "eigene Adresse klappt" in l_.text_content("h1") and l_.locator(".lr-wege .block").count() == 3
        _bild(l_, "eigen-klappt-nicht")
        verhalten.write_text("gut")
        l_.click("text=Mit dem Gratis-Tunnel starten")
        l_.wait_for_selector(".lr-link")
        assert not l_.input_value(".lr-link").startswith(f"http://127.0.0.1:{aussen}/")
        l_.click("text=Unterricht beenden")
        l_.click("#dlg >> button[value=ja]")

        # Zwei Gruppen nacheinander: gleiche Adresse, anderer Link
        links = []
        for name in ("Anna", "Ben"):
            l_.wait_for_selector(".lr-wege")
            _bild(l_, "eigen-start")
            l_.click(".lr-wege .btn.primary")
            l_.wait_for_selector(".lr-link")
            links.append(l_.input_value(".lr-link"))
            leute.schueler(links[-1], name)
            l_.click("text=Unterricht beenden")
            l_.click("#dlg >> button[value=ja]")
        assert all(x.startswith(f"http://127.0.0.1:{aussen}/r/") for x in links) and links[0] != links[1]

        l_.wait_for_selector(".lr-wege")                                 # solange der Raum zugeht, ändert sich nichts
        l_.goto(basis + "/#/einstellungen/daten")
        l_.click(f"{KARTE} >> text=Entfernen")
        l_.click("#dlg >> button[value=ja]")
        l_.wait_for_selector(f"{KARTE} >> text=Eigene Adresse einrichten")
        assert KEY not in (tmp_path / ".env").read_text(encoding="utf-8")


def test_am_handy_und_verbinden(server, leute):  # noqa: F811
    pg = leute.neu(HANDY)
    pg.goto(server + "/#/einstellungen/daten")
    pg.click(f"{KARTE} >> text=Eigene Adresse einrichten")
    pg.locator(KARTE).scroll_into_view_if_needed()
    _kein_querscroll(pg)
    _bild(pg, "eigen-handy")
    pg.goto(server + "/#/verbinden")
    pg.fill("input[name=link]", "https://unterricht.schule.at/r/" + "a" * 32)   # der Name zeigt ins eigene Netz
    pg.click(".lr-verbinden form button")
    pg.wait_for_selector(".lr-verbinden-fehler >> text=führt nicht zu Cloudflare")


@pytest.mark.parametrize("ende", ["beenden", "abgeschossen"])
def test_schluessel_steht_nur_in_env(ende, tmp_path, projekte, ports, monkeypatch):
    """Auch nicht im Protokoll, in der Ausgabe des Servers, im Temp-Ordner oder in `config.toml`."""
    seit, temp, prozess = time.time() - 1, tmp_path / "temp", []
    temp.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp))
    with open(tmp_path / "ausgabe.log", "wb") as aus, genut_server(tmp_path, projekte, ausgabe=aus, prozess=prozess) as basis:
        c = httpx.Client(base_url=basis + "/api/lernraum", headers={"X-Genut": "1"}, timeout=20)

        def bis(bedingung):
            frist = time.monotonic() + 15
            while not (wert := bedingung()):
                assert time.monotonic() < frist
                time.sleep(0.05)
            return wert
        c.put("/eigen", json={"adresse": "unterricht.schule.at", "port": ports[1], "schluessel": KEY}).raise_for_status()
        c.put("/eigen", json={"adresse": KEY, "port": KEY, "schluessel": [KEY]})
        c.post("/eigen/testen").raise_for_status()
        assert bis(lambda: (t := c.get("/eigen").json()["test"])["zustand"] != "laeuft" and t)["zustand"] == "gut"
        c.post("/starten", json={"weg": "eigen"}).raise_for_status()
        raum = bis(lambda: (r := c.get("/stand").json()["raum"]) and r["zustand"] == "offen" and r)
        httpx.post(raum["link"] + "/beitreten", json={"name": "Anna", "geraet": geraet()}).raise_for_status()
        if ende == "beenden":
            c.post("/beenden").raise_for_status()
        else:
            prozess[0].kill()
            prozess[0].wait(12)
    geheim = json.dumps(KEY)[1:-1]
    assert [Path(p).name for p, _ in _treffer(tmp_path, seit, geheim)] == [".env"]
