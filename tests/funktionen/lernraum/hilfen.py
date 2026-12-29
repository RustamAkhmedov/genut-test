"""Gemeinsames für die Tests des Lernraums."""
from __future__ import annotations

import base64
import json
import random
import socket

from starlette.testclient import TestClient

from genut.funktionen.lernraum.raum_app import raum_app
from genut.funktionen.lernraum.zustand import Raum

ADRESSE = "https://abc-def.trycloudflare.com"


def geraet(n=1) -> str:
    return f"geraet-{n:016d}"


def offener_raum(**kw) -> Raum:
    r = Raum("tunnel", **kw)
    r.oeffnen(ADRESSE)
    return r


def kunde(raum: Raum, **kw) -> TestClient:
    """Browser eines Schülers; Pfade gelten ab `/r/<geheimnis>`."""
    return TestClient(raum_app(raum), base_url=f"{ADRESSE}/r/{raum.geheimnis}", follow_redirects=False, **kw)


def beitreten(k: TestClient, name="Anna", n=1) -> dict:
    r = k.post("beitreten", json={"name": name, "geraet": geraet(n)})
    assert r.status_code == 200, r.text
    return r.json()


def kopf(ich: dict) -> dict:
    return {"X-Raum-Sitzung": ich["sitzung"]}


def schluessel(zeichen="x") -> str:
    """Sieht aus wie der Schlüssel eines Cloudflare-Tunnels, gehört aber zu keinem."""
    d = {"a": "0" * 32, "t": "11111111-2222-3333-4444-555555555555", "s": base64.b64encode(zeichen.encode() * 32).decode()}
    return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()


def freier_port() -> int:
    """Unter 32768 wie im echten Betrieb: Dort vergibt das System keine Ports von selbst."""
    while True:
        port = random.randint(20000, 32000)
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
