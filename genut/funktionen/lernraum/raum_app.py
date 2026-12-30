"""Was von außen erreichbar ist (specs/016-lernraum/contracts/raum.md, research R3 bis R5).

Eine eigene kleine App statt einer Freigabeliste im genUt-Server: Was hier nicht steht, gibt es am Raum nicht. Alles
außer den Routen aus `routen()`, auch ein falsches Geheimnis oder eine falsche Methode, ergibt dieselbe 404-Seite.
Wer eine Route ergänzt, trägt sie zuerst in `contracts/raum.md` ein, ein Test vergleicht die Liste.
"""
from __future__ import annotations

import asyncio
import gzip
import ipaddress
import json
import logging
import secrets
from collections import Counter
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from ... import farbschemata
from ...schutz import ABGESCHOTTET
from .zustand import Abgelehnt, Freigabe, Raum, Teilnehmer

OBERFLAECHE = Path(__file__).resolve().parent / "oberflaeche"
MAX_KOERPER = 4096
KOERPER_S = 10          # so lange darf ein Körper unterwegs sein
MAX_OFFEN = 200         # gleichzeitige Anfragen je Quelle: Eine ganze Klasse im Schulnetz teilt sich eine Adresse
MAX_ABLEHNUNGEN = 20    # so viele je Raum stehen im Protokoll, der Link ist öffentlich
SITZUNG = "X-Raum-Sitzung"
KOPFZEILEN = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
              "X-Robots-Tag": "noindex"}
CSP_RAUM = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-src 'self'; frame-ancestors http://127.0.0.1:* http://localhost:*; "
            "base-uri 'none'; form-action 'none'")
# Eigener, leerer Ursprung: Die Lernseite kommt weder an den Speicher des Raums noch an seine Schnittstelle (R5)
CSP_LERNSEITE = ABGESCHOTTET
STATUS = {"abgesperrt": 403, "entfernt": 403, "voll": 409, "name": 422, "geraet": 422, "zu_viele": 429,
          "geschlossen": 409, "frage": 422,
          "text": 422, "stumm": 403, "pausiert": 403, "sitzung": 403, "zu_schnell": 429, "zu_oft": 429, "kein_raum": 409}
NEUTRAL = ('<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
           "<title>Nicht gefunden · Not found</title><p>Hier gibt es nichts. Der Link stimmt nicht oder der Unterricht ist vorbei.</p>"
           '<p lang="en">There is nothing here. The link is wrong or the lesson is over.</p>')
_log = logging.getLogger("genut.lernraum")


class _Fehler(Exception):
    def __init__(self, status: int, grund: str):
        self.status, self.grund = status, grund


def quelle(weg: str, scope) -> str:
    """Von wem eine Anfrage kommt, nur im Speicher und nie im Protokoll (FR-024). Durch den Tunnel kommen alle von
    127.0.0.1, dort setzt Cloudflare die Kopfzeile (und überschreibt eine mitgeschickte); im WLAN wäre sie erfunden."""
    if weg == "wlan":
        roh = (scope.get("client") or ("",))[0]
    else:
        roh = next((w.decode("latin-1") for n, w in scope["headers"] if n == b"cf-connecting-ip"), "")
    try:
        ip = ipaddress.ip_address(roh.strip())
    except ValueError:
        return ""
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


def _nicht_gefunden() -> Response:
    return Response(NEUTRAL, 404, media_type="text/html")


def _packen(request: Request, inhalt: bytes, typ: str, **kopf: str) -> Response:
    """Klein übertragen: Alles geht über den Upload der Lehrperson."""
    if len(inhalt) > 600 and "gzip" in request.headers.get("accept-encoding", ""):
        inhalt = gzip.compress(inhalt, 6, mtime=0)
        kopf["Content-Encoding"] = "gzip"
    return Response(inhalt, media_type=typ, headers={**kopf, "Vary": "Accept-Encoding"})


def _json(request: Request, daten: dict) -> Response:
    return _packen(request, json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), "application/json")


async def _koerper(request: Request) -> dict:
    """JSON-Objekt mit höchstens 4 KB. Nur `application/json`: Das kann eine Seite mit fremdem Ursprung (auch eine
    freigegebene Lernseite) nicht ohne Vorabfrage schicken, und die beantwortet der Raum nicht."""
    request.state.gelesen = int(laenge) if (laenge := request.headers.get("content-length", "")).isdecimal() else 0
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise _Fehler(415, "form")
    roh = bytearray()
    try:
        async with asyncio.timeout(KOERPER_S):
            async for stueck in request.stream():
                roh += stueck
                request.state.gelesen = len(roh)
                if len(roh) > MAX_KOERPER:
                    raise _Fehler(413, "zu_gross")
    except TimeoutError:
        raise _Fehler(408, "zu_langsam") from None
    except ClientDisconnect:   # sonst stünde je abgebrochener Anfrage ein ganzer Fehlerbericht im Protokoll
        raise _Fehler(400, "abgebrochen") from None
    try:
        daten = json.loads(roh)
    except (ValueError, RecursionError):
        raise _Fehler(422, "form") from None
    if not isinstance(daten, dict):
        raise _Fehler(422, "form")
    return daten


def _seit(request: Request) -> int:
    wert = request.query_params.get("seit", "")
    return int(wert) if wert.isascii() and wert.isdigit() and len(wert) < 16 else 0


def _datei(request: Request, pfad: Path, typ: str, name: str | None, csp: str | None = None) -> Response:
    """Fertige Datei, gepackt, wenn daneben eine `.gz` liegt."""
    kopf = {"Vary": "Accept-Encoding"}
    if csp:
        kopf["Content-Security-Policy"] = csp
    gepackt = pfad.with_name(pfad.name + ".gz")
    if "gzip" in request.headers.get("accept-encoding", "") and gepackt.is_file():
        pfad, kopf["Content-Encoding"] = gepackt, "gzip"
    if not pfad.is_file():
        return _nicht_gefunden()   # eben zurückgenommen
    return FileResponse(pfad, media_type=typ, filename=name, headers=kopf)


TYPEN = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".odt": "application/vnd.oasis.opendocument.text", ".txt": "text/plain; charset=utf-8"}
HTML = "text/html; charset=utf-8"


def routen(raum: Raum) -> FastAPI:
    """Die vollständige Liste, Pfade ohne `/r/<geheimnis>`. Dazu kommt nur `lernseite` unter eigener Adresse."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    # Einmal je Raum lesen: feste Dateien, keine Pfade aus der Anfrage. Die Farben sind dieselben wie in App und Lernseite.
    fest = {n: (OBERFLAECHE / n).read_bytes() for n in ("raum.html", "raum.css", "raum.js", "texte.js")}
    terrakotta = "\n".join(farbschemata.css().splitlines()[:3])
    fest["raum.css"] = terrakotta.encode("utf-8") + b"\n" + fest["raum.css"]

    abgelehnt = 0

    fest_gepackt = {n: gzip.compress(inhalt, 9, mtime=0) for n, inhalt in fest.items()}   # einmal, nicht je Anfrage

    def datei(request: Request, name: str, typ: str, **kopf: str) -> Response:
        gepackt = "gzip" in request.headers.get("accept-encoding", "")
        return Response(fest_gepackt[name] if gepackt else fest[name], media_type=typ,
                        headers={**kopf, "Vary": "Accept-Encoding", **({"Content-Encoding": "gzip"} if gepackt else {})})

    def ablehnung_melden(request: Request, e: _Fehler) -> None:
        """Warum jemand nicht hereinkam. Ohne Name, Gerät und Adresse (FR-024)."""
        nonlocal abgelehnt
        abgelehnt += 1
        if abgelehnt <= MAX_ABLEHNUNGEN:
            _log.warning("Beitreten abgelehnt: %d %s (%d Byte)", e.status, e.grund, getattr(request.state, "gelesen", 0))

    def person(request: Request) -> Teilnehmer:
        try:
            t = raum.person(request.headers.get(SITZUNG))
        except Abgelehnt as e:
            raise _Fehler(STATUS[e.grund], e.grund) from None
        if t is None:
            raise _Fehler(403, "sitzung")
        raum.gesehen(t)
        return t

    def freigabe(request: Request, fid: str) -> Freigabe | None:
        """`None` auch bei falschem Abruf: Von außen sieht beides gleich aus wie etwas, das es nicht gibt."""
        return raum.freigabe(fid) if raum.person_abruf(request.query_params.get("a")) else None

    @app.get("/")
    async def seite(request: Request):
        return datei(request, "raum.html", HTML, **{"Content-Security-Policy": CSP_RAUM})

    @app.get("/raum.css")
    async def css(request: Request):
        return datei(request, "raum.css", "text/css; charset=utf-8")

    @app.get("/raum.js")
    async def js(request: Request):
        return datei(request, "raum.js", "text/javascript; charset=utf-8")

    @app.get("/texte.js")
    async def texte(request: Request):
        return datei(request, "texte.js", "text/javascript; charset=utf-8")

    @app.get("/da")
    async def da(request: Request):
        return _json(request, {"kennung": raum.kennung, "offen": raum.zustand == "offen"})

    @app.post("/beitreten")
    async def beitreten(request: Request):
        try:
            daten = await _koerper(request)
            t = raum.beitreten(daten.get("name"), daten.get("geraet"), quelle(raum.weg, request.scope))
        except Abgelehnt as e:
            raise _Fehler(STATUS[e.grund], e.grund) from None
        return _json(request, {"id": t.id, "name": t.name, "sitzung": t.sitzung, "abruf": t.abruf, "blick": t.blick})

    @app.get("/stand")
    async def stand(request: Request):
        t = person(request)
        return _json(request, {"beendet": True} if raum.zustand == "beendet" else raum.stand_aussen(t, _seit(request)))

    @app.post("/antwort")
    async def antwort(request: Request):
        t = person(request)
        daten = await _koerper(request)
        try:
            return _json(request, raum.antworten(t, daten.get("paket"), daten.get("frage"), daten.get("option")))
        except Abgelehnt as e:
            raise _Fehler(STATUS[e.grund], e.grund) from None

    @app.post("/chat")
    async def chat(request: Request):
        t = person(request)
        daten = await _koerper(request)
        try:
            raum.schreiben(t, daten.get("text"))
        except Abgelehnt as e:
            raise _Fehler(STATUS[e.grund], e.grund) from None
        return Response(status_code=204)

    @app.get("/laden/{id}")
    async def laden(request: Request, id: str):  # noqa: A002
        f = freigabe(request, id)
        if f is None:
            return _nicht_gefunden()
        typ = HTML if f.art == "lernseite" else TYPEN.get(Path(f.dateiname).suffix.lower(), "application/octet-stream")
        return _datei(request, f.laden, typ, f.dateiname, CSP_LERNSEITE)

    @app.exception_handler(_Fehler)
    async def fehler(request: Request, e: _Fehler):
        if request.url.path == "/beitreten":
            ablehnung_melden(request, e)
        if raum.zustand == "beendet":
            return _nicht_gefunden()
        return Response(json.dumps({"fehler": e.grund}), e.status, media_type="application/json",
                        headers={"Connection": "close"} if e.status == 408 else None)

    @app.exception_handler(HTTPException)   # keine Route oder falsche Methode
    async def keine_route(_request: Request, _e: HTTPException):
        return _nicht_gefunden()

    return app


def lernseite(raum: Raum, request: Request, blick: str, fid: str) -> Response:
    """Ansicht einer Lernseite unter `/l/<blick>/<id>`: nie unter `/r/<geheimnis>`."""
    f = raum.freigabe(fid) if request.method == "GET" and raum.person_blick(blick) else None
    return _datei(request, f.ansicht, HTML, None, CSP_LERNSEITE) if f and f.ansicht else _nicht_gefunden()


def raum_app(raum: Raum):
    """ASGI-App für den eigenen Port: prüft `Host` und Geheimnis, bevor eine Route die Anfrage sieht."""
    innen = routen(raum)
    fremd_gemeldet = False
    offen: Counter[str] = Counter()     # laufende Anfragen je Quelle

    async def app(scope, receive, send):
        nonlocal fremd_gemeldet
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1000})
            return

        async def mit_kopfzeilen(nachricht):
            if nachricht["type"] == "http.response.start":
                eigene = {n.lower().encode(): w.encode() for n, w in KOPFZEILEN.items()}
                nachricht = {**nachricht, "headers": [*((n, w) for n, w in nachricht.get("headers", []) if n.lower() not in eigene),
                                                      *eigene.items()]}
            await send(nachricht)

        antwort = _nicht_gefunden()
        host = next((w.decode("latin-1").lower() for n, w in scope["headers"] if n == b"host"), "")
        teile = scope["path"].split("/", 3)   # "", "r", <geheimnis>, <rest>
        if (host in raum.hosts() and len(teile) >= 3 and teile[1] == "r"
                and secrets.compare_digest(teile[2].encode("utf-8", "replace"), raum.geheimnis.encode())):
            if raum.zustand == "beendet" and teile[3:] != ["stand"]:
                pass
            elif len(teile) == 3:
                if scope["method"] == "GET":   # ohne Schrägstrich gingen raum.js und raum.css ins Leere
                    antwort = Response(status_code=307, headers={"Location": f"/r/{raum.geheimnis}/"})
            else:
                antwort = innen
                scope = {**scope, "path": "/" + teile[3], "raw_path": ("/" + teile[3]).encode("utf-8", "replace"), "root_path": ""}
        elif host in raum.hosts() and len(teile) == 4 and teile[1] == "l" and raum.zustand != "beendet":
            antwort = lernseite(raum, Request(scope), teile[2], teile[3])
        elif host not in raum.hosts() and raum.laeuft() and not fremd_gemeldet:
            fremd_gemeldet = True
            _log.warning("Anfrage unter einer unbekannten Adresse, der Raum antwortet dort nicht")
        von = quelle(raum.weg, scope)
        if offen[von] >= MAX_OFFEN:
            antwort = Response(status_code=503, headers={"Retry-After": "5"})
        offen[von] += 1
        try:
            await antwort(scope, receive, mit_kopfzeilen)
        finally:
            offen[von] -= 1
            if not offen[von]:
                del offen[von]

    return app
