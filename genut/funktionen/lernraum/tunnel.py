"""Cloudflare Quick Tunnel zum Port des Raums (specs/016-lernraum/research.md R1, R7).

Ablauf: Programm über den Wächter starten → Adresse aus der Ausgabe → „Registered“ (erst das heißt verbunden) → über
DNS-over-HTTPS auf den Eintrag warten → `/da` muss die Kennung des Raums liefern → erst dann den Link zeigen. Zuerst quic,
nach 10 s ohne Verbindung http2. Bricht der Tunnel in der Stunde ab, entsteht ein neuer mit neuer Adresse.

Die Ausgabe von `cloudflared` kommt nie ins Protokoll: Fehlerzeilen enthalten ganze Adressen samt Geheimnis.
"""
from __future__ import annotations

import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx

from ...prozess import CREATE_NEW_PROCESS_GROUP, ohne_fenster
from . import programm
from .raum_server import netz_adresse
from .zustand import Raum
from ...sprache import tx

ADRESSE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
VERBUNDEN = "Registered tunnel connection"
GETRENNT = re.compile(r"Lost connection with the edge|Unregistered tunnel connection|Connection terminated|Retrying connection in")
VERLOREN = re.compile(r"Tunnel not found")   # Cloudflare hat den Tunnel vergessen, Warten hilft nicht mehr
ABGELEHNT = re.compile(r"provisioning failed with status (\d{3})\b")   # Cloudflare gibt keinen Tunnel her
FRIST_S = 45           # bis der Tunnel verbunden ist
ADRESSE_S = 15 * 60    # bis die neue Adresse im DNS steht: bei Cloudflare zeitweise Minuten (cloudflared-Issue 1835)
LANGE_S = 60           # danach bietet die Oberfläche das WLAN an
PRUEFEN_S = 120        # steht sie im DNS, muss der Raum so bald antworten; sonst sperrt das Netz den Weg
DNS_PAUSE_S = 5        # Abstand der Fragen, sobald es länger dauert
QUIC_S = 10
OHNE_DNS_S = 12        # kein DNS-Dienst erreichbar: so lange warten, dann direkt versuchen
PAUSEN_S = (1, 5, 15, 30, 60)   # vor jedem neuen Versuch in der laufenden Stunde
LIMIT_PAUSE_S = 10 * 60   # Cloudflare sperrt den Internetanschluss bis zu 1 h (429, „Retry-After“ gemessen: 3370 s)
NETZWECHSEL_S = 5         # so oft dabei nachsehen, ob der Laptop in einem anderen Netz ist (Hotspot)
DNS_DIENSTE = ("https://1.1.1.1/dns-query", "https://dns.google/resolve")
WAECHTER = Path(__file__).with_name("waechter.py")
_log = logging.getLogger("genut.lernraum")


class TunnelFehler(Exception):
    """`art`: netz (keine Verbindung), limit (zu viele Tunnel aus diesem Netz), adresse (Cloudflare trägt sie nicht ein),
    unerreichbar (Adresse bekannt, antwortet aber nicht), gesperrt (startet nicht). `grund` geht nur ins Protokoll und
    enthält nie etwas aus der Ausgabe außer dem Status."""

    def __init__(self, art: str, grund: str):
        super().__init__(f"{art} ({grund})")
        self.art = art


class _Beendet(Exception):
    pass


def _transport() -> httpx.BaseTransport | None:
    return None   # Tests


def _befehl(pfad: Path) -> list[str]:
    return [str(pfad)]


def _umgebung() -> dict[str, str]:
    """`cloudflared` liest Einstellungen aus `TUNNEL_…`; eine eigene Einrichtung des Nutzers soll nicht mitspielen."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith("TUNNEL_")}


# ---------------------------------------------------------------- Prüfen von außen

def im_dns(host: str) -> list[str] | None:
    """IPv4-Adressen; `[]`: gibt es noch nicht; `None`: kein Dienst erreichbar. An der Namensauflösung des Rechners
    vorbei, denn die merkt sich ein zu frühes „gibt es nicht“ (R1, Falle)."""
    for dienst in DNS_DIENSTE:
        try:
            with httpx.Client(timeout=5, transport=_transport()) as c:
                r = c.get(dienst, params={"name": host, "type": "A"}, headers={"Accept": "application/dns-json"})
                r.raise_for_status()
                return [a["data"] for a in r.json().get("Answer", []) if a.get("type") == 1]
        except (httpx.HTTPError, ValueError, KeyError, AttributeError):
            continue
    return None


def _da(adresse: str, geheimnis: str, ips: list[str]) -> str | None:
    """Kennung, die der Raum über seine Adresse meldet. Kennt der eigene Rechner den Namen (noch) nicht, geht es direkt
    zur Adresse aus dem DNS-Dienst, geprüft wird das Zertifikat trotzdem auf den Namen."""
    url = httpx.URL(f"{adresse}/r/{geheimnis}/da")
    wege = [(url, {})]
    if url.scheme == "https" and ips:
        wege.append((url.copy_with(host=ips[0]), {"headers": {"Host": url.host}, "extensions": {"sni_hostname": url.host}}))
    for ziel, zusatz in wege:
        try:
            with httpx.Client(timeout=8, transport=_transport()) as c:
                r = c.get(ziel, **zusatz)
            return str(r.json().get("kennung")) if r.status_code == 200 else None
        except httpx.ConnectError:
            continue
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
    return None


# ---------------------------------------------------------------- Ein Prozess

def pid_datei() -> Path:
    return programm.ordner() / "tunnel.pid"


class _Lauf:
    """Wächter samt `cloudflared` mit einem Protokoll."""

    def __init__(self, raum: Raum, pfad: Path, art: str, port: int):
        self.raum = raum
        self.adresse: str | None = None
        self.verbunden = threading.Event()
        self.verloren = False
        self.startet_nicht = False
        self.status: int | None = None   # HTTP-Status, mit dem Cloudflare den Tunnel abgelehnt hat
        leer = programm.ordner() / "leer.yml"   # sonst gilt eine config.yml des Nutzers, und Quick Tunnels lehnen das ab
        leer.parent.mkdir(parents=True, exist_ok=True)
        leer.write_text("", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(WAECHTER), str(pid_datei()), *_befehl(pfad), "tunnel", "--config", str(leer),
             "--no-autoupdate", "--protocol", art, "--url", f"http://127.0.0.1:{port}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=_umgebung(),
            start_new_session=os.name != "nt", **ohne_fenster(CREATE_NEW_PROCESS_GROUP))   # Strg+C trifft ihn nicht
        self._leser = threading.Thread(target=self._lesen, name="tunnel-ausgabe", daemon=True)
        self._leser.start()

    def _lesen(self) -> None:
        for roh in self.proc.stdout:
            zeile = roh.decode("utf-8", "replace")
            if self.adresse is None and (treffer := ADRESSE.search(zeile)):
                self.adresse = treffer[0]
            if VERBUNDEN in zeile:
                self.verbunden.set()
                self.raum.trennung(False)
            elif GETRENNT.search(zeile):
                self.raum.trennung(True)
            elif VERLOREN.search(zeile):
                self.verloren = True
            elif treffer := ABGELEHNT.search(zeile):
                self.status = int(treffer[1])
            elif zeile.startswith("waechter: startet nicht"):
                self.startet_nicht = True

    def lebt(self) -> bool:
        return self.proc.poll() is None

    def fehler(self) -> TunnelFehler:
        """Warum der Tunnel nicht mehr läuft."""
        self._leser.join(1)
        if self.startet_nicht:
            return TunnelFehler("gesperrt", tx("Programm startet nicht"))
        if self.status is not None:
            return TunnelFehler("limit" if self.status == 429 else "netz", tx("Cloudflare antwortet mit Status {status}",
                                                                              status=self.status))
        if self.verloren:
            return TunnelFehler("netz", tx("Cloudflare kennt den Tunnel nicht mehr"))
        return TunnelFehler("netz", f"Programm beendet, Code {self.proc.poll()}")

    def beenden(self) -> None:
        try:
            self.proc.stdin.close()   # Dateiende: Der Wächter beendet den Tunnel und sich
        except OSError:
            pass
        try:
            self.proc.wait(6)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
        self._leser.join(1)


# ---------------------------------------------------------------- Der Tunnel eines Raums

class Tunnel:
    def __init__(self, raum: Raum, port: int, pfad: Path):
        self.raum, self.port, self.pfad = raum, port, pfad
        self.art: str | None = None
        self._ende = threading.Event()
        self._lauf: _Lauf | None = None
        self._faden = threading.Thread(target=self._arbeiten, name="tunnel", daemon=True)

    def starten(self) -> None:
        self._faden.start()

    def beenden(self) -> None:
        """Danach gibt es keinen Zugang von außen mehr."""
        self._ende.set()
        self._faden.join(20)
        if lauf := self._lauf:
            lauf.beenden()

    def _pruefen(self) -> None:
        if self._ende.is_set():
            raise _Beendet

    def _warten(self, sekunden: float) -> None:
        if self._ende.wait(sekunden):
            raise _Beendet

    def _sperre_abwarten(self) -> None:
        """Die Sperre gilt dem Internetanschluss: selten neu versuchen, in einem anderen Netz (Hotspot) aber sofort."""
        bisher, ende = netz_adresse(), time.monotonic() + LIMIT_PAUSE_S
        while (rest := ende - time.monotonic()) > 0:
            self._warten(min(NETZWECHSEL_S, rest))
            if (jetzt := netz_adresse()) and jetzt != bisher:
                return

    def _stoppen(self) -> None:
        if self._lauf is not None:
            self._lauf.beenden()
            self._lauf = None

    def _arbeiten(self) -> None:
        versuch = 0
        try:
            while True:
                try:
                    adresse = self._verbinden()
                except TunnelFehler as e:
                    self._stoppen()
                    self.raum.probe_adresse(None)
                    _log.warning("Tunnel: %s", e)
                    self.raum.scheitern(e.art, "")
                    if not self.raum.laeuft():   # beim Starten: Die Lehrperson wählt den Ersatzweg
                        return
                    if e.art == "limit":
                        self._sperre_abwarten()
                        continue
                else:
                    versuch = 0
                    self.raum.oeffnen(adresse)
                    while self._lauf.lebt() and not self._lauf.verloren:
                        self._warten(0.25)
                    _log.warning("Tunnel abgebrochen, ein neuer wird aufgebaut")
                    self.raum.trennung(True)
                    self._stoppen()
                self._warten(PAUSEN_S[min(versuch, len(PAUSEN_S) - 1)])
                versuch += 1
        except _Beendet:
            pass
        except Exception:  # noqa: BLE001  nie still hängen bleiben
            _log.exception("Tunnel: unerwarteter Fehler")
            self.raum.scheitern("netz", "")
        finally:
            self._stoppen()

    def _verbinden(self) -> str:
        frist = time.monotonic() + FRIST_S
        for art in ("quic", "http2"):
            self._pruefen()
            self.art = art
            self.raum.melden("verbinden")
            try:
                self._lauf = lauf = _Lauf(self.raum, self.pfad, art, self.port)
            except OSError:
                raise TunnelFehler("gesperrt", tx("Wächter startet nicht")) from None
            grenze = min(frist, time.monotonic() + QUIC_S) if art == "quic" else frist
            while not (lauf.verbunden.is_set() and lauf.adresse):
                if not lauf.lebt():
                    raise lauf.fehler()
                if time.monotonic() > grenze:
                    break
                self._warten(0.1)
            else:
                return self._erreichbar(lauf)
            self._stoppen()
        raise TunnelFehler("netz", tx("nach {sekunden} s nicht verbunden", sekunden=FRIST_S))

    def _erreichbar(self, lauf: _Lauf) -> str:
        self.raum.melden("dns")
        self.raum.probe_adresse(lauf.adresse)
        host, ips, gefunden, beginn = httpx.URL(lauf.adresse).host, [], [], time.monotonic()
        frist = beginn + ADRESSE_S
        while time.monotonic() < frist and lauf.lebt() and not lauf.verloren:
            self._pruefen()
            if not ips:
                gefunden = im_dns(host)
                if ips := gefunden or []:
                    frist = time.monotonic() + PRUEFEN_S
            dauer = time.monotonic() - beginn
            if ips or (gefunden is None and dauer > OHNE_DNS_S):
                self.raum.melden("pruefen" if dauer < LANGE_S else "dns_lange")
                if _da(lauf.adresse, self.raum.geheimnis, ips) == self.raum.kennung:
                    if dauer > LANGE_S:
                        _log.warning("Tunnel: Die Adresse kam erst nach %d s", dauer)
                    return lauf.adresse
            elif dauer > LANGE_S:
                self.raum.melden("dns_lange")
            self._warten(1 if ips or dauer < LANGE_S else DNS_PAUSE_S)
        if not lauf.lebt() or lauf.verloren:
            raise lauf.fehler()
        if gefunden == []:
            raise TunnelFehler("adresse", tx("nach {sekunden} s nicht im DNS", sekunden=ADRESSE_S))
        raise TunnelFehler("unerreichbar", tx("im DNS") if ips else tx("DNS-Dienste nicht erreichbar"))


# ---------------------------------------------------------------- Rest eines früheren Laufs

def _programm_von(pid: int) -> str | None:
    """Pfad des Programms hinter einer PID, `None`, wenn es sie nicht gibt oder der Pfad unbekannt bleibt."""
    if sys.platform == "linux":
        try:
            return os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
        except OSError:
            return None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        griff = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not griff:
            return None
        try:
            laenge = wintypes.DWORD(32768)
            puffer = ctypes.create_unicode_buffer(laenge.value)
            return puffer.value if k.QueryFullProcessImageNameW(griff, 0, puffer, ctypes.byref(laenge)) else None
        finally:
            k.CloseHandle(griff)
    try:
        r = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, encoding="utf-8", errors="replace",
                           timeout=5, **ohne_fenster())
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def aufraeumen(pfad: Path) -> None:
    """Beendet ein übrig gebliebenes `cloudflared`, aber nur, wenn hinter der PID wirklich das eigene Programm steckt:
    PIDs werden wiederverwendet."""
    try:
        pid = int(pid_datei().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid = 0
    if pid > 1 and (laeuft := _programm_von(pid)):
        gleich = [os.path.normcase(os.path.realpath(p)) for p in (laeuft, pfad)]
        if gleich[0] == gleich[1]:
            _log.warning("Ein übrig gebliebener Tunnel wird beendet")
            try:
                os.kill(pid, signal.SIGTERM)   # unter Windows TerminateProcess
            except OSError:
                pass
    pid_datei().unlink(missing_ok=True)
