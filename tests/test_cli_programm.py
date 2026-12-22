"""Adapter für die Abo-Programme (`genut/modelle/cli_programm.py`, 009-Nachtrag CLI, T034): ein Adapter für Codex, Grok
und Vibe, gesteuert über die Vorlage. Alle Tests laufen mit dem Fake-Programm (Fixture `fake_cli`), nie mit echten
Programmen und ohne Kontingent."""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import threading
import time
from pathlib import Path

import pytest

from genut.modelle import cli_programm
from genut.modelle.base import ModellFehler
from genut.modelle.cli_programm import CliProgramm, anmeldung, befehl, home_ordner, umgebung
from genut.modelle.cli_vorlagen import vorlage
from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf
from tests.conftest import FIX

NUR_POSIX = pytest.mark.skipif(os.name == "nt", reason="Prozessgruppen-Prüfung nur unter POSIX")
ALLE = ("codex", "grok", "vibe")
ANZEIGE = {"codex": "Mein Codex", "grok": "Mein Grok", "vibe": "Mein Vibe"}
PROGRAMM = {"codex": "Codex", "grok": "Grok", "vibe": "Vibe"}
FOTO = FIX / "fotos" / "001.jpg"
SCHEMA = {"type": "object", "properties": {"zahl": {"type": "integer"}}, "required": ["zahl"]}


def adapter(kennung: str, modell: str = "", **ersatz) -> CliProgramm:
    v = vorlage(kennung)
    if ersatz:
        v = dataclasses.replace(v, **ersatz)
    return CliProgramm(f"cli:{kennung}-1", ANZEIGE[kennung], v, modell)


def prompt_von(aufruf: dict) -> str:
    return aufruf["stdin"] if aufruf["stdin"] is not None else aufruf["prompt_datei"]


def wert(argv: list[str], schalter: str) -> str:
    return argv[argv.index(schalter) + 1]


@pytest.fixture
def fotos(tmp_path) -> list[Path]:
    """Zwei Fotos mit Namen, die nie beim Programm ankommen dürfen (nur Kopien `bild-NN.<endung>`)."""
    ordner = tmp_path / "Meine Fotos"
    ordner.mkdir()
    eins = ordner / "Original Mitschrift.JPG"
    shutil.copy(FOTO, eins)
    zwei = ordner / "zweites-original.png"
    zwei.write_bytes(b"\x89PNG\r\n\x1a\n")
    return [eins, zwei]


def _ist_beendet(pid: int, frist: float = 3.0) -> bool:
    ende = time.monotonic() + frist
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() > ende:
            return False
        time.sleep(0.05)


# ------------------------------------------------------------ Grundfunktion je Vorlage

@pytest.mark.parametrize("kennung", ALLE)
def test_text_und_json_liefern_die_antwort(fake_cli, kennung):
    a = adapter(kennung)
    assert a.name == f"cli:{kennung}-1"
    fake_cli.antwort({"zahl": 50})
    assert a.json("Welche Zahl?", SCHEMA, [FOTO]) == {"zahl": 50}
    fake_cli.antwort("  Hallo Welt\n")
    assert a.text("Sag hallo", []) == "Hallo Welt"


@pytest.mark.parametrize("kennung", ALLE)
def test_text_vor_dem_json_wird_toleriert(fake_cli, kennung):
    fake_cli.setze(modus="text_davor")
    fake_cli.antwort({"zahl": 7})
    assert adapter(kennung).json("x", SCHEMA, [FOTO]) == {"zahl": 7}


@pytest.mark.parametrize("kennung", ALLE)
def test_json_mit_codezaun(fake_cli, kennung):
    fake_cli.antwort('Hier:\n```json\n{"zahl": 3}\n```\nFertig.')
    assert adapter(kennung).json("x", SCHEMA, []) == {"zahl": 3}


@pytest.mark.parametrize("kennung", ALLE)
def test_leere_antwort_ist_ungueltig(fake_cli, kennung):
    fake_cli.antwort("   ")
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).text("x", [])
    assert e.value.art == "antwort_ungueltig"


@pytest.mark.parametrize("kennung", ALLE)
def test_json_muss_ein_objekt_sein(fake_cli, kennung):
    fake_cli.antwort("[1, 2]")
    with pytest.raises(ModellFehler):
        adapter(kennung).json("x", SCHEMA, [])


@pytest.mark.parametrize("kennung", ALLE)
def test_verbrauch_nur_tokens_und_lebenszeichen(fake_cli, kennung):
    fake_cli.setze(dauer=1.6)
    zeichen, verbrauch = [], []
    lf = Lauf(bei_lebenszeichen=zeichen.append, bei_verbrauch=lambda e, a: verbrauch.append((e, a)))
    with mit_lauf(lf):
        assert adapter(kennung).json("x", SCHEMA, [FOTO]) == {"a": 1}
    # Fake: 100 Eingabe + 20 Cache (Vibe: 120 inkl. Cache), 10 Ausgabe; Kosten (total_cost_usd, cost_usd) nie
    assert verbrauch == [(120, 10)]
    assert zeichen and set(zeichen) == {f"{ANZEIGE[kennung]} arbeitet"}


# ------------------------------------------------------------ Arbeitsordner, Prompt, Fotos (FR-063)

@pytest.mark.parametrize("kennung", ALLE)
def test_prompt_nie_in_argv_und_arbeitsordner_nur_mit_kopien(fake_cli, fotos, kennung):
    v = vorlage(kennung)
    assert adapter(kennung).json("{{bild_hinweis}}\nAufgabe GEHEIM-PROMPT-123", SCHEMA, fotos) == {"a": 1}
    aufruf, = fake_cli.aufrufe(kennung)
    argv = " ".join(aufruf["argv"])
    assert "GEHEIM-PROMPT-123" not in argv and "properties" not in argv
    prompt = prompt_von(aufruf)
    assert "GEHEIM-PROMPT-123" in prompt
    # Fotos nur als Kopien in Reihenfolge, die Originale werden nie genannt
    assert "Original" not in prompt and "Original" not in argv and "zweites-original" not in argv
    assert str(fotos[0].parent) not in prompt and str(fotos[0].parent) not in argv
    auftrag = ["schema.json"] if v.schema_weg == "flag" else ["prompt.txt"]
    assert aufruf["dateien"] == sorted(["bild-01.jpg", "bild-02.png", *auftrag])
    if v.prompt_weg == "stdin":
        assert aufruf["prompt_datei"] is None and "prompt.txt" not in argv
    else:
        assert aufruf["stdin"] is None
    if v.schema_weg == "prompt":
        assert "## Antwortformat" in prompt and '"zahl"' in prompt
    else:
        assert "## Antwortformat" not in prompt
    if v.bild_weg == "lesewerkzeug":
        assert "read_file" in prompt and prompt.index("- bild-01.jpg") < prompt.index("- bild-02.png")
    else:
        assert "bild-01.jpg, bild-02.png" in prompt
    # Arbeitsordner = eigener Temp-Ordner, danach weg
    ordner = Path(aufruf["cwd"])
    assert ordner.name.startswith("genut-cli-") and Path(wert(aufruf["argv"], v.ordner_flag)).resolve() == ordner.resolve()
    assert not ordner.exists()


@pytest.mark.parametrize("kennung", ALLE)
def test_jeder_aufruf_hat_einen_neuen_ordner(fake_cli, kennung):
    a = adapter(kennung)
    a.text("x", [])
    a.text("y", [])
    eins, zwei = fake_cli.aufrufe(kennung)
    assert eins["cwd"] != zwei["cwd"] and eins["dateien"] == zwei["dateien"]


@pytest.mark.parametrize("kennung", ALLE)
def test_arbeitsordner_weg_nach_fehler(fake_cli, kennung):
    fake_cli.setze(modus="kaputt", stderr="ERROR: boom")
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).text("x", [FOTO])
    assert "boom" in str(e.value) or "kein JSON" in str(e.value)
    assert str(e.value).startswith(f"{ANZEIGE[kennung]} meldet Fehler")
    aufruf, = fake_cli.aufrufe(kennung)
    assert not Path(aufruf["cwd"]).exists()


def test_fehlertext_ersetzt_die_pfade_des_nutzers(fake_cli):
    fake_cli.setze(modus="kaputt", stderr=f"ERROR: {Path.home()}/geheim/datei.txt kaputt")
    with pytest.raises(ModellFehler) as e:
        adapter("grok").text("x", [])
    assert "~/geheim/datei.txt" in str(e.value) and str(Path.home()) not in str(e.value)


def test_fehlertext_hoechstens_800_zeichen(fake_cli):
    fake_cli.setze(modus="kaputt", stderr="A" * 3000 + "ENDE")
    with pytest.raises(ModellFehler) as e:
        adapter("vibe").text("x", [])
    assert str(e.value).endswith("ENDE") and len(str(e.value)) < 900


# ------------------------------------------------------------ Anmeldung und Fehlerarten (FR-068)

@pytest.mark.parametrize("kennung", ALLE)
def test_nicht_angemeldet_vorab_ohne_hauptaufruf(fake_cli, kennung):
    fake_cli.angemeldet(kennung, False)
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).json("x", SCHEMA, [FOTO])
    assert e.value.art == "nicht_angemeldet" and PROGRAMM[kennung] in str(e.value)
    assert vorlage(kennung).anmelden in str(e.value)
    assert fake_cli.aufrufe() == []


LIMIT_ART = {"codex": "tageslimit", "grok": "tageslimit", "vibe": "zu_viele_anfragen"}   # Vibe: „Rate limit exceeded“


@pytest.mark.parametrize("kennung", ALLE)
@pytest.mark.parametrize("modus", ["limit", "ueberlastet", "nicht_angemeldet"])
def test_fehlerarten(fake_cli, kennung, modus):
    fake_cli.setze(modus=modus)
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).text("x", [FOTO])
    erwartet = {"limit": LIMIT_ART[kennung], "ueberlastet": "ueberlastet", "nicht_angemeldet": "nicht_angemeldet"}
    assert e.value.art == erwartet[modus]
    assert PROGRAMM[kennung] in str(e.value)
    if modus == "nicht_angemeldet":
        assert vorlage(kennung).anmelden in str(e.value)


@pytest.mark.parametrize("kennung", ALLE)
def test_zeitlimit_beendet_den_prozessbaum(fake_cli, monkeypatch, kennung):
    monkeypatch.setattr(cli_programm, "ZEITLIMIT", 1)
    fake_cli.setze(modus="langsam")
    start = time.monotonic()
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).text("x", [FOTO])
    assert e.value.art == "zeit" and time.monotonic() - start < 10
    aufruf, = fake_cli.aufrufe(kennung)
    assert not Path(aufruf["cwd"]).exists()
    if os.name != "nt":
        assert _ist_beendet(aufruf["pid"]) and all(_ist_beendet(p) for p in fake_cli.kind_pids())


@NUR_POSIX
@pytest.mark.parametrize("kennung", ALLE)
def test_abbruch_beendet_prozessbaum(fake_cli, kennung):
    """FR-069: Abbruch aus einem zweiten Thread → Abgebrochen in < 5 s, Programm und Kindprozess beendet, Ordner weg."""
    fake_cli.setze(modus="langsam")
    lf = Lauf()
    zeit = {}

    def abbrechen():
        ende = time.monotonic() + 10
        while not fake_cli.kind_pids() and time.monotonic() < ende:
            time.sleep(0.02)
        time.sleep(0.5)
        zeit["abbruch"] = time.monotonic()
        lf.abbruch.set()

    t = threading.Thread(target=abbrechen)
    t.start()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        adapter(kennung).json("x", SCHEMA, [FOTO])
    t.join()
    assert time.monotonic() - zeit["abbruch"] < 5
    aufruf, = fake_cli.aufrufe(kennung)
    assert _ist_beendet(aufruf["pid"], 0)
    assert fake_cli.kind_pids() and all(_ist_beendet(p) for p in fake_cli.kind_pids())
    assert not Path(aufruf["cwd"]).exists()


def test_abbruch_vor_dem_start(fake_cli):
    lf = Lauf()
    lf.abbruch.set()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        adapter("grok").text("x", [])
    assert fake_cli.aufrufe() == []


@pytest.mark.parametrize("kennung", ALLE)
def test_argument_fehler_des_programms(fake_cli, kennung):
    v = vorlage(kennung)
    with pytest.raises(ModellFehler) as e:
        adapter(kennung, argumente=v.argumente + ("--gibt-es-nicht",)).text("x", [])
    assert str(e.value) == ("Das Programm hat genuts Aufruf nicht verstanden (vielleicht eine neue Version). "
                            "Bitte melde das.")
    assert e.value.art is None


@pytest.mark.parametrize("kennung", ALLE)
def test_programm_fehlt(fake_cli, monkeypatch, tmp_path, kennung):
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))   # kein Fake, kein echtes Programm; HOME zeigt in den Temp-Ordner
    assert befehl(vorlage(kennung)) is None
    with pytest.raises(ModellFehler) as e:
        adapter(kennung).text("x", [])
    assert e.value.art == "programm_fehlt" and PROGRAMM[kennung] in str(e.value)


def test_programm_in_bekanntem_ort(fake_cli, monkeypatch, tmp_path):
    """Nicht im Suchpfad, aber in einem Ort der Vorlage (`~/.local/bin`): gefunden."""
    lokal = fake_cli.home / ".local" / "bin"
    lokal.mkdir(parents=True)
    for name in ("grok", "grok.cmd"):
        if (fake_cli.bin / name).exists():
            shutil.copy(fake_cli.bin / name, lokal / name)
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))   # weder Fake noch ein echtes grok im Suchpfad
    assert befehl(vorlage("grok")) == str(lokal / ("grok.cmd" if os.name == "nt" else "grok"))
    assert adapter("grok").text("x", []) == '{"a": 1}'


# ------------------------------------------------------------ Befehlszeile je Vorlage

def test_codex_grundaufruf(fake_cli, fotos):
    adapter("codex").json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe("codex")
    argv, ordner = aufruf["argv"], aufruf["cwd"]
    v = vorlage("codex")
    assert argv[:len(v.argumente)] == list(v.argumente)
    # `-i` schluckt alle folgenden Werte: die Bildpaare stehen vor `-C <ordner> -`, `-` ganz am Ende
    assert argv[-5:] == ["-i", "bild-02.png", "-C", ordner, "-"] and argv[-7:-5] == ["-i", "bild-01.jpg"]
    assert wert(argv, "-o") == str(Path(ordner) / "antwort.txt")
    assert wert(argv, "--output-schema") == str(Path(ordner) / "schema.json")
    abgeschaltet = [argv[i + 1] for i, a in enumerate(argv) if a == "--disable"]
    assert set(v.features_aus) <= set(abgeschaltet) and "multi_agent" in abgeschaltet
    assert "-m" not in argv and "--max-turns" not in argv


def test_grok_grundaufruf(fake_cli, fotos):
    adapter("grok").json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe("grok")
    argv, ordner = aufruf["argv"], aufruf["cwd"]
    assert wert(argv, "--prompt-file") == str(Path(ordner) / "prompt.txt")
    assert argv[-2:] == ["--cwd", ordner] and wert(argv, "--max-turns") == "4"     # 2 Fotos + 2
    assert wert(argv, "--tools") == "read_file"
    assert "-p" not in argv and "--json-schema" not in argv and "-m" not in argv


def test_vibe_grundaufruf(fake_cli, fotos):
    adapter("vibe").json("x", SCHEMA, fotos)
    aufruf, = fake_cli.aufrufe("vibe")
    argv, ordner = aufruf["argv"], aufruf["cwd"]
    assert wert(argv, "--prompt-file") == str(Path(ordner) / "prompt.txt")
    assert wert(argv, "--output-dir") == str(Path(ordner) / "export")
    assert argv[-2:] == ["--workdir", ordner] and wert(argv, "--max-turns") == "4"
    assert wert(argv, "--enabled-tools") == "read_file" and "--model" not in argv


@pytest.mark.parametrize("kennung", ALLE)
def test_runden_ohne_fotos(fake_cli, kennung):
    adapter(kennung).text("x", [])
    argv = fake_cli.aufrufe(kennung)[0]["argv"]
    if vorlage(kennung).runden_flag:
        assert wert(argv, "--max-turns") == "2"
    assert "-i" not in argv


@pytest.mark.parametrize("kennung, flag", [("codex", "-m"), ("grok", "-m"), ("vibe", "--model")])
def test_modell_nur_wenn_angegeben(fake_cli, kennung, flag):
    adapter(kennung).text("x", [])
    adapter(kennung, modell="mein-modell").text("x", [])
    ohne, mit = fake_cli.aufrufe(kennung)
    assert flag not in ohne["argv"] and wert(mit["argv"], flag) == "mein-modell"


# ------------------------------------------------------------ Umgebung (FR-064)

@pytest.mark.parametrize("kennung", ALLE)
def test_umgebung_ohne_schluessel_und_genut_variablen(fake_cli, monkeypatch, kennung):
    for name in ("GENUT_PROJEKTE_X", "GEMINI_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY",
                 "ANTHROPIC_API_KEY", "CODEX_API_KEY"):
        monkeypatch.setenv(name, "geheim")
    adapter(kennung).text("x", [])
    env = fake_cli.aufrufe(kennung)[0]["umgebung"]
    assert not any(k.startswith("GENUT_") for k in env)
    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY",
                 "CODEX_API_KEY"):
        assert name not in env
    assert env["HOME"] == str(fake_cli.home) and env[f"{kennung.upper()}_HOME"] == os.environ[f"{kennung.upper()}_HOME"]


def test_umgebung_helfer(monkeypatch):
    monkeypatch.setenv("GENUT_X", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "geheim")
    monkeypatch.setenv("HOME", "/home/jemand")
    env = umgebung(vorlage("grok"))
    assert "GENUT_X" not in env and "OPENAI_API_KEY" not in env and env["HOME"] == "/home/jemand"
    assert env["GROK_CODEX_HOOKS_ENABLED"] == "0"
    assert os.environ["GENUT_X"] == "1"   # nur eine Kopie


def test_home_ordner(monkeypatch, tmp_path):
    monkeypatch.setenv("VIBE_HOME", str(tmp_path / "vibe"))
    assert home_ordner(vorlage("vibe")) == tmp_path / "vibe"
    monkeypatch.delenv("VIBE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert home_ordner(vorlage("vibe")) == tmp_path / ".vibe"


# ------------------------------------------------------------ Codex: Schema-Rückfall, Features, Warndatei

def test_codex_schema_rueckfall_einmal_und_gemerkt(fake_cli):
    fake_cli.setze(modus="schema_abgelehnt")
    fake_cli.antwort({"zahl": 5})
    a = adapter("codex")
    assert a.json("Aufgabe", SCHEMA, [FOTO]) == {"zahl": 5}
    erster, zweiter = fake_cli.aufrufe("codex")
    assert "--output-schema" in erster["argv"] and "## Antwortformat" not in erster["stdin"]
    assert "--output-schema" not in zweiter["argv"] and "## Antwortformat" in zweiter["stdin"]
    assert "schema.json" not in zweiter["dateien"]
    # Dieselbe Instanz lässt das Flag gleich weg
    assert a.json("Aufgabe", SCHEMA, [FOTO]) == {"zahl": 5}
    dritter = fake_cli.aufrufe("codex")[2]
    assert "--output-schema" not in dritter["argv"] and len(fake_cli.aufrufe("codex")) == 3


def test_codex_anderer_fehler_ohne_rueckfall(fake_cli):
    fake_cli.setze(modus="limit")
    with pytest.raises(ModellFehler) as e:
        adapter("codex").json("x", SCHEMA, [])
    assert e.value.art == "tageslimit" and len(fake_cli.aufrufe("codex")) == 1


def test_codex_pflicht_feature_fehlt(fake_cli):
    fake_cli.setze(features_fehlen="shell_tool")
    with pytest.raises(ModellFehler) as e:
        adapter("codex").text("x", [])
    assert "Codex" in str(e.value) and "shell_tool" in str(e.value) and e.value.art is None
    assert fake_cli.aufrufe() == []


def test_codex_optionales_feature_fehlt(fake_cli):
    fake_cli.setze(features_fehlen="multi_agent,in_app_voice")
    assert adapter("codex").text("x", []) == '{"a": 1}'
    argv = fake_cli.aufrufe("codex")[0]["argv"]
    abgeschaltet = [argv[i + 1] for i, a in enumerate(argv) if a == "--disable"]
    assert "multi_agent" not in abgeschaltet and "in_app_voice" not in abgeschaltet and "shell_tool" in abgeschaltet


def test_codex_warndatei_aendert_nichts(fake_cli):
    codex_home = Path(os.environ["CODEX_HOME"])
    codex_home.mkdir(parents=True, exist_ok=True)
    (codex_home / "AGENTS.md").write_text("Sei freundlich.", encoding="utf-8")
    assert adapter("codex").text("x", []) == '{"a": 1}'


def test_vorab_einmal_je_instanz(fake_cli, monkeypatch):
    echt = cli_programm.prozess.ausfuehren
    befehle = []

    def merken(cmd, *args, **kwargs):
        befehle.append(cmd[1:3])
        return echt(cmd, *args, **kwargs)

    monkeypatch.setattr(cli_programm.prozess, "ausfuehren", merken)
    a = adapter("codex")
    a.vorab()
    a.text("x", [])
    a.text("y", [])
    assert befehle.count(["login", "status"]) == 1 and befehle.count(["features", "list"]) == 1
    assert len(fake_cli.aufrufe("codex")) == 2


# ------------------------------------------------------------ Grok und Vibe: Abschottung

def test_grok_inspect_mit_aktiven_hooks_bricht_vorher_ab(fake_cli):
    fake_cli.setze(modus="hooks_aktiv")
    with pytest.raises(ModellFehler) as e:
        adapter("grok").json("x", SCHEMA, [FOTO])
    assert "Grok" in str(e.value) and "nicht abschalten" in str(e.value) and e.value.art is None
    assert fake_cli.aufrufe() == []


def test_grok_inspect_unlesbar_bricht_ab(fake_cli, monkeypatch):
    echt = cli_programm.prozess.ausfuehren

    def kaputt(cmd, *args, **kwargs):
        if "inspect" in cmd:
            return "kein json", "", 0
        return echt(cmd, *args, **kwargs)

    monkeypatch.setattr(cli_programm.prozess, "ausfuehren", kaputt)
    with pytest.raises(ModellFehler, match="nicht abschalten"):
        adapter("grok").vorab()


def test_grok_umgebung_schaltet_fremdes_ab(fake_cli):
    adapter("grok").json("x", SCHEMA, [FOTO])
    env = fake_cli.aufrufe("grok")[0]["umgebung"]
    schalter = {k: v for k, v in env.items() if k.startswith("GROK_") and k.endswith("_ENABLED")}
    assert len(schalter) == 18 and set(schalter.values()) == {"0"}


def test_vibe_hooks_datei_bricht_vorher_ab(fake_cli):
    vibe_home = Path(os.environ["VIBE_HOME"])
    (vibe_home / "hooks.toml").write_text("", encoding="utf-8")
    with pytest.raises(ModellFehler) as e:
        adapter("vibe").text("x", [])
    assert str(e.value) == vorlage("vibe").sperrhinweis and e.value.art is None
    assert fake_cli.aufrufe() == []


def test_vibe_umgebung(fake_cli):
    adapter("vibe").text("x", [])
    env = fake_cli.aufrufe("vibe")[0]["umgebung"]
    assert env["VIBE_ENABLE_MCP"] == "false" and env["VIBE_INCLUDE_PROJECT_CONTEXT"] == "false"


def test_vibe_fehler_aus_dem_export(fake_cli):
    fake_cli.setze(modus="ueberlastet")
    with pytest.raises(ModellFehler) as e:
        adapter("vibe").text("x", [])
    assert "overloaded" in str(e.value)


# ------------------------------------------------------------ Anmeldung einzeln (R-C4)

def test_anmeldung_codex(fake_cli, monkeypatch):
    v = vorlage("codex")
    assert anmeldung(v, befehl(v)) == "ja"
    fake_cli.angemeldet("codex", False)
    assert anmeldung(v, befehl(v)) == "nein"
    fake_cli.angemeldet("codex", True)
    monkeypatch.setattr(cli_programm.prozess, "ausfuehren", lambda *a, **k: ("Irgendwas anderes", "", 0))
    assert anmeldung(v, befehl(v)) == "unbekannt"
    monkeypatch.setattr(cli_programm.prozess, "ausfuehren", lambda *a, **k: ("Not logged in", "", 0))
    assert anmeldung(v, befehl(v)) == "nein"


def test_anmeldung_codex_ohne_programm(fake_cli):
    assert anmeldung(vorlage("codex"), None) == "nein"


@pytest.mark.parametrize("kennung", ["grok", "vibe"])
def test_anmeldung_nur_ueber_vorhandensein(fake_cli, monkeypatch, kennung):
    v = vorlage(kennung)
    datei = home_ordner(v) / ("auth.json" if kennung == "grok" else "auth_mechanism.json")
    datei.write_text("GEHEIM", encoding="utf-8")
    gelesen = []
    echt_lesen = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: gelesen.append(self) or echt_lesen(self, *a, **k))
    assert anmeldung(v, befehl(v)) == "unbekannt"
    assert datei not in gelesen   # nie gelesen
    fake_cli.angemeldet(kennung, False)
    assert anmeldung(v, befehl(v)) == "nein"


def test_anmeldung_vibe_andere_datei(fake_cli):
    v = vorlage("vibe")
    fake_cli.angemeldet("vibe", False)
    (home_ordner(v) / "oidc_tokens.json").write_text("{}", encoding="utf-8")
    assert anmeldung(v, befehl(v)) == "unbekannt"
