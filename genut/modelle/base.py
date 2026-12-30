"""Schnittstelle für KI-Modelle: text() für Transkripte, json() für strukturierte Inhalte."""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Protocol

from .. import sprache
from ..sprache import tx

PLATZHALTER = "{{bild_hinweis}}"
# Zeichen Transkript, ab denen genUt vor einer Lernseite warnt (genut/textmenge.py, Gründe in specs/021-lange-pdfs/spec.md).
# Adapter ohne eigenes `text_grenze` bekommen TEXT_GRENZE.
TEXT_GRENZE = 60_000            # unbekanntes Modell, angenommen 32 000 Tokens
TEXT_GRENZE_GROSS = 100_000     # Claude, Gemini: Es bremst die Länge der Antwort, nicht das Fenster
TEXT_GRENZE_LOKAL = 18_000      # 16 384 Tokens für Auftrag, Text und Antwort zusammen


class ModellFehler(Exception):
    """Fehler eines Modells. `art` (optional) ordnet ihn für genut/fehlertexte.py ein."""

    def __init__(self, text: str = "", art: str | None = None):
        super().__init__(text)
        self.art = art


class Modell(Protocol):
    name: str

    def text(self, prompt: str, bilder: list[Path]) -> str: ...

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict: ...


def bild_hinweis_einsetzen(prompt: str, hinweis: str) -> str:
    if PLATZHALTER in prompt:
        return prompt.replace(PLATZHALTER, hinweis)
    return (hinweis + "\n\n" + prompt) if hinweis else prompt


def anhang_hinweis(bilder: list[Path]) -> str:
    if not bilder:
        return ""
    namen = ", ".join(b.name for b in bilder)
    return f"Die Fotos sind in dieser Reihenfolge angehängt: {namen}."


def schema_im_prompt(prompt: str, schema: dict) -> str:
    """Rückfall, wenn das Schema nicht als eigener Parameter mitgehen kann: Es steht dann im Prompt."""
    roh = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    return (prompt + "\n\n## Antwortformat\n\nAntworte ausschließlich mit einem JSON-Objekt, das genau diesem "
            "JSON-Schema entspricht (Felder, Pflichtfelder, erlaubte Werte bei `const`/`enum`):\n\n" + roh)


def b64(pfad: Path) -> str:
    return base64.b64encode(pfad.read_bytes()).decode()


def json_aus_text(text: str) -> dict:
    """Fallback: JSON aus einer Textantwort holen (auch aus ```json-Blöcken)."""
    text = text.strip()
    # Vom ersten Zaun bis zum letzten; findet der erste keinen Schluss, findet ihn auch kein späterer
    auf = re.search(r"```(?:json)?\s*(?=\{)", text)
    zu = [m.start() + 1 for m in re.finditer(r"\}\s*```", text)] if auf else []
    if auf and zu and zu[-1] > auf.end():
        text = text[auf.end():zu[-1]]
    else:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            text = text[a:b + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ModellFehler(tx("Antwort ist kein gültiges JSON: {grund}", grund=sprache.roh(e))) from e


def waehlen(name: str) -> Modell:
    from ..config import laden

    cfg = laden()
    if name == "claude_code":
        from .claude_code import ClaudeCode
        return ClaudeCode(cfg["claude_code"])
    if name == "gemini":
        from .gemini import Gemini
        return Gemini(cfg["gemini"])
    if name == "ollama":
        from .ollama import Ollama
        return Ollama(cfg["ollama"])
    if name.startswith("api:"):
        from . import api_profile
        return api_profile.adapter(name)
    if name.startswith("cli:"):
        from . import cli_profile
        if cli_profile.kennung_von(name):   # `cli:A_B` ist keine Kennung: weiter zum ValueError
            return cli_profile.adapter(name)
    if name == "openai_kompatibel":
        from .openai_kompatibel import OpenAIKompatibel
        o = cfg["openai"]
        if not o.get("base_url") or not o.get("modell"):
            raise ModellFehler(tx("Die Schul-KI ist nicht eingerichtet ([openai] base_url und modell in config.toml)"))
        return OpenAIKompatibel("openai_kompatibel", "Schul-KI", o["base_url"], o["modell"], _schul_schluessel)
    raise ValueError(tx("unbekanntes Modell {name}", name=repr(name)))


def _schul_schluessel() -> str | None:
    """Schlüssel der Schul-KI (006): `GENUT_OPENAI_KEY`, sonst das Feld `schluessel` der JSON-Datei
    `[openai] schluessel_datei`."""
    from .. import env_datei
    from ..config import WURZEL, laden

    wert = env_datei.lesen("GENUT_OPENAI_KEY")
    if wert:
        return wert
    datei = (laden()["openai"].get("schluessel_datei") or "").strip()
    if not datei:
        return None
    try:
        daten = json.loads((WURZEL / datei).read_text(encoding="utf-8"))
        wert = daten.get("schluessel") if isinstance(daten, dict) else None
    except (OSError, ValueError):
        return None
    return wert.strip() if isinstance(wert, str) and wert.strip() else None
