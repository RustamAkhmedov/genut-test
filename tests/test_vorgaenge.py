"""Vorgänge (Job/Jobs in genut/server.py): Zustände, Ereignisse, Prozent, Abbruch, Protokoll."""
import json
import os
import random
import threading
import time
from pathlib import Path

import pytest

from genut.modelle.base import ModellFehler
from genut.modelle.lauf import Abgebrochen, aktuell
from genut.projekt import Projekt
from genut.server import Job, Jobs
from genut.vorgang import PLAENE

ENDE = {"fertig", "fehler", "abgebrochen"}


def _ende(job: Job, timeout: float = 10) -> Job:
    with job.bedingung:
        assert job.bedingung.wait_for(lambda: job.fertig, timeout), "Vorgang endet nicht"
    return job


def _typen(job: Job) -> list[str]:
    return [e["typ"] for e in job.events]


def _ende_ereignisse(job: Job) -> list[dict]:
    return [e for e in job.events if e["typ"] in ENDE]


@pytest.fixture
def projekt(projekte):
    return Projekt.anlegen("Chemie", modell="gemini")


def _plan(job, art="generieren", n=0):
    job.emit("plan", schritte=PLAENE[art](n))


def _inhalt_aendern(p: Projekt, titel: str = "Neu") -> None:
    doc = p.inhalt()
    doc.projekt.titel = titel
    p.inhalt_speichern(doc)


# ---------------------------------------------------------------- ohne Projekt

def test_job_ohne_projekt_anlegbar(projekte):
    job = Job("x", "generieren")
    assert job.zustand == "laeuft" and not job.fertig and job.ende_t is None
    assert job.lebenszeichen is None and job.schritte == [] and job.prozent() == 0
    job.emit("log", text="hallo")
    assert job.events[0]["typ"] == "log" and isinstance(job.events[0]["t"], float)
    assert not projekte.exists()  # weder Projektordner noch Protokoll angelegt


# ---------------------------------------------------------------- Zustandsmaschine

def test_fertig_mit_verbrauch(projekt):
    def fn(job):
        _plan(job)
        for nr in range(3):
            job.emit("schritt", nr=nr, zustand="laeuft")
            if nr == 0:
                aktuell().verbrauch(100, 50)
                aktuell().verbrauch(None, 7)
            job.emit("schritt", nr=nr, zustand="fertig")
        return {"neu": 3}

    job = _ende(Jobs().starten(projekt.slug, "generieren", fn))
    assert job.zustand == "fertig" and job.prozent() == 100
    assert _typen(job)[0] == "plan" and _typen(job)[-1] == "fertig"
    fertig = job.events[-1]
    assert fertig["ergebnis"] == {"neu": 3} and fertig["text"] == "Fertig"
    assert fertig["verbrauch"] == {"eingabe": 100, "ausgabe": 57, "aufrufe": 2}
    assert [(e["eingabe"], e["ausgabe"]) for e in job.events if e["typ"] == "verbrauch"] == [(100, 50), (None, 7)]
    assert job.ende_t == fertig["t"]
    assert all(e["t"] <= f["t"] for e, f in zip(job.events, job.events[1:]))


def test_modellfehler_wird_verstaendlich(projekt):
    def fn(job):
        _plan(job)
        job.emit("schritt", nr=0, zustand="laeuft")
        raise ModellFehler("Gemini: 429 PerDay", art="tageslimit")

    job = _ende(Jobs().starten(projekt.slug, "generieren", fn))
    assert job.zustand == "fehler"
    assert _typen(job)[-2:] == ["schritt", "fehler"]
    assert job.events[-2]["nr"] == 0 and job.events[-2]["zustand"] == "fehler"
    f = job.events[-1]
    assert f["fehler_art"] == "tageslimit"
    assert f["titel"] == f["text"] == "Das Tageslimit von Gemini ist erreicht."
    assert f["tipp"] and f["original"] == "Gemini: 429 PerDay" and f["trace"] is None
    assert job.schritte[0]["zustand"] == "fehler"


def test_unerwarteter_fehler_mit_programmstelle(projekt):
    def fn(job):
        raise RuntimeError("kaputt")

    job = _ende(Jobs().starten(projekt.slug, "pruefen_bauen", fn))
    f = job.events[-1]
    assert job.zustand == "fehler" and f["typ"] == "fehler" and f["fehler_art"] == "unbekannt"
    assert "RuntimeError" in f["trace"] and f["original"] == "kaputt"


def test_eingabefehler_ohne_programmstelle(projekt):
    def fn(job):
        raise ValueError("Keine kontrollierten Fotos")

    job = _ende(Jobs().starten(projekt.slug, "generieren", fn))
    f = job.events[-1]
    assert f["fehler_art"] == "eingabe" and f["titel"] == "Keine kontrollierten Fotos" and f["trace"] is None


def test_abgebrochen_ohne_abbruchwunsch_ist_fehler(projekt):
    def fn(job):
        raise Abgebrochen()

    job = _ende(Jobs().starten(projekt.slug, "generieren", fn))
    assert job.zustand == "fehler" and job.events[-1]["typ"] == "fehler" and job.events[-1]["trace"]


def test_abbrechen_generieren_stellt_alles_her(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    vorher = p.inhalt_pfad.read_bytes()
    begonnen = threading.Event()

    def fn(job):
        _plan(job)
        job.emit("schritt", nr=0, zustand="laeuft")
        _inhalt_aendern(p)
        begonnen.set()
        while True:
            aktuell().warten(0.05, "Gemini ist ausgelastet, neuer Versuch in 30 s")

    job = Jobs().starten(p.slug, "generieren", fn)
    assert begonnen.wait(5)
    assert job.abbrechen() in ("laeuft", "abgebrochen")
    _ende(job)
    assert job.zustand == "abgebrochen"
    assert _typen(job)[-2:] == ["schritt", "abgebrochen"]
    assert job.events[-2] == {**job.events[-2], "nr": 0, "zustand": "abgebrochen"}
    assert job.events[-1]["erhalten"] == "Es wurde nichts verändert."
    assert p.inhalt_pfad.read_bytes() == vorher
    warten = [e for e in job.events if e["typ"] == "detail"]
    assert warten and warten[0]["art"] == "warten" and warten[0]["nr"] == 0


def test_abbrechen_transkribieren_behaelt_fertige_fotos(projekt):
    begonnen = threading.Event()

    def fn(job):
        _plan(job, "transkribieren", 3)
        for nr in range(2):
            job.emit("schritt", nr=nr, zustand="laeuft")
            projekt.transkript_speichern(f"00{nr + 1}.jpg", "# Text")
            job.emit("schritt", nr=nr, zustand="fertig")
        job.emit("schritt", nr=2, zustand="laeuft")
        begonnen.set()
        while True:
            aktuell().pruefen()
            time.sleep(0.02)

    job = Jobs().starten(projekt.slug, "transkribieren", fn)
    assert begonnen.wait(5)
    job.abbrechen()
    _ende(job)
    assert job.zustand == "abgebrochen" and job.events[-1]["erhalten"] == "2 von 3 Fotos gelesen"
    assert projekt.transkript("001.jpg") and projekt.transkript("002.jpg")  # keine Sicherung beim Transkribieren
    assert [s["zustand"] for s in job.schritte] == ["fertig", "fertig", "abgebrochen"]


def test_abbrechen_nach_dem_ende_aendert_nichts(projekt):
    job = _ende(Jobs().starten(projekt.slug, "generieren", lambda job: {"ok": True}))
    anzahl = len(job.events)
    assert job.abbrechen() == "fertig"
    assert job.abbrechen() == "fertig"
    assert not job.lauf.abbruch.is_set() and job.zustand == "fertig" and len(job.events) == anzahl


def test_abbruch_waehrend_letztem_schritt_ohne_ki_verwirft_ergebnis(projekt_mit_inhalt):
    """FR-015: Der Schritt ohne KI läuft zu Ende, sein Ergebnis wird trotzdem verworfen."""
    p = projekt_mit_inhalt
    vorher = p.inhalt_pfad.read_bytes()
    am_ende, weiter = threading.Event(), threading.Event()

    def fn(job):
        _plan(job, "pruefen_bauen")
        job.emit("schritt", nr=0, zustand="laeuft")
        job.emit("schritt", nr=0, zustand="fertig")
        job.emit("schritt", nr=1, zustand="laeuft")
        _inhalt_aendern(p)  # „Lernseite bauen“ prüft nicht auf Abbruch
        am_ende.set()
        assert weiter.wait(5)
        job.emit("schritt", nr=1, zustand="fertig")
        return {"ok": True}

    job = Jobs().starten(p.slug, "pruefen_bauen", fn)
    assert am_ende.wait(5)
    assert job.abbrechen() == "laeuft"
    weiter.set()
    _ende(job)
    assert job.zustand == "abgebrochen" and len(_ende_ereignisse(job)) == 1
    assert p.inhalt_pfad.read_bytes() == vorher


def test_rennen_abbruch_beim_fertigwerden_genau_ein_endzustand(projekt_mit_inhalt):
    """US3-5: eindeutig fertig oder abgebrochen, nie halb."""
    p = projekt_mit_inhalt
    jobs = Jobs()
    gesehen = set()
    for i in range(40):
        vorher = p.inhalt_pfad.read_bytes()
        los = threading.Barrier(2)

        def fn(job, i=i):
            _plan(job, "pruefen_bauen")
            job.emit("schritt", nr=0, zustand="laeuft")
            _inhalt_aendern(p, f"Lauf {i}")
            los.wait(5)
            time.sleep(random.random() * 0.002)
            job.emit("schritt", nr=0, zustand="fertig")
            return {"ok": True}

        job = jobs.starten(p.slug, "pruefen_bauen", fn)
        los.wait(5)
        time.sleep(random.random() * 0.002)
        antwort = job.abbrechen()
        _ende(job)
        assert antwort in ("laeuft", "fertig")
        enden = _ende_ereignisse(job)
        assert len(enden) == 1 and enden[0]["typ"] == job.zustand and enden[0] is job.events[-1]
        gesehen.add(job.zustand)
        if job.zustand == "abgebrochen":
            assert p.inhalt_pfad.read_bytes() == vorher
        else:
            assert job.zustand == "fertig" and p.inhalt().projekt.titel == f"Lauf {i}"
        assert job.abbrechen() == job.zustand
    assert gesehen <= {"fertig", "abgebrochen"}


def test_zweiter_start_im_selben_projekt_409(projekt):
    from fastapi import HTTPException

    halt = threading.Event()
    jobs = Jobs()
    job = jobs.starten(projekt.slug, "generieren", lambda job: halt.wait(5))
    try:
        with pytest.raises(HTTPException) as e:
            jobs.starten(projekt.slug, "generieren", lambda job: None)
        assert e.value.status_code == 409
    finally:
        halt.set()
        _ende(job)
    assert jobs.laufend(projekt.slug) is None


# ---------------------------------------------------------------- Prozent, Lebenszeichen, Rückmeldungen

def test_prozent_monoton():
    job = Job("x", "generieren")
    werte = [job.prozent()]
    _plan(job)
    for nr, ende in ((0, "fertig"), (1, "uebersprungen"), (2, "fertig")):
        job.emit("schritt", nr=nr, zustand="laeuft")
        werte.append(job.prozent())
        job.emit("detail", nr=nr, text="Korrekturrunde 1: 2 Elemente", art="info")
        werte.append(job.prozent())
        job.emit("schritt", nr=nr, zustand=ende)
        werte.append(job.prozent())
    assert werte == sorted(werte)
    assert werte[0] == 0 and werte[3] == 60 and werte[6] == 90 and werte[-1] == 100


def test_prozent_transkribieren():
    job = Job("x", "transkribieren")
    _plan(job, "transkribieren", 8)
    for nr in range(3):
        job.emit("schritt", nr=nr, zustand="laeuft")
        job.emit("schritt", nr=nr, zustand="fertig")
    assert job.prozent() == 38 and job.erhalten() == "3 von 8 Fotos gelesen"
    assert Job("y", "generieren").erhalten() == "Es wurde nichts verändert."


def test_lebenszeichen_hinweis_verbrauch():
    job = Job("x", "generieren")
    _plan(job)
    job.emit("schritt", nr=0, zustand="laeuft")
    job.lauf.lebenszeichen("Claude arbeitet")
    assert job.lebenszeichen["text"] == "Claude arbeitet" and isinstance(job.lebenszeichen["t"], float)
    assert all(e["typ"] != "lebenszeichen" for e in job.events)  # nicht gespeichert
    job.lauf.hinweis("Gemini ist ausgelastet, neuer Versuch in 30 s")
    assert job.events[-1] == {**job.events[-1], "typ": "detail", "nr": 0, "art": "warten"}
    assert job.schritte[0]["details"][0]["art"] == "warten"
    job.lauf.verbrauch(10, None)
    assert job.events[-1]["typ"] == "verbrauch" and job.verbrauch == {"eingabe": 10, "ausgabe": 0, "aufrufe": 1}
    job.emit("schritt", nr=0, zustand="fertig")
    job.emit("schritt", nr=1, zustand="laeuft")
    assert job.lebenszeichen is None  # jeder neue Schritt beginnt ohne Lebenszeichen
    job.emit("schritt", nr=1, zustand="laeuft", text="Inhalte prüfen (2. Durchgang)")
    assert job.schritte[1]["text"] == "Inhalte prüfen (2. Durchgang)"


def test_aufraeumen_nach_einer_stunde(projekt):
    jobs = Jobs()
    alt = _ende(jobs.starten(projekt.slug, "generieren", lambda job: None))
    alt.start -= 3601 + (alt.ende_t or 0)
    neu = Job(projekt.slug, "generieren")
    neu.zustand, neu.ende_t = "fertig", 0.0
    jobs.jobs[neu.id] = neu
    jobs.aufraeumen()
    assert alt.id not in jobs.jobs and neu.id in jobs.jobs
    assert 0 <= neu.vor_s() <= 1


# ---------------------------------------------------------------- Protokoll

def test_protokoll_erst_beim_ersten_ereignis_und_geschwaerzt(projekt, monkeypatch):
    geheim = "geheimer-wert-1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", geheim)
    halt = threading.Event()
    angefangen = threading.Event()

    def fn(job):
        angefangen.wait(5)
        _plan(job)
        job.emit("schritt", nr=0, zustand="laeuft")
        job.emit("log", text=f"anreichern: Schlüssel {geheim} und AIza{'x' * 35}")
        job.lauf.hinweis(f"Warte ({geheim})")
        job.lauf.lebenszeichen(f"lebt {geheim}")
        aktuell().verbrauch(18234, 9120)
        job.emit("pruefung", id="b-12", status="fehler", meldungen=[geheim], text=f"b-12: fehler – {geheim}")
        halt.wait(5)
        raise ModellFehler(f"Gemini: Schlüssel {geheim} ungültig", art="schluessel_ungueltig")

    job = Jobs().starten(projekt.slug, "generieren", fn)
    assert not job.protokoll_pfad.exists()  # erst beim ersten Ereignis
    angefangen.set()
    halt.set()
    _ende(job)
    pfad = job.protokoll_pfad
    assert pfad.parent == projekt.ordner / "logs" / "vorgaenge" and pfad.name.endswith("-generieren.txt")
    text = pfad.read_text(encoding="utf-8")
    assert geheim not in text and "AIza" not in text and "***" in text
    assert geheim not in repr(job.events) and geheim not in job.lebenszeichen["text"]
    zeilen = text.splitlines()
    assert zeilen[0].startswith("genUt ") and "Vorgang: Generieren · Projekt: chemie" in zeilen[0]
    assert zeilen[1].startswith("Start: ") and "KI: gemini" in zeilen[1]
    assert "Schritt 1/3: Inhalte erzeugen" in text
    assert "Verbrauch: 18234 Eingabe-Tokens, 9120 Ausgabe-Tokens" in text
    assert "  b-12: fehler – ***" in text
    assert "Fehler (schluessel_ungueltig): Gemini: Schlüssel *** ungültig" in text
    assert "✗ Inhalte erzeugen" in text
    assert zeilen[-1].startswith("Ende: fehler nach 0:0") and "18234 Eingabe, 9120 Ausgabe (1 Aufrufe)" in zeilen[-1]


# ---------------------------------------------------------------- HTTP-Routen (008 T012)

@pytest.fixture
def web(projekte):
    from fastapi.testclient import TestClient
    from genut.server import JOBS, app
    angelegt: list[str] = []

    class W:
        client = TestClient(app)

        @staticmethod
        def job(slug="chemie", art="generieren") -> Job:
            j = Job(slug, art)
            JOBS.jobs[j.id] = j
            angelegt.append(j.id)
            return j
    yield W
    for jid in angelegt:
        JOBS.jobs.pop(jid, None)


def _daten(text: str) -> list[dict]:
    import json
    return [json.loads(z[6:]) for z in text.split("\n\n") if z.startswith("data: ")]


def test_events_reihenfolge_und_wiederholbar(web):
    job = web.job()
    _plan(job)
    job.emit("schritt", nr=0, zustand="laeuft")
    job.emit("detail", nr=0, text="x", art="info")
    job.emit("schritt", nr=0, zustand="fertig")
    job.ende_fertig({"neu": 1})
    r1 = web.client.get(f"/api/jobs/{job.id}/events")
    assert r1.status_code == 200 and r1.headers["content-type"].startswith("text/event-stream")
    e1 = _daten(r1.text)
    assert e1[0]["typ"] == "hallo" and e1[0]["slug"] == "chemie" and e1[0]["art"] == "generieren"
    assert e1[0]["zustand"] == "fertig" and isinstance(e1[0]["t_jetzt"], float)
    assert [e["typ"] for e in e1[1:]] == ["plan", "schritt", "detail", "schritt", "fertig"]
    e2 = _daten(web.client.get(f"/api/jobs/{job.id}/events").text)
    assert e2[1:] == e1[1:]


def test_events_unbekannter_job_404(web):
    assert web.client.get("/api/jobs/gibtsnicht/events").status_code == 404


def test_events_lebenszeichen_kommt_an(web):
    job = web.job()
    _plan(job)
    job.emit("schritt", nr=0, zustand="laeuft")
    job._bei_lebenszeichen("Claude arbeitet")
    threading.Timer(0.5, job.ende_fertig, args=({},)).start()
    daten = _daten(web.client.get(f"/api/jobs/{job.id}/events").text)
    leben = [e for e in daten if e["typ"] == "lebenszeichen"]
    assert len(leben) == 1 and leben[0]["text"] == "Claude arbeitet" and "t" in leben[0]
    assert daten[-1]["typ"] == "fertig"


def test_abbrechen_route(web):
    job = web.job()
    assert web.client.post(f"/api/jobs/{job.id}/abbrechen").json() == {"zustand": "laeuft"}
    assert web.client.post(f"/api/jobs/{job.id}/abbrechen").json() == {"zustand": "laeuft"}  # idempotent
    assert job.lauf.abbruch.is_set()
    job.ende_abgebrochen()
    assert web.client.post(f"/api/jobs/{job.id}/abbrechen").json() == {"zustand": "abgebrochen"}
    assert web.client.post("/api/jobs/gibtsnicht/abbrechen").status_code == 404


def test_jobliste(web, projekt):
    laufend = web.job("chemie")
    _plan(laufend)
    laufend.emit("schritt", nr=0, zustand="fertig")
    alt = web.job("weg", "transkribieren")
    alt.ende_fertig({})
    alt.ende_t = alt.jetzt_t() - 700  # vor 700 s beendet: nicht mehr in der Liste
    neu = web.job("weg", "generieren")
    neu.ende_fertig({})
    liste = web.client.get("/api/jobs").json()
    ids = [j["id"] for j in liste]
    assert alt.id not in ids
    assert ids.index(neu.id) < ids.index(laufend.id)  # neueste zuerst
    z = next(j for j in liste if j["id"] == laufend.id)
    assert z == {"id": laufend.id, "slug": "chemie", "name": "Chemie", "art": "generieren",
                 "zustand": "laeuft", "prozent": 60, "vor_s": 0}
    n = next(j for j in liste if j["id"] == neu.id)
    assert n["name"] == "weg" and n["prozent"] == 100 and n["vor_s"] >= 0 and n["zustand"] == "fertig"


def test_protokoll_route(web, projekt):
    job = web.job("chemie")
    _plan(job)
    job.emit("schritt", nr=0, zustand="laeuft")
    r = web.client.get(f"/api/jobs/{job.id}/protokoll")
    assert r.status_code == 200 and r.headers["content-type"] == "text/plain; charset=utf-8"
    assert "Projekt: chemie" in r.text and "Schritt 1/" in r.text
    assert web.client.get("/api/jobs/gibtsnicht/protokoll").status_code == 404


def test_genut_version_aus_pyproject():
    import tomllib
    from genut.config import WURZEL
    from genut.vorgang import genut_version
    soll = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert genut_version() == soll


# ---------------------------------------------------------------- Ende zu Ende mit fake_claude.py (008 T018)

FAKE_CLAUDE = Path(__file__).parent / "fixtures" / ("fake_claude.cmd" if os.name == "nt" else "fake_claude.py")
FOTO = Path(__file__).parent / "fixtures" / "integral" / "fotos" / "001.jpg"
TEST_SCHLUESSEL = "AIza" + "TestSchluessel0123456789abcdefgh"


@pytest.fixture
def e2e(projekte, tmp_path, monkeypatch):
    """Projekt mit einem Foto, `claude` ist das Fake-Programm (per Konfiguration), Server per TestClient."""
    from fastapi.testclient import TestClient
    from genut import config
    from genut.pipeline import fotos_hinzufuegen
    from genut.server import JOBS, app

    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[claude_code]\nbefehl = "{FAKE_CLAUDE.as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    config.laden.cache_clear()
    for name in ("MODUS", "DAUER", "STDERR", "JSON"):
        monkeypatch.delenv(f"FAKE_CLAUDE_{name}", raising=False)
    monkeypatch.setenv("FAKE_CLAUDE_PIDS", str(tmp_path / "pids.txt"))
    p = Projekt.anlegen("Chemie", modell="claude_code")
    fotos_hinzufuegen(p, [("heft.jpg", FOTO.read_bytes())])

    class E:
        client = TestClient(app)
        projekt = p
        modus = staticmethod(lambda m: monkeypatch.setenv("FAKE_CLAUDE_MODUS", m))
        setze = staticmethod(monkeypatch.setenv)

        @classmethod
        def transkribieren(cls) -> tuple[list[dict], float, str]:
            start = time.monotonic()
            r = cls.client.post(f"/api/projekte/{p.slug}/jobs", json={"art": "transkribieren"})
            assert r.status_code == 200, r.text
            jid = r.json()["job_id"]
            ereignisse = _daten(cls.client.get(f"/api/jobs/{jid}/events").text)
            return ereignisse, time.monotonic() - start, jid
    yield E
    config.laden.cache_clear()
    for j in [j for j in JOBS.jobs.values() if j.slug == p.slug]:
        JOBS.jobs.pop(j.id, None)


def test_e2e_absturz_beim_transkribieren(e2e):
    e2e.modus("absturz")
    ereignisse, dauer, jid = e2e.transkribieren()
    assert dauer < 10  # SC-002
    ende = ereignisse[-1]
    assert ende["typ"] == "fehler" and ende["fehler_art"] == "unbekannt"  # Exit 1 ohne Ausgabe
    assert ende["titel"] == ende["text"] == "Etwas ist schiefgegangen." and ende["tipp"]
    assert "Exit 1" in ende["original"]
    assert ereignisse[-2] == {**ereignisse[-2], "nr": 0, "zustand": "fehler"}
    assert e2e.projekt.meta().fotos[0].status == "hochgeladen"  # nichts halb übernommen


def test_e2e_login_ist_nicht_angemeldet(e2e):
    e2e.modus("login")
    ereignisse, dauer, _ = e2e.transkribieren()
    ende = ereignisse[-1]
    assert dauer < 10
    assert ende["typ"] == "fehler" and ende["fehler_art"] == "nicht_angemeldet"
    assert ende["titel"] and ende["tipp"] and "Please run /login" in ende["original"]


def test_e2e_protokoll_ohne_schluessel(e2e, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SCHLUESSEL)
    e2e.modus("absturz")
    e2e.setze("FAKE_CLAUDE_STDERR", f"Fehler bei Anfrage mit GEMINI_API_KEY={TEST_SCHLUESSEL} und key={TEST_SCHLUESSEL}")
    ereignisse, _, jid = e2e.transkribieren()
    ende = ereignisse[-1]
    assert ende["fehler_art"] and TEST_SCHLUESSEL not in json.dumps(ereignisse)
    assert "***" in ende["original"]

    r = e2e.client.get(f"/api/jobs/{jid}/protokoll")
    assert r.status_code == 200
    dateien = list((e2e.projekt.ordner / "logs" / "vorgaenge").glob("*-transkribieren.txt"))
    assert len(dateien) == 1
    for text in (r.text, dateien[0].read_text(encoding="utf-8")):
        assert TEST_SCHLUESSEL not in text and "TestSchluessel" not in text
        assert "Projekt: chemie" in text and "Schritt 1/1" in text
        assert "✗" in text                       # fehlgeschlagener Schritt
        assert "Fehler bei Anfrage mit GEMINI_API_KEY=***" in text  # Originalfehler, geschwärzt
        assert "Ende: fehler" in text
    assert r.text == dateien[0].read_text(encoding="utf-8")


def test_e2e_abbruch_beendet_claude_prozess(e2e):
    """FR-015/SC-003 über die API: Abbruch während Claude arbeitet → binnen 5 s abgebrochen, Prozesse weg."""
    if os.name != "posix":
        pytest.skip("Prozessprüfung nur unter POSIX")
    pids = Path(os.environ["FAKE_CLAUDE_PIDS"])
    e2e.setze("FAKE_CLAUDE_DAUER", "60")
    r = e2e.client.post(f"/api/projekte/{e2e.projekt.slug}/jobs", json={"art": "transkribieren"})
    jid = r.json()["job_id"]
    frist = time.monotonic() + 10
    while not (pids.exists() and pids.read_text().split()) and time.monotonic() < frist:
        time.sleep(0.05)
    kind = int(pids.read_text().split()[0])
    start = time.monotonic()
    assert e2e.client.post(f"/api/jobs/{jid}/abbrechen").json() == {"zustand": "laeuft"}
    ereignisse = _daten(e2e.client.get(f"/api/jobs/{jid}/events").text)
    assert time.monotonic() - start < 5
    assert ereignisse[-1]["typ"] == "abgebrochen" and ereignisse[-1]["erhalten"] == "0 von 1 Fotos gelesen"
    assert ereignisse[-2] == {**ereignisse[-2], "typ": "schritt", "nr": 0, "zustand": "abgebrochen"}
    frist = time.monotonic() + 3
    while time.monotonic() < frist:
        try:
            os.kill(kind, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("Kindprozess von Claude läuft nach dem Abbruch weiter")
    assert e2e.projekt.meta().fotos[0].status == "hochgeladen"
    assert e2e.client.post(f"/api/jobs/{jid}/abbrechen").json() == {"zustand": "abgebrochen"}


# ---------------------------------------------------------------- Abbruch-Szenarien über die API (008 T019)

FIX_INHALT = Path(__file__).parent / "fixtures" / "integral" / "inhalt.json"


def _aufgabe(erwartet: str) -> dict:
    """Aufgabe zu Foto 001.jpg; mit erwartet = 4/3 schlägt die SymPy-Prüfung fehl (richtig ist 8/3)."""
    return {"art": "foto", "quelle": "foto", "foto": "001.jpg", "titel": "Fläche", "angabe_md": r"\(\int_0^2 x^2\,dx\)",
            "schritte": [{"titel": "Stammfunktion", "quelle": "ki",
                          "bloecke": [{"typ": "text", "quelle": "ki", "md": r"\(x^3/3\)"}]}],
            "ergebnis": {"md": erwartet, "check": {"art": "gleich", "ausdruck": "integrate(x**2, (x, 0, 2))",
                                                   "erwartet": erwartet}}}


class Regie:
    """Steuert Fake-Modell und Haltepunkte im Job-Thread.

    `halt = (ort, nr, wie)`: an der `nr`-ten Stelle `ort` (`prompt:<name>` kurz vor dem KI-Aufruf, `ki:<art>` im
    KI-Aufruf, `pruefe`, `rendern`) passiert je nach `wie`:
    - `waehrend`: wartet wie eine KI und respektiert `lauf.aktuell()` (Abbruch → `Abgebrochen` aus dem Aufruf),
    - `halt`: wartet, ohne auf Abbruch zu achten, und macht dann normal weiter (Schritt ohne KI bzw. Antwort schon da),
    - `fehler`: `ModellFehler` (Art `ueberlastet`), `absturz`: `RuntimeError`.
    """

    def __init__(self):
        self.halt: tuple[str, int, str] | None = None
        self.zaehler: dict[str, int] = {}
        self.da, self.weiter = threading.Event(), threading.Event()
        self.ki_aufrufe: list[str] = []
        self.gelesen: list[str] = []
        self.letzter_prompt = ""

    def zuruecksetzen(self, halt=None):
        self.halt, self.zaehler = halt, {}
        self.da.clear()
        self.weiter.clear()
        self.ki_aufrufe.clear()
        self.gelesen.clear()

    def stelle(self, ort: str) -> None:
        self.zaehler[ort] = self.zaehler.get(ort, 0) + 1
        if self.halt is None or self.halt[:2] != (ort, self.zaehler[ort]):
            return
        wie = self.halt[2]
        if wie == "fehler":
            raise ModellFehler("Fake: Modell überlastet (529)", art="ueberlastet")
        if wie == "absturz":
            raise RuntimeError("kaputt")
        self.da.set()
        while not self.weiter.wait(0.02):
            if wie == "waehrend":
                aktuell().pruefen()

    # Fake-Modell (Schnittstelle Modell)
    name = "fake"

    def text(self, prompt, bilder):
        self.ki_aufrufe.append("transkribieren")
        self.stelle("ki:transkribieren")
        self.gelesen.append(bilder[0].name)
        return f"# Transkript {bilder[0].name}"

    def json(self, prompt, schema, bilder):
        import re
        art = self.letzter_prompt
        if art == "anreichern" and "## Auftrag: Fehlende Inhalte nachliefern" in prompt:
            art = "nachfordern"
        self.ki_aufrufe.append(art)
        self.stelle(f"ki:{art}")
        if art == "anreichern":
            return {"neue_themen": [{"ref": "T1", "titel": "Fläche", "quelle": "foto",
                                     "bloecke": [{"typ": "formel", "quelle": "foto", "tex": r"\int_a^b f\,dx"}]}],
                    "neue_aufgaben": [{**_aufgabe("4/3"), "thema_ref": "T1"}],
                    "neue_karten": [{"thema_ref": "T1", "quelle": "ki", "vorne_md": "?", "hinten_md": "!"}]}
        if art == "nachfordern":
            return {}
        if art == "korrigieren":
            ids = re.findall(r"### aufgabe `([^`]+)`", prompt)
            return {"aufgaben": [{"id": i, "aufgabe": _aufgabe("8/3")} for i in ids]}
        if art == "block_neu":
            return {"aufgabe": _aufgabe("4/3")}
        raise AssertionError(f"unerwarteter KI-Aufruf {art}")


@pytest.fixture
def regie(projekte, monkeypatch):
    from fastapi.testclient import TestClient
    from genut import pipeline
    from genut.server import JOBS, app

    r = Regie()
    orig_prompt, orig_pruefe, orig_rendern = pipeline.prompt_laden, pipeline.pruefe, pipeline.rendern

    def prompt_laden(name, **werte):
        r.stelle(f"prompt:{name}")
        r.letzter_prompt = name
        return orig_prompt(name, **werte)

    def pruefe(*a, **k):
        ergebnis = orig_pruefe(*a, **k)
        r.stelle("pruefe")
        return ergebnis

    def rendern(*a, **k):
        info = orig_rendern(*a, **k)
        r.stelle("rendern")
        return info

    monkeypatch.setattr(pipeline, "waehlen", lambda name: r)
    monkeypatch.setattr(pipeline, "prompt_laden", prompt_laden)
    monkeypatch.setattr(pipeline, "pruefe", pruefe)
    monkeypatch.setattr(pipeline, "rendern", rendern)
    r.client = TestClient(app)
    yield r
    r.weiter.set()
    for j in list(JOBS.jobs.values()):
        if j.slug.startswith("chemie"):
            _ende(j)
            JOBS.jobs.pop(j.id, None)


def _projekt_mit_seite(n_fotos: int = 1) -> Projekt:
    """Projekt mit Foto 001.jpg (kontrolliert, mit Transkript), Inhalt, gebauter Seite und vollem Verlauf."""
    from genut.pipeline import Pipeline, fotos_hinzufuegen
    from genut.projekt import VERLAUF_MAX
    from genut.schema import Dokument
    p = Projekt.anlegen("Chemie", modell="gemini")
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", FOTO.read_bytes()) for i in range(n_fotos)])
    p.transkript_speichern("001.jpg", "# Heft\n\\(\\int_0^2 x^2\\,dx\\)")
    pl = Pipeline(p)
    pl.foto_status("001.jpg", "kontrolliert")
    p.inhalt_speichern(Dokument.model_validate_json(FIX_INHALT.read_text(encoding="utf-8")))
    pl.pruefen_bauen()
    verlauf = p.ordner / "verlauf"
    for i in range(VERLAUF_MAX - len(list(verlauf.glob("inhalt.*.json")))):
        (verlauf / f"inhalt.20000101-000000-{i:06d}.json").write_text(f'{{"alt": {i}}}', encoding="utf-8")
    assert p.ausgabe.exists() and p.meta().letzter_build
    return p


def _stand(p: Projekt) -> dict:
    """Alles, was nach Abbruch oder Fehler bytegleich sein muss (SC-004)."""
    def b(pfad: Path):
        return pfad.read_bytes() if pfad.exists() else None
    verlauf = p.ordner / "verlauf"
    return {"inhalt": b(p.inhalt_pfad), "seite": b(p.ausgabe), "projekt": b(p.ordner / "projekt.json"),
            "foto_status": {f.datei: f.status for f in p.meta().fotos}, "letzter_build": p.meta().letzter_build,
            "verlauf": {f.name: f.read_bytes() for f in sorted(verlauf.iterdir())},
            "transkripte": {f.name: f.read_bytes() for f in sorted(p.transkripte.glob("*.md"))}}


AUFTRAG = {"generieren": {"art": "generieren"}, "ergaenzen": {"art": "ergaenzen", "hinweis": "Flächen fehlen"},
           "block_neu": {"art": "block_neu", "id": "a-00000001", "hinweis": ""},
           "pruefen_bauen": {"art": "pruefen_bauen"}}


def _starten(regie: Regie, p: Projekt, auftrag: dict) -> Job:
    from genut.server import JOBS
    r = regie.client.post(f"/api/projekte/{p.slug}/jobs", json=auftrag)
    assert r.status_code == 200, r.text
    return JOBS.jobs[r.json()["job_id"]]


def _abbrechen(regie: Regie, job: Job) -> float:
    """Wartet auf den Haltepunkt, bricht über die API ab und lässt einen nicht abbrechbaren Halt weiterlaufen.
    Liefert die Sekunden vom Abbrechen bis zum Endzustand."""
    assert regie.da.wait(10), f"Haltepunkt {regie.halt} nicht erreicht: {[e['typ'] for e in job.events][-5:]}"
    start = time.monotonic()
    assert regie.client.post(f"/api/jobs/{job.id}/abbrechen").json() == {"zustand": "laeuft"}
    if regie.halt[2] == "halt":
        regie.weiter.set()
    _ende(job, 20)
    return time.monotonic() - start


def _schritt_enden(job: Job) -> list[tuple[int, str]]:
    return [(e["nr"], e["zustand"]) for e in job.events
            if e["typ"] == "schritt" and e["zustand"] in ("abgebrochen", "fehler")]


# (Vorgangsart, Ort, n-tes Mal, wie, Schritt beim Abbruch oder None, nicht mehr gerufen)
ABBRUCH = [
    pytest.param("generieren", "prompt:anreichern", 1, "halt", 0, "ki:anreichern", id="generieren-vor-ki"),
    pytest.param("generieren", "ki:anreichern", 1, "waehrend", 0, None, id="generieren-waehrend-ki"),
    pytest.param("generieren", "ki:anreichern", 1, "halt", 0, "ki:nachfordern", id="generieren-nach-ki"),
    pytest.param("generieren", "ki:nachfordern", 1, "waehrend", 0, None, id="generieren-waehrend-nachfordern"),
    pytest.param("generieren", "pruefe", 1, "halt", 1, "ki:korrigieren", id="generieren-vor-korrektur"),
    pytest.param("generieren", "ki:korrigieren", 1, "waehrend", 1, None, id="generieren-waehrend-korrektur"),
    pytest.param("generieren", "ki:korrigieren", 1, "halt", 2, "rendern", id="generieren-nach-korrektur"),
    pytest.param("generieren", "pruefe", 2, "halt", 2, "rendern", id="generieren-vor-bauen"),
    pytest.param("generieren", "rendern", 1, "halt", None, None, id="generieren-waehrend-bauen"),
    pytest.param("ergaenzen", "prompt:anreichern", 1, "halt", 0, "ki:anreichern", id="ergaenzen-vor-ki"),
    pytest.param("ergaenzen", "ki:anreichern", 1, "waehrend", 0, None, id="ergaenzen-waehrend-ki"),
    pytest.param("ergaenzen", "ki:anreichern", 1, "halt", 0, "ki:nachfordern", id="ergaenzen-nach-ki"),
    pytest.param("ergaenzen", "ki:korrigieren", 1, "waehrend", 1, None, id="ergaenzen-waehrend-korrektur"),
    pytest.param("ergaenzen", "pruefe", 2, "halt", 2, "rendern", id="ergaenzen-vor-bauen"),
    pytest.param("ergaenzen", "rendern", 1, "halt", None, None, id="ergaenzen-waehrend-bauen"),
    pytest.param("block_neu", "prompt:block_neu", 1, "halt", 0, "ki:block_neu", id="block_neu-vor-ki"),
    pytest.param("block_neu", "ki:block_neu", 1, "waehrend", 0, None, id="block_neu-waehrend-ki"),
    pytest.param("block_neu", "ki:block_neu", 1, "halt", 1, "ki:korrigieren", id="block_neu-nach-ki"),
    pytest.param("block_neu", "ki:korrigieren", 1, "waehrend", 1, None, id="block_neu-waehrend-korrektur"),
    pytest.param("block_neu", "pruefe", 2, "halt", 2, "rendern", id="block_neu-vor-bauen"),
    pytest.param("block_neu", "rendern", 1, "halt", None, None, id="block_neu-waehrend-bauen"),
    pytest.param("pruefen_bauen", "pruefe", 1, "halt", 1, "rendern", id="pruefen_bauen-vor-bauen"),
    pytest.param("pruefen_bauen", "rendern", 1, "halt", None, None, id="pruefen_bauen-waehrend-bauen"),
]


@pytest.mark.parametrize("art, ort, nr, wie, schritt, nicht_gerufen", ABBRUCH)
def test_abbruch_laesst_projekt_unveraendert(regie, art, ort, nr, wie, schritt, nicht_gerufen):
    """SC-004/FR-016: Abbruch in jedem Schritt → Inhalt, Seite, Foto-Status, letzter_build, Verlauf bytegleich."""
    p = _projekt_mit_seite()
    vorher = _stand(p)
    regie.zuruecksetzen((ort, nr, wie))
    job = _starten(regie, p, AUFTRAG[art])
    dauer = _abbrechen(regie, job)
    assert job.zustand == "abgebrochen", job.events[-1]
    if wie == "waehrend":
        assert dauer < 5  # FR-015
    ende = job.events[-1]
    assert ende["typ"] == "abgebrochen" and ende["erhalten"] == "Es wurde nichts verändert."
    assert len(_ende_ereignisse(job)) == 1
    assert _schritt_enden(job) == ([] if schritt is None else [(schritt, "abgebrochen")])
    if schritt is not None:
        assert job.events[-2] == {**job.events[-2], "typ": "schritt", "nr": schritt, "zustand": "abgebrochen"}
    assert all(s["zustand"] != "laeuft" for s in job.schritte)
    if nicht_gerufen == "rendern":
        assert regie.zaehler.get("rendern", 0) == 0
    elif nicht_gerufen:
        assert nicht_gerufen[3:] not in regie.ki_aufrufe, regie.ki_aufrufe
    assert _stand(p) == vorher
    # Stream und Protokoll zeigen den Abbruch, ein neuer Start ist sofort möglich (US3-4)
    ereignisse = _daten(regie.client.get(f"/api/jobs/{job.id}/events").text)
    assert ereignisse[-1]["typ"] == "abgebrochen"
    assert "Ende: abgebrochen" in regie.client.get(f"/api/jobs/{job.id}/protokoll").text
    regie.zuruecksetzen()
    neu = _ende(_starten(regie, p, AUFTRAG[art]), 30)
    assert neu.zustand == "fertig", neu.events[-1]
    from genut.projekt import VERLAUF_MAX  # nach Erfolg wird der Verlauf wieder gekürzt
    verlauf = sorted((p.ordner / "verlauf").glob("inhalt.*.json"))
    assert len(verlauf) == VERLAUF_MAX and min(vorher["verlauf"]) not in {f.name for f in verlauf}


FEHLER = [
    pytest.param("generieren", "ki:anreichern", 1, "fehler", 0, id="generieren-ki"),
    pytest.param("generieren", "pruefe", 1, "absturz", 1, id="generieren-pruefen"),
    pytest.param("generieren", "ki:korrigieren", 1, "absturz", 1, id="generieren-korrektur"),
    pytest.param("generieren", "rendern", 1, "absturz", 2, id="generieren-bauen"),
    pytest.param("ergaenzen", "ki:anreichern", 1, "fehler", 0, id="ergaenzen-ki"),
    pytest.param("ergaenzen", "pruefe", 1, "absturz", 1, id="ergaenzen-pruefen"),
    pytest.param("ergaenzen", "rendern", 1, "absturz", 2, id="ergaenzen-bauen"),
    pytest.param("block_neu", "ki:block_neu", 1, "fehler", 0, id="block_neu-ki"),
    pytest.param("block_neu", "ki:korrigieren", 1, "absturz", 1, id="block_neu-korrektur"),
    pytest.param("block_neu", "rendern", 1, "absturz", 2, id="block_neu-bauen"),
    pytest.param("pruefen_bauen", "pruefe", 1, "absturz", 0, id="pruefen_bauen-pruefen"),
    pytest.param("pruefen_bauen", "rendern", 1, "absturz", 1, id="pruefen_bauen-bauen"),
]


@pytest.mark.parametrize("art, ort, nr, wie, schritt", FEHLER)
def test_fehler_laesst_projekt_unveraendert(regie, art, ort, nr, wie, schritt):
    """Edge Case „Fehler beim Generieren“: wie beim Abbruch bleibt alles wie vor dem Start (SC-004)."""
    p = _projekt_mit_seite()
    vorher = _stand(p)
    regie.zuruecksetzen((ort, nr, wie))
    job = _ende(_starten(regie, p, AUFTRAG[art]), 30)
    assert job.zustand == "fehler", job.events[-1]
    ende = job.events[-1]
    if wie == "fehler":
        assert ende["fehler_art"] == "ueberlastet" and ende["trace"] is None
    else:
        assert ende["fehler_art"] == "unbekannt" and "RuntimeError" in ende["trace"]
    assert _schritt_enden(job) == [(schritt, "fehler")]
    assert _stand(p) == vorher


def test_korrektur_modellfehler_bleibt_weich(regie):
    """Weicher Fehler (Korrektur fehlgeschlagen) beendet den Vorgang nicht und wird übernommen."""
    p = _projekt_mit_seite()
    regie.zuruecksetzen(("ki:korrigieren", 1, "fehler"))
    job = _ende(_starten(regie, p, AUFTRAG["generieren"]), 30)
    assert job.zustand == "fertig", job.events[-1]
    assert any(e["typ"] == "detail" and e["text"] == "Korrektur fehlgeschlagen" for e in job.events)
    assert p.meta().fotos[0].status == "verarbeitet"


# Transkribieren: 8 Fotos, Abbruch bzw. Fehler bei Foto 4 (SC-005)
TRANSKRIBIEREN = [
    pytest.param("ki:transkribieren", "waehrend", 3, id="waehrend-ki"),
    pytest.param("prompt:transkribieren", "halt", 3, id="vor-ki"),
    pytest.param("ki:transkribieren", "halt", 4, id="nach-ki"),   # Antwort war schon da: Foto 4 gilt als gelesen
    pytest.param("ki:transkribieren", "fehler", 3, id="fehler"),
]


@pytest.mark.parametrize("ort, wie, k", TRANSKRIBIEREN)
def test_transkribieren_abbruch_bei_foto_4(regie, ort, wie, k):
    from genut.pipeline import fotos_hinzufuegen
    p = Projekt.anlegen("Chemie", modell="gemini")
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", FOTO.read_bytes()) for i in range(8)])
    alle = [f.datei for f in p.meta().fotos]
    assert len(alle) == 8
    regie.zuruecksetzen((ort, 4, wie))
    job = _starten(regie, p, {"art": "transkribieren"})
    if wie == "fehler":
        _ende(job)
        assert job.zustand == "fehler" and job.events[-1]["fehler_art"] == "ueberlastet"
        assert _schritt_enden(job) == [(3, "fehler")]
    else:
        dauer = _abbrechen(regie, job)
        assert dauer < 5  # FR-015
        assert job.zustand == "abgebrochen"
        assert job.events[-1]["erhalten"] == f"{k} von 8 Fotos gelesen"
        assert _schritt_enden(job) == [(k, "abgebrochen")]
        ereignisse = _daten(regie.client.get(f"/api/jobs/{job.id}/events").text)
        assert ereignisse[-1] == {**ereignisse[-1], "typ": "abgebrochen", "erhalten": f"{k} von 8 Fotos gelesen"}
    assert [s["zustand"] for s in job.schritte][:k] == ["fertig"] * k
    status = {f.datei: f.status for f in p.meta().fotos}
    for d in alle[:k]:
        assert status[d] == "transkribiert" and p.transkript(d) == f"# Transkript {d}"
    for d in alle[k:]:
        assert status[d] == "hochgeladen" and not p.transkript_pfad(d).exists()
    # neuer Start liest genau die fehlenden n − k Fotos
    regie.zuruecksetzen()
    neu = _ende(_starten(regie, p, {"art": "transkribieren"}))
    assert neu.zustand == "fertig"
    assert regie.gelesen == alle[k:]
    assert all(f.status == "transkribiert" for f in p.meta().fotos)


# ---------------------------------------------------------------- globale Vorgänge ohne Projekt (011 T016)

def test_globaler_job_hat_kein_projekt_und_keine_protokolldatei(projekte):
    job = Job(None, "sicherung")
    assert job.slug is None and job.protokoll_pfad is None and job.ki() == ""
    _plan(job, "pruefen_bauen")
    job.emit("schritt", nr=0, zustand="laeuft")
    job.emit("detail", nr=0, text="Projekt 1 von 2: Chemie", art="info")
    job.ende_fertig({"zip": "x.zip"})
    assert job.zustand == "fertig" and job.prozent() == 100
    assert not projekte.exists()  # weder Projektordner noch Protokolldatei


def test_globaler_job_laeuft_blockiert_keinen_projekt_job(projekt):
    halt = threading.Event()
    jobs = Jobs()
    glob = jobs.starten(None, "sicherung", lambda job: halt.wait(5))
    try:
        assert jobs.laufend(None) == glob.id and jobs.laufend(projekt.slug) is None
        eigener = jobs.starten(projekt.slug, "pruefen_bauen", lambda job: None)   # geht trotzdem
        _ende(eigener)
        assert jobs.irgendeiner_laeuft() == glob.id
    finally:
        halt.set()
        _ende(glob)
    assert jobs.laufend(None) is None and jobs.irgendeiner_laeuft() is None


def test_zweiter_globaler_job_409(projekte):
    from fastapi import HTTPException

    halt = threading.Event()
    jobs = Jobs()
    job = jobs.starten(None, "sicherung", lambda job: halt.wait(5))
    try:
        with pytest.raises(HTTPException) as e:
            jobs.starten(None, "sicherung", lambda job: None)
        assert e.value.status_code == 409 and "Vorgang" in e.value.detail
    finally:
        halt.set()
        _ende(job)


def test_irgendeiner_laeuft_findet_auch_projekt_jobs(projekt):
    halt = threading.Event()
    jobs = Jobs()
    assert jobs.irgendeiner_laeuft() is None
    job = jobs.starten(projekt.slug, "generieren", lambda job: halt.wait(5))
    try:
        assert jobs.irgendeiner_laeuft() == job.id
    finally:
        halt.set()
        _ende(job)
    assert jobs.irgendeiner_laeuft() is None


def test_alle_abbrechen_wartet_auf_das_ende(projekt):
    jobs = Jobs()
    assert jobs.alle_abbrechen() == 0

    def arbeit(job):
        while not job.lauf.abbruch.wait(0.05):
            pass
        time.sleep(0.2)   # Aufräumen nach dem Abbruchwunsch
        job.lauf.pruefen()

    a, b = jobs.starten(projekt.slug, "transkribieren", arbeit), jobs.starten(None, "sicherung", arbeit)
    fertig = jobs.starten("anderes", "transkribieren", lambda job: None)
    _ende(fertig)
    assert jobs.alle_abbrechen(5) == 2
    assert a.zustand == b.zustand == "abgebrochen" and fertig.zustand == "fertig"
    assert jobs.irgendeiner_laeuft() is None


def test_alle_abbrechen_haelt_die_frist_ein(projekte):
    halt = threading.Event()
    jobs = Jobs()
    a = jobs.starten(None, "sicherung", lambda job: halt.wait(10))
    b = jobs.starten("x", "transkribieren", lambda job: halt.wait(10))
    t = time.monotonic()
    try:
        assert jobs.alle_abbrechen(0.3) == 2
        assert time.monotonic() - t < 1.5   # eine gemeinsame Frist, nicht eine je Vorgang
    finally:
        halt.set()
        _ende(a)
        _ende(b)


def test_globaler_job_vorgangsfehler_traegt_titel_und_tipp(projekte):
    from genut.fehlertexte import VorgangFehler

    jobs = Jobs()

    def fn(job):
        raise VorgangFehler("kein_platz", "Auf dem Ziel ist zu wenig Platz.", "Wähle ein anderes Ziel.", "frei: 10 MB")

    job = _ende(jobs.starten(None, "sicherung", fn))
    fehler = _ende_ereignisse(job)[0]
    assert job.zustand == "fehler" and fehler["fehler_art"] == "kein_platz"
    assert fehler["titel"] == "Auf dem Ziel ist zu wenig Platz." and fehler["tipp"] == "Wähle ein anderes Ziel."
    assert fehler["original"] == "frei: 10 MB" and fehler["trace"] is None   # erwarteter Fehler: keine Programmstelle


def test_globaler_job_in_den_routen(web):
    job = web.job(None, "sicherung")
    _plan(job, "pruefen_bauen")
    job.emit("schritt", nr=0, zustand="fertig")
    liste = web.client.get("/api/jobs").json()
    z = next(j for j in liste if j["id"] == job.id)
    assert z == {"id": job.id, "slug": None, "name": "Sicherung", "art": "sicherung", "zustand": "laeuft",
                 "prozent": 75, "vor_s": 0}
    job.ende_fertig({})                                       # sonst bliebe der Ereignisstrom offen
    assert _daten(web.client.get(f"/api/jobs/{job.id}/events").text)[0]["slug"] is None
    r = web.client.get(f"/api/jobs/{job.id}/protokoll")      # es gibt keine Datei: leerer Text, kein Fehler
    assert r.status_code == 200 and r.text == ""
