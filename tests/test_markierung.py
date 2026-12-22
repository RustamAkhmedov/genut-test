"""Markierungen im Transkript: Zählen, Entfernen, Zustand je Foto (Feature 012, T002)."""
import json
from pathlib import Path

import pytest

from genut.markierung import anzahl, ohne_kennzeichen, ohne_kennzeichen_zeile, zustand

FAELLE = json.loads((Path(__file__).parent / "fixtures" / "markierungen.json").read_text(encoding="utf-8"))
IDS = [f["name"] for f in FAELLE]


@pytest.mark.parametrize("fall", FAELLE, ids=IDS)
def test_anzahl(fall):
    assert anzahl(fall["md"]) == fall["anzahl"]


@pytest.mark.parametrize("fall", FAELLE, ids=IDS)
def test_ohne_kennzeichen(fall):
    assert ohne_kennzeichen(fall["md"]) == fall["ohne"]


@pytest.mark.parametrize("fall", FAELLE, ids=IDS)
def test_ohne_kennzeichen_ist_idempotent(fall):
    einmal = ohne_kennzeichen(fall["md"])
    assert ohne_kennzeichen(einmal) == einmal
    assert anzahl(einmal) == 0


def test_falltabelle_deckt_die_pflichtfaelle_ab():
    # Schutz davor, dass beim Aufräumen der Tabelle ein Fall der Spezifikation verloren geht
    assert len(FAELLE) >= 20
    assert len(set(IDS)) == len(IDS)


def test_zeile_ohne_kennzeichen():
    assert ohne_kennzeichen_zeile("<mark>Redox</mark>") == "Redox"
    assert ohne_kennzeichen_zeile("Redox") == "Redox"
    assert ohne_kennzeichen_zeile(" <MARK>Säuren</MARK> und Basen ") == "Säuren und Basen"
    assert ohne_kennzeichen_zeile("Das Tag `<mark>` erklärt") == "Das Tag `<mark>` erklärt"


MD_FOTO = "## Redox\n<mark>Wichtig</mark>\n\n## Säuren\nText"


def test_zustand_dokument_ist_immer_ganz():
    assert zustand("dokument", True, MD_FOTO, []) == "ganz"


def test_zustand_ohne_kennzeichen_ist_ganz_auch_bei_schalter_an():
    assert zustand("foto", True, "## Redox\nText", []) == "ganz"


def test_zustand_schalter_aus_ist_ganz():
    assert zustand("foto", False, MD_FOTO, []) == "ganz"


def test_zustand_nur_markiert():
    assert zustand("foto", True, MD_FOTO, []) == "nur_markiert"
    assert zustand("foto", True, MD_FOTO, ["Säuren"]) == "nur_markiert"


def test_zustand_nichts_wenn_die_markierung_abgewaehlt_ist():
    assert zustand("foto", True, MD_FOTO, ["Redox"]) == "nichts"


def test_zustand_abwahl_greift_auch_bei_markierter_ueberschrift():
    md = "## <mark>Redox</mark>\nText\n## Säuren\nMehr"
    assert zustand("foto", True, md, ["Redox"]) == "nichts"
    assert zustand("foto", True, md, ["Säuren"]) == "nur_markiert"


def test_testblatt_wird_erzeugt(tmp_path):
    """Das Testblatt für die Handprobe mit echter KI (quickstart): Größe stimmt, gelbe Markierung ist da."""
    from PIL import Image

    from tests.fixtures.markiert_erzeugen import erzeugen
    ziel = erzeugen(tmp_path / "b.png")
    assert ziel.exists()
    with Image.open(ziel) as bild:
        assert bild.size == (1240, 1754)
        rgb = bild.convert("RGB")
        farben = rgb.getcolors(maxcolors=bild.width * bild.height)    # [(Anzahl, (r, g, b))]
        gelb = sum(n for n, p in farben if p[0] > 240 and p[1] > 225 and p[2] < 100)
        rot = sum(n for n, p in farben if p[0] > 180 and p[1] < 60 and p[2] < 60)
    assert gelb > 1000 and rot > 500
