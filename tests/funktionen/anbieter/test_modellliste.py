"""Modellliste, Fähigkeiten, Filter und Warnung vor `http` (009 T009)."""
import socket

import httpx
import pytest

from genut.funktionen.anbieter import modellliste
from genut.funktionen.anbieter.fehler import Fehler
from genut.modelle.anbieter_vorlagen import VORLAGEN
from tests.fixtures.fake_openai import FakeAnbieter


def ids(ergebnis):
    return [m["id"] for m in ergebnis["modelle"]]


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        yield f


# ---------------------------------------------------------------- Fake-Anbieter (Standardform)

def test_filter_blendet_nicht_chat_aus_und_sortiert(fake):
    fake.modelle = ["zeta", "alpha", "text-embedding-3-small", "whisper-1", "gpt-6-luna"]
    erg = modellliste.laden(VORLAGEN["openai"], fake.url, "sk-x")
    assert erg["frei_eingeben"] is False
    assert ids(erg) == ["gpt-6-luna", "alpha", "text-embedding-3-small", "whisper-1", "zeta"]   # Empfohlen, dann alphabetisch
    assert [(m["id"], m["empfohlen"], m["versteckt"], m["bilder"]) for m in erg["modelle"]] == [
        ("gpt-6-luna", True, False, None), ("alpha", False, False, None),
        ("text-embedding-3-small", False, True, None), ("whisper-1", False, True, None), ("zeta", False, False, None)]
    assert fake.anfragen[-1]["kopf"]["authorization"] == "Bearer sk-x"


def test_empfohlen_nur_wenn_in_der_liste(fake):
    fake.modelle = ["a", "b"]
    erg = modellliste.laden(VORLAGEN["openai"], fake.url, "k")
    assert not any(m["empfohlen"] for m in erg["modelle"])


def test_ohne_schluessel_keine_authorization(fake):
    modellliste.laden(VORLAGEN["eigen"], fake.url, None)
    assert "authorization" not in fake.anfragen[-1]["kopf"]


def test_401_und_403_und_402(fake):
    for status, erwartet in [(401, (400, "Der Schlüssel wird nicht angenommen")),
                             (403, (400, "Der Schlüssel wird nicht angenommen")),
                             (402, (402, "Beim Anbieter ist kein Guthaben"))]:
        fake.models_status = status
        with pytest.raises(Fehler) as e:
            modellliste.laden(VORLAGEN["openai"], fake.url, "k")
        assert (e.value.status, e.value.meldung) == erwartet


@pytest.mark.parametrize("status", [404, 500])
def test_keine_liste_heisst_frei_eingeben(fake, status):
    fake.models_status = status
    assert modellliste.laden(VORLAGEN["eigen"], fake.url, None) == {"modelle": [], "frei_eingeben": True}


def test_leere_liste_heisst_frei_eingeben(fake):
    fake.modelle = []
    assert modellliste.laden(VORLAGEN["eigen"], fake.url, None) == {"modelle": [], "frei_eingeben": True}


def _toter_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_keine_verbindung():
    url = f"http://127.0.0.1:{_toter_port()}/v1"
    with pytest.raises(Fehler) as e:
        modellliste.laden(VORLAGEN["eigen"], url, None)
    assert (e.value.status, e.value.meldung) == (503, "Keine Verbindung zu Eigener Anbieter")
    with pytest.raises(Fehler) as e:
        modellliste.laden(VORLAGEN["lmstudio"], url, None)
    assert (e.value.status, e.value.meldung) == (503, "LM Studio läuft nicht")


def test_hoechstens_2000(fake):
    fake.modelle = [f"m{i:04d}" for i in range(2500)]
    assert len(modellliste.laden(VORLAGEN["eigen"], fake.url, None)["modelle"]) == 2000


def test_doppelte_und_kaputte_eintraege(fake):
    fake.modelle = ["a", {"id": "a"}, {"name": "ohne id"}, {"id": 5}, {"id": "b"}]
    assert ids(modellliste.laden(VORLAGEN["eigen"], fake.url, None)) == ["a", "b"]


# ---------------------------------------------------------------- Fähigkeiten je Anbieter (Beispielantworten)

class Antwort:
    def __init__(self, status=200, daten=None):
        self.status_code, self._daten = status, daten

    def json(self):
        if self._daten is None:
            raise ValueError("kein json")
        return self._daten


@pytest.fixture
def netz(monkeypatch):
    """`netz.get` mit festen Antworten je Adresse; merkt Adresse, Parameter und Kopfzeilen."""
    antworten: dict[str, Antwort] = {}
    aufrufe: list[tuple] = []

    def get(url, *, params=None, headers=None, timeout):
        aufrufe.append((url, params, headers))
        if url not in antworten:
            raise httpx.ConnectError("nicht erreichbar")
        return antworten[url]

    monkeypatch.setattr(modellliste.netz, "get", get)
    get.antworten, get.aufrufe = antworten, aufrufe
    return get


def test_openrouter(netz):
    netz.antworten["https://openrouter.ai/api/v1/models"] = Antwort(daten={"data": [
        {"id": "openai/gpt-6-luna", "architecture": {"input_modalities": ["text", "image"]}},
        {"id": "meta/nur-text", "architecture": {"input_modalities": ["text"]}},
        {"id": "x/ohne-angabe"}]})
    erg = modellliste.laden(VORLAGEN["openrouter"], "https://openrouter.ai/api/v1", "k")
    assert netz.aufrufe[0][1] == {"output_modalities": "text"}
    assert [(m["id"], m["bilder"], m["versteckt"]) for m in erg["modelle"]] == [
        ("openai/gpt-6-luna", True, False), ("meta/nur-text", False, True), ("x/ohne-angabe", None, False)]
    assert erg["modelle"][0]["empfohlen"] is True


def test_mistral(netz):
    netz.antworten["https://api.mistral.ai/v1/models"] = Antwort(daten={"data": [
        {"id": "mistral-large", "capabilities": {"vision": False}},
        {"id": "ministral-14b-latest", "capabilities": {"vision": True}},
        {"id": "pixtral", "capabilities": {"vision": True}}]})
    erg = modellliste.laden(VORLAGEN["mistral"], "https://api.mistral.ai/v1", "k")
    assert ids(erg) == ["ministral-14b-latest", "pixtral", "mistral-large"]
    assert erg["modelle"][2]["versteckt"] is True and erg["modelle"][1]["versteckt"] is False


def test_xai_mit_language_models_und_aliasen(netz):
    netz.antworten["https://api.x.ai/v1/models"] = Antwort(daten={"data": [
        {"id": "grok-4.3"}, {"id": "grok-text"}, {"id": "grok-4.3-latest"}, {"id": "grok-neu"}]})
    netz.antworten["https://api.x.ai/v1/language-models"] = Antwort(daten={"models": [
        {"id": "grok-4.3", "aliases": ["grok-4.3-latest"], "input_modalities": ["text", "image"]},
        {"id": "grok-text", "input_modalities": ["text"]}]})
    erg = modellliste.laden(VORLAGEN["xai"], "https://api.x.ai/v1", "k")
    assert {m["id"]: m["bilder"] for m in erg["modelle"]} == {
        "grok-4.3": True, "grok-4.3-latest": True, "grok-text": False, "grok-neu": None}
    assert netz.aufrufe[1][0].endswith("/language-models")
    assert netz.aufrufe[1][2] == {"Authorization": "Bearer k"}


def test_xai_ohne_language_models_geht_trotzdem(netz):
    netz.antworten["https://api.x.ai/v1/models"] = Antwort(daten={"data": [{"id": "grok-4.3"}]})
    erg = modellliste.laden(VORLAGEN["xai"], "https://api.x.ai/v1", "k")
    assert ids(erg) == ["grok-4.3"] and erg["modelle"][0]["bilder"] is None


def test_lmstudio_faehigkeiten_ohne_schluessel(netz):
    netz.antworten["http://localhost:1234/v1/models"] = Antwort(daten={"data": [{"id": "gemma-vision"}, {"id": "llama-text"}]})
    netz.antworten["http://localhost:1234/api/v1/models"] = Antwort(daten={"models": [
        {"key": "gemma-vision", "capabilities": {"vision": True}}, {"key": "llama-text", "capabilities": {"vision": False}}]})
    erg = modellliste.laden(VORLAGEN["lmstudio"], "http://localhost:1234/v1", "geheim")
    assert ids(erg) == ["gemma-vision", "llama-text"]
    assert [m["versteckt"] for m in erg["modelle"]] == [False, True]
    assert netz.aufrufe[0][2] == {"Authorization": "Bearer geheim"}   # die Liste bekommt den Schlüssel …
    assert netz.aufrufe[1][2] == {}                                    # … die Fähigkeiten-Abfrage nicht


# ---------------------------------------------------------------- Warnung vor http

@pytest.mark.parametrize("url, erwartet", [
    ("http://beispiel.at", True), ("http://beispiel.at/v1", True), ("http://8.8.8.8/v1", True),
    ("http://localhost:1234/v1", False), ("http://127.0.0.1:8999/v1", False), ("http://[::1]:1/v1", False),
    ("http://192.168.1.5/v1", False), ("http://10.0.0.2/v1", False), ("http://172.16.4.1/v1", False),
    ("http://nas.local:8080/v1", False), ("https://beispiel.at/v1", False), ("HTTP://BEISPIEL.AT", True),
])
def test_warnung_unverschluesselt(url, erwartet):
    assert modellliste.warnung_unverschluesselt(url) is erwartet


def test_ocr_modelle_sind_keine_chat_modelle():
    """Mistral meldet `mistral-ocr-*` mit Bildfähigkeit, aber sie beantworten keine Chat-Anfragen (Handprobe 2026-12-17)."""
    from genut.funktionen.anbieter.modellliste import NICHT_CHAT
    assert all(NICHT_CHAT.search(i) for i in ("mistral-ocr-latest", "mistral-ocr-2512", "mistral-ocr-4-1"))
    assert not any(NICHT_CHAT.search(i) for i in ("mistral-medium-latest", "ministral-8b-latest", "magistral-small-latest"))
