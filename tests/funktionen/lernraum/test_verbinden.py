"""Mit einem Lernraum verbinden und eine Lernseite übernehmen (FR-015, FR-016, research R10).

Der Link kommt von einem Menschen, die Antworten von einem fremden Rechner: Beides wird vor der Verwendung geprüft."""
import gzip
import ipaddress
import time

import httpx
import pytest

from genut import funktionen
from genut.funktionen.lernraum import freigaben, raum_server, verbinden
from genut.projekt import Projekt

from .test_routen import _schueler, _starten, c, gebaut  # noqa: F401  (Fixtures)

G = "a" * 32
TUNNEL = f"https://drei-kleine-worte.trycloudflare.com/r/{G}"
API = "/api/lernraum/verbinden"
FID, ABRUF = "0123456789abcdef", "b" * 32


@pytest.mark.parametrize("roh, soll", [
    (TUNNEL, TUNNEL), (f"  {TUNNEL}/ \n", TUNNEL), (TUNNEL + "#x", TUNNEL),
    (f"http://192.168.1.20:8123/r/{G}", f"http://192.168.1.20:8123/r/{G}"),
    (f"http://10.0.0.5:1/r/{G}/", f"http://10.0.0.5:1/r/{G}"), (f"http://172.31.255.1:65535/r/{G}", f"http://172.31.255.1:65535/r/{G}")])
def test_erlaubte_links(roh, soll):
    assert verbinden.link_pruefen(roh) == soll


@pytest.mark.parametrize("roh", [
    "", None, 5, "x" * 5000, "drei-kleine-worte.trycloudflare.com", TUNNEL.replace("https", "http"), TUNNEL[:-1], TUNNEL + "a",
    TUNNEL + "/lernseite/x", TUNNEL + "?a=1", TUNNEL.replace(".com", ".com.evil.example"), TUNNEL.replace(".com", ".com:8443"),
    TUNNEL.replace("https://", "https://x@"), f"https://a.b.trycloudflare.com/r/{G}", f"https://trycloudflare.com/r/{G}",
    f"https://evil.example/r/{G}", f"https://192.168.1.20:8123/r/{G}", f"http://192.168.1.20/r/{G}", f"http://127.0.0.1:8000/r/{G}",
    f"http://localhost:8000/r/{G}", f"http://8.8.8.8:80/r/{G}", f"http://169.254.169.254:80/r/{G}", f"http://172.32.0.1:80/r/{G}",
    f"http://100.64.0.1:80/r/{G}", f"http://192.168.1.20:0/r/{G}", f"http://192.168.1.20:65536/r/{G}", f"http://192.168.001.20:80/r/{G}",
    f"http://3232235796:80/r/{G}", f"http://[::1]:80/r/{G}", f"http://192.168.1.20:8123/r/{G}\nx", f"file:///r/{G}",
    f"http://١٩٢.168.1.20:80/r/{G}", f"javascript:alert(1)//r/{G}"])
def test_verbotene_links_ohne_verbindung(roh, monkeypatch):
    monkeypatch.setattr(verbinden, "_transport", lambda: pytest.fail("darf keine Verbindung aufbauen"))
    with pytest.raises(verbinden.Abgelehnt) as e:
        verbinden.pruefen(roh)
    assert e.value.grund == "link"


@pytest.fixture
def antwort(monkeypatch):
    """Ein nachgemachter fremder Rechner: antwort(funktion(request) -> httpx.Response); Liste der Anfragen."""
    anfragen = []

    def setzen(fn):
        def tun(request):
            anfragen.append(request)
            r = fn(request)
            # `content=` liest httpx schon beim Bauen aus; wie aus dem Netz kommt es nur als Strom
            return httpx.Response(r.status_code, headers=r.headers, stream=httpx.ByteStream(r.content)) if r.is_stream_consumed else r
        monkeypatch.setattr(verbinden, "_transport", lambda: httpx.MockTransport(tun))
        return anfragen
    return setzen


def _grund(fn, *a):
    with pytest.raises(verbinden.Abgelehnt) as e:
        fn(*a)
    return e.value.grund


def _gz(daten, kodierung="gzip"):
    return lambda r: httpx.Response(200, stream=httpx.ByteStream(daten), headers={"Content-Encoding": kodierung})


DA = {"kennung": "0a1b2c3d", "offen": True}


def test_pruefen(antwort):
    anfragen = antwort(lambda r: httpx.Response(200, json=DA))
    assert verbinden.pruefen(TUNNEL) == TUNNEL + "/"               # mit „/“: keine Weiterleitung
    assert [str(r.url) for r in anfragen] == [TUNNEL + "/da"]


@pytest.mark.parametrize("r, grund", [
    (lambda: httpx.Response(404), "kein_lernraum"), (lambda: httpx.Response(200, text="<html>"), "kein_lernraum"),
    (lambda: httpx.Response(200, json=[1]), "kein_lernraum"), (lambda: httpx.Response(200, json={"kennung": "<b>", "offen": True}), "kein_lernraum"),
    (lambda: httpx.Response(200, json={**DA, "offen": "ja"}), "kein_lernraum"),
    (lambda: httpx.Response(302, headers={"Location": "http://127.0.0.1:8000/"}), "kein_lernraum"),
    (lambda: httpx.Response(200, content=b"[" * 100_000), "kein_lernraum"), (lambda: httpx.Response(530), "nicht_erreichbar")])
def test_pruefen_kein_raum(antwort, r, grund):
    anfragen = antwort(lambda _: r())
    assert _grund(verbinden.pruefen, TUNNEL) == grund and len(anfragen) == 1


def test_nicht_erreichbar(antwort):
    def weg(request):
        raise httpx.ConnectError("weg", request=request)
    antwort(weg)
    assert _grund(verbinden.pruefen, TUNNEL) == "nicht_erreichbar"


# ---------------------------------------------------------------- Eigene Domains (019)

EIGEN = f"https://unterricht.schule.at/r/{G}"
CF4, CF6 = "104.16.1.2", "2606:4700::6810:102"


@pytest.fixture
def aufloesen(monkeypatch):
    """Was der Name ergibt; Liste der gefragten Namen."""
    gefragt = []

    def setzen(*adressen):
        def tun(host):
            gefragt.append(host)
            if not adressen:
                raise OSError("gibt es nicht")
            return list(adressen)
        monkeypatch.setattr(verbinden, "_aufloesen", tun)
        return gefragt
    return setzen


def test_eigene_domain_verbindet_mit_der_geprueften_adresse(antwort, aufloesen):
    """Der Name wird genau einmal aufgelöst: Ein zweites Mal könnte er woandershin zeigen."""
    gefragt = aufloesen(CF4)
    anfragen = antwort(lambda r: httpx.Response(200, json=DA))
    assert verbinden.pruefen(EIGEN + "/") == EIGEN + "/"
    (a,) = anfragen
    assert a.url.host == CF4 and a.headers["host"] == "unterricht.schule.at" and a.extensions["sni_hostname"] == "unterricht.schule.at"
    assert a.url.path == f"/r/{G}/da" and gefragt == ["unterricht.schule.at"]
    antwort(lambda r: httpx.Response(200, content=b"seite"))
    assert verbinden.laden(EIGEN, FID, ABRUF) == b"seite" and len(gefragt) == 2   # beim Laden wieder geprüft


def test_eigene_domain_ueber_ipv6_und_zweite_adresse(antwort, aufloesen):
    aufloesen(CF6, CF4)

    def nur_vier(request):
        if ":" in request.url.host:
            raise httpx.ConnectError("kein IPv6")
        return httpx.Response(200, json=DA)
    anfragen = antwort(nur_vier)
    assert verbinden.pruefen(EIGEN) == EIGEN + "/" and [a.url.host for a in anfragen] == [CF6, CF4]


@pytest.mark.parametrize("adressen", [
    ("127.0.0.1",), ("192.168.1.1",), ("10.0.0.1",), ("172.16.0.1",), ("169.254.169.254",), ("100.64.0.1",), ("0.0.0.0",), ("224.0.0.1",),
    ("8.8.8.8",), ("::1",), ("::",), ("fe80::1%eth0",), ("fd00::1",), ("::ffff:127.0.0.1",), ("::ffff:104.16.1.2",), ("64:ff9b::c0a8:101",),
    ("2002:7f00:1::",), ("2001:db8::1",), (CF4, "192.168.1.1"), (CF6, "::1"), ("quatsch",)])
def test_eigene_domain_nur_ueber_cloudflare(antwort, aufloesen, adressen):
    """Weder das eigene Netz noch der eigene Rechner, auch nicht als eine von mehreren Adressen."""
    aufloesen(*adressen)
    anfragen = antwort(lambda r: httpx.Response(200, json=DA))
    assert _grund(verbinden.pruefen, EIGEN) == "nicht_cloudflare"
    assert _grund(verbinden.laden, EIGEN, FID, ABRUF) == "nicht_cloudflare"
    assert anfragen == []


def test_eigene_domain_unbekannt(antwort, aufloesen):
    aufloesen()
    anfragen = antwort(lambda r: httpx.Response(200, json=DA))
    assert _grund(verbinden.pruefen, EIGEN) == "nicht_erreichbar" and anfragen == []


def test_eigene_domain_leitet_nicht_weiter_und_nimmt_keinen_proxy(antwort, aufloesen, monkeypatch):
    aufloesen(CF4)
    gebaut, echt = [], httpx.Client
    monkeypatch.setattr(verbinden.httpx, "Client", lambda **kw: gebaut.append(kw) or echt(**kw))
    anfragen = antwort(lambda r: httpx.Response(302, headers={"Location": "http://127.0.0.1:8765/"}))
    assert _grund(verbinden.pruefen, EIGEN) == "kein_lernraum" and len(anfragen) == 1
    assert gebaut[0]["trust_env"] is False and gebaut[0]["follow_redirects"] is False


@pytest.mark.parametrize("roh", [
    EIGEN.replace("https", "http"), EIGEN.replace(".at/", ".at:8443/"), EIGEN.replace("//", "//x@"), EIGEN.replace("//", "//x:y@"),
    f"https://127.0.0.1/r/{G}", f"https://2130706433/r/{G}", f"https://0x7f.1/r/{G}", f"https://127.1/r/{G}", f"https://[::1]/r/{G}",
    f"https://localhost/r/{G}", f"https://x.localhost/r/{G}", f"https://drucker.local/r/{G}", f"https://nas.lan/r/{G}",
    f"https://x.internal/r/{G}", f"https://1.0.168.192.in-addr.arpa/r/{G}", f"https://schule/r/{G}", f"https://schule.at./r/{G}",
    f"https://a_b.schule.at/r/{G}", f"https://-a.schule.at/r/{G}", f"https://schüle.at/r/{G}", f"https://schule.at%2e/r/{G}",
    f"https://schule.at\\@127.0.0.1/r/{G}", EIGEN + "/da", EIGEN + "?x=1"])
def test_eigene_domain_verbotene_formen(roh, monkeypatch):
    monkeypatch.setattr(verbinden, "_aufloesen", lambda host: pytest.fail("darf nicht auflösen"))
    assert _grund(verbinden.pruefen, roh) == "link"


# ---------------------------------------------------------------- Laden

def test_laden_gepackt_und_ungepackt(antwort):
    anfragen = antwort(_gz(gzip.compress(b"seite" * 1000)))
    assert verbinden.laden(TUNNEL, FID, ABRUF) == b"seite" * 1000
    assert str(anfragen[0].url) == f"{TUNNEL}/laden/{FID}?a={ABRUF}"
    antwort(lambda r: httpx.Response(200, content=b"seite"))
    assert verbinden.laden(TUNNEL, FID, ABRUF) == b"seite"


@pytest.mark.parametrize("fid, abruf", [("../stand", ABRUF), (FID[:-1], ABRUF), (FID.upper(), ABRUF), (FID, "x"), (FID, ABRUF[:-1] + "&"),
                                        (None, ABRUF), (FID, None), (FID + "\n", ABRUF)])
def test_laden_falsche_kennungen(antwort, fid, abruf):
    anfragen = antwort(lambda r: httpx.Response(200))
    assert _grund(verbinden.laden, TUNNEL, fid, abruf) == "freigabe_weg" and anfragen == []


def test_laden_grenzen(antwort, monkeypatch):
    monkeypatch.setattr(verbinden, "MAX_BYTES", 100_000)
    antwort(lambda r: httpx.Response(200, content=b"x" * 100_001))
    assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "zu_gross"
    antwort(_gz(gzip.compress(b"\0" * 50_000_000)))   # Bombe
    assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "zu_gross"
    for kopf in ("br", "gzip, gzip", "deflate"):
        antwort(_gz(b"x", kopf))
        assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "laden_fehler"
    for daten in (b"kein gzip", gzip.compress(b"abgeschnitten" * 100)[:-20]):
        antwort(_gz(daten))
        assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "laden_fehler"
    antwort(lambda r: httpx.Response(404))
    assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "freigabe_weg"
    antwort(lambda r: httpx.Response(302, headers={"Location": "http://127.0.0.1/"}))
    assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "freigabe_weg"


def test_laden_tropft(antwort, monkeypatch):
    """Ein Rechner, der ewig kleine Stücke schickt, hält genUt nicht fest."""
    class Tropfen(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                time.sleep(0.02)
                yield b"x"
    monkeypatch.setattr(verbinden, "FRIST_S", 0.3)
    antwort(lambda r: httpx.Response(200, stream=Tropfen()))
    start = time.monotonic()
    assert _grund(verbinden.laden, TUNNEL, FID, ABRUF) == "nicht_erreichbar" and time.monotonic() - start < 3


# ---------------------------------------------------------------- Routen gegen einen echten Raum

@pytest.fixture
def raum(c, gebaut, monkeypatch):  # noqa: F811
    monkeypatch.setattr(raum_server, "wlan_adresse", lambda: "127.0.0.1")
    monkeypatch.setattr(verbinden, "PRIVAT", (ipaddress.ip_network("127.0.0.0/8"),))
    monkeypatch.setattr(freigaben, "seite_auffrischen", lambda p: None)
    link = _starten(c, "wlan")["raum"]["link"]
    fid = c.post("/api/lernraum/freigaben/projekt", json={"slug": gebaut.slug}).json()["id"]
    return link, fid, _schueler(link)[1]["abruf"]


@pytest.mark.parametrize("pfad", ["/pruefen", "/uebernehmen"])
def test_schreibschutz(c, pfad):  # noqa: F811
    koerper = {"link": TUNNEL, "id": FID, "abruf": ABRUF}
    for kopf in ({"X-Genut": "0"}, {"Origin": "https://evil.example"}):
        assert c.post(API + pfad, json=koerper, headers=kopf).status_code == 403


def test_uebernehmen(c, raum, gebaut):  # noqa: F811
    link, fid, abruf = raum
    assert c.post(API + "/pruefen", json={"link": link}).json() == {"adresse": link + "/"}
    r = c.post(API + "/uebernehmen", json={"link": link, "id": fid, "abruf": abruf})
    assert r.status_code == 200 and r.json()["name"] == "Test Integral (2)"  # dasselbe genUt hat das Original
    neu = Projekt.laden(r.json()["slug"])
    assert neu.slug != gebaut.slug and neu.inhalt().themen[0].titel == gebaut.inhalt().themen[0].titel
    r = c.post(API + "/uebernehmen", json={"link": link, "id": FID, "abruf": abruf})
    assert (r.status_code, r.json()["detail"]) == (404, "freigabe_weg")


def test_uebernehmen_ohne_austausch_und_kaputte_seite(c, raum, monkeypatch):  # noqa: F811
    link, fid, abruf = raum
    koerper = {"link": link, "id": fid, "abruf": abruf}
    vorher = {p.slug for p in Projekt.alle()}
    monkeypatch.setattr(verbinden, "laden", lambda *a: b"<html>ohne Projektdaten</html>")
    r = c.post(API + "/uebernehmen", json=koerper)
    assert r.status_code == 422 and "keine Projektdaten" in r.json()["detail"]
    monkeypatch.setitem(funktionen._dienste, "austausch.import", None)
    r = c.post(API + "/uebernehmen", json=koerper)
    assert (r.status_code, r.json()["detail"]) == (409, "austausch_fehlt")
    assert {p.slug for p in Projekt.alle()} == vorher
