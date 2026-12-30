"""Universal-Adapter für OpenAI-kompatible Anbieter (`POST {basis_url}/chat/completions`), siehe
specs/009-weitere-anbieter-api/contracts/adapter.md und research R1–R4.

Ein Adapter für alle Anbieter (OpenAI, xAI, OpenRouter, Mistral, Groq, DeepSeek, LM Studio, eigene): Unterschiede stehen
als Daten in den Anbieter-Vorlagen (`max_bilder`, `beispiele`, `lokal`). Bilder gehen als `data:`-URL mit, strukturierte
Antworten in drei Stufen (research R2). Weder `temperature` noch `max_tokens` werden gesendet (R1).
"""
from __future__ import annotations

import mimetypes
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .. import vorgang
from . import lauf, netz
from .base import TEXT_GRENZE, TEXT_GRENZE_LOKAL, ModellFehler, anhang_hinweis, b64, bild_hinweis_einsetzen, json_aus_text, schema_im_prompt
from ..sprache import tx

TIMEOUT = 900   # s je Aufruf (harte Obergrenze)
MAX_WARTEN = 60   # s, so lange wartet der Adapter höchstens auf `retry-after`
_STUFE: dict[tuple[str, str], int] = {}   # (basis_url, modell) -> funktionierende json-Stufe

_ABGELEHNT = re.compile(r"response_format|json_schema|schema|not supported|unsupported", re.I)
_GUTHABEN = re.compile(r"insufficient_quota|credit|balance", re.I)
_MODELL_FEHLT = re.compile(r"model_not_found|does not exist", re.I)


class _FormatAbgelehnt(ModellFehler):
    """Der Anbieter lehnt das `response_format` dieser Stufe ab (HTTP 400/422) – nächste Stufe versuchen."""


class OpenAIKompatibel:
    bbox_format = "relativ"

    def __init__(self, name: str, anzeige: str, basis_url: str, modell: str,
                 schluessel: Callable[[], str | None], *, max_bilder: int | None = None,
                 json_stufe: int | None = None, lokal: bool = False, beispiele: bool = False,
                 schluessel_pflicht: bool = False):
        self.name = name
        self.anzeige = anzeige
        self.basis_url = basis_url.rstrip("/")
        self.modell = modell
        self._schluessel = schluessel
        self.max_bilder = max_bilder
        self.json_stufe = json_stufe if json_stufe in (1, 2, 3) else None
        self.lokal = lokal
        self.beispiele = beispiele
        self.schluessel_pflicht = schluessel_pflicht
        self.zuletzt_stufe: int | None = None   # Stufe der letzten erfolgreichen json()-Antwort (Verbindungstest)

    @property
    def text_grenze(self) -> int:
        """Ein Modell auf diesem Rechner hat meist ein ähnlich kleines Fenster wie bei Ollama."""
        hier = urlsplit(self.basis_url).hostname in ("localhost", "127.0.0.1", "::1")
        return TEXT_GRENZE_LOKAL if self.lokal or hier else TEXT_GRENZE

    def info(self) -> dict:
        return {"ki": self.anzeige, "modell": self.modell}

    # ---------- Hilfen ----------

    def _sicher(self, text: str) -> str:
        """Text für Fehlermeldungen: Schlüssel und bekannte Geheimnisse geschwärzt."""
        schluessel = self._schluessel()
        if schluessel and len(schluessel) >= 4:
            text = text.replace(schluessel, "***")
        return vorgang.schwaerzen(text)

    def _kopf(self) -> dict[str, str]:
        kopf = {"Content-Type": "application/json"}
        schluessel = self._schluessel()
        if schluessel:
            kopf["Authorization"] = f"Bearer {schluessel}"
        elif self.schluessel_pflicht:
            raise ModellFehler(tx("Für {anzeige} fehlt der Schlüssel", anzeige=self.anzeige), art="schluessel_fehlt")
        return kopf

    def _nachricht(self, prompt: str, bilder: list[Path]) -> dict:
        if self.max_bilder is not None and len(bilder) > self.max_bilder:
            weg = len(bilder) - self.max_bilder
            werte = {"anzeige": self.anzeige, "max": self.max_bilder, "weg": weg}
            lauf.aktuell().hinweis(
                tx("{anzeige} nimmt nur {max} Bilder pro Anfrage, {weg} Bild wurde weggelassen", **werte) if weg == 1 else
                tx("{anzeige} nimmt nur {max} Bilder pro Anfrage, {weg} Bilder wurden weggelassen", **werte))
            bilder = bilder[:self.max_bilder]
        text = bild_hinweis_einsetzen(prompt, anhang_hinweis(bilder))
        if not bilder:
            return {"role": "user", "content": text}   # ohne Bilder ein einfacher String (lokale Server)
        teile: list[dict] = [{"type": "text", "text": text}]
        for b in bilder:
            mime = mimetypes.guess_type(b.name)[0] or "image/jpeg"
            teile.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64(b)}"}})
        return {"role": "user", "content": teile}

    @staticmethod
    def _fehlertext(r: httpx.Response) -> str:
        try:
            daten = r.json()
        except ValueError:
            return r.text
        fehler = daten.get("error") if isinstance(daten, dict) else None
        if isinstance(fehler, dict) and fehler.get("message"):
            return str(fehler["message"])
        if isinstance(fehler, str):
            return fehler
        return r.text

    @staticmethod
    def _retry_after(r: httpx.Response, standard: float) -> float:
        try:
            return min(max(float(r.headers.get("retry-after", "")), 0.0), MAX_WARTEN)
        except ValueError:
            return standard

    def _fehler_fuer(self, r: httpx.Response, mit_format: bool, mit_bildern: bool) -> ModellFehler:
        """Fehlerausnahme zu einer Antwort mit Status ≥ 400 (ohne Wiederholungslogik)."""
        code = r.status_code
        text = self._fehlertext(r)
        kurz = self._sicher(text[:600])
        if code in (401, 403):
            return ModellFehler(f"{self.anzeige} HTTP {code}: {kurz}", art="schluessel_ungueltig")
        if code == 402 or _GUTHABEN.search(text):
            return ModellFehler(f"{self.anzeige} HTTP {code}: {kurz}", art="guthaben")
        if code == 404 or _MODELL_FEHLT.search(text):
            return ModellFehler(f"{self.anzeige} HTTP {code}: {kurz}", art="modell_fehlt")
        if code == 400 and mit_bildern and "image" in text.lower():
            return ModellFehler(tx("Dieses Modell nimmt keine Bilder an"), art="eingabe")
        if code in (400, 422) and mit_format and _ABGELEHNT.search(text):
            return _FormatAbgelehnt(f"{self.anzeige} HTTP {code}: {kurz}")
        return ModellFehler(f"{self.anzeige} HTTP {code}: {kurz}")

    def _netzfehler(self, e: httpx.HTTPError) -> ModellFehler:
        text = self._sicher(str(e))
        if isinstance(e, httpx.TimeoutException) and not isinstance(e, httpx.ConnectTimeout):
            return ModellFehler(tx("{name} antwortet nicht: {grund}", name=self.anzeige, grund=text), art="zeit")
        art = "lokal_aus" if self.lokal else "keine_verbindung"
        return ModellFehler(tx("{name} nicht erreichbar: {grund}", name=self.anzeige, grund=text), art=art)

    def _aufruf(self, nachricht: dict, response_format: dict | None) -> str:
        """Eine Anfrage mit Wiederholungen bei 429/5xx; liefert den Antworttext."""
        body: dict = {"model": self.modell, "messages": [nachricht]}
        if response_format is not None:
            body["response_format"] = response_format
        mit_bildern = isinstance(nachricht["content"], list)
        url = f"{self.basis_url}/chat/completions"
        kopf = self._kopf()
        aktuell = lauf.aktuell()
        zu_viele = ueberlastet = 0
        while True:
            try:
                r = netz.post(url, json=body, headers=kopf, timeout=TIMEOUT)
            except httpx.HTTPError as e:
                raise self._netzfehler(e) from None
            if r.status_code < 400:
                break
            if r.status_code == 429 and not _GUTHABEN.search(self._fehlertext(r)):
                if zu_viele >= 3:
                    raise ModellFehler(tx("{anzeige} HTTP 429: {text}",
                                          anzeige=self.anzeige, text=self._sicher(self._fehlertext(r)[:600])),
                                       art="zu_viele_anfragen")
                sekunden = self._retry_after(r, 10.0 * 2 ** zu_viele)
                zu_viele += 1
                aktuell.warten(sekunden, tx("Zu viele Anfragen an {anzeige}, neuer Versuch in {sekunden} s", anzeige=self.anzeige, sekunden=f"{sekunden:.0f}"))
                continue
            if r.status_code >= 500:
                if ueberlastet >= 2:
                    raise ModellFehler(tx("{anzeige} HTTP {status}: {text}",
                                          anzeige=self.anzeige, status=r.status_code, text=self._sicher(self._fehlertext(r)[:600])), art="ueberlastet")
                sekunden = 15.0 * 2 ** ueberlastet
                ueberlastet += 1
                aktuell.warten(sekunden, tx("{anzeige} ist ausgelastet, neuer Versuch in {sekunden} s", anzeige=self.anzeige, sekunden=f"{sekunden:.0f}"))
                continue
            raise self._fehler_fuer(r, response_format is not None, mit_bildern)
        return self._lesen(r)

    def _lesen(self, r: httpx.Response) -> str:
        try:
            daten = r.json()
            wahl = daten["choices"][0]
            inhalt = wahl["message"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise ModellFehler(tx("{anzeige} lieferte keine lesbare Antwort: {text}",
                                  anzeige=self.anzeige, text=self._sicher(r.text[:400])),
                               art="antwort_ungueltig") from e
        usage = daten.get("usage") if isinstance(daten, dict) else None
        if isinstance(usage, dict):
            lauf.aktuell().verbrauch(usage.get("prompt_tokens"), usage.get("completion_tokens"))
        if isinstance(inhalt, list):
            inhalt = "".join(t.get("text", "") for t in inhalt if isinstance(t, dict))
        if wahl.get("finish_reason") == "length":
            raise ModellFehler(tx("{anzeige}: Antwort abgeschnitten (Länge erreicht) – weniger Themen auf einmal "
                                  "erzeugen", anzeige=self.anzeige), art="abgeschnitten")
        if not isinstance(inhalt, str) or not inhalt.strip():
            raise ModellFehler(tx("{anzeige} lieferte eine leere Antwort", anzeige=self.anzeige), art="antwort_ungueltig")
        return inhalt

    # ---------- Schnittstelle `Modell` ----------

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return self._aufruf(self._nachricht(prompt, bilder), None).strip()

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        schluessel = (self.basis_url, self.modell)
        stufe = self.json_stufe or _STUFE.get(schluessel) or 1
        while True:
            if stufe == 1:
                fmt = {"type": "json_schema", "json_schema": {"name": "antwort", "schema": schema, "strict": False}}
                eingabe = prompt
            else:
                fmt = {"type": "json_object"} if stufe == 2 else None
                eingabe = schema_im_prompt(prompt, schema)
            try:
                antwort = self._aufruf(self._nachricht(eingabe, bilder), fmt)
            except _FormatAbgelehnt:
                if stufe >= 3:
                    raise
                stufe += 1
                continue
            _STUFE[schluessel] = self.zuletzt_stufe = stufe
            return json_aus_text(antwort)
