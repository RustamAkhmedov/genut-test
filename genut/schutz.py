"""Schutz vor fremden Webseiten: genUt antwortet nur seiner eigenen Oberfläche.

Der Server ist nur auf diesem Rechner erreichbar, aber jede im Browser offene Webseite kann Anfragen an 127.0.0.1
schicken. `NurEigeneOberflaeche` steht deshalb vor der ganzen App, neue Routen sind von selbst geschützt.
`schreibschutz` prüft dasselbe an einzelnen Routen (specs/005b-ein-genut/research.md R10) und bleibt als zweite Sperre,
auch für Apps ohne den Türsteher:
`@router.post("/…", dependencies=[Depends(schreibschutz)])`.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .sprache import t, tx

KOPFZEILE = "X-Genut"
ABGELEHNT = tx("Anfrage abgelehnt: Sie kommt nicht aus der genUt-Oberfläche")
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


class NurEigeneOberflaeche:
    """Türsteher vor allen Routen: Lesen nur unter der eigenen Adresse, Schreiben nur aus der eigenen Oberfläche.

    Reines ASGI statt `BaseHTTPMiddleware`, damit die Ereignisströme der Vorgänge ungepuffert bleiben."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            request = Request(scope)
            if not (_eigener_host(request) if scope["method"] in _LESEND else _darf_schreiben(request)):
                await JSONResponse({"detail": t(ABGELEHNT)}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
