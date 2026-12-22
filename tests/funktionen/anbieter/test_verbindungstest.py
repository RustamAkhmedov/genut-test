"""Verbindungstest gegen den Fake-Anbieter (009 T010, research R7, data-model „Einrichtungstest“)."""
import json
import time

import pytest
from PIL import Image

from genut.funktionen.anbieter import verbindungstest as vt
from genut.modelle import api_profile
from genut.modelle import openai_kompatibel as adapter_modul
from tests.fixtures.fake_openai import STANDARD_JSON, FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"


@pytest.fixture(autouse=True)
def stufen_leer():
    adapter_modul._STUFE.clear()
    yield
    adapter_modul._STUFE.clear()


@pytest.fixture(autouse=True)
def sauber(monkeypatch):
    """Feste Zahl fürs Testbild; am Ende laufende Tests abbrechen, auf ihre Threads warten und alles vergessen."""
    monkeypatch.setattr(vt, "_zufallszahl", lambda: 42)
    vt.vergessen()
    yield
    with vt._sperre:
        tests = list(vt._tests.values())
    for t in tests:
        vt.abbrechen(t.id)
    for t in tests:
        if t.thread is not None:
            t.thread.join(timeout=10)
    vt.vergessen()


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        yield f


def starten(fake, modell="ok", schluessel=SCHLUESSEL, vorlage="openai", ziel=None) -> str:
    return vt.starten(vorlage, fake.url, modell, schluessel, ziel)


def warten(kennung: str, frist: float = 10.0) -> dict:
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        z = vt.zustand(kennung)
        assert z is not None
        if z["zustand"] != "laeuft":
            return z
        time.sleep(0.02)
    raise AssertionError(f"Test {kennung} läuft nach {frist} s noch")


def zustaende(z: dict) -> list[str]:
    return [p["zustand"] for p in z["punkte"]]


# ---------------------------------------------------------------- Bestanden und Stufen


def test_ok_besteht_mit_stufe_1(fake):
    kennung = starten(fake)
    assert kennung.startswith("at-") and len(kennung) == 19
    int(kennung[3:], 16)
    z = warten(kennung)
    assert z["zustand"] == "bestanden" and zustaende(z) == ["ok", "ok", "ok"]
    assert [p["name"] for p in z["punkte"]] == ["text", "bild", "json"]
    assert all(p["grund"] is None and isinstance(p["dauer_s"], float) for p in z["punkte"])
    assert z["json_stufe"] == 1 and z["test"] == kennung
    assert z["vorschlag_name"] == "OpenAI ok"
    assert fake.anfragen[-1]["kopf"]["authorization"] == f"Bearer {SCHLUESSEL}"
    bodies = [a["body"] for a in fake.chat_anfragen()]
    assert bodies[0]["messages"][0]["content"] == "Antworte nur mit dem Wort OK."
    assert bodies[1]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert bodies[2]["response_format"]["json_schema"]["schema"] == vt.TEST_SCHEMA


@pytest.mark.parametrize("modell, stufe", [("nur-json-object", 2), ("nur-text", 3)])
def test_json_stufe_aus_dem_adapter(fake, modell, stufe):
    z = warten(starten(fake, modell))
    assert z["zustand"] == "bestanden" and z["json_stufe"] == stufe


def test_standard_json_passt_zum_testmodell():
    vt.TestAntwort.model_validate(STANDARD_JSON)
    assert set(vt.TEST_SCHEMA["required"]) == {"antwort", "art", "liste"}
    assert vt.TEST_SCHEMA["properties"]["optional"]["anyOf"][1] == {"type": "null"}


@pytest.mark.parametrize("vorlage, erwartet", [("openai", "OpenAI gpt-x"), ("lmstudio", "LM Studio gpt-x"),
                                               ("eigen", "Eigener Anbieter gpt-x"), ("xai", "xAI gpt-x")])
def test_vorschlag_name(fake, vorlage, erwartet, monkeypatch):
    monkeypatch.setattr(vt, "_lauf", lambda t, a: None)   # nur den Auftrag anlegen
    kennung = vt.starten(vorlage, fake.url, "gpt-x", None)
    assert vt.zustand(kennung)["vorschlag_name"] == erwartet
    vt.vergessen()


# ---------------------------------------------------------------- Durchgefallen


def test_ohne_bild_faellt_beim_bild_durch(fake):
    z = warten(starten(fake, "ohne-bild"))
    assert z["zustand"] == "durchgefallen" and zustaende(z) == ["ok", "fehler", "wartet"]
    assert z["punkte"][1]["grund"] == vt.GRUND_BILD
    assert z["punkte"][2]["dauer_s"] is None and z["json_stufe"] is None


def test_falsche_zahl_faellt_durch(fake):
    fake.bild_zahl = 17   # das Bild zeigt 42
    z = warten(starten(fake))
    assert zustaende(z) == ["ok", "fehler", "wartet"] and z["punkte"][1]["grund"] == vt.GRUND_BILD


def test_bild_400_ist_bild_grund(fake):
    z = warten(starten(fake, "bild-400"))
    assert z["zustand"] == "durchgefallen" and z["punkte"][1]["grund"] == vt.GRUND_BILD


def test_kaputtes_json_faellt_mit_json_grund_durch(fake):
    fake.json_roh = "kaputt"
    z = warten(starten(fake, "nur-text"))
    assert z["zustand"] == "durchgefallen" and zustaende(z) == ["ok", "ok", "fehler"]
    assert z["punkte"][2]["grund"] == vt.GRUND_JSON


def test_falsches_json_faellt_an_pydantic_durch(fake):
    fake.antwort_json = {"antwort": "ok", "art": "c", "liste": []}
    z = warten(starten(fake))
    assert zustaende(z) == ["ok", "ok", "fehler"] and z["punkte"][2]["grund"] == vt.GRUND_JSON


def test_guthaben_beim_text(fake):
    fake.stoerung(402, text="no money")
    z = warten(starten(fake))
    assert z["zustand"] == "durchgefallen" and zustaende(z) == ["fehler", "wartet", "wartet"]
    assert "Guthaben" in z["punkte"][0]["grund"] and "no money" not in z["punkte"][0]["grund"]


# ---------------------------------------------------------------- Abbruch, Zeit, Sperre


def test_abbruch_waehrend_langsam(fake):
    fake.dauer = 30
    kennung = starten(fake, "langsam")
    time.sleep(0.3)
    t0 = time.monotonic()
    z = vt.abbrechen(kennung)
    assert z is not None and z["test"] == kennung
    z = warten(kennung, frist=5)
    assert time.monotonic() - t0 < 5
    assert z["zustand"] == "abgebrochen" and zustaende(z) == ["wartet", "wartet", "wartet"]
    assert vt.abbrechen(kennung)["zustand"] == "abgebrochen"   # idempotent
    assert vt.entnehmen(kennung) is None


def test_abbrechen_unbekannt():
    assert vt.abbrechen("at-0000000000000000") is None
    assert vt.zustand("at-0000000000000000") is None


def test_zeitueberschreitung_eines_punkts(fake, monkeypatch):
    monkeypatch.setattr(vt, "PUNKT_LIMIT_S", 0.4)
    fake.dauer = 30
    t0 = time.monotonic()
    z = warten(starten(fake, "langsam"), frist=5)
    assert time.monotonic() - t0 < 5
    assert z["zustand"] == "durchgefallen" and zustaende(z) == ["fehler", "wartet", "wartet"]
    assert z["punkte"][0]["grund"] == vt.GRUND_ZEIT and z["punkte"][0]["dauer_s"] >= 0.4


def test_zweiter_start_waehrend_des_ersten(fake):
    fake.dauer = 30
    erste = starten(fake, "langsam")
    with pytest.raises(vt.Fehler) as e:
        starten(fake)
    assert e.value.status == 409 and e.value.meldung == "Es läuft schon ein Verbindungstest"
    vt.abbrechen(erste)
    warten(erste)
    assert warten(starten(fake))["zustand"] == "bestanden"   # danach geht es wieder


# ---------------------------------------------------------------- Entnehmen, Verfall, Schlüssel


def test_entnehmen_einmalig(fake):
    kennung = starten(fake)
    warten(kennung)
    werte = vt.entnehmen(kennung)
    assert werte["schluessel"] == SCHLUESSEL
    assert {k: werte[k] for k in ("vorlage", "url", "modell", "ziel", "json_stufe", "vorschlag_name")} == {
        "vorlage": "openai", "url": fake.url, "modell": "ok", "ziel": None, "json_stufe": 1,
        "vorschlag_name": "OpenAI ok"}
    assert isinstance(werte["getestet"], str) and "T" in werte["getestet"]
    assert vt.entnehmen(kennung) is None
    assert SCHLUESSEL not in json.dumps(vt.zustand(kennung))
    with vt._sperre:
        assert vt._tests[kennung].schluessel is None and vt._tests[kennung].entnommen


def test_entnehmen_nur_bei_bestanden(fake):
    kennung = starten(fake, "ohne-bild")
    warten(kennung)
    assert vt.entnehmen(kennung) is None
    assert vt.entnehmen("at-unbekannt") is None


def test_entnehmen_waehrend_des_laufs(fake):
    fake.dauer = 30
    kennung = starten(fake, "langsam")
    assert vt.entnehmen(kennung) is None


def test_verfall_nach_10_minuten(fake, monkeypatch):
    uhr = [1000.0]
    monkeypatch.setattr(vt, "_jetzt", lambda: uhr[0])
    kennung = starten(fake)
    warten(kennung)
    uhr[0] += vt.VERFALL_S - 1
    assert vt.zustand(kennung) is not None
    with vt._sperre:
        t = vt._tests[kennung]
    uhr[0] += 2
    assert vt.zustand(kennung) is None
    assert vt.entnehmen(kennung) is None and vt.abbrechen(kennung) is None
    assert t.schluessel is None and kennung not in vt._tests


@pytest.mark.parametrize("modell", ["ok", "ohne-bild"])
def test_zustand_enthaelt_nie_den_schluessel(fake, modell):
    kennung = starten(fake, modell)
    assert SCHLUESSEL not in json.dumps(vt.zustand(kennung))
    z = warten(kennung)
    assert z["zustand"] == ("bestanden" if modell == "ok" else "durchgefallen")
    assert SCHLUESSEL not in json.dumps(z)


def test_schluessel_im_fehlertext_wird_nicht_gespiegelt(fake):
    fake.stoerung(401, text=f"bad key {SCHLUESSEL}")
    z = warten(starten(fake))
    assert z["zustand"] == "durchgefallen" and z["punkte"][0]["grund"]
    assert SCHLUESSEL not in json.dumps(z) and "bad key" not in json.dumps(z)


def test_ziel_ohne_schluessel_nimmt_den_gespeicherten(fake, monkeypatch):
    gefragt = []
    monkeypatch.setattr(api_profile, "schluessel", lambda k: gefragt.append(k) or "gespeichert")
    kennung = starten(fake, schluessel="", ziel="openai-1")
    z = warten(kennung)
    assert z["zustand"] == "bestanden" and gefragt == ["openai-1"]
    assert fake.anfragen[-1]["kopf"]["authorization"] == "Bearer gespeichert"
    werte = vt.entnehmen(kennung)
    assert werte["ziel"] == "openai-1" and werte["schluessel"] is None   # kein neuer Schlüssel eingegeben


def test_ziel_mit_neuem_schluessel(fake, monkeypatch):
    monkeypatch.setattr(api_profile, "schluessel", lambda k: "gespeichert")
    kennung = starten(fake, schluessel="sk-neu-1234567890", ziel="openai-1")
    warten(kennung)
    assert fake.anfragen[-1]["kopf"]["authorization"] == "Bearer sk-neu-1234567890"
    assert vt.entnehmen(kennung)["schluessel"] == "sk-neu-1234567890"


def test_ohne_schluessel_keine_authorization(fake):
    z = warten(starten(fake, schluessel=None, vorlage="lmstudio"))
    assert z["zustand"] == "bestanden" and "authorization" not in fake.anfragen[-1]["kopf"]


# ---------------------------------------------------------------- Testbild


def test_testbild_ist_jpeg_mit_dunkler_zahl():
    pfad = vt.testbild(73)
    try:
        roh = pfad.read_bytes()
        assert roh[:2] == b"\xff\xd8" and len(roh) > 0 and pfad.parent.name.startswith("genut-test-")
        with Image.open(pfad) as bild:
            assert bild.format == "JPEG" and bild.size == (400, 200)
            grau = bild.convert("L")
            assert grau.getextrema()[0] < 60   # schwarze Ziffern
            assert grau.getpixel((2, 2)) > 240   # weißer Rand
    finally:
        import shutil
        shutil.rmtree(pfad.parent, ignore_errors=True)


def test_temp_ordner_ist_nach_dem_test_weg(fake, monkeypatch):
    pfade = []
    original = vt.testbild

    def merken(zahl):
        pfad = original(zahl)
        pfade.append(pfad)
        return pfad

    monkeypatch.setattr(vt, "testbild", merken)
    warten(starten(fake))
    assert len(pfade) == 1 and not pfade[0].parent.exists()
