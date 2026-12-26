import re
import sys
from pathlib import Path

import pytest

from genut.funktionen.lernraum import betrieb, programm, routen, tunnel

ATTRAPPE = Path(__file__).with_name("tunnel_attrappe.py")


@pytest.fixture(autouse=True)
def lernraum_ordner(tmp_path, monkeypatch):
    """Kein Test schreibt nach `dev/.werkzeuge/lernraum`."""
    monkeypatch.setenv("GENUT_LERNRAUM_ORDNER", str(tmp_path / "lernraum"))
    return tmp_path / "lernraum"


@pytest.fixture
def tunnel_attrappe(monkeypatch):
    monkeypatch.setattr(programm, "vorhanden", lambda: Path("cloudflared"))
    monkeypatch.setattr(tunnel, "_befehl", lambda _: [sys.executable, str(ATTRAPPE)])
    monkeypatch.setattr(tunnel, "ADRESSE", re.compile(r"http://127\.0\.0\.1:\d+"))
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ["127.0.0.1"])


@pytest.fixture
def raumbetrieb(monkeypatch):
    """Frischer Betrieb für die Routen, danach ist sicher alles zu."""
    b = betrieb.Betrieb()
    monkeypatch.setattr(routen, "BETRIEB", b)
    monkeypatch.setattr(betrieb, "BETRIEB", b)
    yield b
    monkeypatch.setattr(betrieb, "ABSCHIED_S", 0)
    b.beenden()
