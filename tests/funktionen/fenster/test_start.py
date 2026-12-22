"""`python -m genut fenster` und `beenden` als eigene Prozesse mit Attrappen-Browser (013 T010).

Kein echter Browser: `GENUT_BROWSER` zeigt auf die Attrappe oder `keiner`, der Standardbrowser (`webbrowser`) kommt
über `$BROWSER` ebenfalls von ihr. Eigener Port, eigene Konfiguration, Projekte und PID-Datei in `tmp_path`.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from genut import config
from genut.funktionen.fenster import start, version

WURZEL = Path(__file__).resolve().parents[3]
HIER = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(os.name == "nt", reason="Attrappen sind Shell-Skripte; Windows prüft der Workflow")


def _frei() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _belegt(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _bis(bedingung, frist: float, was: str):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if wert := bedingung():
            return wert
        time.sleep(0.05)
    pytest.fail(f"{was} nicht innerhalb von {frist} s")


def _lebt(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Umgebung:
    def __init__(self, tmp: Path):
        self.tmp, self.port = tmp, _frei()
        self.config("")
        self.browser = tmp / "bin mit leerzeichen" / "google-chrome"
        self.browser.parent.mkdir()
        self.browser.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{HIER / "attrappe_browser.py"}" "$@"\n',
                                encoding="utf-8")
        self.browser.chmod(0o755)
        self.log, self.meldungen, self.pid = tmp / "browser.jsonl", tmp / "meldungen.jsonl", tmp / "server.pid"
        self.prozesse: list[subprocess.Popen] = []
        self.env = {**os.environ, "GENUT_CONFIG": str(tmp / "config.toml"), "GENUT_PROJEKTE": str(tmp / "projekte"),
                    "GENUT_PID_DATEI": str(self.pid), "GENUT_FENSTER_ORDNER": str(tmp / "fenster"),
                    "GENUT_MELDUNG_DATEI": str(self.meldungen), "GENUT_BROWSER": str(self.browser),
                    "BROWSER": str(self.browser), "ATTRAPPE_LOG": str(self.log), "ATTRAPPE_S": "60"}
        self.env.pop("GENUT_BROWSER_EXTRA", None)
        self.env.pop("GENUT_PULS_FRIST_S", None)

    def config(self, mehr: str, host: str = "127.0.0.1") -> None:
        # ohne Ollama und ohne KI-Erkennung: kein Test startet oder fragt etwas Echtes
        (self.tmp / "config.toml").write_text(
            f'[server]\nhost = "{host}"\nport = {self.port}\n[ollama]\nmodell = ""\n'
            f"[funktionen]\nki_einrichtung = false\n{mehr}", encoding="utf-8")

    def lauf(self, *args: str, fahrer: bool = False, **env: str) -> subprocess.Popen:
        befehl = [sys.executable, str(HIER / "fahrer.py")] if fahrer else [sys.executable, "-m", "genut", *args]
        p = subprocess.Popen(befehl, cwd=WURZEL, env={**self.env, "PYTHONPATH": str(WURZEL), **env},
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.prozesse.append(p)
        return p

    def anfrage(self, methode: str, pfad: str) -> tuple[int | None, dict]:
        return start._anfrage("127.0.0.1", self.port, methode, pfad)

    def bereit(self) -> dict:
        def frage():
            status, daten = self.anfrage("GET", "/api/fenster/instanz")
            return daten if status == 200 else None
        return _bis(frage, 30, "Server erreichbar")

    def aufrufe(self) -> list[dict]:
        return [json.loads(z) for z in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []

    def fenster(self, anzahl: int = 1) -> list[dict]:
        return _bis(lambda: len(self.aufrufe()) >= anzahl and self.aufrufe(), 30, f"{anzahl} Browser-Aufrufe")

    def gemeldet(self) -> list[str]:
        if not self.meldungen.exists():
            return []
        return [json.loads(z)["text"] for z in self.meldungen.read_text(encoding="utf-8").splitlines()]

    def server_log(self) -> str:
        return (self.tmp / "fenster" / "server.log").read_text(encoding="utf-8")


@pytest.fixture
def u(tmp_path):
    umg = Umgebung(tmp_path)
    yield umg
    for p in umg.prozesse:
        if p.poll() is None:
            p.kill()
        p.communicate()
    for a in umg.aufrufe():   # Attrappen laufen in eigener Sitzung
        if _lebt(a["pid"]):
            os.kill(a["pid"], signal.SIGKILL)


def _ende(p: subprocess.Popen, frist: float = 15) -> int:
    try:
        return p.wait(frist)
    except subprocess.TimeoutExpired:
        pytest.fail(f"genut endet nicht innerhalb von {frist} s")


def test_fenster_zu_beendet_genut(u):                                                    # (a), (h)
    (u.tmp / "fenster").mkdir()
    (u.tmp / "fenster" / "server.log").write_text("vom letzten Start\n", encoding="utf-8")
    p = u.lauf("fenster", ATTRAPPE_S="4")
    assert u.bereit() == {"app": "genut", "kennung": start.kennung(), "modus": "fenster"}
    aufruf, = u.fenster()
    assert u.pid.read_text(encoding="utf-8") == f"{p.pid} {u.port}\n"
    _bis(lambda: not _lebt(aufruf["pid"]), 10, "Attrappe beendet")
    zu = time.monotonic()
    _bis(lambda: not _belegt(u.port), 5, "Port frei")
    assert _ende(p) == 0 and time.monotonic() - zu < 10
    args = aufruf["args"]
    assert args[0] == f"--app=http://127.0.0.1:{u.port}/"
    assert f"--user-data-dir={u.tmp / 'fenster' / 'profil'}" in args
    app_id = version.namen(version.aktive_version(config.WURZEL))["app_id"]   # je Versionsbranch anders
    assert f"--class={app_id}" in args and "--disable-background-mode" in args
    assert not u.pid.exists() and u.gemeldet() == []
    assert p.communicate() == ("", "")
    log = u.server_log()
    assert "uvicorn INFO Started server process" in log and "/api/fenster/instanz" in log
    assert "fenster INFO Start auf" in log and "vom letzten Start" not in log


def test_zweiter_start_oeffnet_nur_ein_fenster(u):                                       # (b)
    erster = u.lauf("fenster")
    u.bereit()
    u.fenster()
    zweiter = u.lauf("fenster")
    assert _ende(zweiter) == 0
    auf = u.fenster(2)
    assert auf[0]["args"] == auf[1]["args"]
    os.kill(auf[1]["pid"], signal.SIGTERM)   # das zweite Fenster zu: der erste Start läuft weiter
    time.sleep(start.UEBERGABE_S + 0.5)   # kürzer offen gälte das erste Fenster als Übergabe
    assert erster.poll() is None and u.bereit()["modus"] == "fenster"
    log = u.server_log()   # der zweite Start hat das Log der laufenden Instanz nicht geleert
    assert "fenster INFO Start auf" in log and "läuft schon" in log
    os.kill(auf[0]["pid"], signal.SIGTERM)
    assert _ende(erster) == 0 and not _belegt(u.port)


def test_gleichzeitige_starts_ergeben_einen_server(u):
    a, b = u.lauf("fenster"), u.lauf("fenster")
    u.fenster(2)
    _bis(lambda: (a.poll() is None) != (b.poll() is None), 15, "genau ein Start übrig")
    assert u.gemeldet() == [] and u.bereit()["modus"] == "fenster"


def test_laeuft_ueber_serve_und_bleibt(u):                                               # US1.5, T011
    serve = u.lauf("serve")
    assert u.bereit()["modus"] == "serve"
    assert _ende(u.lauf("fenster", ATTRAPPE_S="0")) == 0
    u.fenster()
    time.sleep(0.5)
    assert serve.poll() is None and u.bereit()["modus"] == "serve"


@pytest.fixture
def fremder_server(u):
    """Kleiner HTTP-Server am Port von genut; `antwort` = JSON für /api/fenster/instanz oder None (404)."""
    halter = {"antwort": None, "beenden": 0}

    class Griff(BaseHTTPRequestHandler):
        def do_GET(self):
            roh = json.dumps(halter["antwort"]).encode()
            self.send_response(200 if halter["antwort"] else 404)
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)

        def do_POST(self):
            halter["beenden"] += 1
            self.do_GET()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", u.port), Griff)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield halter
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("antwort", [None, {"app": "genut", "kennung": "0123456789abcdef", "modus": "fenster"}])
def test_port_fremd_belegt(u, fremder_server, antwort):                                  # (c)
    fremder_server["antwort"] = antwort
    p = u.lauf("fenster")
    assert _ende(p) == 2 and u.aufrufe() == [] and not u.pid.exists()
    assert u.gemeldet() == [start.meldung.PORT_BELEGT.format(port=u.port)]


def test_port_belegt_ohne_antwort(u, monkeypatch):
    monkeypatch.setattr(start, "PORTFRIST_S", 1)
    monkeypatch.setenv("GENUT_PID_DATEI", str(u.pid))
    with socket.socket() as s:   # nimmt Verbindungen an, sagt aber nichts
        s.bind(("127.0.0.1", u.port))
        s.listen()
        assert start._port_uebernehmen("127.0.0.1", u.port) == "fremd"
    frei = start._port_uebernehmen("127.0.0.1", u.port)
    assert isinstance(frei, socket.socket)
    frei.close()


@pytest.mark.parametrize("inhalt, code", [
    ("[server\nport = ", 3), ('[server]\nport = "abc"\n', 3), ('server = "x"\n', 3),
    ('[server]\nhost = "0.0.0.0"\n', 4),
])
def test_kaputte_konfiguration(u, inhalt, code):                                         # (d)
    (u.tmp / "config.toml").write_text(inhalt, encoding="utf-8")
    p = u.lauf("fenster")
    assert _ende(p) == code and u.aufrufe() == [] and not u.pid.exists()
    text, = u.gemeldet()
    assert ("server.log" in text) if code == 3 else ("127.0.0.1" in text)
    assert p.communicate() == ("", "")


def test_server_startet_nicht(u):                                                        # US1.7
    """Fehler beim Laden von genut.server: Meldung mit Log, kein Prozess übrig."""
    kaputt = u.tmp / "kaputt.py"
    kaputt.write_text("import sys\nsys.modules['genut.export'] = None\n"
                      "from genut.__main__ import main\nmain(['fenster'])\n", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(kaputt)], cwd=WURZEL, env={**u.env, "PYTHONPATH": str(WURZEL)},
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    u.prozesse.append(p)
    assert _ende(p) == 3 and u.aufrufe() == [] and not _belegt(u.port) and not u.pid.exists()
    assert u.gemeldet() == [start.meldung.STARTET_NICHT.format(log=u.tmp / "fenster" / "server.log")]
    assert "genut.export" in u.server_log()


def test_uebergabe_wechselt_in_den_puls_modus(u):                                        # (e)
    p = u.lauf("fenster", ATTRAPPE_S="0", GENUT_PULS_FRIST_S="2")
    u.bereit()
    _bis(lambda: u.bereit()["modus"] == "tab", 5, "Puls-Modus")
    for _ in range(8):   # 4 s lang Pulse: genut bleibt
        assert u.anfrage("POST", "/api/fenster/puls") == (200, {"ok": True})
        time.sleep(0.5)
    assert p.poll() is None
    _, z = u.anfrage("GET", "/api/fenster/zustand")
    assert z["browser"] == "chrome" and z["leiste"] is False   # Chrome ist da, nur das Fenster gehört einem anderen
    letzter = time.monotonic()
    assert _ende(p, 12) == 0 and time.monotonic() - letzter > 1
    assert not _belegt(u.port)


@pytest.mark.parametrize("browser", ["keiner", "/gibt/es/nicht/chrome"])
def test_ohne_browser_ersatz_tab(u, browser):                                            # US4.2
    p = u.lauf("fenster", GENUT_BROWSER=browser, ATTRAPPE_S="0", GENUT_PULS_FRIST_S="3")
    aufruf, = u.fenster()
    assert aufruf["args"] == [f"http://127.0.0.1:{u.port}/?modus=tab"]
    _, z = u.anfrage("GET", "/api/fenster/zustand")
    assert z == {"modus": "tab", "browser": None, "leiste": True, "download": "https://www.google.com/chrome/"}
    assert _ende(p) == 0


def test_laufender_vorgang_verhindert_das_ende_ohne_puls(u):                             # (f)
    datei = u.tmp / "job.txt"
    p = u.lauf(fahrer=True, ATTRAPPE_S="0", GENUT_PULS_FRIST_S="1", FAHRER_JOB=str(datei), FAHRER_JOB_S="6")
    _bis(datei.exists, 30, "Vorgang gestartet")
    u.bereit()
    time.sleep(3.5)
    assert p.poll() is None and datei.read_text(encoding="utf-8") == "laeuft"
    assert _ende(p) == 0 and datei.read_text(encoding="utf-8") == "fertig"


def test_fenster_zu_bricht_vorgaenge_ab(u):                                              # (g), FR-012
    datei = u.tmp / "job.txt"
    p = u.lauf(fahrer=True, ATTRAPPE_S="4", FAHRER_JOB=str(datei))
    _bis(datei.exists, 30, "Vorgang gestartet")
    assert _ende(p, 25) == 0 and datei.read_text(encoding="utf-8") == "abgebrochen"


def test_beenden_beendet_die_laufende_instanz(u):                                        # (i)
    p = u.lauf("fenster")
    u.bereit()
    aufruf, = u.fenster()
    b = u.lauf("beenden")
    assert _ende(b) == 0 and _ende(p) == 0
    assert not _belegt(u.port) and not u.pid.exists()
    _bis(lambda: not _lebt(aufruf["pid"]), 5, "das Fenster ist mit zu")
    assert _ende(u.lauf("beenden")) == 0   # läuft nicht mehr: trotzdem 0
    assert b.communicate() == ("", "")


def test_beenden_auch_beim_terminal_start(u):
    p = u.lauf("serve")
    u.bereit()
    assert _ende(u.lauf("beenden")) == 0 and _ende(p) == 0
    assert not _belegt(u.port) and not u.pid.exists()


def test_beenden_ignoriert_fremde_instanz(u, fremder_server):                            # (i)
    fremder_server["antwort"] = {"app": "genut", "kennung": "0123456789abcdef", "modus": "serve"}
    u.pid.write_text(f"{os.getpid()} {u.port}\n", encoding="utf-8")   # PID wiederverwendet: dieser Testprozess
    assert _ende(u.lauf("beenden")) == 0 and fremder_server["beenden"] == 0


def test_sigterm_raeumt_auf(u):
    p = u.lauf("fenster")
    u.bereit()
    aufruf, = u.fenster()
    p.terminate()
    assert _ende(p) == 0 and not u.pid.exists() and not _belegt(u.port)
    _bis(lambda: not _lebt(aufruf["pid"]), 5, "Browser beendet")


def test_macos_browser_laeuft_nach_dem_fenster_weiter(u):                                # (j)
    p = u.lauf(fahrer=True, FAHRER_SYSTEM="darwin", GENUT_PULS_FRIST_S="2")
    u.bereit()
    aufruf, = u.fenster()
    for _ in range(8):   # Fenster offen: Pulse kommen
        u.anfrage("POST", "/api/fenster/puls")
        time.sleep(0.5)
    assert p.poll() is None and _lebt(aufruf["pid"])
    assert _ende(p) == 0 and not _belegt(u.port)
    _bis(lambda: not _lebt(aufruf["pid"]), 5, "Browser beendet")


def test_pfad_txt_kommt_vor_den_suchpfad(tmp_path, monkeypatch):                         # R10
    monkeypatch.setenv("GENUT_FENSTER_ORDNER", str(tmp_path))
    monkeypatch.setenv("PATH", "/alt")
    start._pfad_setzen()
    assert os.environ["PATH"] == "/alt"
    (tmp_path / "pfad.txt").write_text("/node ä/bin\n\n/heim/.local/bin\n", encoding="utf-8")
    start._pfad_setzen()
    assert os.environ["PATH"] == os.pathsep.join(["/node ä/bin", "/heim/.local/bin", "/alt"])


def test_ruhezustand_beendet_nicht_sofort(monkeypatch):
    """Nach dem Aufwachen bekommt die Seite Zeit für einen Puls, bevor die Frist zählt."""
    uhr = {"t": 1000.0}
    monkeypatch.setattr(start.time, "monotonic", lambda: uhr["t"])
    monkeypatch.setattr(start, "_jobs", lambda: type("J", (), {"irgendeiner_laeuft": lambda self: None})())
    monkeypatch.setattr(start, "zustand", start.Zustand(modus="tab"))
    monkeypatch.delenv("GENUT_PULS_FRIST_S", raising=False)
    w = start._Pulswaechter()
    uhr["t"] += 8 * 3600
    assert w.abgelaufen() is False
    for _ in range(20):
        uhr["t"] += 30
        assert w.abgelaufen() is False
    uhr["t"] += 30
    assert w.abgelaufen() is True
