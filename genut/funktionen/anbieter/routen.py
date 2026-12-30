"""HTTP-Routen /api/anbieter/… (specs/009-weitere-anbieter-api/contracts/api.md). Der Schalter `[funktionen] anbieter`
wird von der gemeinsamen Abhängigkeit aus `genut.funktionen` je Anfrage geprüft (aus → 404).

Alle schreibenden Routen verlangen `schreibschutz`. Bodies werden selbst gelesen: eine 422-Antwort von FastAPI würde die
Eingabe (den Schlüssel) zurückschicken. Keine Antwort enthält je einen Schlüssel, höchstens die Maske.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from ... import env_datei, funktionen
from ...modelle import anbieter_vorlagen, cli_profile, cli_vorlagen
from ...schutz import schreibschutz
from . import cli_erkennung, modellliste, speichern, verbindungstest
from .fehler import Fehler
from ...sprache import tx, uebersetzt

router = APIRouter(prefix="/api/anbieter")
_SCHUTZ = [Depends(schreibschutz)]


async def _body(request: Request) -> dict:
    try:
        daten = await request.json()
    except ValueError:
        daten = None
    return daten if isinstance(daten, dict) else {}


def _nicht_benutzt(ki: str, was: str) -> None:
    """409, solange ein Vorgang mit dieser KI läuft (Feature 010, research R11)."""
    if funktionen.ki_in_benutzung(ki):
        raise HTTPException(409, tx("{was} wird gerade benutzt. Warte, bis der Vorgang fertig ist, oder brich ihn ab.",
                                    was=was))


def _http(e: Fehler) -> HTTPException:
    return HTTPException(e.status, e.meldung)


def _angaben(body: dict) -> tuple[anbieter_vorlagen.Vorlage, str, str | None]:
    """Vorlage, Adresse und Schlüssel aus dem Body prüfen. Ohne neuen Schlüssel gilt der gespeicherte des API-Profils
    `ziel`, aber nur für dessen Adresse (Modell wechseln ohne Neueingabe)."""
    kennung = body.get("vorlage")
    if not isinstance(kennung, str) or kennung not in anbieter_vorlagen.VORLAGEN:
        raise Fehler(400, tx("Bitte wähle einen Anbieter"))
    vorlage = anbieter_vorlagen.VORLAGEN[kennung]
    url = speichern.url_pruefen(body.get("url")) if vorlage.url is None else vorlage.url
    schluessel = body.get("schluessel")
    if schluessel is not None and not isinstance(schluessel, str):
        raise Fehler(400, tx("Schlüssel hat eine unzulässige Form"))
    schluessel = (schluessel or "").strip() or None
    if schluessel is None:
        ziel = body.get("ziel")
        if isinstance(ziel, str) and ziel:
            schluessel = verbindungstest.gespeicherter_schluessel(ziel, vorlage.kennung, url)
        if schluessel is None and vorlage.schluessel == "pflicht":
            raise Fehler(400, tx("Bitte gib einen Schlüssel ein"))
    elif not env_datei.gueltig(schluessel):
        raise Fehler(400, tx("Schlüssel hat eine unzulässige Form"))
    return vorlage, url, schluessel


def _unbestaetigt(body: dict, url: str) -> bool:
    """Unverschlüsselt ins Internet, und die Person hat dem noch nicht zugestimmt? Dann geht nichts hinaus."""
    return modellliste.warnung_unverschluesselt(url) and body.get("unverschluesselt") is not True


@router.get("/vorlagen")
def vorlagen():
    return {"vorlagen": speichern.vorlagen_liste()}


@router.get("/programme")
def programme(neu: bool = False):
    """Abo-Programme (Codex, Grok Build, Vibe): installiert, Version, Anmeldung. Lokal, ohne Pfade; 30 s gespeichert."""
    return {"programme": cli_erkennung.programme(neu=neu)}


@router.post("/modelle", dependencies=_SCHUTZ)
async def modelle(request: Request):
    body = await _body(request)
    try:
        vorlage, url, schluessel = _angaben(body)
        if _unbestaetigt(body, url):
            return {"modelle": [], "frei_eingeben": True, "warnung": "unverschluesselt", "bestaetigen": True}
        ergebnis = await run_in_threadpool(modellliste.laden, vorlage, url, schluessel)
    except Fehler as e:
        raise _http(e) from None
    return {**ergebnis, "warnung": "unverschluesselt" if modellliste.warnung_unverschluesselt(url) else None}


@router.post("/test", dependencies=_SCHUTZ)
async def test_starten(request: Request):
    body = await _body(request)
    modell = body.get("modell")
    art = body.get("art", "api")
    if art not in ("api", "cli"):
        raise HTTPException(400, tx("Ungültige Angabe für „art“"))
    if art == "cli":
        return await _cli_test_starten(body)
    try:
        vorlage, url, schluessel = _angaben(body)
        if not isinstance(modell, str) or not modell.strip():
            raise Fehler(400, tx("Bitte wähle ein Modell"))
        if len(modell.strip()) > 200:
            raise Fehler(400, tx("Der Modellname ist zu lang"))
        if _unbestaetigt(body, url):
            raise Fehler(400, tx("Diese Adresse ist nicht verschlüsselt (http). Bestätige zuerst, dass du sie trotzdem verwenden willst"))
        ziel = body.get("ziel") if isinstance(body.get("ziel"), str) else None
        kennung = await run_in_threadpool(verbindungstest.starten, vorlage.kennung, url, modell.strip(), schluessel, ziel)
    except Fehler as e:
        raise _http(e) from None
    return JSONResponse({"test": kennung}, status_code=202)


async def _cli_test_starten(body: dict) -> JSONResponse:
    """Test für ein Abo-Programm: `{"art": "cli", "vorlage": "codex", "modell": "", "ziel": "codex-1"?}`."""
    vorlage, modell, ziel = body.get("vorlage"), body.get("modell", ""), body.get("ziel")
    try:
        if not isinstance(vorlage, str) or vorlage not in cli_vorlagen.VORLAGEN:
            raise Fehler(400, tx("Bitte wähle ein Programm"))
        modell = modell.strip() if isinstance(modell, str) else modell
        if not isinstance(modell, str) or not cli_profile.modell_gueltig(modell):
            raise Fehler(400, tx("Der Modellname ist ungültig (höchstens 200 Zeichen, ohne Leerzeichen)"))
        kennung = await run_in_threadpool(verbindungstest.starten_cli, vorlage, modell,
                                          ziel if isinstance(ziel, str) else None)
    except Fehler as e:
        raise _http(e) from None
    return JSONResponse({"test": kennung}, status_code=202)


@router.get("/test/{kennung}")
def test_zustand(kennung: str):
    z = verbindungstest.zustand(kennung)
    if z is None:
        raise HTTPException(404, tx("Test nicht gefunden"))
    return z


@router.post("/test/{kennung}/abbrechen", dependencies=_SCHUTZ)
def test_abbrechen(kennung: str):
    z = verbindungstest.abbrechen(kennung)
    if z is None:
        raise HTTPException(404, tx("Test nicht gefunden"))
    return z


@router.post("/profile", dependencies=_SCHUTZ)
async def profil_anlegen(request: Request):
    body = await _body(request)
    try:
        ergebnis = await run_in_threadpool(speichern.anlegen, body.get("test"), body.get("name"), body.get("fuer"),
                                           body.get("slug"))
    except Fehler as e:
        raise _http(e) from None
    return JSONResponse(uebersetzt(ergebnis), status_code=201)


# ---------------------------------------------------------------- Verwalten (Grundlage für 010)

@router.get("/profile")
def profile_liste():
    return {"api_profile": speichern.liste(), "cli_profile": speichern.cli_liste()}


@router.patch("/profile/{kennung}", dependencies=_SCHUTZ)
async def profil_aendern(kennung: str, request: Request):
    body = await _body(request)
    _nicht_benutzt(f"api:{kennung}", "Dieses API-Profil")
    try:
        if "name" in body and "test" in body:
            raise Fehler(400, tx("Bitte nur eine Änderung auf einmal"))
        if "name" in body:
            return await run_in_threadpool(speichern.umbenennen, kennung, body["name"])
        if "test" in body:
            return await run_in_threadpool(speichern.uebernehmen, kennung, body["test"])
        raise Fehler(400, tx("Es gibt nichts zu ändern"))
    except Fehler as e:
        raise _http(e) from None


@router.delete("/profile/{kennung}", dependencies=_SCHUTZ)
async def profil_loeschen(kennung: str):
    _nicht_benutzt(f"api:{kennung}", "Dieses API-Profil")
    try:
        return await run_in_threadpool(speichern.loeschen, kennung)
    except Fehler as e:
        raise _http(e) from None


# CLI-Profile haben eigene Pfade: eine von Hand doppelt vergebene Kennung trifft so nie das falsche Profil.

@router.patch("/cli-profile/{kennung}", dependencies=_SCHUTZ)
async def cli_profil_aendern(kennung: str, request: Request):
    body = await _body(request)
    _nicht_benutzt(f"cli:{kennung}", "Dieses Profil")
    try:
        if "name" in body and "test" in body:
            raise Fehler(400, tx("Bitte nur eine Änderung auf einmal"))
        if "name" in body:
            return await run_in_threadpool(speichern.cli_umbenennen, kennung, body["name"])
        if "test" in body:
            return await run_in_threadpool(speichern.cli_uebernehmen, kennung, body["test"])
        raise Fehler(400, tx("Es gibt nichts zu ändern"))
    except Fehler as e:
        raise _http(e) from None


@router.delete("/cli-profile/{kennung}", dependencies=_SCHUTZ)
async def cli_profil_loeschen(kennung: str):
    _nicht_benutzt(f"cli:{kennung}", "Dieses Profil")
    try:
        return await run_in_threadpool(speichern.cli_loeschen, kennung)
    except Fehler as e:
        raise _http(e) from None
