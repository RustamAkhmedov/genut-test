"""Der Claude-Adapter startet genau das Programm, das die Erkennung gefunden hat, mit vollem Pfad (Feature 005b).

Windows-Fund vom 2026-12-23: Mit npm installiert gibt es nur `claude.cmd`. Die Erkennung startete den vollen Pfad und
meldete „bereit“, der Adapter startete `claude`, und das findet Windows ohne Shell nur als `claude.exe`."""
import os
from pathlib import Path

import pytest

from genut.modelle import claude_code


@pytest.fixture
def heim(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: None)
    monkeypatch.setattr(claude_code, "ORTE_POSIX", ("~/.local/bin", "~/brew/bin"))   # nie ein echtes claude finden
    return tmp_path


def _programm(pfad: Path) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text("", encoding="utf-8")
    pfad.chmod(0o755)
    return pfad


def _lokal(heim: Path) -> Path:
    return _programm(heim / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude"))


def _which(monkeypatch, tabelle: dict[str, Path | str]):
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: str(tabelle[name]) if name in tabelle else None)


def _adapter(befehl: str) -> str:
    return claude_code.ClaudeCode({"befehl": befehl}).befehl


def test_standardbefehl_nutzt_installer_ort(heim):
    datei = _lokal(heim)
    assert _adapter("claude") == str(datei)


def test_ohne_installation_bleibt_der_befehl(heim):
    assert _adapter("claude") == "claude"
    assert _adapter("/weg/claude") == "/weg/claude"


def test_im_suchpfad_gilt_der_volle_pfad(heim, monkeypatch):
    _lokal(heim)
    da = _programm(heim / "bin" / "claude.exe")
    _which(monkeypatch, {"claude": da})
    assert _adapter("claude") == str(da)


def test_eigener_befehl_hat_vorrang(heim, monkeypatch):
    eigen, anderes = _programm(heim / "opt" / "claude.exe"), _programm(heim / "bin" / "claude.exe")
    _which(monkeypatch, {str(eigen): eigen, "claude": anderes})
    assert _adapter(str(eigen)) == str(eigen)


def test_fehlender_eigener_befehl_nimmt_claude_im_suchpfad(heim, monkeypatch):
    da = _programm(heim / "bin" / "claude.exe")
    _which(monkeypatch, {"claude": da})
    assert _adapter("/weg/claude") == str(da)


def test_npm_unter_windows_nimmt_die_exe_hinter_der_cmd(heim, monkeypatch):
    npm = heim / "AppData" / "Roaming" / "npm"
    cmd = _programm(npm / "claude.CMD")
    exe = _programm(npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    _which(monkeypatch, {"claude": cmd})
    assert claude_code.befehl_finden("claude", windows=True) == str(exe)


def test_altes_npm_unter_windows_nimmt_die_cmd_mit_vollem_pfad(heim, monkeypatch):
    npm = heim / "AppData" / "Roaming" / "npm"
    cmd = _programm(npm / "claude.cmd")
    _which(monkeypatch, {"claude": cmd})
    assert claude_code.befehl_finden("claude", windows=True) == str(cmd)
    # manche Python-Versionen liefern die Datei ohne Endung daneben (ein Shell-Skript, unter Windows nicht startbar)
    _which(monkeypatch, {"claude": _programm(npm / "claude")})
    assert claude_code.befehl_finden("claude", windows=True) == str(cmd)


def test_npm_ordner_unter_windows_auch_ohne_suchpfad(heim):
    cmd = _programm(heim / "AppData" / "Roaming" / "npm" / "claude.cmd")
    assert claude_code.befehl_finden("claude", windows=True) == str(cmd)


def test_homebrew_ohne_suchpfad(heim):
    """macOS: aus dem Finder gestartet fehlt der PATH des Terminals."""
    brew = _programm(heim / "brew" / "bin" / "claude")
    assert claude_code.befehl_finden("claude", windows=False) == str(brew)


@pytest.mark.skipif(os.name == "nt", reason="Ausführrecht gibt es nur unter POSIX")
def test_nicht_ausfuehrbare_datei_zaehlt_nicht(heim):
    _lokal(heim).chmod(0o644)
    assert claude_code.befehl_finden("claude", windows=False) is None


def test_ordner_des_programms_kommt_in_den_suchpfad(heim, monkeypatch):
    """npm-Claude startet `node` aus demselben Ordner (nvm, Homebrew); aus dem Finder fehlt der im PATH."""
    monkeypatch.setenv("PATH", "/usr/bin")
    datei = _lokal(heim)
    assert claude_code.umgebung(str(datei))["PATH"].split(os.pathsep) == [str(datei.parent), "/usr/bin"]
    assert claude_code.umgebung("claude")["PATH"] == "/usr/bin"


def test_cmd_bekommt_das_schema_nie_als_argument(heim, monkeypatch):
    """cmd.exe wertet Zeichen wie | & % auch in Anführungszeichen aus."""
    gesehen = {}

    def ausfuehren(cmd, prompt, *a, **k):
        gesehen.update(cmd=cmd, prompt=prompt)
        return '{"result": "{}", "structured_output": {}}', "", 0

    monkeypatch.setattr(claude_code.prozess, "ausfuehren", ausfuehren)
    ki = claude_code.ClaudeCode({})
    ki.befehl = "C:\\npm\\claude.CMD"
    ki.json("Hallo", {"type": "object", "pattern": "a|b"}, [])
    assert "--json-schema" not in gesehen["cmd"] and "a|b" in gesehen["prompt"]
    ki.befehl = "C:\\npm\\claude.exe"
    ki.json("Hallo", {"type": "object", "pattern": "a|b"}, [])
    assert "--json-schema" in gesehen["cmd"]
