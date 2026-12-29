"""Modellliste eines Anbieters mit Fähigkeiten und Filter (specs/009-weitere-anbieter-api/research.md R6).

`laden()` fragt `GET {url}/models` (bei einigen Anbietern zusätzlich eine Quelle für „kann Bilder“), blendet aus, was
sicher nicht geht (Embeddings, Audio …, Modelle ohne Bildeingabe), und sortiert. Der Schlüssel geht nur an `url`; die
LM-Studio-Abfrage der Fähigkeiten bekommt ihn nicht.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

import httpx

from ...modelle import netz
from ...modelle.anbieter_vorlagen import Vorlage
from .fehler import Fehler
from ...sprache import tx

TIMEOUT = 15   # s je Abfrage
MAX_MODELLE = 2000
NICHT_CHAT = re.compile(r"embed|whisper|tts|audio|transcri|speech|dall-e|gpt-image|image-gen|imagen|moderation|"
                        r"rerank|guard|realtime|search-preview|computer-use|ocr", re.I)


def warnung_unverschluesselt(url: str) -> bool:
    """`http://` zu einem Rechner außerhalb des eigenen Rechners/Netzes (research R11)? Dann würde ein Schlüssel
    unverschlüsselt durchs Internet gehen."""
    teile = urlsplit(url.strip())
    if teile.scheme.lower() != "http":
        return False
    host = (teile.hostname or "").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_loopback or ip.is_private)


def _kopf(schluessel: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {schluessel}"} if schluessel else {}


def _json(r: httpx.Response) -> object:
    try:
        return r.json()
    except ValueError:
        return None


def _liste(daten: object, *schluessel: str) -> list[dict]:
    """Die Liste von Einträgen unter einem der Schlüssel (oder die Antwort selbst, wenn sie eine Liste ist)."""
    if isinstance(daten, list):
        liste = daten
    elif isinstance(daten, dict):
        liste = next((daten[k] for k in schluessel if isinstance(daten.get(k), list)), [])
    else:
        liste = []
    return [e for e in liste if isinstance(e, dict)]


def _abfragen(url: str, kopf: dict[str, str], params: dict | None = None) -> object:
    """Zusatzabfrage für Fähigkeiten: jeder Fehler heißt „keine Auskunft“ (None). Abbruch geht durch."""
    try:
        r = netz.get(url, params=params, headers=kopf, timeout=TIMEOUT)
    except httpx.HTTPError:
        return None
    return _json(r) if r.status_code < 400 else None


def _bilder_aus(modalitaeten: object) -> bool | None:
    if isinstance(modalitaeten, list):
        return "image" in modalitaeten
    return None


def _faehigkeiten(vorlage: Vorlage, eintraege: list[dict], url: str, schluessel: str | None) -> dict[str, bool | None]:
    """`id -> kann Bilder` je nach Quelle der Vorlage; fehlt die Auskunft, steht die Id nicht darin (= None)."""
    bilder: dict[str, bool | None] = {}
    quelle = vorlage.faehigkeiten
    if quelle == "openrouter":
        for e in eintraege:
            arch = e.get("architecture")
            if isinstance(arch, dict) and isinstance(e.get("id"), str):
                bilder[e["id"]] = _bilder_aus(arch.get("input_modalities"))
    elif quelle == "mistral":
        for e in eintraege:
            caps = e.get("capabilities")
            if isinstance(caps, dict) and isinstance(caps.get("vision"), bool) and isinstance(e.get("id"), str):
                bilder[e["id"]] = caps["vision"]
    elif quelle == "xai":
        daten = _abfragen(f"{url}/language-models", _kopf(schluessel))
        for e in _liste(daten, "models", "data"):
            ids = [e.get("id"), *(e.get("aliases") or [])]
            wert = _bilder_aus(e.get("input_modalities"))
            for i in ids:
                if isinstance(i, str) and wert is not None:
                    bilder[i] = wert
    elif quelle == "lmstudio":
        teile = urlsplit(url)
        daten = _abfragen(f"{teile.scheme}://{teile.netloc}/api/v1/models", {})   # ohne Schlüssel
        for e in _liste(daten, "models", "data"):
            kennung = e.get("key") or e.get("id")
            caps = e.get("capabilities")
            if isinstance(kennung, str) and isinstance(caps, dict) and isinstance(caps.get("vision"), bool):
                bilder[kennung] = caps["vision"]
    return bilder


def laden(vorlage: Vorlage, url: str, schluessel: str | None) -> dict:
    """`{"modelle": [{"id","bilder","empfohlen","versteckt"}], "frei_eingeben": bool}`; `Fehler` bei abgelehntem
    Schlüssel (400), fehlendem Guthaben (402) oder fehlender Verbindung (503). Liefert der Anbieter keine Liste,
    dann `modelle: []` und `frei_eingeben: True`."""
    url = url.rstrip("/")
    params = {"output_modalities": "text"} if vorlage.faehigkeiten == "openrouter" else None
    try:
        r = netz.get(f"{url}/models", params=params, headers=_kopf(schluessel), timeout=TIMEOUT)
    except httpx.HTTPError:
        raise Fehler(503, tx("LM Studio läuft nicht") if vorlage.lokal else tx("Keine Verbindung zu {name}", name=vorlage.name)) from None
    if r.status_code in (401, 403):
        raise Fehler(400, tx("Der Schlüssel wird nicht angenommen"))
    if r.status_code == 402:
        raise Fehler(402, tx("Beim Anbieter ist kein Guthaben"))
    eintraege = _liste(_json(r), "data", "models") if r.status_code < 400 else []
    ids = list(dict.fromkeys(e["id"] for e in eintraege if isinstance(e.get("id"), str) and e["id"].strip()))
    if not ids:
        return {"modelle": [], "frei_eingeben": True}
    bilder = _faehigkeiten(vorlage, eintraege, url, schluessel)
    modelle = []
    for i in ids:
        kann = bilder.get(i)
        modelle.append({"id": i, "bilder": kann, "empfohlen": bool(vorlage.empfohlen) and i == vorlage.empfohlen,
                        "versteckt": kann is False or bool(NICHT_CHAT.search(i))})
    modelle.sort(key=lambda m: (not m["empfohlen"], m["bilder"] is not True, m["id"].lower()))
    return {"modelle": modelle[:MAX_MODELLE], "frei_eingeben": False}
