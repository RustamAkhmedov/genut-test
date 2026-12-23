"""Überspringen von `pip install` und `npm ci` bei einem Update (genut/pakete_stand.py)."""
from __future__ import annotations

import json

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
    (tmp_path / "package.json").write_text('{"dependencies": {"mermaid": "1", "sql.js": "1"}}', encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    for n in ("mermaid", "sql.js"):
        (tmp_path / "node_modules" / n).mkdir(parents=True)
        (tmp_path / "node_modules" / n / "package.json").write_text("{}", encoding="utf-8")

    def version(name):
        if name in fehlt:
            raise ps.metadata.PackageNotFoundError(name)
        return "1"

    monkeypatch.setattr(ps.metadata, "version", version)
    return tmp_path


@pytest.mark.parametrize("art", ["python", "node"])
def test_erst_nach_dem_merken(wurzel, art):
    assert not ps.passt(art, wurzel)
    ps.merken(art, wurzel)
    assert ps.passt(art, wurzel)


def test_neue_versionsnummer_allein_installiert_nichts(wurzel):
    ps.merken("python", wurzel)
    (wurzel / "pyproject.toml").write_text(PYPROJECT.format(v="0.4.7", d='"python-pptx>=1", "fastapi>=0.1"'), encoding="utf-8")
    assert ps.passt("python", wurzel)


def test_neues_python_paket(wurzel):
    ps.merken("python", wurzel)
    (wurzel / "pyproject.toml").write_text(PYPROJECT.format(v="0.4.6", d='"fastapi>=0.1"'), encoding="utf-8")
    assert not ps.passt("python", wurzel)


@pytest.mark.parametrize("weg", ["genut", "python-pptx"])
def test_python_paket_fehlt(wurzel, fehlt, weg):
    ps.merken("python", wurzel)
    fehlt.add(weg)
    assert not ps.passt("python", wurzel)


def test_node_geaendert_oder_unvollstaendig(wurzel):
    ps.merken("node", wurzel)
    (wurzel / "package-lock.json").write_text(json.dumps({"neu": 1}), encoding="utf-8")
    assert not ps.passt("node", wurzel)
    ps.merken("node", wurzel)
    (wurzel / "node_modules" / "sql.js" / "package.json").unlink()
    assert not ps.passt("node", wurzel)


def test_verschobener_ordner(wurzel, tmp_path_factory):
    ps.merken("python", wurzel)
    neu = tmp_path_factory.mktemp("x") / "genut"
    wurzel.rename(neu)
    assert not ps.passt("python", neu)


def test_aufruf(wurzel, monkeypatch):
    monkeypatch.chdir(wurzel)
    assert ps.main(["pruefen", "node"]) == 1 and ps.main(["merken", "node"]) == 0 and ps.main(["pruefen", "node"]) == 0
    assert ps.main([]) == 2 and ps.main(["pruefen", "ruby"]) == 2
