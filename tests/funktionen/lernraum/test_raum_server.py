"""Eigener Port des Raums: nie auf allen Adressen, sauberes Ende (specs/016-lernraum/research.md R3, R8)."""
import logging
import socket
import threading

import httpx
import pytest

from genut.funktionen.lernraum import raum_server
from genut.funktionen.lernraum.raum_server import KeinWlan, RaumServer, wlan_adresse
from genut.funktionen.lernraum.zustand import Raum


def test_laeuft_nur_lokal_und_endet():
    raum = Raum("tunnel")
    s = RaumServer(raum)
    s.starten()
    try:
        assert s.host == "127.0.0.1" and s.sock.getsockname() == ("127.0.0.1", s.port)
        raum.probe_adresse(f"http://127.0.0.1:{s.port}")
        r = httpx.get(f"http://127.0.0.1:{s.port}/r/{raum.geheimnis}/da")
        assert r.json()["kennung"] == raum.kennung and "server" not in r.headers
        assert httpx.get(f"http://127.0.0.1:{s.port}/").status_code == 404
    finally:
        s.beenden()
    assert not s.faden.is_alive()
    with pytest.raises(httpx.ConnectError):
        httpx.get(f"http://127.0.0.1:{s.port}/")
    s.beenden()   # zweimal schadet nicht


def test_protokoll_von_genut_laeuft_weiter_ohne_die_zugriffe_des_raums(caplog):
    """Beide Server teilen sich die Logger von uvicorn. Der Raum schaltete früher das Zugriffslog von ganz genUt ab, seine
    eigenen Zugriffe gehören aber nie hinein: In den Adressen stehen Geheimnis und Abruf (FR-024)."""
    zugriffe = logging.getLogger("uvicorn.access")
    raum = Raum("tunnel")
    with caplog.at_level("INFO", logger="uvicorn"):
        vorher = (zugriffe.level, zugriffe.propagate, list(zugriffe.handlers), logging.getLogger("uvicorn.error").level)
        s = RaumServer(raum)
        s.starten()
        try:
            raum.oeffnen(f"http://127.0.0.1:{s.port}")
            assert httpx.get(f"{raum.link()}/da").status_code == 200
            assert (zugriffe.level, zugriffe.propagate, list(zugriffe.handlers), logging.getLogger("uvicorn.error").level) == vorher
            zugriffe.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", "/api/jobs", "1.1", 200)
        finally:
            s.beenden()
    text = caplog.text
    assert "/api/jobs" in text and raum.geheimnis not in text


def test_ende_wartet_nicht_auf_offene_verbindungen():
    s = RaumServer(Raum("tunnel"))
    s.starten()
    with socket.create_connection((s.host, s.port)) as c:
        c.sendall(b"GET / HTTP/1.1\r\n")   # nie fertig
        t = threading.Thread(target=s.beenden)
        t.start()
        t.join(5)
        assert not t.is_alive() and not s.faden.is_alive()


def test_wlan_bindet_nur_an_private_adresse(monkeypatch):
    # 127.0.0.2 steht hier für die WLAN-Adresse: Ein Rechner ohne Netz kann keine echte private binden
    monkeypatch.setattr(raum_server, "wlan_adresse", lambda: "127.0.0.2")
    s = RaumServer(Raum("wlan"))
    try:
        s.starten()
    except OSError:
        pytest.skip("127.0.0.2 gibt es hier nicht (macOS)")
    try:
        assert s.sock.getsockname()[0] == "127.0.0.2"
        with pytest.raises(httpx.ConnectError):
            httpx.get(f"http://127.0.0.1:{s.port}/")
    finally:
        s.beenden()


@pytest.mark.parametrize("kandidaten, soll", [
    (["192.168.1.7"], "192.168.1.7"), (["10.0.0.4"], "10.0.0.4"), (["172.20.10.2"], "172.20.10.2"),
    (["127.0.0.1", "169.254.3.4", "192.168.0.9"], "192.168.0.9"),
    (["84.112.3.4", "192.168.0.9"], "192.168.0.9"),
])
def test_wlan_adresse(monkeypatch, kandidaten, soll):
    monkeypatch.setattr(raum_server, "_eigene_adressen", lambda: kandidaten)
    assert wlan_adresse() == soll


@pytest.mark.parametrize("kandidaten", [[], ["127.0.0.1"], ["0.0.0.0"], ["84.112.3.4"], ["169.254.1.1"], ["172.32.0.1"]])
def test_ohne_private_adresse(monkeypatch, kandidaten):
    monkeypatch.setattr(raum_server, "_eigene_adressen", lambda: kandidaten)
    with pytest.raises(KeinWlan):
        wlan_adresse()
