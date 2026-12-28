"""Lokale Routen (specs/016-lernraum/contracts/lokal.md) mit echtem Raum und Tunnel-Attrappe."""
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from genut import funktionen, hinweise
from genut.funktionen.lernraum import betrieb, freigaben, programm, raum_server, routen, tunnel
from genut.projekt import Projekt

from .hilfen import geraet

SCHREIBEND = [("POST", "/programm", None), ("POST", "/starten", {"weg": "tunnel"}), ("POST", "/beenden", None),
              ("POST", "/absperren", {"an": True}), ("POST", "/teilnehmer/x/entfernen", None),
              ("POST", "/teilnehmer/x/stumm", {"an": True}), ("POST", "/freigaben/projekt", {"slug": "x"}),
              ("POST", "/freigaben/datei", None), ("DELETE", "/freigaben/x", None)]


@pytest.fixture
def c(projekte, raumbetrieb):
    from genut.server import app

    projekte.mkdir(parents=True, exist_ok=True)
    hinweise.bestaetigen("lernraum", routen.HINWEIS.version)
    return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Genut": "1"})


def _stand(c, seit=0):
    r = c.get("/api/lernraum/stand", params={"seit": seit})
    assert r.status_code == 200, r.text
    return r.json()


def _warten(c, bedingung, frist=10):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung(s := _stand(c)):
            return s
        time.sleep(0.05)
    pytest.fail(f"Frist abgelaufen: {s}")


def _starten(c, weg="tunnel"):
    r = c.post("/api/lernraum/starten", json={"weg": weg})
    assert r.status_code == 202, r.text
    return _warten(c, lambda s: s["raum"] and s["raum"]["zustand"] == "offen")


def _schueler(link, name="Anna", n=1):
    k = httpx.Client(base_url=link)
    r = k.post("/beitreten", json={"name": name, "geraet": geraet(n)})
    r.raise_for_status()
    ich = r.json()
    k.headers["X-Raum-Sitzung"] = ich["sitzung"]
    return k, ich


# ---------------------------------------------------------------- Schutz und Hinweis

@pytest.mark.parametrize("methode, pfad, koerper", SCHREIBEND)
def test_schreibschutz(c, methode, pfad, koerper):
    r = c.request(methode, "/api/lernraum" + pfad, json=koerper, headers={"X-Genut": "0"})
    assert r.status_code == 403
    r = c.request(methode, "/api/lernraum" + pfad, json=koerper, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_ohne_hinweis_kein_laden_und_kein_start(c, projekte, raumbetrieb, monkeypatch):
    (projekte / "zustand.json").unlink()
    monkeypatch.setattr(raumbetrieb, "programm_laden", lambda: pytest.fail("geladen"))
    monkeypatch.setattr(raumbetrieb, "starten", lambda weg: pytest.fail("gestartet"))
    for pfad in ("/programm", "/starten"):
        r = c.post("/api/lernraum" + pfad, json={"weg": "wlan"})
        assert r.status_code == 409 and r.json()["hinweis"] == "lernraum"


def test_modul_aus(c, tmp_path, monkeypatch):
    from genut.config import laden

    cfg = tmp_path / "config.toml"
    cfg.write_text("[funktionen]\nlernraum = false\n", encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    assert c.get("/api/lernraum/stand").status_code == 404 and "lernraum" not in c.get("/api/ki").json()["module"]
    assert "lernraum" not in c.get("/api/hinweise").json()["weitere"]
    laden.cache_clear()


# ---------------------------------------------------------------- Ablauf

def test_ohne_raum(c, monkeypatch):
    monkeypatch.setattr(programm, "vorhanden", lambda: None)
    s = _stand(c)
    assert s["raum"] is None and s["teilnehmer"] == [] and s["freigaben"] == []
    assert s["programm"] == {"zustand": "fehlt", "prozent": 0, "fehler": None}
    assert set(_stand(c, s["nr"])) == {"nr"}
    r = c.post("/api/lernraum/starten", json={"weg": "tunnel"})
    assert r.status_code == 409 and r.json()["detail"] == "programm_fehlt"
    r = c.post("/api/lernraum/absperren", json={"an": True})
    assert r.status_code == 409 and r.json()["detail"] == "kein_raum"
    assert c.post("/api/lernraum/beenden").status_code == 200


def test_ganzer_ablauf(c, tunnel_attrappe, monkeypatch, lernraum_ordner):
    s = _starten(c)
    link = s["raum"]["link"]
    assert link.startswith("http://127.0.0.1:") and "/r/" in link
    assert s["raum"]["qr"].startswith("data:image/svg+xml") and "script" not in s["raum"]["qr"]
    assert c.post("/api/lernraum/starten", json={"weg": "tunnel"}).json()["detail"] == "laeuft"

    k, ich = _schueler(link)
    s = _stand(c, s["nr"])
    assert [t["name"] for t in s["teilnehmer"]] == ["Anna"] and s["teilnehmer"][0]["da"] is True
    voll = c.get("/api/lernraum/stand").text
    for geheim in (ich["sitzung"], ich["abruf"], geraet()):
        assert geheim not in voll

    assert c.post("/api/lernraum/absperren", json={"an": True}).status_code == 200
    assert httpx.post(link + "/beitreten", json={"name": "B", "geraet": geraet(2)}).json() == {"fehler": "abgesperrt"}
    assert c.post(f"/api/lernraum/teilnehmer/{ich['id']}/stumm", json={"an": True}).status_code == 200
    assert k.get("/stand").json()["ich"]["stumm"] is True
    assert c.post(f"/api/lernraum/teilnehmer/{ich['id']}/entfernen").status_code == 200
    assert k.get("/stand").status_code == 403
    assert c.post(f"/api/lernraum/teilnehmer/{ich['id']}/entfernen").status_code == 404
    c.post("/api/lernraum/absperren", json={"an": False})

    # Beenden: Wer da ist, sieht noch „beendet“, danach ist alles zu
    k2, _ = _schueler(link, "Ben", 3)
    monkeypatch.setattr(betrieb, "ABSCHIED_S", 0.8)
    t = threading.Thread(target=c.post, args=("/api/lernraum/beenden",))
    t.start()
    time.sleep(0.3)
    assert k2.get("/stand").json() == {"beendet": True}
    assert httpx.get(link + "/da").status_code == 404
    t.join(10)
    with pytest.raises(httpx.HTTPError):
        k2.get("/stand")
    s = _stand(c)
    assert s["raum"] is None and s["teilnehmer"] == [] and not (lernraum_ordner / "tunnel.pid").exists()
    neu = _starten(c)["raum"]["link"]
    assert neu.rsplit("/", 1)[1] != link.rsplit("/", 1)[1]


def test_tunnel_klappt_nicht_dann_wlan(c, tunnel_attrappe, monkeypatch):
    monkeypatch.setenv("GENUT_ATTRAPPE", "endet")
    c.post("/api/lernraum/starten", json={"weg": "tunnel"})
    s = _warten(c, lambda s: s["raum"]["zustand"] == "fehler")
    assert s["raum"]["fehler"]["art"] == "netz" and s["raum"]["link"] is None and s["raum"]["qr"] is None
    monkeypatch.setattr(raum_server, "wlan_adresse", lambda: "127.0.0.1")
    s = _starten(c, "wlan")
    assert s["raum"]["weg"] == "wlan" and httpx.get(s["raum"]["link"] + "/da").status_code == 200


def test_beim_warten_auf_die_adresse_ins_wlan_wechseln(c, tunnel_attrappe, monkeypatch, lernraum_ordner):
    monkeypatch.setattr(tunnel, "im_dns", lambda host: [])
    c.post("/api/lernraum/starten", json={"weg": "tunnel"})
    _warten(c, lambda s: s["raum"]["schritt"] == "dns")
    r = c.post("/api/lernraum/starten", json={"weg": "tunnel"})
    assert r.status_code == 409 and r.json()["detail"] == "laeuft"
    monkeypatch.setattr(raum_server, "_eigene_adressen", lambda: ["127.0.0.1"])
    r = c.post("/api/lernraum/starten", json={"weg": "wlan"})
    assert r.status_code == 409 and r.json()["detail"] == "kein_wlan"
    assert _stand(c)["raum"]["zustand"] == "startet" and (lernraum_ordner / "tunnel.pid").exists()   # wartet weiter
    monkeypatch.setattr(raum_server, "wlan_adresse", lambda: "127.0.0.1")
    s = _starten(c, "wlan")
    assert s["raum"]["weg"] == "wlan" and httpx.get(s["raum"]["link"] + "/da").status_code == 200
    assert not (lernraum_ordner / "tunnel.pid").exists()
    r = c.post("/api/lernraum/starten", json={"weg": "wlan"})
    assert r.status_code == 409 and r.json()["detail"] == "laeuft"   # ein offener Raum bleibt


def test_kein_wlan(c, monkeypatch):
    monkeypatch.setattr(raum_server, "_eigene_adressen", lambda: ["127.0.0.1"])
    r = c.post("/api/lernraum/starten", json={"weg": "wlan"})
    assert r.status_code == 409 and r.json()["detail"] == "kein_wlan" and _stand(c)["raum"] is None


def test_abbrechen_beim_starten(c, tunnel_attrappe, monkeypatch):
    monkeypatch.setenv("GENUT_ATTRAPPE", "nie")
    c.post("/api/lernraum/starten", json={"weg": "tunnel"})
    start = time.monotonic()
    assert c.post("/api/lernraum/beenden").status_code == 200
    assert time.monotonic() - start < 6 and _stand(c)["raum"] is None


def test_beenden_alle_schliesst_den_raum(c, tunnel_attrappe):
    link = _starten(c)["raum"]["link"]
    funktionen.beenden_alle()
    with pytest.raises(httpx.HTTPError):
        httpx.get(link + "/da")


# ---------------------------------------------------------------- Programm laden

def test_programm_laden_mit_fortschritt(c, monkeypatch):
    weiter = threading.Event()
    da = []
    monkeypatch.setattr(programm, "vorhanden", lambda: Path("x") if da else None)

    def laden(fortschritt, abbruch):
        fortschritt(0.42)
        weiter.wait(5)
        da.append(1)

    monkeypatch.setattr(programm, "laden", laden)
    assert c.post("/api/lernraum/programm").status_code == 202
    s = _warten(c, lambda s: s["programm"]["prozent"] == 42)
    assert s["programm"]["zustand"] == "laedt"
    weiter.set()
    _warten(c, lambda s: s["programm"]["zustand"] == "bereit")


def test_programm_abbrechen_und_fehler(c, monkeypatch):
    monkeypatch.setattr(programm, "vorhanden", lambda: None)

    def laden(fortschritt, abbruch):
        assert abbruch.wait(5)
        raise programm.Abgebrochen

    monkeypatch.setattr(programm, "laden", laden)
    c.post("/api/lernraum/programm")
    c.post("/api/lernraum/beenden")
    _warten(c, lambda s: s["programm"]["zustand"] == "fehlt")

    def kaputt(fortschritt, abbruch):
        raise programm.ProgrammFehler("pruefsumme")

    monkeypatch.setattr(programm, "laden", kaputt)
    c.post("/api/lernraum/programm")
    s = _warten(c, lambda s: s["programm"]["zustand"] == "fehler")
    assert s["programm"]["fehler"] == "pruefsumme"


# ---------------------------------------------------------------- Freigaben

@pytest.fixture
def raum(c, monkeypatch):
    """Offener Raum ohne Tunnel; liefert (Link, Schüler, Abruf)."""
    monkeypatch.setattr(raum_server, "wlan_adresse", lambda: "127.0.0.1")
    link = _starten(c, "wlan")["raum"]["link"]
    k, ich = _schueler(link)
    return link, k, ich["abruf"]


@pytest.fixture
def gebaut(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    p.ausgabe.parent.mkdir(parents=True, exist_ok=True)
    p.ausgabe.write_text("<html><body>Stand 1</body></html>", encoding="utf-8")
    return p


@pytest.fixture(autouse=True)
def ohne_auffrischen(monkeypatch):
    gerufen = []
    monkeypatch.setattr(freigaben, "seite_auffrischen", lambda p: gerufen.append(p.slug))
    return gerufen


def test_lernseite_freigeben_aktualisieren_zuruecknehmen(c, raum, gebaut, ohne_auffrischen, lernraum_ordner):
    link, k, abruf = raum
    assert k.get("/stand").json()["freigaben"] == []
    fid = c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"]
    assert ohne_auffrischen == [gebaut.slug]
    s = k.get("/stand").json()
    f = s["freigaben"][0]
    assert (f["id"], f["art"], f["titel"]) == (fid, "lernseite", "Test Integral") and gebaut.slug not in str(f)
    assert _stand(c)["freigaben"][0]["slug"] == gebaut.slug

    ansicht = f"/lernseite/{fid}"
    r = k.get(ansicht, params={"a": abruf})
    assert r.text == "<html><body>Stand 1</body></html>" and r.headers["content-encoding"] == "gzip"
    assert r.headers["content-security-policy"] == "sandbox allow-scripts allow-downloads allow-modals allow-popups"
    assert "attachment" not in r.headers.get("content-disposition", "")
    r = k.get(f"/laden/{fid}", params={"a": abruf})
    assert "genutQuelle" in r.text and r.headers["content-disposition"].startswith("attachment") and gebaut.dateiname in r.headers["content-disposition"]

    # Geändert, aber noch nicht aktualisiert: alter Stand
    gebaut.ausgabe.write_text("<html><body>Stand 2</body></html>", encoding="utf-8")
    assert "Stand 1" in k.get(ansicht, params={"a": abruf}).text
    assert c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"] == fid
    neu = k.get("/stand", params={"seit": s["nr"]}).json()["freigaben"]
    assert len(neu) == 1 and neu[0]["nr"] > f["nr"]
    assert "Stand 2" in k.get(ansicht, params={"a": abruf}).text
    assert len(list((lernraum_ordner / "freigaben" / fid).iterdir())) == 4   # der alte Stand ist weg

    assert c.delete(f"/api/lernraum/freigaben/{fid}").status_code == 200
    neutral = httpx.get(link + "/nichts")
    for pfad in (ansicht, f"/laden/{fid}"):
        r = k.get(pfad, params={"a": abruf})
        assert (r.status_code, r.content) == (404, neutral.content)
    assert k.get("/stand").json()["freigaben"] == [] and c.delete(f"/api/lernraum/freigaben/{fid}").status_code == 404
    assert c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"] == fid


def test_abruf_noetig(c, raum, gebaut):
    link, k, abruf = raum
    fid = c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"]
    neutral = httpx.get(link + "/nichts").content
    for a in (None, "", "falsch", k.headers["X-Raum-Sitzung"]):
        r = k.get(f"/lernseite/{fid}", params={"a": a} if a is not None else {})
        assert (r.status_code, r.content) == (404, neutral)
    # nicht Freigegebenes sieht genauso aus wie etwas, das es nicht gibt (US2, 4)
    for kennung in (gebaut.slug, "x", "%2e%2e%2fprojekt.json"):
        r = k.get(f"/lernseite/{kennung}", params={"a": abruf})
        assert (r.status_code, r.content) == (404, neutral)
    c.post(f"/api/lernraum/teilnehmer/{_stand(c)['teilnehmer'][0]['id']}/entfernen")
    assert k.get(f"/lernseite/{fid}", params={"a": abruf}).status_code == 404


def test_ohne_austausch_die_reine_seite(c, raum, gebaut, monkeypatch):
    _, k, abruf = raum
    monkeypatch.setattr(freigaben, "dienst", lambda name: None)
    fid = c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"]
    r = k.get(f"/laden/{fid}", params={"a": abruf})
    assert r.text == "<html><body>Stand 1</body></html>" and r.headers["content-disposition"].startswith("attachment")


def test_projekt_nicht_freigebbar(c, raum, gebaut, monkeypatch):
    def grund(slug):
        r = c.post("/api/lernraum/freigaben/projekt", json={"slug": slug})
        return r.status_code, r.json()["detail"]

    assert grund("gibt-es-nicht") == (404, "projekt_fehlt")
    assert grund(Projekt.anlegen("Leer").slug) == (409, "keine_seite")
    monkeypatch.setattr(freigaben, "_laeuft_vorgang", lambda slug: True)
    assert grund(gebaut.slug) == (409, "vorgang_laeuft")
    assert _stand(c)["freigaben"] == []


def _datei(c, name, daten=b"%PDF-1.7"):
    return c.post("/api/lernraum/freigaben/datei", files={"datei": (name, daten)})


def test_datei_freigeben(c, raum):
    _, k, abruf = raum
    fid = _datei(c, "Übung <b>1</b>.PDF", b"%PDF inhalt").json()["id"]
    f = k.get("/stand").json()["freigaben"][0]
    assert (f["art"], f["titel"], f["groesse"]) == ("datei", "b>.PDF", 11)   # „/“ trennt Pfade
    r = k.get(f"/laden/{fid}", params={"a": abruf})
    assert r.content == b"%PDF inhalt" and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment") and r.headers["x-content-type-options"] == "nosniff"
    assert k.get(f"/lernseite/{fid}", params={"a": abruf}).status_code == 404


@pytest.mark.parametrize("name", ["a.html", "a.svg", "a.exe", "a.pdf.js", "ohne", ".pdf", "", "a.htm"])
def test_datei_endung(c, raum, name):
    r = _datei(c, name)
    assert r.status_code in (400, 422) and _stand(c)["freigaben"] == []


@pytest.mark.parametrize("roh, soll", [("C:\\Users\\x\\Blatt.docx", "Blatt.docx"), ("../../a.txt", "a.txt"),
                                       ("a\u202efdp.png", "afdp.png"), ("x" * 300 + ".jpeg", "x" * 115 + ".jpeg")])
def test_dateiname(roh, soll):
    assert freigaben.dateiname_pruefen(roh) == soll


def test_datei_grenzen(c, raum, monkeypatch, lernraum_ordner):
    assert _datei(c, "a.pdf", b"").json()["detail"] == "leer"
    monkeypatch.setattr(freigaben, "MAX_DATEI", 1000)
    assert _datei(c, "a.pdf", b"x" * 1001).status_code == 413
    assert _datei(c, "a.pdf", b"x" * 200_000).json()["detail"] == "zu_gross"   # schon beim Zählen
    assert c.post("/api/lernraum/freigaben/datei").status_code == 400
    for i in range(20):
        assert _datei(c, f"{i}.pdf").status_code == 200
    assert _datei(c, "zu-viel.pdf").json()["detail"] == "dateien_voll"
    assert len(list((lernraum_ordner / "freigaben").iterdir())) == 20


def test_ordner_beim_beenden_und_beim_naechsten_start_leer(c, raum, lernraum_ordner, monkeypatch):
    _datei(c, "a.pdf")
    assert (lernraum_ordner / "freigaben").exists()
    monkeypatch.setattr(betrieb, "ABSCHIED_S", 0)
    c.post("/api/lernraum/beenden")
    assert not (lernraum_ordner / "freigaben").exists()
    (lernraum_ordner / "freigaben" / "rest").mkdir(parents=True)   # Absturz
    _starten(c, "wlan")
    assert not (lernraum_ordner / "freigaben").exists()
