"""Name und Kennung je Version (013 T002)."""
import logging

import pytest

from genut.funktionen.fenster import version


def _aktiv(tmp_path, text):
    (tmp_path / "versionen").mkdir()
    (tmp_path / "versionen" / "AKTIV").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("text, erwartet", [("genut\n", "genut"), ("  privat \nzweite Zeile\n", "privat")])
def test_bekannte_version(tmp_path, text, erwartet):
    assert version.aktive_version(_aktiv(tmp_path, text)) == erwartet


def test_fehlende_datei_ist_genut_ohne_warnung(tmp_path, caplog):
    assert version.aktive_version(tmp_path) == "genut" and not caplog.records


@pytest.mark.parametrize("text", ["schule\n", "", "quatsch"])
def test_unbekannte_version_ist_genut_mit_warnung(tmp_path, caplog, text):
    with caplog.at_level(logging.WARNING):
        assert version.aktive_version(_aktiv(tmp_path, text)) == "genut"
    assert "Unbekannte Version" in caplog.text


def test_namen():
    assert version.namen("genut") == {"anzeigename": "genUt", "app_id": "genut-genut", "symbol": "genut"}
    assert version.namen("privat") == {"anzeigename": "genUt privat", "app_id": "genut-privat",
                                       "symbol": "genut-privat"}
