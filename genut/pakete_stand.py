"""Passt die Python-Umgebung zu diesem genUt? Fragen von `setup.sh` und `setup.ps1`, im genUt-Ordner aufgerufen.

    python genut/pakete_stand.py taugt          Exit 0: Für dieses Python gibt es alle Pakete aus installer/pakete.txt fertig
    python -m genut.pakete_stand eintragen      genUt in die Umgebung eintragen, wie `pip install -e .`
    python -m genut.pakete_stand pruefen        Exit 0: alle Pakete da, kein `pip install` nötig
    python -m genut.pakete_stand merken         nach einer erfolgreichen Installation
    python -m genut.pakete_stand mitgebracht    mit dem Python aus `.werkzeuge/mitgebracht`: Exit 0, wenn es hier läuft und
                                                genau die Pakete enthält, die diese Version braucht (installer/laufzeit.py)

Läuft ohne installierte Pakete. Der Fingerabdruck liegt in `.venv`: Wird der Ordner neu angelegt, ist er ungültig.
"""
from __future__ import annotations

import hashlib
import importlib
import os
import platform
import re
import shutil
import sys
import sysconfig
import tomllib
from importlib import metadata
from pathlib import Path

DATEI = ".venv/.genut-stand"
LISTE = "installer/pakete.txt"
STAND = ".werkzeuge/mitgebracht/stand.txt"
# Module mit Binärteil: Eines, das auf diesem System nicht lädt, fiele sonst erst beim Benutzen auf
PROBE = ("ssl", "sqlite3", "ctypes", "numpy", "pydantic_core", "lxml.etree", "PIL.Image", "pi_heif", "pypdfium2", "rdkit.Chem.Draw.rdMolDraw2D",
         "httptools", "watchfiles", "websockets", "yaml", "genut.server")


def _pakete(wurzel: Path) -> list[str]:
    return tomllib.loads((wurzel / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]


def gebraucht(angaben: list[str]) -> list[str]:
    """Paketnamen ohne die, die für ein anderes Python gelten (einzige Bedingung in pyproject.toml: python_version)."""
    namen = []
    for angabe in angaben:
        b = re.search(r';\s*python_version\s*(<|>=)\s*"(\d+)\.(\d+)"', angabe)
        if not b or (sys.version_info[:2] < (int(b[2]), int(b[3]))) == (b[1] == "<"):
            namen.append(re.match(r"[\w.-]+", angabe).group())
    return namen


def taugt() -> bool:
    """Für ein neueres Python, einen Intel-Mac ab 3.15 (RDKit) und Windows mit ARM-Python (pi-heif) gibt es nicht alles fertig."""
    intel_mac = (sys.platform, platform.machine()) == ("darwin", "x86_64")
    return ((3, 11) <= sys.version_info[:2] < ((3, 15) if intel_mac else (3, 16)) and sys.implementation.name == "cpython"
            and not sysconfig.get_config_var("Py_GIL_DISABLED") and sysconfig.get_platform() not in ("win32", "win-arm64"))


def summe(wurzel: Path) -> str:
    """Über alles, was installiert sein soll: neue Fassungen in installer/pakete.txt kommen so auch bei einem Update an."""
    return hashlib.sha256("\0".join(sorted(_pakete(wurzel))).encode() + b"\0" + (wurzel / LISTE).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def eintragen(pakete: Path, nummer: str, wurzel_relativ: str) -> None:
    """Wie `pip install -e .`, aber ohne Bau (dafür lädt pip setuptools ohne Prüfsumme): ein Pfad auf den genUt-Ordner
    (relativ, darum verschiebbar) und die Angaben dazu. Mit RECORD kann ein späteres `pip install -e .` den Eintrag ersetzen."""
    for alt in [*pakete.glob("__editable__*genut*"), *pakete.glob("genut-*.dist-info")]:
        shutil.rmtree(alt) if alt.is_dir() else alt.unlink()
    angaben = pakete / f"genut-{nummer}.dist-info"
    angaben.mkdir()
    (pakete / "genut.pth").write_text(wurzel_relativ + "\n", encoding="utf-8", newline="\n")
    (angaben / "METADATA").write_text(f"Metadata-Version: 2.1\nName: genut\nVersion: {nummer}\n", encoding="utf-8", newline="\n")
    (angaben / "INSTALLER").write_text("genut\n", encoding="utf-8", newline="\n")
    (angaben / "RECORD").write_text("genut.pth,,\n" + "".join(f"{angaben.name}/{n},,\n" for n in ("METADATA", "INSTALLER", "RECORD")), encoding="utf-8", newline="\n")


def abdruck(wurzel: Path) -> str:   # der Ordner zählt mit: In .venv stehen volle Pfade
    teile = [str(wurzel), "%d.%d" % sys.version_info[:2], summe(wurzel)]
    return hashlib.sha256("\0".join(teile).encode("utf-8")).hexdigest()


def _da(wurzel: Path) -> bool:
    """Alle direkt gebrauchten Pakete sind vorhanden (ein halb gelöschter Ordner wird neu installiert)."""
    try:
        for name in ["genut", *gebraucht(_pakete(wurzel))]:
            metadata.version(name)
    except metadata.PackageNotFoundError:
        return False
    return True


def passt(wurzel: Path) -> bool:
    try:
        return (wurzel / DATEI).read_text(encoding="utf-8").strip() == abdruck(wurzel) and _da(wurzel)
    except (OSError, ValueError, KeyError):
        return False


def merken(wurzel: Path) -> None:
    (wurzel / DATEI).write_text(abdruck(wurzel) + "\n", encoding="utf-8")


def rechner() -> tuple[str, str]:
    system = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(platform.system(), "?")
    return system, {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine().lower(), "?")


def mitgebracht(wurzel: Path) -> str:
    """Grund, warum das Mitgebrachte nicht passt; leer = passt."""
    try:
        stand = dict(z.split("=", 1) for z in (wurzel / STAND).read_text(encoding="utf-8").split())
        if (stand["system"], stand["arch"]) != rechner():
            return f"gebaut für {stand['system']}/{stand['arch']}, hier ist {'/'.join(rechner())}"
        if stand["pakete"] != summe(wurzel):
            return "andere Pakete als in pyproject.toml und installer/pakete.txt"
        for modul in PROBE:
            importlib.import_module(modul)
    except (OSError, ValueError, KeyError, ImportError) as e:
        return f"{type(e).__name__}: {e}"
    return ""


def main(argumente: list[str]) -> int:
    if argumente not in (["taugt"], ["eintragen"], ["pruefen"], ["merken"], ["mitgebracht"]):
        print(__doc__)
        return 2
    if argumente == ["taugt"]:
        return 0 if taugt() else 1
    wurzel = Path.cwd().resolve()
    if argumente == ["pruefen"]:
        return 0 if passt(wurzel) else 1
    if argumente == ["eintragen"]:
        pakete = Path(sysconfig.get_path("purelib")).resolve()
        try:
            weg = os.path.relpath(wurzel, pakete)
        except ValueError:      # Windows: Python und genUt auf zwei Laufwerken
            weg = str(wurzel)
        eintragen(pakete, tomllib.loads((wurzel / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"], weg)
        return 0
    if argumente == ["mitgebracht"]:
        if grund := mitgebracht(wurzel):
            print(grund)
        return 1 if grund else 0
    merken(wurzel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
