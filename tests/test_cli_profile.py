"""CLI-Profile (`[cli.<kennung>]`), `waehlen("cli:…")` und die KI-Kennung im Projekt (009-Nachtrag CLI, T035)."""
import pytest
from pydantic import ValidationError

from genut import config
from genut.modelle import cli_profile as cp
from genut.modelle.base import ModellFehler, waehlen
from genut.schema import ProjektMeta

CONFIG = f"""\
[cli.codex-1]
name = "Codex"
vorlage = "codex"
modell = ""
getestet = "2026-12-20T14:03:11"

[cli.grok-1]
name = "Grok (Schule)"
vorlage = "grok"
modell = "grok-4.7"

[cli.vibe-1]
name = "Vibe"
vorlage = "vibe"

[cli.gemini-1]
name = "Gemini CLI"
vorlage = "gemini-cli"

[cli.ohne-name-1]
vorlage = "codex"

[cli.lang-1]
name = "{'x' * 61}"
vorlage = "codex"

[cli.modell-leer]
name = "Mit Leerzeichen"
vorlage = "codex"
modell = "gpt 6"

[cli.GROSS]
name = "Gross"
vorlage = "codex"

[api.openai-1]
url = "https://api.openai.com/v1"
modell = "m"
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    pfad = tmp_path / "config.toml"
    pfad.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


def test_kennung_von():
    assert cp.kennung_von("cli:codex-1") == "codex-1"
    assert cp.kennung_von("cli:" + "a" * 32) == "a" * 32
    for falsch in ("cli:", "cli:A_B", "cli:../x", "cli:" + "a" * 33, "api:codex-1", "codex-1", "", "cli:a b", None):
        assert cp.kennung_von(falsch) is None


def test_alle_ueberspringt_ungueltige(cfg):
    assert [p.kennung for p in cp.alle()] == ["codex-1", "grok-1", "vibe-1"]
    p = cp.holen("codex-1")
    assert p == cp.holen("cli:codex-1")
    assert (p.name, p.vorlage, p.modell, p.getestet) == ("Codex", "codex", "", "2026-12-20T14:03:11")
    g = cp.holen("grok-1")
    assert (g.name, g.vorlage, g.modell, g.getestet) == ("Grok (Schule)", "grok", "grok-4.7", None)
    assert cp.holen("vibe-1").modell == ""          # `modell` darf fehlen
    for weg in ("gemini-1", "ohne-name-1", "lang-1", "modell-leer", "GROSS", "gibt-es-nicht", "cli:weg"):
        assert cp.holen(weg) is None


def test_ohne_cli_abschnitt(tmp_path, monkeypatch):
    monkeypatch.setenv("GENUT_CONFIG", str(tmp_path / "gibt-es-nicht.toml"))
    config.laden.cache_clear()
    assert cp.alle() == []
    config.laden.cache_clear()


def test_api_profile_und_cli_profile_sind_getrennte_tabellen(cfg):
    from genut.modelle import api_profile
    assert [p.kennung for p in api_profile.alle()] == ["openai-1"]
    assert cp.holen("openai-1") is None


def test_bereit_hangt_am_programm(cfg, fake_cli, monkeypatch, tmp_path):
    assert cp.bereit("cli:codex-1") and cp.bereit("cli:grok-1")
    assert cp.bereit("cli:vibe-1")
    assert not cp.bereit("cli:gibt-es-nicht") and not cp.bereit("cli:gemini-1")
    # Programm entfernt: weder im Suchpfad noch an einem bekannten Ort
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "heim"))
    monkeypatch.delenv("APPDATA", raising=False)
    assert not cp.bereit("cli:codex-1")


def test_bereit_findet_programm_an_bekanntem_ort(cfg, fake_cli, monkeypatch, tmp_path):
    import os
    heim = tmp_path / "heim"
    (heim / ".local" / "bin").mkdir(parents=True)
    name = "grok.exe" if os.name == "nt" else "grok"
    (heim / ".local" / "bin" / name).write_text("", encoding="utf-8")
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))
    monkeypatch.setenv("HOME", str(heim))
    monkeypatch.setenv("USERPROFILE", str(heim))
    assert cp.bereit("cli:grok-1") and not cp.bereit("cli:codex-1")


def test_anzeige(cfg):
    assert cp.anzeige("cli:codex-1") == "Codex" and cp.anzeige("cli:grok-1") == "Grok (Schule)"
    assert cp.anzeige("cli:weg-1") == "cli:weg-1"


def test_adapter_nimmt_werte_aus_profil_und_vorlage(cfg):
    from genut.modelle.cli_programm import CliProgramm
    a = cp.adapter("cli:grok-1")
    assert isinstance(a, CliProgramm) and a.name == "cli:grok-1"
    assert a.anzeige == "Grok (Schule)" and a.modell == "grok-4.7" and a.vorlage.kennung == "grok"
    assert cp.adapter("cli:codex-1").modell == ""


def test_adapter_ohne_profil(cfg):
    with pytest.raises(ModellFehler) as e:
        cp.adapter("cli:gibt-es-nicht")
    assert e.value.art == "profil_fehlt"


def test_waehlen(cfg):
    from genut.modelle.cli_programm import CliProgramm
    a = waehlen("cli:codex-1")
    assert isinstance(a, CliProgramm) and a.name == "cli:codex-1"
    with pytest.raises(ModellFehler) as e:
        waehlen("cli:gibt-es-nicht")
    assert e.value.art == "profil_fehlt"
    with pytest.raises(ValueError):
        waehlen("cli:A_B")


def test_aktuelles_system(monkeypatch):
    for plattform, system in (("linux", "linux"), ("darwin", "macos"), ("win32", "windows"), ("freebsd14", "linux")):
        monkeypatch.setattr(cp.sys, "platform", plattform)
        assert cp.aktuelles_system() == system


# ---------------------------------------------------------------- ProjektMeta.modell

@pytest.mark.parametrize("wert", ["cli:codex-1", "cli:a", "cli:" + "a" * 32, "api:openai-1", "claude_code"])
def test_projektmeta_nimmt_cli_kennungen(wert):
    assert ProjektMeta(name="x", slug="x", modell=wert).modell == wert


@pytest.mark.parametrize("wert", ["cli:A_B", "cli:", "cli:../x", "cli:GROSS", "cli:" + "a" * 33, "cli:a b", "cli"])
def test_projektmeta_lehnt_falsche_cli_kennungen_ab(wert):
    with pytest.raises(ValidationError):
        ProjektMeta(name="x", slug="x", modell=wert)
