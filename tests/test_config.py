"""config.toml schreiben: wert_setzen und auswahl_ergaenzen (research.md R11)."""
import os
import tomllib

import pytest

from genut import config

VORLAGE = """\
# Kopfkommentar
[server]
host = "127.0.0.1"   # nur lokal erreichbar
port = 8765

[modell]
standard = "claude_code"   # Kommentar bleibt
auswahl = ["claude_code", "gemini"]   # KIs im Schalter

[claude_code]
befehl = "claude"
modell = ""           # leer = Standard

# Kommentar vor ollama
[ollama]
modell = "gemma3:4b"
"""

ALT_CLAUDE = """\
# gen_Ut – Version: Claude
[server]
port = 8765

[modell]
standard = "claude_code"
auswahl = ["claude_code", "gemini"]   # KIs im Schalter oben rechts

[gemini]
modell = ""
# Schlüssel NICHT hier, sondern in der Datei .env:  GEMINI_API_KEY=…

[funktionen]
lernplan = true   # ausschalten: lernplan = false
pruefung = true   # braucht die Claude-CLI
"""

ALT_GEMINI = """\
# gen_Ut – Version: Gemini
[modell]
standard = "gemini"
auswahl = ["gemini", "claude_code"]   # KIs im Schalter oben rechts

[ollama]
url = "http://localhost:11434"
modell = "gemma3:4b"  # ~4B-Vision-Modell
"""

ALT_LOKAL = """\
# gen_Ut – Version: Lokal (Ollama) – EXPERIMENTELL
[modell]
standard = "ollama"
auswahl = ["ollama", "gemini"]   # KIs im Schalter oben rechts

[pages]
aktiv = false
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    pfad = tmp_path / "config.toml"
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


def schreiben(pfad, text):
    pfad.write_bytes(text.encode("utf-8"))


def lesen(pfad):
    return pfad.read_bytes().decode("utf-8")


def test_zeile_ersetzen_alles_andere_bytegleich(cfg):
    schreiben(cfg, VORLAGE)
    assert config.laden()["ollama"]["modell"] == "gemma3:4b"
    config.wert_setzen("ollama", "modell", "qwen3-vl:8b")
    # nur [ollama] modell, nicht das gleichnamige [claude_code] modell
    assert lesen(cfg) == VORLAGE.replace('modell = "gemma3:4b"', 'modell = "qwen3-vl:8b"')
    assert config.laden()["ollama"]["modell"] == "qwen3-vl:8b"  # Zwischenspeicher geleert


def test_kommentar_hinter_dem_wert_bleibt(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("modell", "standard", "gemini")
    assert lesen(cfg) == VORLAGE.replace('standard = "claude_code"', 'standard = "gemini"')


def test_raute_und_anfuehrungszeichen_im_wert(cfg):
    schreiben(cfg, '[claude_code]\nbefehl = "a # b"  # echt\n')
    wert = 'C:\\x\\"claude" # 1'
    config.wert_setzen("claude_code", "befehl", wert)
    assert lesen(cfg).endswith("  # echt\n")
    assert config.laden()["claude_code"]["befehl"] == wert


def test_zeile_am_ende_des_abschnitts_anlegen(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("claude_code", "neu", "x")
    assert lesen(cfg) == VORLAGE.replace('# leer = Standard\n', '# leer = Standard\nneu = "x"\n')


def test_abschnitt_am_dateiende_anlegen(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("gemini", "modell", "g")
    assert lesen(cfg) == VORLAGE + '\n[gemini]\nmodell = "g"\n'


def test_ohne_zeilenende_und_ohne_datei(cfg):
    config.wert_setzen("modell", "standard", "gemini")
    assert lesen(cfg) == '[modell]\nstandard = "gemini"\n'
    schreiben(cfg, "[modell]")
    config.wert_setzen("modell", "standard", "ollama")
    assert lesen(cfg) == '[modell]\nstandard = "ollama"\n'


def test_windows_zeilenenden_bleiben(cfg):
    text = VORLAGE.replace("\n", "\r\n")
    schreiben(cfg, text)
    config.wert_setzen("modell", "standard", "gemini")
    config.wert_setzen("gemini", "modell", "g")
    assert lesen(cfg) == text.replace('standard = "claude_code"', 'standard = "gemini"') + '\r\n[gemini]\r\nmodell = "g"\r\n'


def test_liste_schreiben_auch_mehrzeilig(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("modell", "auswahl", ["ollama", "gemini"])
    assert lesen(cfg) == VORLAGE.replace('["claude_code", "gemini"]', '["ollama", "gemini"]')
    schreiben(cfg, '[modell]\nauswahl = [\n  "gemini",  # [x]\n]  # Ende\nstandard = "gemini"\n')
    config.wert_setzen("modell", "auswahl", ["gemini", "ollama"])
    assert lesen(cfg) == '[modell]\nauswahl = ["gemini", "ollama"]  # Ende\nstandard = "gemini"\n'


def test_ungueltiges_ergebnis_wird_nicht_geschrieben(cfg):
    text = 'modell = { standard = "gemini" }\n'
    schreiben(cfg, text)
    with pytest.raises(ValueError):
        config.wert_setzen("modell", "standard", "ollama")
    assert lesen(cfg) == text


@pytest.mark.skipif(os.name == "nt", reason="Dateirechte nur unter Unix")
def test_atomar_ohne_reste_und_rechte_bleiben(cfg):
    schreiben(cfg, VORLAGE)
    cfg.chmod(0o644)
    config.wert_setzen("modell", "standard", "gemini")
    assert cfg.stat().st_mode & 0o777 == 0o644
    assert [p.name for p in cfg.parent.iterdir()] == ["config.toml"]


@pytest.mark.parametrize("alt, erwartet", [
    (ALT_CLAUDE, ["claude_code", "gemini", "ollama"]),
    (ALT_GEMINI, ["gemini", "claude_code", "ollama"]),
    (ALT_LOKAL, ["ollama", "gemini", "claude_code"]),
], ids=["claude", "gemini", "lokal"])
def test_auswahl_ergaenzen_alte_versionen(cfg, alt, erwartet):
    schreiben(cfg, alt)
    standard = tomllib.loads(alt)["modell"]["standard"]
    sicherung = cfg.with_name("config.toml.bak")
    assert config.auswahl_ergaenzen() == erwartet[2:]
    assert config.laden()["modell"] == {"standard": standard, "auswahl": erwartet}
    assert lesen(sicherung) == alt

    neu = lesen(cfg)
    sicherung.unlink()
    assert config.auswahl_ergaenzen() == []
    assert lesen(cfg) == neu and not sicherung.exists()


def test_auswahl_ergaenzen_behaelt_fremde_ki(cfg):
    schreiben(cfg, '[modell]\nauswahl = ["openai_kompatibel"]\n')
    config.auswahl_ergaenzen()
    assert config.laden()["modell"]["auswahl"] == ["openai_kompatibel", "claude_code", "gemini", "ollama"]


def test_abgeheftete_ki_kommt_beim_update_nicht_wieder(cfg):
    schreiben(cfg, '[modell]\nstandard = "claude_code"\nauswahl = ["claude_code"]\n'
                   'bekannt = ["claude_code", "gemini", "ollama"]\n')
    assert config.auswahl_ergaenzen() == []
    assert config.laden()["modell"]["auswahl"] == ["claude_code"]


def test_neue_ki_wird_ergaenzt_abgeheftete_nicht(cfg):
    schreiben(cfg, '[modell]\nstandard = "claude_code"\nauswahl = ["claude_code"]\nbekannt = ["claude_code", "gemini"]\n')
    assert config.auswahl_ergaenzen() == ["ollama"]
    assert config.laden()["modell"]["auswahl"] == ["claude_code", "ollama"]
    assert config.laden()["modell"]["bekannt"] == ["claude_code", "gemini", "ollama"]


def test_auswahl_abheften(cfg):
    schreiben(cfg, '[modell]\nauswahl = ["claude_code", "api:x-1"]\n')
    config.auswahl_abheften("api:x-1")
    assert config.laden()["modell"]["auswahl"] == ["claude_code"]
    config.auswahl_abheften("claude_code")   # nie leer
    assert config.laden()["modell"]["auswahl"] == ["claude_code"]


# ---------------------------------------------------------------- API-Profile (009 T004)

def test_punkt_abschnitt_anlegen_und_zweiter_wert_im_selben_abschnitt(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("api.openai-1", "modell", "x")
    assert config.laden()["api"]["openai-1"]["modell"] == "x"
    config.wert_setzen("api.openai-1", "name", "Mein OpenAI")
    text = lesen(cfg)
    assert text.count("[api.openai-1]") == 1
    assert text.startswith(VORLAGE)
    assert config.laden()["api"]["openai-1"] == {"modell": "x", "name": "Mein OpenAI"}
    config.wert_setzen("api.openai-1", "modell", "y")   # ersetzen statt anhängen
    assert config.laden()["api"]["openai-1"]["modell"] == "y"
    assert lesen(cfg).count("modell = ") == VORLAGE.count("modell = ") + 1


def test_zwei_api_profile_nebeneinander(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("api.eigen-1", "url", "http://localhost:1/v1")
    config.wert_setzen("api.eigen-2", "url", "http://localhost:2/v1")
    config.wert_setzen("api.eigen-1", "modell", "a")
    api = config.laden()["api"]
    assert api["eigen-1"] == {"url": "http://localhost:1/v1", "modell": "a"}
    assert api["eigen-2"] == {"url": "http://localhost:2/v1"}


def test_wert_setzen_in_neuer_datei(cfg):
    config.wert_setzen("api.eigen-1", "json_stufe", "1")   # Zeichenkette bleibt Zeichenkette
    assert config.laden()["api"]["eigen-1"]["json_stufe"] == "1"


def test_abschnitt_entfernen_laesst_rest_bytegleich(cfg):
    schreiben(cfg, VORLAGE)
    config.wert_setzen("api.a-1", "name", "A")
    config.wert_setzen("api.b-1", "name", "B")
    config.wert_setzen("api.b-1", "modell", "m")
    config.wert_setzen("ollama", "url", "http://x")
    voll = lesen(cfg)
    config.abschnitt_entfernen("api.a-1")
    assert "a-1" not in lesen(cfg)
    assert config.laden()["api"] == {"b-1": {"name": "B", "modell": "m"}}
    assert lesen(cfg) == voll.replace('[api.a-1]\nname = "A"\n\n', "")
    config.abschnitt_entfernen("api.b-1")   # mittendrin: Kommentar vor [ollama] bleibt
    assert "api" not in config.laden()
    assert lesen(cfg) == VORLAGE.replace('modell = "gemma3:4b"\n', 'modell = "gemma3:4b"\nurl = "http://x"\n')
    assert "# Kommentar vor ollama\n[ollama]" in lesen(cfg)


def test_abschnitt_entfernen_letzter_abschnitt_und_kommentar_davor(cfg):
    schreiben(cfg, "[a]\nx = 1\n\n# Kommentar vor b\n[b]\ny = 2   # bleibt nicht\nz = [\n  1,\n  2,\n]\n")
    config.abschnitt_entfernen("b")
    assert lesen(cfg) == "[a]\nx = 1\n\n# Kommentar vor b\n"   # nur die Tabelle geht, Kommentar und Leerzeile bleiben


def test_abschnitt_entfernen_fehlender_abschnitt_und_fehlende_datei(cfg):
    config.abschnitt_entfernen("api.x")   # keine Datei: nichts tun, keine Datei anlegen
    assert not cfg.exists()
    schreiben(cfg, VORLAGE)
    config.abschnitt_entfernen("api.x")
    assert lesen(cfg) == VORLAGE


def test_abschnitt_entfernen_trifft_nicht_gleichnamigen_praefix(cfg):
    schreiben(cfg, '[api.a-1]\nname = "1"\n\n[api.a-10]\nname = "10"\n')
    config.abschnitt_entfernen("api.a-1")
    assert config.laden()["api"] == {"a-10": {"name": "10"}}


def test_standard_hat_openai_und_anbieter():
    assert config.STANDARD["openai"] == {"base_url": "", "modell": "", "schluessel_datei": ""}
    assert config.STANDARD["funktionen"]["anbieter"] is True


# ---------------------------------------------------------------- Feature 010: bool/int, Neu-Lesen, Lesefehler

def test_bool_und_int_schreiben_und_lesen(cfg):
    text = '[funktionen]\nlernplan = true   # Kommentar\n\n[standards]\nquiz_pro_thema = 5  # Fragen\nkarten = "auto"\n'
    schreiben(cfg, text)
    config.wert_setzen("funktionen", "lernplan", False)
    config.wert_setzen("standards", "quiz_pro_thema", 8)
    assert lesen(cfg) == text.replace("lernplan = true", "lernplan = false").replace("= 5 ", "= 8 ")
    assert config.laden()["funktionen"]["lernplan"] is False
    assert config.laden()["standards"]["quiz_pro_thema"] == 8
    config.wert_setzen("aussehen", "schrift", "gross")  # neuer Abschnitt wird angelegt
    assert tomllib.loads(lesen(cfg))["aussehen"] == {"schrift": "gross"}
    config.wert_setzen("funktionen", "lernplan", True)
    assert config.laden()["funktionen"]["lernplan"] is True


def test_neue_abschnitte_haben_standardwerte(cfg):
    geladen = config.laden()
    assert geladen["aussehen"] == {"schema": "terrakotta", "modus": "auto", "schrift": "normal", "lernseiten": "fach"}
    assert geladen["standards"]["quiz_pro_thema"] == 5 and geladen["standards"]["karten"] == "auto"
    assert geladen["vorgaenge"] == {"geduld": "normal"}


def test_handaenderung_ohne_cache_clear_sichtbar(cfg):
    schreiben(cfg, "[ollama]\nmodell = \"a\"\n")
    assert config.laden()["ollama"]["modell"] == "a"
    schreiben(cfg, "[ollama]\nmodell = \"b\"\n")
    assert config.laden()["ollama"]["modell"] == "b"
    assert config.lesefehler() is None


def test_kaputte_datei_zur_laufzeit_behaelt_alten_stand(cfg):
    schreiben(cfg, "[ollama]\nmodell = \"a\"\n")
    assert config.laden()["ollama"]["modell"] == "a"
    schreiben(cfg, "[ollama]\nmodell = \n")
    assert config.laden()["ollama"]["modell"] == "a"  # alter Stand bleibt
    fehler = config.lesefehler()
    assert fehler and fehler.startswith("Zeile 2, Spalte ")
    schreiben(cfg, "[ollama]\nmodell = \"c\"\n")  # repariert
    assert config.lesefehler() is None
    assert config.laden()["ollama"]["modell"] == "c"


def test_kaputte_datei_beim_ersten_lesen_bleibt_ausnahme(cfg):
    schreiben(cfg, "[ollama\n")
    with pytest.raises(tomllib.TOMLDecodeError):
        config.laden()
    assert config.lesefehler()


def test_zuruecksetzen_stellt_bytes_her(cfg):
    schreiben(cfg, VORLAGE)
    vorher = config.rohbytes()
    config.wert_setzen("ollama", "modell", "x")
    assert lesen(cfg) != VORLAGE
    config.zuruecksetzen(vorher)
    assert config.rohbytes() == vorher == VORLAGE.encode("utf-8")
    assert config.laden()["ollama"]["modell"] == "gemma3:4b"
    config.zuruecksetzen(None)  # Datei hat vorher nicht existiert
    assert not cfg.exists()


def test_versionsvorlage_genut_nennt_die_010_abschnitte_mit_den_standardwerten():
    """010 T036: wer die Datei von Hand bearbeitet, findet [aussehen], [standards] und [vorgaenge] dort (= STANDARD)."""
    import tomllib
    from pathlib import Path
    daten = tomllib.loads((Path(__file__).resolve().parent.parent / "versionen" / "genut.toml").read_text(encoding="utf-8"))
    for abschnitt in ("aussehen", "standards", "vorgaenge"):
        assert daten[abschnitt] == config.STANDARD[abschnitt], abschnitt
