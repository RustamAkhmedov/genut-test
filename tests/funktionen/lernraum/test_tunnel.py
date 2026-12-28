"""Tunnel mit Attrappe: erst die geprüfte Adresse zeigen, ausweichen, melden, nie verwaisen (research R1, R7)."""
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from genut.funktionen.lernraum import programm, tunnel
from genut.funktionen.lernraum.raum_server import RaumServer
from genut.funktionen.lernraum.tunnel import Tunnel
from genut.funktionen.lernraum.zustand import Raum

ATTRAPPE = Path(__file__).with_name("tunnel_attrappe.py")
WURZEL = Path(__file__).resolve().parents[3]


def _warten(bedingung, frist=15):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if wert := bedingung():
            return wert
        time.sleep(0.03)
    pytest.fail("Frist abgelaufen")


def _lebt(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    if sys.platform == "linux":   # ein Zombie zählt nicht
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    return True


@pytest.fixture
def aufbau(tmp_path, monkeypatch):
    monkeypatch.setattr(programm, "ordner", lambda: tmp_path)
    monkeypatch.setattr(tunnel, "_befehl", lambda _: [sys.executable, str(ATTRAPPE)])
    monkeypatch.setattr(tunnel, "ADRESSE", re.compile(r"http://127\.0\.0\.1:\d+"))
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ["127.0.0.1"])
    monkeypatch.setattr(tunnel, "PAUSEN_S", (0.1,))
    offen = []

    def starten(verhalten="gut"):
        monkeypatch.setenv("GENUT_ATTRAPPE", verhalten)
        raum = Raum("tunnel")
        server = RaumServer(raum)
        server.starten()
        t = Tunnel(raum, server.port, tmp_path / "cloudflared")
        t.starten()
        offen.append((t, server))
        return raum, t

    yield starten
    for t, server in offen:
        t.beenden()
        server.beenden()


def _pid(tmp_path) -> int:
    return int(_warten(lambda: (tmp_path / "tunnel.pid").exists() and (tmp_path / "tunnel.pid").read_text().strip()))


def test_adresse_erst_wenn_erreichbar(aufbau, monkeypatch, tmp_path):
    monkeypatch.setattr(tunnel, "im_dns", lambda host: [])
    raum, t = aufbau()
    _warten(lambda: raum.schritt == "dns")
    time.sleep(0.3)
    assert raum.zustand == "startet" and raum.link() is None and raum.stand_lokal(0)["raum"]["link"] is None
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ["127.0.0.1"])
    _warten(raum.laeuft)
    assert httpx.get(raum.link() + "/da").json()["kennung"] == raum.kennung
    pid = _pid(tmp_path)
    t.beenden()
    assert not _lebt(pid) and not (tmp_path / "tunnel.pid").exists()
    with pytest.raises(httpx.HTTPError):
        httpx.get(raum.link() + "/da")


def test_spaete_adresse(aufbau, monkeypatch):
    """Cloudflare trägt neue Adressen oft erst nach Minuten ein: weiter warten, die Frist fürs Verbinden zählt da nicht."""
    monkeypatch.setattr(tunnel, "FRIST_S", 0.8)
    monkeypatch.setattr(tunnel, "LANGE_S", 0.5)
    monkeypatch.setattr(tunnel, "DNS_PAUSE_S", 0.1)
    monkeypatch.setattr(tunnel, "im_dns", lambda host: [])
    raum, _ = aufbau()
    _warten(lambda: raum.schritt == "dns_lange")
    time.sleep(1)
    assert raum.zustand == "startet" and raum.link() is None
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ["127.0.0.1"])
    _warten(raum.laeuft)


def test_adresse_kommt_nie(aufbau, monkeypatch):
    monkeypatch.setattr(tunnel, "ADRESSE_S", 1)
    monkeypatch.setattr(tunnel, "im_dns", lambda host: [])
    raum, _ = aufbau()
    _warten(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == "adresse" and raum.link() is None


def test_tunnel_stirbt_beim_warten(aufbau, monkeypatch):
    monkeypatch.setattr(tunnel, "im_dns", lambda host: [])
    raum, _ = aufbau("faellt_um")
    _warten(lambda: raum.zustand == "fehler", 6)
    assert raum.fehler["art"] == "netz"


def test_falsche_kennung_zaehlt_nicht(aufbau, monkeypatch):
    monkeypatch.setattr(tunnel, "PRUEFEN_S", 1.5)
    monkeypatch.setattr(tunnel, "_da", lambda *a: "falsch")
    raum, _ = aufbau()
    _warten(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == "unerreichbar" and raum.link() is None


def test_ausweichen_auf_http2(aufbau, monkeypatch):
    monkeypatch.setattr(tunnel, "QUIC_S", 0.7)
    raum, t = aufbau("nur_http2")
    _warten(raum.laeuft)
    assert t.art == "http2"


def test_keine_verbindung(aufbau, monkeypatch, tmp_path):
    monkeypatch.setattr(tunnel, "QUIC_S", 0.5)
    monkeypatch.setattr(tunnel, "FRIST_S", 1.5)
    raum, _ = aufbau("nie")
    _warten(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == "netz"
    _warten(lambda: not (tmp_path / "tunnel.pid").exists())   # nichts bleibt offen


def test_programm_endet_sofort_der_ersatzweg(aufbau):
    start = time.monotonic()
    raum, _ = aufbau("endet")
    _warten(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == "netz" and time.monotonic() - start < 5   # nicht die Frist abwarten


def test_programm_startet_nicht(aufbau, monkeypatch):
    monkeypatch.setattr(tunnel, "_befehl", lambda _: ["/gibt/es/nicht"])
    raum, _ = aufbau()
    _warten(lambda: raum.zustand == "fehler")
    assert raum.fehler["art"] == "gesperrt"


def test_neue_adresse_nach_abbruch(aufbau, monkeypatch):
    raum, _ = aufbau("faellt_um")
    _warten(raum.laeuft)
    alt = raum.adresse
    monkeypatch.setenv("GENUT_ATTRAPPE", "gut")
    _warten(lambda: raum.adresse != alt)
    s = raum.stand_lokal(0)["raum"]
    assert s["adresse_neu"] is True and s["getrennt"] is False and raum.zustand == "offen"


def test_trennung_wird_gemeldet(aufbau):
    raum, _ = aufbau("trennt")
    _warten(raum.laeuft)
    alt = raum.adresse
    _warten(lambda: raum.getrennt)
    _warten(lambda: not raum.getrennt)
    assert raum.adresse == alt and raum.adresse_neu is False


def test_abbrechen_beim_starten(aufbau, tmp_path):
    raum, t = aufbau("nie")
    pid = _pid(tmp_path)
    t.beenden()
    assert not _lebt(pid) and raum.zustand == "startet"   # den Zustand setzt der Betrieb


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
def test_harter_abschuss_von_genut(tmp_path):
    """genUt wird abgeschossen, ohne aufräumen zu können: Der Wächter beendet den Tunnel (FR-005)."""
    skript = f"""
import re, sys, time
from pathlib import Path
from genut.funktionen.lernraum import programm, tunnel
from genut.funktionen.lernraum.raum_server import RaumServer
from genut.funktionen.lernraum.zustand import Raum
programm.ordner = lambda: Path({str(tmp_path)!r})
tunnel._befehl = lambda _: [sys.executable, {str(ATTRAPPE)!r}]
tunnel.ADRESSE = re.compile(r"http://127\\.0\\.0\\.1:\\d+")
tunnel.im_dns = lambda host: ["127.0.0.1"]
raum = Raum("tunnel"); server = RaumServer(raum); server.starten()
tunnel.Tunnel(raum, server.port, Path("x")).starten()
while not raum.laeuft(): time.sleep(0.05)
print(raum.link(), flush=True)
time.sleep(60)
"""
    p = subprocess.Popen([sys.executable, "-c", skript], cwd=WURZEL, stdout=subprocess.PIPE, text=True)
    try:
        link, pid = p.stdout.readline().strip(), _pid(tmp_path)
        assert httpx.get(link + "/da").status_code == 200 and _lebt(pid)
    finally:
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
    _warten(lambda: not _lebt(pid), 5)
    with pytest.raises(httpx.HTTPError):
        httpx.get(link + "/da")


# ---------------------------------------------------------------- Aufräumen nach einem Absturz

@pytest.mark.skipif(sys.platform == "win32", reason="nutzt sleep")
def test_alte_pid_nur_beim_eigenen_programm(tmp_path, monkeypatch):
    import shutil

    monkeypatch.setattr(programm, "ordner", lambda: tmp_path)
    eigenes = tmp_path / "cloudflared"
    shutil.copy(os.path.realpath(sys.executable), eigenes)
    fremd = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    eigen = subprocess.Popen([str(eigenes), "-c", "import time; time.sleep(60)"],
                             env={**os.environ, "PYTHONHOME": sys.base_prefix})
    try:
        (tmp_path / "tunnel.pid").write_text(f"{fremd.pid}\n")
        tunnel.aufraeumen(eigenes)
        assert fremd.poll() is None and not (tmp_path / "tunnel.pid").exists()
        (tmp_path / "tunnel.pid").write_text(f"{eigen.pid}\n")
        time.sleep(0.2)
        tunnel.aufraeumen(eigenes)
        assert eigen.wait(5) is not None
    finally:
        fremd.kill()
        eigen.kill()


@pytest.mark.parametrize("inhalt", ["", "quatsch", "-1", "0", "1", "99999999"])
def test_kaputte_pid_datei(tmp_path, monkeypatch, inhalt):
    monkeypatch.setattr(programm, "ordner", lambda: tmp_path)
    (tmp_path / "tunnel.pid").write_text(inhalt)
    tunnel.aufraeumen(tmp_path / "cloudflared")
    assert not (tmp_path / "tunnel.pid").exists()


# ---------------------------------------------------------------- Namensauflösung

def test_im_dns(monkeypatch):
    def antwort(request):
        if request.url.host == "1.1.1.1":
            raise httpx.ConnectError("gesperrt")
        assert request.url.params["name"] == "abc.trycloudflare.com"
        return httpx.Response(200, json={"Status": 0, "Answer": [{"type": 5, "data": "x."}, {"type": 1, "data": "104.16.0.1"}]})

    monkeypatch.setattr(tunnel, "_transport", lambda: httpx.MockTransport(antwort))
    assert tunnel.im_dns("abc.trycloudflare.com") == ["104.16.0.1"]
    monkeypatch.setattr(tunnel, "_transport", lambda: httpx.MockTransport(lambda r: httpx.Response(200, json={"Status": 3})))
    assert tunnel.im_dns("abc.trycloudflare.com") == []
    monkeypatch.setattr(tunnel, "_transport", lambda: httpx.MockTransport(lambda r: httpx.Response(403)))
    assert tunnel.im_dns("abc.trycloudflare.com") is None   # kein Dienst erreichbar, nicht „gibt es noch nicht“


def test_umgebung_ohne_fremde_einstellungen(monkeypatch):
    monkeypatch.setenv("TUNNEL_TOKEN", "x")
    assert "TUNNEL_TOKEN" not in tunnel._umgebung() and "PATH" in tunnel._umgebung()
