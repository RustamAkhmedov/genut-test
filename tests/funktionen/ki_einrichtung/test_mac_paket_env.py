"""Mac-Paket: Der Gemini-Schlüssel wird außerhalb der App gespeichert (tests/test_mac_paket.py)."""
from genut.funktionen.ki_einrichtung import env
from genut.modelle import gemini


def test_schluessel_ausserhalb_der_app(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(gemini, "WURZEL", tmp_path / "Applications/genUt.app/Contents/Resources/genut")
    assert env.env_pfad() == tmp_path / "Library/Application Support/genUt/.env"
