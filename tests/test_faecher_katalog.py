"""Fächer-Katalog `genut/daten/faecher.toml` (Feature 014): Struktur, Prüfungen, die 13 Fächer von vorher unverändert."""
import copy
import tomllib

import pytest

from genut import faecher
from genut.config import PAKET

ROH = tomllib.loads(faecher.KATALOG.read_text(encoding="utf-8"))

# Aus dem Code vor 014 kopiert: (Name, Kurzname, Profil, Hinweis, eigene Blocktypen). Nie anpassen (SC-003).
ALT = {
    'mathe': ('Mathematik', 'AM', 'mathe_nw', '', []),
    'physik': ('Physik', 'Physik', 'mathe_nw', 'Physikaufgaben bekommen einen Check `einheit`, damit Zahl **und** Einheit geprüft werden.', []),
    'chemie': ('Chemie', 'Chemie', 'mathe_nw', 'Reaktionsgleichungen als Block `reaktion` (mhchem-Syntax), Ausgleichsaufgaben mit Check `reaktion`. Strukturformeln (Valenzstrich-, Skelettformel) immer als Block `struktur` mit SMILES – das Programm zeichnet sie; niemals Strukturformeln als ASCII-Zeichnung, Code-Block, Tabelle oder Mermaid-Diagramm. Halbstrukturformeln (Kurzschreibweise) im Text als `\\(\\ce{CH3-CH2-OH}\\)`, Doppel- und Dreifachbindung als `=` und `#`.', ['struktur']),
    'pos': ('Programmieren und Software Engineering', 'POS', 'programmieren', 'Hauptsprache Java. Code-Beispiele in Java, außer das Foto zeigt etwas anderes.', []),
    'wmc': ('Web- und Mobile Computing', 'WMC', 'programmieren', 'Sprachen: JavaScript/TypeScript, HTML, CSS.', []),
    'dsai': ('Data Science und Artificial Intelligence', 'DSAI', 'programmieren', 'Hauptsprache Python (numpy, pandas, scikit-learn, matplotlib).', []),
    'dbi': ('Datenbanken und Informationssysteme', 'DBI', 'datenbanken', '', []),
    'nscs': ('Netzwerksysteme und Cybersecurity', 'NSCS', 'netzwerk', '', []),
    'englisch': ('Englisch', 'E', 'sprachen', 'Beispiele, Vokabeln, Texte und Quizfragen auf **Englisch**; Erklärungen, Regeln und Tipps auf **Deutsch**.', []),
    'deutsch': ('Deutsch', 'D', 'sprachen', 'Grammatik und Rechtschreibung mit Lückentexten; Textsorten als Block `textsorte`, Literatur als Block `werk`.', []),
    'geographie': ('Geographie', 'GGP', 'wissen', '', []),
    'syp': ('Systemplanung und Projektentwicklung', 'SYP', 'wissen', 'Projektmanagement-Diagramme (Gantt, Projektstrukturplan, Netzplan, UML) als Block `diagramm`.', []),
    'sonstiges': ('Allgemein', '–', 'wissen', '', []),
}


def test_katalog_ist_fehlerfrei():
    assert faecher.katalog_fehler() == []


def test_alte_faecher_unveraendert():
    for key, (name, kurz, profil, hinweis, bloecke) in ALT.items():
        f = faecher.FAECHER[key]
        assert (f.name, f.kurz, f.profil, f.hinweis, sorted(f.bloecke)) == (name, kurz, profil, hinweis, bloecke), key


def test_katalog_struktur():
    k = faecher.laden()
    namen = [f.name.casefold() for f in k.faecher.values()]
    assert len(namen) == len(set(namen))
    assert list(k.bereiche)[-1] == k.faecher[faecher.ALLGEMEIN].bereich == "allgemein"
    assert [key for key, f in k.faecher.items() if f.bereich == "allgemein"] == [faecher.ALLGEMEIN]
    assert set(k.schulformen) == {"htl", "hak", "hlw", "hlt", "bafep", "ahs_unterstufe", "ahs_oberstufe", "mittelschule",
                                  "andere"}
    # Jede Kombination hat eine Vorauswahl, nur „Andere Schule“ nicht
    erwartet = set()
    for s in k.schulformen.values():
        erwartet |= {f"{s.key}/{r}" for r, _ in s.fachrichtungen} or {s.key}
    assert set(k.vorauswahl) == erwartet - {"andere"}
    assert all(v for v in k.vorauswahl.values())


def test_blocktypen_im_katalog_gibt_es():
    from genut.schema import Patch, _const

    defs = Patch.model_json_schema()["$defs"]
    typen = {_const(d, "typ") for n, d in defs.items() if n.endswith("Block")}
    for key, f in faecher.FAECHER.items():
        assert f.bloecke <= typen, key


NEU = ["elektrotechnik", "elektronik", "mechanik", "statik", "biologie", "werkstoffkunde", "informatik",
       "digitale_grundbildung", "rechnungswesen", "betriebswirtschaft", "volkswirtschaft", "recht", "marketing",
       "wirtschaftsgeografie", "geschichte", "philosophie", "psychologie", "paedagogik", "musik", "bildnerische_erziehung",
       "ernaehrung", "tourismus", "gesundheit", "latein", "franzoesisch", "spanisch", "italienisch", "russisch"]


def test_katalog_hat_mindestens_40_faecher_mit_den_neuen():
    assert len(faecher.FAECHER) >= 40 and len(NEU) == 28
    assert set(NEU) <= set(faecher.FAECHER) and not set(NEU) & set(ALT)
    assert list(faecher.FAECHER)[:13] == list(ALT)     # die alten stehen vorn, in der alten Reihenfolge
    assert faecher.profil_von("rechnungswesen") == "wirtschaft" and faecher.profil_von("latein") == "sprachen"


def test_faecher_aus_dem_lehrplan_abgleich_und_ihre_vorauswahlen():
    """T025: vier Fächer kamen nach dem Abgleich mit den Stundentafeln dazu; die Vorauswahlen folgen den Pflichtgegenständen."""
    k = faecher.laden()
    assert len(k.faecher) == 45
    for key in ("automatisierung", "computerarchitektur", "baukonstruktion", "didaktik"):
        assert key in k.faecher and k.faecher[key].hinweis, key
    v = k.vorauswahl
    assert "geschichte" in v["htl/informatik"] and "computerarchitektur" in v["htl/informatik"]
    assert "baukonstruktion" in v["htl/bau"] and "recht" not in v["htl/bau"]
    assert "werkstoffkunde" not in v["htl/elektronik"] and "automatisierung" in v["htl/elektronik"]
    assert "gesundheit" not in v["hlw"] and "gesundheit" not in v["bafep"] and "didaktik" in v["bafep"]
    assert "latein" in v["ahs_oberstufe/realgymnasium"]
    assert not {"betriebswirtschaft", "recht"} & set(v["ahs_oberstufe/wirtschaftskundlich"])


def test_jede_vorauswahl_hat_6_bis_18_gueltige_faecher():
    """SC-002: jede Schulform-Kombination bietet eine brauchbare Menge; Schlüssel gibt es, doppelt ist keiner."""
    k = faecher.laden()
    for kombi, keys in k.vorauswahl.items():
        assert 6 <= len(keys) <= 18, (kombi, len(keys))
        assert len(set(keys)) == len(keys) and all(x in k.faecher for x in keys), kombi
    assert "rechnungswesen" in k.vorauswahl["hak"] and "paedagogik" in k.vorauswahl["bafep"]
    assert "pos" in k.vorauswahl["htl/informatik"] and "statik" in k.vorauswahl["htl/bau"]


def test_jedes_neue_fach_gehoert_zu_einem_bekannten_profil_und_bereich():
    k = faecher.laden()
    for key in NEU:
        f = k.faecher[key]
        assert f.profil in faecher.PROFILE and f.bereich in k.bereiche and f.name and f.kurz, key


def test_liste_hat_die_alten_und_neuen_felder():
    mathe = faecher.liste()[0]
    assert mathe == {"key": "mathe", "name": "Mathematik", "kurz": "AM", "profil": "mathe_nw",
                     "profil_name": "Mathematik & Naturwissenschaften", "bereich": "naturtechnik",
                     "bereich_name": "Naturwissenschaft und Technik"}


def test_jedes_profil_hat_eine_beschreibung():
    assert all(p.beschreibung for p in faecher.PROFILE.values())


def test_katalog_wird_mitgeliefert():
    cfg = tomllib.loads((PAKET.parent / "pyproject.toml").read_text(encoding="utf-8"))
    assert "daten/*.toml" in cfg["tool"]["setuptools"]["package-data"]["genut"]


# ---------------------------------------------------------------- Fehlerfälle

GUT = {"key": "neu", "name": "Neu", "kurz": "N", "profil": "wissen", "bereich": "sprachen"}


@pytest.mark.parametrize("aenderung, text", [
    ({"key": "mathe"}, "gibt es schon"), ({"key": "netzwerk"}, "gibt es schon"), ({"key": "Neu"}, "Schlüssel"),
    ({"key": "ü"}, "Schlüssel"), ({"key": 5}, "`key`"), ({"profil": "zaubern"}, "zaubern"), ({"bereich": "mond"}, "mond"),
    ({"name": " "}, "`name`"), ({"name": "x" * 61}, "`name`"), ({"kurz": "neunzeich"}, "`kurz`"),
    ({"bloecke": "struktur"}, "`bloecke`"), ({"hinweis": 1}, "`hinweis`"),
])
def test_ungueltiges_fach_wird_uebersprungen_und_genannt(aenderung, text):
    roh = copy.deepcopy(ROH)
    roh["fach"].append({**GUT, **aenderung})
    k = faecher.pruefen_katalog(roh)
    assert k.faecher == faecher.FAECHER          # der Rest bleibt
    [fehler] = k.fehler
    assert text in fehler and f"[[fach]] Nr. {len(roh['fach'])}" in fehler


@pytest.mark.parametrize("eintrag, text", [
    ({"schulform": "zauberschule", "faecher": ["mathe"]}, "zauberschule"),
    ({"schulform": "htl", "fachrichtung": "quidditch", "faecher": ["mathe"]}, "quidditch"),
    ({"schulform": "hak", "faecher": ["mathe"]}, "gibt es schon"),
    ({"schulform": "andere", "faecher": ["mathe", "alchemie"]}, "alchemie"),
    ({"schulform": "andere", "faecher": ["sonstiges"]}, "sonstiges"),
])
def test_ungueltige_vorauswahl(eintrag, text):
    roh = copy.deepcopy(ROH)
    roh["vorauswahl"].append(eintrag)
    k = faecher.pruefen_katalog(roh)
    [fehler] = k.fehler
    assert text in fehler
    assert all(x in k.faecher and x != "sonstiges" for v in k.vorauswahl.values() for x in v)


def test_kaputter_katalog_laesst_genut_starten(tmp_path):
    (tmp_path / "kaputt.toml").write_text("[[fach]\nkey=", encoding="utf-8")
    for pfad in (tmp_path / "kaputt.toml", tmp_path / "fehlt.toml"):
        k = faecher.laden(pfad)
        assert list(k.faecher) == ["sonstiges"] and "nicht lesbar" in k.fehler[0]
    ohne = faecher.pruefen_katalog({"fach": "quatsch", "schulform": [1]})
    assert list(ohne.faecher) == ["sonstiges"] and len(ohne.fehler) == 3


def test_neuer_eintrag_ohne_code(tmp_path):
    pfad = tmp_path / "faecher.toml"
    pfad.write_text(faecher.KATALOG.read_text(encoding="utf-8")
                    + '\n[[fach]]\nkey = "infoman"\nname = "Informationsmanagement"\nkurz = "IM"\nprofil = "wissen"\n'
                      'bereich = "informatik"\n', encoding="utf-8")
    k = faecher.laden(pfad)
    assert k.fehler == () and k.faecher["infoman"].name == "Informationsmanagement"


# ---------------------------------------------------------------- Jedes Katalogfach baut (SC-004, T021)

class _Fake:
    name, beispiele = "fake", True

    def __init__(self):
        self.prompts = []

    def text(self, prompt, bilder):
        self.prompts.append(prompt)
        return "# Heft"


@pytest.mark.parametrize("key", list(faecher.FAECHER))
def test_jedes_fach_baut_prompt(key, projekte):
    import json

    import jsonschema

    from genut.patch import patch_anwenden, patch_fehler
    from genut.pipeline import Pipeline, fotos_hinzufuegen
    from genut.projekt import Projekt
    from genut.pruefer import pruefe
    from genut.render.renderer import html_bauen
    from genut.schema import Dokument, Patch, ProjektKopf, ki_schema
    from tests.conftest import FIX

    f, pr = faecher.FAECHER[key], faecher.profil(key)
    p = Projekt.anlegen("Katalog", fach=key)
    fotos_hinzufuegen(p, [("heft.jpg", (FIX / "fotos" / "001.jpg").read_bytes())])
    m = _Fake()
    pl = Pipeline(p, modell=m)
    pl.transkribieren()
    assert pr.transkript in m.prompts[0]
    anreichern = pl._anreichern_prompt(p.inhalt(), "(Transkripte)", "")
    assert f.name in anreichern and "{{" not in anreichern.replace("{{bild_hinweis}}", "")   # der Bild-Hinweis kommt erst beim Senden
    assert (f.hinweis in anreichern) and (not f.hinweis or f.hinweis.strip() in anreichern)
    assert (PAKET / "prompts" / "profile" / f"{f.profil}.md").read_text(encoding="utf-8").strip() in anreichern
    assert "## Beispiel (nur fürs Format)" in anreichern

    assert faecher.erlaubte_bloecke(key) == faecher.GEMEINSAME_BLOECKE | pr.bloecke | f.bloecke
    schema = ki_schema(Patch, key)
    jsonschema.Draft202012Validator.check_schema(schema)

    beispiel = (PAKET / "prompts" / "beispiele" / f"{f.profil}.json").read_text(encoding="utf-8")
    jsonschema.validate(json.loads(beispiel), schema)
    doc = Dokument(projekt=ProjektKopf(titel="T", fach=key))
    patch = Patch.model_validate_json(beispiel)
    assert patch_fehler(doc, patch) == []
    ids = patch_anwenden(doc, patch)
    fehler = {i: r.meldungen for i, r in pruefe(doc, ids, None).items() if r.status == "fehler"}
    assert not fehler
    h = html_bauen(doc, None, "t")
    assert f'data-profil="{f.profil}"' in h


# ---------------------------------------------------------------- Pflege ohne Code (SC-006, T023)

def _katalog_mit(tmp_path, zusatz: str):
    pfad = tmp_path / "faecher.toml"
    pfad.write_text(faecher.KATALOG.read_text(encoding="utf-8") + zusatz, encoding="utf-8")
    return faecher.laden(pfad)


def test_neues_fach_wird_von_der_katalog_route_ausgeliefert(tmp_path, projekte, monkeypatch):
    from fastapi.testclient import TestClient

    from genut.server import app

    k = _katalog_mit(tmp_path, '\n[[fach]]\nkey = "infoman"\nname = "Informationsmanagement"\nkurz = "IM"\nprofil = "wissen"\n'
                               'bereich = "informatik"\nhinweis = "Nur ein Test."\n\n[[vorauswahl]]\nschulform = "andere"\n'
                               'faecher = ["infoman", "mathe"]\n')
    monkeypatch.setattr(faecher, "laden", lambda pfad=None: k)
    monkeypatch.setattr(faecher, "FAECHER", k.faecher)
    projekte.mkdir(parents=True)
    r = TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Genut": "1"}).get("/api/faecher/katalog").json()
    assert {"key": "infoman", "name": "Informationsmanagement", "kurz": "IM", "profil": "wissen",
            "profil_name": "Wissen", "bereich": "informatik", "bereich_name": "Informatik"} in r["faecher"]
    assert r["vorauswahl"]["andere"] == ["infoman", "mathe"] and r["fehler"] == []


@pytest.mark.parametrize("zusatz, nennt", [
    ('\n[[fach]]\nkey = "mathe"\nname = "Doppelt"\nkurz = "D"\nprofil = "wissen"\nbereich = "sprachen"\n', "„mathe“"),
    ('\n[[fach]]\nkey = "neu"\nname = "Neu"\nkurz = "N"\nprofil = "zauberei"\nbereich = "sprachen"\n', "zauberei"),
    ('\n[[fach]]\nkey = "neu"\nname = ""\nkurz = "N"\nprofil = "wissen"\nbereich = "sprachen"\n', "`name`"),
    ('\n[[vorauswahl]]\nschulform = "hogwarts"\nfaecher = ["mathe"]\n', "hogwarts"),
])
def test_ungueltiger_eintrag_wird_genannt_und_uebersprungen(tmp_path, zusatz, nennt):
    k = _katalog_mit(tmp_path, zusatz)
    [fehler] = k.fehler
    assert nennt in fehler and fehler.startswith("[[")           # Tabelle und Nummer des Eintrags stehen davor
    assert set(k.faecher) == set(faecher.FAECHER) and k.vorauswahl == faecher.laden().vorauswahl   # alles andere bleibt


def test_katalogdatei_erklaert_die_pflege():
    kopf = faecher.KATALOG.read_text(encoding="utf-8").split("# ----", 1)[0]
    for wort in ("Neues Fach", "key", "nie ändern", "pytest tests/test_faecher_katalog.py"):
        assert wort in kopf, wort
