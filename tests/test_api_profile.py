"""API-Profile, Schlüssel, `waehlen` und die KI-Kennung im Projekt (009 T007)."""
import json
import stat

import pytest
from pydantic import ValidationError

from genut import config, env_datei
from genut.modelle import api_profile as ap
from genut.modelle.base import ModellFehler, waehlen
from genut.modelle.openai_kompatibel import OpenAIKompatibel
from genut.schema import ProjektMeta

KEY_A = "sk-aaaa-0123456789abcdef"
KEY_B = "sk-bbbb-0123456789abcdef"

CONFIG = """\
[api.openai-1]
name = "OpenAI gpt-6-luna"
vorlage = "openai"
url = "https://api.openai.com/v1/"
modell = "gpt-6-luna"
json_stufe = 2
getestet = "2026-12-20T14:03:11"

[api.eigen-1]
name = "Mein Server"
vorlage = "eigen"
url = "http://localhost:9000/v1"
modell = "m"

[api.lmstudio-1]
vorlage = "lmstudio"
url = "http://localhost:1234/v1"
modell = "gemma"

[api.kaputt-1]
name = "ohne Modell"
url = "https://x.example/v1"

[api.ftp-1]
url = "ftp://x"
modell = "m"

[api.GROSS]
url = "https://x.example/v1"
modell = "m"
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    pfad = tmp_path / "config.toml"
    pfad.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    for name in ("GENUT_API_OPENAI_1_KEY", "GENUT_API_EIGEN_1_KEY", "GENUT_OPENAI_KEY"):
        monkeypatch.delenv(name, raising=False)
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


def test_alle_ueberspringt_ungueltige(cfg):
    assert [p.kennung for p in ap.alle()] == ["openai-1", "eigen-1", "lmstudio-1"]
    p = ap.holen("openai-1")
    assert p == ap.holen("api:openai-1")
    assert (p.name, p.vorlage, p.url, p.modell, p.json_stufe, p.getestet) == (
        "OpenAI gpt-6-luna", "openai", "https://api.openai.com/v1", "gpt-6-luna", 2, "2026-12-20T14:03:11")
    assert ap.holen("lmstudio-1").name == "lmstudio-1" and ap.holen("lmstudio-1").json_stufe is None
    assert ap.holen("kaputt-1") is None and ap.holen("api:gibt-es-nicht") is None


def test_ohne_api_abschnitt(tmp_path, monkeypatch):
    monkeypatch.setenv("GENUT_CONFIG", str(tmp_path / "gibt-es-nicht.toml"))
    config.laden.cache_clear()
    assert ap.alle() == []


def test_env_name_und_schluessel(cfg, tmp_path):
    assert ap.env_name("openai-1") == "GENUT_API_OPENAI_1_KEY"
    assert ap.schluessel("openai-1") is None
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", KEY_A)
    assert ap.schluessel("openai-1") == KEY_A
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_umgebung_geht_vor(cfg, monkeypatch):
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", KEY_A)
    monkeypatch.setenv("GENUT_API_OPENAI_1_KEY", KEY_B)
    assert ap.schluessel("openai-1") == KEY_B


@pytest.mark.parametrize("wert, erwartet", [(None, None), ("", None), ("abcdefghijkl", "abc…ijkl"),
                                            ("sk-aaaa-0123456789abcdef", "sk-…cdef"), ("kurz", "…rz"),
                                            ("elf-zeichen", "…en")])
def test_maske(wert, erwartet):
    assert ap.maske(wert) == erwartet


def test_bereit(cfg):
    assert not ap.bereit("api:openai-1")           # Vorlage verlangt Schlüssel, keiner da
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", KEY_A)
    assert ap.bereit("api:openai-1")
    assert ap.bereit("api:eigen-1") and ap.bereit("api:lmstudio-1")   # Schlüssel optional
    assert not ap.bereit("api:gibt-es-nicht") and not ap.bereit("api:kaputt-1")


def test_anzeige(cfg):
    assert ap.anzeige("api:openai-1") == "OpenAI gpt-6-luna"
    assert ap.anzeige("api:weg-1") == "api:weg-1"
    assert ap.anzeige("openai_kompatibel") == "Schul-KI"
    assert ap.anzeige("claude_code") == "Claude" and ap.anzeige("unbekannt") == "unbekannt"


def test_adapter_nimmt_werte_aus_profil_und_vorlage(cfg):
    a = ap.adapter("api:lmstudio-1")
    assert isinstance(a, OpenAIKompatibel) and a.name == "api:lmstudio-1"
    assert (a.lokal, a.beispiele, a.schluessel_pflicht, a.max_bilder) == (True, True, False, None)
    o = ap.adapter("api:openai-1")
    assert o.basis_url == "https://api.openai.com/v1" and o.modell == "gpt-6-luna" and o.json_stufe == 2
    assert o.schluessel_pflicht and not o.lokal and o.anzeige == "OpenAI gpt-6-luna"


def test_zwei_profile_beim_selben_anbieter_haben_je_eigenen_schluessel(cfg):
    config.wert_setzen("api.openai-2", "vorlage", "openai")
    config.wert_setzen("api.openai-2", "url", "https://api.openai.com/v1")
    config.wert_setzen("api.openai-2", "modell", "gpt-6-sol")
    env_datei.setzen("GENUT_API_OPENAI_1_KEY", KEY_A)
    env_datei.setzen("GENUT_API_OPENAI_2_KEY", KEY_B)
    a1, a2 = waehlen("api:openai-1"), waehlen("api:openai-2")
    assert a1 is not a2 and a1._schluessel() == KEY_A and a2._schluessel() == KEY_B
    assert a1.modell == "gpt-6-luna" and a2.modell == "gpt-6-sol"


def test_schluessel_fehlt_erst_beim_aufruf(cfg):
    a = waehlen("api:openai-1")   # kein Fehler beim Erzeugen
    with pytest.raises(ModellFehler) as e:
        a.text("x", [])
    assert e.value.art == "schluessel_fehlt"


def test_waehlen_ohne_profil(cfg):
    with pytest.raises(ModellFehler) as e:
        waehlen("api:gibt-es-nicht")
    assert e.value.art == "profil_fehlt"
    with pytest.raises(ValueError):
        waehlen("foo")


def test_waehlen_openai_kompatibel_mit_umgebung_und_datei(cfg, tmp_path, monkeypatch):
    with pytest.raises(ModellFehler):   # nicht eingerichtet
        waehlen("openai_kompatibel")
    config.wert_setzen("openai", "base_url", "https://ki.schule.at/v1/")
    config.wert_setzen("openai", "modell", "schul-modell")
    a = waehlen("openai_kompatibel")
    assert isinstance(a, OpenAIKompatibel) and a.anzeige == "Schul-KI" and a.basis_url == "https://ki.schule.at/v1"
    assert a._schluessel() is None
    monkeypatch.setenv("GENUT_OPENAI_KEY", KEY_A)
    assert a._schluessel() == KEY_A
    monkeypatch.delenv("GENUT_OPENAI_KEY")
    monkeypatch.setattr(config, "WURZEL", tmp_path)
    (tmp_path / "ki.json").write_text(json.dumps({"schluessel": KEY_B}), encoding="utf-8")
    config.wert_setzen("openai", "schluessel_datei", "ki.json")
    assert waehlen("openai_kompatibel")._schluessel() == KEY_B
    (tmp_path / "ki.json").write_text("kein json", encoding="utf-8")
    assert waehlen("openai_kompatibel")._schluessel() is None


# ---------------------------------------------------------------- ProjektMeta.modell

@pytest.mark.parametrize("wert", ["claude_code", "gemini", "ollama", "openai_kompatibel", "api:openai-1", "api:a"])
def test_projektmeta_nimmt_gueltige_kennungen(wert):
    assert ProjektMeta(name="x", slug="x", modell=wert).modell == wert


@pytest.mark.parametrize("wert", ["foo", "api:../x", "api:", "api:GROSS", "api:" + "a" * 33, "", "api:a b"])
def test_projektmeta_lehnt_ab(wert):
    with pytest.raises(ValidationError):
        ProjektMeta(name="x", slug="x", modell=wert)


def test_alte_projekt_json_mit_grok_geht_weiter():
    roh = json.dumps({"name": "x", "slug": "x", "modell": "grok"})
    assert ProjektMeta.model_validate_json(roh).modell == "gemini"
    assert ProjektMeta(name="x", slug="x").modell == "claude_code"
