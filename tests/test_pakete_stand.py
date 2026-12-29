"""Überspringen von `pip install` bei einem Update und Prüfung des Mitgebrachten (genut/pakete_stand.py)."""
from __future__ import annotations

import sys
import hashlib

import pytest

from genut import pakete_stand as ps

PYPROJECT = '[project]\nname = "genut"\nversion = "{v}"\ndependencies = [{d}]\n'


@pytest.fixture
def fehlt():
    """Namen der Python-Pakete, die nicht installiert sind."""
    return set()


@pytest.fixture
def wurzel(tmp_path, monkeypatch, fehlt):
    (tmp_path / "pyproject.toml").write_text(PYPROJECT.format(v="0.4.6", d='"fastapi>=0.1", "python-pptx>=1"'), encoding="utf-8")
    (tmp_path / ".venv").mkdir()

    def version(name):
        if name in fehlt:
            raise ps.metadata.PackageNotFoundError(name)
        return "1"

    monkeypatch.setattr(ps.metadata, "version", version)
    return tmp_path


def test_erst_nach_dem_merken(wurzel):
    assert not ps.passt(wurzel)
    ps.merken(wurzel)
    assert ps.passt(wurzel)


def test_neue_versionsnummer_allein_installiert_nichts(wurzel):
    ps.merken(wurzel)
    (wurzel / "pyproject.toml").write_text(PYPROJECT.format(v="0.4.7", d='"python-pptx>=1", "fastapi>=0.1"'), encoding="utf-8")
    assert ps.passt(wurzel)


def test_neues_python_paket(wurzel):
    ps.merken(wurzel)
    (wurzel / "pyproject.toml").write_text(PYPROJECT.format(v="0.4.6", d='"fastapi>=0.1"'), encoding="utf-8")
    assert not ps.passt(wurzel)


@pytest.mark.parametrize("weg", ["genut", "python-pptx"])
def test_python_paket_fehlt(wurzel, fehlt, weg):
    ps.merken(wurzel)
    fehlt.add(weg)
    assert not ps.passt(wurzel)


def test_nur_was_fuer_dieses_python_gilt():
    v = "%d.%d" % sys.version_info[:2]
    assert ps.gebraucht(["a>=1", f'b>=2; python_version < "{v}"', f'c>=3; python_version >= "{v}"']) == ["a", "c"]


def test_verschobener_ordner(wurzel, tmp_path_factory):
    ps.merken(wurzel)
    neu = tmp_path_factory.mktemp("x") / "genut"
    wurzel.rename(neu)
    assert not ps.passt(neu)


@pytest.fixture
def mitgebracht(wurzel, monkeypatch):
    def stand(**anders):
        werte = {"system": "linux", "arch": "x64", "pakete": hashlib.sha256(b"fastapi>=0.1\0python-pptx>=1").hexdigest(), **anders}
        (wurzel / ps.STAND).parent.mkdir(parents=True, exist_ok=True)
        (wurzel / ps.STAND).write_text("".join(f"{k}={v}\n" for k, v in werte.items()), encoding="utf-8")

    monkeypatch.setattr(ps, "rechner", lambda: ("linux", "x64"))
    monkeypatch.setattr(ps, "PROBE", ("json",))
    stand()
    return stand


def test_mitgebracht_passt(wurzel, mitgebracht):
    assert ps.mitgebracht(wurzel) == ""


@pytest.mark.parametrize("anders", [{"system": "macos"}, {"arch": "arm64"}, {"pakete": "x"}])
def test_mitgebracht_fuer_etwas_anderes(wurzel, mitgebracht, anders):
    mitgebracht(**anders)
    assert ps.mitgebracht(wurzel)


def test_mitgebracht_laeuft_hier_nicht(wurzel, mitgebracht, monkeypatch):
    monkeypatch.setattr(ps, "PROBE", ("gibt_es_nicht",))
    assert "gibt_es_nicht" in ps.mitgebracht(wurzel)
    (wurzel / ps.STAND).unlink()
    assert ps.mitgebracht(wurzel)


def test_aufruf(wurzel, monkeypatch):
    monkeypatch.chdir(wurzel)
    assert ps.main(["pruefen"]) == 1 and ps.main(["merken"]) == 0 and ps.main(["pruefen"]) == 0
    assert ps.main([]) == 2 and ps.main(["pruefen", "node"]) == 2 and ps.main(["mitgebracht"]) == 1
