"""Universal-Adapter gegen den Fake-Anbieter (009 T006)."""
import socket
import threading
import time

import pytest
from PIL import Image

from genut.modelle import lauf as lauf_modul
from genut.modelle import openai_kompatibel as modul
from genut.modelle.base import ModellFehler
from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf
from genut.modelle.openai_kompatibel import OpenAIKompatibel
from tests.fixtures.fake_openai import STANDARD_JSON, FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
SCHEMA = {"type": "object", "properties": {"antwort": {"type": "string"}}, "required": ["antwort"]}


@pytest.fixture(autouse=True)
def stufen_leer():
    modul._STUFE.clear()
    yield
    modul._STUFE.clear()


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        yield f


def adapter(fake, modell="ok", schluessel=SCHLUESSEL, **kw) -> OpenAIKompatibel:
    return OpenAIKompatibel("api:test-1", "Test-KI", fake.url, modell, lambda: schluessel, **kw)


class Wartend(Lauf):
    """Lauf ohne echtes Schlafen: merkt Wartezeiten und Hinweise."""

    def __init__(self, **kw):
        self.pausen: list[float] = []
        self.hinweise: list[str] = []
        self.verbraeuche: list[tuple] = []
        super().__init__(bei_hinweis=self.hinweise.append, bei_verbrauch=lambda e, a: self.verbraeuche.append((e, a)))

    def warten(self, sekunden, text):
        self.hinweis(text)
        self.pausen.append(sekunden)


@pytest.fixture
def lauf():
    l = Wartend()
    with mit_lauf(l):
        yield l


@pytest.fixture
def foto(tmp_path):
    pfad = tmp_path / "001.jpg"
    Image.new("RGB", (20, 10), "white").save(pfad, "JPEG")
    return pfad


def inhalt_letzte(fake):
    return fake.chat_anfragen()[-1]["body"]


# ---------------------------------------------------------------- Anfrage

def test_text_ohne_bilder_einfacher_string_und_keine_optionalen_parameter(fake):
    assert adapter(fake).text("Antworte nur mit OK.", []) == "OK"
    body = inhalt_letzte(fake)
    assert body["messages"] == [{"role": "user", "content": "Antworte nur mit OK."}]
    assert body["model"] == "ok" and set(body) == {"model", "messages"}   # keine temperature, kein max_tokens
    assert fake.anfragen[-1]["pfad"] == "/v1/chat/completions"


def test_bild_kommt_als_data_url_an(fake, foto):
    assert adapter(fake).text("Welche Zahl?", [foto]) == "42"
    teile = inhalt_letzte(fake)["messages"][0]["content"]
    assert teile[0]["type"] == "text" and "001.jpg" in teile[0]["text"]
    assert teile[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_ohne_schluessel_keine_authorization(fake):
    adapter(fake, schluessel=None).text("x", [])
    assert "authorization" not in fake.anfragen[-1]["kopf"]
    adapter(fake).text("x", [])
    assert fake.anfragen[-1]["kopf"]["authorization"] == f"Bearer {SCHLUESSEL}"


def test_schluessel_pflicht_ohne_schluessel_fehlt(fake):
    with pytest.raises(ModellFehler) as e:
        adapter(fake, schluessel=None, schluessel_pflicht=True).text("x", [])
    assert e.value.art == "schluessel_fehlt" and fake.anfragen == []


def test_info(fake):
    assert adapter(fake).info() == {"ki": "Test-KI", "modell": "ok"}


# ---------------------------------------------------------------- Stufen

def test_stufe_1_bei_ok(fake):
    a = adapter(fake)
    assert a.json("Gib JSON", SCHEMA, []) == STANDARD_JSON
    body = inhalt_letzte(fake)
    assert body["response_format"] == {"type": "json_schema",
                                       "json_schema": {"name": "antwort", "schema": SCHEMA, "strict": False}}
    assert body["messages"][0]["content"] == "Gib JSON"
    assert a.zuletzt_stufe == 1 and len(fake.chat_anfragen()) == 1


def test_stufe_1_zu_2_bei_nur_json_object_und_gedaechtnis(fake):
    a = adapter(fake, "nur-json-object")
    assert a.json("Gib JSON", SCHEMA, []) == STANDARD_JSON
    erste, zweite = [x["body"] for x in fake.chat_anfragen()]
    assert erste["response_format"]["type"] == "json_schema"
    assert zweite["response_format"] == {"type": "json_object"} and "Antwortformat" in zweite["messages"][0]["content"]
    assert a.zuletzt_stufe == 2
    adapter(fake, "nur-json-object").json("nochmal", SCHEMA, [])   # anderer Adapter, gleiche (URL, Modell)
    assert len(fake.chat_anfragen()) == 3   # nur noch ein Aufruf, Start bei der gemerkten Stufe 2
    assert fake.chat_anfragen()[-1]["body"]["response_format"] == {"type": "json_object"}


def test_stufe_1_2_3_bei_nur_text(fake):
    a = adapter(fake, "nur-text")
    assert a.json("Gib JSON", SCHEMA, []) == STANDARD_JSON
    bodies = [x["body"] for x in fake.chat_anfragen()]
    assert [b.get("response_format", {}).get("type") for b in bodies] == ["json_schema", "json_object", None]
    assert "Antwortformat" in bodies[2]["messages"][0]["content"]
    assert a.zuletzt_stufe == 3


def test_json_stufe_2_startet_bei_2(fake):
    adapter(fake, json_stufe=2).json("x", SCHEMA, [])
    assert [x["body"]["response_format"]["type"] for x in fake.chat_anfragen()] == ["json_object"]


def test_json_in_text_wird_gefunden(fake):
    fake.json_roh = '```json\n{"antwort": "ja"}\n```'
    assert adapter(fake).json("x", SCHEMA, []) == {"antwort": "ja"}


def test_kaputtes_json_ist_modellfehler(fake):
    fake.json_roh = "das ist kein json"
    with pytest.raises(ModellFehler):
        adapter(fake).json("x", SCHEMA, [])


# ---------------------------------------------------------------- Antworten und Fehler

def test_leere_antwort(fake):
    with pytest.raises(ModellFehler) as e:
        adapter(fake, "leer").text("x", [])
    assert e.value.art == "antwort_ungueltig"


def test_abgeschnitten(fake):
    with pytest.raises(ModellFehler) as e:
        adapter(fake, "laenge").text("x", [])
    assert e.value.art == "abgeschnitten"


@pytest.mark.parametrize("status, art", [(401, "schluessel_ungueltig"), (403, "schluessel_ungueltig"),
                                         (402, "guthaben"), (404, "modell_fehlt")])
def test_sofortige_fehlerarten(fake, lauf, status, art):
    fake.stoerung(status, text="nope")
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art == art and lauf.pausen == [] and len(fake.chat_anfragen()) == 1


def test_guthaben_am_text_erkannt(fake, lauf):
    fake.stoerung(429, text="You exceeded your current quota: insufficient_quota")
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art == "guthaben" and lauf.pausen == []   # kein Warten bei leerem Konto


def test_modell_fehlt_am_text_erkannt(fake):
    fake.stoerung(400, text="The model `x` does not exist")
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art == "modell_fehlt"


def test_429_mit_retry_after_dann_erfolg(fake, lauf):
    fake.stoerung(429, n=3, retry_after=2)
    assert adapter(fake).text("x", []) == "OK"
    assert lauf.pausen == [2, 2, 2] and len(fake.chat_anfragen()) == 4
    assert "Zu viele Anfragen an Test-KI" in lauf.hinweise[0]


def test_429_ohne_retry_after_staffelt_10_20_40(fake, lauf):
    fake.stoerung(429, n=4)
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art == "zu_viele_anfragen" and lauf.pausen == [10, 20, 40]


def test_retry_after_hoechstens_60(fake, lauf):
    fake.stoerung(429, retry_after=3600)
    adapter(fake).text("x", [])
    assert lauf.pausen == [60]


def test_500_zwei_wiederholungen(fake, lauf):
    fake.stoerung(500, n=2)
    assert adapter(fake).text("x", []) == "OK" and lauf.pausen == [15, 30]
    fake.stoerung(503, n=3)
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art == "ueberlastet"


def _toter_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("lokal, art", [(False, "keine_verbindung"), (True, "lokal_aus")])
def test_keine_verbindung(lokal, art):
    a = OpenAIKompatibel("api:x", "X", f"http://127.0.0.1:{_toter_port()}/v1", "ok", lambda: None, lokal=lokal)
    with pytest.raises(ModellFehler) as e:
        a.text("x", [])
    assert e.value.art == art


def test_zeitueberschreitung(fake, monkeypatch):
    monkeypatch.setattr(modul, "TIMEOUT", 0.3)
    fake.dauer = 5
    with pytest.raises(ModellFehler) as e:
        adapter(fake, "langsam").text("x", [])
    assert e.value.art == "zeit"


def test_bild_400_ist_eingabe(fake, foto):
    with pytest.raises(ModellFehler) as e:
        adapter(fake, "bild-400").text("x", [foto])
    assert e.value.art == "eingabe" and "keine Bilder" in str(e.value)


def test_sonstiger_fehler_mit_gekuerztem_text(fake):
    fake.stoerung(418, text="x" * 2000)
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert e.value.art is None and str(e.value).startswith("Test-KI HTTP 418: ") and len(str(e.value)) < 700


def test_verbrauch_gemeldet(fake, lauf):
    adapter(fake).text("x", [])
    assert lauf.verbraeuche == [(11, 7)]


def test_max_bilder_schickt_nur_die_ersten_und_meldet_es(fake, lauf, tmp_path):
    fotos = []
    for n in range(3):
        p = tmp_path / f"f{n}.jpg"
        Image.new("RGB", (4, 4)).save(p, "JPEG")
        fotos.append(p)
    adapter(fake, max_bilder=1).text("x", fotos)
    teile = inhalt_letzte(fake)["messages"][0]["content"]
    assert [t["type"] for t in teile] == ["text", "image_url"]
    assert "f0.jpg" in teile[0]["text"] and "f1.jpg" not in teile[0]["text"]
    assert lauf.hinweise == ["Test-KI nimmt nur 1 Bilder pro Anfrage, 2 Bilder wurden weggelassen"]


# ---------------------------------------------------------------- Abbruch und Geheimnisse

def test_abbruch_waehrend_langsam_in_unter_5_sekunden(fake):
    fake.dauer = 30
    l = Lauf()
    threading.Timer(0.3, l.abbruch.set).start()
    t0 = time.monotonic()
    with mit_lauf(l), pytest.raises(Abgebrochen):
        adapter(fake, "langsam").text("x", [])
    assert time.monotonic() - t0 < 5


def test_abbruch_beim_warten_auf_429(fake):
    fake.stoerung(429, retry_after=30)
    l = Lauf()
    threading.Timer(0.3, l.abbruch.set).start()
    t0 = time.monotonic()
    with mit_lauf(l), pytest.raises(Abgebrochen):
        adapter(fake).text("x", [])
    assert time.monotonic() - t0 < 5


@pytest.mark.parametrize("status", [400, 401, 418, 429, 500])
def test_schluessel_steht_in_keiner_fehlermeldung(fake, lauf, status):
    fake.stoerung(status, n=4, text=f"Incorrect API key provided: {SCHLUESSEL}. Bye")
    with pytest.raises(ModellFehler) as e:
        adapter(fake).text("x", [])
    assert SCHLUESSEL not in str(e.value)
    assert all(SCHLUESSEL not in h for h in lauf.hinweise)
