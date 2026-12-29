"""Der Raum auf eigenem Port, im Thread neben genUt (specs/016-lernraum/research.md R3, R8).

Mit Tunnel nur auf `127.0.0.1`, im WLAN nur auf der privaten Adresse des Laptops, nie auf `0.0.0.0`. Der Port ist zufällig, nur mit
eigener Adresse (019) fest: Er steht dann auch bei Cloudflare.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import socket
import threading
import time

import uvicorn

from .raum_app import raum_app
from .zustand import Raum
from ...sprache import tx

_PRIVAT = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
FADEN = "lernraum"
FREI_S = 3   # so lange auf den festen Port warten: Der letzte Raum hat ihn vielleicht gerade erst losgelassen
_log = logging.getLogger("genut.lernraum")


def _nicht_vom_raum(eintrag: logging.LogRecord) -> bool:
    """Zugriffe des Raums nie ins Protokoll: In den Adressen stehen Geheimnis und Abruf (FR-024)."""
    return eintrag.threadName != FADEN


class KeinWlan(Exception):
    """Der Laptop hat gerade keine private IPv4-Adresse."""


def netz_adresse() -> str | None:
    """Die Adresse, über die der Rechner ins Netz geht (connect bei UDP schickt nichts); `None`: gerade kein Netz."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return None


def _eigene_adressen() -> list[str]:
    adressen = [a] if (a := netz_adresse()) else []
    try:
        adressen += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return adressen


def wlan_adresse() -> str:
    for a in _eigene_adressen():
        if any(ipaddress.ip_address(a) in netz for netz in _PRIVAT):
            return a
    raise KeinWlan


class RaumServer:
    def __init__(self, raum: Raum, port: int = 0):
        self.host = wlan_adresse() if raum.weg == "wlan" else "127.0.0.1"
        self.sock = self._binden(port)
        self.port: int = self.sock.getsockname()[1]
        # Beide Server teilen sich die Logger. `access_log=False` oder ein `log_level` hier schaltete das Zugriffslog von
        # ganz genUt ab, deshalb filtert der Raum nur seine eigenen Zeilen. Derselbe Filter zählt nur einmal.
        logging.getLogger("uvicorn.access").addFilter(_nicht_vom_raum)
        self.uvicorn = uvicorn.Server(uvicorn.Config(
            raum_app(raum), log_config=None, log_level=None, server_header=False, proxy_headers=False,
            lifespan="off", ws="none", timeout_graceful_shutdown=1))
        self.faden = threading.Thread(target=self._lauf, name=FADEN, daemon=True)

    def _binden(self, port: int) -> socket.socket:
        ende = time.monotonic() + (FREI_S if port else 0)
        while True:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if os.name == "nt":   # sonst dürfte ein anderes Programm denselben Port mitbenutzen
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                elif port:            # eben beendete Verbindungen (TIME_WAIT) sperrten ihn sonst eine Minute lang
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((self.host, port))
                return sock
            except OSError:
                sock.close()
                if time.monotonic() >= ende:
                    raise
                time.sleep(0.2)

    def _lauf(self) -> None:
        try:
            self.uvicorn.run(sockets=[self.sock])
        except BaseException:  # noqa: BLE001  uvicorn meldet Startfehler mit SystemExit
            _log.exception("Der Raum ist mit einem Fehler beendet")
        finally:
            self.sock.close()

    def starten(self, frist_s: float = 10) -> None:
        self.faden.start()
        ende = time.monotonic() + frist_s
        while not self.uvicorn.started:
            if not self.faden.is_alive() or time.monotonic() > ende:
                self.beenden()
                raise OSError(tx("Der Raum startet nicht"))
            time.sleep(0.02)

    def beenden(self) -> None:
        self.uvicorn.should_exit = True
        if self.faden.ident is not None:
            self.faden.join(4)
            if self.faden.is_alive():
                self.uvicorn.force_exit = True
                self.faden.join(2)
        self.sock.close()
