"""Kurzer Selbsttest des Fake-Programms (tests/fixtures/fake_cli.py + Wrapper): verhält sich wie codex, grok, vibe."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest


def lauf(befehl: list[str], stdin: str = "", cwd: Path | None = None, **kw) -> subprocess.CompletedProcess:
    # `shutil.which` löst den Wrapper (unter Windows `.cmd`) über den PATH auf, den die Fixture gesetzt hat
    import shutil
    exe = shutil.which(befehl[0])
    assert exe and "fake-bin" in exe, f"{befehl[0]} kommt nicht aus dem Fake-Ordner: {exe}"
    return subprocess.run([exe, *befehl[1:]], input=stdin, capture_output=True, text=True, encoding="utf-8",
                          cwd=cwd, timeout=60, **kw)


@pytest.fixture
def ordner(tmp_path) -> Path:
    o = tmp_path / "arbeit"
    o.mkdir()
    (o / "bild-01.jpg").write_bytes(b"x")
    return o


def test_wrapper_stehen_vorne_im_suchpfad(fake_cli):
    import shutil
    for name in ("codex", "grok", "vibe"):
        assert Path(shutil.which(name)).parent == fake_cli.bin


@pytest.mark.parametrize("programm, text", [("codex", "codex-cli 0.178.0"), ("grok", "grok 1.0.112"),
                                              ("vibe", "vibe 3.2.4")])
def test_version(fake_cli, programm, text):
    r = lauf([programm, "--version"])
    assert r.returncode == 0 and text in r.stdout


# ------------------------------------------------------------ Codex

CODEX_EXEC = ["codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "--ignore-user-config",
              "--ignore-rules", "--json", "-c", "web_search=disabled", "--disable", "shell_tool", "-i", "bild-01.jpg",
              "-o", "antwort.txt", "-C", ".", "-"]


def test_codex_login_status(fake_cli):
    assert "Logged in" in lauf(["codex", "login", "status"]).stdout
    fake_cli.angemeldet("codex", False)
    r = lauf(["codex", "login", "status"])
    assert r.returncode == 1 and "Not logged in" in r.stderr
    fake_cli.angemeldet("codex", True)
    fake_cli.setze(modus="nicht_angemeldet")
    assert lauf(["codex", "login", "status"]).returncode == 1


def test_codex_features_und_unbekanntes_feature(fake_cli, ordner):
    liste = lauf(["codex", "features", "list"]).stdout
    assert "shell_tool" in liste and liste.strip().splitlines()[0].split()[-1] == "true"
    fake_cli.setze(features_fehlen="unified_exec")
    assert "unified_exec" not in lauf(["codex", "features", "list"]).stdout
    r = lauf(["codex", "exec", "--disable", "unified_exec", "-"], "x", ordner)
    assert r.returncode == 1 and "Unknown feature flag: unified_exec" in r.stderr
    assert lauf(["codex", "exec", "--disable", "gibt_es_nicht", "-"], "x", ordner).returncode == 1


def test_codex_exec_ok(fake_cli, ordner):
    fake_cli.antwort({"zahl": 50})
    r = lauf(CODEX_EXEC, "Der Prompt", ordner)
    assert r.returncode == 0
    ereignisse = [json.loads(z) for z in r.stdout.splitlines()]
    assert [e["type"] for e in ereignisse] == ["thread.started", "turn.started", "item.completed", "turn.completed"]
    assert json.loads(ereignisse[2]["item"]["text"]) == {"zahl": 50}
    assert ereignisse[3]["usage"]["input_tokens"] == 100 and ereignisse[3]["usage"]["cached_input_tokens"] == 20
    assert json.loads((ordner / "antwort.txt").read_text(encoding="utf-8")) == {"zahl": 50}
    aufruf, = fake_cli.aufrufe("codex")
    assert aufruf["stdin"] == "Der Prompt" and aufruf["dateien"] == ["bild-01.jpg"]
    assert "Der Prompt" not in aufruf["argv"] and aufruf["argv"][-1] == "-"
    assert aufruf["cwd"] == str(ordner.resolve()) or Path(aufruf["cwd"]).resolve() == ordner.resolve()


def test_codex_unbekannter_schalter_und_sandbox(fake_cli, ordner):
    r = lauf(["codex", "exec", "--gibt-es-nicht", "-"], "x", ordner)
    assert r.returncode == 2 and "unexpected argument '--gibt-es-nicht' found" in r.stderr
    r = lauf(["codex", "exec", "-s", "komisch", "-"], "x", ordner)
    assert r.returncode == 2 and "invalid value" in r.stderr


@pytest.mark.parametrize("modus, text", [("nicht_angemeldet", "Not logged in"), ("limit", "usage limit"),
                                          ("ueberlastet", "server_overloaded")])
def test_codex_fehlermodi(fake_cli, ordner, modus, text):
    fake_cli.setze(modus=modus)
    r = lauf(CODEX_EXEC, "x", ordner)
    assert r.returncode == 1 and text in r.stdout + r.stderr


def test_codex_schema_abgelehnt_nur_mit_output_schema(fake_cli, ordner):
    fake_cli.setze(modus="schema_abgelehnt")
    (ordner / "schema.json").write_text("{}", encoding="utf-8")
    mit = lauf(CODEX_EXEC[:-3] + ["--output-schema", "schema.json", "-C", ".", "-"], "x", ordner)
    assert mit.returncode == 1 and "Invalid schema" in mit.stderr
    assert lauf(CODEX_EXEC, "x", ordner).returncode == 0


def test_codex_kaputt_und_text_davor(fake_cli, ordner):
    fake_cli.setze(modus="kaputt", stderr="ERROR: boom")
    r = lauf(CODEX_EXEC, "x", ordner)
    assert r.returncode == 1 and "boom" in r.stderr
    fake_cli.setze(modus="text_davor")
    ereignisse = [json.loads(z) for z in lauf(CODEX_EXEC, "x", ordner).stdout.splitlines()]
    assert ereignisse[2]["item"]["text"].startswith("Ich lese die Zahl")


# ------------------------------------------------------------ Grok

GROK = ["grok", "--prompt-file", "prompt.txt", "--output-format", "json", "--tools", "read_file", "--no-subagents",
        "--no-memory", "--no-plan", "--disable-web-search", "--cwd", ".", "--max-turns", "3"]


def test_grok_ok(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("Lies bild-01.jpg", encoding="utf-8")
    fake_cli.antwort({"zahl": 50})
    r = lauf(GROK, "", ordner)
    assert r.returncode == 0
    daten = json.loads(r.stdout)
    assert daten["is_error"] is False and json.loads(daten["result"]) == {"zahl": 50} and daten["text"] == daten["result"]
    assert daten["usage"]["input_tokens"] == 100 and daten["usage"]["cache_read_input_tokens"] == 20
    aufruf, = fake_cli.aufrufe("grok")
    assert aufruf["prompt_datei"] == "Lies bild-01.jpg" and "Lies bild-01.jpg" not in " ".join(aufruf["argv"])
    assert aufruf["dateien"] == ["bild-01.jpg", "prompt.txt"]


def test_grok_lehnt_p_mit_prompt_file_ab(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    r = lauf(["grok", "-p", "--prompt-file", "prompt.txt"], "", ordner)
    assert r.returncode == 2 and "cannot be used with" in r.stderr and fake_cli.aufrufe("grok") == []


def test_grok_unbekannter_schalter(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    r = lauf(GROK + ["--gibt-es-nicht"], "", ordner)
    assert r.returncode == 2 and "unexpected argument" in r.stderr


def test_grok_inspect_zeigt_alles_als_disabled_nur_mit_den_schaltern(fake_cli, ordner, monkeypatch):
    daten = json.loads(lauf(["grok", "inspect", "--json"], "", ordner).stdout)
    assert daten["hooks"][0]["disabled"] is False and daten["projectInstructions"][0]["disabled"] is False
    for a in ("CLAUDE", "CODEX", "CURSOR"):
        for t in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS", "SESSIONS"):
            monkeypatch.setenv(f"GROK_{a}_{t}_ENABLED", "0")
    daten = json.loads(lauf(["grok", "inspect", "--json"], "", ordner).stdout)
    assert all(e["disabled"] for k in ("hooks", "mcpServers", "projectInstructions") for e in daten[k])
    fake_cli.setze(modus="hooks_aktiv")
    daten = json.loads(lauf(["grok", "inspect", "--json"], "", ordner).stdout)
    assert daten["hooks"][0]["disabled"] is False


@pytest.mark.parametrize("modus, text", [("nicht_angemeldet", "grok login"), ("limit", "usage limit"),
                                          ("ueberlastet", "overloaded")])
def test_grok_fehlermodi(fake_cli, ordner, modus, text):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    fake_cli.setze(modus=modus)
    r = lauf(GROK, "", ordner)
    assert r.returncode == 1 and text in r.stdout + r.stderr


def test_grok_text_vor_dem_json(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    fake_cli.setze(modus="text_davor")
    assert json.loads(lauf(GROK, "", ordner).stdout)["result"].startswith("Ich lese die Zahl")


# ------------------------------------------------------------ Vibe

VIBE = ["vibe", "-p", "--prompt-file", "prompt.txt", "--output", "json", "--enabled-tools", "read_file", "--trust",
        "--max-turns", "3", "--output-dir", "export", "--workdir", "."]


def test_vibe_ok(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("Lies bild-01.jpg", encoding="utf-8")
    fake_cli.antwort({"zahl": 50})
    r = lauf(VIBE, "", ordner)
    assert r.returncode == 0
    eintraege = json.loads(r.stdout)
    assistent = [e for e in eintraege if e.get("role") == "assistant"][-1]
    assert json.loads(assistent["content"][0]["text"]) == {"zahl": 50}
    export = json.loads((ordner / "export" / "export.json").read_text(encoding="utf-8"))
    assert export["outcome"] == "finished" and export["usage"]["input_tokens"] == 120 and export["usage"]["output_tokens"] == 10
    aufruf, = fake_cli.aufrufe("vibe")
    assert aufruf["prompt_datei"] == "Lies bild-01.jpg"


@pytest.mark.parametrize("modus, text", [("nicht_angemeldet", "vibe --setup"), ("limit", "Rate limit exceeded"),
                                          ("ueberlastet", "overloaded")])
def test_vibe_fehlermodi(fake_cli, ordner, modus, text):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    fake_cli.setze(modus=modus)
    r = lauf(VIBE, "", ordner)
    assert r.returncode == 1 and text in r.stderr
    assert json.loads((ordner / "export" / "export.json").read_text(encoding="utf-8"))["outcome"] == "error"


def test_vibe_unbekannter_schalter(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    assert lauf(VIBE + ["--gibt-es-nicht"], "", ordner).returncode == 2


# ------------------------------------------------------------ Protokoll, Umgebung, langsam

def test_protokoll_zeigt_ausgewaehlte_umgebung(fake_cli, ordner, monkeypatch):
    monkeypatch.setenv("GENUT_X", "1")
    monkeypatch.setenv("XAI_API_KEY", "geheim")
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    lauf(GROK, "", ordner)
    umgebung = fake_cli.aufrufe("grok")[0]["umgebung"]
    assert umgebung["GENUT_X"] == "1" and umgebung["XAI_API_KEY"] == "geheim" and "PATH" not in umgebung


def test_angemeldet_legt_dateien_an_und_entfernt_sie(fake_cli):
    grok_home = Path(os.environ["GROK_HOME"])
    assert (grok_home / "auth.json").is_file() and (Path(os.environ["VIBE_HOME"]) / "auth_mechanism.json").is_file()
    fake_cli.angemeldet("grok", False)
    assert not (grok_home / "auth.json").exists()


def test_langsam_startet_kindprozess_und_schlaeft(fake_cli, ordner):
    (ordner / "prompt.txt").write_text("x", encoding="utf-8")
    fake_cli.setze(modus="langsam")
    with pytest.raises(subprocess.TimeoutExpired):
        import shutil
        subprocess.run([shutil.which("grok"), *GROK[1:]], cwd=ordner, capture_output=True, text=True, timeout=2)
    ende = time.monotonic() + 3
    while not fake_cli.kind_pids() and time.monotonic() < ende:
        time.sleep(0.05)
    assert fake_cli.kind_pids()
    for pid in fake_cli.kind_pids():   # aufräumen
        try:
            os.kill(pid, 9)
        except (ProcessLookupError, OSError):
            pass
