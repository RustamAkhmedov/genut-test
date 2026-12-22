import json

import pytest
from pydantic import ValidationError

from genut.schema import Dokument, Korrektur, Patch, ki_schema


def test_fixture_ist_gueltig(doc):
    assert len(doc.themen) == 2
    typen = {b.typ for t in doc.themen for b in t.bloecke}
    assert {"text", "definition", "regel", "formel", "graph", "tabelle", "bild", "hinweis"} <= typen


def test_ki_schema_ohne_serverfelder():
    s = json.dumps(ki_schema(Patch))
    for feld in ('"id"', '"pruefung"', '"gesperrt"', '"ausdruck_js"', '"thema_id": {"type"'):
        assert feld not in s.replace('"thema_id": {"description"', "")  # thema_id nur bei NeuerBlock
    assert '"discriminator"' not in s and '"oneOf"' not in s


def test_ki_schema_objekte_geschlossen():
    s = ki_schema(Korrektur)

    def pruefen(k):
        if isinstance(k, dict):
            if k.get("type") == "object" and "properties" in k:
                assert k.get("additionalProperties") is False
            for v in k.values():
                pruefen(v)
        elif isinstance(k, list):
            for v in k:
                pruefen(v)

    pruefen(s)


def test_unbekannter_blocktyp_abgelehnt(doc):
    roh = json.loads(doc.model_dump_json())
    roh["themen"][0]["bloecke"][0]["typ"] = "quatsch"
    with pytest.raises(ValidationError):
        Dokument.model_validate(roh)


def test_zusatzfelder_abgelehnt(doc):
    roh = json.loads(doc.model_dump_json())
    roh["themen"][0]["bloecke"][0]["html"] = "<script>"
    with pytest.raises(ValidationError):
        Dokument.model_validate(roh)


def test_fach_mit_falschem_typ_ist_validierungsfehler():
    import pytest
    from pydantic import ValidationError

    from genut.schema import ProjektKopf

    with pytest.raises(ValidationError):
        ProjektKopf(titel="x", fach=[])


# ---------------------------------------------------------------- Feature 010: Projekt-Einstellungen

def test_unbekanntes_farbschema_wird_standard():
    from genut.schema import Einstellungen
    assert Einstellungen(farbschema="wald").farbschema == "wald"
    assert Einstellungen(farbschema="fach").farbschema == "fach"
    assert Einstellungen(farbschema="gibt-es-nicht").farbschema == "standard"
    assert Einstellungen(farbschema='"><script>').farbschema == "standard"
    assert Einstellungen(farbschema=5).farbschema == "standard"
    assert Einstellungen().farbschema == "standard"


def test_karten_grenzen():
    import pytest
    from pydantic import ValidationError
    from genut.schema import Einstellungen
    assert Einstellungen(karten="auto").karten == "auto"
    assert Einstellungen(karten=1).karten == 1 and Einstellungen(karten=10).karten == 10
    assert Einstellungen(karten=0).karten == 0   # ältere Projekte und Tests nutzen 0 für „keine Mindestzahl“
    for falsch in (11, -1, 100):
        with pytest.raises(ValidationError):
            Einstellungen(karten=falsch)


def test_alte_projekt_json_ohne_farbschema_laedt():
    from genut.schema import Einstellungen
    alt = {"probeaufgaben_pro_thema": 2, "karten": 4, "max_korrekturrunden": 3, "erklaerstil": "knapp", "quiz_pro_thema": 5}
    assert Einstellungen.model_validate(alt).farbschema == "standard"


def test_ki_schema_ohne_einstellungen_und_farbschema():
    s = json.dumps(ki_schema(Patch)) + json.dumps(ki_schema(Korrektur))
    assert "farbschema" not in s and "Einstellungen" not in s


def test_foto_eintrag_ohne_nur_markiert_laedt_mit_false():
    """Alte projekt.json ohne das Feld (vor 012) bleibt gültig."""
    from genut.schema import FotoEintrag
    assert FotoEintrag.model_validate({"datei": "001.jpg", "original": "a.jpg"}).nur_markiert is False
    assert FotoEintrag.model_validate({"datei": "001.jpg", "original": "a.jpg", "nur_markiert": True}).nur_markiert is True
