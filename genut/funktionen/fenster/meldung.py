"""Systemmeldungen für einen Start ohne Konsole (Feature 013, research R8).

Titel und Text gehen immer als eigene Argumente an das Programm, nie in einen Befehls- oder Skripttext.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys

from ...prozess import ohne_fenster
from ...sprache import t, tx

TITEL = "genUt"
PORT_BELEGT = (tx("genUt kann nicht starten: Port {port} wird von einem anderen Programm benutzt. Schließe es oder ändere "
                  "den Port in config.toml."))
STARTET_NICHT = tx("genUt kann nicht starten. Details: {log}")
HOST_NICHT_LOKAL = tx("genUt kann nicht starten: In config.toml muss bei [server] host = \"127.0.0.1\" stehen.")
KEIN_BROWSER = tx("genUt läuft, aber es ließ sich kein Browser öffnen. Öffne diese Adresse selbst: {url}")

_log = logging.getLogger("genut.fenster")
_system = sys.platform
_run = subprocess.run


def zeigen(titel: str, text: str) -> None:
    """Zeigt eine Meldung (und schreibt sie ins Log). Scheitert die Anzeige, bleibt das Log; es wirft nie."""
    _log.error("%s: %s", titel, text)
    text = t(text)
    try:
        if ziel := os.environ.get("GENUT_MELDUNG_DATEI"):   # Tests
            with open(ziel, "a", encoding="utf-8") as f:
                f.write(json.dumps({"titel": titel, "text": text}, ensure_ascii=False) + "\n")
        elif _system == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, titel, 0x10)   # Fehlersymbol, wartet auf OK
        elif befehl := _befehl(titel, text):
            _run(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                 **ohne_fenster())
    except Exception:  # noqa: BLE001
        _log.warning("Systemmeldung ließ sich nicht anzeigen", exc_info=True)


def _befehl(titel: str, text: str) -> list[str] | None:
    if _system == "darwin":
        return ["osascript", "-e", "on run argv", "-e",
                "display alert (item 1 of argv) message (item 2 of argv) as critical", "-e", "end run", titel, text]
    if p := shutil.which("notify-send"):
        return [p, "--urgency=critical", "--app-name=genUt", "--", titel, text]
    if p := shutil.which("zenity"):
        return [p, "--error", "--no-markup", "--title", titel, "--text", text]
    if p := shutil.which("kdialog"):
        return [p, "--title", titel, "--error", text]
    return None
