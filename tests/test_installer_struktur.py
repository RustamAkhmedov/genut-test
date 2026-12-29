"""Installer: Dateinamen, Workflow, Pakete und Release-Werkzeuge passen zusammen (Feature 015 T019–T021). Privat laufen alle
Tests; im öffentlichen Repo fehlen `werkzeuge/` und `.github/`, dort bleiben die Tests zum Paketbau."""
import hashlib
import importlib.util
import json
import plistlib
import re
import subprocess
import sys
import tomllib
import xml.dom.minidom
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
PRIVAT = (WURZEL / "werkzeuge" / "oeffentlich.py").is_file()
nur_privat = pytest.mark.skipif(not PRIVAT, reason="nur im privaten Repo")
if PRIVAT:
    sys.path.insert(0, str(WURZEL / "werkzeuge"))
    import oeffentlich
    import website_version

_spec = importlib.util.spec_from_file_location("installer_bauen", WURZEL / "installer" / "bauen.py")
bauen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bauen)
NAMEN = [*bauen.DATEIEN.values(), *bauen.KOMPLETT.values()]


# ---------------------------------------------------------------- Pakete (T019)

def test_app_buendel(tmp_path):
    programm = tmp_path / "programm"
    programm.write_text("x")
    bauen.app_anlegen(tmp_path / "genUt-Installer.app", programm, "1.2.3")
    inhalt = tmp_path / "genUt-Installer.app" / "Contents"
    info = plistlib.loads((inhalt / "Info.plist").read_bytes())
    assert info["CFBundleShortVersionString"] == info["CFBundleVersion"] == "1.2.3"
    assert (inhalt / "MacOS" / info["CFBundleExecutable"]).is_file()
    assert (inhalt / "Resources" / f"{info['CFBundleIconFile']}.icns").is_file()


def test_windows_manifest_ohne_adminrechte():
    text = (WURZEL / "installer" / "paket" / "genut-installer.manifest").read_text(encoding="utf-8")
    xml.dom.minidom.parseString(text)
    assert 'level="asInvoker"' in text


def test_installer_ohne_drittpakete_und_mit_lizenzen():
    assert "require" not in (WURZEL / "installer" / "go.mod").read_text(encoding="utf-8")
    lizenzen = (WURZEL / "installer" / "ui" / "lizenzen.txt").read_text(encoding="utf-8")
    assert (WURZEL / "LICENSE").read_text(encoding="utf-8").strip() in lizenzen and "The Go Authors" in lizenzen


# ---------------------------------------------------------------- Workflow (T019)

@nur_privat
def test_workflow_installer():
    yaml = pytest.importorskip("yaml")
    text = (WURZEL / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    w = yaml.safe_load(text)
    assert w["permissions"] == {"contents": "read"} and "secrets." not in text and "gh release" not in text
    assert w[True]["push"]["tags"] == ["genut-v*"]   # YAML 1.1 liest „on“ als True
    job = w["jobs"]["installer"]
    assert job["timeout-minutes"] <= 10
    for liste in re.findall(r"'(\[\{.*?\}\])'", job["strategy"]["matrix"]["include"]):
        assert {e["system"] for e in json.loads(liste)} <= set(bauen.DATEIEN)
    laeufe = " ".join(s.get("run", "") for s in job["steps"])
    assert "go test" in laeufe and "installer/bauen.py" in laeufe and "installer/testdaten/probe.py" in laeufe


# ---------------------------------------------------------------- Release-Werkzeuge (T020)

@pytest.fixture
def artefakte(tmp_path):
    for i, name in enumerate(NAMEN):   # wie `gh run download`: je Artefakt ein Unterordner
        (tmp_path / "artefakte" / str(i)).mkdir(parents=True)
        (tmp_path / "artefakte" / str(i) / name).write_bytes(name.encode())
    return tmp_path / "artefakte"


@pytest.fixture
def werkzeug(monkeypatch):
    """`oeffentlich.main` ohne den echten Repo-Zustand: Spiegel und Voraussetzungen ersetzt."""
    monkeypatch.setattr(oeffentlich, "voraussetzungen_pruefen", lambda konfig: None)
    monkeypatch.setattr(oeffentlich, "oeffentliche_dateien", lambda: ["pyproject.toml", "versionen/genut.toml"])
    monkeypatch.setattr(oeffentlich, "VERSIONEN", ())


@nur_privat
def test_release_mit_installern(tmp_path, artefakte, werkzeug, capsys):
    assert oeffentlich.main([str(tmp_path / "spiegel"), "--zips", str(tmp_path / "rel"), "--installer", str(artefakte)]) == 0
    nummer = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    dateien = [*NAMEN, f"genut-v{nummer}.zip"]
    summen = dict(reversed(z.split("  ")) for z in (tmp_path / "rel" / "SHA256SUMS").read_text().splitlines())
    assert summen == {n: hashlib.sha256((tmp_path / "rel" / n).read_bytes()).hexdigest() for n in dateien}
    [befehl] = [z for z in capsys.readouterr().out.splitlines() if "gh release create" in z]
    assert "--draft --repo RustamAkhmedov/genut-test" in befehl and all(f"/{n}" in befehl for n in [*dateien, "SHA256SUMS"])


@nur_privat
def test_release_ohne_oder_mit_doppeltem_installer(tmp_path, artefakte, werkzeug, capsys):
    aufruf = [str(tmp_path / "spiegel"), "--zips", str(tmp_path / "rel"), "--installer", str(artefakte)]
    (artefakte / "doppelt").mkdir()
    (artefakte / "doppelt" / NAMEN[0]).touch()
    assert oeffentlich.main(aufruf) == 2 and f"mehrfach vorhanden: {NAMEN[0]}" in capsys.readouterr().err
    (artefakte / "doppelt" / NAMEN[0]).unlink()
    (artefakte / "1" / NAMEN[1]).unlink()
    assert oeffentlich.main(aufruf) == 2 and f"fehlt: {NAMEN[1]}" in capsys.readouterr().err
    assert oeffentlich.main([aufruf[0], "--installer", str(artefakte)]) == 2 and "--zips" in capsys.readouterr().err
    assert not (tmp_path / "rel" / "SHA256SUMS").exists()


@nur_privat
def test_version_json(tmp_path, artefakte):
    ordner = tmp_path / "rel"
    ordner.mkdir()
    (ordner / "genut-v1.2.3.zip").write_bytes(b"zip")
    oeffentlich.installer_dazulegen(artefakte, ordner / "genut-v1.2.3.zip")
    ziel = tmp_path / "docs" / "version.json"
    assert website_version.main([str(ordner), "--datum", "2027-02-01", "--aus", str(ziel)]) == 0
    d = json.loads(ziel.read_text(encoding="utf-8"))
    assert (d["version"], d["datum"]) == ("1.2.3", "2027-02-01") and d["pfad"].startswith("https://github.com/RustamAkhmedov/genut-test/")
    assert {s: e["name"] for s, e in d["dateien"].items()} == bauen.DATEIEN and d["zip"]["name"] == "genut-v1.2.3.zip"
    assert {s: e["name"] for s, e in d["komplett"].items()} == bauen.KOMPLETT
    for e in [*d["dateien"].values(), *d["komplett"].values(), d["zip"]]:
        assert re.fullmatch("[0-9a-f]{64}", e["sha256"]) and e["bytes"] == (ordner / e["name"]).stat().st_size
    (ordner / NAMEN[2]).write_bytes(b"anders")
    ziel.unlink()
    assert website_version.main([str(ordner), "--aus", str(ziel)]) == 2 and not ziel.exists()


# ---------------------------------------------------------------- Spiegel (T021)

@nur_privat
def test_spiegel_enthaelt_installer_aber_keine_werkzeuge():
    alle = set(oeffentlich.verfolgte_dateien())
    dateien = set(oeffentlich.oeffentliche_dateien())
    neu = {f for f in alle if f.startswith("installer/")}
    assert neu and neu | {"installer-schutz.txt"} <= dateien
    assert {"installer/testdaten/mini/config.toml", "installer/ui/index.html", "installer/README.md"} <= dateien
    assert {f for f in alle if f.startswith("docs/") and not f.startswith("docs/schule/")} <= dateien
    assert not {f for f in dateien if f.startswith((".github/", "werkzeuge/", "docs/schule/"))}


@nur_privat
def test_verfolgte_dateien_des_installers_sind_vollstaendig():
    """`.gitignore` hat schon einmal eine Datei des Mini-Release verschluckt."""
    ignoriert = subprocess.run(["git", "ls-files", "--others", "--ignored", "--exclude-standard", "installer"], cwd=WURZEL,
                               capture_output=True, text=True, check=True).stdout.split()
    assert not [f for f in ignoriert if "__pycache__" not in f and not f.endswith("/paket.zip")]   # paket.zip: nur während des Bauens


# ---------------------------------------------------------------- Zweisprachig (017 T042)

def _installer_texte() -> set[str]:
    """Alle deutschen Sätze, die Go, JavaScript und index.html übersetzen lassen."""
    ordner, texte = WURZEL / "installer", set()
    for pfad in ordner.rglob("*.go"):
        if not pfad.name.endswith("_test.go"):
            go = pfad.read_text(encoding="utf-8")
            texte |= {json.loads(f'"{s}"') for s in re.findall(r'\b(?:texte\.T|texte\.Fehler|Fehler)\("((?:[^"\\]|\\.)*)"', go)}
    fehler = (ordner / "internal/fehler/fehler.go").read_text(encoding="utf-8")
    texte |= set(re.findall(r'^\t"E_\w+":\s+\{"([^"]+)"', fehler, re.M))
    schritte = re.search(r"var schritte = .*\{(.*)\}", (ordner / "internal/ablauf/ablauf.go").read_text(encoding="utf-8"))[1]
    texte |= set(re.findall(r'"([^"]+)"', schritte))
    texte |= set(re.findall(r'\bt\("([^"]+)"', (ordner / "ui/installer.js").read_text(encoding="utf-8")))
    html = (ordner / "ui/index.html").read_text(encoding="utf-8")
    texte |= set(re.findall(r"<[^>]*\bdata-t\b[^>]*>([^<]+)<", html)) | set(re.findall(r'data-aria aria-label="([^"]+)"', html))
    return texte


def test_installer_texte_alle_englisch():
    en = json.loads((WURZEL / "installer/internal/texte/en.json").read_text(encoding="utf-8"))
    texte = _installer_texte()
    assert len(texte) > 80
    assert not texte - set(en), f"ohne Übersetzung: {sorted(texte - set(en))}"
    assert not set(en) - texte, f"nicht mehr benutzt: {sorted(set(en) - texte)}"
    platz = re.compile(r"\{\w+\}|%\.?\d*[a-z]")
    for de, e in en.items():
        assert platz.findall(de) == platz.findall(e), (de, e)
        assert not re.search(r"[äöüßÄÖÜ„]", e), e


def test_installer_erkennt_die_texte_des_setups():
    """Ablauf und Schlussseite lesen am Text, ob und wo es einen Eintrag gibt; die Sätze stehen in setup.* in beiden Sprachen."""
    setup = "".join((WURZEL / n).read_text(encoding="utf-8-sig") for n in ("setup.sh", "setup.ps1"))
    ablauf = (WURZEL / "installer/internal/ablauf/ablauf.go").read_text(encoding="utf-8")
    js = (WURZEL / "installer/ui/installer.js").read_text(encoding="utf-8")
    for satz in ("Eintrag nicht angelegt", "Entry not created"):
        assert satz in setup and satz in ablauf
    for satz in ("Startmenü", "Start menu"):
        assert satz in setup and satz in js
    assert 'L "auf dem Desktop" "on the desktop"' in setup and "/desktop/i" in js
