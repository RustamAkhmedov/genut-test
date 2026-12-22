"""`.env`-Einträge (genut/env_datei.py): setzen, ersetzen, entfernen, lesen."""
import os
import stat

import pytest

from genut import env_datei

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"


@pytest.fixture
def datei(tmp_path):
    return tmp_path / ".env"


def test_setzen_legt_datei_an_mit_0600(datei):
    env_datei.setzen("GENUT_API_X_KEY", SCHLUESSEL, datei)
    assert datei.read_bytes() == f"GENUT_API_X_KEY={SCHLUESSEL}\n".encode()
    if os.name == "posix":
        assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert [p.name for p in datei.parent.iterdir()] == [".env"]  # keine Temporärdatei übrig


def test_setzen_haengt_an_und_ersetzt_andere_zeilen_bleiben(datei):
    datei.write_bytes(b"# Kommentar\r\nA=1\r\nexport GENUT_API_X_KEY='alt'\r\nGENUT_API_X_KEY=alt2\r\nB=2")
    datei.chmod(0o644)
    env_datei.setzen("GENUT_API_X_KEY", SCHLUESSEL, datei)
    assert datei.read_bytes() == f"# Kommentar\r\nA=1\r\nGENUT_API_X_KEY={SCHLUESSEL}\r\nB=2".encode()
    env_datei.setzen("GENUT_API_Y_KEY", "zwei", datei)
    assert datei.read_bytes().endswith(b"B=2\r\nGENUT_API_Y_KEY=zwei\r\n")
    if os.name == "posix":
        assert stat.S_IMODE(datei.stat().st_mode) == 0o600


def test_setzen_entfernt_bom(datei):
    datei.write_bytes("﻿A=1\n".encode())
    env_datei.setzen("N", "w", datei)
    assert datei.read_bytes() == b"A=1\nN=w\n"


def test_gleichrangig_neue_zeile_vor_fremder(datei):
    datei.write_bytes(b"GOOGLE_API_KEY=fremd\nGEMINI_API_KEY=alt\n")
    env_datei.setzen("GEMINI_API_KEY", "neu", datei, gleichrangig=("GOOGLE_API_KEY",))
    assert datei.read_bytes() == b"GEMINI_API_KEY=neu\nGOOGLE_API_KEY=fremd\n"


def test_entfernen(datei):
    datei.write_bytes(b"A=1\nGENUT_API_X_KEY=geheim\r\nB=2")
    assert env_datei.entfernen("GENUT_API_X_KEY", datei) is True
    assert datei.read_bytes() == b"A=1\nB=2"
    vorher = datei.stat().st_mtime_ns
    assert env_datei.entfernen("GENUT_API_X_KEY", datei) is False   # nichts zu tun: Datei unberührt
    assert datei.stat().st_mtime_ns == vorher
    assert env_datei.entfernen("N", datei.parent / "gibt-es-nicht") is False


def test_entfernen_trifft_keinen_namen_mit_gleichem_anfang(datei):
    datei.write_bytes(b"GENUT_API_X_KEY=1\nGENUT_API_X_KEY_2=2\n")
    env_datei.entfernen("GENUT_API_X_KEY", datei)
    assert datei.read_bytes() == b"GENUT_API_X_KEY_2=2\n"


def test_lesen_umgebung_geht_vor(datei, monkeypatch):
    datei.write_text("N_KEY=aus-datei\n")
    assert env_datei.lesen("N_KEY", datei) == "aus-datei"
    monkeypatch.setenv("N_KEY", " aus-umgebung ")
    assert env_datei.lesen("N_KEY", datei) == "aus-umgebung"
    monkeypatch.delenv("N_KEY")
    assert env_datei.lesen("ANDERER_KEY", datei) is None
    assert env_datei.lesen("N_KEY", datei.parent / "fehlt") is None


def test_laenge_300_ok_301_abgelehnt(datei):
    env_datei.setzen("N", "x" * 300, datei)
    assert env_datei.lesen("N", datei) == "x" * 300
    with pytest.raises(ValueError):
        env_datei.setzen("N", "x" * 301, datei)


@pytest.mark.parametrize("wert", ["", "a b", "a\nX=1", "a#b", "a'b", 'a"b', "ä"])
def test_unbrauchbare_form_abgelehnt_ohne_den_wert_zu_nennen(datei, wert):
    with pytest.raises(ValueError) as e:
        env_datei.setzen("N", wert, datei)
    if len(wert) > 2:
        assert wert not in str(e.value)
    assert not datei.exists()
