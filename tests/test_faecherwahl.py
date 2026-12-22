"""Fächerwahl und eigene Fächer (Feature 014, `<projekte>/faecher.json`)."""
import json
import os

import pytest

from genut import faecher, faecherwahl as fw
from genut.projekt import Projekt


@pytest.fixture(autouse=True)
def _ordner(projekte):
    projekte.mkdir(parents=True)
    return projekte


def datei(projekte):
    return projekte / "faecher.json"


def roh(projekte) -> dict:
    return json.loads(datei(projekte).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- Standard, Speichern

def test_standard_ohne_datei(projekte):
    w = fw.laden()
    assert w == fw.Wahl() and not w.gesehen and fw.meldung() == ""
    assert fw.aktiv() == ["mathe", "physik", "chemie", "pos", "wmc", "dsai", "dbi", "nscs", "englisch", "deutsch",
                          "geographie", "syp", "sonstiges"]
    assert not datei(projekte).exists()          # Lesen schreibt nichts


def test_setzen_und_wieder_laden(projekte):
    fw.setzen("htl", "informatik", ["pos", "mathe", "pos", "sonstiges"])
    assert roh(projekte) == {"version": 1, "gesehen": True, "schulform": "htl", "fachrichtung": "informatik",
                             "aktiv": ["pos", "mathe"], "eigene": []}
    fw._stand["schluessel"] = None               # wie nach einem Neustart
    assert fw.laden() == fw.Wahl(True, "htl", "informatik", ("pos", "mathe"))
    assert fw.ist_aktiv("sonstiges") and fw.ist_aktiv("pos") and not fw.ist_aktiv("chemie")


def test_alle_faecher_abgewaehlt():
    fw.setzen(None, None, [])
    assert fw.aktiv() == ["sonstiges"]


@pytest.mark.parametrize("werte, text", [
    (("zauberschule", None, []), "zauberschule"), (("htl", "quidditch", []), "quidditch"),
    (("hak", "informatik", []), "informatik"), ((None, "informatik", []), "informatik"),
    (("hak", None, ["mathe", "alchemie"]), "alchemie"), ((None, None, ["eigen-zzzz"]), "eigen-zzzz"),
])
def test_setzen_mit_unbekannten_werten(projekte, werte, text):
    with pytest.raises(fw.WahlFehler, match=text):
        fw.setzen(*werte)
    assert not datei(projekte).exists()


def test_spaeter_und_zuruecksetzen():
    assert fw.spaeter() == fw.Wahl(gesehen=True)
    e = fw.eigenes_anlegen("Signale und Systeme")
    fw.setzen("hak", None, ["mathe", e.key])
    w = fw.zuruecksetzen()
    assert (w.gesehen, w.schulform, w.aktiv, w.eigene) == (True, None, fw.STANDARD, (e,))


def test_vorauswahl():
    assert "pos" in fw.vorauswahl("htl", "informatik") and "pos" not in fw.vorauswahl("htl", "bau")
    assert fw.vorauswahl("hak") and fw.vorauswahl("htl") == fw.vorauswahl("andere") == fw.vorauswahl(None) == []


# ---------------------------------------------------------------- Beschädigte Datei

@pytest.mark.parametrize("inhalt", [
    "{kaputt", "[]", '{"aktiv": "mathe"}', '{"aktiv": [1]}', '{"gesehen": 1}', '{"eigene": [{}]}', '{"eigene": 5}',
    '{"schulform": []}', '{"eigene": [{"key": "mathe", "name": "x", "kurz": "x", "profil": "wissen"}]}', "\udcff",
])
def test_kaputte_datei_nach_dem_start(projekte, inhalt):
    datei(projekte).write_bytes(inhalt.encode("utf-8", "surrogateescape"))
    vorher = datei(projekte).read_bytes()
    w = fw.laden()
    assert w.aktiv == fw.STANDARD and w.gesehen and "faecher.json" in fw.meldung()
    assert datei(projekte).read_bytes() == vorher and not (projekte / "faecher.json.kaputt").exists()
    fw.setzen("hak", None, ["mathe"])            # erst eine Änderung sichert und ersetzt sie
    assert (projekte / "faecher.json.kaputt").read_bytes() == vorher
    assert fw.meldung() == "" and fw.laden().aktiv == ("mathe",)


def test_kaputt_im_betrieb_behaelt_den_letzten_stand(projekte):
    e = fw.eigenes_anlegen("Statik 2")
    fw.setzen("hak", None, ["mathe", e.key])
    fw.laden()
    datei(projekte).write_text("{", encoding="utf-8")
    assert fw.laden().aktiv == ("mathe", e.key) and fw.laden().eigene == (e,) and fw.meldung()


def test_anderer_projektordner_erbt_nichts(tmp_path, monkeypatch):
    fw.setzen("hak", None, ["mathe"])
    monkeypatch.setenv("GENUT_PROJEKTE", str(tmp_path / "anders"))
    (tmp_path / "anders").mkdir()
    (tmp_path / "anders" / "faecher.json").write_text("{", encoding="utf-8")
    assert fw.laden().aktiv == fw.STANDARD


def test_faecher_die_es_nicht_mehr_gibt_fallen_weg(projekte):
    datei(projekte).write_text(json.dumps({
        "gesehen": True, "schulform": "weg", "fachrichtung": "weg", "aktiv": ["mathe", "gibtsnicht", "eigen-aaaa"],
        "eigene": [{"key": "eigen-aaaa", "name": "Neu", "kurz": "N", "profil": "profil_von_morgen"}]}), encoding="utf-8")
    w = fw.laden()
    assert w == fw.Wahl(True, None, None, ("mathe", "eigen-aaaa"), (fw.EigenesFach("eigen-aaaa", "Neu", "N", "wissen"),))
    assert fw.meldung() == ""


def test_schreibfehler_hinterlaesst_gueltige_datei(projekte, monkeypatch):
    fw.setzen("hak", None, ["mathe"])
    vorher = datei(projekte).read_bytes()

    def voll(*_a):
        raise OSError("Platte voll")

    monkeypatch.setattr(os, "replace", voll)
    with pytest.raises(OSError):
        fw.setzen("hak", None, ["physik"])
    assert datei(projekte).read_bytes() == vorher and fw.laden().aktiv == ("mathe",)


# ---------------------------------------------------------------- Eigene Fächer

def test_eigenes_fach_anlegen_und_nachschlagen():
    e = fw.eigenes_anlegen("  Signale   und Systeme ", "", "mathe_nw")
    assert e.name == "Signale und Systeme" and e.kurz == "SuS" and fw._EIGEN.fullmatch(e.key)
    assert fw.ist_aktiv(e.key)
    f = faecher.fach(e.key)
    assert (f.name, f.profil, f.hinweis, f.bloecke) == ("Signale und Systeme", "mathe_nw", "", frozenset())
    assert faecher.gibt_es(e.key) and faecher.bekannt(e.key) == e.key
    assert faecher.erlaubte_bloecke(e.key) == faecher.erlaubte_bloecke("mathe")
    assert faecher.als_dict(e.key, f)["bereich_name"] == "Eigene Fächer"


@pytest.mark.parametrize("name, kurz", [
    ("Buchhaltung", "Buch"), ("Signale und Systeme", "SuS"), ("Ton & Licht", "TL"), ("OE", "OE"),
    ("a b c d e f g h i j", "abcdefgh"), ("🎵 🎶", "🎵 🎶"),
])
def test_kurzname_abgeleitet(name, kurz):
    assert fw.eigenes_anlegen(name).kurz == kurz


@pytest.mark.parametrize("name, kurz, profil, text", [
    ("", "", "wissen", "Namen"), ("  \n ", "", "wissen", "Namen"), ("x" * 61, "", "wissen", "60"),
    ("Neu", "neunzeich", "wissen", "8"), ("Neu", "", "zaubern", "zaubern"),
    (" mathematik ", "", "wissen", "gibt es schon"), ("ALLGEMEIN", "", "wissen", "gibt es schon"),
    ("vorhanden", "", "wissen", "gibt es schon"),
])
def test_eigenes_fach_ungueltig(name, kurz, profil, text):
    fw.eigenes_anlegen("Vorhanden")
    with pytest.raises(fw.WahlFehler, match=text):
        fw.eigenes_anlegen(name, kurz, profil)
    assert len(fw.laden().eigene) == 1


def test_name_bleibt_text():
    e = fw.eigenes_anlegen("<b>x</b> & \"y\"\u0000\ud800")
    assert e.name == "<b>x</b> & \"y\"" and fw.laden().eigene == (e,)


def test_eigenes_fach_aendern():
    a, b = fw.eigenes_anlegen("Ton", "T"), fw.eigenes_anlegen("Licht", "L")
    assert fw.eigenes_aendern(a.key, name="TON") == fw.EigenesFach(a.key, "TON", "T", "wissen")   # gegen sich selbst nicht
    assert fw.eigenes_aendern(a.key, kurz="", profil="sprachen").kurz == "TON"
    assert faecher.profil_von(a.key) == "sprachen" and fw.laden().eigene[1] == b
    with pytest.raises(fw.WahlFehler):
        fw.eigenes_aendern(a.key, name="licht")
    for key in ("eigen-zzzz", "mathe"):
        with pytest.raises(fw.FachUnbekannt):
            fw.eigenes_aendern(key, name="Neu")


def test_eigenes_fach_loeschen_nur_ohne_projekte():
    e = fw.eigenes_anlegen("Ton")
    p = Projekt.anlegen("Mischpult", fach=e.key)
    with pytest.raises(fw.HatProjekte) as f:
        fw.eigenes_loeschen(e.key)
    assert f.value.anzahl == 1 and faecher.fach(e.key).name == "Ton"
    p.loeschen()
    fw.eigenes_loeschen(e.key)
    assert fw.laden().eigene == () and not fw.ist_aktiv(e.key) and faecher.fach(e.key).name == "Allgemein"
    with pytest.raises(fw.FachUnbekannt):
        fw.eigenes_loeschen("mathe")


def test_schluessel_kollidiert_nie(monkeypatch):
    """Auch nicht mit dem fremden Schlüssel eines importierten Projekts."""
    Projekt.anlegen("Import", fach="eigen-aaaa")
    zeichen = iter("aaaa" "bbbb" "bbbb" "cccc")
    monkeypatch.setattr(fw.secrets, "choice", lambda _: next(zeichen))
    assert fw.eigenes_anlegen("Eins").key == "eigen-bbbb"
    assert fw.eigenes_anlegen("Zwei").key == "eigen-cccc"


def test_projektzahlen(projekte):
    e = fw.eigenes_anlegen("Ton")
    for i, fach in enumerate(("mathe", "mathe", "netzwerk", e.key, "eigen-zzzz", "xyz", "sonstiges")):
        Projekt.anlegen(f"P{i}", fach=fach)
    (projekte / "p0" / "projekt.json").write_text("{", encoding="utf-8")   # kaputt: zählt nicht, stört nicht
    assert fw.projektzahlen() == {"mathe": 1, "nscs": 1, e.key: 1, "sonstiges": 3}
    assert fw.projektzahl("mathe") == 1 and fw.projektzahl("physik") == 0
