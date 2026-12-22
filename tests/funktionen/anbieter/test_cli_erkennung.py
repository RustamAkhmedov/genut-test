"""`GET /api/anbieter/programme` und `cli_erkennung` (009-Nachtrag CLI, T037): lokale Erkennung mit dem Fake-Programm."""
import json

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.funktionen.anbieter import cli_erkennung
from genut.modelle import cli_profile
from genut.server import app


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code"]\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    cli_erkennung.vergessen()
    yield pfad
    cli_erkennung.vergessen()
    config.laden.cache_clear()


@pytest.fixture
def client(cfg):
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def _programme(client, neu=True):
    r = client.get("/api/anbieter/programme" + ("?neu=1" if neu else ""))
    assert r.status_code == 200, r.text
    return {p["vorlage"]: p for p in r.json()["programme"]}


def _ohne_programme(monkeypatch, tmp_path):
    leer = tmp_path / "leer"
    leer.mkdir(exist_ok=True)
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "heim"))
    monkeypatch.delenv("APPDATA", raising=False)


def test_liste_hat_drei_programme_in_fester_reihenfolge(client, fake_cli):
    r = client.get("/api/anbieter/programme?neu=1").json()
    assert [p["vorlage"] for p in r["programme"]] == ["codex", "grok", "vibe"]
    p = r["programme"][0]
    assert set(p) == {"vorlage", "name", "installiert", "version", "angemeldet", "anmeldung_hinweis", "problem",
                      "warnung", "befehle", "agb", "alter", "training", "hinweise"}
    assert p["name"] == "Codex (ChatGPT-Abo)"
    assert set(p["befehle"]) == {"installieren", "anmelden", "installieren_hinweis"}
    assert set(p["agb"]) == {"einstufung", "link", "hinweis"} and set(p["alter"]) == {"text", "link"}
    assert set(p["training"]) == {"text", "link"} and {"sicherheit", "verbrauch"} <= set(p["hinweise"])


def test_installiert_mit_version_und_angemeldet(client, fake_cli):
    fake_cli.angemeldet("codex", True)
    p = _programme(client)["codex"]
    assert p["installiert"] is True and p["version"] and "codex" in p["version"].lower()
    assert p["angemeldet"] == "ja" and p["anmeldung_hinweis"] is None


def test_nicht_angemeldet(client, fake_cli):
    fake_cli.angemeldet("codex", False)
    fake_cli.angemeldet("grok", False)
    programme = _programme(client)
    assert programme["codex"]["angemeldet"] == "nein" and programme["grok"]["angemeldet"] == "nein"


def test_grok_und_vibe_mit_anmeldedatei_sind_unbekannt_mit_hinweis(client, fake_cli):
    fake_cli.angemeldet("grok", True)
    fake_cli.angemeldet("vibe", True)
    programme = _programme(client)
    for k in ("grok", "vibe"):
        assert programme[k]["angemeldet"] == "unbekannt"
        assert "Verbindungstest" in programme[k]["anmeldung_hinweis"]


def test_programm_fehlt(client, fake_cli, monkeypatch, tmp_path):
    _ohne_programme(monkeypatch, tmp_path)
    programme = _programme(client)
    for p in programme.values():
        assert p["installiert"] is False and p["version"] is None and p["angemeldet"] == "unbekannt"
        assert p["befehle"]["installieren"] and p["befehle"]["anmelden"]


def test_befehle_fuers_eigene_system(client, fake_cli, monkeypatch):
    monkeypatch.setattr(cli_profile, "aktuelles_system", lambda: "windows")
    programme = _programme(client)
    assert programme["grok"]["befehle"]["installieren"] == "irm https://x.ai/cli/unified/install.ps1 | iex"
    assert programme["codex"]["befehle"]["installieren"] == "npm install -g @openai/codex"
    monkeypatch.setattr(cli_profile, "aktuelles_system", lambda: "linux")
    programme = _programme(client)
    assert programme["grok"]["befehle"]["installieren"] == "curl -fsSL https://x.ai/cli/unified/install.sh | bash"


def test_kein_befehl_fuers_system_ist_null(client, fake_cli, monkeypatch):
    import dataclasses

    from genut.modelle import cli_vorlagen
    monkeypatch.setitem(cli_vorlagen.VORLAGEN, "grok", dataclasses.replace(
        cli_vorlagen.VORLAGEN["grok"], installieren={"linux": None, "macos": None, "windows": None}))
    assert _programme(client)["grok"]["befehle"]["installieren"] is None


def test_warnung_bei_codex_agents_datei_und_problem_bei_vibe_hooks(client, fake_cli):
    assert _programme(client)["codex"]["warnung"] is None and _programme(client)["vibe"]["problem"] is None
    (fake_cli.home / ".codex" / "AGENTS.md").parent.mkdir(parents=True, exist_ok=True)
    (fake_cli.home / ".codex" / "AGENTS.md").write_text("x", encoding="utf-8")
    assert "AGENTS.md" in _programme(client)["codex"]["warnung"]
    (fake_cli.home / ".vibe").mkdir(parents=True, exist_ok=True)
    (fake_cli.home / ".vibe" / "hooks.toml").write_text("", encoding="utf-8")
    assert _programme(client)["vibe"]["problem"]


def test_zwischenspeicher_30_s_und_neu_umgeht_ihn(client, fake_cli, monkeypatch):
    jetzt = [1000.0]
    monkeypatch.setattr(cli_erkennung, "_jetzt", lambda: jetzt[0])
    fake_cli.angemeldet("codex", True)
    assert _programme(client, neu=False)["codex"]["angemeldet"] == "ja"
    fake_cli.angemeldet("codex", False)
    jetzt[0] += 29
    assert _programme(client, neu=False)["codex"]["angemeldet"] == "ja"       # noch aus dem Speicher
    assert _programme(client, neu=True)["codex"]["angemeldet"] == "nein"      # neu=1 prüft neu
    fake_cli.angemeldet("codex", True)
    jetzt[0] += 31
    assert _programme(client, neu=False)["codex"]["angemeldet"] == "ja"       # abgelaufen


def test_keine_pfade_und_keine_dateiinhalte(client, fake_cli):
    fake_cli.angemeldet("grok", True)
    (fake_cli.home / ".grok" / "auth.json").write_text('{"token": "GEHEIMES-TOKEN-4711"}', encoding="utf-8")
    roh = json.dumps(client.get("/api/anbieter/programme?neu=1").json())
    assert "GEHEIMES-TOKEN-4711" not in roh
    assert str(fake_cli.bin) not in roh and str(fake_cli.home) not in roh and "/tmp" not in roh


def test_aufruf_ohne_schreibschutz_noetig_ist_lesend(client):
    # nur lesend: keine X-Genut-Kopfzeile nötig
    assert client.get("/api/anbieter/programme").status_code == 200


def test_modul_aus_gibt_404(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[funktionen]\nanbieter = false\n", encoding="utf-8")
    config.laden.cache_clear()
    assert client.get("/api/anbieter/programme").status_code == 404
