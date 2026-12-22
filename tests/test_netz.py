"""Tests für genut/modelle/netz.py (008 T004): abbrechbare HTTP-Anfragen gegen einen lokalen Testserver."""
from __future__ import annotations

import asyncio
import json
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from genut.modelle import lauf, netz


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):   # keine Ausgabe im Testlauf
        pass

    def _antwort(self, status: int, daten: dict):
        roh = json.dumps(daten).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Antwort", "da")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def _route(self, methode: str):
        teile = urlparse(self.path)
        laenge = int(self.headers.get("Content-Length") or 0)
        koerper = self.rfile.read(laenge) if laenge else b""
        if teile.path == "/echo":
            self._antwort(201, {
                "methode": methode,
                "json": json.loads(koerper) if koerper else None,
                "kopf": self.headers.get("X-Test"),
                "params": {k: v[0] for k, v in parse_qs(teile.query).items()},
            })
        elif teile.path == "/langsam":
            dauer = float(parse_qs(teile.query).get("dauer", ["10"])[0])
            if self._warten_bis_geschlossen(dauer):
                self.server.geschlossen.set()
                return
            self._antwort(200, {"ok": True})
        elif teile.path == "/schliessen":
            return   # ohne Antwort; der Server schließt die Verbindung danach
        else:
            self._antwort(404, {})

    def _warten_bis_geschlossen(self, dauer: float) -> bool:
        ende = time.monotonic() + dauer
        while time.monotonic() < ende:
            lesbar, _, _ = select.select([self.connection], [], [], 0.05)
            if lesbar:
                try:
                    if not self.connection.recv(1, socket.MSG_PEEK):
                        return True
                except OSError:
                    return True
        return False

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


@pytest.fixture(autouse=True)
def _ohne_proxy(monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads = True
    srv.geschlossen = threading.Event()
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    srv.basis = f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    srv.shutdown()
    srv.server_close()


def test_post_normale_antwort(server):
    r = netz.post(server.basis + "/echo", json={"a": 1}, headers={"X-Test": "hallo"}, timeout=5)
    assert isinstance(r, httpx.Response)
    assert r.status_code == 201
    assert r.headers["X-Antwort"] == "da"
    assert r.json() == {"methode": "POST", "json": {"a": 1}, "kopf": "hallo", "params": {}}
    assert '"kopf": "hallo"' in r.text


def test_get_mit_params(server):
    r = netz.get(server.basis + "/echo", params={"x": "1"}, headers={"X-Test": "k"}, timeout=5)
    assert r.status_code == 201
    assert r.json() == {"methode": "GET", "json": None, "kopf": "k", "params": {"x": "1"}}


def test_abbruch_beendet_anfrage_und_verbindung(server):
    l = lauf.Lauf()
    threading.Timer(0.5, l.abbruch.set).start()
    start = time.monotonic()
    with lauf.mit_lauf(l), pytest.raises(lauf.Abgebrochen):
        netz.get(server.basis + "/langsam?dauer=10", timeout=30)
    assert time.monotonic() - start < 1.5
    assert server.geschlossen.wait(2), "Testserver hat das Schließen der Verbindung nicht gesehen"


def test_schon_abgebrochen_schickt_nichts(server):
    l = lauf.Lauf()
    l.abbruch.set()
    with lauf.mit_lauf(l), pytest.raises(lauf.Abgebrochen):
        netz.post(server.basis + "/echo", json={}, timeout=5)


def test_server_schliesst_ohne_antwort(server):
    start = time.monotonic()
    with pytest.raises(httpx.HTTPError):
        netz.get(server.basis + "/schliessen", timeout=30)
    assert time.monotonic() - start < 1.0


def test_verbindung_abgelehnt():
    with socket.socket() as s:   # freier Port, auf dem niemand lauscht
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(httpx.ConnectError):
        netz.post(f"http://127.0.0.1:{port}/", json={}, timeout=5)


def test_zeitgrenze(server):
    start = time.monotonic()
    with pytest.raises(httpx.TimeoutException):
        netz.get(server.basis + "/langsam?dauer=5", timeout=0.5)
    assert time.monotonic() - start < 2.0


def test_lebenszeichen_beim_warten(server):
    zeichen: list[str] = []
    l = lauf.Lauf(bei_lebenszeichen=zeichen.append)
    with lauf.mit_lauf(l):
        r = netz.get(server.basis + "/langsam?dauer=1.3", timeout=5)
    assert r.status_code == 200
    assert zeichen, "kein Lebenszeichen gemeldet"
    assert zeichen[0] == "wartet auf Antwort von 127.0.0.1"


def test_aufruf_aus_laufender_loop(server):
    async def innen():
        netz.get(server.basis + "/echo", timeout=5)

    with pytest.raises(RuntimeError, match="Event-Loop"):
        asyncio.run(innen())


def test_keepalive_optionen():
    assert (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1) in netz.KEEPALIVE
    if hasattr(socket, "TCP_KEEPIDLE"):
        assert (socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 3) in netz.KEEPALIVE
    if hasattr(socket, "TCP_KEEPINTVL"):
        assert (socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 2) in netz.KEEPALIVE
    if hasattr(socket, "TCP_KEEPCNT"):
        assert (socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3) in netz.KEEPALIVE
