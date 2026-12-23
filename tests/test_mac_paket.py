"""genUt als ein Paket (macOS): Das Programm liegt in genUt.app, Projekte und Einstellungen außerhalb."""
from pathlib import Path

import pytest

from genut import config
from genut.funktionen.deinstallation import pruefen
from genut.modelle import gemini


@pytest.fixture
def paket(tmp_path, monkeypatch):
    for name in ("GENUT_CONFIG", "GENUT_PROJEKTE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    wurzel = tmp_path / "Applications" / "genUt.app" / "Contents" / "Resources" / "genut"
    wurzel.mkdir(parents=True)
    monkeypatch.setattr(config, "WURZEL", wurzel)
    monkeypatch.setattr(gemini, "WURZEL", wurzel)
    return wurzel


def test_daten_liegen_ausserhalb_der_app(paket, tmp_path):
    daten = tmp_path / "Library" / "Application Support" / "genUt"
    assert config.projekte_ordner() == daten / "projekte"
    assert config.config_pfad() == daten / "config.toml"


def test_gemini_schluessel_aus_den_daten(paket, tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    daten = tmp_path / "Library" / "Application Support" / "genUt"
    daten.mkdir(parents=True)
    (daten / ".env").write_text("GEMINI_API_KEY=abc\n", encoding="utf-8")
    assert gemini.schluessel() == "abc"


@pytest.mark.parametrize("ordner", ["genUt", "x/Contents/Resources/genut", "genUt.app/genut"])
def test_sonst_liegt_alles_im_genut_ordner(tmp_path, ordner):
    assert config.daten_ordner(tmp_path / ordner) == tmp_path / ordner


def test_deinstallation_nennt_die_app_und_die_einstellungen(paket, tmp_path):
    daten = tmp_path / "Library" / "Application Support" / "genUt"
    (daten / "projekte" / "mathe").mkdir(parents=True)
    (daten / "projekte" / "mathe" / "projekt.json").write_text("{}", encoding="utf-8")
    (daten / "config.toml").write_text("", encoding="utf-8")
    (paket / "deinstallieren.sh").write_text("", encoding="utf-8")
    z = pruefen.zustand()
    assert z["moeglich"] and z["projekte"] == {"pfad": str(daten / "projekte"), "innen": False, "anzahl": 1}
    assert z["entfernt_wird"] == [str(tmp_path / "Applications" / "genUt.app"), str(daten / "config.toml")]
    assert z["wurzel"] == str(tmp_path / "Applications" / "genUt.app")
    assert Path(z["von_hand"]["datei"]) == paket / "deinstallieren.sh"
