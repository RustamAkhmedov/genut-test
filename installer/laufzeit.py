"""Python, Node.js und Pakete für den Komplett-Installer zusammenstellen (Feature 020 T003).

    python installer/laufzeit.py windows|macos|linux --programm <genut-vX.zip> --aus <paket.zip> [--cache <ordner>]
    python installer/laufzeit.py --pakete-neu        installer/pakete.txt aus pyproject.toml neu festlegen
    python installer/laufzeit.py --downloads-neu     installer/downloads.txt (uv und Node.js für das Setup) neu festlegen

Läuft auf einem Rechner mit `uv` für alle drei Systeme. Grundlage ist immer das Programm-Zip des Releases; dazu kommt
`.werkzeuge/mitgebracht/` mit `umgebung/` (ein ganzes Python samt Paketen, wird zu `.venv`), `node/` und `stand.txt`.
Was heruntergeladen wird, steht mit Prüfsummen in laufzeit.toml und pakete.txt. Nur Standardbibliothek.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from email.parser import HeaderParser
from pathlib import Path, PurePosixPath

INSTALLER = Path(__file__).resolve().parent
WURZEL = INSTALLER.parent
PAKETE = INSTALLER / "pakete.txt"
DOWNLOADS = INSTALLER / "downloads.txt"
sys.path.insert(0, str(WURZEL))
from genut import pakete_stand  # noqa: E402

MITGEBRACHT = ".werkzeuge/mitgebracht"
SYSTEME = ("windows", "macos", "linux")

# Entwicklerteile, die genUt nie lädt
WEG_ORDNER = {"tests", "test", "__pycache__", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data"}
WEG_ENDUNG = {".pyi", ".a", ".lib", ".pdb"}
WEG_PAKETTEILE = ("rdkit/Contrib", "rdkit/Data", "rdkit/sping", "rdkit-stubs", "bin")     # numpy.f2py und numpy.typing holt `from numpy import *` (SymPy)
# Oberfläche und Terminal-Hilfen, dazu _dbm: Berkeley DB (Sleepycat) verlangt offenen Quelltext von allem, was es nutzt
WEG_MODULE = re.compile(r"^(_dbm|_gdbm|readline|_curses|_curses_panel|_tkinter|_test\w*|_ctypes_test|_xxtestfuzz|xxlimited\w*|_avif)\.(.*\.)?(so|pyd)$", re.I)
# GPL (nicht LGPL) dürfte nicht einfach mit in das Paket
GPL_DATEI = re.compile(r"(lib)?(x26[45]|gdbm|readline)[-.\d]", re.I)


class Baufehler(SystemExit):
    pass


def konfig() -> dict:
    return tomllib.loads((INSTALLER / "laufzeit.toml").read_text(encoding="utf-8"))


def holen(url: str, sha256: str, cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    datei = cache / url.rsplit("/", 1)[1].replace("%2B", "+")
    if not datei.is_file():
        with urllib.request.urlopen(url, timeout=120) as r, open(datei.with_suffix(".teil"), "wb") as f:
            shutil.copyfileobj(r, f)
        datei.with_suffix(".teil").replace(datei)
    with open(datei, "rb") as f:
        ist = hashlib.file_digest(f, "sha256").hexdigest()
    if ist != sha256:
        datei.unlink()
        raise Baufehler(f"{url}: Prüfsumme stimmt nicht ({ist})")
    return datei


def python_pakete() -> list[str]:
    return tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]


# 2025.9.3 ist die letzte Fassung von RDKit, die es für Macs mit Intel-Prozessor fertig gibt (30.12.2026)
INTEL_MAC = 'sys_platform == "darwin" and platform_machine == "x86_64"'
NUR_HIER = f"rdkit==2025.9.3 ; {INTEL_MAC}\nrdkit>=2026 ; {INTEL_MAC.replace('==', '!=').replace(' and ', ' or ')}\n"


def pakete_neu() -> None:
    """Gilt für jedes Python, das `pakete_stand.taugt` annimmt: Das Setup installiert daraus, der Komplett-Installer auch.
    Eine Woche Abstand: Untergeschobene Fassungen fallen meist in den ersten Tagen auf."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "nur-hier.in").write_text(NUR_HIER, encoding="utf-8")
        subprocess.run(["uv", "pip", "compile", "pyproject.toml", str(Path(tmp) / "nur-hier.in"), "--universal", "--python-version", "3.11", "--generate-hashes",
                        "--no-header", "--no-annotate", "--upgrade", "--exclude-newer", "7 days", "-q", "-o", str(PAKETE)], cwd=WURZEL, check=True)


def downloads_neu(cache: Path) -> None:
    """Prüfsummen aus den Listen der Hersteller; jede Datei wird einmal geladen und nachgerechnet."""
    def lesen(url: str) -> dict[str, str]:
        with urllib.request.urlopen(url, timeout=60) as r:
            return {name.lstrip("*"): summe for summe, name in (z.split() for z in r.read().decode().splitlines() if z.strip())}

    k = konfig()
    quellen = [("uv", k["uv"], f"https://github.com/astral-sh/uv/releases/download/{k['uv']}/", "sha256.sum", {
        "windows-x64": "uv-x86_64-pc-windows-msvc.zip", "windows-arm64": "uv-aarch64-pc-windows-msvc.zip", "macos-arm64": "uv-aarch64-apple-darwin.tar.gz",
        "macos-x64": "uv-x86_64-apple-darwin.tar.gz", "linux-x64": "uv-x86_64-unknown-linux-gnu.tar.gz", "linux-arm64": "uv-aarch64-unknown-linux-gnu.tar.gz"})]
    for name, nummer in (("node", k["node"]), ("node-alt", k["node_alt"])):
        quellen.append((name, nummer, f"https://nodejs.org/dist/v{nummer}/", "SHASUMS256.txt", {
            f"{s}-{a}": f"node-v{nummer}-{ {'windows': 'win', 'macos': 'darwin'}.get(s, s)}-{a}.{'zip' if s == 'windows' else 'tar.gz'}" for s in SYSTEME for a in ("x64", "arm64")}))
    zeilen = ["# Was setup.sh und setup.ps1 laden: Name, System, Version, Prüfsumme (SHA-256), Adresse. Erzeugt von installer/laufzeit.py --downloads-neu"]
    for name, nummer, basis, liste, dateien in quellen:
        summen = lesen(basis + liste)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda d: holen(basis + d, summen[d], cache), dateien.values()))
        for system, datei in dateien.items():
            zeilen.append(f"{name} {system} {nummer} {summen[datei]} {basis}{datei}")
    DOWNLOADS.write_text("\n".join(zeilen) + "\n", encoding="utf-8", newline="\n")


def kuerzen(umgebung: Path, pakete: Path) -> None:
    for teil in WEG_PAKETTEILE:
        shutil.rmtree(pakete / teil, ignore_errors=True)
    for pfad in sorted(umgebung.rglob("*"), reverse=True):       # Inhalt vor Ordner
        if pfad.is_dir() and not pfad.is_symlink():
            if pfad.name in WEG_ORDNER:
                shutil.rmtree(pfad)
        elif pfad.suffix in WEG_ENDUNG or WEG_MODULE.match(pfad.name):
            pfad.unlink()


def umgebung_bauen(system: str, python: Path, ziel: Path) -> Path:
    """Das entpackte Python nach `ziel` in der Form einer `.venv`; liefert den Ordner der Pakete. Ohne Verknüpfungen:
    Der Installer packt nur schlichte Dateien aus."""
    if system == "windows":     # Python findet `Lib` von Scripts\ aus eine Ebene höher (Modules/getpath.py)
        (ziel / "Scripts").mkdir(parents=True)
        for datei in python.iterdir():
            if datei.is_file():
                shutil.move(datei, ziel / ("Scripts" if datei.suffix in (".exe", ".dll") else "") / datei.name)
        shutil.move(python / "Lib", ziel / "Lib")
        shutil.move(python / "DLLs", ziel / "DLLs")
        for datei in (ziel / "DLLs").iterdir():
            if re.match(r"(tcl|tk|zlib1)", datei.name):          # zlib1.dll nutzt nur Tk
                datei.unlink()
        return ziel / "Lib" / "site-packages"
    lib = next((python / "lib").glob("python3.*"))
    (ziel / "bin").mkdir(parents=True)
    shutil.copy2(python / "bin" / lib.name, ziel / "bin" / "python")     # libpython steckt schon im Programm
    shutil.move(lib, ziel / "lib" / lib.name)
    for ordner in (ziel / "lib" / lib.name).glob("config-*"):
        shutil.rmtree(ordner)
    return ziel / "lib" / lib.name / "site-packages"


def lizenzen(pakete: Path) -> tuple[str, list[str]]:
    """Übersicht aller Pakete; dazu Fehler, wenn etwas unter GPL steht."""
    zeilen, fehler = [], []
    for ordner in sorted(pakete.glob("*.dist-info")):
        if ordner.name.startswith("genut-"):
            continue
        kopf = HeaderParser().parsestr((ordner / "METADATA").read_text(encoding="utf-8"))
        klassen = [k.rpartition(":: ")[2] for k in kopf.get_all("Classifier", []) if k.startswith("License ::")]
        art = kopf["License-Expression"] or (kopf["License"] or "").strip().split("\n")[0][:80] or ", ".join(klassen) or "siehe Lizenztext"
        if re.search(r"(?<!L)(?<!Lesser )\b(A?GPL|GNU (Affero )?General Public)", " ".join([art, *klassen])):
            fehler.append(f"{ordner.name}: {art}")
        zeilen.append(f"  {kopf['Name']} {kopf['Version']}: {art}")
    fehler += [f"{p.relative_to(pakete)}: Bibliothek unter GPL" for p in pakete.rglob("*") if p.is_file() and GPL_DATEI.match(p.name)]
    return "\n".join(zeilen), fehler


def uebersicht(k: dict, liste: str) -> str:
    return (f"""Mitgelieferte Programme und Bibliotheken

Python {k['python']} (PSF-Lizenz, Text in diesem Ordner bzw. in lib/python3.12/LICENSE.txt), gebaut von
https://github.com/astral-sh/python-build-standalone; darin enthaltene Teile stehen unten.
Node.js {k['node']} (MIT und weitere, Text in .werkzeuge/node/LICENSE), https://nodejs.org

Python-Pakete (Lizenztexte in site-packages/<Paket>.dist-info), Quelltext auf https://pypi.org:
{liste}

pi-heif enthält libheif und libde265 unter LGPL 3 als eigene Dateien. Sie dürfen durch eine andere Fassung ersetzt werden.
Quelltext: https://github.com/strukturag/libheif, https://github.com/strukturag/libde265. Die Texte von LGPL 3 und GPL 3,
auf die sie sich bezieht, stehen am Ende.

""" + "\n\n".join((INSTALLER / "lizenzen" / n).read_text(encoding="utf-8").strip() for n in ("python-teile.txt", "lgpl-3.0.txt", "gpl-3.0.txt")) + "\n")


def node_holen(archiv: Path, ziel: Path, windows: bool) -> None:
    """Nur das Programm und die Lizenz: npm braucht genUt nicht. Gleicher Ort wie bei der heruntergeladenen Fassung."""
    ziel.mkdir(parents=True)
    ordner = re.sub(r"\.(zip|tar\.gz|tar\.xz)$", "", archiv.name)
    for name in ("node.exe" if windows else "bin/node", "LICENSE"):
        (ziel / name).parent.mkdir(exist_ok=True)
        if windows:
            with zipfile.ZipFile(archiv) as z, z.open(f"{ordner}/{name}") as ein, open(ziel / name, "wb") as aus:
                shutil.copyfileobj(ein, aus)
        else:
            with tarfile.open(archiv) as t, t.extractfile(f"{ordner}/{name}") as ein, open(ziel / name, "wb") as aus:
                shutil.copyfileobj(ein, aus)
    if not windows:
        (ziel / "bin" / "node").chmod(0o755)


def stand(system: str, arch: str) -> str:
    """Liest genut/pakete_stand.py: passt das Mitgebrachte zu diesem Rechner und zu dieser Version?"""
    return f"system={system}\narch={arch}\npakete={pakete_stand.summe(WURZEL)}\n"


def zusammenstellen(system: str, cache: Path, ziel: Path, nummer: str) -> None:
    k = konfig()
    s = k[system]
    with tempfile.TemporaryDirectory(dir=ziel.parent) as tmp:
        with tarfile.open(holen(s["python_url"], s["python_sha256"], cache)) as t:
            t.extractall(tmp, filter="data")
        umgebung = ziel / "umgebung"
        pakete = umgebung_bauen(system, Path(tmp) / "python", umgebung)
    subprocess.run(["uv", "pip", "install", "-q", "--target", str(pakete), "--python-version", "3.12", "--python-platform", s["plattform"],
                    "--only-binary", ":all:", "--no-deps", "--require-hashes", "-r", str(PAKETE)], check=True)
    kuerzen(umgebung, pakete)
    pakete_stand.eintragen(pakete, nummer, "..\\..\\.." if system == "windows" else "../../../..")
    (pakete / ".lock").unlink(missing_ok=True)
    liste, fehler = lizenzen(pakete)
    if fehler:
        raise Baufehler("Nicht zur Weitergabe geeignet:\n  " + "\n  ".join(fehler))
    (umgebung / "LIZENZEN.txt").write_text(uebersicht(k, liste), encoding="utf-8", newline="\n")
    node_holen(holen(s["node_url"], s["node_sha256"], cache), ziel / "node", system == "windows")
    (ziel / "stand.txt").write_text(stand(system, s["arch"]), encoding="utf-8", newline="\n")


def packen(programm: Path, laufzeit: Path, aus: Path) -> None:
    """Programm-Zip plus Laufzeit in ein Zip; gleiche Eingaben ergeben die gleiche Datei."""
    gesehen: set[str] = set()
    with zipfile.ZipFile(programm) as ein, zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        wurzel = PurePosixPath(ein.namelist()[0]).parts[0]
        for eintrag in ein.infolist():
            z.writestr(eintrag, ein.read(eintrag), zipfile.ZIP_DEFLATED, 9)
        for datei in sorted(p for p in laufzeit.rglob("*") if not p.is_dir()):
            if datei.is_symlink():
                raise Baufehler(f"{datei}: Verknüpfung")
            name = f"{wurzel}/{MITGEBRACHT}/{datei.relative_to(laufzeit).as_posix()}"
            if name.lower() in gesehen:
                raise Baufehler(f"{name}: unter Windows und macOS doppelt")
            gesehen.add(name.lower())
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system, info.compress_type = 3, zipfile.ZIP_DEFLATED
            info.external_attr = (0o100755 if os.access(datei, os.X_OK) else 0o100644) << 16
            z.writestr(info, datei.read_bytes(), zipfile.ZIP_DEFLATED, 9)


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("system", nargs="?", choices=SYSTEME)
    a.add_argument("--programm", type=Path)
    a.add_argument("--aus", type=Path)
    a.add_argument("--cache", type=Path, default=WURZEL / "_out" / "laufzeit")
    a.add_argument("--pakete-neu", action="store_true")
    a.add_argument("--downloads-neu", action="store_true")
    o = a.parse_args(argv)
    if o.pakete_neu:
        pakete_neu()
        return 0
    if o.downloads_neu:
        downloads_neu(o.cache)
        return 0
    if not (o.system and o.programm and o.aus):
        a.error("nötig sind das System, --programm und --aus")
    with zipfile.ZipFile(o.programm) as z:
        projekt = tomllib.loads(z.read(f"{PurePosixPath(z.namelist()[0]).parts[0]}/pyproject.toml").decode("utf-8"))["project"]
    if projekt["dependencies"] != python_pakete():
        raise Baufehler("Das Programm-Zip stammt aus einem anderen Stand als dieser Ordner")
    o.aus.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=o.aus.resolve().parent) as tmp:
        laufzeit = Path(tmp) / "laufzeit"
        laufzeit.mkdir()
        zusammenstellen(o.system, o.cache, laufzeit, projekt["version"])
        gross = sum(p.stat().st_size for p in laufzeit.rglob("*") if p.is_file())
        packen(o.programm, laufzeit, o.aus)
    print(f"{o.aus}: {o.aus.stat().st_size / 1e6:.1f} MB, entpackt {gross / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
