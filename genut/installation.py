"""Manifest der Installation: `<wurzel>/.werkzeuge/installation.tsv` (011, data-model „Manifest“).

Hält fest, was das Setup oder die App wohin gelegt bzw. installiert hat. Die Deinstallationsskripte lesen es ohne
Python, deshalb ein schlichtes Format: UTF-8 ohne BOM, LF, Felder mit Tab getrennt, `#` = Kommentar.

    format      1
    version     0.4.0
    geaendert   2026-12-20T14:03:11
    eintrag     <art> <eigentum> <felder…>     z. B. eintrag fremd nie claude /home/lea/.local/bin/claude

Schreiber: `setup.sh` (`manifest_eintrag`), `setup.ps1` (`ManifestEintrag`) und dieses Modul (App installiert
Claude). Gemeinsamer Baustein, weil kein Funktionsmodul vom anderen abhängen darf.
"""
from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import config

FORMAT = 1
KOPF = "# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern."
_KOPF_SCHLUESSEL = ("format", "version", "geaendert")


@dataclass
class Manifest:
    vorhanden: bool = False
    format: int | None = None
    version: str = ""
    geaendert: str = ""
    eintraege: list[tuple[str, ...]] = field(default_factory=list)
    format_unbekannt: bool = False


def pfad() -> Path:
    return config.WURZEL / ".werkzeuge" / "installation.tsv"


def genut_version() -> str:
    try:
        return str(tomllib.loads((config.WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unbekannt"


def _zeilen(datei: Path) -> list[str]:
    try:
        text = datei.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    return [z.rstrip("\r") for z in text.split("\n")]


def lesen() -> Manifest:
    """Liest das Manifest. Kaputte Zeilen werden übersprungen; ein unbekanntes (neueres) Format ergibt keine
    Einträge und `format_unbekannt = True` (die Deinstallation arbeitet dann wie ohne Manifest)."""
    datei = pfad()
    m = Manifest(vorhanden=datei.is_file())
    for zeile in _zeilen(datei):
        if not zeile or zeile.startswith("#"):
            continue
        teile = zeile.split("\t")
        if teile[0] == "format" and len(teile) == 2:
            try:
                m.format = int(teile[1])
            except ValueError:
                m.format = -1
        elif teile[0] == "version" and len(teile) == 2:
            m.version = teile[1]
        elif teile[0] == "geaendert" and len(teile) == 2:
            m.geaendert = teile[1]
        elif teile[0] == "eintrag" and len(teile) >= 4 and all(teile[1:]):
            m.eintraege.append(tuple(teile[1:]))
    if m.format is not None and m.format != FORMAT:
        m.format_unbekannt = True
        m.eintraege = []
    return m


def eintragen(art: str, eigentum: str, *felder: str) -> bool:
    """Ergänzt `eintrag <art> <eigentum> <felder…>`, falls die gleiche Zeile fehlt, und ersetzt `format`,
    `version`, `geaendert`. Andere Zeilen bleiben. Atomar über `installation.tsv.neu`.

    `ValueError`, wenn ein Feld leer ist oder Tab/Zeilenumbruch enthält (dann wird nichts geschrieben).
    `False`, wenn das Manifest ein unbekanntes (neueres) Format hat: dann bleibt es unverändert."""
    neu = ("eintrag", art, eigentum, *felder)
    for f in neu:
        if not isinstance(f, str) or not f or any(c in f for c in "\t\n\r"):
            raise ValueError(f"Ungültiges Feld im Manifest: {f!r}")
    datei = pfad()
    alt = _zeilen(datei)
    if lesen().format_unbekannt:
        return False
    behalten = [z for z in alt if z and z != KOPF and z.split("\t")[0] not in _KOPF_SCHLUESSEL]
    if "\t".join(neu) not in behalten:
        behalten.append("\t".join(neu))
    zeilen = [KOPF, f"format\t{FORMAT}", f"version\t{genut_version()}",
              f"geaendert\t{datetime.now().isoformat(timespec='seconds')}", *behalten]
    datei.parent.mkdir(parents=True, exist_ok=True)
    tmp = datei.with_name(datei.name + ".neu")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(zeilen) + "\n")
    os.replace(tmp, datei)
    return True


# ---------------------------------------------------------------- PID-Datei des laufenden Servers (011, research R4)

def pid_datei() -> Path:
    """`.werkzeuge/server.pid` im genUt-Ordner, Inhalt `<pid> <port>`; Tests setzen `GENUT_PID_DATEI`."""
    return Path(os.environ.get("GENUT_PID_DATEI") or config.WURZEL / ".werkzeuge" / "server.pid")


def pid_datei_schreiben(port: int) -> None:
    datei = pid_datei()
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(f"{os.getpid()} {port}\n", encoding="utf-8")
    except OSError as e:  # ohne PID-Datei läuft genut trotzdem; die Deinstallation erkennt es dann nicht
        print(f"Hinweis: PID-Datei {datei} nicht geschrieben ({e})", file=sys.stderr)


def pid_datei_lesen() -> tuple[int, int] | None:
    """(PID, Port) oder `None`, wenn die Datei fehlt oder unbrauchbar ist."""
    try:
        pid, port = pid_datei().read_text(encoding="utf-8").split()[:2]
        return int(pid), int(port)
    except (OSError, ValueError):
        return None


def pid_datei_loeschen() -> None:
    """Löscht die PID-Datei, aber nur, wenn sie noch die eigene PID enthält (atexit und Knopf-Weg vor `os._exit`)."""
    datei = pid_datei()
    try:
        if datei.read_text(encoding="utf-8").split()[:1] == [str(os.getpid())]:
            datei.unlink()
    except (OSError, IndexError):
        pass
