"""Sich mit dem Lernraum einer anderen Person verbinden und eine Lernseite übernehmen (research R10).

Der Link ist fremd: Nur die zwei Formen aus R10 werden überhaupt angesprochen, sonst könnte genUt damit in das eigene Netz
oder auf den eigenen Rechner fragen. Antworten sind gezählt, Weiterleitungen gibt es nicht, geprüft wird beim Import.
"""
from __future__ import annotations

import ipaddress
import json
import re
import time
import zlib

import httpx

from .zustand import Abgelehnt

GEHEIMNIS = r"/r/[A-Za-z0-9_-]{32}"
TUNNEL = re.compile(rf"https://[a-z0-9-]{{1,63}}\.trycloudflare\.com{GEHEIMNIS}")
WLAN = re.compile(rf"http://([0-9]{{1,3}}(?:\.[0-9]{{1,3}}){{3}}):([0-9]{{1,5}}){GEHEIMNIS}")
PRIVAT = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
FREIGABE, ABRUF, KENNUNG = re.compile(r"[0-9a-f]{16}"), re.compile(r"[A-Za-z0-9_-]{32}"), re.compile(r"[0-9a-f]{8}")
MAX_BYTES = 30 * 1024 * 1024   # wie beim Import von Hand
MAX_AUSKUNFT = 1000
FRIST_S = 180                  # alles zusammen: 30 MB über einen langsamen Upload


def link_pruefen(roh) -> str:
    """Der Link ohne `/` am Ende, sonst `Abgelehnt("link")`, bevor eine Verbindung entsteht."""
    if not isinstance(roh, str) or len(roh) > 300:
        raise Abgelehnt("link")
    link = roh.strip().split("#")[0].removesuffix("/")
    if TUNNEL.fullmatch(link):
        return link
    if (m := WLAN.fullmatch(link)) and 0 < int(m[2]) < 65536:
        try:
            adresse = ipaddress.IPv4Address(m[1])
        except ValueError:
            raise Abgelehnt("link") from None
        if any(adresse in netz for netz in PRIVAT):
            return link
    raise Abgelehnt("link")


def _transport() -> httpx.BaseTransport | None:
    return None   # Tests setzen hier einen nachgemachten Rechner ein


def _holen(url: str, hoechstens: int) -> tuple[int, bytes]:
    """Status und entpackter Inhalt. Gezählt wird beim Empfangen und beim Entpacken, eine Bombe füllt keinen Speicher."""
    ende = time.monotonic() + FRIST_S
    try:
        # Im WLAN nie über einen Proxy: Er käme an den Laptop der Lehrperson nicht heran
        with (httpx.Client(follow_redirects=False, timeout=15, transport=_transport(), trust_env=url.startswith("https:")) as c,
              c.stream("GET", url, headers={"Accept-Encoding": "gzip"}) as r):
            if r.status_code != 200:
                return r.status_code, b""
            art = r.headers.get("content-encoding", "").strip().lower()
            if art not in ("", "gzip"):
                raise Abgelehnt("laden_fehler")
            aus, empfangen, packer = bytearray(), 0, zlib.decompressobj(31) if art else None
            for stueck in r.iter_raw():
                empfangen += len(stueck)
                if time.monotonic() > ende:
                    raise Abgelehnt("nicht_erreichbar")
                if empfangen > hoechstens:
                    raise Abgelehnt("zu_gross")
                aus += packer.decompress(stueck, hoechstens + 1 - len(aus)) if packer else stueck
                if len(aus) > hoechstens:
                    raise Abgelehnt("zu_gross")
            if packer and not packer.eof:
                raise Abgelehnt("laden_fehler")   # abgeschnitten
            return 200, bytes(aus)
    except zlib.error:
        raise Abgelehnt("laden_fehler") from None
    except httpx.HTTPError:
        raise Abgelehnt("nicht_erreichbar") from None


def pruefen(roh) -> str:
    """Adresse für den Rahmen, wenn dort wirklich ein Lernraum antwortet. Mit `/` am Ende, das erspart eine Weiterleitung."""
    link = link_pruefen(roh)
    try:
        status, inhalt = _holen(link + "/da", MAX_AUSKUNFT)
    except Abgelehnt as e:
        raise Abgelehnt("nicht_erreichbar" if e.grund == "nicht_erreichbar" else "kein_lernraum") from None
    if status >= 500:   # Cloudflare, wenn der Laptop weg ist
        raise Abgelehnt("nicht_erreichbar")
    try:
        d = json.loads(inhalt)
        echt = isinstance(d["offen"], bool) and KENNUNG.fullmatch(d["kennung"])
    except (ValueError, TypeError, KeyError, RecursionError):
        echt = False
    if not echt:
        raise Abgelehnt("kein_lernraum")
    return link + "/"


def laden(roh, fid, abruf) -> bytes:
    """Die freigegebene Lernseite zum Importieren."""
    link = link_pruefen(roh)
    if not (isinstance(fid, str) and FREIGABE.fullmatch(fid) and isinstance(abruf, str) and ABRUF.fullmatch(abruf)):
        raise Abgelehnt("freigabe_weg")
    status, inhalt = _holen(f"{link}/laden/{fid}?a={abruf}", MAX_BYTES)
    if status >= 500:
        raise Abgelehnt("nicht_erreichbar")
    if status != 200:
        raise Abgelehnt("freigabe_weg")
    return inhalt
