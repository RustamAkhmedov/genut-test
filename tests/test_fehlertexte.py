import httpx
import pytest

from genut.fehlertexte import TEXTE, einordnen
from genut.modelle.base import ModellFehler

GEHEIM = "GEHEIMER-ORIGINALTEXT-4711"


@pytest.mark.parametrize("art", sorted(TEXTE))
def test_jede_art_hat_titel_und_tipp(art):
    f = einordnen(ModellFehler(GEHEIM, art=art), "gemini")
    assert f.art == art
    if art != "eingabe":
        assert f.titel and f.tipp
    if art != "eingabe":   # „eingabe“-Texte schreibt das Programm selbst und zeigt sie unverändert
        assert GEHEIM not in f.titel and GEHEIM not in f.tipp
    assert f.original == GEHEIM
    assert "{ki}" not in f.titel + f.tipp


def test_ki_name_eingesetzt():
    assert "Gemini" in einordnen(ModellFehler("x", art="tageslimit"), "gemini").titel
    assert "Claude" in einordnen(ModellFehler("x", art="nicht_angemeldet"), "claude_code").titel
    assert "Lokal (Ollama)" in einordnen(ModellFehler("x", art="zeit"), "ollama").titel
    assert "Foo" in einordnen(ModellFehler("x", art="zeit"), "Foo").titel


def test_nicht_angemeldet_text():
    f = einordnen(ModellFehler("x", art="nicht_angemeldet"), "claude_code")
    assert f.titel == "Claude ist nicht angemeldet."
    assert "`claude`" in f.tipp


@pytest.mark.parametrize("text,art", [
    ("Schritt: keine gültige Antwort nach 2 Versuchen: kaputt", "antwort_ungueltig"),
    ("Claude-Code-CLI nicht gefunden (claude)", "programm_fehlt"),
    ("Not logged in", "nicht_angemeldet"),
    ("You hit your limit", "tageslimit"),
    ("Credit balance is too low", "guthaben"),
    ("overloaded_error", "ueberlastet"),
    ("völlig unbekannt", "unbekannt"),
])
def test_rueckfallmuster(text, art):
    f = einordnen(ModellFehler(text), "claude_code")
    assert f.art == art
    assert text not in f.titel and text not in f.tipp


def test_value_error_ist_eingabe():
    f = einordnen(ValueError("Keine kontrollierten Fotos"), "gemini")
    assert (f.art, f.titel, f.tipp) == ("eingabe", "Keine kontrollierten Fotos", "")


def test_connect_error_und_sonstiges():
    assert einordnen(httpx.ConnectError("boom"), "gemini").art == "keine_verbindung"
    f = einordnen(RuntimeError("boom"), "gemini")
    assert f.art == "unbekannt" and f.titel == "Etwas ist schiefgegangen."


def test_str_unveraendert():
    e = ModellFehler("x", art="zeit")
    assert str(e) == "x" and e.art == "zeit"
    assert ModellFehler("y").art is None


# ---------------------------------------------------------------- API-Profile (009 T008)

@pytest.fixture
def profile(tmp_path, monkeypatch):
    from genut import config

    pfad = tmp_path / "config.toml"
    pfad.write_text("""\
[api.openai-1]
name = "OpenAI gpt-6-luna"
vorlage = "openai"
url = "https://api.openai.com/v1"
modell = "gpt-6-luna"

[api.lmstudio-1]
name = "Mein LM Studio"
vorlage = "lmstudio"
url = "http://localhost:1234/v1"
modell = "gemma"

[api.eigen-1]
name = "Schul-Server"
vorlage = "eigen"
url = "http://localhost:9000/v1"
modell = "m"
""", encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield
    config.laden.cache_clear()


def test_name_des_api_profils_im_titel(profile):
    f = einordnen(ModellFehler(GEHEIM, art="zu_viele_anfragen"), "api:openai-1")
    assert f.titel == "OpenAI gpt-6-luna bekommt gerade zu viele Anfragen."
    assert GEHEIM not in f.titel + f.tipp


def test_guthaben_tipp_nennt_anbieter_und_schluesselseite(profile):
    f = einordnen(ModellFehler(GEHEIM, art="guthaben"), "api:openai-1")
    assert f.titel == "Das Guthaben bei OpenAI gpt-6-luna ist aufgebraucht."
    assert "Lade bei OpenAI (ChatGPT) Guthaben auf: https://platform.openai.com/api-keys" in f.tipp
    assert GEHEIM not in f.titel + f.tipp


def test_schluessel_ungueltig_tipp_mit_schluesselseite(profile):
    f = einordnen(ModellFehler(GEHEIM, art="schluessel_ungueltig"), "api:openai-1")
    assert f.titel == "OpenAI gpt-6-luna nimmt den Schlüssel nicht an."
    assert "https://platform.openai.com/api-keys" in f.tipp and GEHEIM not in f.tipp


def test_ohne_schluesselseite_bleibt_der_allgemeine_tipp(profile):
    f = einordnen(ModellFehler(GEHEIM, art="guthaben"), "api:eigen-1")
    assert f.titel == "Das Guthaben bei Schul-Server ist aufgebraucht."
    assert f.tipp == TEXTE["guthaben"][1]


@pytest.mark.parametrize("art", ["lokal_aus", "keine_verbindung"])
def test_lokale_vorlage_sagt_starte_lm_studio(profile, art):
    f = einordnen(ModellFehler(GEHEIM, art=art), "api:lmstudio-1")
    assert f.titel == "Mein LM Studio ist nicht erreichbar."
    assert "Starte LM Studio und lade ein Modell." in f.tipp


def test_keine_verbindung_bei_cloud_bleibt_allgemein(profile):
    f = einordnen(ModellFehler(GEHEIM, art="keine_verbindung"), "api:openai-1")
    assert f.titel == "Es gibt keine Verbindung zu OpenAI gpt-6-luna."


def test_profil_fehlt(profile):
    f = einordnen(ModellFehler(GEHEIM, art="profil_fehlt"), "api:weg-1")
    assert f.titel == "Das API-Profil dieses Projekts gibt es nicht mehr."
    assert f.tipp == "Wähle oben in der KI-Auswahl eine andere KI."
    assert GEHEIM not in f.titel + f.tipp


def test_unbekanntes_api_profil_zeigt_kennung_und_allgemeinen_text(profile):
    f = einordnen(ModellFehler(GEHEIM, art="guthaben"), "api:weg-1")
    assert f.titel == "Das Guthaben bei api:weg-1 ist aufgebraucht." and f.tipp == TEXTE["guthaben"][1]


def test_schul_ki_name():
    assert einordnen(ModellFehler("x", art="zeit"), "openai_kompatibel").titel == "Schul-KI hat zu lange gebraucht."


def test_eingabe_fehler_zeigt_den_programmtext():
    f = einordnen(ModellFehler("Dieses Modell nimmt keine Bilder an", art="eingabe"), "api:x-1")
    assert f.titel == "Dieses Modell nimmt keine Bilder an" and "KI-Auswahl" in f.tipp


# ---------------------------------------------------------------- CLI-Profile (009-Nachtrag, T035)

@pytest.fixture
def cli_cfg(tmp_path, monkeypatch):
    from genut import config
    pfad = tmp_path / "config.toml"
    pfad.write_text('[cli.codex-1]\nname = "Mein Codex"\nvorlage = "codex"\n\n'
                    '[cli.grok-1]\nname = "Grok"\nvorlage = "grok"\n\n[cli.vibe-1]\nname = "Vibe"\nvorlage = "vibe"\n',
                    encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield
    config.laden.cache_clear()


@pytest.mark.parametrize("ki", ["cli:codex-1", "cli:grok-1", "cli:vibe-1", "cli:weg-1"])
@pytest.mark.parametrize("art", sorted(TEXTE))
def test_cli_profile_jede_art_hat_titel_und_tipp(cli_cfg, ki, art):
    f = einordnen(ModellFehler(GEHEIM, art=art), ki)
    assert f.art == art
    if art != "eingabe":
        assert f.titel and f.tipp and GEHEIM not in f.titel + f.tipp
        assert "{" not in f.titel + f.tipp


def test_cli_name_ist_der_profilname(cli_cfg):
    assert "Mein Codex" in einordnen(ModellFehler("x", art="zeit"), "cli:codex-1").titel
    assert "Mein Codex" in einordnen(ModellFehler("x", art="tageslimit"), "cli:codex-1").titel
    assert "cli:weg-1" in einordnen(ModellFehler("x", art="zeit"), "cli:weg-1").titel


@pytest.mark.parametrize("ki, befehl", [("cli:codex-1", "codex login"), ("cli:grok-1", "grok login"),
                                         ("cli:vibe-1", "vibe --setup")])
def test_cli_nicht_angemeldet_nennt_den_anmeldebefehl(cli_cfg, ki, befehl):
    f = einordnen(ModellFehler("x", art="nicht_angemeldet"), ki)
    assert "ist nicht angemeldet" in f.titel and f"`{befehl}`" in f.tipp and "`claude`" not in f.tipp


@pytest.mark.parametrize("system, ki, befehl", [
    ("linux", "cli:codex-1", "npm install -g @openai/codex"),
    ("windows", "cli:grok-1", "irm https://x.ai/cli/unified/install.ps1 | iex"),
    ("macos", "cli:vibe-1", "curl -LsSf https://mistral.ai/vibe/install.sh | bash"),
])
def test_cli_programm_fehlt_nennt_den_installationsbefehl_fuers_system(cli_cfg, monkeypatch, system, ki, befehl):
    from genut.modelle import cli_profile
    monkeypatch.setattr(cli_profile, "aktuelles_system", lambda: system)
    f = einordnen(ModellFehler("x", art="programm_fehlt"), ki)
    assert befehl in f.tipp


def test_cli_programm_fehlt_ohne_befehl_fuers_system(cli_cfg, monkeypatch):
    import dataclasses

    from genut.modelle import cli_profile, cli_vorlagen
    ohne = dataclasses.replace(cli_vorlagen.VORLAGEN["grok"], installieren={"linux": None, "macos": None, "windows": None})
    monkeypatch.setitem(cli_vorlagen.VORLAGEN, "grok", ohne)
    monkeypatch.setattr(cli_profile, "aktuelles_system", lambda: "linux")
    f = einordnen(ModellFehler("x", art="programm_fehlt"), "cli:grok-1")
    assert "gibt es" in f.tipp and "nicht" in f.tipp


def test_cli_tageslimit_spricht_vom_abo_limit(cli_cfg):
    f = einordnen(ModellFehler("x", art="tageslimit"), "cli:codex-1")
    assert "Mein Codex" in f.titel and "Abo" in (f.titel + f.tipp) and "Morgen" not in f.tipp


def test_cli_profil_fehlt_ist_neutral_formuliert(cli_cfg):
    f = einordnen(ModellFehler("x", art="profil_fehlt"), "cli:codex-1")
    assert "API-Profil" not in f.titel and "Profil" in f.titel
    assert "API-Profil" in einordnen(ModellFehler("x", art="profil_fehlt"), "api:x-1").titel


def test_cli_rueckfallmuster_und_argument_fehler(cli_cfg):
    f = einordnen(ModellFehler("Das Programm hat genuts Aufruf nicht verstanden (vielleicht eine neue Version). "
                               "Bitte melde das."), "cli:codex-1")
    assert f.art == "unbekannt" and f.original.startswith("Das Programm hat genuts Aufruf")


# ---------------------------------------------------------------- Zwei Sprachen (017 FR-005)

@pytest.mark.parametrize("sprache_", ["de", "xx"])
def test_einordnung_haengt_nicht_an_der_sprache(monkeypatch, sprache_):
    """Jedes Muster und jede Art ergibt in jeder Sprache dieselbe Einordnung; übersetzt wird nur die Anzeige."""
    from genut import sprache
    from genut.fehlertexte import MUSTER

    monkeypatch.setenv("GENUT_SPRACHE", sprache_)
    for muster, art in MUSTER:
        # frühere Muster dürfen gewinnen, das Ergebnis muss nur in beiden Sprachen gleich sein
        soll = next(a for m, a in MUSTER if m in muster.lower())
        assert einordnen(ModellFehler(sprache.tx("Meldung: {text}", text=muster)), "gemini").art == soll, muster
    for art in TEXTE:
        f = einordnen(ModellFehler("x", art=art), "gemini")
        assert f.art == art
        if art != "eingabe":
            assert isinstance(f.titel, sprache.Text) and isinstance(f.tipp, sprache.Text)
            assert sprache.t(f.titel).startswith("⟦") == (sprache_ == "xx")
            assert "{" not in sprache.t(f.titel)


def test_eigene_meldungen_der_adapter_bleiben_erkennbar(monkeypatch):
    """Der Wortlaut in `ModellFehler` bleibt deutsch, auch wenn die Oberfläche eine andere Sprache hat."""
    from genut.modelle.base import json_aus_text

    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    with pytest.raises(ModellFehler) as e:
        json_aus_text("kein JSON")
    assert str(e.value).startswith("Antwort ist kein gültiges JSON")
    assert "kein gültiges JSON" in str(e.value)   # pipeline.py wiederholt daran die Anfrage
