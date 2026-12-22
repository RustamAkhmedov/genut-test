"""Routen /api/deinstallation… (011 T019, contracts/api.md). Nie eine echte Deinstallation: `starten.starten` und
`beenden_spaeter` sind gefälscht, der Rest läuft mit Wegwerf-Ordnern in `tmp_path`."""
from __future__ import annotations

import os
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config, vorgang
from genut.funktionen.deinstallation import pruefen, routen, sicherung, starten
from genut.server import JOBS, app

KOPF = {"X-Genut": "1"}
BASIS = "http://127.0.0.1:8765"


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    """Wurzel und Projekte in tmp_path; `pruefen.zustand` meldet „möglich“ (die echte Wurzel ist ein Git-Ordner)."""
    w = tmp_path / "genut"
    projekte = w / "projekte"
    for slug in ("chemie", "mathe"):
        (projekte / slug / "fotos").mkdir(parents=True)
        (projekte / slug / "projekt.json").write_text(f'{{"name": "{slug}"}}', encoding="utf-8")
        (projekte / slug / "fotos" / "001.jpg").write_bytes(os.urandom(2000))
    desktop = tmp_path / "home" / "Desktop"
    desktop.mkdir(parents=True)
    monkeypatch.setattr(config, "WURZEL", w)
    monkeypatch.setenv("GENUT_PROJEKTE", str(projekte))
    monkeypatch.setattr(sicherung, "schreibtisch", lambda: desktop)
    zustand = {
        "moeglich": True, "grund": None, "wurzel": str(w),
        "projekte": {"pfad": str(projekte), "innen": True, "anzahl": 2}, "schreibtisch": str(desktop),
        "entfernt_wird": [str(w)], "fremd": [{"programm": "claude", "vom_setup": False}],
        "von_hand": {"datei": str(w / "deinstallieren.sh"), "befehl": f"cd '{w}' && ./deinstallieren.sh"},
    }
    monkeypatch.setattr(pruefen, "zustand", lambda: dict(zustand))
    umg = type("Umg", (), {})()
    umg.wurzel, umg.projekte, umg.desktop, umg.zustand, umg.tmp = w, projekte, desktop, zustand, tmp_path
    return umg


@pytest.fixture
def aufrufe(monkeypatch):
    """Gefälschtes Starten: merkt sich Aufruf und Beenden, nichts wird gestartet oder beendet."""
    a = {"starten": [], "beenden": 0, "fehler": None}

    def fake_starten(projekte, zip_pfad, bericht, pid=None):
        if a["fehler"]:
            raise starten.StartFehler(a["fehler"])
        a["starten"].append((projekte, zip_pfad, bericht))

    monkeypatch.setattr(starten, "starten", fake_starten)
    monkeypatch.setattr(starten, "beenden_spaeter", lambda *x, **k: a.__setitem__("beenden", a["beenden"] + 1))
    return a


@pytest.fixture
def c():
    angelegt = set(JOBS.jobs)
    yield TestClient(app, base_url=BASIS, headers=KOPF)
    for jid in set(JOBS.jobs) - angelegt:     # Vorgänge dieses Tests aus der gemeinsamen Liste nehmen
        j = JOBS.jobs[jid]
        j.abbrechen()
        with j.bedingung:
            j.bedingung.wait_for(lambda: j.fertig, 10)
        JOBS.jobs.pop(jid, None)


def ende(job_id: str, frist: float = 15.0):
    job = JOBS.jobs[job_id]
    with job.bedingung:
        assert job.bedingung.wait_for(lambda: job.fertig, frist), "Vorgang endet nicht"
    return job


def sichern(c, ziel=None) -> str:
    r = c.post("/api/deinstallation/sicherung", json={"ziel": ziel})
    assert r.status_code == 200, r.text
    return r.json()["job"]


# ---------------------------------------------------------------- GET


def test_zustand_mit_laeuft(umgebung, c):
    r = c.get("/api/deinstallation")
    assert r.status_code == 200
    d = r.json()
    assert d["moeglich"] is True and d["grund"] is None and d["laeuft"] is None
    assert d["projekte"]["anzahl"] == 2 and d["von_hand"]["befehl"].startswith("cd '")
    halt = threading.Event()
    job = JOBS.starten(None, "sicherung", lambda j: halt.wait(10))
    try:
        assert c.get("/api/deinstallation").json()["laeuft"] == job.id
    finally:
        halt.set()
        ende(job.id)


def test_get_braucht_keinen_schreibschutz(umgebung):
    assert TestClient(app, base_url=BASIS).get("/api/deinstallation").status_code == 200


# ---------------------------------------------------------------- Schutz


@pytest.mark.parametrize("pfad", ["/api/deinstallation/sicherung", "/api/deinstallation/starten"])
@pytest.mark.parametrize("kopf", [{}, {"X-Genut": "1", "Origin": "http://evil.example"},
                                  {"X-Genut": "1", "Host": "evil.example:8765"}])
def test_schreibende_routen_ohne_schutz_403(umgebung, aufrufe, pfad, kopf):
    r = TestClient(app, base_url=BASIS).post(pfad, json={"projekte": "behalten"}, headers=kopf)
    assert r.status_code == 403
    assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0


# ---------------------------------------------------------------- Sicherung


def test_sicherung_bis_fertig(umgebung, c):
    job = ende(sichern(c))
    assert job.zustand == "fertig" and job.slug is None and job.protokoll_pfad is None
    fertig = [e for e in job.events if e["typ"] == "fertig"][0]
    erg = fertig["ergebnis"]
    zip_pfad = Path(erg["zip"])
    assert zip_pfad.parent == umgebung.desktop and zip_pfad.name.startswith("genut-Projekte-")   # Standard: Schreibtisch
    assert erg["projekte"] == 2 and erg["groesse"] == zip_pfad.stat().st_size
    with zipfile.ZipFile(zip_pfad) as z:
        assert z.testzip() is None
        assert z.read("genut-Projekte/chemie/fotos/001.jpg") == (umgebung.projekte / "chemie/fotos/001.jpg").read_bytes()
    assert [s["text"] for s in job.schritte] == ["Projekte zählen", "Projekte packen", "Zip prüfen"]
    assert all(s["zustand"] == "fertig" for s in job.schritte)
    details = [d["text"] for s in job.schritte for d in s["details"]]
    assert "Projekt 1 von 2: chemie" in details and "Projekt 2 von 2: mathe" in details
    assert not list(umgebung.desktop.glob("*.teil"))


def test_sicherung_mit_eigenem_ziel(umgebung, c):
    ziel = umgebung.tmp / "stick"
    ziel.mkdir()
    job = ende(sichern(c, str(ziel)))
    assert Path([e for e in job.events if e["typ"] == "fertig"][0]["ergebnis"]["zip"]).parent == ziel


def test_sicherung_erscheint_in_der_jobliste(umgebung, c):
    halt = threading.Event()
    job = JOBS.starten(None, "sicherung", lambda j: halt.wait(10))
    try:
        z = next(j for j in c.get("/api/jobs").json() if j["id"] == job.id)
        assert z["slug"] is None and z["name"] == "Sicherung" and z["art"] == "sicherung"
    finally:
        halt.set()
        ende(job.id)


@pytest.mark.parametrize("ziel", ["", "   ", 5, "relativ/ordner", "nicht-da"])
def test_sicherung_ungueltiges_ziel_400(umgebung, c, ziel):
    if ziel == "nicht-da":
        ziel = str(umgebung.tmp / "nicht-da")
    r = c.post("/api/deinstallation/sicherung", json={"ziel": ziel})
    assert r.status_code == 400 and r.json()["detail"]
    assert not JOBS.laufend(None)


def test_sicherung_ziel_ist_eine_datei_400(umgebung, c):
    datei = umgebung.tmp / "datei.txt"
    datei.write_text("x", encoding="utf-8")
    assert c.post("/api/deinstallation/sicherung", json={"ziel": str(datei)}).status_code == 400


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="Schreibrechte lassen sich hier nicht entziehen")
def test_sicherung_ziel_ohne_schreibrechte_400(umgebung, c):
    ziel = umgebung.tmp / "schreibgeschuetzt"
    ziel.mkdir()
    ziel.chmod(0o500)
    try:
        r = c.post("/api/deinstallation/sicherung", json={"ziel": str(ziel)})
        assert r.status_code == 400 and "nichts anlegen" in r.json()["detail"]
    finally:
        ziel.chmod(0o700)


@pytest.mark.parametrize("wo", ["wurzel", "projekte", "im_projekt"])
def test_sicherung_ziel_nicht_in_genut_oder_den_projekten(umgebung, c, wo):
    """Ein Zip dort würde mit gelöscht (Wurzel) bzw. beim nächsten Sichern mit eingepackt (Projekte)."""
    ziel = {"wurzel": umgebung.wurzel, "projekte": umgebung.projekte, "im_projekt": umgebung.projekte / "chemie"}[wo]
    r = c.post("/api/deinstallation/sicherung", json={"ziel": str(ziel)})
    assert r.status_code == 400 and "außerhalb" in r.json()["detail"]


def test_sicherung_ohne_projekte_404(umgebung, c):
    umgebung.zustand["projekte"] = {**umgebung.zustand["projekte"], "anzahl": 0}
    r = c.post("/api/deinstallation/sicherung", json={"ziel": None})
    assert r.status_code == 404


@pytest.mark.parametrize("grund", ["git", "schule", "kein_skript", "projektordner_ungueltig"])
def test_sicherung_und_start_bei_nicht_moeglich_409(umgebung, aufrufe, c, grund):
    umgebung.zustand.update(moeglich=False, grund=grund)
    r = c.post("/api/deinstallation/sicherung", json={"ziel": None})
    assert r.status_code == 409 and r.json()["detail"]
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten"})
    assert r.status_code == 409 and r.json()["detail"]
    assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0


def test_sicherung_waehrend_eines_vorgangs_409(umgebung, c):
    halt = threading.Event()
    job = JOBS.starten(None, "sicherung", lambda j: halt.wait(10))     # „eine andere Sicherung“
    try:
        r = c.post("/api/deinstallation/sicherung", json={"ziel": None})
        assert r.status_code == 409 and "Vorgang" in r.json()["detail"]
    finally:
        halt.set()
        ende(job.id)


def test_sicherung_waehrend_eines_projektvorgangs_409(umgebung, c, monkeypatch):
    halt = threading.Event()
    monkeypatch.setattr(JOBS, "irgendeiner_laeuft", lambda: "x-job")    # irgendein Projekt-Vorgang läuft
    r = c.post("/api/deinstallation/sicherung", json={"ziel": None})
    assert r.status_code == 409 and "Vorgang" in r.json()["detail"]
    halt.set()


def test_sicherung_abbrechen_raeumt_auf(umgebung, c, monkeypatch):
    for i in range(80):                                   # genug Dateien, damit das Packen lange genug dauert
        (umgebung.projekte / "chemie" / "fotos" / f"{i:03d}.txt").write_text("x" * 500, encoding="utf-8")
    echt = zipfile.ZipFile.write

    def langsam(self, *a, **k):
        time.sleep(0.02)
        return echt(self, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "write", langsam)
    jid = sichern(c)
    job = JOBS.jobs[jid]
    with job.bedingung:
        assert job.bedingung.wait_for(lambda: len(job.schritte) > 1 and job.schritte[1]["zustand"] == "laeuft", 10)
    assert c.post(f"/api/jobs/{jid}/abbrechen").json()["zustand"] in ("laeuft", "abgebrochen")
    ende(jid)
    assert job.zustand == "abgebrochen"
    assert not list(umgebung.desktop.iterdir()), "weder Zip noch .teil bleiben liegen"


def test_sicherung_kein_platz_zeigt_titel_und_tipp(umgebung, c, monkeypatch):
    import shutil
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10**9, 10**9 - 10, 10))
    job = ende(sichern(c))
    assert job.zustand == "fehler"
    f = [e for e in job.events if e["typ"] == "fehler"][0]
    assert f["fehler_art"] == "kein_platz" and f["trace"] is None
    assert f["titel"] == sicherung.FEHLER["kein_platz"][0] and f["tipp"] == sicherung.FEHLER["kein_platz"][1]
    assert "MB" in f["original"]
    assert not list(umgebung.desktop.iterdir())


def test_unerwarteter_fehler_in_der_sicherung_endet_als_fehler(umgebung, c, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("Platte weg")

    monkeypatch.setattr(sicherung, "sichern", kaputt)
    job = ende(sichern(c))
    assert job.zustand == "fehler"


def test_plan_der_sicherung_fragt_nie_nach_langer_dauer():
    plan = vorgang.PLAENE["sicherung"](0)
    assert [s["text"] for s in plan] == ["Projekte zählen", "Projekte packen", "Zip prüfen"]
    assert [s["gewicht"] for s in plan] == [1, 8, 1]
    assert all(s["lang_nach_s"] is None for s in plan)


# ---------------------------------------------------------------- Starten


def test_starten_behalten_ohne_sicherung(umgebung, aufrufe, c):
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["beendet_in_ms"] == 1000 and d["bericht"].startswith(str(umgebung.desktop))
    assert Path(d["bericht"]).name.startswith("genut-entfernt-")
    assert aufrufe["starten"] == [("behalten", None, d["bericht"])] and aufrufe["beenden"] == 1


def test_starten_mit_fertiger_sicherung_nimmt_den_zip_pfad_aus_dem_job(umgebung, aufrufe, c):
    job = ende(sichern(c))
    zip_pfad = [e for e in job.events if e["typ"] == "fertig"][0]["ergebnis"]["zip"]
    r = c.post("/api/deinstallation/starten",
               json={"projekte": "loeschen", "sicherung": job.id, "zip": "/etc/passwd", "ziel": "/tmp/x"})
    assert r.status_code == 200, r.text
    assert aufrufe["starten"] == [("loeschen", zip_pfad, r.json()["bericht"])]   # fremde Zip-Angabe wird ignoriert
    assert aufrufe["beenden"] == 1


def test_loeschen_ohne_sicherung_verlangt_die_bestaetigung(umgebung, aufrufe, c):
    r = c.post("/api/deinstallation/starten", json={"projekte": "loeschen"})
    assert r.status_code == 400 and "Sicherung" in r.json()["detail"]
    assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0
    r = c.post("/api/deinstallation/starten", json={"projekte": "loeschen", "ohne_sicherung": True})
    assert r.status_code == 200
    assert aufrufe["starten"][0][:2] == ("loeschen", None)


def test_loeschen_ohne_projekte_braucht_keine_bestaetigung(umgebung, aufrufe, c):
    umgebung.zustand["projekte"] = {**umgebung.zustand["projekte"], "anzahl": 0}
    assert c.post("/api/deinstallation/starten", json={"projekte": "loeschen"}).status_code == 200


@pytest.mark.parametrize("body", [{}, {"projekte": "alle"}, {"projekte": None}, {"projekte": 1},
                                  {"projekte": "behalten", "sicherung": 5}, "kein-objekt"])
def test_starten_ungueltige_werte_400(umgebung, aufrufe, c, body):
    r = c.post("/api/deinstallation/starten", json=body)
    assert r.status_code == 400
    assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0


def test_starten_mit_unbekannter_oder_unfertiger_sicherung_400(umgebung, aufrufe, c):
    assert c.post("/api/deinstallation/starten", json={"projekte": "behalten", "sicherung": "gibtsnicht"}).status_code == 400
    halt = threading.Event()
    fremd = JOBS.starten(None, "sicherung", lambda j: halt.wait(10))          # läuft noch → 409 (Vorgang läuft)
    try:
        r = c.post("/api/deinstallation/starten", json={"projekte": "behalten", "sicherung": fremd.id})
        assert r.status_code == 409
    finally:
        halt.set()
        ende(fremd.id)
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten", "sicherung": fremd.id})
    assert r.status_code == 400        # fertig, aber ohne Zip im Ergebnis: es gibt nichts, was das Skript melden könnte
    assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0


def test_starten_nur_mit_einer_sicherung_nicht_mit_anderen_vorgaengen(umgebung, aufrufe, c, projekte):
    from genut.projekt import Projekt

    Projekt.anlegen("Chemie")
    job = JOBS.starten("chemie", "pruefen_bauen", lambda j: None)
    ende(job.id)
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten", "sicherung": job.id})
    assert r.status_code == 400 and aufrufe["starten"] == []


def test_starten_mit_geloeschtem_zip_400(umgebung, aufrufe, c):
    job = ende(sichern(c))
    Path([e for e in job.events if e["typ"] == "fertig"][0]["ergebnis"]["zip"]).unlink()
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten", "sicherung": job.id})
    assert r.status_code == 400 and "noch einmal" in r.json()["detail"]
    assert aufrufe["starten"] == []


def test_starten_waehrend_eines_vorgangs_409(umgebung, aufrufe, c):
    halt = threading.Event()
    job = JOBS.starten(None, "sicherung", lambda j: halt.wait(10))
    try:
        r = c.post("/api/deinstallation/starten", json={"projekte": "behalten"})
        assert r.status_code == 409
        assert aufrufe["starten"] == [] and aufrufe["beenden"] == 0
    finally:
        halt.set()
        ende(job.id)


def test_startfehler_gibt_500_mit_dem_weg_von_hand_und_beendet_nichts(umgebung, aufrufe, c):
    aufrufe["fehler"] = "bash wurde nicht gefunden"
    r = c.post("/api/deinstallation/starten", json={"projekte": "behalten"})
    assert r.status_code == 500
    d = r.json()
    assert d["detail"] == "bash wurde nicht gefunden"
    assert d["von_hand"] == umgebung.zustand["von_hand"]
    assert aufrufe["beenden"] == 0                         # der Server läuft weiter
