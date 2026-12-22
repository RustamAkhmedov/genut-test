"""Die echten Abo-Programme ohne Anmeldung (009-Nachtrag CLI, T045, Plan R-C9). Läuft nur mit `GENUT_CLI_ECHT=1`, im
Workflow „CLI-Programme“ (.github/workflows/cli-programme.yml) auf einem frischen Rechner ohne Login. Es gibt nie eine
Anfrage an einen Anbieter: ohne Anmeldung endet jeder Aufruf mit „nicht angemeldet“. Lokal mit der Variable würde der Test
trotzdem laufen, aber mit einem leeren Home: Rustams echte Anmeldung wird nie benutzt."""
from __future__ import annotations

import os
import shutil

import pytest

from genut.modelle import cli_programm
from genut.modelle.base import ModellFehler
from genut.modelle.cli_programm import ARGUMENT_FEHLER_TEXT, CliProgramm, anmeldung, befehl
from genut.modelle.cli_vorlagen import VORLAGEN, vorlage

pytestmark = pytest.mark.skipif(os.environ.get("GENUT_CLI_ECHT") != "1", reason="nur im Workflow „CLI-Programme“ (GENUT_CLI_ECHT=1)")
ALLE = sorted(VORLAGEN)


@pytest.fixture(params=ALLE)
def echt(request, tmp_path, monkeypatch):
    """(Vorlage, Pfad des Programms) mit leerem Home: nichts ist angemeldet. Das Programm wird vorher gesucht, damit die
    Orte unter dem echten Home (`~/.local/bin`) noch zählen."""
    v = vorlage(request.param)
    pfad = befehl(v)
    assert pfad, f"{v.name} wurde nicht gefunden: Installation im Workflow prüfen"
    heim = tmp_path / "heim"
    heim.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(heim))
    for name in ("CODEX_HOME", "GROK_HOME", "VIBE_HOME"):
        ordner = heim / ("." + name.split("_")[0].lower())
        ordner.mkdir()       # Codex bricht bei einem nicht vorhandenen CODEX_HOME ab (Workflow-Lauf 2026-12-18)
        monkeypatch.setenv(name, str(ordner))
    monkeypatch.setattr(cli_programm, "ZEITLIMIT", 180)
    return v, shutil.which(pfad) or pfad


def test_programm_antwortet_auf_version(echt):
    v, pfad = echt
    stdout, stderr, code = cli_programm.prozess.ausfuehren([pfad, "--version"], "", None, cli_programm.umgebung(v), 60, "", v.name)
    assert code == 0 and (stdout + stderr).strip(), f"{v.name} --version: Exit {code}"
    print(f"{v.kennung}: {(stdout or stderr).strip().splitlines()[0]}")


def test_ohne_login_gilt_als_nicht_angemeldet(echt):
    v, pfad = echt
    assert anmeldung(v, pfad) == "nein"


def test_abschottung_ist_pruefbar(echt):
    """Codex: alle Pflicht-Features gibt es in der installierten Version; Grok: `inspect` zeigt nichts Fremdes aktiv."""
    v, pfad = echt
    a = CliProgramm(f"cli:{v.kennung}-1", v.name, v, "")
    if v.features_aus:
        assert set(a._features_pruefen(pfad)) >= set(v.features_aus)
    if v.inspect:
        a._inspect_pruefen(pfad)          # wirft bei aktiven Hooks, MCP-Servern oder Projekt-Anweisungen


def test_voller_aufruf_endet_mit_nicht_angemeldet_statt_argument_fehler(echt):
    """Die Vorab-Prüfung wird übersprungen, damit der volle Aufruf mit allen Schaltern wirklich läuft: erkennt das
    Programm einen Schalter nicht, käme der Argument-Fehler; ohne Login kommt „nicht angemeldet“ (und keine Anfrage)."""
    v, pfad = echt
    a = CliProgramm(f"cli:{v.kennung}-1", v.name, v, "")
    if v.features_aus:
        a._features = a._features_pruefen(pfad)
    a._befehl, a._vorab_ok = pfad, True
    with pytest.raises(ModellFehler) as e:
        schema = {"type": "object", "properties": {"ok": {"type": "string"}}, "required": ["ok"], "additionalProperties": False}
        a._einmal("Antworte nur mit OK.", [], schema, v.schema_weg == "flag")   # Schema-Datei wird geschrieben
    assert str(e.value) != ARGUMENT_FEHLER_TEXT, f"{v.name} kennt einen Schalter nicht: {e.value}"
    assert e.value.art == "nicht_angemeldet", f"Fehlermuster für {v.name} ohne Login prüfen: {e.value}"
