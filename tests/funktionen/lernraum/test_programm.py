"""Tunnel-Programm laden: feste Version, Prüfsumme, atomar, abbrechbar (specs/016-lernraum/research.md R7)."""
import hashlib
import io
import os
import re
import tarfile
import threading

import httpx
import pytest

from genut.funktionen.lernraum import programm
from genut.funktionen.lernraum.programm import Abgebrochen, ProgrammFehler

INHALT = b"\x7fELF" + os.urandom(300_000)


def _tgz(eintraege) -> bytes:
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:gz") as t:
        for name, daten, typ in eintraege:
            info = tarfile.TarInfo(name)
            info.type, info.size = typ, len(daten)
            if typ == tarfile.SYMTYPE:
                info.linkname, info.size = "/etc/passwd", 0
            t.addfile(info, io.BytesIO(daten))
    return puffer.getvalue()


@pytest.fixture
def quelle(tmp_path, monkeypatch):
    """Lokale Quelle statt GitHub; `quelle(daten, name)` legt fest, was geladen wird und welche Summe gilt."""
    monkeypatch.setattr(programm, "ordner", lambda: tmp_path / "lernraum")
    anfragen = []

    def setzen(daten=INHALT, name="cloudflared-linux-amd64", summe=None, status=200):
        def antwort(request):
            anfragen.append(str(request.url))
            return httpx.Response(status, content=daten)

        monkeypatch.setattr(programm, "_datei", lambda: programm.Datei(name, summe or hashlib.sha256(daten).hexdigest(),
                                                                       "https://example.test/" + name))
        monkeypatch.setattr(programm, "_transport", lambda: httpx.MockTransport(antwort))
        return anfragen

    return setzen


def _reste(tmp_path):
    return sorted(p.name for p in (tmp_path / "lernraum").iterdir())


def test_laden_und_wiederfinden(quelle, tmp_path):
    anfragen = quelle()
    assert programm.vorhanden() is None
    anteile = []
    pfad = programm.laden(lambda a: anteile.append(a))
    assert pfad.read_bytes() == INHALT and os.access(pfad, os.X_OK)
    assert anteile[-1] == 1.0 and anteile == sorted(anteile)
    assert programm.vorhanden() == pfad and _reste(tmp_path) == [pfad.name]
    assert programm.laden() == pfad and len(anfragen) == 1   # nicht noch einmal geladen


def test_falsche_summe_bleibt_nicht_liegen(quelle, tmp_path):
    quelle(summe="0" * 64)
    with pytest.raises(ProgrammFehler) as e:
        programm.laden()
    assert e.value.art == "pruefsumme" and _reste(tmp_path) == [] and programm.vorhanden() is None


def test_veraenderte_datei_wird_nicht_ausgefuehrt(quelle):
    quelle()
    pfad = programm.laden()
    pfad.write_bytes(INHALT + b"x")
    assert programm.vorhanden() is None


@pytest.mark.parametrize("status", [404, 500])
def test_quelle_antwortet_mit_fehler(quelle, tmp_path, status):
    quelle(status=status)
    with pytest.raises(ProgrammFehler) as e:
        programm.laden()
    assert e.value.art == "netz" and _reste(tmp_path) == []


def test_ohne_netz(quelle, monkeypatch):
    quelle()

    def kaputt(_):
        raise httpx.ConnectError("kein Netz")

    monkeypatch.setattr(programm, "_transport", lambda: httpx.MockTransport(kaputt))
    with pytest.raises(ProgrammFehler) as e:
        programm.laden()
    assert e.value.art == "netz"


def test_zu_gross(quelle, tmp_path, monkeypatch):
    quelle()
    monkeypatch.setattr(programm, "MAX_BYTES", 1000)
    with pytest.raises(ProgrammFehler):
        programm.laden()
    assert _reste(tmp_path) == []


def test_abbrechen(quelle, tmp_path):
    quelle()
    ab = threading.Event()
    ab.set()
    with pytest.raises(Abgebrochen):
        programm.laden(abbruch=ab)
    assert _reste(tmp_path) == []


def test_virenschutz_nimmt_die_datei_weg(quelle, monkeypatch):
    quelle()
    monkeypatch.setattr(programm, "vorhanden", lambda: None)
    with pytest.raises(ProgrammFehler) as e:
        programm.laden()
    assert e.value.art == "gesperrt"


def test_archiv_unter_macos(quelle, tmp_path):
    quelle(_tgz([("cloudflared", INHALT, tarfile.REGTYPE)]), "cloudflared-darwin-arm64.tgz")
    pfad = programm.laden()
    assert pfad.name == "cloudflared" and pfad.read_bytes() == INHALT and os.access(pfad, os.X_OK)
    pfad.write_bytes(b"manipuliert")   # das Archiv daneben ist die geprüfte Quelle
    assert programm.vorhanden() == pfad and pfad.read_bytes() == INHALT


@pytest.mark.parametrize("eintraege", [
    [("../cloudflared", INHALT, tarfile.REGTYPE)], [("cloudflared", b"", tarfile.SYMTYPE)], [("anderes", b"x", tarfile.REGTYPE)]])
def test_archiv_nur_mit_der_einen_datei(quelle, tmp_path, eintraege):
    quelle(_tgz(eintraege), "cloudflared-darwin-arm64.tgz")
    with pytest.raises(ProgrammFehler):
        programm.laden()
    assert not (tmp_path / "cloudflared").exists() and not (tmp_path / "lernraum" / "cloudflared").exists()


@pytest.mark.parametrize("system, maschine, name", [
    ("Windows", "AMD64", "cloudflared-windows-amd64.exe"), ("Windows", "ARM64", "cloudflared-windows-amd64.exe"),
    ("Linux", "x86_64", "cloudflared-linux-amd64"), ("Linux", "aarch64", "cloudflared-linux-arm64"),
    ("Darwin", "arm64", "cloudflared-darwin-arm64.tgz"), ("Darwin", "x86_64", "cloudflared-darwin-amd64.tgz")])
def test_datei_je_system(monkeypatch, system, maschine, name):
    monkeypatch.setattr(programm.platform, "system", lambda: system)
    monkeypatch.setattr(programm.platform, "machine", lambda: maschine)
    d = programm._datei()
    assert d.name == name and re.fullmatch(r"[0-9a-f]{64}", d.sha256)
    assert d.url.startswith("https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/")


def test_unbekanntes_system(monkeypatch):
    monkeypatch.setattr(programm.platform, "machine", lambda: "riscv64")
    with pytest.raises(ProgrammFehler) as e:
        programm._datei()
    assert e.value.art == "system"
