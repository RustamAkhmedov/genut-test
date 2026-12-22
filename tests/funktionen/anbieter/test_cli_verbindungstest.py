"""Verbindungstest für Abo-Programme (009-Nachtrag CLI, T038): ein Aufruf über denselben Adapter wie die Pipeline."""
import time

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.funktionen.anbieter import cli_erkennung, verbindungstest
from genut.server import app

KOPF = {"X-Genut": "1"}


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code"]\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    monkeypatch.setattr(verbindungstest, "_zufallszahl", lambda: 42)
    config.laden.cache_clear()
    cli_erkennung.vergessen()
    yield pfad
    verbindungstest.vergessen()
    cli_erkennung.vergessen()
    config.laden.cache_clear()


@pytest.fixture
def client(cfg):
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def _starten(client, vorlage="codex", **extra):
    r = schreib(client, "POST", "/api/anbieter/test", json={"art": "cli", "vorlage": vorlage, "modell": "", **extra})
    assert r.status_code == 202, r.text
    return r.json()["test"]


def _warten(client, kennung):
    for _ in range(300):
        z = client.get(f"/api/anbieter/test/{kennung}").json()
        if z["zustand"] != "laeuft":
            return z
        time.sleep(0.05)
    raise AssertionError("Test endet nicht")


def _testen(client, vorlage="codex", **extra):
    kennung = _starten(client, vorlage, **extra)
    return kennung, _warten(client, kennung)


def _punkte(z):
    return {p["name"]: (p["zustand"], p["grund"]) for p in z["punkte"]}


@pytest.mark.parametrize("vorlage", ["codex", "grok", "vibe"])
def test_bestanden(client, fake_cli, vorlage):
    fake_cli.antwort({"zahl": 42})
    _, z = _testen(client, vorlage)
    assert z["zustand"] == "bestanden", z
    assert [p["name"] for p in z["punkte"]] == ["programm", "bild", "json"]
    assert all(p["zustand"] == "ok" for p in z["punkte"])
    assert len(fake_cli.aufrufe(vorlage)) == 1            # genau ein Aufruf, der Statusbefehl zählt nicht


def test_vorschlag_name_ist_der_programmname(client, fake_cli):
    fake_cli.antwort({"zahl": 42})
    _, z = _testen(client, "grok")
    assert z["vorschlag_name"] == "Grok Build"
    _, z = _testen(client, "codex", modell="gpt-6-luna")
    assert z["vorschlag_name"] == "Codex gpt-6-luna"


def test_modell_wird_ans_programm_gegeben(client, fake_cli):
    fake_cli.antwort({"zahl": 42})
    _, z = _testen(client, "codex", modell="gpt-6-luna")
    assert z["zustand"] == "bestanden"
    argv = fake_cli.aufrufe("codex")[0]["argv"]
    assert argv[argv.index("-m") + 1] == "gpt-6-luna"


def test_falsche_zahl_faellt_im_punkt_bild_durch(client, fake_cli):
    fake_cli.antwort({"zahl": 17})
    _, z = _testen(client, "codex")
    assert z["zustand"] == "durchgefallen"
    p = _punkte(z)
    assert p["programm"][0] == "ok" and p["bild"][0] == "fehler" and "keine Bilder" in p["bild"][1]
    assert p["json"][0] == "wartet"


def test_kein_json_faellt_im_punkt_json_durch(client, fake_cli):
    fake_cli.antwort("Das Bild zeigt eine Zahl, aber ich antworte nur mit Text.")
    _, z = _testen(client, "grok")
    assert z["zustand"] == "durchgefallen"
    p = _punkte(z)
    assert p["bild"][0] == "ok" and p["json"][0] == "fehler" and "Format" in p["json"][1]


def test_json_ohne_zahl_faellt_im_punkt_json_durch(client, fake_cli):
    fake_cli.antwort({"wert": 42})
    _, z = _testen(client, "vibe")
    p = _punkte(z)
    assert z["zustand"] == "durchgefallen" and p["json"][0] == "fehler" and "Format" in p["json"][1]


def test_nicht_angemeldet_faellt_im_punkt_programm_durch_ohne_aufruf(client, fake_cli):
    fake_cli.angemeldet("codex", False)
    _, z = _testen(client, "codex")
    p = _punkte(z)
    assert z["zustand"] == "durchgefallen"
    assert p["programm"] == ("fehler", "Codex ist nicht angemeldet.")
    assert p["bild"][0] == "wartet" and fake_cli.aufrufe("codex") == []


def test_grok_ohne_anmeldedatei_ebenso(client, fake_cli):
    fake_cli.angemeldet("grok", False)
    _, z = _testen(client, "grok")
    assert _punkte(z)["programm"] == ("fehler", "Grok Build ist nicht angemeldet.") and fake_cli.aufrufe("grok") == []


def test_programm_fehlt(client, fake_cli, monkeypatch, tmp_path):
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "heim"))
    monkeypatch.delenv("APPDATA", raising=False)
    _, z = _testen(client, "vibe")
    assert _punkte(z)["programm"] == ("fehler", "Das Programm für Mistral Vibe wurde nicht gefunden.")


def test_hooks_aktiv_faellt_im_punkt_programm_durch(client, fake_cli):
    fake_cli.setze(modus="hooks_aktiv")
    _, z = _testen(client, "grok")
    p = _punkte(z)
    assert z["zustand"] == "durchgefallen" and p["programm"][0] == "fehler"
    assert "nicht abschalten" in p["programm"][1] and fake_cli.aufrufe("grok") == []


def test_vibe_hooks_datei_faellt_im_punkt_programm_durch(client, fake_cli):
    (fake_cli.home / ".vibe").mkdir(parents=True, exist_ok=True)
    (fake_cli.home / ".vibe" / "hooks.toml").write_text("", encoding="utf-8")
    _, z = _testen(client, "vibe")
    assert _punkte(z)["programm"][0] == "fehler" and fake_cli.aufrufe("vibe") == []


@pytest.mark.parametrize("modus, titel", [("limit", "Das Tageslimit von Codex"), ("ueberlastet", "überlastet")])
def test_fehler_des_programms_stehen_im_punkt_bild_als_titel(client, fake_cli, modus, titel):
    fake_cli.setze(modus=modus)
    _, z = _testen(client, "codex")
    p = _punkte(z)
    assert p["programm"][0] == "ok" and p["bild"][0] == "fehler" and titel in p["bild"][1]
    assert "usage limit" not in p["bild"][1].lower()                 # nie der Originaltext des Programms


def test_zeitlimit_je_punkt(client, fake_cli, monkeypatch):
    from genut.modelle import cli_programm
    monkeypatch.setattr(cli_programm, "ZEITLIMIT", 1)
    fake_cli.setze(modus="langsam")
    t0 = time.monotonic()
    _, z = _testen(client, "codex")
    assert time.monotonic() - t0 < 20
    assert z["zustand"] == "durchgefallen" and "zu lange" in _punkte(z)["bild"][1]
    assert fake_cli.kind_pids() == [] or all(not _lebt(pid) for pid in fake_cli.kind_pids())


def _lebt(pid: int) -> bool:
    import os
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


@pytest.mark.skipif(__import__("os").name == "nt", reason="Prozessbaum-Abbruch: POSIX")
def test_abbrechen_beendet_den_prozess_schnell(client, fake_cli):
    fake_cli.setze(modus="langsam")
    kennung = _starten(client, "codex")
    for _ in range(100):                                       # warten, bis das Programm läuft
        if fake_cli.kind_pids():
            break
        time.sleep(0.05)
    t0 = time.monotonic()
    r = schreib(client, "POST", f"/api/anbieter/test/{kennung}/abbrechen")
    assert r.status_code == 200
    z = _warten(client, kennung)
    assert z["zustand"] == "abgebrochen" and time.monotonic() - t0 < 5
    assert all(p["zustand"] != "laeuft" for p in z["punkte"])
    assert all(not _lebt(pid) for pid in fake_cli.kind_pids())


def test_hoechstens_ein_test_gleichzeitig(client, fake_cli):
    fake_cli.setze(modus="langsam")
    kennung = _starten(client, "codex")
    r = schreib(client, "POST", "/api/anbieter/test", json={"art": "cli", "vorlage": "grok", "modell": ""})
    assert r.status_code == 409
    schreib(client, "POST", f"/api/anbieter/test/{kennung}/abbrechen")
    _warten(client, kennung)


def test_temp_ordner_sind_danach_weg(client, fake_cli, tmp_path, monkeypatch):
    import tempfile
    from pathlib import Path
    # eigenes Temp-Verzeichnis, sonst sieht der Test die genut-*-Ordner anderer Tests (pytest-xdist: parallele Worker)
    eigenes = tmp_path / "tmp"
    eigenes.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(eigenes))
    fake_cli.antwort({"zahl": 42})
    _testen(client, "codex")
    assert list(eigenes.glob("genut-*")) == []


def test_ungueltige_angaben(client, fake_cli):
    for body in ({"art": "cli", "vorlage": "gibt-es-nicht", "modell": ""},
                 {"art": "cli", "modell": ""},
                 {"art": "cli", "vorlage": "codex", "modell": "a b"},
                 {"art": "cli", "vorlage": "codex", "modell": "x" * 201},
                 {"art": "cli", "vorlage": "codex", "modell": 5},
                 {"art": "foo", "vorlage": "codex", "modell": ""}):
        r = schreib(client, "POST", "/api/anbieter/test", json=body)
        assert r.status_code == 400, (body, r.text)
    assert schreib(client, "POST", "/api/anbieter/test", json={"art": "cli", "vorlage": "codex", "modell": ""}).status_code == 202


def test_ohne_schreibschutz_kopfzeile_abgelehnt(client, fake_cli):
    r = client.post("/api/anbieter/test", json={"art": "cli", "vorlage": "codex", "modell": ""})
    assert r.status_code in (400, 403)


def test_zustand_enthaelt_keine_pfade(client, fake_cli):
    fake_cli.antwort({"zahl": 42})
    kennung, z = _testen(client, "codex")
    roh = str(z)
    assert str(fake_cli.bin) not in roh and "genut-cli-" not in roh


def test_api_tests_laufen_weiter_ohne_art(client):
    """Ohne `art` (alte Oberfläche) gilt „api“: der Body wird wie bisher geprüft."""
    r = schreib(client, "POST", "/api/anbieter/test", json={"vorlage": "gibt-es-nicht", "url": "x", "modell": "m"})
    assert r.status_code == 400 and "Anbieter" in r.json()["detail"]


def test_entnehmen_gibt_art_cli_und_modell(client, fake_cli):
    fake_cli.antwort({"zahl": 42})
    kennung, z = _testen(client, "codex", modell="gpt-6-luna")
    werte = verbindungstest.entnehmen(kennung)
    assert werte["art"] == "cli" and werte["vorlage"] == "codex" and werte["modell"] == "gpt-6-luna"
    assert werte["schluessel"] is None and werte["getestet"]
    assert verbindungstest.entnehmen(kennung) is None        # nur einmal


def test_ziel_wird_gemerkt(client, fake_cli):
    fake_cli.antwort({"zahl": 42})
    kennung, _ = _testen(client, "codex", ziel="codex-1")
    assert verbindungstest.ziel_von(kennung) == "codex-1"
