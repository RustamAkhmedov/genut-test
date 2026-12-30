"""API-Profile: Verbindungen zu OpenAI-kompatiblen Anbietern (009 data-model „API-Profil“, contracts/adapter.md).

Ein API-Profil steht in `config.toml` als Tabelle `[api.<kennung>]`, sein Schlüssel als `GENUT_API_<KENNUNG>_KEY` in der
`.env` (nie in der Konfiguration). Die KI-Kennung in Projekten ist `api:<kennung>`. Gemeinsamer Code für alle Versionen:
`waehlen` und die Fehlertexte brauchen ihn auch dort, wo das Einrichten (Modul `anbieter`) fehlt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from .. import config, env_datei
from .anbieter_vorlagen import vorlage as _vorlage
from .base import ModellFehler
from .openai_kompatibel import OpenAIKompatibel
from ..sprache import tx

MUSTER = re.compile(r"api:([a-z0-9-]{1,32})")
KENNUNG = re.compile(r"[a-z0-9-]{1,32}")


@dataclass(frozen=True)
class ApiProfil:
    kennung: str
    name: str
    vorlage: str
    url: str
    modell: str
    json_stufe: int | None = None
    getestet: str | None = None


def kennung_von(ki: str) -> str | None:
    """`api:<kennung>` → `<kennung>`; alles andere → None."""
    m = MUSTER.fullmatch(ki or "")
    return m.group(1) if m else None


def _profil(kennung: str, werte: object) -> ApiProfil | None:
    if not KENNUNG.fullmatch(kennung) or not isinstance(werte, dict):
        return None
    url, modell = werte.get("url"), werte.get("modell")
    if not isinstance(url, str) or not re.match(r"https?://\S+$", url.strip()):
        return None
    if not isinstance(modell, str) or not modell.strip():
        return None
    stufe = werte.get("json_stufe")
    name, vorlage, getestet = werte.get("name"), werte.get("vorlage"), werte.get("getestet")
    return ApiProfil(
        kennung=kennung,
        name=name.strip() if isinstance(name, str) and name.strip() else kennung,
        vorlage=vorlage if isinstance(vorlage, str) and vorlage else "eigen",
        url=url.strip().rstrip("/"), modell=modell.strip(),
        json_stufe=stufe if isinstance(stufe, int) and not isinstance(stufe, bool) and stufe in (1, 2, 3) else None,
        getestet=getestet if isinstance(getestet, str) else None,
    )


def alle() -> list[ApiProfil]:
    """Alle gültigen API-Profile aus `[api.*]`; ungültige Einträge (Kennung, Adresse, Modell) werden übersprungen."""
    tabelle = config.laden().get("api") or {}
    if not isinstance(tabelle, dict):
        return []
    return [p for k, w in tabelle.items() if (p := _profil(k, w)) is not None]


def holen(ki_oder_kennung: str) -> ApiProfil | None:
    kennung = kennung_von(ki_oder_kennung) or ki_oder_kennung
    return next((p for p in alle() if p.kennung == kennung), None)


def env_name(kennung: str) -> str:
    return "GENUT_API_" + kennung.upper().replace("-", "_") + "_KEY"


def schluessel(kennung: str) -> str | None:
    """Schlüssel des API-Profils: Umgebung, dann `.env` (None, wenn keiner gesetzt ist)."""
    return env_datei.lesen(env_name(kennung))


def gleiche_adresse(a: str, b: str) -> bool:
    """Dieselbe Basis-Adresse, egal wie Schema und Rechner geschrieben sind und ob am Ende ein `/` steht?"""
    def teile(url: str) -> tuple:
        t = urlsplit(url.strip())
        schema = t.scheme.lower()
        return schema, (t.hostname or "").rstrip("."), t.port or {"http": 80, "https": 443}.get(schema), \
            t.path.rstrip("/"), t.query, t.username, t.password
    try:
        return teile(a) == teile(b)
    except ValueError:
        return False


def maske(schluessel: str | None) -> str | None:
    """Für die Anzeige: erste 3 Zeichen + „…“ + letzte 4 (unter 12 Zeichen nur „…“ + letzte 2)."""
    if not schluessel:
        return None
    if len(schluessel) < 12:
        return "…" + schluessel[-2:]
    return schluessel[:3] + "…" + schluessel[-4:]


def bereit(ki: str) -> bool:
    """Gibt es das API-Profil, und hat es seinen Schlüssel (außer die Vorlage verlangt keinen)?"""
    profil = holen(ki)
    if profil is None:
        return False
    return _vorlage(profil.vorlage).schluessel == "optional" or bool(schluessel(profil.kennung))


def anzeige(ki: str) -> str:
    """Anzeigename einer KI: Name des API-Profils, „Schul-KI“, sonst der bekannte Name bzw. die Kennung."""
    if kennung_von(ki):
        profil = holen(ki)
        return profil.name if profil else ki
    if ki == "openai_kompatibel":
        return "Schul-KI"
    from ..fehlertexte import ANZEIGENAMEN
    return ANZEIGENAMEN.get(ki, ki)


def adapter(ki: str) -> OpenAIKompatibel:
    """Adapter zu `api:<kennung>`; `ModellFehler(art="profil_fehlt")`, wenn es das API-Profil nicht gibt."""
    profil = holen(ki)
    if profil is None:
        raise ModellFehler(tx("Das API-Profil dieses Projekts gibt es nicht mehr."), art="profil_fehlt")
    vorlage = _vorlage(profil.vorlage)
    kennung = profil.kennung
    return OpenAIKompatibel(
        f"api:{kennung}", profil.name, profil.url, profil.modell, lambda: schluessel(kennung),
        max_bilder=vorlage.max_bilder, json_stufe=profil.json_stufe, lokal=vorlage.lokal,
        beispiele=vorlage.beispiele, schluessel_pflicht=vorlage.schluessel == "pflicht")
