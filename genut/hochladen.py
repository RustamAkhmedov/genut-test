"""Dateien aus einer Multipart-Anfrage lesen, ohne mehr anzunehmen als erlaubt (Feature 007, research R4).

Gemeinsamer Code der Fotos und der Module `austausch` und `lernraum`. Routen dafür bewusst ohne `UploadFile`-Parameter und ohne
`Depends`: FastAPI würde den Körper sonst schon vor Schutz und Größenprüfung ganz auf die Platte spoolen. Zuerst
`schreibschutz(request)` aufrufen, dann `datei_lesen`.
"""
from __future__ import annotations

import unicodedata

from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile

RAHMEN = 64 * 1024    # Zuschlag für den Multipart-Rahmen
STUECK = 1024 * 1024


class _ZuGross(Exception):
    pass


def _begrenzt(request: Request, hoechstens: int) -> Request:
    """Zählt die empfangenen Bytes mit: Ohne (oder mit falschem) `Content-Length` würde sonst beliebig viel
    auf die Platte gespoolt."""
    gelesen = 0

    async def receive():
        nonlocal gelesen
        nachricht = await request.receive()
        gelesen += len(nachricht.get("body", b""))
        if gelesen > hoechstens:
            raise _ZuGross
        return nachricht

    return Request(request.scope, receive)


async def datei_lesen(request: Request, max_datei: int, zu_gross: str, keine_datei: str) -> tuple[bytes, str]:
    """(Inhalt, roher Dateiname) aus dem Multipart-Feld `datei`; 413 mit `zu_gross`, 400 mit `keine_datei`."""
    laenge = request.headers.get("content-length", "")
    if laenge.isdecimal() and int(laenge) > max_datei + RAHMEN:
        raise HTTPException(413, zu_gross)
    try:
        form = await _begrenzt(request, max_datei + RAHMEN).form(max_files=1, max_fields=5)
    except _ZuGross:
        raise HTTPException(413, zu_gross) from None
    except Exception:  # kaputtes Multipart oder zu viele Teile
        raise HTTPException(400, keine_datei) from None
    try:
        datei = form.get("datei")
        if not isinstance(datei, UploadFile):
            raise HTTPException(400, keine_datei)
        roh = bytearray()
        while stueck := await datei.read(STUECK):
            roh += stueck
            if len(roh) > max_datei:
                raise HTTPException(413, zu_gross)
        return bytes(roh), datei.filename or ""
    finally:
        await form.close()


async def dateien_lesen(request: Request, feld: str, max_anzahl: int, max_gesamt: int, zu_gross: str,
                        keine_datei: str) -> list[tuple[str, bytes]]:
    """Alle Dateien des Felds `feld` als (roher Dateiname, Inhalt); 413 mit `zu_gross`, 400 mit `keine_datei`."""
    rahmen = RAHMEN + 1024 * max_anzahl
    laenge = request.headers.get("content-length", "")
    if laenge.isdecimal() and int(laenge) > max_gesamt + rahmen:
        raise HTTPException(413, zu_gross)
    try:
        form = await _begrenzt(request, max_gesamt + rahmen).form(max_files=max_anzahl, max_fields=5)
    except _ZuGross:
        raise HTTPException(413, zu_gross) from None
    except Exception as e:
        raise HTTPException(*(413, zu_gross) if "Too many files" in str(getattr(e, "detail", e)) else (400, keine_datei)) from None
    try:
        dateien = [d for d in form.getlist(feld) if isinstance(d, UploadFile)]
        if not dateien:
            raise HTTPException(400, keine_datei)
        return [(d.filename or "", await d.read()) for d in dateien]
    finally:
        await form.close()


def basisname(roh: str) -> str:
    """Dateiname ohne Pfad und Steuerzeichen, vielleicht leer. Nur zum Anzeigen und als Name beim Herunterladen."""
    name = (roh or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in name if not unicodedata.category(c).startswith("C")).strip()
