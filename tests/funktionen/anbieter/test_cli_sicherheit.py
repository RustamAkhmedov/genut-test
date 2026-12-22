"""Sicherheit der Abo-Programme (009-Nachtrag CLI, T043, US9/SC-009): genut gibt dem Programm nur Fotos und Auftrag, nur ein
Lese-Werkzeug, keine Schlüssel und nie die Anmeldedaten. Alles mit dem Fake-Programm (Fixture `fake_cli`), kein Kontingent."""
from __future__ import annotations

import builtins
import json
import os
import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.funktionen.anbieter import cli_erkennung
from genut.modelle import cli_programm
from genut.modelle.base import ModellFehler
from genut.modelle.cli_programm import CliProgramm, home_ordner
from genut.modelle.cli_vorlagen import VORLAGEN, vorlage
from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf
from genut.server import app
from tests.conftest import FIX

ALLE = ("codex", "grok", "vibe")
FOTO = FIX / "fotos" / "001.jpg"
SCHEMA = {"type": "object", "properties": {"zahl": {"type": "integer"}}, "required": ["zahl"]}
GENUT_QUELLEN = Path(__file__).resolve().parents[3] / "genut"
ANMELDE_NAMEN = ("auth.json", "auth_mechanism.json", "oidc_tokens.json", "oidc_tokens.sealed.json")
GEHEIME_UMGEBUNG = ("GENUT_PROJEKTE", "GENUT_CONFIG", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY",
                    "CODEX_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY", "GENUT_API_OPENAI_1_KEY")


def adapter(kennung: str) -> CliProgramm:
    return CliProgramm(f"cli:{kennung}-1", kennung.capitalize(), vorlage(kennung), "")


@pytest.fixture
def fotos(tmp_path) -> list[Path]:
    ordner = tmp_path / "Meine Fotos"
    ordner.mkdir()
    eins = ordner / "Mitschrift Mathe.jpg"
    shutil.copy(FOTO, eins)
    return [eins]


# ------------------------------------------------------------ Arbeitsordner, Prompt, Werkzeuge

@pytest.mark.parametrize("kennung", ALLE)
def test_arbeitsordner_nur_fotos_und_auftrag_prompt_nicht_in_argv(fake_cli, fotos, kennung):
    v = vorlage(kennung)
    adapter(kennung).json("Aufgabe GEHEIMER-PROMPT-42", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe(kennung)
    ordner = Path(aufruf["cwd"])
    assert ordner.name.startswith("genut-cli-")
    assert fotos[0].parent not in (ordner, *ordner.parents)       # nicht im Ordner der Originalfotos
    erlaubt = {"bild-01.jpg", "schema.json", "prompt.txt"}
    assert set(aufruf["dateien"]) <= erlaubt and "bild-01.jpg" in aufruf["dateien"]
    argv = " ".join(aufruf["argv"])
    assert "GEHEIMER-PROMPT-42" not in argv and "Mitschrift" not in argv and str(fotos[0].parent) not in argv
    assert not ordner.exists()      # danach weg
    if v.prompt_weg == "stdin":
        assert "GEHEIMER-PROMPT-42" in aufruf["stdin"]
    else:
        assert "GEHEIMER-PROMPT-42" in aufruf["prompt_datei"]


def test_codex_nur_lesen_ohne_shell_und_fremde_konfiguration(fake_cli, fotos):
    adapter("codex").json("x", SCHEMA, fotos)
    argv = fake_cli.aufrufe("codex")[0]["argv"]
    assert argv[argv.index("-s") + 1] == "read-only"
    for schalter in ("--ignore-user-config", "--ignore-rules", "--ephemeral"):
        assert schalter in argv
    abgeschaltet = {argv[i + 1] for i, a in enumerate(argv) if a == "--disable"}
    # keine Shell, keine Plug-ins/Apps/Browser/Computersteuerung, keine Hooks
    assert {"shell_tool", "unified_exec", "hooks", "plugins", "apps", "browser_use", "computer_use",
            "image_generation"} <= abgeschaltet
    assert "web_search=disabled" in argv
    assert "danger-full-access" not in argv and "workspace-write" not in argv and "--dangerously-bypass-approvals-and-sandbox" not in argv


def test_grok_nur_lese_werkzeug_und_fremdes_aus(fake_cli, fotos):
    adapter("grok").json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe("grok")
    argv = aufruf["argv"]
    assert argv[argv.index("--tools") + 1] == "read_file"
    for schalter in ("--no-subagents", "--no-memory", "--no-plan", "--disable-web-search"):
        assert schalter in argv
    assert "--always-approve" not in argv and "--allow" not in argv
    schalter = {k: v for k, v in aufruf["umgebung"].items() if k.startswith("GROK_") and k.endswith("_ENABLED")}
    assert schalter and set(schalter.values()) == {"0"}
    # Skills, Regeln, Agenten, MCP, Hooks und Sitzungen von Claude, Codex und Cursor sind aus
    for quelle in ("CLAUDE", "CODEX", "CURSOR"):
        for was in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS", "SESSIONS"):
            assert schalter[f"GROK_{quelle}_{was}_ENABLED"] == "0"


def test_vibe_nur_lese_werkzeug_und_fremdes_aus(fake_cli, fotos):
    adapter("vibe").json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe("vibe")
    argv, env = aufruf["argv"], aufruf["umgebung"]
    assert argv[argv.index("--enabled-tools") + 1] == "read_file"
    assert "--auto-approve" not in argv and "--disabled-tools" not in argv
    for name in ("VIBE_ENABLE_MCP", "VIBE_ENABLE_CONNECTORS", "VIBE_ENABLE_SUBAGENTS", "VIBE_ENABLE_BACKGROUND_PROCESSES",
                 "VIBE_INCLUDE_PROJECT_CONTEXT", "VIBE_ENABLE_TELEMETRY", "VIBE_ENABLE_UPDATE_CHECKS"):
        assert env[name] == "false", name


# ------------------------------------------------------------ Umgebung

@pytest.mark.parametrize("kennung", ALLE)
def test_keine_schluessel_in_der_umgebung_des_programms(fake_cli, monkeypatch, fotos, kennung):
    for name in GEHEIME_UMGEBUNG:
        monkeypatch.setenv(name, "GEHEIM-" + name)
    adapter(kennung).json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe(kennung)
    env = aufruf["umgebung"]
    assert not any(k.startswith("GENUT_") for k in env)
    assert not (set(GEHEIME_UMGEBUNG) & set(env))
    assert "GEHEIM-" not in json.dumps(env)
    # Das Programm findet seine eigene Anmeldung weiterhin
    assert env["HOME"] == str(fake_cli.home) and env[f"{kennung.upper()}_HOME"]


@pytest.mark.parametrize("kennung", ALLE)
def test_hilfsaufrufe_bekommen_dieselbe_bereinigte_umgebung(fake_cli, monkeypatch, kennung):
    """Version, Anmeldestatus, features list und inspect laufen mit `umgebung(v)`, nicht mit der rohen Umgebung."""
    for name in GEHEIME_UMGEBUNG:
        monkeypatch.setenv(name, "GEHEIM")
    gesehen = []
    echt = cli_programm.prozess.ausfuehren

    def merken(cmd, eingabe, cwd, env, *args, **kwargs):
        gesehen.append((cmd[1:3], dict(env or {})))
        return echt(cmd, eingabe, cwd, env, *args, **kwargs)

    monkeypatch.setattr(cli_programm.prozess, "ausfuehren", merken)
    adapter(kennung).vorab()
    cli_erkennung.vergessen()
    cli_erkennung.programme(neu=True)
    assert gesehen
    for _, env in gesehen:
        assert not (set(GEHEIME_UMGEBUNG) & set(env)) and not any(k.startswith("GENUT_") for k in env)


# ------------------------------------------------------------ Arbeitsordner nach Erfolg, Fehler, Zeitlimit, Abbruch weg

def _lauf_mit(kennung, fake_cli, monkeypatch, fall, fotos):
    if fall == "fehler":
        fake_cli.setze(modus="kaputt", stderr="ERROR: kaputt")
        with pytest.raises(ModellFehler):
            adapter(kennung).json("x", SCHEMA, fotos)
    elif fall == "zeit":
        monkeypatch.setattr(cli_programm, "ZEITLIMIT", 1)
        fake_cli.setze(modus="langsam")
        with pytest.raises(ModellFehler) as e:
            adapter(kennung).json("x", SCHEMA, fotos)
        assert e.value.art == "zeit"
    elif fall == "abbruch":
        lf = Lauf()
        lf.abbruch.set()
        with mit_lauf(lf), pytest.raises(Abgebrochen):
            adapter(kennung).json("x", SCHEMA, fotos)
    else:
        adapter(kennung).json("x", SCHEMA, fotos)


@pytest.mark.parametrize("kennung", ALLE)
@pytest.mark.parametrize("fall", ["ok", "fehler", "zeit"])
def test_temp_ordner_danach_weg(fake_cli, monkeypatch, fotos, kennung, fall):
    _lauf_mit(kennung, fake_cli, monkeypatch, fall, fotos)
    for aufruf in fake_cli.aufrufe(kennung):
        assert not Path(aufruf["cwd"]).exists()


def test_temp_ordner_nach_abbruch_mitten_im_aufruf_weg(fake_cli, fotos):
    if os.name == "nt":
        pytest.skip("Prozessgruppen-Prüfung nur unter POSIX")
    import threading

    fake_cli.setze(modus="langsam")
    lf = Lauf()

    def abbrechen():
        ende = time.monotonic() + 10
        while not fake_cli.kind_pids() and time.monotonic() < ende:
            time.sleep(0.02)
        lf.abbruch.set()

    t = threading.Thread(target=abbrechen)
    t.start()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        adapter("grok").json("x", SCHEMA, fotos)
    t.join()
    aufruf, = fake_cli.aufrufe("grok")
    assert not Path(aufruf["cwd"]).exists()


# ------------------------------------------------------------ Anmeldedaten nie gelesen

def _anmeldedateien_anlegen(fake_cli) -> list[Path]:
    dateien = []
    for kennung, name in (("grok", "auth.json"), ("vibe", "auth_mechanism.json"), ("vibe", "oidc_tokens.json")):
        ordner = home_ordner(vorlage(kennung))
        ordner.mkdir(parents=True, exist_ok=True)
        datei = ordner / name
        datei.write_text("GEHEIMES-TOKEN", encoding="utf-8")
        dateien.append(datei)
    return dateien


def test_anmeldedateien_werden_nie_geoeffnet(fake_cli, monkeypatch, fotos):
    """Ganzer Weg (Adapter, Erkennung) mit allen Anmeldedateien da: keine wird mit `open`, `read_text` oder `read_bytes` angefasst."""
    dateien = {str(d.resolve()) for d in _anmeldedateien_anlegen(fake_cli)}
    geoeffnet: list[str] = []
    echt_open, echt_text, echt_bytes = builtins.open, Path.read_text, Path.read_bytes

    def pfad(p):
        try:
            return str(Path(p).resolve())
        except (TypeError, ValueError, OSError):
            return None

    def open_(datei, *a, **k):
        geoeffnet.append(pfad(datei))
        return echt_open(datei, *a, **k)

    monkeypatch.setattr(builtins, "open", open_)
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (geoeffnet.append(pfad(self)), echt_text(self, *a, **k))[1])
    monkeypatch.setattr(Path, "read_bytes", lambda self, *a, **k: (geoeffnet.append(pfad(self)), echt_bytes(self, *a, **k))[1])
    for kennung in ALLE:
        adapter(kennung).json("x", SCHEMA, fotos)
    cli_erkennung.vergessen()
    programme = cli_erkennung.programme(neu=True)
    assert {p["vorlage"] for p in programme} == set(ALLE)
    assert dateien and not (dateien & set(geoeffnet)), sorted(dateien & set(geoeffnet))
    assert not any(g and Path(g).name in ANMELDE_NAMEN for g in geoeffnet)


def test_quelltext_liest_keine_anmeldedatei():
    """Code-Suche: Zeilen mit open/read_text/read_bytes (samt den zwei Zeilen davor) nennen nie eine Anmeldedatei."""
    gefunden = []
    for datei in sorted(GENUT_QUELLEN.rglob("*.py")):
        zeilen = datei.read_text(encoding="utf-8").splitlines()
        for i, zeile in enumerate(zeilen):
            if re.search(r"\bopen\(|\.read_text\(|\.read_bytes\(|\.open\(", zeile):
                umfeld = " ".join(zeilen[max(0, i - 2): i + 1]).lower()
                if any(n in umfeld for n in ("auth.json", "auth_mechanism", "oidc_tokens", "anmeldung_dateien", "sperrdateien")):
                    gefunden.append(f"{datei.relative_to(GENUT_QUELLEN)}:{i + 1}")
    assert gefunden == []
    # Gegenprobe: die Namen kommen im Code überhaupt vor (die Suche prüft etwas)
    vorlagen = (GENUT_QUELLEN / "modelle" / "cli_vorlagen.py").read_text(encoding="utf-8")
    assert all(n in vorlagen for n in ("auth.json", "auth_mechanism.json"))


def test_vorlagen_sehen_nur_vorhandensein_vor():
    for v in VORLAGEN.values():
        assert all("/" not in n and "\\" not in n for n in v.anmeldung_dateien + v.sperrdateien + v.warndateien)


# ------------------------------------------------------------ Ausgaben und Namen nur als Text

@pytest.fixture
def client(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code"]\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    cli_erkennung.vergessen()
    yield TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})
    cli_erkennung.vergessen()
    config.laden.cache_clear()


def test_fremde_ausgabe_bleibt_text_ohne_pfade(fake_cli):
    boese = "<img src=x onerror=alert(1)> <script>x</script>"
    fake_cli.setze(modus="kaputt", stderr=f"ERROR: {boese} in {Path.home()}/geheim")
    with pytest.raises(ModellFehler) as e:
        adapter("vibe").text("x", [])
    text = str(e.value)
    assert boese in text                       # unverändert als Text; die Oberfläche setzt ihn mit textContent
    assert str(Path.home()) not in text        # Pfade des Nutzers stehen nicht drin


def test_erkennung_antwortet_als_json_ohne_pfade_und_ohne_anmeldedaten(client, fake_cli):
    _anmeldedateien_anlegen(fake_cli)
    r = client.get("/api/anbieter/programme?neu=1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    roh = r.text
    assert str(fake_cli.home) not in roh and str(fake_cli.bin) not in roh and "GEHEIMES-TOKEN" not in roh
    assert all(n not in roh for n in ANMELDE_NAMEN)
