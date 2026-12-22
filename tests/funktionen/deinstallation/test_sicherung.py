"""Zip der Projekte (011 T004, data-model „Sicherung“, research R7/R8)."""
from __future__ import annotations

import ast
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from genut.funktionen.deinstallation import sicherung

DATEI = Path(sicherung.__file__)
JETZT = datetime(2026, 12, 20, 14, 3, 11)


def _baum(ordner: Path) -> dict[str, str]:
    return {p.relative_to(ordner).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(ordner.rglob("*")) if p.is_file() and not p.is_symlink()}


@pytest.fixture
def projekte(tmp_path):
    q = tmp_path / "genut" / "projekte"
    for slug, n in (("chemie", 3), ("mathe-integrale", 2)):
        (q / slug / "fotos").mkdir(parents=True)
        (q / slug / "projekt.json").write_text(f'{{"name": "{slug}"}}', encoding="utf-8")
        for i in range(n):
            (q / slug / "fotos" / f"{i:03}.jpg").write_bytes(os.urandom(2000 + i))
        (q / slug / "out").mkdir()
        (q / slug / "out" / "index.html").write_text("<html>ä</html>", encoding="utf-8")
    (q / "gruppen.json").write_text("[]", encoding="utf-8")
    (q / ".lernplaene").mkdir()
    (q / ".lernplaene" / "plan.json").write_text("{}", encoding="utf-8")
    (q / ".geloescht" / "alt").mkdir(parents=True)
    (q / ".geloescht" / "alt" / "projekt.json").write_text("{}", encoding="utf-8")
    (q / "leer").mkdir()
    (tmp_path / "genut" / ".env").write_text("GEMINI_API_KEY=geheim-123\n", encoding="utf-8")
    ziel = tmp_path / "Desktop"
    ziel.mkdir()
    return q, ziel


def _inhalt(zip_pfad: Path, tmp_path: Path) -> Path:
    aus = tmp_path / "entpackt"
    with zipfile.ZipFile(zip_pfad) as z:
        z.extractall(aus)
    return aus / "genut-Projekte"


def test_inhalt_bytegleich_ohne_papierkorb_und_schluessel(projekte, tmp_path):
    q, ziel = projekte
    meldungen = []
    zip_pfad = sicherung.sichern(q, ziel, melden=lambda n, m, name: meldungen.append((n, m, name)), jetzt=JETZT)
    assert zip_pfad == ziel / "genut-Projekte-2026-12-20.zip" and zip_pfad.is_file()
    assert not list(ziel.glob("*.teil"))
    erwartet = {k: v for k, v in _baum(q).items() if not k.startswith(".geloescht/")}
    entpackt = _inhalt(zip_pfad, tmp_path)
    assert _baum(entpackt) == erwartet          # SC-004
    assert (entpackt / "leer").is_dir()          # leere Ordner kommen mit
    namen = zipfile.ZipFile(zip_pfad).namelist()
    assert all(n.startswith("genut-Projekte/") for n in namen)
    assert not any(".geloescht" in n or ".env" in n for n in namen)
    roh = zip_pfad.read_bytes()
    assert b"geheim-123" not in roh
    assert meldungen == [(1, 2, "chemie"), (2, 2, "mathe-integrale")]


def test_zeitstempel_bleiben(projekte, tmp_path):
    q, ziel = projekte
    f = q / "chemie" / "projekt.json"
    os.utime(f, (1_700_000_000, 1_700_000_000))
    zip_pfad = sicherung.sichern(q, ziel, jetzt=JETZT)
    info = zipfile.ZipFile(zip_pfad).getinfo("genut-Projekte/chemie/projekt.json")
    assert datetime(*info.date_time) == datetime.fromtimestamp(1_700_000_000).replace(second=datetime.fromtimestamp(1_700_000_000).second // 2 * 2)


def test_namensfolge(tmp_path):
    ziel = tmp_path
    assert sicherung.zip_name(ziel, JETZT).name == "genut-Projekte-2026-12-20.zip"
    (ziel / "genut-Projekte-2026-12-20.zip").write_bytes(b"x")
    assert sicherung.zip_name(ziel, JETZT).name == "genut-Projekte-2026-12-20-140311.zip"
    (ziel / "genut-Projekte-2026-12-20-140311.zip").write_bytes(b"x")
    assert sicherung.zip_name(ziel, JETZT).name == "genut-Projekte-2026-12-20-140311 (2).zip"
    (ziel / "genut-Projekte-2026-12-20-140311 (2).zip").write_bytes(b"x")
    assert sicherung.zip_name(ziel, JETZT).name == "genut-Projekte-2026-12-20-140311 (3).zip"


def test_vorhandenes_zip_wird_nie_ueberschrieben(projekte):
    q, ziel = projekte
    alt = ziel / "genut-Projekte-2026-12-20.zip"
    alt.write_bytes(b"alt")
    neu = sicherung.sichern(q, ziel, jetzt=JETZT)
    assert neu != alt and alt.read_bytes() == b"alt"


def test_abbruch_loescht_teil(projekte):
    q, ziel = projekte
    with pytest.raises(sicherung.SicherungsFehler) as e:
        sicherung.sichern(q, ziel, abbruch=lambda: True, jetzt=JETZT)
    assert e.value.art == "abgebrochen" and e.value.exit_code == 7
    assert list(ziel.iterdir()) == []


def test_abbruch_mitten_drin(projekte):
    q, ziel = projekte
    zaehler = {"n": 0}

    def abbruch():
        zaehler["n"] += 1
        return zaehler["n"] > 3

    with pytest.raises(sicherung.SicherungsFehler):
        sicherung.sichern(q, ziel, abbruch=abbruch, jetzt=JETZT)
    assert list(ziel.iterdir()) == []


def test_platzmangel(projekte, monkeypatch):
    q, ziel = projekte
    monkeypatch.setattr(sicherung.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**12, 10**12, 50 * 1024 * 1024))
    with pytest.raises(sicherung.SicherungsFehler) as e:
        sicherung.sichern(q, ziel, jetzt=JETZT)
    assert e.value.art == "kein_platz" and e.value.exit_code == 4
    assert list(ziel.iterdir()) == []


def test_ziel_fehlt(projekte, tmp_path):
    q, _ = projekte
    with pytest.raises(sicherung.SicherungsFehler) as e:
        sicherung.sichern(q, tmp_path / "gibtsnicht", jetzt=JETZT)
    assert e.value.art == "ziel_fehlt" and e.value.exit_code == 3


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="Rechte unter Windows/root anders")
def test_keine_rechte(projekte):
    q, ziel = projekte
    ziel.chmod(0o500)
    try:
        with pytest.raises(sicherung.SicherungsFehler) as e:
            sicherung.sichern(q, ziel, jetzt=JETZT)
        assert e.value.art == "keine_rechte" and e.value.exit_code == 5
    finally:
        ziel.chmod(0o700)


def test_pruefung_schlaegt_fehl(projekte, monkeypatch):
    """Weicht das Zip von der Quelle ab, bleibt kein Zip liegen."""
    q, ziel = projekte
    monkeypatch.setattr(sicherung, "_pruefen", lambda teil, erwartet: (_ for _ in ()).throw(
        sicherung.SicherungsFehler("pruefung", "Größe weicht ab")))
    with pytest.raises(sicherung.SicherungsFehler) as e:
        sicherung.sichern(q, ziel, jetzt=JETZT)
    assert e.value.art == "pruefung" and e.value.exit_code == 6
    assert list(ziel.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="Symlinks unter Windows nur mit Rechten")
def test_symlinks_uebersprungen_und_gemeldet(projekte, tmp_path):
    q, ziel = projekte
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "geheim.txt").write_text("nicht mitnehmen", encoding="utf-8")
    (q / "chemie" / "link-ordner").symlink_to(draussen, target_is_directory=True)
    (q / "chemie" / "link-datei.txt").symlink_to(draussen / "geheim.txt")
    hinweise = []
    zip_pfad = sicherung.sichern(q, ziel, hinweis=hinweise.append, jetzt=JETZT)
    namen = zipfile.ZipFile(zip_pfad).namelist()
    assert not any("link-" in n for n in namen)
    assert len(hinweise) == 2 and all("übersprungen" in h for h in hinweise)


def test_fehler_haben_titel_und_tipp():
    for art in ("ziel_fehlt", "kein_platz", "keine_rechte", "pruefung", "abgebrochen", "unbekannt"):
        titel, tipp = sicherung.FEHLER[art]
        assert titel and tipp


def test_schreibtisch_linux_xdg(tmp_path, monkeypatch):
    monkeypatch.setattr(sicherung.sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path))
    schreib = tmp_path / "Schreibtisch"
    schreib.mkdir()
    monkeypatch.setattr(sicherung, "_xdg_user_dir", lambda: str(schreib))
    assert sicherung.schreibtisch() == schreib
    # xdg liefert $HOME, wenn nichts eingerichtet ist → user-dirs.dirs, dann ~/Desktop, sonst $HOME
    monkeypatch.setattr(sicherung, "_xdg_user_dir", lambda: str(tmp_path))
    assert sicherung.schreibtisch() == tmp_path
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Schreibtisch"\n', encoding="utf-8")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert sicherung.schreibtisch() == schreib
    (tmp_path / ".config" / "user-dirs.dirs").unlink()
    (tmp_path / "Desktop").mkdir()
    assert sicherung.schreibtisch() == tmp_path / "Desktop"


def test_schreibtisch_macos(tmp_path, monkeypatch):
    monkeypatch.setattr(sicherung.sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert sicherung.schreibtisch() == tmp_path
    (tmp_path / "Desktop").mkdir()
    assert sicherung.schreibtisch() == tmp_path / "Desktop"


def test_nur_standardbibliothek_und_python_38():
    """Die Skripte rufen die Datei mit irgendeinem Python ≥ 3.8 auf, ohne genut im Pfad."""
    baum = ast.parse(DATEI.read_text(encoding="utf-8"), feature_version=(3, 8))
    module = set()
    for k in ast.walk(baum):
        if isinstance(k, ast.Import):
            module |= {a.name.split(".")[0] for a in k.names}
        elif isinstance(k, ast.ImportFrom):
            assert k.level == 0, "kein relativer Import"
            module.add((k.module or "").split(".")[0])
    module.discard("__future__")
    assert module <= set(sys.stdlib_module_names), module - set(sys.stdlib_module_names)
    assert "genut" not in module


def test_als_eigener_prozess(projekte, tmp_path):
    q, ziel = projekte
    kopie = tmp_path / "anderswo" / "sicherung.py"
    kopie.parent.mkdir()
    shutil.copy(DATEI, kopie)
    r = subprocess.run([sys.executable, "-I", str(kopie), "--quelle", str(q), "--ziel", str(ziel)],
                       capture_output=True, text=True, encoding="utf-8", cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    zeilen = r.stdout.splitlines()
    assert zeilen[:2] == ["fortschritt 1 2 chemie", "fortschritt 2 2 mathe-integrale"]
    assert zeilen[-1].startswith("fertig ")
    zip_pfad = Path(zeilen[-1][len("fertig "):])
    assert zip_pfad.parent == ziel and zip_pfad.is_file()
    erwartet = {k: v for k, v in _baum(q).items() if not k.startswith(".geloescht/")}
    assert _baum(_inhalt(zip_pfad, tmp_path)) == erwartet


@pytest.mark.parametrize("fall, code", [("ziel_fehlt", 3), ("argumente", 2)])
def test_eigener_prozess_exit_codes(projekte, tmp_path, fall, code):
    q, _ = projekte
    argumente = ["--quelle", str(q), "--ziel", str(tmp_path / "fehlt")] if fall == "ziel_fehlt" else ["--quatsch"]
    r = subprocess.run([sys.executable, "-I", str(DATEI), *argumente], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == code
    assert r.stderr.strip()
