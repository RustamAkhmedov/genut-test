"""Routen /api/deinstallation… (Feature 011, specs/011-deinstallation/contracts/api.md).

- `GET  /api/deinstallation`            → Zustand (`pruefen.zustand()` plus `laeuft`, die ID eines laufenden Vorgangs)
- `POST /api/deinstallation/sicherung`  `{"ziel": "<ordner>" | null}` → `{"job": "<id>"}`: Zip der Projekte als Vorgang
  ohne Projekt (`slug = None`); der Verlauf kommt über `/api/jobs/{id}/events`, das Ergebnis im `fertig`-Ereignis
  (`zip`, `groesse`, `projekte`)
- `POST /api/deinstallation/starten`    `{"projekte": "behalten"|"loeschen", "sicherung": "<job>"|null,
  "ohne_sicherung": bool}` → startet das Skript losgelöst und beendet den Server (research R5)

Der Zip-Pfad für das Skript kommt **nur** aus dem fertigen Sicherungs-Vorgang dieses Servers, nie aus der Anfrage
(Constitution VI). Schreibende Routen haben `schreibschutz`. Es wird nie etwas gestartet, solange ein Vorgang läuft.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from ... import vorgang
from ...fehlertexte import VorgangFehler
from ...modelle.lauf import Abgebrochen
from ...schutz import schreibschutz
from . import pruefen, sicherung, starten
from ... import sprache
from ...sprache import tx

router = APIRouter(prefix="/api/deinstallation")
_SCHUTZ = [Depends(schreibschutz)]
BEENDEN_NACH_S = 1.0

_GRUENDE = {
    "git": tx("Dieser genUt-Ordner ist ein Git-Arbeitsordner. Lösche ihn selbst, wenn du genUt nicht mehr brauchst "
              "(sichere vorher deine Projekte)."),
    "schule": tx("Die Schul-Version läuft als Docker-Image und wird nicht hier entfernt."),
    "kein_skript": tx("Das Deinstallationsskript fehlt im genUt-Ordner. Lade eine neue Kopie von genUt herunter und "
                      "starte das Skript daraus."),
    "projektordner_ungueltig": tx("Der Projektordner ist als Ziel einer Deinstallation nicht erlaubt (zum Beispiel dein "
                                  "Benutzerordner oder ein Ordner, der genUt enthält)."),
}


def _text(satz: str) -> str:
    """Satz aus `sicherung.py` (läuft auch ohne genut) übersetzbar machen."""
    return sprache.Text(satz.vorlage, satz.werte) if isinstance(satz, sicherung.Satz) else satz


_VORGANG_LAEUFT = tx("Es läuft gerade ein Vorgang. Warte, bis er fertig ist, oder brich ihn ab.")


def _jobs():
    """`JOBS` des Servers erst bei Gebrauch holen (der Server hängt dieses Modul beim Import ein)."""
    from ... import server

    return server.JOBS


async def _body(request: Request) -> dict:
    try:
        daten = await request.json()
    except ValueError:
        daten = None
    return daten if isinstance(daten, dict) else {}


def _moeglich(z: dict) -> None:
    if not z["moeglich"]:
        raise HTTPException(409, _GRUENDE.get(z["grund"], tx("Das Entfernen ist hier nicht möglich.")))


def _zielordner(roh, z: dict) -> Path:
    """Zip-Ziel prüfen: vorhandener, beschreibbarer Ordner außerhalb von genUt und den Projekten (ein Zip dort würde
    mit gelöscht bzw. beim nächsten Sichern mit eingepackt)."""
    if roh is None:
        ziel = Path(sicherung.schreibtisch())
    elif isinstance(roh, str) and roh.strip():
        ziel = Path(roh.strip()).expanduser()
        if not ziel.is_absolute():
            raise HTTPException(400, tx("Gib den vollständigen Pfad eines Ordners an."))
    else:
        raise HTTPException(400, tx("Gib einen Ordner für das Zip an."))
    if not ziel.is_dir():
        raise HTTPException(400, tx("Diesen Ordner gibt es nicht."))
    if not os.access(str(ziel), os.W_OK):
        raise HTTPException(400, tx("genUt darf in diesem Ordner nichts anlegen. Wähle einen anderen."))
    if pruefen._unter(ziel, z["wurzel"]) or pruefen._unter(ziel, z["projekte"]["pfad"]):
        raise HTTPException(400, tx("Wähle einen Ordner außerhalb von genUt und deinen Projekten, zum Beispiel deinen "
                                    "Schreibtisch oder einen USB-Stick."))
    return ziel


def _sicherungsarbeit(quelle: Path, ziel: Path, anzahl: int):
    """Funktion für `JOBS.starten(None, "sicherung", …)`: Plan, Schritte und Fortschritt des Zips."""
    namen = {"zaehlen": 0, "packen": 1, "pruefen": 2}

    def arbeit(job):
        job.emit("plan", schritte=vorgang.PLAENE["sicherung"](0))
        stand = {"nr": None}

        def schritt(name: str) -> None:
            if stand["nr"] is not None:
                job.emit("schritt", nr=stand["nr"], zustand="fertig")
            stand["nr"] = namen[name]
            job.emit("schritt", nr=stand["nr"], zustand="laeuft")

        def melden(n: int, m: int, name: str) -> None:
            job.emit("detail", nr=1, text=tx("Projekt {nr} von {gesamt}: {name}", nr=n, gesamt=m, name=name), art="info")

        def hinweis(text: str) -> None:
            job.emit("detail", nr=stand["nr"] or 0, text=_text(text), art="info")

        try:
            pfad = sicherung.sichern(quelle, ziel, melden=melden, abbruch=job.lauf.abbruch.is_set, hinweis=hinweis,
                                     schritt=schritt)
        except sicherung.SicherungsFehler as e:
            if e.art == "abgebrochen":
                job.lauf.pruefen()                       # Abbruchwunsch → `Abgebrochen`; sonst als Fehler weiter
            titel, tipp = sicherung.FEHLER[e.art]
            raise VorgangFehler(e.art, _text(titel), _text(tipp), _text(e.text)) from None
        job.emit("schritt", nr=2, zustand="fertig")
        return {"zip": str(pfad), "groesse": pfad.stat().st_size, "projekte": anzahl}

    return arbeit


@router.get("")
def zustand_lesen():
    z = pruefen.zustand()
    z["laeuft"] = _jobs().irgendeiner_laeuft()
    return z


@router.post("/sicherung", dependencies=_SCHUTZ)
async def sicherung_starten(request: Request):
    daten = await _body(request)
    z = pruefen.zustand()
    _moeglich(z)
    if z["projekte"]["anzahl"] == 0:
        raise HTTPException(404, tx("Es gibt keine Projekte, die gesichert werden könnten."))
    ziel = _zielordner(daten.get("ziel"), z)
    jobs = _jobs()
    if jobs.irgendeiner_laeuft():
        raise HTTPException(409, _VORGANG_LAEUFT)
    job = jobs.starten(None, "sicherung", _sicherungsarbeit(Path(z["projekte"]["pfad"]), ziel, z["projekte"]["anzahl"]))
    return {"job": job.id}


def _fertige_sicherung(jobs, kennung: str) -> str:
    """Zip-Pfad einer fertigen Sicherung dieses Servers; alles andere → 400."""
    job = jobs.jobs.get(kennung)
    if job is None or job.art != "sicherung" or job.zustand != "fertig":
        raise HTTPException(400, tx("Diese Sicherung gibt es nicht oder sie ist nicht fertig."))
    ergebnis = next((e.get("ergebnis") for e in reversed(job.events) if e["typ"] == "fertig"), None)
    zip_pfad = ergebnis.get("zip") if isinstance(ergebnis, dict) else None
    if not isinstance(zip_pfad, str) or not Path(zip_pfad).is_file():
        raise HTTPException(400, tx("Das Zip gibt es nicht mehr. Sichere die Projekte noch einmal."))
    return zip_pfad


@router.post("/starten", dependencies=_SCHUTZ)
async def deinstallation_starten(request: Request):
    daten = await _body(request)
    projekte, kennung = daten.get("projekte"), daten.get("sicherung")
    if projekte not in ("behalten", "loeschen") or not (kennung is None or isinstance(kennung, str)):
        raise HTTPException(400, tx("Ungültige Angaben: „projekte“ ist „behalten“ oder „loeschen“."))
    z = pruefen.zustand()
    _moeglich(z)
    jobs = _jobs()
    if jobs.irgendeiner_laeuft():
        raise HTTPException(409, _VORGANG_LAEUFT)
    zip_pfad = _fertige_sicherung(jobs, kennung) if kennung else None
    if projekte == "loeschen" and zip_pfad is None and z["projekte"]["anzahl"] > 0 \
            and daten.get("ohne_sicherung") is not True:
        raise HTTPException(400, tx("Ohne Sicherung sind die Projekte danach weg. Sichere sie zuerst oder bestätige, "
                                    "dass du keine Sicherung willst."))
    bericht = starten.bericht_pfad()
    try:
        starten.starten(projekte, zip_pfad, str(bericht))
    except starten.StartFehler as e:
        return JSONResponse(status_code=500, content={"detail": sprache.von(e), "von_hand": z["von_hand"]})
    starten.beenden_spaeter(BEENDEN_NACH_S)
    return {"bericht": str(bericht), "beendet_in_ms": int(BEENDEN_NACH_S * 1000)}
