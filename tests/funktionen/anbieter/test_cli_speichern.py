"""Abo-Programme speichern und verwalten (009-Nachtrag CLI, T039): `[cli.<k>]`, Namen über beide Tabellen, Verwaltung."""
import time
import tomllib

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.funktionen.anbieter import cli_erkennung, verbindungstest
from genut.modelle import openai_kompatibel
from genut.projekt import Projekt
from genut.server import app
from tests.fixtures.fake_openai import FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
KOPF = {"X-Genut": "1"}
START = '# Kommentar\n[modell]\nstandard = "claude_code"\nauswahl = ["claude_code", "gemini"]\n'


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text(START, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    monkeypatch.setattr(verbindungstest, "_zufallszahl", lambda: 42)
    config.laden.cache_clear()
    cli_erkennung.vergessen()
    openai_kompatibel._STUFE.clear()
    yield pfad
    verbindungstest.vergessen()
    config.laden.cache_clear()


@pytest.fixture
def client(cfg, fake_cli):
    fake_cli.antwort({"zahl": 42})
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        yield f


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def _warten(client, kennung):
    for _ in range(300):
        z = client.get(f"/api/anbieter/test/{kennung}").json()
        if z["zustand"] != "laeuft":
            return z
        time.sleep(0.05)
    raise AssertionError("Test endet nicht")


def _cli_testen(client, vorlage="codex", modell="", **extra):
    r = schreib(client, "POST", "/api/anbieter/test", json={"art": "cli", "vorlage": vorlage, "modell": modell, **extra})
    assert r.status_code == 202, r.text
    return r.json()["test"], _warten(client, r.json()["test"])


def _api_testen(client, fake, **extra):
    r = schreib(client, "POST", "/api/anbieter/test",
                json={"vorlage": "eigen", "url": fake.url, "modell": "ok", "schluessel": SCHLUESSEL, **extra})
    assert r.status_code == 202, r.text
    return r.json()["test"], _warten(client, r.json()["test"])


def _cli_einrichten(client, vorlage="codex", name=None, modell="", **extra):
    kennung, z = _cli_testen(client, vorlage, modell)
    assert z["zustand"] == "bestanden", z
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung, **({"name": name} if name else {}), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def toml(cfg):
    return tomllib.loads(cfg.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Anlegen

def test_anlegen_schreibt_cli_abschnitt_ohne_schluessel(client, cfg, tmp_path):
    antwort = _cli_einrichten(client, "codex", "Mein Codex", modell="gpt-6-luna")
    assert antwort["ki"] == "cli:codex-1" and antwort["name"] == "Mein Codex" and antwort["kennung"] == "codex-1"
    profil = toml(cfg)["cli"]["codex-1"]
    assert (profil["name"], profil["vorlage"], profil["modell"]) == ("Mein Codex", "codex", "gpt-6-luna")
    assert profil["getestet"] and "api" not in toml(cfg)
    assert not (tmp_path / ".env").exists()                           # kein Schlüssel, keine .env
    assert "# Kommentar" in cfg.read_text(encoding="utf-8")            # der Rest bleibt
    ki = client.get("/api/ki").json()
    assert [(p["ki"], p["bereit"]) for p in ki["cli_profile"]] == [("cli:codex-1", True)]


def test_anlegen_mit_leerem_modell_und_vorschlag(client, cfg):
    antwort = _cli_einrichten(client, "grok")
    assert antwort["name"] == "Grok Build" and antwort["modell"] == ""
    assert toml(cfg)["cli"]["grok-1"]["modell"] == ""
    zweites = _cli_einrichten(client, "grok")
    assert zweites["name"] == "Grok Build 2" and zweites["kennung"] == "grok-2"


def test_nicht_bestandener_test_speichert_nichts(client, cfg):
    client_antwort = {"zahl": 17}
    import json
    from pathlib import Path
    import os
    Path(os.environ["FAKE_CLI_ANTWORT"]).write_text(json.dumps(client_antwort), encoding="utf-8")
    kennung, z = _cli_testen(client, "codex")
    assert z["zustand"] == "durchgefallen"
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung, "name": "X"})
    assert (r.status_code, r.json()["detail"]) == (409, "Der Verbindungstest ist nicht bestanden")
    assert "cli" not in toml(cfg)


def test_test_nur_einmal_speicherbar(client):
    kennung, _ = _cli_testen(client)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung}).status_code == 201
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung}).status_code == 409


def test_kennung_zaehlt_ueber_beide_tabellen_und_ist_nie_vergeben(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8")
                   + '\n[api.codex-3]\nname = "Seltsam"\nurl = "http://x"\nmodell = "m"\n'
                   + '\n[cli.codex-5]\nname = "Alt"\nvorlage = "codex"\n', encoding="utf-8")
    config.laden.cache_clear()
    assert _cli_einrichten(client, "codex")["kennung"] == "codex-6"


def test_fuer_projekt_und_standard(client, cfg):
    p = Projekt.anlegen("Mein Projekt")
    k, _ = _cli_testen(client)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "projekt", "slug": p.slug})
    assert r.status_code == 201 and p.meta().modell == "cli:codex-1"
    k, _ = _cli_testen(client, "vibe")
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "standard"})
    assert r.status_code == 201 and toml(cfg)["modell"]["standard"] == "cli:vibe-1"
    assert client.get("/api/ki").json()["standard"] == "cli:vibe-1"


def test_fuer_projekt_unbekannt_verbraucht_den_test_nicht(client):
    k, _ = _cli_testen(client)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "projekt", "slug": "gibt-es-nicht"})
    assert r.status_code == 404
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k}).status_code == 201


# ---------------------------------------------------------------- Namen über beide Tabellen (vier Wege)

def test_namen_cli_anlegen_gegen_api_name(client, fake, cfg):
    k, _ = _api_testen(client, fake)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "Gemeinsam"}).status_code == 201
    k, _ = _cli_testen(client)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "GEMEINSAM"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")
    assert "cli" not in toml(cfg)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "Anders"}).status_code == 201


def test_namen_api_anlegen_gegen_cli_name(client, fake, cfg):
    _cli_einrichten(client, "codex", "Gemeinsam")
    k, _ = _api_testen(client, fake)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "gemeinsam"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")
    assert "api" not in toml(cfg)


def test_namen_cli_umbenennen_gegen_api_name(client, fake):
    k, _ = _api_testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "Mein API"})
    _cli_einrichten(client, "codex", "Mein Codex")
    r = schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "mein api"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")


def test_namen_api_umbenennen_gegen_cli_name(client, fake):
    k, _ = _api_testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "Mein API"})
    _cli_einrichten(client, "codex", "Mein Codex")
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "MEIN CODEX"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")


# ---------------------------------------------------------------- Liste

def test_liste_hat_beide_gruppen_mit_projektzahl_und_ohne_pfade(client, fake_cli):
    assert client.get("/api/anbieter/profile").json() == {"api_profile": [], "cli_profile": []}
    p = _cli_einrichten(client, "grok", "Mein Grok", modell="grok-4.7")
    Projekt.anlegen("Eins", modell=p["ki"])
    Projekt.anlegen("Zwei", modell=p["ki"])
    Projekt.anlegen("Drei", modell="gemini")
    r = client.get("/api/anbieter/profile")
    eintrag = r.json()["cli_profile"][0]
    assert eintrag == {"ki": "cli:grok-1", "kennung": "grok-1", "name": "Mein Grok", "vorlage": "grok",
                       "modell": "grok-4.7", "getestet": eintrag["getestet"], "bereit": True, "projekte": 2}
    assert eintrag["getestet"] and str(fake_cli.bin) not in r.text


# ---------------------------------------------------------------- Umbenennen, Modell wechseln, Löschen

def test_umbenennen(client, cfg):
    _cli_einrichten(client, "codex", "Eins")
    _cli_einrichten(client, "grok", "Zwei")
    r = schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "  Neuer Name  "})
    assert r.status_code == 200 and r.json() == {"ki": "cli:codex-1", "kennung": "codex-1", "name": "Neuer Name"}
    assert toml(cfg)["cli"]["codex-1"]["name"] == "Neuer Name"
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "NEUER NAME"}).status_code == 200
    r = schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "zwei"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")
    for body in ({"name": "  "}, {"name": "x" * 61}, {}, {"name": "a", "test": "b"}):
        assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json=body).status_code == 400
    assert toml(cfg)["cli"]["codex-1"]["name"] == "NEUER NAME"


def test_modell_wechseln_nur_mit_bestandenem_test_fuer_genau_dieses_profil(client, cfg, fake_cli):
    _cli_einrichten(client, "codex", modell="alt")
    _cli_einrichten(client, "codex")                                         # codex-2
    vorher = toml(cfg)["cli"]["codex-1"]
    fremd, _ = _cli_testen(client, "codex", "fremd", ziel="codex-2")
    r = schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": fremd})
    assert r.status_code == 409 and toml(cfg)["cli"]["codex-1"] == vorher         # Test eines anderen Profils
    ohne_ziel, _ = _cli_testen(client, "codex", "ohne")
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": ohne_ziel}).status_code == 409
    andere_vorlage, _ = _cli_testen(client, "grok", "x", ziel="codex-1")
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": andere_vorlage}).status_code == 409
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": "at-gibtsnicht"}).status_code == 404
    import json
    import os
    from pathlib import Path
    Path(os.environ["FAKE_CLI_ANTWORT"]).write_text(json.dumps({"zahl": 1}), encoding="utf-8")
    durch, z = _cli_testen(client, "codex", "neu", ziel="codex-1")
    assert z["zustand"] == "durchgefallen"
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": durch}).status_code == 409
    fake_cli.antwort({"zahl": 42})
    gut, z = _cli_testen(client, "codex", "neu", ziel="codex-1")
    assert z["zustand"] == "bestanden"
    r = schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": gut})
    assert r.status_code == 200 and r.json()["modell"] == "neu"
    neu = toml(cfg)["cli"]["codex-1"]
    assert (neu["modell"], neu["name"], neu["vorlage"]) == ("neu", vorher["name"], "codex") and neu["getestet"]
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": gut}).status_code == 409   # nur einmal


def test_loeschen_entfernt_den_abschnitt_und_laesst_den_rest_bytegleich(client, cfg):
    vorher = cfg.read_bytes()
    _cli_einrichten(client, "codex", "Weg damit")
    assert toml(cfg)["cli"]
    p = Projekt.anlegen("Mit Abo", modell="cli:codex-1")
    r = schreib(client, "DELETE", "/api/anbieter/cli-profile/codex-1")
    assert r.status_code == 200 and r.json() == {"projekte": 1}
    assert "cli" not in toml(cfg) and cfg.read_bytes().startswith(vorher.rstrip(b"\n"))
    assert p.meta().modell == "cli:codex-1"                                   # Projekte bleiben unverändert
    assert client.get("/api/anbieter/profile").json()["cli_profile"] == []


def test_loeschen_stellt_den_standard_um(client, cfg):
    _cli_einrichten(client, "codex", "Standard")
    schreib(client, "PUT", "/api/ki", json={"standard": "cli:codex-1"})
    assert toml(cfg)["modell"]["standard"] == "cli:codex-1"
    assert schreib(client, "DELETE", "/api/anbieter/cli-profile/codex-1").status_code == 200
    assert toml(cfg)["modell"]["standard"] == "claude_code"


def test_loeschen_waehlt_als_ersatz_ein_anderes_bereites_cli_profil(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8").replace('"claude_code", "gemini"]',
                                                         '"cli:grok-1", "claude_code"]'), encoding="utf-8")
    config.laden.cache_clear()
    _cli_einrichten(client, "grok", "Grok")
    _cli_einrichten(client, "codex", "Codex")
    schreib(client, "PUT", "/api/ki", json={"standard": "cli:codex-1"})
    schreib(client, "DELETE", "/api/anbieter/cli-profile/codex-1")
    assert toml(cfg)["modell"]["standard"] == "cli:grok-1"


def test_unbekannte_kennung_und_schreibschutz(client):
    _cli_einrichten(client, "codex")
    for methode, body in (("PATCH", {"name": "x"}), ("DELETE", None)):
        kw = {"json": body} if body is not None else {}
        assert schreib(client, methode, "/api/anbieter/cli-profile/gibt-es-nicht", **kw).status_code == 404
        assert schreib(client, methode, "/api/anbieter/cli-profile/CODEX-1", **kw).status_code in (400, 404)
        assert client.request(methode, "/api/anbieter/cli-profile/codex-1", **kw).status_code == 403
    assert client.post("/api/anbieter/profile", json={"test": "x"}).status_code == 403


def test_cli_pfade_treffen_nie_api_profile(client, fake, cfg):
    k, _ = _api_testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k})
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/eigen-1", json={"name": "x"}).status_code == 404
    assert schreib(client, "DELETE", "/api/anbieter/cli-profile/eigen-1").status_code == 404
    assert "eigen-1" in toml(cfg)["api"]
    assert schreib(client, "PATCH", "/api/anbieter/profile/codex-1", json={"name": "x"}).status_code == 404


def test_cli_test_kann_kein_api_profil_aendern_und_umgekehrt(client, fake, cfg):
    k, _ = _api_testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k})
    _cli_einrichten(client, "codex")
    cli_test, _ = _cli_testen(client, "codex", "x", ziel="eigen-1")
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": cli_test})
    assert r.status_code == 409
    api_test, _ = _api_testen(client, fake, ziel="codex-1", schluessel=None)
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"test": api_test}).status_code == 409
    assert toml(cfg)["api"]["eigen-1"]["modell"] == "ok" and toml(cfg)["cli"]["codex-1"]["modell"] == ""


def test_modul_aus_404(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[funktionen]\nanbieter = false\n", encoding="utf-8")
    config.laden.cache_clear()
    assert schreib(client, "DELETE", "/api/anbieter/cli-profile/codex-1").status_code == 404
    assert client.get("/api/anbieter/profile").status_code == 404
