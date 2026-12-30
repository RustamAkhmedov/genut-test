"""Adapter für die Google-Gemini-API (generateContent mit JSON-Schema).

Schlüssel: Umgebungsvariable GEMINI_API_KEY oder Zeile `GEMINI_API_KEY=…` in `.env` im Projektordner
(gratis unter https://aistudio.google.com/apikey). Modell: config.toml [gemini] modell; leer = das neueste
„flash“-Modell, das die API für generateContent anbietet.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
from pathlib import Path

import httpx

from ..config import WURZEL, daten_ordner
from . import lauf, netz
from .base import TEXT_GRENZE_GROSS, ModellFehler, anhang_hinweis, b64, bild_hinweis_einsetzen, json_aus_text, schema_im_prompt
from .. import sprache
from ..sprache import tx

TIMEOUT = 600
BASIS = "https://generativelanguage.googleapis.com/v1beta"
VERSUCHE = 5          # bei 429/5xx (Gratis-Kontingent: wenige Anfragen pro Minute)
# Schemas, die Gemini als zu komplex ablehnt (400 INVALID_ARGUMENT) – dann JSON-Modus + Schema im Prompt
_ZU_KOMPLEX: set[str] = set()


def schluessel() -> str | None:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if key:
        return key.strip()
    env = daten_ordner(WURZEL) / ".env"
    if env.exists():
        for zeile in env.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(?:export\s+)?(GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*['\"]?([^'\"\s#]+)", zeile)
            if m:
                return m.group(2)
    return None


def _version(name: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", name.split("/")[-1])[:3])


def _netzart(e: httpx.HTTPError) -> str:
    """Art eines Transportfehlers: Zeitüberschreitung beim Verbinden gilt als fehlende Verbindung."""
    if isinstance(e, httpx.TimeoutException) and not isinstance(e, httpx.ConnectTimeout):
        return "zeit"
    return "keine_verbindung"


def _konfig(modell: str, basis: dict) -> dict:
    """Ab Gemini 3 bleibt die Temperatur beim Standard 1.0: Google warnt, dass niedrigere Werte zu Schleifen und
    schlechteren Antworten führen können (Gemini-3-Prompting-Guide). Nur ältere Modelle (2.x) bekommen 0.2;
    Namen ohne Version (z. B. gemini-flash-latest) zeigen auf aktuelle Modelle und bleiben beim Standard."""
    v = _version(modell)
    return {**basis, "temperature": 0.2} if v and v[0] < 3 else basis


class Gemini:
    name = "gemini"
    text_grenze = TEXT_GRENZE_GROSS
    bbox_format = "box_2d"   # Gemini ist auf [ymin, xmin, ymax, xmax] 0–1000 trainiert
    beispiele = True         # Beispiel-Patch im Prompt (pipeline.beispiel_text)

    def __init__(self, cfg: dict):
        self.modell = (cfg.get("modell") or "").strip()
        self.basis = (cfg.get("basis_url") or BASIS).rstrip("/")
        self.gruende: dict[str, int] = {}   # Modell → letzter HTTP-Fehler (für verständliche Meldungen)

    def _key(self) -> str:
        key = schluessel()
        if not key:
            raise ModellFehler(tx("Kein Gemini-Schlüssel: GEMINI_API_KEY in .env oder als Umgebungsvariable setzen "
                                  "(gratis unter https://aistudio.google.com/apikey)"), art="schluessel_fehlt")
        return key

    def _kandidaten(self) -> list[str]:
        """Konfiguriertes Modell, sonst alle gemini-x.y-flash, neueste zuerst (Ausweichen bei Überlastung)."""
        if self.modell:
            return [self.modell]
        if getattr(self, "_liste", None):
            return self._liste
        try:
            r = netz.get(f"{self.basis}/models", params={"pageSize": 200}, headers={"x-goog-api-key": self._key()},
                         timeout=30)
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            art = "schluessel_ungueltig" if code in (401, 403) else "ueberlastet" if code >= 500 else None
            raise ModellFehler(tx("Gemini-Modellliste nicht abrufbar: {grund}", grund=sprache.roh(e)), art=art) from e
        except httpx.HTTPError as e:
            raise ModellFehler(tx("Gemini-Modellliste nicht abrufbar: {grund}", grund=sprache.roh(e)), art=_netzart(e)) from e
        namen = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])
                 and re.search(r"gemini-[\d.]+-flash(-preview|-lite)?$", m["name"])
                 and not re.search(r"gemini-2\.", m["name"])]   # 2.x ist für neue Nutzer abgeschaltet
        if not namen:
            raise ModellFehler(tx("Kein passendes Gemini-Flash-Modell gefunden – in config.toml [gemini] modell eintragen"),
                               art="modell_fehlt")
        # erst alle normalen Flash-Modelle (neueste zuerst), dann die schwächeren „lite“ als letzte Reserve
        self._liste = sorted(namen, key=lambda n: ("lite" not in n, _version(n), "preview" not in n), reverse=True)
        return self._liste

    def _modell(self) -> str:
        return self._kandidaten()[getattr(self, "_nr", 0)]

    def info(self) -> dict:
        """Für die Logs: welches Modell zuletzt geantwortet hat und welche Modelle mit welchem HTTP-Fehler ausgefallen
        sind. Ohne Netzwerkzugriff (nur bereits bekannte Werte)."""
        liste = [self.modell] if self.modell else (getattr(self, "_liste", None) or [])
        nr = getattr(self, "_nr", 0)
        return {"modell": liste[nr] if nr < len(liste) else None, "fehler": dict(self.gruende)}

    def _aufruf(self, prompt: str, bilder: list[Path], schema: dict | None, schema_im_prompt: bool = False) -> str:
        teile: list[dict] = [{"text": bild_hinweis_einsetzen(prompt, anhang_hinweis(bilder))}]
        for b in bilder:
            mime = mimetypes.guess_type(b.name)[0] or "image/jpeg"
            teile.append({"inline_data": {"mime_type": mime, "data": b64(b)}})
        konfig: dict = {}
        if schema is not None:
            konfig["responseMimeType"] = "application/json"
            if not schema_im_prompt:
                konfig["responseJsonSchema"] = schema
        warten = 10.0
        ueberlastet = 0
        gewarnt = False
        aktuell = lauf.aktuell()
        for versuch in range(VERSUCHE * 2):
            url = f"{self.basis}/models/{self._modell()}:generateContent"
            body = {"contents": [{"role": "user", "parts": teile}], "generationConfig": _konfig(self._modell(), konfig)}
            try:
                r = netz.post(url, json=body, headers={"x-goog-api-key": self._key()}, timeout=TIMEOUT)
            except httpx.HTTPError as e:
                if versuch == VERSUCHE * 2 - 1:
                    raise ModellFehler(tx("Gemini nicht erreichbar: {grund}", grund=sprache.roh(e)), art=_netzart(e)) from e
                aktuell.warten(warten, tx("Gemini-Verbindung unterbrochen, neuer Versuch in {sekunden} s", sekunden=f"{warten:.0f}"))
                warten = min(warten * 2, 120)
                continue
            if r.status_code >= 400:
                self.gruende[self._modell()] = r.status_code
            if r.status_code in (500, 502, 503, 504):
                ueberlastet += 1
                if not gewarnt:
                    gewarnt = True
                    aktuell.hinweis(tx("Gemini ist gerade überlastet, das kann viele Minuten dauern. Du kannst warten oder "
                                       "abbrechen und es später oder mit einer anderen KI versuchen."))
                # überlastet: nach 2 Versuchen aufs nächstältere Flash-Modell ausweichen (falls vorhanden)
                if ueberlastet >= 2 and getattr(self, "_nr", 0) + 1 < len(self._kandidaten()):
                    alt = self._modell()
                    self._nr = getattr(self, "_nr", 0) + 1
                    aktuell.hinweis(tx("{alt} ist überlastet, nehme {modell}", alt=alt, modell=self._modell()))
                    ueberlastet = 0
                    continue
                if versuch < VERSUCHE * 2 - 1:
                    aktuell.warten(5, tx("Gemini ist ausgelastet, neuer Versuch in 5 s"))
                    continue
            if r.status_code == 404 and getattr(self, "_nr", 0) + 1 < len(self._kandidaten()):
                alt = self._modell()
                self._nr = getattr(self, "_nr", 0) + 1   # Modell für neue Nutzer abgeschaltet → nächstes
                aktuell.hinweis(tx("{alt} ist nicht verfügbar, nehme {modell}", alt=alt, modell=self._modell()))
                continue
            if r.status_code == 429 and "PerDay" in r.text and getattr(self, "_nr", 0) + 1 < len(self._kandidaten()):
                alt = self._modell()
                self._nr = getattr(self, "_nr", 0) + 1   # Tageslimit dieses Modells erreicht → nächstes Modell
                aktuell.hinweis(tx("Tageslimit von {alt} erreicht, nehme {modell}", alt=alt, modell=self._modell()))
                continue
            if r.status_code == 429 and versuch < VERSUCHE * 2 - 1:
                m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
                sekunden = max(warten, float(m.group(1)) + 1) if m else warten
                aktuell.warten(sekunden, tx("Zu viele Anfragen an {anzeige}, neuer Versuch in {sekunden} s", anzeige="Gemini", sekunden=f"{sekunden:.0f}"))
                warten = min(warten * 2, 120)
                continue
            break
        if r.status_code == 429 and "PerDay" in r.text:
            raise ModellFehler(tx("Gemini: Tageslimit des Gratis-Kontingents bei allen Flash-Modellen erreicht – "
                                  "morgen wieder oder in der Kopfzeile auf Claude umschalten"), art="tageslimit")
        if r.status_code == 429:
            raise ModellFehler(tx("Gemini: zu viele Anfragen in kurzer Zeit – in ein paar Minuten nochmal versuchen. "
                                  "HTTP 429"), art="zu_viele_anfragen")
        if r.status_code >= 500:
            raise ModellFehler(tx("Gemini ist gerade überlastet (alle Flash-Modelle) – in ein paar Minuten nochmal "
                                  "versuchen oder auf Claude umschalten. HTTP {status}", status=r.status_code), art="ueberlastet")
        if r.status_code >= 400:
            if r.status_code in (401, 403) or "API_KEY_INVALID" in r.text:
                art = "schluessel_ungueltig"
            elif r.status_code == 404:
                art = "modell_fehlt"
            else:
                art = None
            raise ModellFehler(tx("Gemini HTTP {status} (Modelle: {modelle}): {text}",
                                  status=r.status_code, modelle=self.gruende, text=r.text[:600]), art=art)
        daten = r.json()
        meta = daten.get("usageMetadata") or {}
        aktuell.verbrauch(meta.get("promptTokenCount"), meta.get("candidatesTokenCount"))
        try:
            kandidat = daten["candidates"][0]
            text = "".join(t.get("text", "") for t in kandidat["content"]["parts"] if not t.get("thought"))
        except (KeyError, IndexError) as e:
            grund = daten.get("promptFeedback") or daten.get("candidates", [{}])[0].get("finishReason")
            raise ModellFehler(tx("Gemini lieferte keinen Text ({grund}): {antwort}",
                                  grund=grund, antwort=json.dumps(daten)[:400]),
                              art="antwort_ungueltig") from e
        if kandidat.get("finishReason") == "MAX_TOKENS":
            raise ModellFehler(tx("Gemini-Antwort abgeschnitten (MAX_TOKENS) – weniger Themen auf einmal generieren"),
                              art="abgeschnitten")
        return text

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return self._aufruf(prompt, bilder, None).strip()

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        roh = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        if roh not in _ZU_KOMPLEX:
            try:
                return json_aus_text(self._aufruf(prompt, bilder, schema))
            except ModellFehler as e:
                if (e.art == "schluessel_ungueltig" or "HTTP 400" not in str(e)
                        or "INVALID_ARGUMENT" not in str(e)):
                    raise
                _ZU_KOMPLEX.add(roh)   # Gemini-Grenze für Schema-Komplexität (viele Blocktypen)
        return json_aus_text(self._aufruf(schema_im_prompt(prompt, schema), bilder, schema, schema_im_prompt=True))
