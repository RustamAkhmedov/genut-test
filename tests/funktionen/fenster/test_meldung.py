"""Systemmeldungen ohne Konsole (013 T007, research R8)."""
import json
import logging
import os
import subprocess
import sys

import pytest

from genut.funktionen.fenster import meldung

BOESE = 'Titel"; touch x; echo "', "$(touch y) `touch z` 'a' \\ \"b\""


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    monkeypatch.delenv("GENUT_MELDUNG_DATEI", raising=False)


@pytest.fixture
def aufrufe(monkeypatch):
    liste = []
    monkeypatch.setattr(meldung, "_run", lambda befehl, **kw: liste.append((befehl, kw))
                        or subprocess.CompletedProcess(befehl, 0))
    return liste


def test_datei_statt_oberflaeche(tmp_path, monkeypatch, aufrufe, caplog):
    datei = tmp_path / "m.jsonl"
    monkeypatch.setenv("GENUT_MELDUNG_DATEI", str(datei))
    meldung.zeigen("genUt", "Erstens ä")
    meldung.zeigen("genUt", "Zweitens")
    zeilen = [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]
    assert zeilen == [{"titel": "genUt", "text": "Erstens ä"}, {"titel": "genUt", "text": "Zweitens"}]
    assert aufrufe == [] and "Erstens ä" in caplog.text


@pytest.mark.parametrize("vorhanden, programm", [
    (("notify-send", "zenity", "kdialog"), "notify-send"), (("zenity", "kdialog"), "zenity"), (("kdialog",), "kdialog"),
])
def test_linux_erstes_vorhandenes_programm(monkeypatch, aufrufe, vorhanden, programm):
    monkeypatch.setattr(meldung, "_system", "linux")
    monkeypatch.setattr(meldung.shutil, "which", lambda n: f"/bin/{n}" if n in vorhanden else None)
    meldung.zeigen(*BOESE)
    (befehl, kw), = aufrufe
    assert befehl[0] == f"/bin/{programm}" and not kw.get("shell")
    assert befehl.count(BOESE[1]) == 1 and any(BOESE[0] in a for a in befehl)


def test_linux_ohne_alles_nur_ins_log(monkeypatch, aufrufe, caplog):
    monkeypatch.setattr(meldung, "_system", "linux")
    monkeypatch.setattr(meldung.shutil, "which", lambda n: None)
    with caplog.at_level(logging.ERROR):
        meldung.zeigen("genUt", "Nur Log")
    assert aufrufe == [] and "Nur Log" in caplog.text


def test_macos_text_als_argument(monkeypatch, aufrufe):
    monkeypatch.setattr(meldung, "_system", "darwin")
    meldung.zeigen(*BOESE)
    (befehl, kw), = aufrufe
    assert befehl[0] == "osascript" and befehl[-2:] == list(BOESE) and not kw.get("shell")
    assert not any(BOESE[0] in a or BOESE[1] in a for a in befehl[:-2])


@pytest.mark.skipif(sys.platform == "win32", reason="Attrappe ist ein Shell-Skript")
def test_linux_kommt_unveraendert_an(tmp_path, monkeypatch):
    log = tmp_path / "log.json"
    prog = tmp_path / "bin" / "notify-send"
    prog.parent.mkdir()
    prog.write_text(f"#!{sys.executable}\nimport json, sys\njson.dump(sys.argv[1:], open({str(log)!r}, 'w'))\n",
                    encoding="utf-8")
    prog.chmod(0o755)
    monkeypatch.setattr(meldung, "_system", "linux")
    monkeypatch.setenv("PATH", f"{prog.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(tmp_path)
    meldung.zeigen(*BOESE)
    assert json.loads(log.read_text())[-2:] == list(BOESE)
    assert not any((tmp_path / n).exists() for n in "xyz")


def test_fehlschlag_der_anzeige_wirft_nie(monkeypatch):
    def kaputt(*a, **k):
        raise OSError("weg")

    monkeypatch.setattr(meldung, "_run", kaputt)
    monkeypatch.setattr(meldung, "_system", "darwin")
    meldung.zeigen("genUt", "Text")


def test_texte():
    assert "8765" in meldung.PORT_BELEGT.format(port=8765) and "config.toml" in meldung.PORT_BELEGT
    assert "/x/server.log" in meldung.STARTET_NICHT.format(log="/x/server.log")
