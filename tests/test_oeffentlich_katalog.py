"""Katalog und Fächerwahl gehören zur App: Spiegel und Zip enthalten sie (Feature 014, T027); kein Push."""
import sys
import zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL / "werkzeuge"))
import oeffentlich  # noqa: E402

DATEIEN = ["genut/daten/faecher.toml", "genut/faecherwahl.py", "genut/faecher.py", "ui/faecher.js",
           "genut/prompts/profile/wirtschaft.md", "genut/prompts/beispiele/wirtschaft.json"]
INTERN = ["specs/014-alle-faecher/tasks.md", "specs/014-alle-faecher/lehrplan-abgleich.md", "DECISIONS.md",
          "DECISIONS-ARCHIV.md", "TODO.md", "TODO-ARCHIV.md"]


def test_spiegel_enthaelt_katalog_und_dialog_aber_nichts_internes():
    dateien = set(oeffentlich.oeffentliche_dateien())
    assert set(DATEIEN) <= dateien
    assert not dateien & set(INTERN) and not any(f.startswith("specs/") for f in dateien)


def test_zip_enthaelt_katalog_und_dialog(tmp_path, monkeypatch):
    monkeypatch.setattr(oeffentlich, "VERSIONEN", ("genut",))
    [z] = oeffentlich.zips(WURZEL, tmp_path, "0.0.0")
    with zipfile.ZipFile(z) as zf:
        namen = set(zf.namelist())
    assert {f"genut-v0.0.0/{f}" for f in DATEIEN} <= namen
    assert not any("/specs/" in n for n in namen)
