"""Sich mit dem Lernraum einer anderen Person verbinden und eine Lernseite übernehmen (research R10).

Der Link ist fremd: Nur die zwei Formen aus R10 und eigene Domains bei Cloudflare (specs/019-fester-tunnel/spec.md) werden überhaupt
angesprochen, sonst könnte genUt damit in das eigene Netz oder auf den eigenen Rechner fragen. Antworten sind gezählt, Weiterleitungen gibt es nicht, geprüft wird beim Import.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import zlib

import httpx

from .eigen import host_gueltig
from .zustand import Abgelehnt

GEHEIMNIS = r"/r/[A-Za-z0-9_-]{32}"
TUNNEL = re.compile(rf"https://[a-z0-9-]{{1,63}}\.trycloudflare\.com{GEHEIMNIS}")
WLAN = re.compile(rf"http://([0-9]{{1,3}}(?:\.[0-9]{{1,3}}){{3}}):([0-9]{{1,5}}){GEHEIMNIS}")
PRIVAT = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
EIGEN = re.compile(rf"https://([a-z0-9.-]{{4,253}}){GEHEIMNIS}")
# https://www.cloudflare.com/ips-v4 und /ips-v6, abgerufen am 2026-12-29. Vor jedem Release vergleichen (TODO.md)
CLOUDFLARE = tuple(ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20",
    "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13",
    "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29",
    "2c0f:f248::/32"))
FREIGABE, ABRUF, KENNUNG = re.compile(r"[0-9a-f]{16}"), re.compile(r"[A-Za-z0-9_-]{32}"), re.compile(r"[0-9a-f]{8}")
MAX_BYTES = 30 * 1024 * 1024   # wie beim Import von Hand
MAX_AUSKUNFT = 1000
FRIST_S = 180                  # alles zusammen: 30 MB über einen langsamen Upload


def link_pruefen(roh) -> str:
    """Der Link ohne `/` am Ende, sonst `Abgelehnt("link")`, bevor eine Verbindung entsteht."""
    if not isinstance(roh, str) or len(roh) > 300:
        raise Abgelehnt("link")
    link = roh.strip().split("#")[0].removesuffix("/")
    if TUNNEL.fullmatch(link) or ((m := EIGEN.fullmatch(link)) and host_gueltig(m[1])):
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


def _aufloesen(host: str) -> list[str]:
    return list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)))


def _bei_cloudflare(host: str) -> list[str]:
    """Adressen einer eigenen Domain. Jede muss in einem Netz von Cloudflare liegen: Der Name ist fremd und könnte sonst in das eigene
    Netz oder auf den eigenen Rechner zeigen."""
    try:
        adressen = _aufloesen(host)
    except (OSError, UnicodeError):
        raise Abgelehnt("nicht_erreichbar") from None
    try:
        gut = bool(adressen) and all(any(a in netz for netz in CLOUDFLARE) for a in map(ipaddress.ip_address, adressen))
    except ValueError:
        gut = False
    if not gut:
        raise Abgelehnt("nicht_cloudflare")
    return adressen[:4]


def _holen(url: str, hoechstens: int) -> tuple[int, bytes]:
    """Eigene Domains nur über die eben geprüften Adressen: Noch einmal aufgelöst, könnte der Name woandershin zeigen. Das Zertifikat
    muss trotzdem auf den Namen passen."""
    ziel = httpx.URL(url)
    if ziel.scheme == "http" or TUNNEL.match(url):
        return _abrufen(url, hoechstens)
    for ip in (ips := _bei_cloudflare(ziel.host)):
        try:
            return _abrufen(ziel.copy_with(host=ip), hoechstens, ziel.host)
        except httpx.ConnectError:
            if ip == ips[-1]:
                raise Abgelehnt("nicht_erreichbar") from None


def _abrufen(url: str | httpx.URL, hoechstens: int, host: str | None = None) -> tuple[int, bytes]:
    """Status und entpackter Inhalt. Gezählt wird beim Empfangen und beim Entpacken, eine Bombe füllt keinen Speicher.
    `host`: Name zu einer schon geprüften Adresse, `ConnectError` geht dann an den Aufrufer."""
    ende = time.monotonic() + FRIST_S
    kopf = {"Accept-Encoding": "gzip"} | ({"Host": host} if host else {})
    try:
        # Im WLAN nie über einen Proxy: Er käme an den Laptop der Lehrperson nicht heran. Bei eigenen Domains löste er den Namen selbst auf
        with (httpx.Client(follow_redirects=False, timeout=15, transport=_transport(), trust_env=not host and str(url).startswith("https:")) as c,
              c.stream("GET", url, headers=kopf, extensions={"sni_hostname": host} if host else None) as r):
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
    except httpx.HTTPError as e:
        if host and isinstance(e, httpx.ConnectError):
            raise
        raise Abgelehnt("nicht_erreichbar") from None


def pruefen(roh) -> str:
    """Adresse für den Rahmen, wenn dort wirklich ein Lernraum antwortet. Mit `/` am Ende, das erspart eine Weiterleitung."""
    link = link_pruefen(roh)
    try:
        status, inhalt = _holen(link + "/da", MAX_AUSKUNFT)
    except Abgelehnt as e:
        raise Abgelehnt(e.grund if e.grund in ("nicht_erreichbar", "nicht_cloudflare") else "kein_lernraum") from None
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
