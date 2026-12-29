"""Mitgebrachte Laufzeit des Komplett-Installers (020 T003, installer/laufzeit.py), ohne Netz."""
import re
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "installer"))
import laufzeit  # noqa: E402

from genut import pakete_stand  # noqa: E402


def test_alles_mit_pruefsumme_und_passender_version():
    k = laufzeit.konfig()
    for system in laufzeit.SYSTEME:
        s = k[system]
        assert k["python"] in s["python_url"] and k["node"] in s["node_url"]
        assert re.fullmatch("[0-9a-f]{64}", s["python_sha256"]) and re.fullmatch("[0-9a-f]{64}", s["node_sha256"])
        assert s["python_url"].startswith("https://") and s["node_url"].startswith("https://nodejs.org/")


def test_pakete_txt_deckt_pyproject():
    text = laufzeit.PAKETE.read_text(encoding="utf-8")
    fest = {n.lower() for n in re.findall(r"^([\w.-]+)==", text, re.M)}
    for angabe in laufzeit.python_pakete():
        assert re.match(r"[\w.-]+", angabe).group().lower() in fest, "python installer/laufzeit.py --pakete-neu"
    assert text.count("--hash=sha256:") > len(fest)
    assert re.search(r"^pillow-heif==\S+ ; python_full_version >= '3\.15'", text, re.M), "nie im Paket, das hat Python 3.12"


def _paket(ordner: Path, name: str, kopf: str) -> None:
    (ordner / f"{name}-1.dist-info").mkdir(parents=True)
    (ordner / f"{name}-1.dist-info" / "METADATA").write_text(f"Name: {name}\nVersion: 1\n{kopf}\n", encoding="utf-8")


@pytest.mark.parametrize("kopf, gut", [("License-Expression: MIT", True), ("License: LGPL-3.0", True), ("License: GPL-3.0-only", False), ("License: AGPL-3.0", False),
                                       ("Classifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)", False),
                                       ("Classifier: License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)", True)])
def test_gpl_stoppt_den_bau(tmp_path, kopf, gut):
    _paket(tmp_path, "teil", kopf)
    assert (laufzeit.lizenzen(tmp_path)[1] == []) == gut


@pytest.mark.parametrize("datei, gut", [("libx265-abc.so.215", False), ("libde265.so", True), ("x264-164.dll", False), ("libheif.dll", True)])
def test_gpl_bibliothek_ohne_angabe(tmp_path, datei, gut):
    (tmp_path / datei).touch()
    assert (laufzeit.lizenzen(tmp_path)[1] == []) == gut


def test_kuerzen_laesst_python_dateien_stehen(tmp_path):
    pakete = tmp_path / "lib/site-packages"
    # Bibliotheken laden auch scheinbar Unnötiges: anyio._core._testing, numpy.f2py (über `from numpy import *` in SymPy)
    bleibt = ["anyio/_core/_testing.py", "_curses.py", "numpy/testing/x.py", "numpy/f2py/x.py", "rdkit/Chem/a.py"]
    weg = ["_dbm.cpython-312-x86_64-linux-gnu.so", "_testcapi.pyd", "PIL/_avif.cp312-win_amd64.pyd", "numpy/tests/t.py", "x/a.pyi", "rdkit/Contrib/a.py"]
    for n in bleibt + weg:
        (pakete / n).parent.mkdir(parents=True, exist_ok=True)
        (pakete / n).touch()
    laufzeit.kuerzen(tmp_path, pakete)
    assert sorted(p.relative_to(pakete).as_posix() for p in pakete.rglob("*") if p.is_file()) == sorted(bleibt)


def test_stand_versteht_das_setup(tmp_path, monkeypatch):
    (tmp_path / ".werkzeuge/mitgebracht").mkdir(parents=True)
    (tmp_path / pakete_stand.STAND).write_text(laufzeit.stand("macos", "arm64"), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_bytes((WURZEL / "pyproject.toml").read_bytes())
    monkeypatch.setattr(pakete_stand, "rechner", lambda: ("macos", "arm64"))
    monkeypatch.setattr(pakete_stand, "PROBE", ())
    assert pakete_stand.mitgebracht(tmp_path) == ""


def test_packen_haengt_die_laufzeit_an(tmp_path):
    programm, teile = tmp_path / "p.zip", tmp_path / "laufzeit"
    with zipfile.ZipFile(programm, "w") as z:
        z.writestr("genut-v1/setup.sh", "x")
    (teile / "node/bin").mkdir(parents=True)
    (teile / "node/bin/node").write_text("n")
    (teile / "node/bin/node").chmod(0o755)
    for aus in ("a.zip", "b.zip"):
        laufzeit.packen(programm, teile, tmp_path / aus)
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()
    with zipfile.ZipFile(tmp_path / "a.zip") as z:
        assert z.namelist() == ["genut-v1/setup.sh", "genut-v1/.werkzeuge/mitgebracht/node/bin/node"]
        assert z.infolist()[1].external_attr >> 16 & 0o111
    (teile / "Node").mkdir()
    (teile / "Node/x").touch()
    (teile / "node/X").touch()
    with pytest.raises(laufzeit.Baufehler):
        laufzeit.packen(programm, teile, tmp_path / "c.zip")


def test_genut_eintrag_laesst_sich_ersetzen(tmp_path):
    laufzeit.genut_eintragen(tmp_path, "1.2.3", "../../../..")
    record = (tmp_path / "genut-1.2.3.dist-info/RECORD").read_text(encoding="utf-8")
    assert all((tmp_path / z.split(",")[0]).exists() for z in record.splitlines()) and "genut.pth,," in record


def test_programm_aus_anderem_stand(tmp_path):
    projekt = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    with zipfile.ZipFile(tmp_path / "p.zip", "w") as z:
        z.writestr("genut-v1/pyproject.toml", f'[project]\nversion = "{projekt["version"]}"\ndependencies = ["anders"]\n')
    with pytest.raises(laufzeit.Baufehler):
        laufzeit.main(["linux", "--programm", str(tmp_path / "p.zip"), "--aus", str(tmp_path / "x.zip")])
