"""Feature 014: An den 13 Fächern von vorher ändert sich nichts; der Fach-Schlüssel ist ein freier Text."""
import json

import pytest

from tests.fixtures import faecher_golden_erzeugen as golden

ERWARTET = json.loads((golden.ZIEL / "golden.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("fach", sorted(golden.FAECHER))
def test_golden(projekte, fach):
    """Prompts, KI-Schema und Lernseite (ohne Stil) sind Byte für Byte wie vor 014 (SC-003, FR-008)."""
    assert golden.werte(fach) == ERWARTET[fach]


def test_golden_stil_wird_nur_ergaenzt():
    """Der Stil steckt in jeder Lernseite: Regeln dürfen dazukommen, keine alte Zeile darf fehlen (US5-1)."""
    neu = golden.stil().splitlines()
    alt = (golden.ZIEL / "stil.css").read_text(encoding="utf-8").splitlines()
    rest = iter(neu)
    fehlt = [z for z in alt if z not in rest]   # `in` auf dem Iterator prüft auch die Reihenfolge
    assert not fehlt, fehlt[:3]


# ---------------------------------------------------------------- Freier Schlüssel (FR-006)

@pytest.mark.parametrize("fach", [*golden.FAECHER, "xyz", "eigen-ab12", "a", "x" * 64])
def test_schluessel_laden_und_speichern(projekte, fach):
    """Kein stilles Umschreiben: Auch ein unbekannter Schlüssel steht nach dem Speichern noch da (US5-2)."""
    from genut.projekt import Projekt

    p = Projekt.anlegen("Alt", fach="mathe")
    datei = p.ordner / "projekt.json"
    roh = json.loads(datei.read_text(encoding="utf-8"))
    datei.write_text(json.dumps({**roh, "fach": fach}), encoding="utf-8")
    p.meta_speichern(p.meta())
    p.inhalt_speichern(p.inhalt())
    erwartet = "nscs" if fach == "netzwerk" else fach
    assert json.loads(datei.read_text(encoding="utf-8"))["fach"] == erwartet
    assert json.loads(p.inhalt_pfad.read_text(encoding="utf-8"))["projekt"]["fach"] == erwartet


@pytest.mark.parametrize("fach", ["", "A B", "Mathe", "x" * 70, "ü", "a\n", "../x", 5, None])
def test_schluessel_mit_falscher_form(fach):
    from pydantic import ValidationError

    from genut.schema import ProjektKopf

    with pytest.raises(ValidationError):
        ProjektKopf(titel="x", fach=fach)


def test_unbekanntes_fach_verhaelt_sich_wie_allgemein(projekte):
    from genut import faecher
    from genut.pipeline import fach_werte
    from genut.schema import Patch, ki_schema

    assert faecher.fach("xyz") == faecher.fach("sonstiges")
    assert fach_werte("xyz") == fach_werte("sonstiges")
    assert ki_schema(Patch, "xyz") == ki_schema(Patch, "sonstiges")


def test_fach_steht_nicht_im_ki_schema():
    from genut.schema import Korrektur, Patch, ki_schema

    def felder(k):
        if isinstance(k, dict):
            yield from k.get("properties", {})
            for v in k.values():
                yield from felder(v)
        elif isinstance(k, list):
            for v in k:
                yield from felder(v)

    for modell in (Patch, Korrektur):
        assert "fach" not in set(felder(ki_schema(modell, "mathe")))
