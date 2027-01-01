"""Cloudflare-Tunnel zum Port des Raums (specs/016-lernraum/research.md R1, R7).

Ablauf: Programm über den Wächter starten → Adresse aus der Ausgabe → „Registered“ (erst das heißt verbunden) → über
DNS-over-HTTPS auf den Eintrag warten → `/da` muss die Kennung des Raums liefern, über mehrere Verbindungen → erst dann den
Link zeigen. Zuerst quic, nach 10 s ohne Verbindung http2. Bricht der Tunnel in der Stunde ab, entsteht ein neuer mit neuer Adresse.

Mit eigener Adresse (specs/019-fester-tunnel/spec.md) steht die Adresse schon vorher fest, `cloudflared` bekommt den Schlüssel der
Lehrperson über die Umgebung, und geprüft wird nur, ob dort wirklich dieser Raum antwortet.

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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from ...prozess import CREATE_NEW_PROCESS_GROUP, ohne_fenster
from . import programm
from .eigen import Zugang
from .raum_server import netz_adresse
from .zustand import Raum
from ...sprache import tx

ADRESSE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
VERBUNDEN = "Registered tunnel connection"
GETRENNT = re.compile(r"Lost connection with the edge|Unregistered tunnel connection|Connection terminated|Retrying connection in")
VERLOREN = re.compile(r"Tunnel not found")   # Cloudflare hat den Tunnel vergessen, Warten hilft nicht mehr
ABGELEHNT = re.compile(r"provisioning failed with status (\d{3})\b")   # Cloudflare gibt keinen Tunnel her
# Nur mit eigener Adresse. Der zweite Teil steht so in Berichten anderer, selbst gesehen ist er nicht (kein Konto mit Domain)
SCHLUESSEL_FALSCH = re.compile(r"Provided Tunnel token is not valid|\bUnauthorized\b")
EIGEN_S = 30           # so lange darf es dauern, bis der Raum unter der eigenen Adresse antwortet
FRIST_S = 45           # bis der Tunnel verbunden ist
ADRESSE_S = 15 * 60    # bis die neue Adresse im DNS steht: bei Cloudflare zeitweise Minuten (cloudflared-Issue 1835)
LANGE_S = 60           # danach bietet die Oberfläche das WLAN an
PRUEFEN_S = 120        # steht sie im DNS, muss der Raum so bald antworten; sonst sperrt das Netz den Weg
PROBEN = 6             # so viele neue Verbindungen zugleich: Cloudflares Server lernen eine neue Adresse nicht gleichzeitig …
RUHIG_S = 6            # … darum so lange ohne Fehler, wenn schon einer „Error 1016“ gemeldet hat (gemessen: 7 s im Wechsel)
UEBERALL_S = 60        # danach kommt der Link auch, wenn noch nicht alle antworten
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
    unerreichbar (Adresse bekannt, antwortet aber nicht), gesperrt (startet nicht). Mit eigener Adresse auch schluessel (nimmt
    Cloudflare nicht an), eigen_dns (Name nicht eingetragen), eigen_port (502) und eigen_ziel (etwas anderes antwortet).
    `grund` geht nur ins Protokoll und enthält nie etwas aus der Ausgabe außer dem Status."""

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


def _antwort(adresse: str, geheimnis: str, ips: list[str], direkt: bool = False) -> tuple[int | None, str | None]:
    """Status und Kennung, die der Raum über seine Adresse meldet, `None` ohne Antwort. Kennt der eigene Rechner den
    Namen (noch) nicht, geht es direkt zur Adresse aus dem DNS-Dienst, geprüft wird das Zertifikat trotzdem auf den Namen. `direkt`: zuerst
    dorthin, damit jede Adresse aus der Liste drankommt."""
    url = httpx.URL(f"{adresse}/r/{geheimnis}/da")
    wege = [(url, {})]
    if url.scheme == "https" and ips:
        wege.append((url.copy_with(host=ips[0]), {"headers": {"Host": url.host}, "extensions": {"sni_hostname": url.host}}))
    if direkt:
        wege.reverse()
    for ziel, zusatz in wege:
        try:
            with httpx.Client(timeout=8, transport=_transport()) as c:
                r = c.get(ziel, **zusatz)
        except httpx.ConnectError:
            continue
        except httpx.HTTPError:
            break
        try:
            return r.status_code, str(r.json().get("kennung")) if r.status_code == 200 else None
        except (ValueError, AttributeError):
            return r.status_code, None
    return None, None


def _da(adresse: str, geheimnis: str, ips: list[str]) -> str | None:
    return _antwort(adresse, geheimnis, ips)[1]


def _ueberall(adresse: str, geheimnis: str, kennung: str, ips: list[str]) -> bool:
    """Antwortet der Raum auf mehreren neuen Verbindungen zugleich? Jede landet bei irgendeinem Server von Cloudflare."""
    def probe(i: int) -> bool:
        return _antwort(adresse, geheimnis, [ips[i % len(ips)]] if ips else [], direkt=True)[1] == kennung
    with ThreadPoolExecutor(PROBEN) as ex:
        return all(ex.map(probe, range(PROBEN)))


# ---------------------------------------------------------------- Ein Prozess

def pid_datei() -> Path:
    return programm.ordner() / "tunnel.pid"


class _Lauf:
    """Wächter samt `cloudflared` mit einem Protokoll."""

    def __init__(self, raum: Raum, pfad: Path, art: str, port: int, zugang: Zugang | None = None):
        self.raum = raum
        self.adresse: str | None = zugang.adresse if zugang else None
        self.zugang = zugang
        self.schluessel_falsch = False
        self.verbunden = threading.Event()
        self.verloren = False
        self.startet_nicht = False
        self.status: int | None = None   # HTTP-Status, mit dem Cloudflare den Tunnel abgelehnt hat
        leer = programm.ordner() / "leer.yml"   # sonst gilt eine config.yml des Nutzers, und Quick Tunnels lehnen das ab
        leer.parent.mkdir(parents=True, exist_ok=True)
        leer.write_text("", encoding="utf-8")
        umgebung = _umgebung()
        if zugang:   # der Schlüssel nie in der Aufrufzeile, die sieht jeder am Rechner; das Ziel kennt Cloudflare
            umgebung["TUNNEL_TOKEN"] = zugang.schluessel
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(WAECHTER), str(pid_datei()), *_befehl(pfad), "tunnel", "--config", str(leer),
             "--no-autoupdate", "--protocol", art, *(["run"] if zugang else ["--url", f"http://127.0.0.1:{port}"])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=umgebung,
            start_new_session=os.name != "nt", **ohne_fenster(CREATE_NEW_PROCESS_GROUP))   # Strg+C trifft ihn nicht
        self._leser = threading.Thread(target=self._lesen, name="tunnel-ausgabe", daemon=True)
        self._leser.start()

    def _lesen(self) -> None:
        for roh in self.proc.stdout:
            zeile = roh.decode("utf-8", "replace")
            if self.adresse is None and (treffer := ADRESSE.search(zeile)):
                self.adresse = treffer[0]
            if self.zugang and (SCHLUESSEL_FALSCH.search(zeile) or VERLOREN.search(zeile)):
                self.schluessel_falsch = True
            elif VERBUNDEN in zeile:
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
        if self.schluessel_falsch:
            return TunnelFehler("schluessel", tx("Cloudflare nimmt den Schlüssel nicht an"))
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
    def __init__(self, raum: Raum, port: int, pfad: Path, zugang: Zugang | None = None):
        self.raum, self.port, self.pfad, self.zugang = raum, port, pfad, zugang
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
                    while self._lauf.lebt() and not self._lauf.verloren and not self._lauf.schluessel_falsch:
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
                self._lauf = lauf = _Lauf(self.raum, self.pfad, art, self.port, self.zugang)
            except OSError:
                raise TunnelFehler("gesperrt", tx("Wächter startet nicht")) from None
            grenze = min(frist, time.monotonic() + QUIC_S) if art == "quic" else frist
            while not (lauf.verbunden.is_set() and lauf.adresse):
                if not lauf.lebt() or lauf.schluessel_falsch:
                    raise lauf.fehler()
                if time.monotonic() > grenze:
                    break
                self._warten(0.1)
            else:
                return self._eigene_erreichbar(lauf) if self.zugang else self._erreichbar(lauf)
            self._stoppen()
        raise TunnelFehler("netz", tx("nach {sekunden} s nicht verbunden", sekunden=FRIST_S))

    def _erreichbar(self, lauf: _Lauf) -> str:
        self.raum.melden("dns")
        self.raum.probe_adresse(lauf.adresse)
        host, ips, gefunden, beginn = httpx.URL(lauf.adresse).host, [], [], time.monotonic()
        frist, zu_frueh = beginn + ADRESSE_S, False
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
                    self._ueberall_abwarten(lauf, ips, RUHIG_S if zu_frueh else 1)
                    if dauer > LANGE_S:
                        _log.warning("Tunnel: Die Adresse kam erst nach %d s", dauer)
                    return lauf.adresse
                zu_frueh = True
            elif dauer > LANGE_S:
                self.raum.melden("dns_lange")
            self._warten(1 if ips or dauer < LANGE_S else DNS_PAUSE_S)
        if not lauf.lebt() or lauf.verloren:
            raise lauf.fehler()
        if gefunden == []:
            raise TunnelFehler("adresse", tx("nach {sekunden} s nicht im DNS", sekunden=ADRESSE_S))
        raise TunnelFehler("unerreichbar", tx("im DNS") if ips else tx("DNS-Dienste nicht erreichbar"))

    def _ueberall_abwarten(self, lauf: _Lauf, ips: list[str], ruhig: float) -> None:
        """Eine gute Antwort reicht nicht: Wurde ein Server von Cloudflare zu früh gefragt, merkt er sich „gibt es nicht“ und zeigt den
        ersten Schülern „Error 1016“, während ein anderer schon antwortet (2026-12-31 gemessen)."""
        beginn = gut_seit = time.monotonic()
        while (jetzt := time.monotonic()) - gut_seit < ruhig:
            if jetzt - beginn > UEBERALL_S:
                _log.warning("Tunnel: Die Adresse antwortet noch nicht überall")
                return
            if not _ueberall(lauf.adresse, self.raum.geheimnis, self.raum.kennung, ips):
                gut_seit, ruhig = time.monotonic(), RUHIG_S
            if not lauf.lebt() or lauf.verloren:
                raise lauf.fehler()
            self._warten(0.5)

    def _eigene_erreichbar(self, lauf: _Lauf) -> str:
        """Die Adresse gibt es schon länger. Antwortet dort nicht dieser Raum, stimmt bei Cloudflare etwas nicht."""
        self.raum.melden("pruefen")
        self.raum.probe_adresse(lauf.adresse)
        host, ips, status, ende = httpx.URL(lauf.adresse).host, None, None, time.monotonic() + EIGEN_S
        while True:
            self._pruefen()
            ips = ips or im_dns(host)
            if ips != []:
                status, kennung = _antwort(lauf.adresse, self.raum.geheimnis, ips or [])
                if kennung == self.raum.kennung:
                    return lauf.adresse
            if not lauf.lebt() or lauf.schluessel_falsch:
                raise lauf.fehler()
            if time.monotonic() > ende:
                break
            self._warten(1)
        if ips == []:
            raise TunnelFehler("eigen_dns", tx("eigene Adresse nicht im DNS"))
        if status is None:
            raise TunnelFehler("unerreichbar", tx("eigene Adresse antwortet nicht"))
        raise TunnelFehler("eigen_port" if status == 502 else "eigen_ziel", tx("eigene Adresse antwortet mit Status {status}", status=status))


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
