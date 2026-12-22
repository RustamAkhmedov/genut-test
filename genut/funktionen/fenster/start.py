"""genut als App-Fenster starten und mit dem Fenster beenden (Feature 013, research R1, R4–R6, R9, R10).

    pruefen ─ frei ─▶ Server im Hintergrund-Thread ─▶ Browser öffnen ─▶ warten ─▶ Vorgänge abbrechen, Server aus
            ├ eigene Instanz läuft ─▶ nur ein Fenster öffnen, sofort fertig
            └ fremd ─▶ Systemmeldung

Gewartet wird auf das Ende des Browser-Prozesses (eigenes Profil = eigener Prozess). Ohne eigenen Prozess (Ersatz-Tab
im Standardbrowser, Übergabe an einen laufenden Browser desselben Profils) gilt der Puls: Die Oberfläche meldet sich
jede Minute, bleibt sie 10 Minuten still und läuft kein Vorgang, endet genut. Unter macOS gilt beides, weil der
Browser dort nach dem letzten Fenster weiterläuft.

Keine Ausgabe auf stdout/stderr: unter `pythonw.exe` gibt es sie nicht. Alles steht in `server.log`.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

from ... import config, installation
from ...prozess import ohne_fenster
from ...schutz import KOPFZEILE
from . import browser, meldung, version

OK, PORT_FREMD, STARTET_NICHT, HOST_FALSCH = 0, 2, 3, 4   # Exit-Codes (contracts/cli.md)

STARTFRIST_S = 20        # so lange darf der Server bis zur ersten Antwort brauchen
PORTFRIST_S = 5          # Port belegt, aber keine Antwort: so lange warten, bis er als fremd gilt …
PORTFRIST_EIGEN_S = 25   # … und so lange, wenn laut PID-Datei genut selbst dort gerade startet oder endet
UEBERGABE_S = 3          # endet der Browser schneller, hat er an einen laufenden Prozess übergeben
ABBRUCHFRIST_S = 5       # Vorgänge abbrechen (008 FR-015)
PULSFRIST_S = 600        # GENUT_PULS_FRIST_S

_log = logging.getLogger("genut.fenster")
_system = sys.platform   # Tests setzen "darwin"


@dataclass
class Zustand:
    """Was die Routen über diesen Start wissen. Beim Terminal-Start (`serve`) bleibt alles auf dem Anfangswert."""
    modus: str = "serve"                             # "fenster" | "tab" | "serve"
    browser: browser.BrowserFund | None = None
    letzter_puls: float = field(default_factory=time.monotonic)
    ende: threading.Event = field(default_factory=threading.Event)   # genut soll enden bzw. endet gerade

    def puls(self) -> None:
        self.letzter_puls = time.monotonic()


zustand = Zustand()


def kennung() -> str:
    """Prüfsumme des genut-Ordners: erkennt dieselbe Installation, ohne den Pfad zu verraten."""
    return hashlib.sha256(str(config.WURZEL.resolve()).encode("utf-8")).hexdigest()[:16]


def ordner() -> Path:
    return Path(os.environ.get("GENUT_FENSTER_ORDNER") or config.WURZEL / ".werkzeuge" / "fenster")


def log_datei() -> Path:
    return ordner() / "server.log"


# ---------------------------------------------------------------- Ausgabe und Umgebung

class _Format(logging.Formatter):
    """Zeit und Quelle (`fenster`, `uvicorn`, `protokolle` …) am Zeilenanfang."""

    def format(self, record: logging.LogRecord) -> str:
        record.quelle = record.name.removeprefix("genut.").split(".")[0]
        return super().format(record)


def _ausgabe_ins_log():
    """stdout, stderr und Logging nach `server.log`. Angehängt, nicht überschrieben: Vielleicht läuft genut schon und
    schreibt gerade hinein. Geleert wird sie erst, wenn dieser Start den Server übernimmt (`_log_leeren`)."""
    try:
        ordner().mkdir(parents=True, exist_ok=True)
        datei = open(log_datei(), "a", encoding="utf-8", errors="backslashreplace", buffering=1)  # noqa: SIM115
    except OSError:   # ohne Log läuft genut trotzdem
        datei = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stderr = datei
    handler = logging.StreamHandler(datei)
    handler.setFormatter(_Format("%(asctime)s %(quelle)s %(levelname)s %(message)s"))
    logging.root.handlers = [handler]
    # Bibliotheken nur ab Warnung: httpx schriebe sonst jede Adresse samt Parametern ins Log
    logging.root.setLevel(logging.WARNING)
    for name in ("genut", "uvicorn"):
        logging.getLogger(name).setLevel(logging.INFO)
    return datei


def _log_leeren(datei) -> None:
    try:
        datei.truncate(0)
    except OSError:
        pass


def _pfad_setzen() -> None:
    """Ordner aus `pfad.txt` (Setup) vor `PATH`: ein Menüeintrag erbt die Umgebung des Terminals nicht."""
    try:
        zeilen = (ordner() / "pfad.txt").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return
    neu = [z.strip() for z in zeilen if z.strip()]
    if neu:
        os.environ["PATH"] = os.pathsep.join([*neu, os.environ.get("PATH", "")])


def _ollama_starten() -> None:
    """Wie `start.sh`: Ist ein lokales Modell eingetragen und Ollama nicht erreichbar, losgelöst starten."""
    cfg = config.laden().get("ollama") or {}
    if not cfg.get("modell"):
        return

    def arbeit() -> None:
        try:
            import httpx

            from ...modelle import ollama

            basis = (cfg.get("url") or "http://localhost:11434").rstrip("/")
            try:
                httpx.get(f"{basis}/api/tags", timeout=2)
            except httpx.HTTPError:
                ollama._selbst_starten(basis)
        except Exception:  # noqa: BLE001  das lokale Modell darf den Start nie stören
            _log.warning("Ollama ließ sich nicht starten", exc_info=True)

    threading.Thread(target=arbeit, name="ollama", daemon=True).start()


# ---------------------------------------------------------------- Port und laufende Instanz

def _adresse(host: str) -> str:
    """Zieladresse für bind und Abfragen; `localhost` wird fest zu 127.0.0.1 (sonst träfe es je nach System ::1)."""
    return "::1" if host == "::1" else "127.0.0.1"


def _binden(adresse: str, port: int) -> socket.socket | None:
    """Belegt den Port für diesen Start; `None`, wenn er vergeben ist. Wer den Socket hat, ist Eigentümer: Bei zwei
    gleichzeitigen Starts gewinnt genau einer."""
    s = socket.socket(socket.AF_INET6 if ":" in adresse else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:   # sonst sperrt der eben beendete Server den Port noch eine Minute
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((adresse, port))
        s.listen(128)   # sofort: Linux lässt mehrere Sockets mit SO_REUSEADDR binden, solange keiner lauscht
    except OSError:
        s.close()
        return None
    return s


def _anfrage(adresse: str, port: int, methode: str, pfad: str, timeout: float = 1) -> tuple[int | None, dict]:
    """(Status, JSON-Objekt) von genut auf diesem Rechner, ohne Proxy; (None, {}) ohne HTTP-Antwort."""
    v = http.client.HTTPConnection(adresse, port, timeout=timeout)
    try:
        v.request(methode, pfad, headers={"Host": f"localhost:{port}", KOPFZEILE: "1"})
        r = v.getresponse()
        roh = r.read(10_000)
        try:
            daten = json.loads(roh)
        except ValueError:
            daten = None
        return r.status, daten if isinstance(daten, dict) else {}
    except (OSError, http.client.HTTPException):
        return None, {}
    finally:
        v.close()


def _instanz(adresse: str, port: int) -> str:
    """Wer antwortet am Port? `eigen`, `fremd`, `endet` (genut beendet sich gerade) oder `keine` Antwort."""
    status, daten = _anfrage(adresse, port, "GET", "/api/fenster/instanz")
    if status is None:
        return "keine"
    if status == 200 and daten.get("app") == "genut" and daten.get("kennung") == kennung():
        return "eigen"
    return "endet" if status == 503 else "fremd"


def _port_uebernehmen(adresse: str, port: int) -> socket.socket | str:
    """Socket (Port frei), `eigen` oder `fremd`. Startet oder endet am Port gerade etwas, wird kurz gewartet."""
    beginn = time.monotonic()
    while True:
        if s := _binden(adresse, port):
            return s
        if (wer := _instanz(adresse, port)) in ("eigen", "fremd"):
            return wer
        eigen = (installation.pid_datei_lesen() or (0, 0))[1] == port
        if time.monotonic() - beginn > (PORTFRIST_EIGEN_S if eigen else PORTFRIST_S):
            return "fremd"
        time.sleep(0.25)


# ---------------------------------------------------------------- Server

class _Server:
    """uvicorn im Hintergrund-Thread. Auch der Import von genut läuft dort: hängt oder scheitert er, merkt es die
    Startfrist."""

    def __init__(self, sock: socket.socket, adresse: str, port: int):
        self.sock, self.adresse, self.port = sock, adresse, port
        self.uvicorn = None
        self.faden = threading.Thread(target=self._lauf, name="server", daemon=True)

    def _lauf(self) -> None:
        try:
            import uvicorn

            self.uvicorn = uvicorn.Server(uvicorn.Config(
                "genut.server:app", host=self.adresse, port=self.port, log_config=None, log_level="info",
                timeout_graceful_shutdown=3))
            self.uvicorn.run(sockets=[self.sock])
        except BaseException:  # noqa: BLE001  uvicorn meldet Importfehler mit SystemExit
            _log.exception("Der Server ist mit einem Fehler beendet")
        finally:
            self.sock.close()

    def starten(self) -> bool:
        """`True`, sobald genut antwortet; `False` nach `STARTFRIST_S`, bei einem Fehler oder wenn genut enden soll."""
        self.faden.start()
        frist = time.monotonic() + STARTFRIST_S
        while time.monotonic() < frist and self.faden.is_alive() and not zustand.ende.is_set():
            if self.uvicorn is not None and self.uvicorn.started and _instanz(self.adresse, self.port) == "eigen":
                return True
            time.sleep(0.1)
        return False

    def beenden(self) -> None:
        if self.uvicorn is not None:
            self.uvicorn.should_exit = True
        self.faden.join(10)
        if self.faden.is_alive():
            _log.warning("Der Server endet nicht von selbst")


def _jobs():
    from ... import server   # erst bei Gebrauch: server.py hängt dieses Modul beim Import ein

    return server.JOBS


# ---------------------------------------------------------------- Fenster, Tab und Puls

class _Pulswaechter:
    """Stellt fest, dass keine genut-Seite mehr offen ist (research R6)."""

    def __init__(self):
        try:
            self.frist = float(os.environ.get("GENUT_PULS_FRIST_S") or PULSFRIST_S)
        except ValueError:
            self.frist = PULSFRIST_S
        self.takt = min(30.0, self.frist / 4)
        self.letzte = time.monotonic()
        zustand.puls()

    def abgelaufen(self) -> bool:
        jetzt = time.monotonic()
        if jetzt - self.letzte < self.takt:
            return False
        if jetzt - self.letzte > self.takt + 60:   # Rechner war im Ruhezustand: der Seite Zeit für einen Puls geben
            zustand.puls()
        self.letzte = jetzt
        return jetzt - zustand.letzter_puls > self.frist and not _jobs().irgendeiner_laeuft()


def _fenster_oeffnen(fund: browser.BrowserFund, url: str) -> subprocess.Popen | None:
    befehl = browser.startschalter(fund, url, ordner() / "profil", version.namen(
        version.aktive_version(config.WURZEL))["app_id"])
    try:
        return subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=os.name != "nt", **ohne_fenster())
    except OSError as e:
        _log.warning("%s ließ sich nicht starten (%s)", fund.pfad, e)
        return None


def _tab_oeffnen(url: str) -> None:
    try:
        offen = webbrowser.open(url + "?modus=tab")
    except (webbrowser.Error, OSError):
        offen = False
    if not offen:
        meldung.zeigen(meldung.TITEL, meldung.KEIN_BROWSER.format(url=url))


def _auf_fenster_warten(proc: subprocess.Popen) -> bool:
    """Wartet auf das Ende des Browsers. `False`: er hat sofort an einen laufenden Prozess übergeben."""
    beginn = time.monotonic()
    waechter = _Pulswaechter() if _system == "darwin" else None
    while proc.poll() is None:
        if zustand.ende.wait(0.25):
            return True
        if waechter and waechter.abgelaufen():
            _log.info("Keine Seite mehr offen, der Browser läuft noch: beenden")
            return True
    return time.monotonic() - beginn >= UEBERGABE_S


def _auf_puls_warten() -> None:
    zustand.modus = "tab"
    waechter = _Pulswaechter()
    while not zustand.ende.wait(min(waechter.takt, 1)):
        if waechter.abgelaufen():
            _log.info("Seit %d s keine genut-Seite offen", waechter.frist)
            return


def _browser_beenden(proc: subprocess.Popen | None) -> None:
    """Nur der Browser-Prozess, den dieser Start mit dem eigenen Profil geöffnet hat."""
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------- Befehle

def _bei_signal(_nummer, _rahmen) -> None:
    zustand.ende.set()


def starten() -> int:
    """`python -m genut fenster`. Rückgabe: Exit-Code."""
    datei = _ausgabe_ins_log()
    _pfad_setzen()
    try:
        cfg = config.laden()["server"]
        host, port = str(cfg["host"]), int(cfg["port"])
        if not 0 < port < 65536:
            raise ValueError(f"[server] port = {port}")
    except Exception:  # noqa: BLE001  kaputte config.toml in jeder Form
        _log.exception("config.toml ist nicht lesbar")
        meldung.zeigen(meldung.TITEL, meldung.STARTET_NICHT.format(log=log_datei()))
        return STARTET_NICHT
    if host not in ("127.0.0.1", "localhost", "::1"):
        meldung.zeigen(meldung.TITEL, meldung.HOST_NICHT_LOKAL)
        return HOST_FALSCH
    adresse = _adresse(host)
    url = f"http://{'localhost' if adresse == '::1' else adresse}:{port}/"

    lage = _port_uebernehmen(adresse, port)
    if lage == "fremd":
        meldung.zeigen(meldung.TITEL, meldung.PORT_BELEGT.format(port=port))
        return PORT_FREMD
    fund = browser.finden()
    if lage == "eigen":
        _log.info("genut läuft schon, es öffnet sich nur ein weiteres Fenster")
        if fund is None or _fenster_oeffnen(fund, url) is None:
            _tab_oeffnen(url)
        return OK

    _log_leeren(datei)
    _log.info("Start auf %s, Browser: %s", url, f"{fund.art} ({fund.quelle}: {fund.pfad})" if fund else "keiner")
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), _bei_signal)
    zustand.modus, zustand.browser = ("fenster" if fund else "tab"), fund
    server = _Server(lage, adresse, port)
    installation.pid_datei_schreiben(port)
    proc = None
    try:
        if not server.starten():
            if zustand.ende.is_set():
                return OK
            zustand.ende.set()
            server.beenden()
            meldung.zeigen(meldung.TITEL, meldung.STARTET_NICHT.format(log=log_datei()))
            return STARTET_NICHT
        _ollama_starten()
        proc = _fenster_oeffnen(fund, url) if fund else None
        if proc is None:
            zustand.modus, zustand.browser = "tab", None
            _tab_oeffnen(url)
            _auf_puls_warten()
        elif not _auf_fenster_warten(proc):
            _log.info("Der Browser hat an ein laufendes Fenster übergeben")
            _auf_puls_warten()
        return OK
    finally:
        _log.info("genut wird beendet")
        zustand.ende.set()
        _browser_beenden(proc)
        if "genut.server" in sys.modules and server.faden.is_alive():
            _jobs().alle_abbrechen(ABBRUCHFRIST_S)
        server.beenden()
        installation.pid_datei_loeschen()


def verlassen(code: int) -> None:
    """Prozess verlassen, spätestens nach 5 s hart: ein hängender Thread darf genut nicht im Hintergrund halten."""
    wecker = threading.Timer(5, os._exit, (code,))
    wecker.daemon = True
    wecker.start()
    sys.exit(code)


def beenden() -> int:
    """`python -m genut beenden`: die laufende Instanz dieser Installation beenden. Immer 0, Ergebnis im Log."""
    _ausgabe_ins_log()
    eintrag = installation.pid_datei_lesen()
    if eintrag is None:
        _log.info("beenden: genut lief nicht")
        return 0
    pid, port = eintrag
    adresse = next((a for a in ("127.0.0.1", "::1") if _instanz(a, port) == "eigen"), None)
    if adresse is None:   # nichts, etwas Fremdes (PID wiederverwendet) oder schon am Beenden
        _log.info("beenden: genut dieser Installation lief nicht")
        return 0
    _anfrage(adresse, port, "POST", "/api/fenster/beenden", timeout=5)
    frist = time.monotonic() + 10
    while time.monotonic() < frist:
        if s := _binden(adresse, port):
            s.close()
            _log.info("beenden: genut ist beendet")
            return 0
        time.sleep(0.2)
    _log.warning("beenden: keine Reaktion, Prozess %d wird beendet", pid)
    try:
        os.kill(pid, signal.SIGTERM)   # unter Windows TerminateProcess
    except OSError as e:
        _log.warning("beenden: %s", e)
    return 0
