"""Lokaler FastAPI-Server: Web-UI + API."""
from __future__ import annotations

import base64
import asyncio
import hashlib
import html
import json
import re
import threading
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import beispiel
from . import faecher
from . import faecherwahl
from . import farbschemata
from . import fehlertexte
from . import formelsammlung
from . import funktionen
from . import einlesen
from . import einstellungen
from . import export
from . import gruppen
from . import hinweise
from . import markierung
from . import projektliste
from . import protokolle
from . import sprache
from . import svg_sicher
from . import textmenge
from . import themen as themen_umfang
from . import unterlagen
from . import vorgang
from .config import WURZEL, config_pfad, laden, projekte_ordner, wert_setzen
from .schutz import ABGESCHOTTET, RAHMEN_UND_BILDER, NurEigeneOberflaeche, cookie_erneuern, schreibschutz
from .modelle import api_profile, cli_profile
from .modelle.base import ModellFehler, waehlen
from .modelle.lauf import Abgebrochen, Lauf, mit_lauf
from .patch import finden, ids_vergeben, loeschen
from .hochladen import dateien_lesen
from .pipeline import Pipeline, fotos_hinzufuegen, seite_auffrischen
from .projekt import NAME_MAX, Projekt, atomar_schreiben, ordner_schuetzen
from .pruefer import elemente
from .render import renderer
from .render.renderer import diagramm_hash
from .schema import Dokument, Einstellungen, ProjektMeta
from .sprache import tx


@asynccontextmanager
async def _lebenslauf(_app: FastAPI):
    ordner_schuetzen()
    protokolle.beim_start()   # Projekt-Protokolle älter als 30 Tage löschen, im Hintergrund (Feature 013)
    yield
    await asyncio.to_thread(funktionen.beenden_alle)   # z. B. einen laufenden Lernraum schließen (Feature 016)


class SprachJSON(JSONResponse):
    """Antwort aller Routen: Jeder `Text` darin (`tx(…)`) geht in der Sprache der App hinaus (Feature 017)."""

    def render(self, content) -> bytes:
        return super().render(sprache.uebersetzt(content))


app = FastAPI(title="genUt", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_lebenslauf, default_response_class=SprachJSON)
app.add_middleware(NurEigeneOberflaeche)   # vor allen Routen, auch denen der Module
UI = WURZEL / "ui"
VERSION_AKTIV = WURZEL / "versionen" / "AKTIV"  # Name der Version, fehlt auf master
UI_STAND = 20  # steht auch in ui/index.html; nur nötig, um einmal alte Einträge im Browser-Cache zu umgehen
MATHJAX = WURZEL / "node" / "paket" / "tex-svg-full.js"


# ---------------------------------------------------------------- Hilfen

def projekt(slug: str) -> Projekt:
    try:
        return Projekt.laden(slug)
    except FileNotFoundError:
        raise HTTPException(404, tx("Projekt {slug} nicht gefunden", slug=slug))


def uebersicht(p: Projekt, markierungen: bool = True) -> dict:
    """Projekt mit berechneten Feldern. `markierungen=False` (Projektliste): ohne die Fotofelder `markiert` und
    `markiert_wirksam`, damit die Liste keine Transkripte lesen muss (Feature 012, R8)."""
    m = p.meta()
    d = m.model_dump()
    if markierungen:
        d["unterlagen"] = unterlagen.uebersicht(p, m)
        for f, eintrag in zip(m.fotos, d["fotos"]):
            md = p.transkript(f.datei) if f.art == "foto" and f.status != "hochgeladen" else ""
            eintrag["markiert"] = markierung.anzahl(md) > 0
            eintrag["markiert_wirksam"] = markierung.zustand(f.art, f.nur_markiert, md, f.ausgeschlossen)
    for eintrag in d["fotos"]:
        eintrag["hinweise"] = [sprache.gespeichert(h) for h in eintrag["hinweise"]]
    d["hat_seite"] = p.ausgabe.exists()
    d["laeuft"] = JOBS.laufend(p.slug)
    d["dateiname"] = p.dateiname
    d["beispiel"] = beispiel.ist_beispiel(p)
    if p.hat_inhalt():
        doc = p.inhalt()
        d["zahlen"] = {"themen": len(doc.themen), "aufgaben": len(doc.aufgaben), "karten": len(doc.karten),
                       "quiz": len(doc.quiz)}
    d["sprache"] = sprache.von_projekt(doc.projekt.sprache if p.hat_inhalt() else m.einstellungen.sprache)
    return d


def _beschaedigte_datei(p: Projekt) -> str:
    """Welche Datei schuld ist, wenn `uebersicht()` scheitert."""
    try:
        p.meta()
    except (OSError, ValueError):
        return "projekt.json"
    return "inhalt.json"


def uebersichten() -> tuple[list[dict], list[dict]]:
    """Alle Projekte und getrennt davon die unlesbaren: Eine kaputte Datei darf die anderen Projekte nicht verdecken."""
    heil, beschaedigt = [], []
    for p in Projekt.alle():
        try:
            heil.append(uebersicht(p, markierungen=False))
        except (OSError, ValueError):   # auch ungültiges JSON, falsche Kodierung und Schemafehler
            if (p.ordner / "projekt.json").exists():   # sonst eben gelöscht
                beschaedigt.append({"slug": p.slug, "datei": _beschaedigte_datei(p), "ordner": str(p.ordner)})
    return heil, beschaedigt


# ---------------------------------------------------------------- Jobs

ART_NAMEN = {"transkribieren": tx("Transkribieren"), "generieren": tx("Generieren"), "ergaenzen": tx("Ergänzen"),
             "block_neu": tx("Element neu"), "pruefen_bauen": tx("Prüfen & bauen"), "sicherung": tx("Sicherung")}
ENDE_TYPEN = {"fertig": "fertig", "fehler": "fehler", "abgebrochen": "abgebrochen"}  # Ereignis -> Zustand
_ERWARTETE_FEHLER = (ModellFehler, ValueError, export.ExportFehler, fehlertexte.VorgangFehler)  # ohne Programmstelle (trace)


def _geschwaerzt(wert):
    """Alle Texte in einem Ereignis schwärzen (auch verschachtelt). Übersetzbares bleibt übersetzbar."""
    if isinstance(wert, sprache.Text):
        return wert.mit(vorgang.schwaerzen)
    if isinstance(wert, str):
        return vorgang.schwaerzen(wert)
    if isinstance(wert, dict):
        return {k: _geschwaerzt(v) for k, v in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [_geschwaerzt(v) for v in wert]
    return wert


class Job:
    """Ein laufender Vorgang (siehe 008 data-model „Vorgang“). Der Konstruktor greift nicht auf die Platte zu.

    `slug = None`: globaler Vorgang ohne Projekt (011: Sicherung vor dem Deinstallieren). Er hat keine KI, keine
    Protokolldatei und blockiert keinen Projekt-Vorgang."""

    def __init__(self, slug: str | None, art: str):
        self.id = uuid.uuid4().hex[:12]
        self.slug, self.art = slug, art
        self.start = time.monotonic()
        self.start_zeit = datetime.now()
        self.zustand = "laeuft"
        self.ende_t: float | None = None
        self.events: list[dict] = []
        self.lebenszeichen: dict | None = None
        self.schritte: list[dict] = []
        self.verbrauch = {"eingabe": 0, "ausgabe": 0, "aufrufe": 0}
        self.bedingung = threading.Condition()  # RLock: emit darf verschachtelt aufgerufen werden
        self.lauf = Lauf(bei_lebenszeichen=self._bei_lebenszeichen, bei_hinweis=self._bei_hinweis,
                         bei_verbrauch=self._bei_verbrauch)
        self.protokoll_pfad: Path | None = None if slug is None else (
            projekte_ordner() / slug / "logs" / "vorgaenge" / f"{self.start_zeit:%Y%m%d-%H%M%S}-{art}.txt")
        self._laufend: int | None = None  # Nummer des laufenden Schritts
        self._protokoll: vorgang.Protokoll | None = None
        self._ohne_protokoll = slug is None
        self._ki: str | None = "" if slug is None else None

    # ------------------------------------------------------------ Zustand
    @property
    def fertig(self) -> bool:
        return self.zustand != "laeuft"

    def jetzt_t(self) -> float:
        return round(time.monotonic() - self.start, 1)

    def vor_s(self) -> int:
        """Sekunden seit dem Ende (0, solange der Vorgang läuft)."""
        if self.ende_t is None:
            return 0
        return max(int(time.monotonic() - self.start - self.ende_t), 0)

    def prozent(self) -> int:
        with self.bedingung:
            if self.zustand == "fertig":
                return 100
            gesamt = sum(s["gewicht"] for s in self.schritte)
            if not gesamt:
                return 0
            erledigt = sum(s["gewicht"] for s in self.schritte if s["zustand"] in ("fertig", "uebersprungen"))
            return round(100 * erledigt / gesamt)

    def erhalten(self) -> str:
        with self.bedingung:
            if self.art == "transkribieren" and self.schritte:
                k = sum(1 for s in self.schritte if s["zustand"] == "fertig")
                return tx("{nr} von {gesamt} Fotos gelesen", nr=k, gesamt=len(self.schritte))
            return tx("Es wurde nichts verändert.")

    def abbrechen(self) -> str:
        """Abbruchwunsch setzen (nur solange der Vorgang läuft); liefert den Zustand danach."""
        with self.bedingung:
            if self.zustand == "laeuft":
                self.lauf.abbruch.set()
            return self.zustand

    # ------------------------------------------------------------ Ereignisse
    def emit(self, typ: str, **daten) -> dict:
        with self.bedingung:
            ereignis = {"typ": typ, **_geschwaerzt(daten), "t": self.jetzt_t()}
            self.events.append(ereignis)
            self._schritte_pflegen(ereignis)
            self._protokollieren(ereignis)
            self.bedingung.notify_all()
            return ereignis

    def _schritte_pflegen(self, e: dict) -> None:
        typ = e["typ"]
        if typ == "plan":
            self.schritte = [{"text": s.get("text", ""), "gewicht": max(int(s.get("gewicht", 1)), 1),
                              "zustand": "kommend", "start_t": None, "ende_t": None, "details": []}
                             for s in e.get("schritte") or []]
            self._laufend = None
            return
        nr = e.get("nr")
        s = self.schritte[nr] if isinstance(nr, int) and 0 <= nr < len(self.schritte) else None
        if typ == "schritt":
            zustand = e.get("zustand")
            if zustand == "laeuft":
                self.lebenszeichen = None
                self._laufend = nr
            elif nr == self._laufend:
                self._laufend = None
            if s is None:
                return
            if e.get("text"):
                s["text"] = e["text"]
            s["zustand"] = zustand
            if zustand == "laeuft":
                s["start_t"] = e["t"]
            else:
                s["ende_t"] = e["t"]
        elif typ == "detail" and s is not None:
            s["details"].append({"text": e.get("text", ""), "art": e.get("art", "info"), "t": e["t"]})

    # ------------------------------------------------------------ Rückmeldungen aus dem Lauf
    def _bei_lebenszeichen(self, text: str) -> None:
        with self.bedingung:
            self.lebenszeichen = {"t": self.jetzt_t(), "text": vorgang.schwaerzen(text)}
            self.bedingung.notify_all()

    def _bei_hinweis(self, text: str) -> None:
        with self.bedingung:
            self.emit("detail", nr=self._laufend, text=text, art="warten")

    def _bei_verbrauch(self, eingabe: int | None, ausgabe: int | None) -> None:
        with self.bedingung:
            self.verbrauch["eingabe"] += eingabe or 0
            self.verbrauch["ausgabe"] += ausgabe or 0
            self.verbrauch["aufrufe"] += 1
            self.emit("verbrauch", eingabe=eingabe, ausgabe=ausgabe)

    # ------------------------------------------------------------ Ende (nur aus dem Job-Thread)
    def ki(self) -> str:
        if self._ki is None:
            try:
                self._ki = Projekt.laden(self.slug).meta().modell
            except (OSError, ValueError):
                self._ki = "KI"
        return self._ki

    def _beenden(self, zustand: str, typ: str, schritt_zustand: str | None = None, **daten) -> None:
        with self.bedingung:
            if self.zustand != "laeuft":
                return
            if schritt_zustand and self._laufend is not None:
                self.emit("schritt", nr=self._laufend, zustand=schritt_zustand)
            e = self.emit(typ, **daten)
            self.zustand, self.ende_t = zustand, e["t"]
            self._protokoll_ende(e)
            self.bedingung.notify_all()

    def ende_fertig(self, ergebnis) -> None:
        self._beenden("fertig", "fertig", ergebnis=ergebnis, verbrauch=dict(self.verbrauch), text=tx("Fertig"))

    def ende_abgebrochen(self) -> None:
        self._beenden("abgebrochen", "abgebrochen", "abgebrochen", erhalten=self.erhalten())

    def ende_fehler(self, exc: BaseException, trace: str | None = None) -> None:
        f = fehlertexte.einordnen(exc, self.ki())
        self._beenden("fehler", "fehler", "fehler", fehler_art=f.art, titel=f.titel, tipp=f.tipp,
                      original=f.original, text=f.titel, trace=trace)

    # ------------------------------------------------------------ Protokoll
    def _protokoll_holen(self) -> vorgang.Protokoll | None:
        if self._protokoll is None and not self._ohne_protokoll:
            try:
                Projekt.laden(self.slug)
            except FileNotFoundError:  # Job ohne Projekt (Tests) oder Projekt weg: kein Protokoll
                self._ohne_protokoll = True
                return None
            ki = self.ki()
            try:
                modell = (laden().get(ki) or {}).get("modell") or "automatisch"
            except Exception:  # noqa: BLE001  defekte Konfiguration darf den Vorgang nicht stören
                modell = "automatisch"
            kopf = [f"genUt {vorgang.genut_version()} ({vorgang.ausgabe()}) · Vorgang: "
                    f"{ART_NAMEN.get(self.art, self.art)} · Projekt: {self.slug}",
                    f"Start: {self.start_zeit:%Y-%m-%d %H:%M:%S} · KI: {ki} (Modell: {modell})"]
            self._protokoll = vorgang.Protokoll(self.protokoll_pfad, kopf)
        return self._protokoll

    def _protokoll_schreiben(self, aufruf) -> None:
        try:
            p = self._protokoll_holen()
            if p is not None:
                aufruf(p)
        except OSError:
            self._ohne_protokoll, self._protokoll = True, None

    def _protokollieren(self, e: dict) -> None:
        typ, t = e["typ"], e["t"]
        nr = e.get("nr")
        s = self.schritte[nr] if isinstance(nr, int) and 0 <= nr < len(self.schritte) else None
        if typ == "plan":
            return
        if typ == "schritt":
            text = (s or {}).get("text") or e.get("text") or f"Schritt {(nr or 0) + 1}"
            z = e.get("zustand")
            if z == "laeuft":
                self._protokoll_schreiben(lambda p: p.schritt_start(nr + 1, len(self.schritte), text, t))
            elif z == "uebersprungen":
                self._protokoll_schreiben(lambda p: p.zeile(f"– {text} (übersprungen)", t))
            else:
                dauer = t - (s["start_t"] if s and s.get("start_t") is not None else t)
                self._protokoll_schreiben(lambda p: p.schritt_ende(text, dauer, z == "fertig", t))
        elif typ == "detail":
            self._protokoll_schreiben(lambda p: p.detail(e.get("text", ""), t))
        elif typ == "pruefung":
            self._protokoll_schreiben(lambda p: p.pruefung(e.get("text", ""), t))
        elif typ == "verbrauch":
            ein = "?" if e.get("eingabe") is None else e["eingabe"]
            aus = "?" if e.get("ausgabe") is None else e["ausgabe"]
            self._protokoll_schreiben(lambda p: p.verbrauch(ein, aus, t))
        elif typ == "abgebrochen":
            self._protokoll_schreiben(lambda p: p.zeile(f"Abgebrochen: {e.get('erhalten', '')}", t))
        elif typ in ENDE_TYPEN:
            return  # Endzeile schreibt _protokoll_ende
        elif e.get("text"):
            self._protokoll_schreiben(lambda p: p.log(e["text"], t))

    def _protokoll_ende(self, e: dict) -> None:
        v = self.verbrauch
        fehler = (e.get("fehler_art", "unbekannt"), e.get("original", "")) if e["typ"] == "fehler" else None
        self._protokoll_schreiben(lambda p: p.ende(self.zustand, e["t"], v["eingabe"], v["ausgabe"],
                                                   v["aufrufe"], fehler=fehler, trace=e.get("trace") or ""))


class Jobs:
    AUFBEWAHREN_S = 3600  # beendete Vorgänge bleiben 1 Stunde abrufbar

    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.sperre = threading.Lock()

    def laufend(self, slug: str | None) -> str | None:
        """ID des laufenden Vorgangs dieses Projekts; `None` als Projekt: der laufende globale Vorgang."""
        return next((j.id for j in list(self.jobs.values()) if j.slug == slug and not j.fertig), None)

    def irgendeiner_laeuft(self) -> str | None:
        """ID irgendeines laufenden Vorgangs (Projekt oder global), sonst `None`."""
        return next((j.id for j in list(self.jobs.values()) if not j.fertig), None)

    def alle_abbrechen(self, warten_s: float = 5) -> int:
        """Bricht alle laufenden Vorgänge ab und wartet zusammen höchstens `warten_s` auf ihr Ende (Feature 013:
        genUt endet mit dem Fenster). Rückgabe: Anzahl der Vorgänge mit Abbruchwunsch."""
        laufende = [j for j in list(self.jobs.values()) if j.abbrechen() == "laeuft"]
        ende = time.monotonic() + warten_s
        for j in laufende:
            with j.bedingung:
                j.bedingung.wait_for(lambda: j.fertig, max(ende - time.monotonic(), 0))
        return len(laufende)

    def aufraeumen(self) -> None:
        with self.sperre:
            self._aufraeumen()

    def _aufraeumen(self) -> None:
        for jid, j in list(self.jobs.items()):
            if j.fertig and j.ende_t is not None and time.monotonic() - j.start - j.ende_t > self.AUFBEWAHREN_S:
                self.jobs.pop(jid, None)

    def starten(self, slug: str | None, art: str, fn) -> Job:
        with self.sperre:
            self._aufraeumen()
            if self.laufend(slug):
                raise HTTPException(409, tx("Für dieses Projekt läuft bereits ein Auftrag") if slug is not None else
                                    tx("Es läuft gerade ein Vorgang. Warte, bis er fertig ist."))
            try:
                p = None if art == "transkribieren" or slug is None else Projekt.laden(slug)
            except FileNotFoundError:
                raise HTTPException(404, tx("Projekt {slug} nicht gefunden", slug=slug))
            job = Job(slug, art)
            job.ki()   # die KI des Projekts beim Start merken (Sperre benutzter Profile, Feature 010)
            self.jobs[job.id] = job

        def ziel():
            try:
                with mit_lauf(job.lauf):
                    if p is None:
                        ergebnis = fn(job)
                    else:
                        with p.sicherung():
                            ergebnis = fn(job)
                            # Ein Abbruch während des letzten Schritts ohne KI verwirft auch dessen Ergebnis.
                            job.lauf.pruefen()
            except Abgebrochen as e:
                if job.lauf.abbruch.is_set():
                    job.ende_abgebrochen()
                else:  # Abgebrochen ohne Abbruchwunsch ist ein Programmfehler
                    job.ende_fehler(e, trace=traceback.format_exc()[-2000:])
            except _ERWARTETE_FEHLER as e:
                job.ende_fehler(e)
            except Exception as e:  # noqa: BLE001
                job.ende_fehler(e, trace=traceback.format_exc()[-2000:])
            else:
                job.ende_fertig(ergebnis)
            finally:
                if not job.fertig:  # Rückfall: nie ohne Endzustand zurücklassen
                    with job.bedingung:
                        job.zustand, job.ende_t = "fehler", job.jetzt_t()
                        job.events.append({"typ": "fehler", "t": job.ende_t, "fehler_art": "unbekannt",
                                           "titel": fehlertexte.TEXTE["unbekannt"][0],
                                           "tipp": fehlertexte.TEXTE["unbekannt"][1], "original": "",
                                           "text": fehlertexte.TEXTE["unbekannt"][0], "trace": None})
                        job.bedingung.notify_all()

        threading.Thread(target=ziel, daemon=True).start()
        return job


JOBS = Jobs()
funktionen.ki_benutzung_quelle(
    lambda ki: any(j.ki() == ki for j in list(JOBS.jobs.values()) if not j.fertig))


# ---------------------------------------------------------------- UI

@app.get("/")
def start():
    return RedirectResponse(f"/ui/?v={UI_STAND}")


funktionen.einhaengen_alle(app)  # Module vor den statischen Routen


@app.get("/api/projekte/{slug}/themen")
def projekt_themen(slug: str):
    """Themen mit Umfang (gemeinsam für Lernplaner und Prüfung, unabhängig vom Funktionsschalter)."""
    p = projekt(slug)
    if not p.hat_inhalt():
        return []
    doc = p.inhalt()
    lasten = themen_umfang.einheiten(doc)
    return [{"id": t.id, "titel": t.titel, "kurz": t.kurz, "umfang": themen_umfang.last(lasten[t.id])} for t in doc.themen]


class _Oberflaeche(StaticFiles):
    """Nach einem Update darf der Browser keine alte Datei ungeprüft weiterverwenden (eine alte index.html zum
    neuen app.js zeigte eine leere Projektliste). Ohne Änderung bleibt es bei einem kurzen 304."""

    def file_response(self, *args, **kwargs):
        antwort = super().file_response(*args, **kwargs)
        antwort.headers["Cache-Control"] = "no-cache"
        return antwort


_SCHRIFTEN = ("normal", "gross", "sehr_gross")
_INDEX_TEXT = re.compile(r'\{\{ t\("([^"]*)"\) \}\}')   # {{ t("…") }} in ui/index.html, wie in den Vorlagen


def _index_mit_aussehen() -> str:
    """`ui/index.html` mit `data-schema`, `data-theme` und `data-schrift` am `<html>` aus `[aussehen]` (Feature 010,
    research R6): so gibt es kein Aufblitzen der falschen Farben. Die Werte stammen nur aus festen Listen."""
    cfg = laden().get("aussehen") or {}
    schema = cfg.get("schema") if cfg.get("schema") in farbschemata.KENNUNGEN else "terrakotta"
    theme = {"hell": "light", "dunkel": "dark"}.get(cfg.get("modus"))
    schrift = cfg.get("schrift") if cfg.get("schrift") in _SCHRIFTEN else "normal"
    attribute = f' data-schema="{schema}"' + (f' data-theme="{theme}"' if theme else "") + f' data-schrift="{schrift}"'
    text = (UI / "index.html").read_text(encoding="utf-8")
    text = _INDEX_TEXT.sub(lambda m: html.escape(sprache.t(m[1])), text)
    code = "en" if sprache.aktuell() == "en" else "de"
    return text.replace('<html lang="de">', f'<html lang="{code}"{attribute}>', 1)


def _mit_etag(request: Request, text: str, art: str) -> Response:
    """`no-cache` mit ETag wie bei den statischen Dateien: ohne Änderung antwortet der Server kurz mit 304."""
    etag = '"' + hashlib.md5(text.encode("utf-8")).hexdigest() + '"'  # noqa: S324  (nur Cache-Kennung)
    kopf = {"Cache-Control": "no-cache", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=kopf)
    return Response(text, media_type=art, headers=kopf)


@app.get("/ui/", include_in_schema=False)
@app.get("/ui/index.html", include_in_schema=False)
def oberflaeche_index(request: Request):
    """Die Oberfläche; beim ersten Mal legt die Sprache des Browsers die Sprache der App fest (Feature 017)."""
    sprache.festlegen(request.headers.get("accept-language"))
    text = _index_mit_aussehen()
    antwort = _mit_etag(request, text, "text/html")
    # Nur eigene Skripte.
    # `unsafe-eval` brauchen nur die Browsertests (Playwright); ohne eigenes Skript kommt niemand dorthin
    eigene = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode() + "'"
                      for s in re.findall(r"<script>(.*?)</script>", text, re.S))
    antwort.headers["Content-Security-Policy"] = (f"{RAHMEN_UND_BILDER}; script-src 'self' 'unsafe-eval' {eigene}; object-src 'none'; "
                                                  "base-uri 'none'")
    cookie_erneuern(request, antwort)
    return antwort


@app.get("/texte.js", include_in_schema=False)
def texte_js(request: Request):
    """Sprache und Texte der Oberfläche als ES-Modul (ui/sprache.js)."""
    code, texte = sprache.texte_fuer_browser()
    return _mit_etag(request, f"export const SPRACHE = {json.dumps(code)};\n"
                              f"export const TEXTE = {json.dumps(texte, ensure_ascii=False)};\n", "text/javascript")


@app.get("/schemata.css", include_in_schema=False)
def schemata_css():
    return Response(farbschemata.css(), media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/schrift.woff2", include_in_schema=False)
def schrift():
    """Überschriftenschrift der App: dieselbe Datei, die jede Lernseite eingebettet mitbringt."""
    return FileResponse(renderer.ASSETS / "fonts" / "source-serif-4-latin-600-normal.woff2", media_type="font/woff2")


@app.get("/symbol.svg", include_in_schema=False)
def symbol():
    """Symbol der App (Favicon), die Version privat trägt einen Punkt (Feature 013)."""
    try:
        privat = VERSION_AKTIV.read_text(encoding="utf-8").strip() == "privat"
    except (OSError, UnicodeDecodeError):
        privat = False
    return FileResponse(UI / "symbol" / ("genut-privat.svg" if privat else "genut.svg"), media_type="image/svg+xml",
                        headers={"Cache-Control": "max-age=86400"})


app.mount("/ui", _Oberflaeche(directory=UI, html=True), name="ui")


MERMAID = WURZEL / "node" / "paket" / "mermaid.min.js"


@app.get("/mermaid.js")
def mermaid_js():
    if not MERMAID.exists():
        raise HTTPException(404, tx("{datei} fehlt", datei="node/paket/mermaid.min.js"))
    return FileResponse(MERMAID, media_type="text/javascript")


# ---------------------------------------------------------------- Diagramme (Mermaid → SVG in der Tool-Vorschau)

def _diagramme(doc) -> dict[str, str]:
    """hash → Mermaid-Quelltext aller diagramm-Blöcke."""
    bloecke = [b for t in doc.themen for b in t.bloecke] + [b for a in doc.aufgaben for s in a.schritte for b in s.bloecke]
    return {diagramm_hash(b.mermaid): b.mermaid for b in bloecke if b.typ == "diagramm"}


def svg_bereinigen(svg: str) -> str:
    """Siehe `genut/svg_sicher.py`."""
    try:
        return svg_sicher.bereinigen(svg)
    except ValueError:
        raise HTTPException(400, tx("kein gültiges SVG")) from None


@app.get("/api/projekte/{slug}/diagramme/offen")
def diagramme_offen(slug: str):
    p = projekt(slug)
    ordner = p.ordner / "diagramme"
    return [{"hash": h, "quelle": q} for h, q in _diagramme(p.inhalt()).items()
            if not (ordner / f"{h}-hell.svg").exists() and not (ordner / f"{h}.fehler").exists()]


class DiagrammSvg(BaseModel):
    hell: str | None = None
    dunkel: str | None = None
    fehler: str | None = None


@app.put("/api/projekte/{slug}/diagramme/{h}")
def diagramm_speichern(slug: str, h: str, daten: DiagrammSvg):
    p = projekt(slug)
    if h not in _diagramme(p.inhalt()):
        raise HTTPException(404, tx("Diagramm gibt es in diesem Projekt nicht"))
    ordner = p.ordner / "diagramme"
    ordner.mkdir(exist_ok=True)
    if daten.fehler:
        (ordner / f"{h}.fehler").write_text(daten.fehler[:2000], encoding="utf-8")
        return {"ok": True}
    if not daten.hell:
        raise HTTPException(400, tx("{datei} fehlt", datei="hell"))
    (ordner / f"{h}-hell.svg").write_text(svg_bereinigen(daten.hell), encoding="utf-8")
    if daten.dunkel:
        (ordner / f"{h}-dunkel.svg").write_text(svg_bereinigen(daten.dunkel), encoding="utf-8")
    return {"ok": True}


@app.post("/api/projekte/{slug}/neu_bauen")
def neu_bauen(slug: str):
    """Nur rendern (ohne KI, ohne Prüfung), z. B. nachdem Diagramme gezeichnet wurden."""
    p = projekt(slug)
    if not p.inhalt_pfad.exists():
        raise HTTPException(400, tx("Noch kein Inhalt"))
    if JOBS.laufend(slug):
        raise HTTPException(409, tx("Für dieses Projekt läuft gerade ein Vorgang."))
    return Pipeline(p).bauen()


# ---------------------------------------------------------------- Formelsammlung

class FormelEintraege(BaseModel):
    eintraege: list[formelsammlung.AuswahlEintrag] = []


def _formel_fehler(e: Exception) -> HTTPException:
    if isinstance(e, formelsammlung.UnbekannteFormel):
        return HTTPException(400, tx("Unbekannte Formel: {grund}. Es gibt keinen Formel-Block mit dieser Kennung.",
                                     grund=sprache.roh(e)))
    if isinstance(e, formelsammlung.KeineFormelGewaehlt):
        return HTTPException(400, tx("Keine Formel gewählt. Wähle mindestens eine Formel aus."))
    if isinstance(e, formelsammlung.ErstellungLaeuft):
        return HTTPException(409, tx("Die Formelsammlung wird für dieses Projekt gerade erstellt."))
    return HTTPException(500, tx("PDF konnte nicht erstellt werden: {grund}", grund=sprache.roh(e)))


@app.get("/api/projekte/{slug}/formeln")
def formeln_liste(slug: str):
    p = projekt(slug)
    if not p.hat_inhalt():
        return {"themen": [], "auswahl": [], "pdf": None}
    themen: dict[str, dict] = {}
    alle = formelsammlung.formeln(p.inhalt())
    vorhanden = {f["id"] for f in alle}  # gelöschte Formeln stehen nicht mehr in der Auswahl
    for f in alle:
        t = themen.setdefault(f["thema_id"], {"id": f["thema_id"], "titel": f["thema"], "formeln": []})
        t["formeln"].append({
            "id": f["id"], "titel": f["titel"], "tex": f["tex"], "variablen": f["variablen"],
            "hat_erklaerung": bool((f["erklaerung_md"] or "").strip()), "erklaerung_md": f["erklaerung_md"],
            "spick": f["spick"], "pruefung": f["pruefung"],
        })
    a = formelsammlung.auswahl_laden(p)
    return {"themen": list(themen.values()),
            "auswahl": [e.model_dump() for e in a.eintraege if e.block_id in vorhanden],
            "pdf": formelsammlung.pdf_info(p)}


@app.put("/api/projekte/{slug}/formelauswahl")
def formelauswahl_speichern(slug: str, daten: FormelEintraege):
    p = projekt(slug)
    if not p.hat_inhalt():
        raise HTTPException(400, tx("Noch kein Inhalt"))
    try:
        a = formelsammlung.auswahl_speichern(p, daten.eintraege)
    except formelsammlung.UnbekannteFormel as e:
        raise _formel_fehler(e)
    return {"ok": True, "gespeichert": len(a.eintraege)}


@app.post("/api/projekte/{slug}/formelsammlung")
async def formelsammlung_erstellen(slug: str, daten: FormelEintraege | None = None):
    p = projekt(slug)
    if not p.hat_inhalt():
        raise HTTPException(400, tx("Noch kein Inhalt"))
    eintraege = daten.eintraege if daten is not None else None
    try:
        return await asyncio.to_thread(formelsammlung.erzeugen, p, eintraege)
    except (formelsammlung.UnbekannteFormel, formelsammlung.KeineFormelGewaehlt,
            formelsammlung.ErstellungLaeuft, formelsammlung.PdfFehler) as e:
        raise _formel_fehler(e)


@app.get("/api/projekte/{slug}/formelsammlung.pdf")
def formelsammlung_pdf(slug: str):
    p = projekt(slug)
    pfad = formelsammlung.pdf_pfad(p)
    if not pfad.exists():
        raise HTTPException(404, tx("Die Formelsammlung wurde noch nicht erstellt"))
    return FileResponse(pfad, media_type="application/pdf", filename=f"formelsammlung-{slug}.pdf",
                        content_disposition_type="attachment")


@app.get("/mathjax.js")
def mathjax():
    if not MATHJAX.exists():
        raise HTTPException(404, tx("{datei} fehlt", datei="node/paket/tex-svg-full.js"))
    return FileResponse(MATHJAX, media_type="text/javascript")


# ---------------------------------------------------------------- Projekte

class NeuesProjekt(BaseModel):
    name: str
    fach: str = "mathe"
    modell: str | None = None
    einstellungen: Einstellungen | None = None   # fehlt es, gelten die Standards aus config.toml (010 R15)
    sprache: Literal["de", "en"] | None = None   # der Lernseite; fehlt sie, die der App (017)


class GruppeDaten(BaseModel):
    name: str


def _gruppe_antwort(g: dict) -> dict:
    anzahl = 0
    for p in Projekt.alle():
        try:
            if p.meta().gruppe == g["id"]:
                anzahl += 1
        except Exception:
            continue
    return {"id": str(g["id"]), "name": str(g["name"]), "anzahl": anzahl}


def _gruppe_fehler(e: Exception) -> HTTPException:
    if isinstance(e, gruppen.NameFehler):
        return HTTPException(400, sprache.roh(e))
    if isinstance(e, gruppen.NameVergeben):
        return HTTPException(409, tx("Eine Gruppe mit diesem Namen gibt es schon."))
    return HTTPException(404, tx("Gruppe nicht gefunden"))


@app.get("/api/gruppen")
def gruppen_liste():
    return sorted((_gruppe_antwort(g) for g in gruppen.laden()), key=lambda g: g["name"].casefold())


@app.post("/api/gruppen")
def gruppe_neu(daten: GruppeDaten):
    try:
        return _gruppe_antwort(gruppen.anlegen(daten.name))
    except (gruppen.NameFehler, gruppen.NameVergeben) as e:
        raise _gruppe_fehler(e)


@app.patch("/api/gruppen/{id_}")
def gruppe_aendern(id_: str, daten: GruppeDaten):
    try:
        return _gruppe_antwort(gruppen.umbenennen(id_, daten.name))
    except (gruppen.NameFehler, gruppen.NameVergeben, gruppen.GruppeUnbekannt) as e:
        raise _gruppe_fehler(e)


@app.delete("/api/gruppen/{id_}")
def gruppe_loeschen(id_: str):
    try:
        return {"ok": True, "verschoben": gruppen.loeschen(id_)}
    except gruppen.GruppeUnbekannt as e:
        raise _gruppe_fehler(e)


@app.get("/api/projekte")
def projekte():
    return uebersichten()[0]


@app.get("/api/projektliste")
def projektliste_abfrage(modus: str = "gruppen", sortierung: str = "gebaut"):
    heil, beschaedigt = uebersichten()
    try:
        return {"abschnitte": projektliste.abschnitte(heil, modus, sortierung), "beschaedigt": beschaedigt}
    except ValueError:
        raise HTTPException(400, tx("Ungültiger Modus oder ungültige Sortierung"))


def _name_pruefen(name: str, bisher: str | None = None) -> None:
    if not name.strip():
        raise HTTPException(400, tx("Name fehlt"))
    if len(name.strip()) > NAME_MAX and name.strip() != bisher:   # ein alter, längerer Name darf bleiben
        raise HTTPException(400, tx("Der Name ist zu lang (höchstens {max} Zeichen)", max=NAME_MAX))


@app.post("/api/projekte")
def projekt_neu(daten: NeuesProjekt):
    _name_pruefen(daten.name)
    if not faecher.gibt_es(daten.fach):   # ob es in „Meine Fächer“ aktiv ist, spielt keine Rolle (014, FR-007)
        raise HTTPException(400, tx("Unbekanntes Fach {fach}", fach=repr(daten.fach)))
    modell = daten.modell or laden()["modell"]["standard"]
    if daten.modell:
        _ki_pruefen(daten.modell)
    ein = daten.einstellungen if daten.einstellungen is not None else einstellungen.standards()
    p = Projekt.anlegen(daten.name.strip(), fach=daten.fach, modell=modell, einstellungen=ein.model_copy(
        update={"sprache": daten.sprache or sprache.von_projekt(sprache.aktuell())}))
    return uebersicht(p)


@app.post("/api/beispiel", status_code=201)
def beispiel_anlegen():
    """„Beispiel ansehen“ auf der leeren Startseite und unter „So geht’s“ (017, US4). Gibt es das Beispiel schon, kommt es zurück."""
    try:
        return uebersicht(beispiel.anlegen())
    except RuntimeError as e:
        raise HTTPException(500, sprache.roh(e))


@app.get("/api/projekte/{slug}")
def projekt_lesen(slug: str):
    p = projekt(slug)
    try:
        return uebersicht(p)
    except (OSError, ValueError):
        raise HTTPException(422, tx("Dieses Projekt lässt sich nicht öffnen: {datei} ist beschädigt. "
                                    "Seine Dateien sind noch da: {ordner}",
                                    datei=_beschaedigte_datei(p), ordner=p.ordner))


def _projekt_sprache(p: Projekt) -> str:
    """Sprache der Lernseite: aus dem Inhalt, vor dem ersten Erzeugen aus der Wahl beim Anlegen."""
    return sprache.von_projekt(p.inhalt().projekt.sprache)


class ProjektAenderung(BaseModel):
    name: str | None = None
    modell: str | None = None
    einstellungen: Einstellungen | None = None
    gruppe: str | None = None  # "" = lösen, None = nicht ändern
    sprache: Literal["de", "en"] | None = None   # der Lernseite; steht nur hier, nicht in `einstellungen` (017)


async def _roh_json(request: Request) -> dict:
    """Der Body, bevor pydantic Werte glättet (nur für strenge Prüfungen einzelner Felder)."""
    try:
        roh = await request.json()
    except ValueError:
        return {}
    return roh if isinstance(roh, dict) else {}


@app.patch("/api/projekte/{slug}")
def projekt_aendern(slug: str, daten: ProjektAenderung, roh_body: dict = Depends(_roh_json)):
    p = projekt(slug)
    m = p.meta()
    # Farbschema: hier streng (beim Import eines Pakets tolerant, `Einstellungen` macht dort „standard“ daraus)
    gewollt = (roh_body.get("einstellungen") or {}).get("farbschema") if isinstance(roh_body.get("einstellungen"), dict) else None
    if gewollt is not None and gewollt not in (*farbschemata.KENNUNGEN, "standard"):
        raise HTTPException(400, tx("Unbekanntes Farbschema"))
    if daten.modell is not None and daten.modell != m.modell and (
            api_profile.kennung_von(daten.modell) or cli_profile.kennung_von(daten.modell)):
        _ki_pruefen(daten.modell)   # ein Projekt darf auf ein fehlendes Profil zeigen, aber keines neu wählen
    if daten.name is not None:
        _name_pruefen(daten.name, m.name)
        daten.name = daten.name.strip()
    umbenannt = daten.name is not None and daten.name != m.name and p.hat_inhalt()
    if umbenannt and JOBS.laufend(slug):
        raise HTTPException(409, tx("Für dieses Projekt läuft gerade ein Vorgang. Benenne es danach um."))
    neue_sprache = daten.sprache if daten.sprache and daten.sprache != _projekt_sprache(p) else None
    if neue_sprache and JOBS.laufend(slug):
        raise HTTPException(409, tx("Für dieses Projekt läuft gerade ein Vorgang. Ändere die Sprache danach."))
    roh = m.model_dump()
    for k, v in daten.model_dump(exclude_none=True).items():
        if k == "gruppe":
            if v == "":
                v = None
            elif not gruppen.existiert(v):
                raise HTTPException(400, tx("Unbekannte Gruppe"))
        if k != "sprache":
            roh[k] = v
    roh["einstellungen"]["sprache"] = daten.sprache or m.einstellungen.sprache
    try:
        p.meta_speichern(ProjektMeta.model_validate(roh))
    except ValidationError as e:
        raise HTTPException(400, sprache.roh(e))
    if umbenannt or neue_sprache and p.hat_inhalt():   # auch die Lernseite; gebaut wird sie beim nächsten Öffnen
        doc = p.inhalt()
        if umbenannt:
            doc.projekt.titel = daten.name
        doc.projekt.sprache = neue_sprache or doc.projekt.sprache
        p.inhalt_speichern(doc)
        p.vorlagen_stand_pfad.unlink(missing_ok=True)
    return uebersicht(p)


@app.delete("/api/projekte/{slug}")
def projekt_loeschen(slug: str):
    p = projekt(slug)
    if JOBS.laufend(slug):
        raise HTTPException(409, tx("Auftrag läuft noch"))
    p.loeschen()
    return {"ok": True}


# ---------------------------------------------------------------- Fotos

HOCH_ANZAHL = 200
HOCH_GESAMT = 400 * 1024 * 1024


@app.post("/api/projekte/{slug}/fotos")
async def fotos_hoch(slug: str, request: Request):   # ohne `UploadFile`-Parameter, siehe genut/hochladen.py
    p = projekt(slug)
    dateien = await dateien_lesen(
        request, "dateien", HOCH_ANZAHL, HOCH_GESAMT,
        tx("Das ist zu viel auf einmal (höchstens {anzahl} Dateien und {mb} MB). Lade es in mehreren Schritten hoch.",
           anzahl=HOCH_ANZAHL, mb=HOCH_GESAMT // (1024 * 1024)), tx("Es wurde keine Datei ausgewählt."))
    daten = [(name or "foto.jpg", inhalt) for name, inhalt in dateien]
    auswahl: list[str] = []
    try:
        neu = await asyncio.to_thread(fotos_hinzufuegen, p, daten, auswahl)
    except ValueError as e:
        raise HTTPException(400, sprache.roh(e))
    return {"neu": [f.model_dump() for f in neu], "auswahl": list(dict.fromkeys(auswahl)), "projekt": uebersicht(p)}


class Reihenfolge(BaseModel):
    reihenfolge: list[str]


@app.patch("/api/projekte/{slug}/fotos")
def fotos_sortieren(slug: str, daten: Reihenfolge):
    p = projekt(slug)
    m = p.meta()
    nach_name = {f.datei: f for f in m.fotos}
    if sorted(daten.reihenfolge) != sorted(nach_name):
        raise HTTPException(400, tx("Reihenfolge muss alle Fotos genau einmal enthalten"))
    m.fotos = [nach_name[d] for d in daten.reihenfolge]
    p.meta_speichern(m)
    return uebersicht(p)


@app.delete("/api/projekte/{slug}/fotos/{datei}")
def foto_loeschen(slug: str, datei: str):
    p = projekt(slug)
    m = p.meta()
    f = next((f for f in m.fotos if f.datei == datei), None)
    if f is None:
        raise HTTPException(404, tx("Foto nicht gefunden"))
    if f.status == "verarbeitet":
        raise HTTPException(400, tx("Verarbeitete Fotos können nicht mehr gelöscht werden"))
    m.fotos.remove(f)
    p.meta_speichern(m)
    (p.fotos / datei).unlink(missing_ok=True)
    p.transkript_pfad(datei).unlink(missing_ok=True)
    if f.art == "dokument":
        stamm = Path(datei).stem
        (p.fotos / "original" / datei).unlink(missing_ok=True)
        for b in p.fotos.glob(f"{stamm}-b*.jpg"):
            b.unlink()
    unterlagen.eintrag_geloescht(p, datei)
    return uebersicht(p)


@app.get("/api/projekte/{slug}/fotos/{datei}")
def foto(slug: str, datei: str):
    p = projekt(slug)
    pfad = (p.fotos / datei).resolve()
    if pfad.parent != p.fotos.resolve() or not pfad.exists():
        raise HTTPException(404)
    return FileResponse(pfad)


# ---------------------------------------------------------------- Gespeicherte PDFs (Feature 021)

def _unterlage(p: Projekt, id_: str) -> unterlagen.Unterlage:
    try:
        return unterlagen.holen(p, id_)
    except FileNotFoundError:
        raise HTTPException(404, tx("Diese PDF ist nicht mehr gespeichert."))


@app.get("/api/projekte/{slug}/unterlagen/{id_}")
def unterlage_lesen(slug: str, id_: str):
    """Für die Auswahl: Kapitel, schon übernommene Seiten und wie viel Text schon auf die nächste Anfrage wartet. Die PDF selbst
    liefert keine Route aus."""
    p = projekt(slug)
    u, m = _unterlage(p, id_), p.meta()
    return {**u.model_dump(include={"id", "name", "seiten", "kapitel", "gekuerzt"}), "dabei": sorted(unterlagen.dabei(u, m)),
            "eigene_zeichen": textmenge.wartet(p, [f for f in m.fotos if f.datei in u.eintraege]),
            "wartet": textmenge.wartet(p, m.fotos), "grenze": textmenge.grenze(m.modell), "ki": m.modell,
            "scan_zeichen": textmenge.SCAN_GESCHAETZT, "max_scans": einlesen.MAX_SCANS}


@app.get("/api/projekte/{slug}/unterlagen/{id_}/zeichen")
def unterlage_zeichen(slug: str, id_: str):
    p = projekt(slug)
    try:
        return {"zeichen": unterlagen.zeichen(p, _unterlage(p, id_))}
    except ValueError as e:
        raise HTTPException(400, sprache.roh(e))


class SeitenAuswahl(BaseModel):
    seiten: str = Field(max_length=5000)
    aendern: bool = False


@app.post("/api/projekte/{slug}/unterlagen/{id_}/uebernehmen")
def unterlage_uebernehmen(slug: str, id_: str, daten: SeitenAuswahl):
    p = projekt(slug)
    _unterlage(p, id_)
    if daten.aendern and JOBS.laufend(slug):
        raise HTTPException(409, tx("Auftrag läuft noch"))
    try:
        neu = (unterlagen.aendern if daten.aendern else unterlagen.uebernehmen)(p, id_, daten.seiten)
    except ValueError as e:
        raise HTTPException(400, sprache.roh(e))
    return {"neu": [f.model_dump() for f in neu], "projekt": uebersicht(p)}


@app.delete("/api/projekte/{slug}/unterlagen/{id_}")
def unterlage_loeschen(slug: str, id_: str):
    p = projekt(slug)
    _unterlage(p, id_)
    try:
        unterlagen.entfernen(p, id_)
    except ValueError as e:
        raise HTTPException(409, sprache.roh(e))
    return uebersicht(p)


@app.get("/api/projekte/{slug}/textmenge")
def textmenge_lesen(slug: str, art: str, neu: bool = False):
    """Wie viel Text der Auftrag an die KI schickt: Die Oberfläche warnt vor dem Start, wenn es zu viel für eine Anfrage ist."""
    p = projekt(slug)
    zeichen, grenze = textmenge.auftrag(p, art, neu), textmenge.grenze(p.meta().modell)
    return {"zeichen": zeichen, "grenze": grenze, "zu_viel": zeichen > grenze}


# ---------------------------------------------------------------- Transkripte

class TranskriptDaten(BaseModel):
    md: str
    kontrolliert: bool = False
    ausgeschlossen: list[str] | None = None


@app.get("/api/projekte/{slug}/transkripte/{datei}")
def transkript(slug: str, datei: str):
    from .einlesen import ueberschriften
    p = projekt(slug)
    f = next((f for f in p.meta().fotos if f.datei == datei), None)
    if f is None:
        raise HTTPException(404)
    md = p.transkript(datei)
    bilder = sorted(b.name for b in p.fotos.glob(f"{Path(datei).stem}-b*.jpg")) if f.art == "dokument" else []
    return {"md": md, "status": f.status, "art": f.art, "original": f.original, "ausgeschlossen": f.ausgeschlossen,
            "hinweise": [sprache.gespeichert(h) for h in f.hinweise], "ueberschriften": ueberschriften(md), "bilder": bilder,
            "nur_markiert": f.nur_markiert}


@app.post("/api/projekte/{slug}/dokumente/{datei}/neu_einlesen")
def dokument_neu_einlesen(slug: str, datei: str):
    from .einlesen import EinleseFehler, einlesen
    from .pipeline import dokument_transkript
    p = projekt(slug)
    m = p.meta()
    f = next((f for f in m.fotos if f.datei == datei and f.art == "dokument"), None)
    if f is None:
        raise HTTPException(404, tx("Dokument nicht gefunden"))
    if f.status == "verarbeitet":
        raise HTTPException(400, tx("Schon verarbeitet"))
    orig = p.fotos / "original" / datei
    if u := unterlagen.fuer_eintrag(p, datei):
        try:
            neue_hinweise = unterlagen.neu_einlesen(p, u, datei)
        except ValueError as ex:
            raise HTTPException(400, sprache.roh(ex))
        f.status, f.ausgeschlossen = "transkribiert", []
        f.hinweise = neue_hinweise or f.hinweise
        p.meta_speichern(m)
        return {"ok": True}
    if not orig.is_file():
        raise HTTPException(400, tx("Die Datei ist nicht mehr gespeichert. Lade sie noch einmal hoch."))
    try:
        e = einlesen(f.original, orig.read_bytes())
    except (EinleseFehler, OSError) as ex:
        raise HTTPException(400, sprache.roh(ex))
    for b in p.fotos.glob(f"{Path(datei).stem}-b*.jpg"):
        b.unlink()
    p.transkript_speichern(datei, dokument_transkript(int(Path(datei).stem), e, p.fotos))
    f.status, f.ausgeschlossen, f.hinweise = "transkribiert", [], e.hinweise
    p.meta_speichern(m)
    return {"ok": True}


@app.put("/api/projekte/{slug}/transkripte/{datei}")
def transkript_speichern(slug: str, datei: str, daten: TranskriptDaten):
    p = projekt(slug)
    m = p.meta()
    f = next((f for f in m.fotos if f.datei == datei), None)
    if f is None:
        raise HTTPException(404)
    p.transkript_speichern(datei, daten.md)
    if f.status == "verarbeitet":   # schon in der Lernseite: wirkt erst, wenn sie ganz neu erzeugt wird
        return {"ok": True, "status": f.status}
    f.status = "kontrolliert" if daten.kontrolliert else "transkribiert"
    if daten.ausgeschlossen is not None:
        f.ausgeschlossen = daten.ausgeschlossen
    p.meta_speichern(m)
    return {"ok": True, "status": f.status}


class NurMarkiertDaten(BaseModel):
    dateien: list[str]
    an: bool


@app.post("/api/projekte/{slug}/nur_markiert")
def nur_markiert_setzen(slug: str, daten: NurMarkiertDaten):
    """Schalter „Nur Markiertes verwenden“ für ein oder mehrere Fotos (alle oder keine), ohne KI (Feature 012)."""
    p = projekt(slug)
    if JOBS.laufend(slug):
        raise HTTPException(409, tx("Auftrag läuft noch"))
    if not daten.dateien:
        raise HTTPException(400, tx("Keine Fotos angegeben"))
    m = p.meta()
    nach_name = {f.datei: f for f in m.fotos}
    ziele = []
    for d in daten.dateien:
        f = nach_name.get(d)
        if f is None:
            raise HTTPException(404, tx("Foto nicht gefunden: {datei}", datei=d))
        if f.art != "foto":
            raise HTTPException(400, tx("Nur bei Fotos möglich: {datei}", datei=d))
        if f.status == "verarbeitet":
            raise HTTPException(400, tx("Schon verarbeitet: {datei}", datei=d))
        if f.status == "hochgeladen":
            raise HTTPException(400, tx("Noch nicht transkribiert: {datei}", datei=d))
        ziele.append(f)
    for f in ziele:
        f.nur_markiert = daten.an
    p.meta_speichern(m)
    return uebersicht(p)


# ---------------------------------------------------------------- Jobs

class JobAuftrag(BaseModel):
    art: str
    neu: bool = False   # nur „generieren“: die Lernseite von vorn erzeugen statt ergänzen
    dateien: list[str] | None = None
    id: str | None = None
    hinweis: str = ""


@app.post("/api/projekte/{slug}/jobs")
def job_starten(slug: str, auftrag: JobAuftrag):
    p = projekt(slug)
    ki = p.meta().modell
    hinweise.pruefen(ki)   # Feature 010 (SC-007): vor allem anderen; fehlt eine Bestätigung → 409 mit `hinweis`
    if api_profile.kennung_von(ki) and not api_profile.bereit(ki):   # FR-005: kein Job, nichts verändert
        raise HTTPException(409, tx("Das API-Profil dieses Projekts gibt es nicht mehr oder ihm fehlt der Schlüssel. "
                                    "Wähle oben eine andere KI."))
    if cli_profile.kennung_von(ki) and not cli_profile.bereit(ki):   # FR-062/US8: Profil oder Programm weg
        raise HTTPException(409, tx("Das Programm dieses Profils wurde nicht gefunden. Wähle oben eine andere KI.")
                            if cli_profile.holen(ki) else
                            tx("Das Profil dieses Projekts gibt es nicht mehr. Wähle oben eine andere KI."))

    def pl(job: Job) -> Pipeline:
        return Pipeline(p, log=job.emit)

    if auftrag.art == "transkribieren":
        fn = lambda job: {"dateien": pl(job).transkribieren(dateien=auftrag.dateien)}  # noqa: E731
    elif auftrag.art == "generieren":
        fn = lambda job: pl(job).generieren(neu=auftrag.neu)  # noqa: E731
    elif auftrag.art == "block_neu":
        if not auftrag.id:
            raise HTTPException(400, tx("{datei} fehlt", datei="id"))
        fn = lambda job: pl(job).element_neu(auftrag.id, auftrag.hinweis)  # noqa: E731
    elif auftrag.art == "pruefen_bauen":
        fn = lambda job: pl(job).pruefen_bauen()  # noqa: E731
    elif auftrag.art == "ergaenzen":
        if not (auftrag.hinweis or "").strip():
            raise HTTPException(400, tx("Bitte beschreiben, was fehlt"))
        fn = lambda job: pl(job).ergaenzen(auftrag.hinweis)  # noqa: E731
    else:
        raise HTTPException(400, tx("unbekannte Auftragsart {art}", art=auftrag.art))
    job = JOBS.starten(slug, auftrag.art, fn)
    return {"job_id": job.id}


def _job(job_id: str) -> Job:
    job = JOBS.jobs.get(job_id)
    if job is None:
        raise HTTPException(404, tx("Vorgang unbekannt"))
    return job


def _sse(daten: dict) -> str:
    return f"data: {json.dumps(sprache.uebersetzt(daten), ensure_ascii=False, default=str)}\n\n"


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str, request: Request):
    job = _job(job_id)

    def warten(i: int, leben):
        with job.bedingung:
            job.bedingung.wait_for(lambda: len(job.events) > i or job.fertig or job.lebenszeichen != leben,
                                   timeout=2)
            return job.events[i:], job.fertig, job.lebenszeichen

    async def strom():
        yield _sse({"typ": "hallo", "t_jetzt": job.jetzt_t(), "zustand": job.zustand, "art": job.art,
                    "slug": job.slug})
        i, leben = 0, None
        while True:
            if await request.is_disconnected():
                return
            neu, fertig, aktuell_leben = await asyncio.to_thread(warten, i, leben)
            for e in neu:
                yield _sse(e)
            i += len(neu)
            if fertig and i >= len(job.events):
                return
            if aktuell_leben is not None and aktuell_leben != leben:
                leben = aktuell_leben
                yield _sse({"typ": "lebenszeichen", **leben})

    return StreamingResponse(strom(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/jobs/{job_id}/abbrechen")
def job_abbrechen(job_id: str):
    return {"zustand": _job(job_id).abbrechen()}


@app.get("/api/jobs")
def jobs_liste():
    JOBS.aufraeumen()
    sichtbar = [j for j in list(JOBS.jobs.values()) if not j.fertig or j.vor_s() <= 600]
    sichtbar.sort(key=lambda j: j.start_zeit, reverse=True)
    namen: dict[str | None, str] = {}
    for j in sichtbar:
        if j.slug not in namen:
            if j.slug is None:   # globaler Vorgang: der Name ist die Art (011: „Sicherung“)
                namen[None] = ART_NAMEN.get(j.art, j.art)
                continue
            try:
                namen[j.slug] = Projekt.laden(j.slug).meta().name
            except (OSError, ValueError):
                namen[j.slug] = j.slug
    return [{"id": j.id, "slug": j.slug, "name": namen[j.slug], "art": j.art, "zustand": j.zustand,
             "prozent": j.prozent(), "vor_s": j.vor_s()} for j in sichtbar]


@app.get("/api/jobs/{job_id}/protokoll")
def job_protokoll(job_id: str):
    job = _job(job_id)
    try:
        text = job.protokoll_pfad.read_text(encoding="utf-8") if job.protokoll_pfad else ""
    except OSError:
        text = ""
    return Response(text, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------- Inhalt

@app.get("/api/projekte/{slug}/inhalt")
def inhalt(slug: str):
    p = projekt(slug)
    doc = p.inhalt()
    _meldungen_uebersetzen(elemente(doc).values())
    return json.loads(doc.model_dump_json())


def _meldungen_uebersetzen(liste) -> None:
    """Prüfmeldungen stehen deutsch in inhalt.json; hier nur für die Anzeige (gespeichert wird das nie)."""
    for el in liste:
        if el.pruefung:
            el.pruefung.meldungen = [sprache.t(sprache.gespeichert(m)) for m in el.pruefung.meldungen]


@app.put("/api/projekte/{slug}/inhalt")
async def inhalt_speichern(slug: str, request: Request):
    p = projekt(slug)
    if JOBS.laufend(slug):
        raise HTTPException(409, tx("Auftrag läuft noch"))
    try:
        roh = json.loads(await request.body())
        neu = Dokument.model_validate(roh)
    except json.JSONDecodeError as e:
        raise HTTPException(400, {"fehler": [tx("Kein gültiges JSON: {grund}", grund=str(e))]})
    except ValidationError as e:
        raise HTTPException(400, {"fehler": [f"{'.'.join(str(x) for x in f['loc'])}: {f['msg']}" for f in e.errors()]})

    def speichern():
        alt = elemente(p.inhalt())
        ids_vergeben(neu)
        geaendert = set()
        for i, el in elemente(neu).items():
            vorher = alt.get(i)
            sig = lambda x: x.model_dump_json(exclude={"pruefung", "gesperrt"})  # noqa: E731
            if vorher is None or sig(vorher) != sig(el):
                el.gesperrt = True
                geaendert.add(i)
            else:
                el.pruefung = vorher.pruefung   # aus der Datei, nicht aus der (übersetzten) Anzeige
        p.inhalt_speichern(neu)
        z = Pipeline(p).pruefen_bauen(geaendert)
        # Vom Nutzer geänderte Elemente bleiben gesperrt, auch wenn sie nicht „ok“ sind
        doc = p.inhalt()
        for i, el in elemente(doc).items():
            if i in geaendert:
                el.gesperrt = True
        p.inhalt_speichern(doc)
        return {"geaendert": sorted(geaendert), **z}

    return await asyncio.to_thread(speichern)


@app.delete("/api/projekte/{slug}/elemente/{id_}")
def element_loeschen(slug: str, id_: str):
    p = projekt(slug)
    if JOBS.laufend(slug):
        raise HTTPException(409, tx("Auftrag läuft noch"))
    doc = p.inhalt()
    try:
        loeschen(doc, id_)
    except KeyError:
        raise HTTPException(404, tx("Element nicht gefunden"))
    p.inhalt_speichern(doc)
    Pipeline(p).bauen(doc)
    return {"ok": True}


@app.get("/api/projekte/{slug}/elemente/{id_}")
def element(slug: str, id_: str):
    p = projekt(slug)
    try:
        art, el, _, _ = finden(p.inhalt(), id_)
    except KeyError:
        raise HTTPException(404)
    _meldungen_uebersetzen([el])
    return {"art": art, "element": json.loads(el.model_dump_json())}


# ---------------------------------------------------------------- Seite / Export

@app.get("/api/projekte/{slug}/seite")
def seite(slug: str, vorschau: bool = False):
    """Die Lernseite. Sie kann aus einem Import stammen, ihr Skript soll also nicht an die App kommen: In der Vorschau hat
    sie einen eigenen, leeren Ursprung, im eigenen Fenster trennt COOP sie von jedem Fenster der App, das sie öffnet."""
    p = projekt(slug)
    if not p.ausgabe.exists():
        return HTMLResponse(f"<p style='font:16px system-ui;padding:20px'>{sprache.t('Noch keine Seite gebaut.')}</p>")
    if not JOBS.laufend(slug):
        seite_auffrischen(p)
    schutz = {"Content-Security-Policy": f"{RAHMEN_UND_BILDER}; {ABGESCHOTTET}"} if vorschau else {"Cross-Origin-Opener-Policy": "same-origin"}
    return HTMLResponse(p.ausgabe.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store", **schutz})


FORTSCHRITT_MAX = 500_000   # Zeichen; eine große Lernseite braucht wenige Tausend


@app.get("/api/fortschritt")
def fortschritt_lesen():
    """Gesicherter Übungsfortschritt je Projekt, `null` ohne Sicherung (ui/fortschritt.js)."""
    aus = {}
    for p in Projekt.alle():
        try:
            d = json.loads((p.ordner / "fortschritt.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
        aus[p.slug] = d if isinstance(d, dict) else None
    return aus


@app.put("/api/projekte/{slug}/fortschritt")
def fortschritt_speichern(slug: str, daten: dict):
    p = projekt(slug)
    text = json.dumps(daten, ensure_ascii=False)
    if len(text) > FORTSCHRITT_MAX:
        raise HTTPException(413, tx("Der Fortschritt ist zu groß"))
    atomar_schreiben(p.ordner / "fortschritt.json", text)
    return {"ok": True}


@app.get("/api/projekte/{slug}/download")
def download(slug: str):
    p = projekt(slug)
    if not p.ausgabe.exists():
        raise HTTPException(404, tx("Noch keine Seite gebaut"))
    if not JOBS.laufend(slug):
        seite_auffrischen(p)
    return FileResponse(p.ausgabe, filename=p.dateiname, media_type="text/html")


def _pages_aktiv():
    if not laden()["pages"].get("aktiv"):
        raise HTTPException(404, tx("GitHub-Pages-Export ist in dieser Version nicht aktiv ([pages] aktiv = true)"))


@app.get("/api/projekte/{slug}/pages")
def pages_info(slug: str):
    _pages_aktiv()
    p = projekt(slug)
    try:
        return {"ok": True, **export.vorschau(p), "status": p.meta().pages.model_dump()}
    except export.ExportFehler as e:
        return {"ok": False, "fehler": sprache.roh(e), "status": p.meta().pages.model_dump()}


class PagesAuftrag(BaseModel):
    bestaetigt: bool = False


@app.post("/api/projekte/{slug}/pages")
def pages_veroeffentlichen(slug: str, auftrag: PagesAuftrag):
    _pages_aktiv()
    p = projekt(slug)
    if not auftrag.bestaetigt:
        raise HTTPException(400, tx("Veröffentlichen muss ausdrücklich bestätigt werden"))
    try:
        return {"url": export.veroeffentlichen(p)}
    except export.ExportFehler as e:
        raise HTTPException(400, sprache.roh(e))


# ---------------------------------------------------------------- Modelle / Einstellungen

@app.get("/api/faecher")
def faecher_liste():
    """Aktive Fächer, eigene Fächer, „Allgemein“ und Fächer mit Projekten (auch abgewählte), nach Name."""
    aktiv, zahlen = set(faecherwahl.aktiv()), faecherwahl.projektzahlen()
    eigene = [e.key for e in faecherwahl.laden().eigene]
    keys = [k for k in faecher.FAECHER if k in aktiv or zahlen[k]] + eigene
    alle = [{**faecher.als_dict(k, faecher.fach(k)), "aktiv": k in aktiv, "eigen": k in eigene, "projekte": zahlen[k]}
            for k in keys]
    return sorted(alle, key=lambda f: (f["key"] == faecher.ALLGEMEIN, projektliste.name_schluessel(sprache.t(f["name"])), f["key"]))


@app.get("/api/faecher/katalog")
def faecher_katalog():
    k = faecher.laden()
    return {"schulformen": [{"key": s.key, "name": s.name, "fachrichtungen": [{"key": r, "name": n} for r, n in s.fachrichtungen]}
                            for s in k.schulformen.values()],
            "bereiche": [{"key": b, "name": n} for b, n in k.bereiche.items()],
            "faecher": faecher.liste(), "vorauswahl": k.vorauswahl,
            "profile": [{"key": p, "name": x.name, "beschreibung": x.beschreibung} for p, x in faecher.PROFILE.items()],
            "fehler": faecher.katalog_fehler()}


class FaecherAuswahl(BaseModel):
    schulform: str | None = None
    fachrichtung: str | None = None
    aktiv: list[str]


class EigenesFachNeu(BaseModel):
    name: str
    kurz: str = ""
    profil: str = "wissen"


class EigenesFachAenderung(BaseModel):
    name: str | None = None
    kurz: str | None = None
    profil: str | None = None


@app.get("/api/faecher/auswahl")
def faecher_auswahl():
    w = faecherwahl.laden()
    return {"gesehen": w.gesehen, "schulform": w.schulform, "fachrichtung": w.fachrichtung, "aktiv": w.aktiv,
            "eigene": w.eigene, "standard": faecherwahl.STANDARD, "meldung": faecherwahl.meldung()}


@app.put("/api/faecher/auswahl", dependencies=[Depends(schreibschutz)])
def faecher_auswahl_setzen(daten: FaecherAuswahl):
    try:
        faecherwahl.setzen(daten.schulform, daten.fachrichtung, daten.aktiv)
    except faecherwahl.WahlFehler as e:
        raise HTTPException(400, sprache.roh(e))
    return faecher_auswahl()


@app.post("/api/faecher/auswahl/spaeter", dependencies=[Depends(schreibschutz)])
def faecher_auswahl_spaeter():
    faecherwahl.spaeter()
    return faecher_auswahl()


@app.post("/api/faecher/auswahl/zuruecksetzen", dependencies=[Depends(schreibschutz)])
def faecher_auswahl_zuruecksetzen():
    faecherwahl.zuruecksetzen()
    return faecher_auswahl()


@app.post("/api/faecher/eigene", status_code=201, dependencies=[Depends(schreibschutz)])
def eigenes_fach_neu(daten: EigenesFachNeu):
    try:
        return faecherwahl.eigenes_anlegen(daten.name, daten.kurz, daten.profil)
    except faecherwahl.WahlFehler as e:
        raise HTTPException(400, sprache.roh(e))


@app.patch("/api/faecher/eigene/{key}", dependencies=[Depends(schreibschutz)])
def eigenes_fach_aendern(key: str, daten: EigenesFachAenderung):
    try:
        return faecherwahl.eigenes_aendern(key, daten.name, daten.kurz, daten.profil)
    except faecherwahl.FachUnbekannt:
        raise HTTPException(404, tx("Dieses eigene Fach gibt es nicht."))
    except faecherwahl.WahlFehler as e:
        raise HTTPException(400, sprache.roh(e))


@app.delete("/api/faecher/eigene/{key}", status_code=204, dependencies=[Depends(schreibschutz)])
def eigenes_fach_loeschen(key: str):
    try:
        faecherwahl.eigenes_loeschen(key)
    except faecherwahl.FachUnbekannt:
        raise HTTPException(404, tx("Dieses eigene Fach gibt es nicht."))
    except faecherwahl.HatProjekte as e:   # die Oberfläche bietet dann „Ausblenden“ an
        text = (sprache.t("In diesem Fach gibt es 1 Projekt. Du kannst es nur ausblenden.") if e.anzahl == 1 else
                sprache.t("In diesem Fach gibt es {anzahl} Projekte. Du kannst es nur ausblenden.", anzahl=e.anzahl))
        return Response(json.dumps({"detail": text, "projekte": e.anzahl}, ensure_ascii=False), status_code=409,
                        media_type="application/json")


def _port_der_anfrage(request: Request) -> int | None:
    server = request.scope.get("server")
    return server[1] if server and server[1] else None


@app.get("/api/einstellungen")
def einstellungen_lesen(request: Request):
    """Werte, Register, Auswahllisten und Info für die Einstellungsseite (ohne Schlüssel, `host` und Adressen)."""
    return einstellungen.stand(_port_der_anfrage(request))


@app.patch("/api/einstellungen", dependencies=[Depends(schreibschutz)])
def einstellungen_aendern(patch: dict, request: Request):
    """Einstellungen aus dem Register ändern, alles oder nichts (contracts/api.md)."""
    try:
        einstellungen.aendern(patch)
    except einstellungen.EinstellungFehler as e:
        raise HTTPException(e.status, sprache.roh(e))
    return einstellungen.stand(_port_der_anfrage(request))


@app.post("/api/einstellungen/ordner_oeffnen", dependencies=[Depends(schreibschutz)])
def projektordner_oeffnen():
    try:
        einstellungen.ordner_oeffnen()
    except einstellungen.EinstellungFehler as e:
        raise HTTPException(e.status, sprache.roh(e))
    return {"ok": True}


class HinweisBestaetigung(BaseModel):
    kennung: str
    version: int


@app.get("/api/hinweise")
def hinweise_lesen():
    return hinweise.stand()


@app.post("/api/hinweise/bestaetigen", dependencies=[Depends(schreibschutz)])
def hinweis_bestaetigen(daten: HinweisBestaetigung):
    try:
        hinweise.bestaetigen(daten.kennung, daten.version)
    except KeyError:
        raise HTTPException(404, tx("Diesen Hinweis gibt es nicht"))
    except ValueError as e:
        raise HTTPException(409, sprache.roh(e))
    return {"ok": True}


@app.post("/api/hinweise/tour", dependencies=[Depends(schreibschutz)])
def hinweise_tour_gesehen():
    hinweise.tour_gesehen()
    return {"ok": True}


class StandardModell(BaseModel):
    standard: str


@app.get("/api/ki")
def ki_status():
    """Für den Schalter in der Kopfzeile: Standard-Modell, ob ein Gemini-Schlüssel da ist und die API-Profile
    (ohne Adresse und Schlüssel: die Adresse kann Zugangsdaten enthalten) und die CLI-Profile (Abo-Programme, ohne Pfade)."""
    from .modelle.gemini import schluessel
    cfg = laden()
    module = funktionen.aktive(cfg)
    return {"standard": cfg["modell"]["standard"], "auswahl": list(cfg["modell"].get("auswahl") or [cfg["modell"]["standard"]]),
            "gemini_schluessel": bool(schluessel()),
            "api_profile": [{"ki": f"api:{p.kennung}", "kennung": p.kennung, "name": p.name, "vorlage": p.vorlage,
                             "modell": p.modell, "bereit": api_profile.bereit(p.kennung)} for p in api_profile.alle()],
            "cli_profile": [{"ki": f"cli:{p.kennung}", "kennung": p.kennung, "name": p.name, "vorlage": p.vorlage,
                             "modell": p.modell, "bereit": cli_profile.bereit(p.kennung)} for p in cli_profile.alle()],
            "anbieter": "anbieter" in module, "pages": bool(cfg["pages"].get("aktiv")),
            "funktionen": dict(cfg["funktionen"]), "module": module}


KI_NAMEN = einstellungen.KI_NAMEN


def _ki_pruefen(ki: str) -> None:
    """400, wenn `ki` keine wählbare KI ist: bekannt, bei API-Profilen vorhanden und mit Schlüssel, bei CLI-Profilen
    vorhanden und mit gefundenem Programm."""
    try:
        einstellungen.ki_pruefen(ki, eingerichtet=False)
    except ValueError as e:
        raise HTTPException(400, sprache.roh(e))


@app.put("/api/ki")
def ki_setzen(daten: StandardModell):
    """Standard-Modell für neue Projekte in config.toml schreiben (nur die Zeile im Abschnitt [modell])."""
    try:
        einstellungen.aendern({"modell.standard": daten.standard})
    except einstellungen.EinstellungFehler as e:
        raise HTTPException(e.status, sprache.roh(e))
    return ki_status()


@app.post("/api/modelle/{name}/test")
def modell_test(name: str):
    try:
        m = waehlen(name)
        antwort = m.text("Antworte nur mit dem Wort OK.", [])
        return {"ok": True, "antwort": antwort[:200]}
    except (ModellFehler, ValueError) as e:
        f = fehlertexte.einordnen(e, name)
        # Der Originaltext könnte Geheimes enthalten: nur bei Claude, nur bei Unbekanntem und bereinigt
        if f.art == "unbekannt" and name == "claude_code":
            return {"ok": False, "fehler": tx("{titel} Meldung: {text}", titel=f.titel, text=fehlertexte.ohne_geheimes(f.original))}
        return {"ok": False, "fehler": f.titel}


@app.exception_handler(hinweise.HinweisFehlt)
async def hinweis_fehlt(request: Request, exc: hinweise.HinweisFehlt):
    """409 mit der Kennung des fehlenden Hinweises (der HTTPException-Handler kennt nur `detail`)."""
    return Response(json.dumps({"detail": sprache.t("Bitte lies zuerst den Hinweis."), "hinweis": exc.kennung}, ensure_ascii=False),
                    status_code=409, media_type="application/json")


@app.exception_handler(HTTPException)
async def http_fehler(request: Request, exc: HTTPException):
    return Response(json.dumps({"detail": sprache.uebersetzt(exc.detail)}, ensure_ascii=False), status_code=exc.status_code,
                    media_type="application/json")


__all__ = ["app", "Path"]
