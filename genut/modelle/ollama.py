"""Adapter für ein lokales Modell über Ollama (/api/chat mit images und format=Schema)."""
from __future__ import annotations

from pathlib import Path

import httpx

from . import lauf, netz
from .base import TEXT_GRENZE_LOKAL, ModellFehler, anhang_hinweis, b64, bild_hinweis_einsetzen, json_aus_text
from .. import sprache
from ..sprache import tx

TIMEOUT = 1800


class Ollama:
    name = "ollama"
    text_grenze = TEXT_GRENZE_LOKAL    # passt zu `num_ctx` unten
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
            r = netz.post(self.url, json=body, timeout=TIMEOUT)
        except httpx.TimeoutException as e:
            raise ModellFehler(tx("Ollama antwortet nicht ({url}): {grund}", url=self.url, grund=sprache.roh(e)), art="zeit") from e
        except httpx.HTTPError as e:
            raise ModellFehler(tx("Ollama nicht erreichbar ({url}): {grund}", url=self.url, grund=sprache.roh(e)), art="lokal_aus") from e
        if r.status_code >= 400:
            art = "modell_fehlt" if r.status_code == 404 else None
            raise ModellFehler(tx("Ollama HTTP {status}: {text}", status=r.status_code, text=r.text[:600]), art=art)
        daten = r.json()
        lauf.aktuell().verbrauch(daten.get("prompt_eval_count"), daten.get("eval_count"))
        return daten.get("message", {}).get("content", "")

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return self._aufruf(prompt, bilder, None).strip()

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        return json_aus_text(self._aufruf(prompt, bilder, schema))
