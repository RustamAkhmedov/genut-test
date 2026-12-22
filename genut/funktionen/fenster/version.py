"""Name, Kennung und Symbol je Version (Feature 013, research R7, data-model „Version und Namen“)."""
from __future__ import annotations

import logging
from pathlib import Path

_log = logging.getLogger("genut.fenster")

_NAMEN = {
    "genut": {"anzeigename": "genUt", "app_id": "genut-genut", "symbol": "genut"},
    "privat": {"anzeigename": "genUt privat", "app_id": "genut-privat", "symbol": "genut-privat"},
}


def aktive_version(wurzel: Path) -> str:
    """Erste Zeile von `versionen/AKTIV`; fehlt die Datei oder ist der Name unbekannt: `genut`."""
    try:
        zeilen = (Path(wurzel) / "versionen" / "AKTIV").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "genut"
    except (OSError, UnicodeDecodeError) as e:
        _log.warning("versionen/AKTIV ist nicht lesbar (%s), es gilt genut", e)
        return "genut"
    name = zeilen[0].strip() if zeilen else ""
    if name not in _NAMEN:
        _log.warning("Unbekannte Version %r in versionen/AKTIV, es gilt genut", name)
        return "genut"
    return name


def namen(version: str) -> dict[str, str]:
    return dict(_NAMEN.get(version, _NAMEN["genut"]))
