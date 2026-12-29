"""Handyfotos als HEIC (020 T002): pi-heif liest sie, pillow-heif (mit GPL-Teil) liefern wir nicht mit."""
import tomllib
from pathlib import Path

from PIL import Image

from genut import bilder

WURZEL = Path(__file__).resolve().parents[1]


def test_heic_wird_gelesen(tmp_path):
    ziel = tmp_path / "foto.jpg"
    bilder.vorbereiten(WURZEL / "tests" / "fixtures" / "zweifarbig.heic", ziel)
    with Image.open(ziel) as im:
        assert im.size == (64, 48)
        links, rechts = im.getpixel((8, 24)), im.getpixel((56, 24))
    assert links[0] > 150 > links[2] and rechts[2] > 150 > rechts[0]


def test_pillow_heif_nur_wo_pi_heif_fehlt():
    """Für Python 3.15 gibt es kein fertiges pi-heif. Dort lädt es sich der Nutzer selbst, die Komplett-Fassung hat Python 3.12."""
    pakete = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    heif = sorted(p for p in pakete if "heif" in p)
    assert heif == ['pi-heif>=0.16; python_version < "3.15"', 'pillow-heif>=0.16; python_version >= "3.15"']
