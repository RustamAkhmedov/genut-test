"""Adapter für ein lokales Modell über Ollama (/api/chat mit images und format=Schema)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ..prozess import losgeloest
from . import lauf, netz
from .base import ModellFehler, anhang_hinweis, b64, bild_hinweis_einsetzen, json_aus_text

TIMEOUT = 1800
STARTFRIST = 20   # Sekunden, die genut auf einen selbst gestarteten Ollama wartet


def _programm() -> str | None:
    if gefunden := shutil.which("ollama"):
        return gefunden
    if sys.platform == "win32" and (lokal := os.environ.get("LOCALAPPDATA")):
        exe = Path(lokal) / "Programs" / "Ollama" / "ollama.exe"
        if exe.is_file():
            return str(exe)
    return None


def _selbst_starten(basis: str) -> bool:
    """Ollama ist installiert, läuft aber nicht: `ollama serve` losgelöst starten und auf die Antwort warten.
    Nur für eine Adresse auf diesem Rechner; sonst oder ohne installiertes Ollama False."""
    teile = urlsplit(basis)
    if teile.hostname not in ("localhost", "127.0.0.1", "::1") or not (programm := _programm()):
        return False
    umgebung = dict(os.environ)
    if teile.port and teile.port != 11434:
        umgebung["OLLAMA_HOST"] = f"{teile.hostname}:{teile.port}"
    try:
        subprocess.Popen([programm, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=umgebung, **losgeloest())
    except OSError:
        return False
    ende = time.monotonic() + STARTFRIST
    while time.monotonic() < ende:
        try:
            if netz.get(f"{basis}/api/tags", timeout=2).status_code < 500:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


class Ollama:
    name = "ollama"
    beispiele = True   # kleines Modell: Beispiel-Patch im Prompt hilft beim Format

    def __init__(self, cfg: dict):
        self.basis = (cfg.get("url") or "http://localhost:11434").rstrip("/")
        self.url = self.basis + "/api/chat"
        self.modell = cfg.get("modell") or "gemma3:4b"

    def _aufruf(self, prompt: str, bilder: list[Path], schema: dict | None) -> str:
        msg = {"role": "user", "content": bild_hinweis_einsetzen(prompt, anhang_hinweis(bilder))}
        if bilder:
            msg["images"] = [b64(b) for b in bilder]
        body = {"model": self.modell, "stream": False, "messages": [msg], "options": {"temperature": 0.2, "num_ctx": 16384}}
        if schema is not None:
            body["format"] = schema
        try:
            try:
                r = netz.post(self.url, json=body, timeout=TIMEOUT)
            except httpx.ConnectError:
                # Lokal ist „bereit“, auch wenn Ollama gerade nicht läuft: dann starten wir es einmal selbst.
                if not _selbst_starten(self.basis):
                    raise
                r = netz.post(self.url, json=body, timeout=TIMEOUT)
        except httpx.TimeoutException as e:
            raise ModellFehler(f"Ollama antwortet nicht ({self.url}): {e}", art="zeit") from e
        except httpx.HTTPError as e:
            raise ModellFehler(f"Ollama nicht erreichbar ({self.url}): {e}", art="lokal_aus") from e
        if r.status_code >= 400:
            art = "modell_fehlt" if r.status_code == 404 else None
            raise ModellFehler(f"Ollama HTTP {r.status_code}: {r.text[:600]}", art=art)
        daten = r.json()
        lauf.aktuell().verbrauch(daten.get("prompt_eval_count"), daten.get("eval_count"))
        return daten.get("message", {}).get("content", "")

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return self._aufruf(prompt, bilder, None).strip()

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        return json_aus_text(self._aufruf(prompt, bilder, schema))
