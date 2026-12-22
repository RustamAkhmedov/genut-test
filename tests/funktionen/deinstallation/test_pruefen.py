"""Zustand der Installation für den Knopf (011 T017, data-model „genut-Installation“): alles in `tmp_path`, nie im
echten Arbeitsordner."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from genut import config, installation
from genut.funktionen.deinstallation import pruefen


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    """Wegwerf-Installation `tmp_path/genut` mit Skript und zwei Projekten, eigenes HOME."""
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    w = tmp_path / "genut"
    (w / "genut").mkdir(parents=True)
    (w / "versionen").mkdir()
    (w / "deinstallieren.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    for slug in ("chemie", "mathe"):
        (w / "projekte" / slug).mkdir(parents=True)
        (w / "projekte" / slug / "projekt.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config, "WURZEL", w)
    monkeypatch.delenv("GENUT_PROJEKTE", raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(pruefen, "_windows", lambda: False)
    monkeypatch.setattr(pruefen.sicherung, "schreibtisch", lambda: home / "Desktop")
    return w


def test_normalfall(umgebung):
    z = pruefen.zustand()
    assert z["moeglich"] is True and z["grund"] is None
    assert z["wurzel"] == str(umgebung)
    assert z["projekte"] == {"pfad": str(umgebung / "projekte"), "innen": True, "anzahl": 2}
    assert z["schreibtisch"] == str(umgebung.parent / "home" / "Desktop")
    assert z["entfernt_wird"] == [str(umgebung)]
    assert z["fremd"] == [{"programm": p, "vom_setup": False} for p in ("claude", "uv", "ollama", "git")]
    assert z["von_hand"] == {"datei": str(umgebung / "deinstallieren.sh"),
                             "befehl": f"cd '{umgebung}' && ./deinstallieren.sh"}
    assert "laeuft" not in z                      # kommt erst von der Route


def test_nur_ordner_mit_projekt_json_zaehlen(umgebung):
    (umgebung / "projekte" / "leer").mkdir()
    (umgebung / "projekte" / "datei.txt").write_text("x", encoding="utf-8")
    (umgebung / "projekte" / ".geloescht" / "alt").mkdir(parents=True)
    assert pruefen.zustand()["projekte"]["anzahl"] == 2


def test_projektordner_fehlt_noch(umgebung):
    shutil.rmtree(umgebung / "projekte")
    z = pruefen.zustand()
    assert z["moeglich"] is True and z["projekte"] == {"pfad": str(umgebung / "projekte"), "innen": True, "anzahl": 0}


@pytest.mark.parametrize("als", ["ordner", "datei"])
def test_git_arbeitsordner_wird_verweigert(umgebung, als):
    if als == "ordner":
        (umgebung / ".git").mkdir()
    else:   # Worktree: .git ist eine Datei
        (umgebung / ".git").write_text("gitdir: /irgendwo\n", encoding="utf-8")
    z = pruefen.zustand()
    assert z["moeglich"] is False and z["grund"] == "git"


@pytest.mark.skipif(shutil.which("git") is None, reason="kein git")
def test_git_ordner_ueber_dem_genut_ordner(umgebung):
    subprocess.run(["git", "init", "-q", str(umgebung.parent)], check=True)
    assert pruefen.zustand()["grund"] == "git"


def test_git_haengt_nicht_bei_zeitueberschreitung(umgebung, monkeypatch):
    def langsam(*a, **kw):
        raise subprocess.TimeoutExpired("git", 5)

    monkeypatch.setattr(pruefen.subprocess, "run", langsam)
    monkeypatch.setattr(pruefen.shutil, "which", lambda n: "/usr/bin/git")
    assert pruefen.zustand()["moeglich"] is True


def test_schul_version(umgebung):
    (umgebung / "versionen" / "AKTIV").write_text("schule\n", encoding="utf-8")
    z = pruefen.zustand()
    assert z["moeglich"] is False and z["grund"] == "schule"
    (umgebung / "versionen" / "AKTIV").write_text("genut\n", encoding="utf-8")
    assert pruefen.zustand()["grund"] is None


def test_skript_fehlt(umgebung):
    (umgebung / "deinstallieren.sh").unlink()
    z = pruefen.zustand()
    assert z["moeglich"] is False and z["grund"] == "kein_skript"


def test_windows_braucht_die_ps1_und_nennt_die_bat(umgebung, monkeypatch):
    monkeypatch.setattr(pruefen, "_windows", lambda: True)
    assert pruefen.zustand()["grund"] == "kein_skript"            # nur die .sh liegt da
    (umgebung / "deinstallieren.ps1").write_text("", encoding="utf-8")
    z = pruefen.zustand()
    assert z["grund"] is None
    assert z["von_hand"]["datei"].endswith("deinstallieren.bat")
    assert z["von_hand"]["befehl"] == f'cd /d "{umgebung}" && deinstallieren.bat'


def test_projektordner_ist_home_ungueltig(umgebung, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", str(umgebung.parent / "home"))
    z = pruefen.zustand()
    assert z["moeglich"] is False and z["grund"] == "projektordner_ungueltig"


def test_projektordner_ueber_dem_genut_ordner_ungueltig(umgebung, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", str(umgebung.parent))
    assert pruefen.zustand()["grund"] == "projektordner_ungueltig"


def test_projektordner_laufwerkswurzel_ungueltig(umgebung, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", Path(umgebung.anchor).as_posix())
    assert pruefen.zustand()["grund"] == "projektordner_ungueltig"


def test_projektordner_ausserhalb_ist_gueltig(umgebung, monkeypatch):
    aussen = umgebung.parent / "meine-projekte"
    (aussen / "bio").mkdir(parents=True)
    (aussen / "bio" / "projekt.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GENUT_PROJEKTE", str(aussen))
    z = pruefen.zustand()
    assert z["moeglich"] is True and z["projekte"] == {"pfad": str(aussen), "innen": False, "anzahl": 1}


def test_relativer_projektordner_gilt_ab_dem_genut_ordner(umgebung, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", "lernen")
    assert pruefen.zustand()["projekte"]["pfad"] == str(umgebung / "lernen")


def test_reihenfolge_der_gruende(umgebung, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", str(umgebung.parent / "home"))
    (umgebung / "deinstallieren.sh").unlink()
    assert pruefen.zustand()["grund"] == "kein_skript"
    (umgebung / "versionen" / "AKTIV").write_text("schule\n", encoding="utf-8")
    assert pruefen.zustand()["grund"] == "schule"
    (umgebung / ".git").mkdir()
    assert pruefen.zustand()["grund"] == "git"


def test_fremd_aus_dem_manifest(umgebung):
    installation.eintragen("fremd", "nie", "claude", "/home/lea/.local/bin/claude")
    installation.eintragen("fremd", "nie", "ollama", "brew")
    installation.eintragen("ordner", "genut", ".")
    fremd = {f["programm"]: f["vom_setup"] for f in pruefen.zustand()["fremd"]}
    assert fremd == {"claude": True, "uv": False, "ollama": True, "git": False}


def test_fremd_bei_unbekanntem_manifestformat_wie_ohne_manifest(umgebung):
    datei = umgebung / ".werkzeuge" / "installation.tsv"
    datei.parent.mkdir()
    datei.write_text("format\t2\neintrag\tfremd\tnie\tclaude\t/x\n", encoding="utf-8", newline="\n")
    assert not any(f["vom_setup"] for f in pruefen.zustand()["fremd"])


# ---------------------------------------------------------------- was entfernt wird


def test_manifest_eintraege_ausserhalb_nur_nach_pruefung(umgebung, tmp_path):
    ok, fremd = tmp_path / "menue" / "genut.desktop", tmp_path / "menue" / "anders.desktop"
    ok.parent.mkdir()
    ok.write_text(f"[Desktop Entry]\nName=genut\nExec={umgebung}/start.sh\nPath={umgebung}\n", encoding="utf-8")
    fremd.write_text("[Desktop Entry]\nName=anders\nExec=/opt/anders/start.sh\n", encoding="utf-8")
    installation.eintragen("startmenue", "genut", str(ok))
    installation.eintragen("startmenue", "genut", str(fremd))                       # zeigt woanders hin
    installation.eintragen("startmenue", "genut", str(tmp_path / "menue" / "weg.desktop"))   # gibt es nicht mehr
    installation.eintragen("startbefehl", "genut", "start.sh")                      # in der Wurzel
    z = pruefen.zustand()
    assert z["entfernt_wird"] == [str(umgebung), str(ok)]


def test_windows_verknuepfung_nur_wenn_sie_auf_start_bat_zeigt(umgebung, tmp_path, monkeypatch):
    monkeypatch.setattr(pruefen, "_windows", lambda: True)
    (umgebung / "deinstallieren.ps1").write_text("", encoding="utf-8")
    desktop = umgebung.parent / "home" / "Desktop"
    eigene, fremde = desktop / "gen_Ut.lnk", tmp_path / "andere" / "mein.lnk"
    fremde.parent.mkdir()
    eigene.write_bytes(b"lnk")
    fremde.write_bytes(b"lnk")
    ziele = {str(eigene): str(umgebung / "start.bat"), str(fremde): str(tmp_path / "anders" / "start.bat")}
    monkeypatch.setattr(pruefen, "_lnk_ziel", lambda pfad: ziele.get(str(pfad)))
    installation.eintragen("verknuepfung", "genut", str(fremde))                   # Manifest nennt eine fremde
    z = pruefen.zustand()
    assert z["entfernt_wird"] == [str(umgebung), str(eigene)]                       # bekannter Name ohne Manifest-Eintrag


def test_eintraege_des_setups_auch_ohne_manifest(umgebung):
    """013: App-Suche (Linux) und ~/Applications (macOS) an den festen Orten, nur wenn sie hierher zeigen."""
    home = umgebung.parent / "home"
    apps = home / ".local" / "share" / "applications"
    apps.mkdir(parents=True)
    (apps / "genut-genut.desktop").write_text(f'[Desktop Entry]\nExec="{umgebung}/.venv/bin/python" -m genut fenster\n'
                                              f"Path={umgebung}\n", encoding="utf-8")
    (apps / "genut-privat.desktop").write_text(f"[Desktop Entry]\nPath={umgebung}2\n", encoding="utf-8")
    for name, ordner in (("genUt", str(umgebung)), ("genUt privat", "/opt/anders")):
        starter = home / "Applications" / f"{name}.app" / "Contents" / "MacOS" / "genut"
        starter.parent.mkdir(parents=True)
        starter.write_text(f'#!/bin/bash\ncd "{ordner}" || exit 1\n', encoding="utf-8")
    assert pruefen.zustand()["entfernt_wird"] == [str(umgebung), str(apps / "genut-genut.desktop"),
                                                  str(home / "Applications" / "genUt.app")]


def test_windows_eintraege_auf_pythonw(umgebung, monkeypatch):
    home = umgebung.parent / "home"
    monkeypatch.setattr(pruefen, "_windows", lambda: True)
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    (umgebung / "deinstallieren.ps1").write_text("", encoding="utf-8")
    menue = home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    menue.mkdir(parents=True)
    pyw = umgebung / ".venv" / "Scripts" / "pythonw.exe"
    ziele = {menue / "genUt.lnk": pyw, home / "Desktop" / "genUt.lnk": pyw, home / "Desktop" / "genUt privat.lnk": "/x/pythonw.exe"}
    for lnk in ziele:
        lnk.write_bytes(b"lnk")
    monkeypatch.setattr(pruefen, "_lnk_ziel", lambda pfad: str(ziele[pfad]))
    assert pruefen.zustand()["entfernt_wird"] == [str(umgebung), str(home / "Desktop" / "genUt.lnk"), str(menue / "genUt.lnk")]


def test_windows_lnk_ziel_nicht_lesbar_wird_weggelassen(umgebung, monkeypatch):
    monkeypatch.setattr(pruefen, "_windows", lambda: True)
    (umgebung / "deinstallieren.ps1").write_text("", encoding="utf-8")
    (umgebung.parent / "home" / "Desktop" / "gen_Ut.lnk").write_bytes(b"lnk")
    monkeypatch.setattr(pruefen, "_lnk_ziel", lambda pfad: None)
    assert pruefen.zustand()["entfernt_wird"] == [str(umgebung)]


def test_lnk_ziel_ruft_powershell_mit_zeitlimit(monkeypatch, tmp_path):
    aufrufe = []

    def run(cmd, **kw):
        aufrufe.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout="C:\\x\\start.bat\r\n", stderr="")

    monkeypatch.setattr(pruefen.subprocess, "run", run)
    assert pruefen._lnk_ziel(tmp_path / "a'b.lnk") == "C:\\x\\start.bat"
    cmd, kw = aufrufe[0]
    assert cmd[0] in ("powershell", "powershell.exe") and kw["timeout"] <= 10
    assert "a''b.lnk" in cmd[-1]                      # Hochkomma im Pfad wird für PowerShell verdoppelt

    def kaputt(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(pruefen.subprocess, "run", kaputt)
    assert pruefen._lnk_ziel(tmp_path / "x.lnk") is None


def test_von_hand_befehl_mit_hochkomma_und_leerzeichen_im_pfad(tmp_path, monkeypatch):
    w = tmp_path / "Lea's genut"
    monkeypatch.setattr(pruefen, "_windows", lambda: False)
    assert pruefen._von_hand(w)["befehl"] == f"cd '{tmp_path}/Lea'\\''s genut' && ./deinstallieren.sh"
