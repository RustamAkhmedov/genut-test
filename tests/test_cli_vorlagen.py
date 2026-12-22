"""CLI-Vorlagen (Codex, Grok, Vibe) als Daten: vollständig, stimmig, ohne Platzhalter-Reste."""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from genut import fehlertexte
from genut.modelle import cli_vorlagen
from genut.modelle.cli_vorlagen import SYSTEME, VORLAGEN, CliVorlage, vorlage

ALLE = sorted(VORLAGEN)
SHELL_ZEICHEN = re.compile(r"[;|&$`<>\n\"'\\*?(){}\[\]]")


def test_genau_drei_vorlagen():
    assert ALLE == ["codex", "grok", "vibe"]
    assert all(v.kennung == k for k, v in VORLAGEN.items())


def test_unbekannte_vorlage_ist_ein_fehler():
    with pytest.raises(KeyError):
        vorlage("gemini-cli")


@pytest.mark.parametrize("kennung", ALLE)
def test_pflichtfelder_gesetzt(kennung):
    v = vorlage(kennung)
    for feld in dataclasses.fields(CliVorlage):
        wert = getattr(v, feld.name)
        if feld.name in {"umgebung", "features_aus", "features_aus_wenn_da", "warndateien", "sperrdateien",
                         "warnhinweis", "sperrhinweis", "installieren_hinweis", "inspect", "prompt_datei_flag",
                         "prompt_stdin_argument", "schema_datei_flag", "bild_flag", "antwort_flag", "runden_flag",
                         "modell_flag", "anmeldung_befehl", "anmeldung_ja", "anmeldung_dateien",
                         "schema_ablehnung"}:
            continue   # je nach Programm leer
        assert wert not in (None, "", (), {}), f"{kennung}.{feld.name} fehlt"
    assert v.zeitlimit == 900
    assert set(v.installieren) == set(SYSTEME)
    assert all(b is None or b.strip() for b in v.installieren.values())


@pytest.mark.parametrize("kennung", ALLE)
def test_aufrufweg_ist_stimmig(kennung):
    v = vorlage(kennung)
    assert (v.prompt_weg == "stdin") == bool(v.prompt_stdin_argument) and (v.prompt_weg == "datei") == bool(v.prompt_datei_flag)
    assert (v.schema_weg == "flag") == bool(v.schema_datei_flag)
    assert (v.bild_weg == "flag") == bool(v.bild_flag)
    assert v.ordner_flag.startswith("-")
    # Anmeldung: Statusbefehl oder Dateien, sonst könnte genut sie nicht lokal prüfen
    assert bool(v.anmeldung_befehl) or bool(v.anmeldung_dateien)
    assert bool(v.anmeldung_befehl) == bool(v.anmeldung_ja)
    # Rundengrenze nur, wo das Programm sie kennt
    assert (v.runden_flag is not None) == (kennung in ("grok", "vibe"))


@pytest.mark.parametrize("kennung", ALLE)
def test_schema_ablehnung_nur_beim_schema_flag(kennung):
    v = vorlage(kennung)
    assert bool(v.schema_ablehnung) == (v.schema_weg == "flag")
    for muster in v.schema_ablehnung:
        assert muster == muster.lower() and muster.strip() == muster and muster


@pytest.mark.parametrize("kennung", ALLE)
def test_argumente_ohne_shell_zeichen_und_ohne_prompt_oder_pfade(kennung):
    for a in vorlage(kennung).argumente:
        assert not SHELL_ZEICHEN.search(a), a
        assert "/" not in a or a.startswith("-"), a   # keine Pfade
    gesamt = " ".join(vorlage(kennung).argumente)
    assert "{" not in gesamt and "prompt" not in gesamt.lower()


@pytest.mark.parametrize("kennung", ALLE)
def test_fehlermuster_klein_und_nur_bekannte_arten(kennung):
    muster = vorlage(kennung).fehlermuster
    assert muster
    for text, art in muster:
        assert text == text.lower() and text.strip() == text and text
        assert art in fehlertexte.TEXTE and art not in ("eingabe", "unbekannt"), art
    # die wichtigen Arten sind abgedeckt
    arten = {a for _, a in muster}
    assert {"nicht_angemeldet", "tageslimit", "ueberlastet"} <= arten


@pytest.mark.parametrize("kennung", ALLE)
def test_links_sind_https_und_texte_ohne_platzhalter(kennung):
    v = vorlage(kennung)
    for link in (v.agb[1], v.alter[1], v.training[1]):
        assert link.startswith("https://") and " " not in link
    assert v.agb[0] in ("dokumentiert", "unklar")
    texte = [v.name, v.agb[2], v.alter[0], v.training[0], v.anmelden, *v.hinweise.values(),
             v.warnhinweis or "", v.sperrhinweis or "", v.installieren_hinweis or "",
             *(b or "" for b in v.installieren.values())]
    for t in texte:
        assert not re.search(r"\{[^}]*\}|TODO|XXX|\?\?\?", t), t
    assert set(v.hinweise) == {"sicherheit", "verbrauch", "personen"}


def test_vibe_agb_ist_unklar_und_nennt_den_grund():
    einstufung, _, hinweis = vorlage("vibe").agb
    assert einstufung == "unklar" and "Dritte" in hinweis and "kein Rechtsrat" in hinweis
    assert vorlage("codex").agb[0] == vorlage("grok").agb[0] == "dokumentiert"


def test_grok_alter_bleibt_neutral():
    assert "siehe die Bedingungen" in vorlage("grok").alter[0]
    assert "13" in vorlage("codex").alter[0] and "13" in vorlage("vibe").alter[0]


def test_codex_ohne_shell_und_ohne_fremde_konfiguration():
    v = vorlage("codex")
    for f in ("shell_tool", "unified_exec", "hooks", "plugins", "apps", "computer_use", "browser_use",
              "image_generation", "view_image"):
        assert f in v.features_aus
    assert {"--ignore-user-config", "--ignore-rules", "-s", "read-only", "--ephemeral"} <= set(v.argumente)
    assert "read-only" == v.argumente[v.argumente.index("-s") + 1]
    assert not set(v.features_aus) & set(v.features_aus_wenn_da)
    # Die globale Anweisungsdatei lässt sich nicht abschalten: Hinweis statt Fehler (Entscheidung 2026-12-17)
    assert "AGENTS.md" in v.warndateien and v.warnhinweis and not v.sperrdateien


def test_grok_schaltet_fremdes_ab_und_prueft_mit_inspect():
    v = vorlage("grok")
    assert v.inspect and v.schema_weg == "prompt" and "-p" not in v.argumente and "--json-schema" not in v.argumente
    for anbieter in ("CLAUDE", "CODEX", "CURSOR"):
        for teil in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS", "SESSIONS"):
            assert v.umgebung[f"GROK_{anbieter}_{teil}_ENABLED"] == "0"
    assert v.argumente[v.argumente.index("--tools") + 1] == "read_file"
    assert {"--no-subagents", "--no-memory", "--no-plan", "--disable-web-search"} <= set(v.argumente)


def test_vibe_nur_lesewerkzeug_und_hooks_sind_ein_sperrgrund():
    v = vorlage("vibe")
    assert v.argumente[v.argumente.index("--enabled-tools") + 1] == "read_file"
    assert v.umgebung["VIBE_ENABLE_MCP"] == "false" and v.umgebung["VIBE_INCLUDE_PROJECT_CONTEXT"] == "false"
    assert "hooks.toml" in v.sperrdateien and v.sperrhinweis and "--trust" in v.argumente


def test_umgebung_enthaelt_nie_schluessel_und_entfernt_die_der_anbieter():
    for v in VORLAGEN.values():
        assert not any("KEY" in k or "TOKEN" in k for k in v.umgebung)
    assert {"OPENAI_API_KEY", "CODEX_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY", "GEMINI_API_KEY"} <= set(
        cli_vorlagen.UMGEBUNG_ENTFERNEN)


def test_installationsbefehle_sind_offizielle_quellen():
    assert "@openai/codex" in vorlage("codex").installieren["linux"]
    assert "x.ai/cli/unified/install" in vorlage("grok").installieren["linux"] and "x.ai/cli/unified/install.ps1" in vorlage("grok").installieren["windows"]
    assert "mistral.ai/vibe/install.sh" in vorlage("vibe").installieren["macos"]
    assert "mistral-vibe" in vorlage("vibe").installieren["windows"]
    assert vorlage("codex").anmelden == "codex login" and vorlage("grok").anmelden == "grok login"
    assert vorlage("vibe").anmelden == "vibe --setup"


WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "cli-programme.yml"


@pytest.mark.skipif(not WORKFLOW.exists(), reason="Workflow nur im privaten Repo")
@pytest.mark.parametrize("kennung", ALLE)
def test_workflow_installiert_mit_den_befehlen_der_vorlagen(kennung):
    """Konsistenz Workflow ↔ Vorlagen (T045): jeder Installationsbefehl der Vorlage steht im Workflow (Vibe unter Windows:
    nach dem Befehl für uv); gibt es für ein System keinen Befehl, gibt es dort auch keinen Schritt."""
    text = WORKFLOW.read_text(encoding="utf-8")
    v = vorlage(kennung)
    for system, befehl in v.installieren.items():
        assert befehl is not None, f"{kennung}/{system}: kein Befehl, der Workflow braucht eine Ausnahme"
        assert befehl in text, f"{kennung}/{system}: „{befehl}“ steht nicht im Workflow"
    assert f"{kennung} --version" in text or kennung != "codex"


@pytest.mark.skipif(not WORKFLOW.exists(), reason="Workflow nur im privaten Repo")
def test_workflow_nur_von_hand_ohne_secrets():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "workflow_dispatch" in text and "secrets." not in text and "pull_request" not in text and "push:" not in text
    assert "GENUT_CLI_ECHT" in text and "tests/test_cli_echt_ohne_login.py" in text
    for system in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert system in text
