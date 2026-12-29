"""deinstallieren.sh mit Attrappen-Installationen in tmp_path (011 T005/T007/T011, Spec US1/US4, SC-001–SC-003,
SC-006, SC-007). Nie im echten Arbeitsordner: jede Installation ist eine Kopie in tmp_path mit eigenem HOME."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="braucht bash (macOS/Linux)")

QUELLE = Path(__file__).resolve().parent.parent
SKRIPT = QUELLE / "deinstallieren.sh"
SICHERUNG = QUELLE / "genut" / "funktionen" / "deinstallation" / "sicherung.py"
GEHEIM = "GEMINI_API_KEY=geheim-xyz-123"
ABSCHNITTE = ("== Entfernt ==", "== Nicht entfernt ==", "== Deine Projekte ==",
              "== Programme, die genUt genutzt hat ==", "== Schlüssel und Browserdaten ==")


def baum(pfad: Path) -> dict[str, str]:
    """{relativer Pfad: sha256 | <ordner> | <link>} für alles unter pfad."""
    erg = {}
    if not pfad.exists():
        return erg
    for p in sorted(pfad.rglob("*")):
        rel = p.relative_to(pfad).as_posix()
        if p.is_symlink():
            erg[rel] = "<link>" + os.readlink(p)
        elif p.is_dir():
            erg[rel] = "<ordner>"
        else:
            erg[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return erg


class Inst:
    def __init__(self, tmp: Path, wurzel: Path, home: Path, projekte: Path | None, env: dict):
        self.tmp, self.wurzel, self.home, self.projekte, self.env = tmp, wurzel, home, projekte, env

    def lauf(self, *argumente: str, skript: Path | None = None, env: dict | None = None,
             timeout: float = 60) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(skript or self.wurzel / "deinstallieren.sh"), *argumente],
                              env={**self.env, **(env or {})}, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", cwd=self.home, timeout=timeout)


def _projekt(ordner: Path, slug: str) -> None:
    (ordner / slug / "fotos").mkdir(parents=True)
    (ordner / slug / "projekt.json").write_text(f'{{"name": "{slug}"}}', encoding="utf-8")
    (ordner / slug / "fotos" / "001.jpg").write_bytes(os.urandom(3000))
    (ordner / slug / "inhalt.json").write_text('{"ä": 1}', encoding="utf-8")


@pytest.fixture
def installation(tmp_path):
    def bauen(manifest: bool = True, git: str | None = None, projekte: str = "innen", schule: bool = False) -> Inst:
        w = tmp_path / "genut"
        (w / "genut" / "funktionen" / "deinstallation").mkdir(parents=True)
        (w / "pyproject.toml").write_text('[project]\nname = "genut"\nversion = "0.4.0"\n', encoding="utf-8")
        (w / "genut" / "__main__.py").write_text("# genut\n", encoding="utf-8")
        (w / "setup.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        (w / "setup.ps1").write_text("# setup\n", encoding="utf-8")
        (w / "setup.bat").write_text("@echo off\n", encoding="utf-8")
        shutil.copy(SKRIPT, w / "deinstallieren.sh")
        (w / "deinstallieren.ps1").write_text("# ps1\n", encoding="utf-8")
        (w / "deinstallieren.bat").write_text("@echo off\n", encoding="utf-8")
        shutil.copy(SICHERUNG, w / "genut" / "funktionen" / "deinstallation" / "sicherung.py")
        (w / ".venv" / "bin").mkdir(parents=True)
        (w / ".venv" / "bin" / "python").symlink_to(sys.executable)
        (w / "node_modules" / "a").mkdir(parents=True)
        (w / "node_modules" / "a" / "b.js").write_text("x", encoding="utf-8")
        (w / ".werkzeuge" / "node" / "bin").mkdir(parents=True)
        (w / ".werkzeuge" / "node" / "bin" / "node").write_text("#!/bin/sh\n", encoding="utf-8")
        (w / ".env").write_text(GEHEIM + "\n", encoding="utf-8")
        (w / "config.toml").write_text("[server]\n", encoding="utf-8")
        (w / "config.toml.bak").write_text("[server]\n", encoding="utf-8")
        (w / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        if manifest:
            (w / ".werkzeuge" / "installation.tsv").write_text(
                "# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern.\n"
                "format\t1\nversion\t0.4.0\ngeaendert\t2026-12-19T10:00:00\neintrag\tordner\tgenut\t.\n"
                "eintrag\tstartbefehl\tgenut\tstart.sh\n"
                f"eintrag\tfremd\tnie\tclaude\t{tmp_path / 'home' / '.local' / 'bin' / 'claude'}\n", encoding="utf-8")
        if git == "ordner":
            (w / ".git").mkdir()
            (w / ".git" / "HEAD").write_text("ref: refs/heads/master\n", encoding="utf-8")
        elif git == "datei":
            (w / ".git").write_text("gitdir: /irgendwo/.git/worktrees/schule\n", encoding="utf-8")
        if schule:
            (w / "versionen").mkdir()
            (w / "versionen" / "AKTIV").write_text("schule\n", encoding="utf-8")

        home = tmp_path / "home"
        (home / "Desktop").mkdir(parents=True)
        (home / ".local" / "bin").mkdir(parents=True)
        for n in ("claude", "uv"):
            (home / ".local" / "bin" / n).write_text(f"#!/bin/sh\necho {n}\n", encoding="utf-8")
        (home / ".ollama" / "models").mkdir(parents=True)
        (home / ".ollama" / "models" / "x").write_bytes(b"modell")
        (home / ".claude.json").write_text("{}", encoding="utf-8")
        (home / "Desktop" / "notiz.txt").write_text("fremd", encoding="utf-8")

        env = {"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
        if projekte == "innen":
            p = w / "projekte"
        elif projekte == "aussen":
            p = tmp_path / "daten" / "projekte"
            env["GENUT_PROJEKTE"] = str(p)
        else:
            p = None
        if p is not None:
            _projekt(p, "chemie")
            _projekt(p, "mathe")
            (p / "gruppen.json").write_text("[]", encoding="utf-8")
            (p / ".geloescht" / "alt").mkdir(parents=True)
            (p / ".geloescht" / "alt" / "projekt.json").write_text("{}", encoding="utf-8")
        return Inst(tmp_path, w, home, p, env)

    return bauen


def _unveraendert(inst: Inst, vorher: dict) -> None:
    assert baum(inst.tmp) == vorher


# ---------------------------------------------------------------- nichts ändern


def test_hilfe_aendert_nichts(installation):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf("--hilfe")
    assert r.returncode == 0 and "--projekte" in r.stdout and "--zip" in r.stdout
    _unveraendert(inst, vorher)


def test_unbekannte_option(installation):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf("--quatsch")
    assert r.returncode == 1 and "Unbekannte Option" in r.stdout + r.stderr
    _unveraendert(inst, vorher)


def test_kopie_ausserhalb_aendert_nichts(installation):
    """SC-003: ein kopiertes Skript (z. B. nach ~) löscht nie seinen Ordner."""
    inst = installation()
    kopie = inst.home / "deinstallieren.sh"
    shutil.copy(SKRIPT, kopie)
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen", skript=kopie)
    assert r.returncode == 2 and "keine genUt-Installation" in r.stdout + r.stderr
    _unveraendert(inst, vorher)


@pytest.mark.parametrize("git", ["ordner", "datei"])
def test_git_arbeitsordner_verweigert(installation, git):
    """SC-007: Git-Arbeitsordner (auch Worktree mit .git-Datei) bleiben unverändert."""
    inst = installation(git=git)
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen")
    assert r.returncode == 2 and "Git" in r.stdout + r.stderr
    _unveraendert(inst, vorher)


@pytest.mark.skipif(shutil.which("git") is None, reason="kein git")
def test_in_groesserem_repo_verweigert(installation):
    inst = installation()
    subprocess.run(["git", "init", "-q", str(inst.tmp)], check=True, capture_output=True)
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen")
    assert r.returncode == 2 and "Git" in r.stdout + r.stderr
    assert baum(inst.tmp) == vorher


def test_schule_aendert_nichts(installation):
    inst = installation(schule=True)
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen")
    assert r.returncode == 0 and "docs/schule/" in r.stdout
    _unveraendert(inst, vorher)


def test_ohne_terminal_ohne_ja(installation):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf("--kein-zip", "--projekte", "behalten")
    assert r.returncode == 2 and "--ja" in r.stdout + r.stderr
    _unveraendert(inst, vorher)


@pytest.mark.parametrize("argumente", [["--ja"], ["--ja", "--zip", "{desktop}"], ["--ja", "--kein-zip"],
                                       ["--ja", "--projekte", "behalten"], ["--ja", "--projekte", "loeschen"]])
def test_ohne_terminal_fehlende_angaben(installation, argumente):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf(*[a.format(desktop=inst.home / "Desktop") for a in argumente])
    assert r.returncode == 2, r.stdout + r.stderr
    _unveraendert(inst, vorher)


def test_projektordner_home_verweigert(installation):
    inst = installation(projekte="keine")
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen", env={"GENUT_PROJEKTE": str(inst.home)})
    assert r.returncode == 2 and "Projektordner" in r.stdout + r.stderr
    _unveraendert(inst, vorher)


def test_projektordner_enthaelt_wurzel_verweigert(installation):
    inst = installation(projekte="keine")
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen", env={"GENUT_PROJEKTE": str(inst.tmp)})
    assert r.returncode == 2
    _unveraendert(inst, vorher)


def test_zip_ziel_im_genut_ordner_verweigert(installation):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--zip", str(inst.wurzel / ".werkzeuge"), "--projekte", "behalten")
    assert r.returncode == 2
    _unveraendert(inst, vorher)


def test_zip_ziel_fehlt_ohne_aenderung(installation):
    inst = installation()
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--zip", str(inst.home / "gibtsnicht"), "--projekte", "behalten")
    assert r.returncode in (1, 2)
    _unveraendert(inst, vorher)


# ---------------------------------------------------------------- entfernen


def test_zip_und_projekte_behalten(installation):
    """US1 / SC-001 / SC-002 / SC-004."""
    inst = installation()
    projekte_vorher = baum(inst.projekte)
    home_vorher = baum(inst.home)
    r = inst.lauf("--ja", "--zip", str(inst.home / "Desktop"), "--projekte", "behalten")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(p.name for p in inst.wurzel.iterdir()) == ["LIESMICH.txt", "projekte"]
    liesmich = (inst.wurzel / "LIESMICH.txt").read_text(encoding="utf-8")
    assert liesmich.splitlines()[0] == "genut-deinstalliert" and "projekte" in liesmich
    assert baum(inst.projekte) == projekte_vorher
    zips = list((inst.home / "Desktop").glob("genut-Projekte-*.zip"))
    assert len(zips) == 1
    home_nachher = baum(inst.home)
    neu = set(home_nachher) - set(home_vorher)
    assert neu == {f"Desktop/{zips[0].name}"}
    assert {k: v for k, v in home_nachher.items() if k not in neu} == home_vorher
    with zipfile.ZipFile(zips[0]) as z:
        assert z.testzip() is None
        namen = set(z.namelist())
    assert "genut-Projekte/chemie/fotos/001.jpg" in namen and not any(".geloescht" in n for n in namen)
    assert "Projekt 1 von 2" in r.stdout
    assert GEHEIM not in r.stdout


def test_projekte_loeschen_ohne_zip(installation):
    inst = installation()
    home_vorher = baum(inst.home)
    r = inst.lauf("--ja", "--projekte", "loeschen", "--kein-zip")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.wurzel.exists()
    assert baum(inst.home) == home_vorher


def test_ohne_projekte(installation):
    inst = installation(projekte="keine")
    r = inst.lauf("--ja")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.wurzel.exists()


def test_projekte_aussen_loeschen(installation):
    inst = installation(projekte="aussen")
    (inst.projekte / "fremd.txt").write_text("bleibt", encoding="utf-8")
    r = inst.lauf("--ja", "--projekte", "loeschen", "--kein-zip")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.wurzel.exists()
    assert sorted(p.name for p in inst.projekte.iterdir()) == ["fremd.txt"]


def test_projekte_aussen_leer_wird_entfernt(installation):
    inst = installation(projekte="aussen")
    r = inst.lauf("--ja", "--projekte", "loeschen", "--kein-zip")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.projekte.exists() and inst.projekte.parent.exists()


def test_projekte_aussen_behalten(installation):
    inst = installation(projekte="aussen")
    vorher = baum(inst.projekte)
    r = inst.lauf("--ja", "--projekte", "behalten", "--kein-zip")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.wurzel.exists() and baum(inst.projekte) == vorher


def test_zweiter_lauf_schon_entfernt(installation):
    """SC-006: Rest (LIESMICH.txt + projekte/) → „schon entfernt“, Exit 0, nichts geändert."""
    inst = installation()
    assert inst.lauf("--ja", "--kein-zip", "--projekte", "behalten").returncode == 0
    shutil.copy(SKRIPT, inst.wurzel / "deinstallieren.sh")
    vorher = baum(inst.tmp)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0 and "schon entfernt" in r.stdout
    assert baum(inst.tmp) == vorher


def test_unterbrochener_lauf_wird_fertig(installation):
    """Merkmale noch da, node_modules schon weg: der zweite Lauf räumt fertig auf."""
    inst = installation()
    shutil.rmtree(inst.wurzel / "node_modules")
    (inst.wurzel / ".env").unlink()
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(p.name for p in inst.wurzel.iterdir()) == ["LIESMICH.txt", "projekte"]


def test_unterbrochen_nach_liesmich(installation):
    """Abbruch nach dem Schreiben von LIESMICH.txt, Merkmale noch da: zweiter Lauf entfernt den Rest."""
    inst = installation()
    (inst.wurzel / "LIESMICH.txt").write_text("genut-deinstalliert\n", encoding="utf-8")
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not inst.wurzel.exists()


# ---------------------------------------------------------------- läuft genut?


def _prozess(argumente: list[str]) -> subprocess.Popen:
    p = subprocess.Popen(argumente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=p.wait, daemon=True).start()   # Zombie sofort abholen
    return p


def _genut_prozess() -> subprocess.Popen:
    return _prozess([sys.executable, "-c", "import time; time.sleep(60)", "genut", "serve"])


def _pid_datei(inst: Inst, pid: int) -> None:
    (inst.wurzel / ".werkzeuge" / "server.pid").write_text(f"{pid} 8765\n", encoding="utf-8")


def test_laufender_server_ohne_terminal_verweigert(installation):
    inst = installation()
    p = _genut_prozess()
    try:
        _pid_datei(inst, p.pid)
        vorher = baum(inst.tmp)
        r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
        assert r.returncode == 2 and "genUt läuft" in r.stdout + r.stderr
        assert baum(inst.tmp) == vorher and p.poll() is None
    finally:
        p.kill()


def test_warte_auf_beendet_laufenden_server(installation):
    inst = installation()
    fertig = _prozess(["true"])
    time.sleep(0.3)
    p = _genut_prozess()
    try:
        _pid_datei(inst, p.pid)
        r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten", "--warte-auf", str(fertig.pid))
        assert r.returncode == 0, r.stdout + r.stderr
        for _ in range(50):
            if p.poll() is not None:
                break
            time.sleep(0.1)
        assert p.poll() is not None, "genut-Prozess läuft noch"
        assert sorted(x.name for x in inst.wurzel.iterdir()) == ["LIESMICH.txt", "projekte"]
    finally:
        p.kill()


def test_warte_auf_wartet_bis_ende(installation):
    inst = installation()
    p = _prozess(["sleep", "1.5"])
    start = time.monotonic()
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten", "--warte-auf", str(p.pid))
    assert r.returncode == 0, r.stdout + r.stderr
    assert time.monotonic() - start >= 1.2


def test_veraltete_pid_datei_wird_ignoriert(installation):
    inst = installation()
    tot = _prozess(["true"])
    time.sleep(0.3)
    _pid_datei(inst, tot.pid)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0, r.stdout + r.stderr


def test_fremder_prozess_in_pid_datei_wird_nicht_beendet(installation):
    """Wiederverwendete PID: ein Prozess, der nicht genut ist, wird nie beendet."""
    inst = installation()
    p = _prozess(["sleep", "30"])
    try:
        _pid_datei(inst, p.pid)
        r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
        assert r.returncode == 0, r.stdout + r.stderr
        assert p.poll() is None
    finally:
        p.kill()


def _fenster_prozess(profil: Path) -> subprocess.Popen:
    """Attrappe des Browsers im App-Fenster: hält sein Profil offen und schreibt immer wieder hinein."""
    (profil / "Default").mkdir(parents=True)
    return _prozess([sys.executable, "-c", "import os, sys, time\nwhile True:\n"
                     " d = sys.argv[1].split('=', 1)[1] + '/Default'\n os.makedirs(d, exist_ok=True)\n"
                     " open(d + '/x', 'w').close()\n time.sleep(0.02)", f"--user-data-dir={profil}"])


def test_offenes_app_fenster_wird_geschlossen(installation):
    """013 SC-004: sonst legte der Browser sein Profil im gelöschten Ordner wieder an. Andere Browser bleiben offen."""
    inst = installation()
    eigen = _fenster_prozess(inst.wurzel / ".werkzeuge" / "fenster" / "profil")
    fremd = _fenster_prozess(inst.tmp / "genut2" / ".werkzeuge" / "fenster" / "profil")
    try:
        time.sleep(0.3)
        r = inst.lauf("--ja", "--kein-zip", "--projekte", "loeschen")
        assert r.returncode == 0, r.stdout + r.stderr
        time.sleep(0.3)
        assert eigen.poll() is not None and fremd.poll() is None
        assert not inst.wurzel.exists()
    finally:
        eigen.kill()
        fremd.kill()


# ---------------------------------------------------------------- Bericht und Anleitung (T007, T011)


def test_bericht_datei(installation):
    inst = installation()
    bericht = inst.home / "Desktop" / "genut-entfernt-2026-12-20.txt"
    r = inst.lauf("--ja", "--zip", str(inst.home / "Desktop"), "--projekte", "behalten", "--bericht", str(bericht))
    assert r.returncode == 0, r.stdout + r.stderr
    text = bericht.read_text(encoding="utf-8")
    for a in ABSCHNITTE:
        assert a in text and a in r.stdout
    assert "geheim-xyz" not in text and "GEMINI_API_KEY=" not in text
    assert str(inst.projekte) in text and "genut-Projekte-" in text
    assert "Widerrufe deine API-Schlüssel beim Anbieter, wenn du sie nicht mehr brauchst." in text
    assert "Andere Programme können es ebenfalls nutzen." in text and "genUt hat es nicht entfernt." in text
    assert "So nutzt du sie woanders" in text


def test_bericht_schreibtisch_gesperrt(installation):
    """macOS kann den Schreibtisch verweigern: dann liegt der Bericht im Benutzerordner."""
    inst = installation()
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten", "--bericht", str(inst.home / "gibtsnicht" / "bericht.txt"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "== Entfernt ==" in (inst.home / "bericht.txt").read_text(encoding="utf-8")


def test_bericht_mit_manifest(installation):
    inst = installation(manifest=True)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0
    abschnitt = r.stdout.split("== Programme, die genUt genutzt hat ==")[1]
    claude = abschnitt.split("Claude Code")[1].splitlines()[0]
    assert "vom genUt-Setup installiert" in claude
    assert "uv" in abschnitt and "Ollama" in abschnitt and "Git" in abschnitt


def test_bericht_ohne_manifest(installation):
    """US4: ohne Manifest alle vier Programme mit „falls vorhanden“."""
    inst = installation(manifest=False)
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0, r.stdout + r.stderr
    abschnitt = r.stdout.split("== Programme, die genUt genutzt hat ==")[1].split("== Schlüssel")[0]
    assert "vom genUt-Setup installiert" not in abschnitt
    for programm in ("Claude Code", "uv", "Ollama", "Git"):
        assert programm in abschnitt
    assert abschnitt.count("falls vorhanden") >= 4


def test_manifest_format_2_wie_ohne_manifest(installation):
    inst = installation(manifest=True)
    m = inst.wurzel / ".werkzeuge" / "installation.tsv"
    m.write_text(m.read_text(encoding="utf-8").replace("format\t1", "format\t2"), encoding="utf-8")
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "vom genUt-Setup installiert" not in r.stdout
    assert "Format" in r.stdout   # Hinweis: Manifest unbekannt


def test_manifest_eintrag_ausserhalb_bleibt_und_fehlender_pfad(installation):
    """FR-013/US3 Szenario 4: Einträge außerhalb nur, wenn sie nachweislich auf genut zeigen; fehlende Pfade
    werden ohne Fehler übersprungen."""
    inst = installation(manifest=True)
    fremd_desktop = inst.home / ".local" / "share" / "applications"
    fremd_desktop.mkdir(parents=True)
    andere = fremd_desktop / "andere.desktop"
    andere.write_text("[Desktop Entry]\nExec=/opt/anderes/start.sh\n", encoding="utf-8")
    eigene = fremd_desktop / "genut.desktop"
    eigene.write_text(f"[Desktop Entry]\nExec={inst.wurzel}/start.sh\nPath={inst.wurzel}\n", encoding="utf-8")
    m = inst.wurzel / ".werkzeuge" / "installation.tsv"
    m.write_text(m.read_text(encoding="utf-8")
                 + f"eintrag\tstartmenue\tgenut\t{andere}\n"
                 + f"eintrag\tstartmenue\tgenut\t{eigene}\n"
                 + f"eintrag\tstartmenue\tgenut\t{fremd_desktop / 'gibtsnicht.desktop'}\n"
                 + f"eintrag\tordner\tgenut\t{inst.home / 'Desktop'}\n", encoding="utf-8")
    r = inst.lauf("--ja", "--kein-zip", "--projekte", "behalten")
    assert r.returncode in (0, 1), r.stdout + r.stderr
    assert andere.exists() and not eigene.exists()
    assert (inst.home / "Desktop" / "notiz.txt").exists()
    assert str(andere) in r.stdout   # unter „Nicht entfernt“ mit Grund


# ---------------------------------------------------------------- Englisch (017 T043)

ENGLISCH = ("== Removed ==", "== Not removed ==", "== Your projects ==", "== Programs that genUt used ==",
            "== Keys and browser data ==")
DEUTSCH = re.compile(r"[äöüßÄÖÜ„]|\b(ist|wird|wurde|nicht|und|oder|(?<!genut-)Projekte|Ordner)\b")


@pytest.mark.parametrize("wahl", ["behalten", "loeschen"])
@pytest.mark.parametrize("weg", ["schalter", "umgebung"])
def test_deinstallieren_auf_englisch(installation, wahl, weg):
    """`--sprache en` oder GENUT_SPRACHE von der App: gleiches Ergebnis, Bericht und LIESMICH.txt englisch."""
    inst = installation()
    texte = inst.wurzel / "genut/daten/texte"
    texte.mkdir(parents=True)
    shutil.copy(QUELLE / "genut/daten/texte/en.json", texte)
    bericht = inst.home / "Desktop" / "bericht.txt"
    r = inst.lauf("--ja", "--zip", str(inst.home / "Desktop"), "--projekte", wahl, "--bericht", str(bericht),
                  *(["--sprache", "en"] if weg == "schalter" else []), env={"GENUT_SPRACHE": "en"} if weg == "umgebung" else {})
    assert r.returncode == 0, r.stdout + r.stderr
    text = bericht.read_text(encoding="utf-8")
    assert all(a in text for a in ENGLISCH) and "installed by the genUt setup" in text
    for was in (text, r.stdout + r.stderr):
        assert not DEUTSCH.search(was), DEUTSCH.search(was)[0] + "\n" + was
    assert len(list((inst.home / "Desktop").glob("genut-Projekte-*.zip"))) == 1
    if wahl == "behalten":
        liesmich = (inst.wurzel / "LIESMICH.txt").read_text(encoding="utf-8")
        assert liesmich.startswith("genut-deinstalliert\ngenUt was removed from this folder on ") and not DEUTSCH.search(liesmich)
        assert (inst.wurzel / "projekte/chemie/projekt.json").is_file()
    else:
        assert not inst.wurzel.exists()


def test_sicherung_meldet_fehler_auf_englisch(installation):
    inst = installation()
    r = subprocess.run([sys.executable, "-I", str(QUELLE / "genut/funktionen/deinstallation/sicherung.py"), "--quelle",
                        str(inst.projekte), "--ziel", str(inst.tmp / "gibtsnicht")], capture_output=True, text=True,
                       encoding="utf-8", env={**inst.env, "GENUT_SPRACHE": "en"})
    assert r.returncode == 3 and not DEUTSCH.search(r.stderr.replace("genut-Projekte", "")), r.stderr
