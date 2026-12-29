import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from genut import config, env_datei
from genut.funktionen.lernraum import betrieb, eigen, programm, routen, tunnel

from .hilfen import freier_port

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


@pytest.fixture
def eigen_dateien(tmp_path, monkeypatch):
    """Eigene `config.toml` und `.env`, nie die echten."""
    cfg, env = tmp_path / "config.toml", tmp_path / "schluessel" / ".env"
    env.parent.mkdir()
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    monkeypatch.delenv(eigen.TOKEN, raising=False)
    monkeypatch.setattr(env_datei, "pfad", lambda: env)
    config.laden.cache_clear()
    yield cfg, env
    config.laden.cache_clear()


@pytest.fixture
def eigene_attrappe(eigen_dateien, monkeypatch):
    """Die Attrappe spielt Cloudflare mit der eigenen Domain: Sie lauscht auf einem festen Port und leitet zum Port des Raums."""
    aussen, port, host = freier_port(), freier_port(), "unterricht.schule.at"
    monkeypatch.setattr(programm, "vorhanden", lambda: Path("cloudflared"))
    monkeypatch.setattr(tunnel, "_befehl", lambda _: [sys.executable, str(ATTRAPPE)])
    monkeypatch.setattr(tunnel, "im_dns", lambda host: ["127.0.0.1"])
    monkeypatch.setattr(eigen, "ursprung", lambda host: f"http://127.0.0.1:{aussen}")
    monkeypatch.setenv("GENUT_ATTRAPPE_EIGEN", f"{aussen}:{port}")
    return SimpleNamespace(adresse=f"http://127.0.0.1:{aussen}", port=port, host=host)
