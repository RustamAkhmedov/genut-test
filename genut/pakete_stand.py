"""Sind die Python- und Node-Pakete noch die richtigen? Dann überspringt das Setup `pip install` und `npm ci`.

    python -m genut.pakete_stand pruefen python|node     Exit 0: passt, nichts zu tun; 1: neu installieren
    python -m genut.pakete_stand merken python|node      nach einer erfolgreichen Installation

Aufruf im genUt-Ordner mit dem Python der `.venv`; läuft ohne installierte Pakete. Der Fingerabdruck liegt in `.venv`
bzw. `node_modules`: Wird der Ordner neu angelegt (auch `npm ci` löscht ihn zuerst), ist er von selbst ungültig.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

DATEI = {"python": ".venv/.genut-stand", "node": "node_modules/.genut-stand"}


def _python_pakete(wurzel: Path) -> list[str]:
    return tomllib.loads((wurzel / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]


def abdruck(art: str, wurzel: Path) -> str:
    if art == "python":   # der Ordner zählt mit: `pip install -e` merkt sich seinen Pfad
        teile = [str(wurzel), "%d.%d" % sys.version_info[:2], *sorted(_python_pakete(wurzel))]
    else:
        teile = [(wurzel / n).read_text(encoding="utf-8") for n in ("package.json", "package-lock.json")]
    return hashlib.sha256("\0".join(teile).encode("utf-8")).hexdigest()


def _da(art: str, wurzel: Path) -> bool:
    """Alle direkt gebrauchten Pakete sind vorhanden (ein halb gelöschter Ordner wird neu installiert)."""
    if art == "node":
        namen = json.loads((wurzel / "package.json").read_text(encoding="utf-8"))["dependencies"]
        return all((wurzel / "node_modules" / n / "package.json").is_file() for n in namen)
    try:
        for angabe in ["genut", *_python_pakete(wurzel)]:
            metadata.version(re.match(r"[\w.-]+", angabe).group())
    except metadata.PackageNotFoundError:
        return False
    return True


def passt(art: str, wurzel: Path) -> bool:
    try:
        return (wurzel / DATEI[art]).read_text(encoding="utf-8").strip() == abdruck(art, wurzel) and _da(art, wurzel)
    except (OSError, ValueError, KeyError):
        return False


def merken(art: str, wurzel: Path) -> None:
    (wurzel / DATEI[art]).write_text(abdruck(art, wurzel) + "\n", encoding="utf-8")


def main(argumente: list[str]) -> int:
    if len(argumente) != 2 or argumente[0] not in ("pruefen", "merken") or argumente[1] not in DATEI:
        print(__doc__)
        return 2
    befehl, art = argumente
    wurzel = Path.cwd().resolve()
    if befehl == "pruefen":
        return 0 if passt(art, wurzel) else 1
    merken(art, wurzel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
