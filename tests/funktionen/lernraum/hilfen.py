"""Gemeinsames für die Tests des Lernraums."""
from __future__ import annotations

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
