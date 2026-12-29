"""Routen /api/lernraum/… für die Seite der Lehrperson, nur lokal (specs/016-lernraum/contracts/lokal.md).

Fehler gehen als Kennung in `detail` hinaus, die Texte stehen in `ui/funktionen/lernraum_texte.js` (FR-027).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ... import einstellungen, hinweise
from ...hochladen import datei_lesen
from ...projekt import Projekt
from ...schutz import schreibschutz
from .. import dienst
from . import auswertungen, eigen, fragen, freigaben, verbinden
from .betrieb import BETRIEB, NichtMoeglich
from .zustand import Abgelehnt, frage_dict
from ...sprache import roh, tx

router = APIRouter(prefix="/api/lernraum")
_SCHUTZ = [Depends(schreibschutz)]
_STATUS = {"zu_gross": 413, "leer": 422, "endung": 422, "keine_fragen": 422, "zu_viele_fragen": 422, "text": 422,
           "link": 422, "nicht_cloudflare": 422, "adresse_form": 422, "schluessel_form": 422, "port_form": 422, "speichern": 500,
           "nicht_erreichbar": 502, "kein_lernraum": 502, "laden_fehler": 502, "freigabe_weg": 404}

HINWEIS = hinweise.Hinweis(
    "lernraum", 1, "2026-12", tx("Bevor du Unterricht startest"),
    (
        (tx("So kommen die Schüler herein"),
         tx("Während des Unterrichts ist auf deinem Laptop ein Lernraum aus dem Internet erreichbar, aber nur mit dem Link. "
            "Deine Projekte, Einstellungen und Schlüssel bleiben zu. Die Verbindung läuft über einen Tunnel der Firma "
            "Cloudflare. Technisch kann Cloudflare dabei alles mitlesen: Namen, Nachrichten und was du freigibst.")),
        (tx("Keine Garantie"),
         tx("Der Tunnel ist kostenlos und laut Cloudflare nur für Tests gedacht. Er kann ausfallen oder in deinem Netz gesperrt "
            "sein. Dann hilft das gemeinsame WLAN oder ein Handy-Hotspot.")),
        (tx("Das Tunnel-Programm"),
         tx("Beim ersten Mal lädt genUt das Programm cloudflared (rund 20 bis 60 MB) von der offiziellen Seite auf GitHub und "
            "vergleicht die Prüfsumme. Es läuft nur während des Unterrichts.")),
        (tx("Was du freigibst"),
         tx("Du bist dafür verantwortlich, was du teilst: Urheberrecht, Namen und private Daten. Namen und Chat der Schüler "
            "stehen nur im Arbeitsspeicher und sind nach dem Unterricht weg. Kläre in der Schule, ob du den Lernraum dort "
            "verwenden darfst. Stand Dezember 2026, kein Rechtsrat.")),
    ),
    (tx("Bedingungen von Cloudflare"), "https://www.cloudflare.com/website-terms/"),
)

HINWEIS_EIGEN = hinweise.Hinweis(
    "lernraum_eigen", 1, "2026-12", tx("Bevor du eine eigene Adresse einträgst"),
    (
        (tx("Beta, noch nicht mit einer echten Domain getestet"),
         tx("Bisher hat das niemand mit einer echten Domain ausprobiert. Teste es in Ruhe, bevor du es in einer Stunde brauchst. "
            "Klappt es nicht, kannst du immer ohne eigene Adresse starten.")),
        (tx("Dein Vertrag mit Cloudflare"),
         tx("Konto, Domain und Tunnel gehören dir. Es gelten die Bedingungen und Preise von Cloudflare und von der Firma, bei der "
            "du die Domain kaufst. genUt ist daran nicht beteiligt.")),
        (tx("Wer mitlesen kann"),
         tx("Auch über deine eigene Adresse kann Cloudflare technisch alles mitlesen: Namen, Nachrichten und was du freigibst. "
            "Du bist dafür verantwortlich, deine Klasse zu informieren. Eine Vorlage steht auf der genUt-Website im Tutorial. "
            "Stand Dezember 2026, kein Rechtsrat.")),
        (tx("Der Schlüssel"),
         tx("Er steht nur in der Datei .env auf diesem Rechner. Wer ihn hat, kann unter deiner Adresse eigene Inhalte zeigen: Gib ihn "
            "nicht weiter. Ist er in falsche Hände geraten, tausche ihn bei Cloudflare aus.")),
    ),
    (tx("Bedingungen von Cloudflare"), "https://www.cloudflare.com/website-terms/"),
)


def _hinweis_pruefen(hinweis: hinweise.Hinweis = HINWEIS) -> None:
    if not hinweise.bestaetigt(hinweis.kennung):
        raise hinweise.HinweisFehlt(hinweis.kennung)


def _ablehnen(e: Abgelehnt | NichtMoeglich | eigen.Ungueltig):
    return HTTPException(_STATUS.get(e.grund, 409), e.grund)


def _raum():
    try:
        return BETRIEB.offener_raum()
    except NichtMoeglich as e:
        raise _ablehnen(e) from None


@lru_cache(maxsize=4)
def _qr(link: str) -> str:
    """QR-Code als SVG-Bildadresse. Entsteht hier, der Link geht an keinen fremden Dienst (R11)."""
    return segno.make(link, error="m", micro=False).svg_data_uri(scale=10, border=3, dark="#000", light="#fff")


@router.get("/rolle")
def rolle():
    """Bestimmt nur den Knopf auf der Startseite (R12)."""
    return {"rolle": einstellungen.werte()["app.rolle"]}


@router.get("/stand")
def stand(seit: int = 0):
    d = BETRIEB.stand(seit)
    if (raum := d.get("raum")) is not None:
        raum["qr"] = _qr(raum["link"]) if raum["link"] else None
    return d


@router.post("/programm", status_code=202, dependencies=_SCHUTZ)
def programm_laden():
    _hinweis_pruefen()
    BETRIEB.programm_laden()
    return {"ok": True}


class Start(BaseModel):
    weg: Literal["tunnel", "wlan", "eigen"] = "tunnel"


@router.post("/starten", status_code=202, dependencies=_SCHUTZ)
def starten(s: Start):
    _hinweis_pruefen()
    try:
        BETRIEB.starten(s.weg)
    except NichtMoeglich as e:
        raise _ablehnen(e) from None
    return {"ok": True}


@router.post("/beenden", dependencies=_SCHUTZ)
def beenden():
    BETRIEB.beenden()
    return {"ok": True}


# ---------------------------------------------------------------- Eigene Adresse (019)

@router.get("/eigen")
def eigen_stand():
    return BETRIEB.eigen_stand()


@router.put("/eigen", dependencies=_SCHUTZ)
async def eigen_speichern(request: Request):
    """Der Body wird selbst gelesen: Eine 422-Antwort von FastAPI schickte die Eingabe samt Schlüssel zurück."""
    try:
        d = await request.json()
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise HTTPException(422, "adresse_form")
    _hinweis_pruefen(HINWEIS_EIGEN)
    try:
        await run_in_threadpool(BETRIEB.eigen_aendern, lambda: eigen.speichern(d.get("adresse"), d.get("port"), d.get("schluessel")))
    except (eigen.Ungueltig, NichtMoeglich) as e:
        raise _ablehnen(e) from None
    return BETRIEB.eigen_stand()


@router.delete("/eigen", dependencies=_SCHUTZ)
def eigen_entfernen():
    try:
        BETRIEB.eigen_aendern(eigen.entfernen)
    except (eigen.Ungueltig, NichtMoeglich) as e:
        raise _ablehnen(e) from None
    return BETRIEB.eigen_stand()


@router.post("/eigen/testen", status_code=202, dependencies=_SCHUTZ)
def eigen_testen():
    _hinweis_pruefen()
    try:
        BETRIEB.eigen_testen()
    except NichtMoeglich as e:
        raise _ablehnen(e) from None
    return {"ok": True}


class Schalter(BaseModel):
    an: bool


@router.post("/absperren", dependencies=_SCHUTZ)
def absperren(s: Schalter):
    _raum().absperren(s.an)
    return {"ok": True}


@router.post("/teilnehmer/{tid}/entfernen", dependencies=_SCHUTZ)
def entfernen(tid: str):
    if not _raum().entfernen(tid):
        raise HTTPException(404, "person_fehlt")
    return {"ok": True}


@router.post("/teilnehmer/{tid}/stumm", dependencies=_SCHUTZ)
def stumm(tid: str, s: Schalter):
    if not _raum().stumm_schalten(tid, s.an):
        raise HTTPException(404, "person_fehlt")
    return {"ok": True}


# ---------------------------------------------------------------- Chat

class Text(BaseModel):
    text: str


@router.post("/chat", dependencies=_SCHUTZ)
def chat_schreiben(n: Text):
    try:
        _raum().schreiben(None, n.text)
    except Abgelehnt as e:
        raise _ablehnen(e) from None
    return {"ok": True}


@router.post("/chat/pause", dependencies=_SCHUTZ)
def chat_pause(s: Schalter):
    _raum().chat_pausieren(s.an)
    return {"ok": True}


@router.delete("/chat/{nid}", dependencies=_SCHUTZ)
def chat_loeschen(nid: str):
    if not _raum().nachricht_loeschen(nid):
        raise HTTPException(404, "nachricht_fehlt")
    return {"ok": True}


# ---------------------------------------------------------------- Freigaben

class ProjektFreigabe(BaseModel):
    slug: str


@router.post("/freigaben/projekt", dependencies=_SCHUTZ)
def projekt_freigeben(f: ProjektFreigabe):
    try:
        return {"id": freigaben.projekt(_raum(), f.slug).id}
    except FileNotFoundError:
        raise HTTPException(404, "projekt_fehlt") from None
    except Abgelehnt as e:
        raise _ablehnen(e) from None


# Bewusst ohne UploadFile-Parameter und ohne Depends, siehe genut/hochladen.py
@router.post("/freigaben/datei")
async def datei_freigeben(request: Request):
    schreibschutz(request)
    raum = _raum()
    if raum.dateien_voll():
        raise HTTPException(409, "dateien_voll")
    daten, name = await datei_lesen(request, freigaben.MAX_DATEI, "zu_gross", "keine_datei")
    try:
        return {"id": (await run_in_threadpool(freigaben.datei, raum, name, daten)).id}
    except Abgelehnt as e:
        raise _ablehnen(e) from None


@router.delete("/freigaben/{fid}", dependencies=_SCHUTZ)
def zuruecknehmen(fid: str):
    if not freigaben.zuruecknehmen(_raum(), fid):
        raise HTTPException(404, "freigabe_fehlt")
    return {"ok": True}


# ---------------------------------------------------------------- Live-Fragen

def _projekt(slug: str) -> Projekt:
    try:
        return Projekt.laden(slug)
    except FileNotFoundError:
        raise HTTPException(404, "projekt_fehlt") from None


@router.get("/fragen/{slug}")
def fragen_liste(slug: str):
    """Alle brauchbaren Quizfragen eines Projekts, fertig gerendert zum Auswählen."""
    p = _projekt(slug)
    doc, raum = p.inhalt(), BETRIEB.raum
    ids = [q.id for q in fragen.brauchbare(doc)]
    liste, zeichen = fragen.rendern(doc, ids, None) if ids else ([], "")
    return {"titel": p.meta().name, "zeichen": zeichen, "fragen": [{**frage_dict(f), "thema_id": f.thema_id} for f in liste],
            "freigegeben": raum is not None and any(f.slug == slug for f in list(raum.freigaben.values()))}


class PaketWahl(BaseModel):
    slug: str
    fragen: list[str] = Field(max_length=500)


@router.post("/pakete", dependencies=_SCHUTZ)
def paket_stellen(w: PaketWahl):
    raum, p = _raum(), _projekt(w.slug)
    try:
        if raum.paket_offen():
            raise Abgelehnt("paket_offen")
        return {"id": raum.paket_stellen(p.slug, p.meta().name, *fragen.rendern(p.inhalt(), w.fragen)).id}
    except Abgelehnt as e:
        raise _ablehnen(e) from None


@router.post("/pakete/{pid}/schliessen", dependencies=_SCHUTZ)
def paket_schliessen(pid: str):
    if not _raum().paket_schliessen(pid):
        raise HTTPException(404, "paket_fehlt")
    return {"ok": True}


def _laufende() -> str | None:
    """Dateiname der Auswertung des laufenden Unterrichts, auf den heutigen Stand gebracht."""
    if (ablage := BETRIEB.ablage) is None:
        return None
    ablage.jetzt()
    return ablage.pfad.name


def _auswertung(name: str) -> auswertungen.Auswertung:
    _laufende()
    a = auswertungen.lesen(name)
    if a is None:
        raise HTTPException(404, "auswertung_fehlt")
    return a


def _inhalt(slug: str):
    """Projekt und Inhalt zu einer gespeicherten Auswertung, oder `None`: Das Projekt kann inzwischen weg sein."""
    try:
        p = Projekt.laden(slug)
        return p, p.inhalt()
    except (OSError, ValueError):
        return None


@router.get("/auswertungen")
def auswertungen_liste():
    laufend = _laufende()
    return {"auswertungen": [{**a, "laeuft": a["datei"] == laufend} for a in auswertungen.liste()]}


@router.get("/auswertungen/{name}")
def auswertung(name: str):
    """Summen, nach Anteil falsch geordnet, dazu die Texte aus dem Projekt, soweit es die Fragen noch gibt."""
    a, pakete = _auswertung(name), []
    for p in a.pakete:
        texte, zeichen = {}, ""
        if (gefunden := _inhalt(p.projekt)) is not None:
            try:
                liste, zeichen = fragen.rendern(gefunden[1], [f.id for f in p.fragen], None)
            except Abgelehnt:
                liste = []
            anzahl = {f.id: (len(f.antworten), f.richtig) for f in p.fragen}
            # Wurde die Frage seither geändert, passen die Zahlen nicht mehr zu ihren Antworten
            texte = {f.id: frage_dict(f) for f in liste if (f.anzahl, f.richtig) == anzahl[f.id]}
        pakete.append({"projekt": p.projekt if gefunden else None, "titel": p.titel, "zeichen": zeichen, "texte": texte,
                       **fragen.auswerten([(f.id, f.antworten, f.richtig) for f in p.fragen])})
    return {"datei": name, "datum": a.beendet.isoformat(), "laeuft": BETRIEB.ablage is not None and BETRIEB.ablage.pfad.name == name,
            "pakete": pakete}


@router.delete("/auswertungen/{name}", dependencies=_SCHUTZ)
def auswertung_loeschen(name: str):
    if BETRIEB.ablage is not None and BETRIEB.ablage.pfad.name == name:
        raise HTTPException(409, "auswertung_laeuft")   # die nächste Antwort legte sie wieder an
    if not auswertungen.loeschen(name):
        raise HTTPException(404, "auswertung_fehlt")
    return {"ok": True}


@router.get("/auswertungen/{name}/hinweis")
def hinweis(name: str, frage: str, paket: int = 0):
    """Auftrag für „Neue Erklärung und Übungen“: Die Oberfläche startet damit das vorhandene Ergänzen (FR-021)."""
    a = _auswertung(name)
    if not 0 <= paket < len(a.pakete):
        raise HTTPException(404, "auswertung_fehlt")
    p = a.pakete[paket]
    zeile = next((f for f in fragen.auswerten([(f.id, f.antworten, f.richtig) for f in p.fragen])["fragen"] if f["id"] == frage), None)
    gefunden = _inhalt(p.projekt)
    if gefunden is None:
        raise HTTPException(404, "projekt_fehlt")
    projekt, doc = gefunden
    q = next((q for q in fragen.brauchbare(doc) if q.id == frage), None)
    if q is None or zeile is None:
        raise HTTPException(404, "frage_fehlt")
    if not any(f.status in ("verarbeitet", "kontrolliert") for f in projekt.meta().fotos):
        raise HTTPException(409, "keine_fotos")   # wie in Pipeline.ergaenzen, z. B. ein importiertes Projekt
    falsche = zeile["haeufigste_falsche"]
    if falsche is not None and falsche >= (len(q.optionen) if q.art == "mc" else 2):
        falsche = None
    thema = next((t.titel for t in doc.themen if t.id == q.thema_id), "")
    return {"slug": projekt.slug, "thema": thema, "hinweis": fragen.hinweis_text(thema, q, falsche)}


# ---------------------------------------------------------------- Verbinden (R10)

class Link(BaseModel):
    link: str


class Uebernahme(Link):
    id: str
    abruf: str


@router.post("/verbinden/pruefen", dependencies=_SCHUTZ)
def verbinden_pruefen(w: Link):
    try:
        return {"adresse": verbinden.pruefen(w.link)}
    except Abgelehnt as e:
        raise _ablehnen(e) from None


@router.post("/verbinden/uebernehmen", dependencies=_SCHUTZ)
def verbinden_uebernehmen(w: Uebernahme):
    """Freigegebene Lernseite als eigenes Projekt, mit denselben Prüfungen wie beim Import einer Datei."""
    if (einlesen := dienst("austausch.import")) is None:
        raise HTTPException(409, "austausch_fehlt")
    try:
        return einlesen(verbinden.laden(w.link, w.id, w.abruf), "Lernraum.html")
    except Abgelehnt as e:
        raise _ablehnen(e) from None
    except ValueError as e:          # Meldung der Prüfung, schon für Menschen
        raise HTTPException(422, roh(e)) from None
    except RuntimeError as e:
        raise HTTPException(500, roh(e)) from None
