"""Projekt.sicherung(): alles oder nichts bei einer Ausnahme."""
import pytest

from genut.schema import FotoEintrag


def _stand(p):
    return {
        "inhalt": p.inhalt_pfad.read_bytes() if p.inhalt_pfad.exists() else None,
        "seite": p.ausgabe.read_bytes() if p.ausgabe.exists() else None,
        "verlauf": sorted(f.name for f in (p.ordner / "verlauf").iterdir()),
        "fotos": [(f.datei, f.status) for f in p.meta().fotos],
        "build": p.meta().letzter_build,
    }


def _mit_foto(p):
    m = p.meta()
    m.fotos = [FotoEintrag(datei="001.jpg", original="001.jpg", status="kontrolliert")]
    m.letzter_build = "2026-01-01"
    p.meta_speichern(m)
    p.ausgabe.parent.mkdir(exist_ok=True)
    p.ausgabe.write_bytes(b"<html>alt</html>")


def _veraendern(p):
    doc = p.inhalt()
    doc.projekt.titel = "Neu"
    p.inhalt_speichern(doc)
    m = p.meta()
    m.fotos[0].status = "verarbeitet"
    m.letzter_build = "2026-02-02"
    p.meta_speichern(m)
    p.ausgabe.write_bytes(b"<html>neu</html>")


def test_ausnahme_stellt_alles_her(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    _mit_foto(p)
    vorher = _stand(p)
    with pytest.raises(RuntimeError):
        with p.sicherung():
            _veraendern(p)
            assert _stand(p) != vorher
            raise RuntimeError("kaputt")
    assert _stand(p) == vorher


def test_umbenennen_bleibt_erhalten(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    _mit_foto(p)
    with pytest.raises(RuntimeError):
        with p.sicherung():
            _veraendern(p)
            m = p.meta()
            m.name = "Anderer Name"
            p.meta_speichern(m)
            raise RuntimeError("x")
    m = p.meta()
    assert m.name == "Anderer Name"
    assert m.fotos[0].status == "kontrolliert"
    assert m.letzter_build == "2026-01-01"


def test_fehlende_dateien_sind_danach_wieder_weg(projekte):
    from genut.projekt import Projekt

    p = Projekt.anlegen("Leer")
    assert not p.inhalt_pfad.exists() and not p.ausgabe.exists()
    with pytest.raises(KeyboardInterrupt):
        with p.sicherung():
            p.inhalt_speichern(p.inhalt())
            p.ausgabe.write_text("x", encoding="utf-8")
            raise KeyboardInterrupt
    assert not p.inhalt_pfad.exists()
    assert not p.ausgabe.exists()


def test_erfolg_aendert_nichts(projekt_mit_inhalt):
    p = projekt_mit_inhalt
    _mit_foto(p)
    with p.sicherung():
        _veraendern(p)
    nachher = _stand(p)
    assert nachher["seite"] == b"<html>neu</html>"
    assert nachher["fotos"] == [("001.jpg", "verarbeitet")]
    assert nachher["build"] == "2026-02-02"
    assert len(nachher["verlauf"]) == 1
