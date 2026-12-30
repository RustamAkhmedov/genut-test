"""Abbrechbare HTTP-Anfragen für KI-Adapter (008 research R3, contracts/adapter.md).

Ein blockierendes `httpx.post` lässt sich aus einem anderen Thread nicht sicher unterbrechen. Deshalb läuft jede
Anfrage hier als asyncio-Task in einer eigenen Event-Loop (`asyncio.run`); alle 0,5 s wird der aktuelle Lauf geprüft
und ein Lebenszeichen gemeldet. Bei Abbruch wird der Task abgebrochen (die Verbindung schließt dabei) und
`Abgebrochen` geworfen. TCP-Keepalive lässt eine tote Verbindung nach rund 9 s auffallen.

Aufruf nur aus Threads ohne laufende Event-Loop (Job-Threads, `asyncio.to_thread`).
"""
from __future__ import annotations

import asyncio
import socket
from typing import Any

import httpx

from . import lauf
from ..sprache import tx

PRUEF_ABSTAND = 0.5
MAX_ANTWORT = 50 * 1024 * 1024   # entpackt; echte Antworten bleiben unter 1 MB
MAX_LISTE = 10 * 1024 * 1024     # GET fragt nur Modelllisten ab
LISTE_FRIST = 60                 # Sekunden für eine ganze Liste, `timeout` gilt nur je Lesevorgang


class ZuGross(httpx.HTTPError):
    """Der Anbieter schickt mehr, als eine Antwort je hat."""


def _keepalive() -> list[tuple[int, int, int]]:
    opts: list[tuple[int, int, int]] = []
    if hasattr(socket, "SO_KEEPALIVE"):
        opts.append((socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1))
    if hasattr(socket, "TCP_KEEPIDLE"):
        opts.append((socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 3))
    elif hasattr(socket, "TCP_KEEPALIVE"):   # macOS
        opts.append((socket.IPPROTO_TCP, socket.TCP_KEEPALIVE, 3))
    if hasattr(socket, "TCP_KEEPINTVL"):
        opts.append((socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 2))
    if hasattr(socket, "TCP_KEEPCNT"):
        opts.append((socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3))
    return opts


KEEPALIVE = _keepalive()


def _umgebungs_proxies() -> dict[str, httpx.AsyncBaseTransport | None]:
    """Proxys aus der Umgebung wie bei `httpx.post` (mit eigenem Transport übernimmt httpx sie nicht selbst)."""
    try:
        from httpx._utils import get_environment_proxies
        eintraege = get_environment_proxies()
    except Exception:   # interne httpx-Funktion: fehlt sie, ohne Proxy wie bisher ohne Einstellung
        return {}
    return {
        muster: None if url is None else httpx.AsyncHTTPTransport(proxy=url, socket_options=KEEPALIVE)
        for muster, url in eintraege.items()
    }


async def _holen(client: httpx.AsyncClient, methode: str, url: str, kw: dict[str, Any]) -> httpx.Response:
    """Wie `client.request`, liest aber nur bis zur Grenze. Entpackt ist schon hier, daher fällt `Content-Encoding` weg."""
    hoechstens, frist = (MAX_LISTE, LISTE_FRIST) if methode == "GET" else (MAX_ANTWORT, None)
    inhalt = bytearray()
    try:
        async with asyncio.timeout(frist), client.stream(methode, url, **kw) as r:
            async for stueck in r.aiter_bytes():
                inhalt += stueck
                if len(inhalt) > hoechstens:
                    raise ZuGross("response too big")
            kopf = [(n, w) for n, w in r.headers.multi_items() if n.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
            return httpx.Response(r.status_code, headers=kopf, content=bytes(inhalt), request=r.request)
    except TimeoutError:
        raise httpx.ReadTimeout("response too slow") from None


async def _anfrage(methode: str, url: str, timeout: float, kw: dict[str, Any]) -> httpx.Response:
    l = lauf.aktuell()
    l.pruefen()
    host = httpx.URL(url).host or url
    transport = httpx.AsyncHTTPTransport(socket_options=KEEPALIVE)
    async with httpx.AsyncClient(transport=transport, mounts=_umgebungs_proxies(), timeout=timeout) as client:
        task = asyncio.ensure_future(_holen(client, methode, url, kw))
        while True:
            fertig, _ = await asyncio.wait({task}, timeout=PRUEF_ABSTAND)
            if fertig:
                return task.result()
            try:
                l.pruefen()
            except lauf.Abgebrochen:
                task.cancel()
                try:
                    await task
                except BaseException:   # CancelledError oder ein Fehler, der gleichzeitig kam: Abbruch zählt
                    pass
                raise
            l.lebenszeichen(tx("wartet auf Antwort von {host}", host=host))


def _ausfuehren(methode: str, url: str, timeout: float, kw: dict[str, Any]) -> httpx.Response:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "netz.post/netz.get blockieren und dürfen nicht in einer laufenden Event-Loop aufgerufen werden; "
            "bitte über asyncio.to_thread oder einen eigenen Thread aufrufen"
        )
    return asyncio.run(_anfrage(methode, url, timeout, kw))


def post(url: str, *, json: dict | None = None, headers: dict | None = None, timeout: float) -> httpx.Response:
    """Wie `httpx.post`, aber abbrechbar über den aktuellen Lauf. Wirft `httpx.HTTPError` oder `Abgebrochen`."""
    return _ausfuehren("POST", url, timeout, {"json": json, "headers": headers})


def get(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: float) -> httpx.Response:
    """Wie `httpx.get`, aber abbrechbar über den aktuellen Lauf. Wirft `httpx.HTTPError` oder `Abgebrochen`."""
    return _ausfuehren("GET", url, timeout, {"params": params, "headers": headers})
