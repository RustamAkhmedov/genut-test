"""Manifest `.werkzeuge/installation.tsv` (011 T002, data-model „Manifest“)."""
from __future__ import annotations

import pytest

from genut import config, installation

KOPF = "# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern."


@pytest.fixture
def manifest(tmp_path, monkeypatch):
    datei = tmp_path / ".werkzeuge" / "installation.tsv"
    monkeypatch.setattr(installation, "pfad", lambda: datei)
    return datei


def test_pfad_liegt_in_werkzeuge():
    assert installation.pfad() == config.WURZEL / ".werkzeuge" / "installation.tsv"


def test_lesen_ohne_datei_ist_leer(manifest):
    m = installation.lesen()
    assert m.eintraege == [] and not m.format_unbekannt and not m.vorhanden


def test_neu_anlegen(manifest):
    assert installation.eintragen("fremd", "nie", "claude", "/home/lea/.local/bin/claude")
    roh = manifest.read_bytes()
    assert not roh.startswith(b"\xef\xbb\xbf") and b"\r" not in roh
    zeilen = roh.decode("utf-8").splitlines()
    assert zeilen[0] == KOPF
    assert zeilen[1] == "format\t1"
    assert zeilen[2] == f"version\t{installation.genut_version()}"
    assert zeilen[3].startswith("geaendert\t20")
    assert zeilen[4] == "eintrag\tfremd\tnie\tclaude\t/home/lea/.local/bin/claude"
    m = installation.lesen()
    assert m.vorhanden and m.format == 1 and m.version == installation.genut_version()
    assert m.eintraege == [("fremd", "nie", "claude", "/home/lea/.local/bin/claude")]
    assert not (manifest.parent / "installation.tsv.neu").exists()


def test_ergaenzen_ohne_duplikat_und_kopf_ersetzt(manifest):
    manifest.parent.mkdir(parents=True)
    manifest.write_text(f"{KOPF}\nformat\t1\nversion\t0.1.0\ngeaendert\t2020-01-01T00:00:00\n"
                        "eintrag\tordner\tgenut\t.\neintrag\tstartbefehl\tgenut\tstart.sh\n", encoding="utf-8")
    installation.eintragen("startbefehl", "genut", "start.sh")        # gleiche Zeile: nicht doppelt
    installation.eintragen("fremd", "nie", "uv", "/home/lea/.local/bin/uv")
    installation.eintragen("fremd", "nie", "uv", "/home/lea/.local/bin/uv")
    text = manifest.read_text(encoding="utf-8")
    assert text.count("start.sh") == 1 and text.count("\tuv\t") == 1
    assert text.count("format\t") == 1 and text.count("version\t") == 1 and text.count("geaendert\t") == 1
    assert "0.1.0" not in text and "2020-01-01" not in text
    m = installation.lesen()
    assert m.eintraege == [("ordner", "genut", "."), ("startbefehl", "genut", "start.sh"),
                           ("fremd", "nie", "uv", "/home/lea/.local/bin/uv")]


def test_kaputte_zeilen_beim_lesen_uebersprungen(manifest):
    manifest.parent.mkdir(parents=True)
    manifest.write_text(f"{KOPF}\nformat\t1\n\nunsinn ohne tab\neintrag\tnur\neintrag\tfremd\tnie\tgit\twinget:Git.Git\r\n"
                        "# kommentar\neintrag\tordner\tgenut\t.\n", encoding="utf-8")
    assert installation.lesen().eintraege == [("fremd", "nie", "git", "winget:Git.Git"), ("ordner", "genut", ".")]


def test_format_2_unbekannt(manifest):
    manifest.parent.mkdir(parents=True)
    alt = f"{KOPF}\nformat\t2\neintrag\tordner\tgenut\t.\n"
    manifest.write_text(alt, encoding="utf-8")
    m = installation.lesen()
    assert m.format_unbekannt and m.eintraege == [] and m.format == 2
    # ein neueres Format wird nicht überschrieben
    assert installation.eintragen("fremd", "nie", "claude", "/x") is False
    assert manifest.read_text(encoding="utf-8") == alt


@pytest.mark.parametrize("schlecht", ["a\tb", "a\nb", "a\rb"])
def test_tab_oder_zeilenumbruch_schreibt_nichts(manifest, schlecht):
    with pytest.raises(ValueError):
        installation.eintragen("fremd", "nie", "claude", schlecht)
    assert not manifest.exists()


def test_unbekannte_zeilen_bleiben_beim_schreiben(manifest):
    """„andere Zeilen bleiben“: auch Zeilen, die dieses genut nicht kennt (z. B. von 013/015)."""
    manifest.parent.mkdir(parents=True)
    manifest.write_text(f"{KOPF}\nformat\t1\neintrag\tstartmenue\tgenut\t/x/genut.desktop\nzukunft\twert\n",
                        encoding="utf-8")
    installation.eintragen("ordner", "genut", ".")
    text = manifest.read_text(encoding="utf-8")
    assert "eintrag\tstartmenue\tgenut\t/x/genut.desktop\n" in text and "zukunft\twert\n" in text
    assert text.endswith("eintrag\tordner\tgenut\t.\n")
