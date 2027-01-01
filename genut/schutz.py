"""Schutz vor fremden Webseiten und fremden Konten: genUt antwortet nur seiner eigenen Oberfläche.

Der Server ist nur auf diesem Rechner erreichbar, aber jede im Browser offene Webseite kann Anfragen an 127.0.0.1
schicken. `NurEigeneOberflaeche` steht deshalb vor der ganzen App, neue Routen sind von selbst geschützt.
Hinein kommt außerdem nur, wer das Cookie dieses Starts hat (`zugang.py`): 127.0.0.1 erreicht jedes Konto am Rechner.
`schreibschutz` prüft die Herkunft an einzelnen Routen (specs/005b-ein-genut/research.md R10) und bleibt als zweite Sperre,
auch für Apps ohne den Türsteher:
`@router.post("/…", dependencies=[Depends(schreibschutz)])`.
"""
from __future__ import annotations

import html
import re

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse

from . import sprache, zugang
from .sprache import t, tx

KOPFZEILE = "X-Genut"
ABGELEHNT = tx("Anfrage abgelehnt: Sie kommt nicht aus der genUt-Oberfläche")
OHNE_ZUGANG = tx("Diese Seite gehört nicht mehr zum laufenden genUt. Bitte öffne genUt über das Symbol.")
_OFFEN = "/api/fenster/instanz"   # ein zweiter Start erkennt damit genUt; verrät nichts über Projekte
_HOSTS = ("127.0.0.1", "localhost", "[::1]")
_LESEND = ("GET", "HEAD", "OPTIONS")


def _eigener_host(request: Request) -> bool:
    """`Host` nennt diesen Rechner und den Port, auf dem die Anfrage ankam. Gegen DNS-Rebinding: Zeigt eine fremde
    Adresse auf 127.0.0.1, steht hier trotzdem ihr Name."""
    server = request.scope.get("server")
    host = request.headers.get("host", "").lower()
    if not server:
        return False
    erlaubt = {f"{h}:{server[1]}" for h in _HOSTS}
    if server[1] == 80:   # den Standardport lassen Browser weg
        erlaubt |= set(_HOSTS)
    return host in erlaubt


def _darf_schreiben(request: Request) -> bool:
    """`X-Genut: 1` (löst bei fremden Seiten eine CORS-Vorabfrage aus, die der Server nicht erlaubt), eigener `Host`,
    und ein gesendeter `Origin` nennt denselben Wert."""
    origin = request.headers.get("origin")
    return (request.headers.get(KOPFZEILE) == "1" and _eigener_host(request)
            and (origin is None or origin.lower() == f"http://{request.headers['host'].lower()}"))


def schreibschutz(request: Request) -> None:
    if not _darf_schreiben(request):
        raise HTTPException(403, ABGELEHNT)


RAHMEN_UND_BILDER = "frame-ancestors 'self'; img-src 'self' data: blob:"
ABGESCHOTTET = "sandbox allow-scripts allow-downloads allow-modals allow-popups"   # Lernseite: eigener, leerer Ursprung
_KOPF = ((b"content-security-policy", RAHMEN_UND_BILDER.encode()), (b"x-frame-options", b"SAMEORIGIN"))


def _mit_kopfzeilen(send):
    async def senden(nachricht):
        if nachricht["type"] == "http.response.start":
            kopf = list(nachricht.get("headers", []))
            da = {n.lower() for n, _ in kopf}
            nachricht = {**nachricht, "headers": kopf + [k for k in _KOPF if k[0] not in da]}
        await send(nachricht)
    return senden


def _cookie(request: Request, z: zugang.Zugang) -> str:
    return (f"{zugang.cookie_name(request.scope['server'][1])}={z.ausweis}; Path=/; Max-Age={zugang.COOKIE_S}; HttpOnly; "
            "SameSite=Strict")


_SEITE = """<!doctype html>
<html lang="{sprache}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>genUt</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; font: 1.05rem/1.6 system-ui, sans-serif; background: #faf7f2; color: #2b2622; }}
main {{ max-width: 34rem; padding: 2rem 1.5rem; }}
h1 {{ font: 600 1.7rem/1.25 Georgia, serif; margin: 0 0 1rem; }}
p {{ margin: 0 0 1rem; }}
.klein {{ font-size: .92rem; opacity: .8; }}
@media (prefers-color-scheme: dark) {{ body {{ background: #1f1b18; color: #ece5dc; }} }}
</style></head>
<body><main>{inhalt}</main></body></html>"""


def _erklaerung(request: Request) -> HTMLResponse:
    """Für alle, die die Adresse eintippen oder ein Lesezeichen haben. Lädt nichts nach, denn auch das wäre gesperrt."""
    code = "en" if sprache.vom_browser(request.headers.get("accept-language")) == "en" else "de"
    with sprache.mit_sprache(code):
        absaetze = (t("Diese Adresse geht nur in dem Fenster, das genUt selbst öffnet. So kommt kein anderes Konto auf diesem Computer an "
                      "deine Projekte."),
                    t("Starte genUt über das Symbol am Desktop, im Startmenü oder in den Programmen. Läuft es schon, öffnet sich nur "
                      "ein weiteres Fenster."))
        ohne = html.escape(t("Kein Symbol? Öffne im genUt-Ordner die Datei {windows} (Windows), {mac} (Mac) oder {linux} (Linux). Das geht auch, "
                             "wenn genUt schon läuft.", windows="start.bat", mac="start.command", linux="start.sh"))
        ohne = re.sub(r"start\.\w+", r"<code>\g<0></code>", ohne)
        inhalt = (f"<h1>{html.escape(t('Bitte öffne genUt über das Symbol'))}</h1>" + "".join(f"<p>{html.escape(a)}</p>" for a in absaetze)
                  + f"<p>{ohne}</p>"
                  + f'<p class="klein">{html.escape(t("Startest du genUt im Terminal, steht dort ein Link, der einmal gilt."))}</p>')
    return HTMLResponse(_SEITE.format(sprache=code, inhalt=inhalt), status_code=403, headers={"Cache-Control": "no-store"})


class NurEigeneOberflaeche:
    """Türsteher vor allen Routen: Lesen nur unter der eigenen Adresse, Schreiben nur aus der eigenen Oberfläche, beides nur
    mit dem Cookie dieses Starts.

    Jede Antwort verbietet außerdem fremden Seiten, genUt einzurahmen (dort klickte man sonst unbemerkt in der echten
    Oberfläche), und Bilder aus dem Internet.

    Reines ASGI statt `BaseHTTPMiddleware`, damit die Ereignisströme der Vorgänge ungepuffert bleiben."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            request, senden = Request(scope), _mit_kopfzeilen(send)
            if antwort := await self._abweisen(request):
                await antwort(scope, receive, senden)
                return
            await self.app(scope, receive, senden)
            return
        if scope["type"] == "lifespan":   # WebSockets hat genUt keine
            await self.app(scope, receive, send)

    async def _abweisen(self, request: Request):
        if not (_eigener_host(request) if request.method in _LESEND else _darf_schreiben(request)):
            return JSONResponse({"detail": t(ABGELEHNT)}, status_code=403)
        z, pfad = zugang.aktueller(), request.url.path
        if z.ausweis_gilt(request.cookies.get(zugang.cookie_name(request.scope["server"][1]))):
            return None
        if pfad == _OFFEN and request.method == "GET":
            return None
        code = request.query_params.get(zugang.PARAMETER) if pfad == "/" and request.method == "GET" else None
        if code and await run_in_threadpool(z.einloesen, code, request.scope.get("client"), request.scope["server"]):
            # Eine kleine Seite statt einer Umleitung: Der nächste Aufruf kommt dann von genUt selbst, und jeder Browser schickt
            # das Cookie mit
            return HTMLResponse('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/"><title>genUt</title>'
                                '<a href="/">genUt</a>', headers={"Set-Cookie": _cookie(request, z), "Cache-Control": "no-store"})
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return _erklaerung(request)
        return JSONResponse({"detail": t(OHNE_ZUGANG)}, status_code=403)


def cookie_erneuern(request: Request, antwort) -> None:
    """Beim Öffnen der Oberfläche: Wer genUt lange offen hat, fliegt nicht nach 30 Tagen hinaus."""
    antwort.headers["Set-Cookie"] = _cookie(request, zugang.aktueller())
