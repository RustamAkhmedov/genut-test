"""`/api/ki`, `PUT /api/ki`, Projekt-PATCH und Modelltest mit API-Profilen (009 T012)."""
import json

import pytest
from fastapi.testclient import TestClient

from genut import config, env_datei
from genut.modelle import openai_kompatibel
from genut.projekt import Projekt
from genut.server import app
from tests.fixtures.fake_openai import FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
KOPF = {"X-Genut": "1", "Host": "127.0.0.1:80"}

CONFIG = """\
[modell]
standard = "claude_code"
auswahl = ["claude_code", "gemini", "ollama"]

[api.openai-1]
name = "OpenAI gpt-6-luna"
vorlage = "openai"
url = "https://api.openai.com/v1"
modell = "gpt-6-luna"

[api.eigen-1]
name = "Mein Server"
vorlage = "eigen"
url = "http://localhost:9/v1"
modell = "m"
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    monkeypatch.delenv("GENUT_API_OPENAI_1_KEY", raising=False)
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


@pytest.fixture
def client(cfg):
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"X-Genut": "1"})


def test_ki_liefert_api_profile_ohne_adresse_und_schluessel(client):
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", SCHLUESSEL)
    daten = client.get("/api/ki").json()
    assert daten["api_profile"] == [
        {"ki": "api:openai-1", "kennung": "openai-1", "name": "OpenAI gpt-6-luna", "vorlage": "openai",
         "modell": "gpt-6-luna", "bereit": True},
        {"ki": "api:eigen-1", "kennung": "eigen-1", "name": "Mein Server", "vorlage": "eigen",
         "modell": "m", "bereit": True}]
    assert daten["anbieter"] is True and "anbieter" in daten["module"]
    roh = json.dumps(daten)
    assert SCHLUESSEL not in roh and "api.openai.com" not in roh and "localhost:9" not in roh
    assert daten["standard"] == "claude_code"


def test_ki_nicht_bereit_ohne_schluessel(client):
    bereit = {p["kennung"]: p["bereit"] for p in client.get("/api/ki").json()["api_profile"]}
    assert bereit == {"openai-1": False, "eigen-1": True}


def test_ki_ohne_api_profile(client, cfg):
    cfg.write_text(CONFIG.split("[api.")[0], encoding="utf-8")
    config.laden.cache_clear()
    daten = client.get("/api/ki").json()
    assert daten["api_profile"] == [] and daten["anbieter"] is True


def test_anbieter_false_wenn_modul_aus(client, cfg):
    cfg.write_text(CONFIG + "\n[funktionen]\nanbieter = false\n", encoding="utf-8")
    config.laden.cache_clear()
    daten = client.get("/api/ki").json()
    assert daten["anbieter"] is False and "anbieter" not in daten["module"]
    assert [p["kennung"] for p in daten["api_profile"]] == ["openai-1", "eigen-1"]   # Profile bleiben nutzbar


def test_put_ki_mit_bereitem_profil(client, cfg):
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", SCHLUESSEL)
    r = client.put("/api/ki", json={"standard": "api:openai-1"})
    assert r.status_code == 200 and r.json()["standard"] == "api:openai-1"
    assert 'standard = "api:openai-1"' in cfg.read_text(encoding="utf-8")


def test_put_ki_mit_fehlendem_und_schluessellosem_profil(client, cfg):
    r = client.put("/api/ki", json={"standard": "api:gibt-es-nicht"})
    assert (r.status_code, r.json()["detail"]) == (400, "Dieses API-Profil gibt es nicht (mehr)")
    r = client.put("/api/ki", json={"standard": "api:openai-1"})
    assert (r.status_code, r.json()["detail"]) == (400, "Dieses API-Profil hat keinen Schlüssel")
    assert client.put("/api/ki", json={"standard": "api:../x"}).status_code == 400
    assert client.put("/api/ki", json={"standard": "foo"}).status_code == 400
    assert 'standard = "claude_code"' in cfg.read_text(encoding="utf-8")


def test_patch_projekt(client):
    p = Projekt.anlegen("Mit API")
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", SCHLUESSEL)
    r = client.patch(f"/api/projekte/{p.slug}", json={"modell": "api:openai-1"})
    assert r.status_code == 200 and p.meta().modell == "api:openai-1"
    assert client.patch(f"/api/projekte/{p.slug}", json={"modell": "api:gibt-es-nicht"}).status_code == 400
    assert client.patch(f"/api/projekte/{p.slug}", json={"modell": "foo"}).status_code == 400
    assert p.meta().modell == "api:openai-1"


def test_patch_projekt_darf_auf_fehlendes_profil_zeigen_aber_keines_neu_waehlen(client):
    p = Projekt.anlegen("Kopiert")
    m = p.meta()
    m.modell = "api:weg-1"
    p.meta_speichern(m)
    r = client.patch(f"/api/projekte/{p.slug}", json={"name": "Neuer Name", "modell": "api:weg-1"})
    assert r.status_code == 200 and p.meta().modell == "api:weg-1" and p.meta().name == "Neuer Name"
    assert client.patch(f"/api/projekte/{p.slug}", json={"modell": "api:weg-2"}).status_code == 400
    assert client.patch(f"/api/projekte/{p.slug}", json={"modell": "gemini"}).status_code == 200


def test_projekt_neu_mit_api_modell(client):
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", SCHLUESSEL)
    r = client.post("/api/projekte", json={"name": "Neu", "modell": "api:openai-1"})
    assert r.status_code == 200 and r.json()["modell"] == "api:openai-1"
    assert client.post("/api/projekte", json={"name": "Neu2", "modell": "api:weg-1"}).status_code == 400


def test_modelltest_mit_api_profil(client, cfg, monkeypatch):
    openai_kompatibel._STUFE.clear()
    with FakeAnbieter() as fake:
        cfg.write_text(CONFIG.replace("http://localhost:9/v1", fake.url).replace('modell = "m"', 'modell = "ok"'),
                       encoding="utf-8")
        config.laden.cache_clear()
        r = client.post("/api/modelle/api:eigen-1/test")
        assert r.json() == {"ok": True, "antwort": "OK"}


def test_modelltest_fehler_zeigt_titel_nie_den_originaltext(client, cfg):
    with FakeAnbieter() as fake:
        cfg.write_text(CONFIG.replace("http://localhost:9/v1", fake.url).replace('modell = "m"', 'modell = "ok"'),
                       encoding="utf-8")
        config.laden.cache_clear()
        fake.stoerung(402, text=f"kein Guthaben für {SCHLUESSEL}")
        r = client.post("/api/modelle/api:eigen-1/test").json()
        assert r == {"ok": False, "fehler": "Das Guthaben bei Mein Server ist aufgebraucht."}
        assert SCHLUESSEL not in json.dumps(r)
    r = client.post("/api/modelle/api:gibt-es-nicht/test").json()
    assert r["ok"] is False and r["fehler"] == "Das API-Profil dieses Projekts gibt es nicht mehr."
    assert client.post("/api/modelle/foo/test").json()["ok"] is False


# ---------------------------------------------------------------- CLI-Profile (009-Nachtrag, T036)

CLI_CONFIG = """
[cli.codex-1]
name = "Codex"
vorlage = "codex"

[cli.grok-1]
name = "Grok"
vorlage = "grok"
modell = "grok-4.7"
"""


@pytest.fixture
def cli_client(client, cfg, fake_cli):
    cfg.write_text(CONFIG + CLI_CONFIG, encoding="utf-8")
    config.laden.cache_clear()
    return client


def _ohne_programme(monkeypatch, tmp_path):
    leer = tmp_path / "leer"
    leer.mkdir(exist_ok=True)
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "heim"))
    monkeypatch.delenv("APPDATA", raising=False)


def test_ki_liefert_cli_profile_ohne_pfade(cli_client):
    daten = cli_client.get("/api/ki").json()
    assert daten["cli_profile"] == [
        {"ki": "cli:codex-1", "kennung": "codex-1", "name": "Codex", "vorlage": "codex", "modell": "", "bereit": True},
        {"ki": "cli:grok-1", "kennung": "grok-1", "name": "Grok", "vorlage": "grok", "modell": "grok-4.7",
         "bereit": True}]
    assert "fake-bin" not in json.dumps(daten)               # keine Pfade
    assert [p["kennung"] for p in daten["api_profile"]] == ["openai-1", "eigen-1"]   # API-Profile unverändert


def test_ki_cli_profil_nicht_bereit_wenn_programm_fehlt(cli_client, monkeypatch, tmp_path):
    _ohne_programme(monkeypatch, tmp_path)
    assert {p["kennung"]: p["bereit"] for p in cli_client.get("/api/ki").json()["cli_profile"]} == {
        "codex-1": False, "grok-1": False}


def test_ki_ohne_cli_profile(client):
    assert client.get("/api/ki").json()["cli_profile"] == []


def test_put_ki_mit_cli_profil(cli_client, cfg, monkeypatch, tmp_path):
    r = cli_client.put("/api/ki", json={"standard": "cli:codex-1"})
    assert r.status_code == 200 and r.json()["standard"] == "cli:codex-1"
    assert 'standard = "cli:codex-1"' in cfg.read_text(encoding="utf-8")
    cfg_vorher = cfg.read_text(encoding="utf-8")
    r = cli_client.put("/api/ki", json={"standard": "cli:gibt-es-nicht"})
    assert (r.status_code, r.json()["detail"]) == (400, "Dieses Profil gibt es nicht (mehr)")
    for falsch in ("cli:A_B", "cli:../x", "cli:"):
        assert cli_client.put("/api/ki", json={"standard": falsch}).status_code == 400
    _ohne_programme(monkeypatch, tmp_path)
    r = cli_client.put("/api/ki", json={"standard": "cli:grok-1"})
    assert (r.status_code, r.json()["detail"]) == (400, "Das Programm dieses Profils wurde nicht gefunden")
    assert cfg.read_text(encoding="utf-8") == cfg_vorher


def test_patch_projekt_mit_cli_profil(cli_client, monkeypatch, tmp_path):
    p = Projekt.anlegen("Mit Abo")
    assert cli_client.patch(f"/api/projekte/{p.slug}", json={"modell": "cli:codex-1"}).status_code == 200
    assert p.meta().modell == "cli:codex-1"
    assert cli_client.patch(f"/api/projekte/{p.slug}", json={"modell": "cli:gibt-es-nicht"}).status_code == 400
    assert cli_client.patch(f"/api/projekte/{p.slug}", json={"modell": "cli:A_B"}).status_code == 400
    assert p.meta().modell == "cli:codex-1"
    # ein Projekt darf auf ein fehlendes Profil zeigen (Austausch, 007), aber keines neu wählen
    m = p.meta()
    m.modell = "cli:weg-1"
    p.meta_speichern(m)
    r = cli_client.patch(f"/api/projekte/{p.slug}", json={"name": "Anders", "modell": "cli:weg-1"})
    assert r.status_code == 200 and p.meta().modell == "cli:weg-1"
    assert cli_client.patch(f"/api/projekte/{p.slug}", json={"modell": "cli:weg-2"}).status_code == 400
    _ohne_programme(monkeypatch, tmp_path)
    assert cli_client.patch(f"/api/projekte/{p.slug}", json={"modell": "cli:grok-1"}).status_code == 400


def test_projekt_neu_mit_cli_modell(cli_client):
    r = cli_client.post("/api/projekte", json={"name": "Neu", "modell": "cli:grok-1"})
    assert r.status_code == 200 and r.json()["modell"] == "cli:grok-1"
    assert cli_client.post("/api/projekte", json={"name": "Neu2", "modell": "cli:weg-1"}).status_code == 400


def _job(client, slug, art, **extra):
    return client.post(f"/api/projekte/{slug}/jobs", json={"art": art, **extra}, headers=KOPF)


@pytest.mark.parametrize("art, extra", [("transkribieren", {}), ("generieren", {}), ("korrektur", {}),
                                         ("ergaenzen", {"dateien": ["001.jpg"]})])
def test_job_start_409_wenn_cli_profil_fehlt_oder_programm_fehlt(cli_client, monkeypatch, tmp_path, art, extra):
    p = Projekt.anlegen("Abo-Projekt")
    m = p.meta()
    m.modell = "cli:weg-1"
    p.meta_speichern(m)
    r = _job(cli_client, p.slug, art, **extra)
    assert r.status_code == 409 and "Profil" in r.json()["detail"]
    m.modell = "cli:codex-1"
    p.meta_speichern(m)
    _ohne_programme(monkeypatch, tmp_path)
    r = _job(cli_client, p.slug, art, **extra)
    assert r.status_code == 409 and "Programm" in r.json()["detail"]


def test_modelltest_mit_cli_profil(cli_client, fake_cli):
    fake_cli.antwort("OK")
    assert cli_client.post("/api/modelle/cli:codex-1/test").json() == {"ok": True, "antwort": "OK"}


def test_modelltest_fehler_zeigt_titel_nie_den_originaltext(cli_client, fake_cli):
    fake_cli.setze(modus="limit")
    r = cli_client.post("/api/modelle/cli:codex-1/test").json()
    assert r["ok"] is False and "Codex" in r["fehler"] and "usage limit" not in r["fehler"]
    r = cli_client.post("/api/modelle/cli:gibt-es-nicht/test").json()
    assert r == {"ok": False, "fehler": "Das Profil dieses Projekts gibt es nicht mehr."}


@pytest.mark.parametrize("meldung, soll", [
    ("Claude Code meldet Fehler: Subscription paused", "Etwas ist schiefgegangen. Meldung: Claude Code meldet Fehler: Subscription paused"),
    ("Claude Code meldet Fehler: Failed to authenticate: OAuth session expired", "Claude ist nicht angemeldet."),
    ("key sk-ant-oat01-Ab_c lea.m@example.com 0123456789abcdef0123456789abcdef /home/lea/x",
     "Etwas ist schiefgegangen. Meldung: key ••• ••• ••• /home/lea/x"),
])
def test_claude_test_nennt_unbekannte_fehler_ohne_geheimes(client, monkeypatch, meldung, soll):
    """„Etwas ist schiefgegangen“ allein half auf Rustams Mac nicht weiter (2026-12-23)."""
    from genut import server
    from genut.modelle.base import ModellFehler

    class Kaputt:
        def text(self, prompt, bilder):
            raise ModellFehler(meldung)

    monkeypatch.setattr(server, "waehlen", lambda name: Kaputt())
    r = client.post("/api/modelle/claude_code/test").json()
    assert r["ok"] is False and r["fehler"].startswith(soll.split(" ist nicht")[0]) and (soll == r["fehler"] or "angemeldet" in soll)
    assert "sk-ant" not in r["fehler"] and "@" not in r["fehler"]
    assert client.post("/api/modelle/gemini/test").json()["fehler"].count("Meldung:") == 0   # nur Claude: dort stehen keine Schlüssel
