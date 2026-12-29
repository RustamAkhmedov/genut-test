"""Eigene, feste Adresse über einen Cloudflare-Tunnel der Lehrperson (specs/019-fester-tunnel/spec.md). Beta: noch nie mit einer
echten Domain ausprobiert.

Adresse und Port stehen in `config.toml`, der Schlüssel nur in `.env`. Er geht allein über die Umgebung an `cloudflared`
(tunnel.py), nie über eine Aufrufzeile, ein Protokoll oder eine Antwort des Servers.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field

import httpx

from ... import config, env_datei

TOKEN = "GENUT_LERNRAUM_TOKEN"   # endet auf _TOKEN: `vorgang.schwaerzen` erkennt daran Schlüssel
ABSCHNITT = "lernraum"
PORT = config.STANDARD[ABSCHNITT]["port"]   # unter 32768, dort vergibt kein System Ports von selbst
MAX_SCHLUESSEL = 1000
_TEIL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(?:{_TEIL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{1,59}})")
# Endungen, die es im Internet nicht gibt: Solche Namen führen ins eigene Netz oder auf den eigenen Rechner
_INTERN = {"localhost", "local", "internal", "intranet", "private", "corp", "home", "lan", "arpa", "onion", "alt", "test", "example",
           "invalid"}


class Ungueltig(Exception):
    """`grund`: adresse_form, schluessel_form, port_form, speichern. Nennt die Eingabe nie."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


@dataclass(frozen=True)
class Zugang:
    adresse: str                               # https://unterricht.meine-domain.at
    port: int
    schluessel: str = field(repr=False)


def host_gueltig(host: str) -> bool:
    """Eigene Domain im Internet: keine Zahlenadresse, kein interner Name, nicht der Gratis-Tunnel."""
    return (len(host) <= 253 and _HOST.fullmatch(host) is not None and host.rsplit(".", 1)[1] not in _INTERN
            and not f".{host}".endswith(".trycloudflare.com"))


def ursprung(host: str) -> str:
    return f"https://{host}"


# ---------------------------------------------------------------- Eingaben prüfen

def adresse_lesen(roh) -> str:
    """Name der Domain, mit oder ohne `https://` eingegeben. Umlaute werden zur Schreibweise des Internets (`xn--…`)."""
    if not isinstance(roh, str) or len(roh) > 300:
        raise Ungueltig("adresse_form")
    text = roh.strip().lower().removeprefix("https://").removesuffix("/")
    if not text.isascii():
        try:
            text = httpx.URL(f"https://{text}").raw_host.decode("ascii") if re.fullmatch(r"[\w.-]+", text) else ""
        except (httpx.InvalidURL, UnicodeError):
            text = ""
    if not host_gueltig(text):
        raise Ungueltig("adresse_form")
    return text


def schluessel_lesen(roh) -> str:
    """Der Schlüssel, auch aus dem ganzen Befehl, den Cloudflare zum Kopieren anbietet. Geprüft wird nur die Form."""
    if isinstance(roh, str) and len(roh) <= 5000:
        for m in re.finditer(r"eyJ[A-Za-z0-9+/_-]{60,}={0,2}", roh):
            try:
                d = json.loads(base64.b64decode(m[0].replace("-", "+").replace("_", "/"), validate=True))
            except (ValueError, RecursionError):
                continue
            if (isinstance(d, dict) and all(isinstance(d.get(k), str) and d[k] for k in ("a", "t", "s"))
                    and env_datei.gueltig(m[0], MAX_SCHLUESSEL)):
                return m[0]
    raise Ungueltig("schluessel_form")


def port_lesen(roh) -> int:
    if type(roh) is not int or not 1024 <= roh <= 65535 or roh == config.laden()["server"]["port"]:
        raise Ungueltig("port_form")
    return roh


# ---------------------------------------------------------------- Gespeichertes

def _eintrag() -> dict:
    return config.laden().get(ABSCHNITT) or {}


def zugang() -> Zugang | None:
    """Vollständig eingerichtet, sonst `None`. Auch von Hand Eingetragenes wird geprüft."""
    d, geheim = _eintrag(), env_datei.lesen(TOKEN)
    if not d.get("adresse") or not geheim:
        return None
    try:
        return Zugang(ursprung(adresse_lesen(d["adresse"])), port_lesen(d.get("port", PORT)), schluessel_lesen(geheim))
    except Ungueltig:
        return None


def stand() -> dict:
    """Für die Oberfläche, ohne den Schlüssel."""
    d = _eintrag()
    return {"adresse": str(d.get("adresse") or ""), "port": d.get("port", PORT), "schluessel": env_datei.lesen(TOKEN) is not None,
            "eingerichtet": zugang() is not None}


def speichern(adresse, port, schluessel) -> None:
    """Alles oder nichts. Ohne neuen Schlüssel bleibt der gespeicherte."""
    host, port, alt = adresse_lesen(adresse), port_lesen(port), env_datei.lesen(TOKEN)
    neu = alt if schluessel is None and alt else schluessel_lesen(schluessel)
    vorher = config.rohbytes()
    try:
        if neu != alt:
            env_datei.setzen(TOKEN, neu, maximum=MAX_SCHLUESSEL)
        config.wert_setzen(ABSCHNITT, "adresse", host)
        config.wert_setzen(ABSCHNITT, "port", port)
    except (OSError, ValueError):
        for zurueck in (lambda: config.rohbytes() != vorher and config.zuruecksetzen(vorher),
                        lambda: neu != alt and (env_datei.setzen(TOKEN, alt, maximum=MAX_SCHLUESSEL) if alt else env_datei.entfernen(TOKEN))):
            try:
                zurueck()
            except (OSError, ValueError):
                pass
        raise Ungueltig("speichern") from None


def entfernen() -> None:
    """Zuerst der Schlüssel."""
    try:
        env_datei.entfernen(TOKEN)
        config.abschnitt_entfernen(ABSCHNITT)
    except (OSError, ValueError):
        raise Ungueltig("speichern") from None
