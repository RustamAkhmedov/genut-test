"""Raum im Arbeitsspeicher: Zustände, Teilnehmer, Änderungsnummern (specs/016-lernraum/data-model.md)."""
import pytest

from genut.funktionen.lernraum import zustand
from genut.funktionen.lernraum.zustand import Abgelehnt, Raum


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def uhr():
    return Uhr()


@pytest.fixture
def raum(uhr):
    r = Raum("tunnel", uhr=uhr)
    r.oeffnen("https://abc.trycloudflare.com")
    return r


def _geraet(n) -> str:
    return f"geraet-{n:016d}"


def _rein(raum, name="Anna", n=1):
    return raum.beitreten(name, _geraet(n))


# ---------------------------------------------------------------- Raum

def test_geheimnis_und_kennung():
    a, b = Raum("tunnel"), Raum("tunnel")
    assert len(a.geheimnis) == 32 and a.geheimnis != b.geheimnis   # 24 Bytes = 192 Bit
    assert len(a.kennung) == 8 and int(a.kennung, 16) >= 0
    assert a.kennung not in a.geheimnis


def test_zustaende(raum):
    assert Raum("wlan").zustand == "startet"
    assert raum.zustand == "offen"
    raum.absperren(True)
    assert raum.zustand == "abgesperrt"
    raum.absperren(False)
    assert raum.zustand == "offen"
    raum.beenden()
    assert raum.zustand == "beendet"
    raum.absperren(True)
    raum.oeffnen("https://neu.trycloudflare.com")
    assert raum.zustand == "beendet"


def test_fehler_nur_beim_start():
    r = Raum("tunnel")
    r.scheitern("netz", "Kein Netz")
    assert (r.zustand, r.fehler) == ("fehler", {"art": "netz", "text": "Kein Netz"})


def test_hosts_erst_mit_adresse():
    r = Raum("tunnel")
    assert r.hosts() == set()
    r.probe_adresse("https://probe.trycloudflare.com")
    assert r.hosts() == {"probe.trycloudflare.com"} and r.adresse is None
    r.oeffnen("https://probe.trycloudflare.com")
    assert r.hosts() == {"probe.trycloudflare.com"} and r.adresse_probe is None
    r.probe_adresse("https://neu.trycloudflare.com")
    assert r.hosts() == {"probe.trycloudflare.com", "neu.trycloudflare.com"}
    r.oeffnen("https://neu.trycloudflare.com")
    assert r.hosts() == {"neu.trycloudflare.com"} and r.adresse_neu is True


# ---------------------------------------------------------------- Beitreten

def test_beitreten(raum):
    t = _rein(raum)
    assert t.name == "Anna"
    assert len(t.sitzung) == 32 and len(t.abruf) == 32 and len({t.sitzung, t.abruf, t.id}) == 3
    assert raum.person(t.sitzung) is t and raum.person_abruf(t.abruf) is t
    assert raum.person("x") is None and raum.person("") is None and raum.person_abruf(t.sitzung) is None


@pytest.mark.parametrize("roh, name", [
    ("  Anna   Maria ", "Anna Maria"),
    ("An\u202ena\u0000", "Anna"),                 # Richtungs- und Steuerzeichen
    ("A\nB\u2028C", "A B C"),
    ("<b>Eva</b>", "<b>Eva</b>"),                 # bleibt Text, escapen ist Sache der Seite
    ("x" * 30, "x" * 30),
])
def test_name_bereinigt(raum, roh, name):
    assert _rein(raum, roh).name == name


@pytest.mark.parametrize("roh", ["", "   ", "\u202e\u200b", "x" * 31, None, 5, ["a"]])
def test_name_abgelehnt(raum, roh):
    with pytest.raises(Abgelehnt) as e:
        _rein(raum, roh)
    assert e.value.grund == "name"
    assert raum.teilnehmer == {}


@pytest.mark.parametrize("geraet", ["", "kurz", None, 7, "x" * 200, "mit leer zeichen und mehr"])
def test_geraet_abgelehnt(raum, geraet):
    with pytest.raises(Abgelehnt):
        raum.beitreten("Anna", geraet)


def test_doppelte_namen_nummeriert(raum):
    namen = [_rein(raum, n, i).name for i, n in enumerate(["Anna", "anna", "ANNA ", "Anna 2", "y" * 30, "y" * 30])]
    assert namen == ["Anna", "anna 2", "ANNA 3", "Anna 2 2", "y" * 30, "y" * 28 + " 2"]


def test_selbes_geraet_ist_dieselbe_person(raum):
    """Ging die Antwort beim Beitreten verloren, entsteht beim zweiten Versuch kein „Anna 2“."""
    a = _rein(raum)
    b = _rein(raum, "Anna")
    assert b is a and len(raum.teilnehmer) == 1
    assert _rein(raum, "Annika").name == "Annika" and len(raum.teilnehmer) == 1


def test_voll(raum):
    for i in range(zustand.MAX_TEILNEHMER):
        _rein(raum, f"P{i}", i)
    with pytest.raises(Abgelehnt) as e:
        _rein(raum, "Zu viel", 999)
    assert e.value.grund == "voll"
    raum.entfernen(next(iter(raum.teilnehmer)))
    assert _rein(raum, "Passt", 999).name == "Passt"


def test_abgesperrt_nur_fuer_neue(raum):
    a = _rein(raum)
    raum.absperren(True)
    with pytest.raises(Abgelehnt) as e:
        _rein(raum, "Ben", 2)
    assert e.value.grund == "abgesperrt"
    assert raum.person(a.sitzung) is a
    assert _rein(raum, "Anna", 1) is a


def test_entfernt(raum):
    a = _rein(raum)
    assert raum.entfernen(a.id) is True
    assert raum.person(a.sitzung) is None and raum.person_abruf(a.abruf) is None
    with pytest.raises(Abgelehnt) as e:
        _rein(raum, "Anna", 1)
    assert e.value.grund == "entfernt"
    assert raum.entfernen(a.id) is False
    assert _rein(raum, "Anna", 2).name == "Anna"


def test_beitritte_begrenzt(raum, uhr):
    for i in range(zustand.MAX_VERSUCHE):
        raum.versuch_zaehlen()
    with pytest.raises(Abgelehnt) as e:
        raum.versuch_zaehlen()
    assert e.value.grund == "zu_viele"
    uhr.t += 61
    raum.versuch_zaehlen()


def test_kein_beitritt_ausser_im_offenen_raum(raum):
    for r in (Raum("tunnel"), raum):
        r.beenden()
        with pytest.raises(Abgelehnt):
            _rein(r)


# ---------------------------------------------------------------- Änderungsnummern

def test_stand_nur_neues(raum):
    a = _rein(raum)
    erst = raum.stand_aussen(a, 0)
    assert set(erst) == {"nr", "raum", "ich", "freigaben", "chat"}
    assert erst["raum"] == {"zustand": "offen", "chat_an": True}
    assert erst["ich"] == {"id": a.id, "name": "Anna", "stumm": False}
    assert raum.stand_aussen(a, erst["nr"]) == {"nr": erst["nr"]}
    raum.absperren(True)
    zweit = raum.stand_aussen(a, erst["nr"])
    assert set(zweit) == {"nr", "raum"} and zweit["nr"] > erst["nr"]


def test_beitritt_weckt_andere_nicht(raum):
    a = _rein(raum)
    nr = raum.stand_aussen(a, 0)["nr"]
    _rein(raum, "Ben", 2)
    assert set(raum.stand_aussen(a, nr)) == {"nr"}


def test_nummern_steigen_ueber_raeume_hinweg(raum):
    """Eine Seite mit der Nummer eines alten Raums darf im neuen nichts verpassen."""
    alt = raum.stand_aussen(_rein(raum), 0)["nr"]
    neu = Raum("tunnel")
    neu.oeffnen("https://x.trycloudflare.com")
    assert "raum" in neu.stand_aussen(neu.beitreten("A", _geraet(1)), alt)


def test_nichts_geheimes_im_stand(raum):
    a, b = _rein(raum), _rein(raum, "Ben", 2)
    aussen, innen = str(raum.stand_aussen(a, 0)), str(raum.stand_lokal(0))
    for t in (a, b):
        for wert in (t.sitzung, t.abruf, t.geraet):
            assert wert not in aussen and wert not in innen
    assert "Ben" not in aussen   # Namen der anderen sieht nur die Lehrperson


def test_lokal_teilnehmer_da_und_weg(raum, uhr):
    a = _rein(raum)
    raum.gesehen(a)
    s = raum.stand_lokal(0)
    assert s["teilnehmer"] == [{"id": a.id, "name": "Anna", "stumm": False, "da": True}]
    uhr.t += zustand.DA_S - 1
    assert "teilnehmer" not in raum.stand_lokal(s["nr"])
    uhr.t += 2
    spaeter = raum.stand_lokal(s["nr"])
    assert spaeter["teilnehmer"][0]["da"] is False
    raum.gesehen(a)
    assert raum.stand_lokal(spaeter["nr"])["teilnehmer"][0]["da"] is True


def test_da_zahl(raum, uhr):
    a = _rein(raum)
    _rein(raum, "Ben", 2)
    assert raum.anzahl_da() == 2
    uhr.t += zustand.DA_S + 1
    raum.gesehen(a)
    assert raum.anzahl_da() == 1
