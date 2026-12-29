"""Schnittstelle nach außen (specs/016-lernraum/contracts/raum.md): feste Routen, Geheimnis, Grenzen, Beitritt."""
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.testclient import TestClient

from genut.config import node_befehl
from genut.funktionen.lernraum import raum_app as modul
from genut.funktionen.lernraum.raum_app import raum_app
from genut.funktionen.lernraum.zustand import DA_S, Raum

from .hilfen import ADRESSE, beitreten, geraet, kopf, kunde, offener_raum

KOPFZEILEN = {"x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "cache-control": "no-store",
              "x-robots-tag": "noindex"}


@pytest.fixture
def raum():
    return offener_raum()


@pytest.fixture
def k(raum):
    return kunde(raum)


def _gleich(a, b) -> bool:
    return (a.status_code, a.content, dict(a.headers)) == (b.status_code, b.content, dict(b.headers))


# ---------------------------------------------------------------- Routenliste, Geheimnis (SC-005)

def test_routenliste_vollstaendig(raum):
    """Wer hier eine Route ergänzt, ergänzt zuerst contracts/raum.md."""
    ist = {(m, r.path) for r in modul.routen(raum).routes for m in r.methods}
    assert ist == {("GET", "/"), ("GET", "/raum.css"), ("GET", "/raum.js"), ("GET", "/texte.js"), ("GET", "/da"),
                   ("POST", "/beitreten"), ("GET", "/stand"), ("POST", "/antwort"), ("POST", "/chat"),
                   ("GET", "/lernseite/{id}"), ("GET", "/laden/{id}")}


def test_keine_route_von_genut_erreichbar(raum):
    from genut.server import app as genut_app

    k = TestClient(raum_app(raum), base_url=ADRESSE, follow_redirects=False)
    neutral = k.get("/gibt-es-nicht")
    assert neutral.status_code == 404
    pfade = [(m, r.path) for r in _alle_routen(genut_app.routes) for m in (getattr(r, "methods", None) or {"GET"})]
    assert len(pfade) > 100
    for methode, pfad in pfade:
        pfad = re.sub(r"\{[^}]+\}", "x", pfad) or "/"
        for vor in ("", f"/r/{raum.geheimnis}"):
            if vor and (methode, pfad) in {("GET", "/"), ("HEAD", "/")}:
                continue   # die Raumseite selbst
            if vor and (methode, pfad) == ("GET", "/texte.js"):   # der Raum hat eine eigene Datei dieses Namens
                assert k.get(vor + pfad).content == (modul.OBERFLAECHE / "texte.js").read_bytes()
                continue
            r = k.request(methode, vor + pfad, headers={"X-Genut": "1"})
            assert r.status_code == 404, (methode, vor + pfad)
            if methode != "HEAD":
                assert _gleich(r, neutral), (methode, vor + pfad)


def _alle_routen(routen):
    for r in routen:
        if unter := getattr(r, "routes", None) or getattr(getattr(r, "original_router", None), "routes", None):
            yield from _alle_routen(unter)
        elif getattr(r, "path", None) is not None:
            yield r


@pytest.mark.parametrize("pfad", ["/", "/r", "/r/", "/r/falsch/", "/r/falsch/da", "/docs", "/openapi.json", "/redoc",
                                  "/r/%s/openapi.json", "/r/%s/docs", "/r/%s/da/", "/r/%s//da", "/r/%s/../da",
                                  "/r/%s/raum.html", "/r/%sx/da", "/x/r/%s/da", "/r/%s/..%%2f..%%2fconfig.toml"])
def test_alles_andere_gleich_neutral(raum, pfad):
    k = TestClient(raum_app(raum), base_url=ADRESSE, follow_redirects=False)
    pfad = pfad.replace("%s", raum.geheimnis).replace("%%", "%")
    assert _gleich(k.get(pfad), k.get("/irgendwas"))


@pytest.mark.parametrize("methode", ["PUT", "DELETE", "PATCH", "OPTIONS", "POST"])
def test_falsche_methode_gleich_neutral(k, methode):
    assert _gleich(k.request(methode, "da"), k.get("gibt-es-nicht"))


def test_ohne_schraegstrich_zur_raumseite(raum):
    k = TestClient(raum_app(raum), base_url=ADRESSE, follow_redirects=False)
    r = k.get(f"/r/{raum.geheimnis}")
    assert r.status_code == 307 and r.headers["location"] == f"/r/{raum.geheimnis}/"


# ---------------------------------------------------------------- Host

def test_host_muss_stimmen(raum):
    app = raum_app(raum)
    for host in ("127.0.0.1", "evil.example", "abc-def.trycloudflare.com.evil.example"):
        r = TestClient(app, base_url=f"https://{host}").get(f"/r/{raum.geheimnis}/da")
        assert r.status_code == 404
    assert TestClient(app, base_url=ADRESSE).get(f"/r/{raum.geheimnis}/da").json() == {"kennung": raum.kennung, "offen": True}
    raum.absperren(True)
    assert kunde(raum).get("da").json()["offen"] is False


def test_probe_adresse_reicht_fuer_die_pruefung():
    raum = Raum("tunnel")
    k = kunde(raum)
    assert k.get("da").status_code == 404
    raum.probe_adresse(ADRESSE)
    assert k.get("da").json() == {"kennung": raum.kennung, "offen": False}


# ---------------------------------------------------------------- Kopfzeilen, Seite, Grenzen

def test_kopfzeilen_ueberall(k):
    for r in (k.get("da"), k.get(""), k.get("raum.js"), k.get("nichts"), k.get("stand"), k.post("beitreten")):
        assert {n: r.headers.get(n) for n in KOPFZEILEN} == KOPFZEILEN, r.url
        assert "server" not in r.headers and "set-cookie" not in r.headers


def test_raumseite(k):
    r = k.get("")
    assert r.status_code == 200 and r.headers["content-type"] == "text/html; charset=utf-8"
    csp = r.headers["content-security-policy"]
    assert csp.startswith("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                          "connect-src 'self'; frame-src 'self'; frame-ancestors http://127.0.0.1:* http://localhost:*")
    assert "<script>" not in r.text and " on" not in re.sub(r">[^<]*<", "><", r.text)   # sonst sperrt die CSP
    assert k.get("raum.js").headers["content-type"].startswith("text/javascript")
    assert k.get("texte.js").headers["content-type"].startswith("text/javascript")
    css = k.get("raum.css")
    assert css.headers["content-type"].startswith("text/css") and "--accent:" in css.text


def test_raumtexte_haben_je_sprache_dieselben_schluessel():
    """`EN` ist bis 017 T035 leer; danach fehlt kein Text und keiner ist übrig, auch nicht in `schluss` und `fehler`."""
    quelle = (modul.OBERFLAECHE / "texte.js").read_text(encoding="utf-8")
    skript = quelle.replace("export ", "") + """
const namen = (o, vor = '') => Object.entries(o).flatMap(([k, w]) => (
  w && typeof w === 'object' && !Array.isArray(w) ? namen(w, `${vor}${k}.`) : [`${vor}${k}:${typeof w}`])).sort();
console.log(JSON.stringify([namen(DE), namen(EN)]));"""
    aus = subprocess.run([node_befehl(), "--input-type=module", "-e", skript], capture_output=True, text=True, encoding="utf-8",
                         timeout=30)
    assert aus.returncode == 0, aus.stderr
    de, en = json.loads(aus.stdout)
    assert len(de) >= 70 and en in ([], de)


def test_gepackt_wenn_erlaubt(k):
    assert k.get("raum.js", headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in k.get("raum.js", headers={"Accept-Encoding": "identity"}).headers


def test_koerper_hoechstens_4_kb(k, raum):
    gross = {"name": "Anna", "geraet": geraet(), "x": "y" * 5000}
    assert k.post("beitreten", json=gross).status_code == 413
    assert k.post("beitreten", content=iter([b"x" * 3000, b"x" * 3000]),
                  headers={"Content-Type": "application/json"}).status_code == 413
    assert raum.teilnehmer == {}


@pytest.mark.parametrize("koerper", [b"", b"{", b"[]", b"3", b"\xff", b"[" * 4000])
def test_kaputter_koerper(k, koerper):
    assert k.post("beitreten", content=koerper, headers={"Content-Type": "application/json"}).status_code == 422


def test_nur_json_sonst_koennte_eine_lernseite_beitreten(k, raum):
    """Eine freigegebene Seite kennt ihre Adresse. `text/plain` ginge ohne Vorabfrage, JSON nicht (FR-011)."""
    r = k.post("beitreten", content=b'{"name":"X","geraet":"%s"}' % geraet().encode(),
               headers={"Content-Type": "text/plain", "Origin": "null"})
    assert r.status_code == 415 and raum.teilnehmer == {}
    assert k.options("beitreten", headers={"Origin": "null", "Access-Control-Request-Method": "POST"}).status_code == 404


# ---------------------------------------------------------------- Beitritt und Abfragen

def test_beitreten_und_stand(k, raum):
    ich = beitreten(k)
    assert set(ich) == {"id", "name", "sitzung", "abruf"} and ich["name"] == "Anna"
    s = k.get("stand", params={"seit": 0}, headers=kopf(ich)).json()
    assert s["ich"]["name"] == "Anna" and s["raum"]["zustand"] == "offen" and s["freigaben"] == []
    assert k.get("stand", params={"seit": s["nr"]}, headers=kopf(ich)).json() == {"nr": s["nr"]}
    assert set(k.get("stand", params={"seit": "quatsch"}, headers=kopf(ich)).json()) >= {"raum", "ich"}


def test_stand_ohne_sitzung(k, raum):
    ich = beitreten(k)
    for kopfzeile in ({}, {"X-Raum-Sitzung": "falsch"}, {"X-Raum-Sitzung": ich["abruf"]}, {"X-Raum-Sitzung": ich["id"]}):
        r = k.get("stand", headers=kopfzeile)
        assert r.status_code == 403 and r.json() == {"fehler": "sitzung"}


def test_wiederkommen_trotz_absperrung(k, raum):
    ich = beitreten(k)
    raum.absperren(True)
    r = k.post("beitreten", json={"name": "Ben", "geraet": geraet(2)})
    assert r.status_code == 403 and r.json() == {"fehler": "abgesperrt"}
    assert k.get("stand", headers=kopf(ich)).json()["raum"]["zustand"] == "abgesperrt"


def test_entfernt_sofort_draussen(k, raum):
    ich = beitreten(k)
    raum.entfernen(ich["id"])
    assert k.get("stand", headers=kopf(ich)).status_code == 403
    r = k.post("beitreten", json={"name": "Anna", "geraet": geraet()})
    assert r.status_code == 403 and r.json() == {"fehler": "entfernt"}


def test_voll_name_und_zu_viele(k, raum):
    r = k.post("beitreten", json={"name": "  ", "geraet": geraet()})
    assert r.status_code == 422 and r.json() == {"fehler": "name"}
    for i in range(60):
        beitreten(k, "P", i)
    r = k.post("beitreten", json={"name": "Z", "geraet": geraet(99)})
    assert r.status_code == 409 and r.json() == {"fehler": "voll"}
    codes = [k.post("beitreten", json={"name": "Z", "geraet": geraet(99)}).status_code for _ in range(70)]
    assert codes[:58] == [409] * 58 and codes[58:] == [429] * 12


def test_vierzig_auf_einmal(raum):
    k = kunde(raum)
    with ThreadPoolExecutor(40) as pool:
        alle = list(pool.map(lambda i: beitreten(k, "Kind", i), range(40)))
    assert len({a["name"] for a in alle}) == len({a["sitzung"] for a in alle}) == 40


def test_abfrage_haelt_anwesend():
    t = [0.0]
    raum = offener_raum(uhr=lambda: t[0])
    k = kunde(raum)
    ich = beitreten(k)
    t[0] = DA_S + 5
    assert raum.anzahl_da() == 0
    k.get("stand", headers=kopf(ich))
    assert raum.anzahl_da() == 1


def test_nach_dem_beenden(k, raum):
    ich = beitreten(k)
    raum.beenden()
    assert k.get("stand", headers=kopf(ich)).json() == {"beendet": True}
    neutral = k.get("nichts")
    for r in (k.get(""), k.get("da"), k.get("raum.js"), k.get("stand"),
              k.post("beitreten", json={"name": "Ben", "geraet": geraet(2)})):
        assert _gleich(r, neutral), r.url


# ---------------------------------------------------------------- Protokolle

def test_nichts_im_protokoll(k, raum, caplog, capfd):
    with caplog.at_level("DEBUG", logger="genut"), caplog.at_level("DEBUG", logger="uvicorn"):
        ich = beitreten(k, "Geheimer Name")
        k.get("stand", headers=kopf(ich))
    text = "".join(r.getMessage() for r in caplog.records if r.name.startswith(("genut", "uvicorn"))) + "".join(capfd.readouterr())
    assert "Geheimer Name" not in text and ich["sitzung"] not in text


@pytest.mark.parametrize("koerper, typ, grund", [
    (b"", "application/json", "422 form"), (b'{"name":"Geheimer Name"}', "text/plain", "415 form"),
    (b'{"name":"Geheimer Name","geraet":"kurz"}', "application/json", "422 geraet"),
])
def test_abgelehnter_beitritt_steht_mit_grund_im_protokoll(k, raum, caplog, koerper, typ, grund):
    """Ohne Grund war am 2026-12-26 nicht zu klären, warum ein Handy nicht hereinkam. Name, Gerät und Link fehlen."""
    with caplog.at_level("INFO", logger="genut"):
        k.post("beitreten", content=koerper, headers={"Content-Type": typ})
    assert f"Beitreten abgelehnt: {grund}" in caplog.text and f"{len(koerper)} Byte" in caplog.text
    assert "Geheimer Name" not in caplog.text and raum.geheimnis not in caplog.text and "kurz" not in caplog.text


def test_andrang_fuellt_das_protokoll_nicht(k, raum, caplog):
    raum.uhr = lambda: 1.0
    with caplog.at_level("INFO", logger="genut"):
        for _ in range(130):
            k.post("beitreten", json={})
    assert caplog.text.count("abgelehnt") <= 21


def test_fremder_host_steht_einmal_im_protokoll(raum, caplog):
    fremd = TestClient(raum_app(raum), base_url="https://evil.example")
    with caplog.at_level("INFO", logger="genut"):
        for _ in range(3):
            fremd.get(f"/r/{raum.geheimnis}/da")
    assert caplog.text.count("unbekannten Adresse") == 1
    assert "evil" not in caplog.text and raum.geheimnis not in caplog.text
