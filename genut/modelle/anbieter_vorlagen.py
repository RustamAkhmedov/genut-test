"""Anbieter-Vorlagen für API-Profile (009 data-model „Anbieter-Vorlage“, research R5): reine Daten, gemeinsam für alle
Versionen. Der Adapter liest `max_bilder`, `beispiele`, `lokal` und die Schlüsselpflicht beim Erzeugen aus der Vorlage
(eine spätere Korrektur wirkt also auch auf bestehende API-Profile)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..sprache import tx


@dataclass(frozen=True)
class Vorlage:
    kennung: str
    name: str
    url: str | None                       # Basis-Adresse ohne `/` am Ende; None = frei (eigen)
    schluessel: Literal["pflicht", "optional"] = "pflicht"
    lokal: bool = False
    schluessel_seite: str | None = None
    empfohlen: str | None = None          # Modellkennung; nur angezeigt, wenn sie in der Modellliste steht
    faehigkeiten: Literal["openrouter", "mistral", "xai", "lmstudio"] | None = None
    max_bilder: int | None = None
    beispiele: bool = False               # Beispiel-Patch im Prompt (kleine lokale Modelle)
    hinweis: str | None = None


VORLAGEN: dict[str, Vorlage] = {v.kennung: v for v in (
    Vorlage("openai", "OpenAI (ChatGPT)", "https://api.openai.com/v1",
            schluessel_seite="https://platform.openai.com/api-keys", empfohlen="gpt-6-luna",
            hinweis=tx("Ein ChatGPT-Plus-Abo enthält keinen API-Zugang. Du brauchst Guthaben auf platform.openai.com.")),
    Vorlage("xai", "xAI (Grok)", "https://api.x.ai/v1",
            schluessel_seite="https://console.x.ai", empfohlen="grok-4.3", faehigkeiten="xai"),
    Vorlage("openrouter", "OpenRouter", "https://openrouter.ai/api/v1",
            schluessel_seite="https://openrouter.ai/settings/keys", empfohlen="openai/gpt-6-luna",
            faehigkeiten="openrouter"),
    Vorlage("mistral", "Mistral", "https://api.mistral.ai/v1",
            schluessel_seite="https://console.mistral.ai/api-keys", empfohlen="ministral-14b-latest",
            faehigkeiten="mistral",
            hinweis=tx("Laut Mistrals Bedingungen ist die API nur für Geschäftskunden gedacht, Privatpersonen nutzen Mistral Vibe "
                       "(unter „Mit deinem Abo-Programm“). Lies vorher die Bedingungen von Mistral.")),
    Vorlage("groq", "Groq", "https://api.groq.com/openai/v1",
            schluessel_seite="https://console.groq.com/keys", empfohlen="qwen/qwen3.8-27b", max_bilder=3),
    Vorlage("deepseek", "DeepSeek", "https://api.deepseek.com",
            schluessel_seite="https://platform.deepseek.com/api_keys", empfohlen="deepseek-flash"),
    Vorlage("lmstudio", tx("LM Studio (lokal)"), "http://localhost:1234/v1", schluessel="optional", lokal=True,
            faehigkeiten="lmstudio", beispiele=True),
    Vorlage("eigen", tx("Eigener Anbieter"), None, schluessel="optional"),
)}


def vorlage(kennung: str) -> Vorlage:
    """Die Vorlage zur Kennung; Unbekanntes (z. B. von Hand eingetragen) gilt als „Eigener Anbieter“."""
    return VORLAGEN.get(kennung) or VORLAGEN["eigen"]
