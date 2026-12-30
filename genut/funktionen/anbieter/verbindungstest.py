"""Verbindungstest für neue API-Profile (specs/009-weitere-anbieter-api/research.md R7, data-model „Einrichtungstest“,
contracts/api.md `/api/anbieter/test…`).

Ein Test prüft mit demselben Adapter, den die Pipeline nutzt, drei Punkte nacheinander: Text → Bild (Zufallszahl auf
einem Testbild) → strukturierte Antwort (`TEST_SCHEMA`). Er läuft in einem eigenen Thread mit eigenem `Lauf`
(abbrechbar, 008), jeder Punkt hat eine Obergrenze von `PUNKT_LIMIT_S`. Nach dem ersten Fehler ist Schluss.

Aufträge liegen nur im Arbeitsspeicher, höchstens einer läuft gleichzeitig. Der Schlüssel steht nie in `zustand()`
oder einem Grund; `entnehmen()` gibt ihn genau einmal heraus (Speichern, T011) und vergisst ihn dann. Beendete Aufträge
verfallen nach `VERFALL_S`, ein nicht entnommener Schlüssel wird dabei verworfen.

Für Abo-Programme (009-Nachtrag CLI, R-C7) gibt es `starten_cli`: Punkte `programm` (lokal: gefunden, Abschottung,
Anmeldung), `bild` und `json` – das Programm wird nur einmal gerufen, mit demselben Adapter wie die Pipeline
(`json(PROMPT_ZAHL, ZAHL_SCHEMA, [Testbild])`); die Antwort entscheidet über `bild` (Zahl stimmt) und `json` (Form).

Testhaken: `_jetzt` (Uhr für den Verfall), `_zufallszahl`, `PUNKT_LIMIT_S`, `CLI_LIMIT_S`.
"""
from __future__ import annotations

import secrets
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ConfigDict, ValidationError

from ... import fehlertexte
from ...modelle import anbieter_vorlagen, api_profile, cli_programm, cli_vorlagen
from ...modelle.base import ModellFehler
from ...modelle.lauf import Abgebrochen, Lauf, mit_lauf
from ...modelle.openai_kompatibel import OpenAIKompatibel
from .fehler import Fehler  # noqa: F401  (gemeinsame Ausnahme der Modul-Logik)
from ...sprache import roh, tx

PUNKT_LIMIT_S = 120.0   # s je Prüfpunkt
CLI_LIMIT_S = 300.0     # s je Prüfpunkt bei Abo-Programmen (sie brauchen länger)
VERFALL_S = 600.0       # s nach dem Ende, dann ist der Auftrag weg

GRUND_BILD = (tx("Dieses Modell kann keine Bilder lesen. genUt braucht das, um deine Fotos abzuschreiben. "
                 "Wähle ein anderes Modell."))
GRUND_JSON = tx("Dieses Modell liefert die Inhalte nicht im nötigen Format. Wähle ein anderes Modell.")
GRUND_ZEIT = tx("Das Modell hat zu lange gebraucht. Wähle ein anderes Modell.")

PROMPT_TEXT = "Antworte nur mit dem Wort OK."
PROMPT_BILD = "Welche Zahl steht auf dem Bild? Antworte nur mit der Zahl."
PROMPT_JSON = ("Das ist ein Test. Gib ein Objekt zurück mit: antwort = \"ok\", art = \"a\", liste = eine Liste mit "
               "genau einem Eintrag (name = \"x\", wert = 1) und optional = null.")

PUNKTE = ("text", "bild", "json")
CLI_PUNKTE = ("programm", "bild", "json")

PROMPT_ZAHL = ("Das ist ein Test. Schau dir das Bild an. Welche Zahl steht darauf? "
               "Antworte nur mit einem JSON-Objekt mit dem Feld zahl (eine ganze Zahl).")
ZAHL_SCHEMA: dict = {"type": "object", "properties": {"zahl": {"type": "integer"}}, "required": ["zahl"],
                     "additionalProperties": False}
_KEIN_JSON = "Antwort ist kein gültiges JSON"   # Text von `base.json_aus_text`

# Enthält die Bauteile von `ki_schema()`: Objekt, Pflichtfeld, enum, Liste von Objekten, anyOf mit null.
TEST_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "antwort": {"type": "string"},
        "art": {"type": "string", "enum": ["a", "b"]},
        "liste": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "wert": {"type": "integer"}},
                "required": ["name", "wert"],
                "additionalProperties": False,
            },
        },
        "optional": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["antwort", "art", "liste"],
    "additionalProperties": False,
}


class _TestEintrag(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    wert: int


class TestAntwort(BaseModel):
    """Pydantic-Gegenstück zu `TEST_SCHEMA`."""
    model_config = ConfigDict(extra="forbid")
    antwort: str
    art: Literal["a", "b"]
    liste: list[_TestEintrag]
    optional: str | None = None


class _PunktFehler(Exception):
    """Ein Prüfpunkt ist nicht bestanden; `grund` ist der feste Text für die Oberfläche."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


# ---------------------------------------------------------------- Testhaken


def _jetzt() -> float:
    return time.monotonic()


def _zufallszahl() -> int:
    """Zweistellige Zufallszahl (10–99): ein Modell ohne Bildverständnis kann sie nicht erraten."""
    return 10 + secrets.randbelow(90)


# ---------------------------------------------------------------- Aufträge


@dataclass
class _Punkt:
    name: str
    zustand: str = "wartet"   # wartet | laeuft | ok | fehler
    grund: str | None = None
    dauer_s: float | None = None


@dataclass
class _Test:
    id: str
    vorlage: str
    url: str
    modell: str
    schluessel: str | None          # neu eingegebener Schlüssel (None: keiner bzw. der gespeicherte des Ziels)
    ziel: str | None
    vorschlag_name: str
    anbieter: str                   # Anbietername für Fehlertitel („OpenAI“)
    lauf: Lauf = field(default_factory=Lauf)
    punkte: list[_Punkt] = field(default_factory=lambda: [_Punkt(n) for n in PUNKTE])
    zustand: str = "laeuft"         # laeuft | bestanden | durchgefallen | abgebrochen
    json_stufe: int | None = None
    entnommen: bool = False
    ende: float | None = None       # `_jetzt()` beim Ende
    getestet: str | None = None     # ISO-Zeit des Endes
    test_schluessel: str | None = None   # tatsächlich benutzter Schlüssel, nur während des Laufs
    aktiv: int | None = None        # Index des laufenden Punkts
    zeit_um: bool = False           # Obergrenze des aktiven Punkts erreicht
    nutzer_abbruch: bool = False
    thread: threading.Thread | None = None
    art: str = "api"                # api | cli


_sperre = threading.Lock()
_tests: dict[str, _Test] = {}


def _aufraeumen() -> None:
    """Vergisst Aufträge `VERFALL_S` nach ihrem Ende (Schlüssel vorher verworfen). Nur mit `_sperre` aufrufen."""
    jetzt = _jetzt()
    for kennung in [k for k, t in _tests.items() if t.ende is not None and jetzt - t.ende >= VERFALL_S]:
        t = _tests.pop(kennung)
        t.schluessel = t.test_schluessel = None


def _sicht(t: _Test) -> dict:
    """Zustand für die Oberfläche, ohne Schlüssel. Nur mit `_sperre` aufrufen."""
    return {
        "test": t.id,
        "zustand": t.zustand,
        "punkte": [{"name": p.name, "zustand": p.zustand, "grund": p.grund, "dauer_s": p.dauer_s}
                   for p in t.punkte],
        "vorschlag_name": t.vorschlag_name,
        "json_stufe": t.json_stufe,
    }


def _anbieter_name(name: str) -> str:
    """„OpenAI (ChatGPT)“ → „OpenAI“, „LM Studio (lokal)“ → „LM Studio“."""
    return name.split(" (")[0].strip()


def vergessen() -> None:
    """Nur für Tests: alle Aufträge vergessen."""
    with _sperre:
        for t in _tests.values():
            t.schluessel = t.test_schluessel = None
        _tests.clear()


# ---------------------------------------------------------------- Schnittstelle


def gespeicherter_schluessel(ziel: str, vorlage: str, url: str) -> str | None:
    """Der gespeicherte Schlüssel des API-Profils `ziel`, aber nur für dessen eigene Vorlage und Adresse,
    sonst `Fehler(400)`."""
    schluessel = api_profile.schluessel(ziel) or None
    if schluessel is None:
        return None
    profil = api_profile.holen(ziel)
    if profil is None or profil.vorlage != vorlage or not api_profile.gleiche_adresse(profil.url, url):
        raise Fehler(400, tx("Die Adresse ist neu. Bitte gib den Schlüssel noch einmal ein"))
    return schluessel


def starten(vorlage: str, url: str, modell: str, schluessel: str | None, ziel: str | None = None) -> str:
    """Startet einen Verbindungstest und liefert seine Kennung (`at-<16 Hex>`).

    `url` ist die fertige Basis-Adresse. Ohne `schluessel` und mit `ziel` wird der gespeicherte Schlüssel des
    API-Profils `ziel` benutzt. `Fehler(409)`, wenn schon ein Test läuft."""
    v = anbieter_vorlagen.vorlage(vorlage)
    neu = schluessel.strip() if isinstance(schluessel, str) and schluessel.strip() else None
    benutzt = neu
    if benutzt is None and ziel:
        benutzt = gespeicherter_schluessel(ziel, v.kennung, url)
    anbieter = _anbieter_name(v.name)
    with _sperre:
        _aufraeumen()
        if any(t.zustand == "laeuft" for t in _tests.values()):
            raise Fehler(409, tx("Es läuft schon ein Verbindungstest"))
        kennung = "at-" + secrets.token_hex(8)
        t = _Test(id=kennung, vorlage=v.kennung, url=url.rstrip("/"), modell=modell, schluessel=neu, ziel=ziel,
                  vorschlag_name=f"{anbieter} {modell}", anbieter=anbieter, test_schluessel=benutzt)
        adapter = OpenAIKompatibel("api:test", "Test", t.url, modell, lambda: t.test_schluessel,
                                   max_bilder=v.max_bilder, lokal=v.lokal, beispiele=v.beispiele,
                                   schluessel_pflicht=False)
        t.thread = threading.Thread(target=_lauf, args=(t, adapter), daemon=True, name=f"verbindungstest-{kennung}")
        _tests[kennung] = t
        t.thread.start()
    return kennung


def starten_cli(vorlage: str, modell: str, ziel: str | None = None) -> str:
    """Startet einen Verbindungstest für ein Abo-Programm (`cli_vorlagen`) und liefert seine Kennung.

    `modell` darf leer sein (Standard des Programms). `ziel` ist die Kennung des CLI-Profils, dessen Modell gewechselt
    wird. `Fehler(409)`, wenn schon ein Test läuft."""
    v = cli_vorlagen.vorlage(vorlage)
    anbieter = _anbieter_name(v.name)
    adapter = cli_programm.CliProgramm("cli:test", anbieter, v, modell)
    with _sperre:
        _aufraeumen()
        if any(t.zustand == "laeuft" for t in _tests.values()):
            raise Fehler(409, tx("Es läuft schon ein Verbindungstest"))
        kennung = "at-" + secrets.token_hex(8)
        t = _Test(id=kennung, vorlage=v.kennung, url="", modell=modell, schluessel=None, ziel=ziel,
                  vorschlag_name=f"{anbieter} {modell}".strip(), anbieter=anbieter, art="cli",
                  punkte=[_Punkt(n) for n in CLI_PUNKTE])
        t.thread = threading.Thread(target=_lauf_cli, args=(t, adapter), daemon=True,
                                    name=f"verbindungstest-{kennung}")
        _tests[kennung] = t
        t.thread.start()
    return kennung


def zustand(kennung: str) -> dict | None:
    """Zustand nach contracts/api.md (ohne Schlüssel); None bei unbekannter oder verfallener Kennung."""
    with _sperre:
        _aufraeumen()
        t = _tests.get(kennung)
        return _sicht(t) if t else None


def ziel_von(kennung: str) -> str | None:
    """Das API-Profil, für das der Test gestartet wurde (Kennung), sonst None. Verbraucht den Test nicht."""
    with _sperre:
        _aufraeumen()
        t = _tests.get(kennung)
        return t.ziel if t else None


def art_von(kennung: str) -> str | None:
    """`api` oder `cli`, je nachdem, wofür der Test gestartet wurde; None bei unbekannter oder verfallener Kennung."""
    with _sperre:
        _aufraeumen()
        t = _tests.get(kennung)
        return t.art if t else None


def abbrechen(kennung: str) -> dict | None:
    """Bricht einen laufenden Test ab (idempotent). Der Zustand wird `abgebrochen`, sobald der Thread endet."""
    with _sperre:
        _aufraeumen()
        t = _tests.get(kennung)
        if t is None:
            return None
        if t.zustand == "laeuft":
            t.nutzer_abbruch = True
            t.lauf.abbruch.set()
        return _sicht(t)


def entnehmen(kennung: str) -> dict | None:
    """Die getesteten Werte eines bestandenen Tests, genau einmal (danach ist der Schlüssel aus dem Speicher weg).

    `schluessel` ist der neu eingegebene Schlüssel bzw. None, wenn keiner eingegeben wurde (dann galt der gespeicherte
    Schlüssel von `ziel` oder der Anbieter braucht keinen)."""
    with _sperre:
        _aufraeumen()
        t = _tests.get(kennung)
        if t is None or t.zustand != "bestanden" or t.entnommen:
            return None
        werte = {"art": t.art, "vorlage": t.vorlage, "url": t.url, "modell": t.modell, "schluessel": t.schluessel,
                 "ziel": t.ziel, "json_stufe": t.json_stufe, "vorschlag_name": t.vorschlag_name,
                 "getestet": t.getestet}
        t.entnommen = True
        t.schluessel = t.test_schluessel = None
        return werte


# ---------------------------------------------------------------- Testbild


def testbild(zahl: int) -> Path:
    """400×200-JPEG, weiß, die Zahl schwarz in der Mitte; liegt in einem eigenen Temp-Ordner (Aufrufer löscht ihn)."""
    ordner = Path(tempfile.mkdtemp(prefix="genut-test-"))
    bild = Image.new("RGB", (400, 200), "white")
    schrift = ImageFont.load_default(size=120)
    ImageDraw.Draw(bild).text((200, 100), str(zahl), fill="black", font=schrift, anchor="mm")
    pfad = ordner / "bild.jpg"
    bild.save(pfad, "JPEG", quality=90)
    return pfad


# ---------------------------------------------------------------- Ablauf im Thread (Abo-Programm)


def _pruefe_programm(adapter: cli_programm.CliProgramm) -> None:
    """Lokal und ohne Kontingent: Programm gefunden, Abschottung möglich, Anmeldung nicht `nein`."""
    try:
        adapter.vorab()
    except ModellFehler as e:
        if e.art is None:   # genuts eigener Text zur Abschottung (nennt nie einen Pfad oder einen Schlüssel)
            raise _PunktFehler(roh(e)) from None
        raise


def _pruefe_bild_cli(adapter: cli_programm.CliProgramm, ergebnis: dict) -> None:
    """Der einzige Aufruf: das Testbild lesen und die Zahl als JSON liefern. Fehlt das JSON, hat das Programm zwar
    geantwortet: `bild` gilt dann als bestanden und `json` fällt durch (`ergebnis["json"]`)."""
    zahl = _zufallszahl()
    pfad = testbild(zahl)
    try:
        try:
            antwort = adapter.json(PROMPT_ZAHL, ZAHL_SCHEMA, [pfad])
        except ModellFehler as e:
            if e.art == "antwort_ungueltig" or (e.art is None and str(e).startswith(_KEIN_JSON)):
                ergebnis["json"] = GRUND_JSON
                return
            raise
    finally:
        shutil.rmtree(pfad.parent, ignore_errors=True)
    gelesen = antwort.get("zahl") if isinstance(antwort, dict) else None
    if isinstance(gelesen, str) and gelesen.strip().isdigit():
        gelesen = int(gelesen.strip())
    if not isinstance(gelesen, int) or isinstance(gelesen, bool):
        ergebnis["json"] = GRUND_JSON
        return
    if gelesen != zahl:
        raise _PunktFehler(GRUND_BILD)


def _lauf_cli(t: _Test, adapter: cli_programm.CliProgramm) -> None:
    ergebnis: dict = {}

    def json_pruefen() -> None:
        if "json" in ergebnis:
            raise _PunktFehler(ergebnis["json"])

    _ablauf(t, [lambda: _pruefe_programm(adapter), lambda: _pruefe_bild_cli(adapter, ergebnis), json_pruefen],
            lambda: None, CLI_LIMIT_S)


# ---------------------------------------------------------------- Ablauf im Thread (API)


def _titel(t: _Test, exc: BaseException) -> str:
    """Verständlicher Titel zu einem Fehler; nie der Originaltext und nie der Schlüssel."""
    if isinstance(exc, ModellFehler) and exc.art != "eingabe":
        titel = fehlertexte.einordnen(exc, t.anbieter).titel
    else:   # „eingabe“ und fremde Ausnahmen übernehmen sonst den Originaltext
        titel = fehlertexte.einordnen(ModellFehler("", art="unbekannt"), t.anbieter).titel
    for geheim in (t.test_schluessel, t.schluessel):
        if geheim and len(geheim) >= 4:
            titel = titel.replace(geheim, "***")
    return titel


def _pruefe_text(adapter: OpenAIKompatibel) -> None:
    antwort = adapter.text(PROMPT_TEXT, [])
    if "ok" not in antwort.lower():
        raise ModellFehler(tx("Antwort ohne OK"), art="antwort_ungueltig")


def _pruefe_bild(adapter: OpenAIKompatibel) -> None:
    zahl = _zufallszahl()
    pfad = testbild(zahl)
    try:
        try:
            antwort = adapter.text(PROMPT_BILD, [pfad])
        except ModellFehler as e:
            if e.art == "eingabe":
                raise _PunktFehler(GRUND_BILD) from None
            raise
        if str(zahl) not in antwort:
            raise _PunktFehler(GRUND_BILD)
    finally:
        shutil.rmtree(pfad.parent, ignore_errors=True)


def _pruefe_json(adapter: OpenAIKompatibel) -> None:
    try:
        ergebnis = adapter.json(PROMPT_JSON, TEST_SCHEMA, [])
        TestAntwort.model_validate(ergebnis)
    except ValidationError:
        raise _PunktFehler(GRUND_JSON) from None
    except ModellFehler as e:
        if e.art in (None, "antwort_ungueltig"):
            raise _PunktFehler(GRUND_JSON) from None
        raise


def _zeit_um(t: _Test, index: int) -> None:
    """Timer-Ziel: Obergrenze des Punkts erreicht → Lauf abbrechen (wird als Zeitüberschreitung gewertet)."""
    with _sperre:
        if t.aktiv == index and t.zustand == "laeuft":
            t.zeit_um = True
            t.lauf.abbruch.set()


def _punkt(t: _Test, index: int, pruefen: Callable[[], None], limit: float | None = None) -> bool:
    """Führt einen Prüfpunkt aus; False, wenn er nicht bestanden ist. `Abgebrochen` geht unverändert durch."""
    with _sperre:
        t.aktiv = index
        t.punkte[index].zustand = "laeuft"
    timer = threading.Timer(PUNKT_LIMIT_S if limit is None else limit, _zeit_um, args=(t, index))
    timer.daemon = True
    start = time.perf_counter()
    timer.start()
    grund: str | None = None
    try:
        pruefen()
    except _PunktFehler as e:
        grund = e.grund
    except Abgebrochen:
        raise
    except Exception as e:   # noqa: BLE001  jeder andere Fehler macht den Punkt „fehler“ mit verständlichem Titel
        grund = _titel(t, e)
    finally:
        timer.cancel()
        with _sperre:
            t.punkte[index].dauer_s = round(time.perf_counter() - start, 1)
            t.aktiv = None
    with _sperre:
        if t.zeit_um and not t.nutzer_abbruch:
            # Der Timer kam knapp nach dem Ende des Punkts: der Punkt zählt, der Abbruch wird zurückgenommen.
            t.zeit_um = False
            t.lauf.abbruch.clear()
        p = t.punkte[index]
        p.zustand, p.grund = ("ok", None) if grund is None else ("fehler", grund)
    return grund is None


def _lauf(t: _Test, adapter: OpenAIKompatibel) -> None:
    def bestanden() -> None:
        t.json_stufe = adapter.zuletzt_stufe

    _ablauf(t, [lambda: _pruefe_text(adapter), lambda: _pruefe_bild(adapter), lambda: _pruefe_json(adapter)],
            bestanden)


def _ablauf(t: _Test, schritte: list[Callable[[], None]], bei_bestanden: Callable[[], None],
            limit: float | None = None) -> None:
    """Die Prüfpunkte nacheinander im Test-Thread; nach dem ersten Fehler ist Schluss. Gemeinsam für API und CLI."""
    ergebnis = "durchgefallen"
    try:
        with mit_lauf(t.lauf):
            if all(_punkt(t, i, s, limit) for i, s in enumerate(schritte)):
                with _sperre:
                    bei_bestanden()
                ergebnis = "bestanden"
    except Abgebrochen:
        with _sperre:
            laufend = next((p for p in t.punkte if p.zustand == "laeuft"), None)
            if t.zeit_um and not t.nutzer_abbruch:
                if laufend is not None:
                    laufend.zustand, laufend.grund = "fehler", GRUND_ZEIT
                ergebnis = "durchgefallen"
            else:
                if laufend is not None:
                    laufend.zustand, laufend.dauer_s = "wartet", None
                ergebnis = "abgebrochen"
    except Exception:   # noqa: BLE001  unerwartet (Programmfehler): als nicht bestanden melden, nie hängen bleiben
        with _sperre:
            laufend = next((p for p in t.punkte if p.zustand == "laeuft"), None)
            if laufend is not None:
                laufend.zustand = "fehler"
                laufend.grund = _titel(t, ModellFehler("", art="unbekannt"))
        ergebnis = "durchgefallen"
    finally:
        with _sperre:
            t.zustand = ergebnis
            t.aktiv = None
            t.test_schluessel = None
            if ergebnis != "bestanden":
                t.schluessel = None   # nur ein bestandener Test kann gespeichert werden
            t.getestet = datetime.now().isoformat(timespec="seconds")
            t.ende = _jetzt()
