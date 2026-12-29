"""Eigene Adresse mit eigenem Cloudflare-Tunnel (Feature 019): Angaben prüfen, speichern, testen, starten.

Alles mit der Attrappe: Mit einer echten Domain hat es noch niemand ausprobiert."""
import base64
import json
import os
import socket
import sys
import time
from pathlib import Path

import httpx
import pytest

from genut import config, env_datei, hinweise, vorgang
from genut.funktionen.lernraum import eigen, programm, routen, tunnel
from genut.funktionen.lernraum.raum_server import RaumServer
from genut.funktionen.lernraum.tunnel import Tunnel
from genut.funktionen.lernraum.zustand import Raum

from .hilfen import freier_port, schluessel
from .test_routen import _schueler, _stand, _warten, c  # noqa: F401  (Fixture)

API = "/api/lernraum/eigen"
KEY = schluessel()


# ---------------------------------------------------------------- Angaben

@pytest.mark.parametrize("roh, soll", [
    ("unterricht.schule.at", "unterricht.schule.at"), (" https://Unterricht.Schule.at/ \n", "unterricht.schule.at"),
    ("schule.at", "schule.at"), ("https://müller.at", "xn--mller-kva.at"), ("a-b.co.uk", "a-b.co.uk")])
def test_adresse_lesen(roh, soll):
    assert eigen.adresse_lesen(roh) == soll


@pytest.mark.parametrize("roh", [
    None, 5, "", "schule", "http://unterricht.schule.at", "https://unterricht.schule.at/pfad", "unterricht.schule.at:8443",
    "https://x@schule.at", "127.0.0.1", "192.168.1.20", "https://[::1]", "localhost", "drucker.local", "server.lan", "x.internal",
    "a..at", "-a.schule.at", "a_b.schule.at", "worte.trycloudflare.com", "x" * 300 + ".at", "schule.at?x=1", "schule.at\nfoo.at", "10.1"])
def test_adresse_ungueltig(roh):
    with pytest.raises(eigen.Ungueltig) as e:
        eigen.adresse_lesen(roh)
    assert e.value.grund == "adresse_form"


@pytest.mark.parametrize("roh", [
    KEY, f"  {KEY}\n", f"cloudflared.exe service install {KEY}", f"sudo cloudflared service install {KEY}",
    f"docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token {KEY}", f'cloudflared tunnel run --token "{KEY}"'])
def test_schluessel_auch_aus_dem_ganzen_befehl(roh):
    assert eigen.schluessel_lesen(roh) == KEY


@pytest.mark.parametrize("roh", [
    None, 5, "", "quatsch", "eyJ" + "x" * 100, KEY[:-30], base64.b64encode(json.dumps({"a": "x" * 60, "t": "y"}).encode()).decode(),
    base64.b64encode(json.dumps([1] * 60).encode()).decode(), "x" * 100_000])
def test_schluessel_ungueltig(roh):
    with pytest.raises(eigen.Ungueltig) as e:
        eigen.schluessel_lesen(roh)
    assert e.value.grund == "schluessel_form"
    assert not isinstance(roh, str) or len(roh) < 8 or roh not in str(e.value)


@pytest.mark.parametrize("roh", [None, True, "18765", 80, 0, 65536, 18765.0, 8765])   # 8765: dort läuft genUt selbst
def test_port_ungueltig(roh):
    with pytest.raises(eigen.Ungueltig) as e:
        eigen.port_lesen(roh)
    assert e.value.grund == "port_form"


# ---------------------------------------------------------------- Speichern

def test_speichern_lesen_entfernen(eigen_dateien):
    cfg, env = eigen_dateien
    env.write_text("GEMINI_API_KEY=bleibt\n", encoding="utf-8")
    assert eigen.zugang() is None
    eigen.speichern("https://Unterricht.schule.at/", 18801, f"cloudflared service install {KEY}")
    z = eigen.zugang()
    assert (z.adresse, z.port, z.schluessel) == ("https://unterricht.schule.at", 18801, KEY)
    assert KEY not in repr(z) and KEY not in cfg.read_text(encoding="utf-8")
    assert env.read_text(encoding="utf-8") == f"GEMINI_API_KEY=bleibt\nGENUT_LERNRAUM_TOKEN={KEY}\n"
    if os.name != "nt":
        assert env.stat().st_mode & 0o777 == 0o600
    eigen.speichern("raum.schule.at", 18802, None)            # der Schlüssel bleibt
    assert eigen.zugang().adresse == "https://raum.schule.at" and eigen.zugang().schluessel == KEY
    eigen.entfernen()
    assert eigen.zugang() is None and env.read_text(encoding="utf-8") == "GEMINI_API_KEY=bleibt\n"
    assert "schule.at" not in cfg.read_text(encoding="utf-8")


def test_ohne_schluessel_wird_nichts_gespeichert(eigen_dateien):
    cfg, env = eigen_dateien
    for angaben in (("raum.schule.at", 18801, None), ("raum.schule.at", 18801, ""), ("quatsch", 18801, KEY), ("raum.schule.at", 1, KEY)):
        with pytest.raises(eigen.Ungueltig):
            eigen.speichern(*angaben)
    assert not env.exists() and eigen.zugang() is None


def test_halb_gespeichert_gibt_es_nicht(eigen_dateien, monkeypatch):
    cfg, env = eigen_dateien
    eigen.speichern("raum.schule.at", 18801, KEY)
    vorher = cfg.read_bytes(), env.read_bytes()

    def voll(*a):
        raise OSError("Platte voll")
    monkeypatch.setattr(config, "_atomar_schreiben", voll)
    with pytest.raises(eigen.Ungueltig) as e:
        eigen.speichern("neu.schule.at", 18802, schluessel("z"))
    assert e.value.grund == "speichern" and (cfg.read_bytes(), env.read_bytes()) == vorher


@pytest.mark.parametrize("zeilen", ['adresse = "127.0.0.1"', 'adresse = "raum.schule.at"\nport = "x"', 'adresse = 5', 'port = 18801'])
def test_kaputte_eintraege_von_hand(eigen_dateien, zeilen):
    cfg, env = eigen_dateien
    cfg.write_text(f"[lernraum]\n{zeilen}\n", encoding="utf-8")
    env.write_text(f"{eigen.TOKEN}={KEY}\n", encoding="utf-8")
    config.laden.cache_clear()
    assert eigen.zugang() is None


def test_schluessel_wird_geschwaerzt(eigen_dateien):
    eigen.speichern("raum.schule.at", 18801, KEY)
    assert KEY not in vorgang.schwaerzen(f"Fehler mit {KEY} im Text")


# ---------------------------------------------------------------- Fester Port

def test_fester_port_gleich_wieder_frei():
    """Nächste Gruppe: derselbe Port sofort noch einmal, obwohl gerade jemand verbunden war."""
    port = freier_port()
    for _ in range(3):
        raum = Raum("eigen")
        s = RaumServer(raum, port)
        raum.oeffnen(f"http://127.0.0.1:{port}")
        s.starten()
        with httpx.Client() as k:
            assert k.get(raum.link() + "/da").status_code == 200
            s.beenden()


def test_belegter_port_wird_gemeldet():
    with socket.create_server(("127.0.0.1", 0)) as fremd, pytest.raises(OSError):
        RaumServer(Raum("eigen"), fremd.getsockname()[1])


# ---------------------------------------------------------------- Tunnel

@pytest.fixture
def lauf(eigene_attrappe, tmp_path, monkeypatch):
    monkeypatch.setattr(tunnel, "PAUSEN_S", (0.1,))
    offen = []

    def starten(verhalten="gut", geheim=KEY):
        monkeypatch.setenv("GENUT_ATTRAPPE", verhalten)
        raum = Raum("eigen")
        server = RaumServer(raum, eigene_attrappe.port)
        server.starten()
        t = Tunnel(raum, server.port, Path("cloudflared"),
                   eigen.Zugang(eigene_attrappe.adresse, eigene_attrappe.port, geheim))
        t.starten()
        offen.append((t, server))
        return raum, t
    yield starten
    for t, server in offen:
        t.beenden()
        server.beenden()


def _bis(bedingung, frist=15):
    ende = time.monotonic() + frist
    while not (wert := bedingung()):
        assert time.monotonic() < ende, "Frist abgelaufen"
        time.sleep(0.03)
    return wert


def test_eigene_adresse(lauf, eigene_attrappe):
    raum, _ = lauf()
    _bis(raum.laeuft)
    assert raum.adresse == eigene_attrappe.adresse
    assert httpx.get(raum.link() + "/da").json()["kennung"] == raum.kennung


def test_nach_abbruch_dieselbe_adresse(lauf, monkeypatch):
    raum, _ = lauf("faellt_um")
    _bis(raum.laeuft)
    alt = raum.link()
    monkeypatch.setenv("GENUT_ATTRAPPE", "gut")
    _bis(lambda: raum.getrennt)
    _bis(lambda: not raum.getrennt)
    assert raum.link() == alt and raum.adresse_neu is False


@pytest.mark.parametrize("verhalten", ["schluessel_falsch", "schluessel_kaputt"])
def test_falscher_schluessel(lauf, caplog, verhalten):
    raum, _ = lauf(verhalten)
    _bis(lambda: raum.zustand == "fehler", 6)   # nicht die Frist abwarten
    assert raum.fehler["art"] == "schluessel"
    assert KEY not in caplog.text and "Unauthorized" not in caplog.text


@pytest.mark.parametrize("ips, antwort, art", [
    ([], (None, None), "eigen_dns"), (["127.0.0.1"], (502, None), "eigen_port"), (["127.0.0.1"], (404, None), "eigen_ziel"),
    (["127.0.0.1"], (530, None), "eigen_ziel"), (["127.0.0.1"], (302, None), "eigen_ziel"), (["127.0.0.1"], (200, "00000000"), "eigen_ziel"),
    (["127.0.0.1"], (None, None), "unerreichbar"), (None, (None, None), "unerreichbar")])
def test_grund_von_aussen(lauf, monkeypatch, ips, antwort, art):
    monkeypatch.setattr(tunnel, "EIGEN_S", 0.5)
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ips)
    monkeypatch.setattr(tunnel, "_antwort", lambda *a: antwort)
    raum, _ = lauf()
    _bis(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == art and raum.link() is None


def test_schluessel_nur_in_der_umgebung(lauf, eigene_attrappe, tmp_path, monkeypatch):
    """Weder die Aufrufzeile des Tunnels noch die des Wächters zeigt ihn (Prozessliste)."""
    befehle, echt = [], tunnel.subprocess.Popen

    def merken(befehl, **kw):
        befehle.append((befehl, kw["env"]))
        return echt(befehl, **kw)
    monkeypatch.setattr(tunnel.subprocess, "Popen", merken)
    monkeypatch.setenv("TUNNEL_URL", "http://localhost:1")
    raum, _ = lauf()
    _bis(raum.laeuft)
    (befehl, umgebung), = befehle
    assert umgebung["TUNNEL_TOKEN"] == KEY and "TUNNEL_URL" not in umgebung and "TUNNEL_TOKEN" not in os.environ
    assert not any(KEY in str(teil) for teil in befehl) and befehl[-1] == "run" and "--url" not in befehl
    if sys.platform == "linux":
        zeilen = [p.read_bytes() for p in Path("/proc").glob("[0-9]*/cmdline") if os.access(p, os.R_OK)]
        assert any(b"tunnel_attrappe" in z for z in zeilen) and not any(KEY.encode() in z for z in zeilen)


# ---------------------------------------------------------------- Routen

@pytest.fixture
def bestaetigt(c, eigene_attrappe):  # noqa: F811
    hinweise.bestaetigen("lernraum_eigen", routen.HINWEIS_EIGEN.version)
    return c


def _speichern(c, attrappe, **anders):  # noqa: F811
    return c.put(API, json={"adresse": attrappe.host, "port": attrappe.port, "schluessel": KEY, **anders})


@pytest.mark.parametrize("methode, pfad", [("PUT", ""), ("DELETE", ""), ("POST", "/testen")])
def test_schreibschutz(c, methode, pfad):  # noqa: F811
    for kopf in ({"X-Genut": "0"}, {"Origin": "https://evil.example"}):
        assert c.request(methode, API + pfad, json={}, headers=kopf).status_code == 403


def test_ohne_eintrag_bleibt_alles(c, eigene_attrappe, monkeypatch):  # noqa: F811
    assert c.get(API).json() == {"adresse": "", "port": eigen.PORT, "schluessel": False, "eingerichtet": False, "test": None}
    for pfad, koerper in (("/eigen/testen", None), ("/starten", {"weg": "eigen"})):
        r = c.post("/api/lernraum" + pfad, json=koerper)
        assert (r.status_code, r.json()["detail"]) == (409, "eigen_fehlt")


def test_erst_der_hinweis(c, eigene_attrappe, eigen_dateien):  # noqa: F811
    r = _speichern(c, eigene_attrappe)
    assert r.status_code == 409 and r.json()["hinweis"] == "lernraum_eigen" and not eigen_dateien[1].exists()


def test_antworten_ohne_schluessel(bestaetigt, eigene_attrappe):
    c = bestaetigt  # noqa: F811
    antworten = [_speichern(c, eigene_attrappe), c.get(API), c.get("/api/lernraum/stand"), c.get("/api/einstellungen"),
                 _speichern(c, eigene_attrappe, adresse="quatsch"), _speichern(c, eigene_attrappe, port=KEY),
                 _speichern(c, eigene_attrappe, schluessel=[KEY]), c.put(API, content=KEY)]
    assert [r.status_code for r in antworten] == [200, 200, 200, 200, 422, 422, 422, 422]
    assert not any(KEY in r.text for r in antworten)
    assert antworten[1].json() == {"adresse": eigene_attrappe.host, "port": eigene_attrappe.port, "schluessel": True,
                                   "eingerichtet": True, "test": None}
    assert c.delete(API).json()["eingerichtet"] is False


def _test_ende(c):  # noqa: F811
    return _bis(lambda: (t := c.get(API).json()["test"]) and t["zustand"] != "laeuft" and t)


def test_testen_dann_zwei_gruppen(bestaetigt, eigene_attrappe):
    c = bestaetigt  # noqa: F811
    _speichern(c, eigene_attrappe)
    assert c.post(API + "/testen").status_code == 202
    assert _test_ende(c) == {"zustand": "gut", "fehler": None}
    assert _stand(c)["raum"] is None                                  # nichts bleibt offen
    with pytest.raises(httpx.HTTPError):
        httpx.get(eigene_attrappe.adresse)
    links = []
    for name in ("Anna", "Ben"):
        assert c.post("/api/lernraum/starten", json={"weg": "eigen"}).status_code == 202
        s = _warten(c, lambda s: s["raum"] and s["raum"]["zustand"] == "offen")
        links.append(s["raum"]["link"])
        for r in (c.post(API + "/testen"), _speichern(c, eigene_attrappe), c.delete(API)):
            assert (r.status_code, r.json()["detail"]) == (409, "laeuft")   # nicht unter dem laufenden Raum wegziehen
        _schueler(links[-1], name)
        assert [t["name"] for t in _stand(c)["teilnehmer"]] == [name]
        c.post("/api/lernraum/beenden")
    assert links[0].split("/r/")[0] == links[1].split("/r/")[0] == eigene_attrappe.adresse and links[0] != links[1]


def test_testen_scheitert_dann_andere_wege(bestaetigt, eigene_attrappe, tunnel_attrappe, monkeypatch):
    c = bestaetigt  # noqa: F811
    _speichern(c, eigene_attrappe)
    monkeypatch.setenv("GENUT_ATTRAPPE", "schluessel_falsch")
    c.post(API + "/testen")
    assert _test_ende(c) == {"zustand": "fehler", "fehler": "schluessel"}
    c.post("/api/lernraum/starten", json={"weg": "eigen"})
    s = _warten(c, lambda s: s["raum"] and s["raum"]["zustand"] == "fehler")
    assert s["raum"]["fehler"]["art"] == "schluessel"
    monkeypatch.setenv("GENUT_ATTRAPPE", "gut")
    assert c.post("/api/lernraum/starten", json={"weg": "tunnel"}).status_code == 202   # Gratis-Tunnel als Ausweg
    _warten(c, lambda s: s["raum"] and s["raum"]["zustand"] == "offen")


def test_port_belegt(bestaetigt, eigene_attrappe):
    c = bestaetigt  # noqa: F811
    _speichern(c, eigene_attrappe)
    with socket.create_server(("127.0.0.1", eigene_attrappe.port)):
        r = c.post("/api/lernraum/starten", json={"weg": "eigen"})
        assert (r.status_code, r.json()["detail"]) == (409, "port_belegt")
        c.post(API + "/testen")
        assert _test_ende(c) == {"zustand": "fehler", "fehler": "port_belegt"}


def test_beenden_bricht_den_test_ab(bestaetigt, eigene_attrappe, raumbetrieb, monkeypatch):
    c = bestaetigt  # noqa: F811
    _speichern(c, eigene_attrappe)
    monkeypatch.setenv("GENUT_ATTRAPPE", "nie")
    c.post(API + "/testen")
    r = c.post("/api/lernraum/starten", json={"weg": "wlan"})
    assert (r.status_code, r.json()["detail"]) == (409, "test_laeuft")
    start = time.monotonic()
    raumbetrieb.herunterfahren()
    assert time.monotonic() - start < 10 and c.get(API).json()["test"] is None
    with socket.create_server(("127.0.0.1", eigene_attrappe.port)):
        pass


def test_programm_fehlt(bestaetigt, eigene_attrappe, monkeypatch):
    c = bestaetigt  # noqa: F811
    _speichern(c, eigene_attrappe)
    monkeypatch.setattr(programm, "vorhanden", lambda: None)
    assert c.post(API + "/testen").json()["detail"] == "programm_fehlt"


def test_env_datei_der_tests_ist_nie_die_echte(eigen_dateien):
    assert env_datei.pfad() == eigen_dateien[1]
