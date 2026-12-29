"""Fächer und Fach-Profile.

Jedes Fach gehört zu genau einem Profil. Das Profil bestimmt die Prompt-Regeln, welche Blocktypen
und Prüfarten die KI im Schema angeboten bekommt, und die Akzentfarbe der Lernseite.

Die Fächer stehen im Katalog `genut/daten/faecher.toml` (Feature 014), die Profile hier im Code: Sie bestimmen
Schema und Prüfer. Eigene Fächer des Nutzers liegen in `faecherwahl`; `fach()` kennt sie auch.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .sprache import Text, tx


@dataclass(frozen=True)
class Profil:
    name: str
    bloecke: frozenset[str]          # zusätzlich zu GEMEINSAME_BLOECKE
    checks: frozenset[str] = field(default_factory=frozenset)
    transkript: str = ""             # Zusatzregel fürs Abschreiben
    beschreibung: str = ""           # ein Satz für das Formular „Eigenes Fach“


GEMEINSAME_BLOECKE = frozenset({"text", "definition", "regel", "tabelle", "bild", "hinweis", "diagramm"})

PROFILE: dict[str, Profil] = {
    "mathe_nw": Profil(
        tx("Mathematik & Naturwissenschaften"),
        frozenset({"formel", "graph", "reaktion"}),
        frozenset({"gleich", "loesungen", "numerisch", "einheit", "reaktion"}),
        "Chemische Formeln und Reaktionsgleichungen schreibst du mit mhchem: `\\(\\ce{2H2 + O2 -> 2H2O}\\)`. "
        "Einheiten gehören zur Zahl (z. B. `\\(12\\,\\mathrm{m/s}\\)`). "
        "Gezeichnete Strukturformeln bekommen eine SKIZZE-Zeile (`art=bild`); nenne in der beschreibung das Molekül "
        "und die Halbstrukturformel, z. B. „Valenzstrichformel von Ethanol, CH3-CH2-OH“.",
        tx("Formeln, Graphen und Rechenaufgaben. genUt rechnet die Ergebnisse nach."),
    ),
    "programmieren": Profil(
        tx("Programmieren"),
        frozenset({"code", "befehl"}),
        frozenset(),
        "Code schreibst du exakt mit Einrückung in einen Markdown-Codeblock mit Sprache (z. B. ```java). "
        "Nichts am Code verbessern, auch keine Tippfehler.",
        tx("Code-Beispiele mit Erklärung und Befehle."),
    ),
    "datenbanken": Profil(
        tx("Datenbanken"),
        frozenset({"code", "sql"}),
        frozenset({"sql"}),
        "SQL schreibst du exakt in einen Codeblock ```sql. Tabellen als Markdown-Tabellen.",
        tx("SQL-Abfragen zum Ausprobieren. genUt führt sie zur Kontrolle aus."),
    ),
    "netzwerk": Profil(
        tx("Netzwerktechnik"),
        frozenset({"befehl", "code", "subnetzrechner"}),
        frozenset({"subnetz", "numerisch"}),
        "Befehle und Konfigurationen (Cisco IOS, Linux) schreibst du exakt in einen Codeblock. "
        "IP-Adressen und Masken genau übernehmen.",
        tx("Subnetze, Befehle und Konfigurationen. genUt rechnet Subnetze nach."),
    ),
    "sprachen": Profil(
        tx("Sprachen"),
        frozenset({"vokabel", "lueckentext", "textsorte", "werk"}),
        frozenset(),
        "Fremdsprachige Texte schreibst du in der Originalsprache ab, nicht übersetzen. "
        "Lücken in Übungen als `___`.",
        tx("Vokabeln, Lückentexte, Textsorten und Literatur."),
    ),
    "wirtschaft": Profil(
        tx("Wirtschaft und Rechnungswesen"),
        frozenset({"buchungssatz", "kalkulation"}),
        frozenset({"buchung", "numerisch", "gleich"}),
        "Kontonummern, Kontennamen und Beträge schreibst du exakt so ab, wie sie in der Vorlage stehen. "
        "Nichts nachrechnen, nichts ergänzen und keine Konten erfinden. Buchungssätze und Kalkulationen "
        "schreibst du als Tabelle oder Zeile ab.",
        tx("Buchungssätze, Kalkulationen und Rechenbeispiele. genUt prüft, ob Soll und Haben gleich sind."),
    ),
    "wissen": Profil(
        tx("Wissen"),
        frozenset({"zeitleiste", "klimadiagramm", "formel"}),
        frozenset({"numerisch", "gleich"}),
        "Diagramme (z. B. Klimadiagramme, Gantt) beschreibst du in der SKIZZE-Zeile mit allen ablesbaren Werten.",
        tx("Definitionen, Tabellen, Zeitleisten und Diagramme. Passt für die meisten Lernfächer."),
    ),
}


@dataclass(frozen=True)
class Fach:
    name: str
    kurz: str
    profil: str
    hinweis: str = ""                # fachspezifischer Zusatz für den Anreichern-Prompt
    bloecke: frozenset[str] = frozenset()  # Blocktypen nur für dieses Fach (zusätzlich zum Profil)
    bereich: str = "allgemein"       # Fachbereich (Gruppe in Dialog und Auswahlfeld)


ALLGEMEIN = "sonstiges"              # immer da, immer aktiv; heißt in der Oberfläche „Allgemein“
ALTE_FAECHER = {"netzwerk": "nscs"}  # Werte aus früheren Versionen
EIGENE = ("eigene", tx("Eigene Fächer"))  # Fachbereich der selbst angelegten Fächer (faecherwahl), nicht im Katalog
NAME_MAX, KURZ_MAX = 60, 8

# ---------------------------------------------------------------- Katalog

KATALOG = Path(__file__).resolve().parent / "daten" / "faecher.toml"
_SCHLUESSEL = re.compile(r"[a-z][a-z0-9_]{1,31}")
_NOTFALL = Fach(tx("Allgemein"), "–", "wissen")


@dataclass(frozen=True)
class Schulform:
    key: str
    name: str
    fachrichtungen: tuple[tuple[str, str], ...] = ()   # (Schlüssel, Name)


@dataclass(frozen=True)
class Katalog:
    bereiche: dict[str, str]                   # Schlüssel → Name, in der Reihenfolge der Anzeige
    faecher: dict[str, Fach]
    schulformen: dict[str, Schulform]
    vorauswahl: dict[str, tuple[str, ...]]     # „hak“ bzw. „htl/informatik“ → Fach-Schlüssel
    fehler: tuple[str, ...] = ()


class _Eintrag(ValueError):
    """Ein Katalogeintrag ist ungültig und wird übersprungen."""


def _text(e: dict, feld: str, hoechstens: int | None = None, pflicht: bool = True) -> str:
    wert = e.get(feld, "")
    if not isinstance(wert, str) or (pflicht and not wert.strip()):
        raise _Eintrag(f"`{feld}` fehlt oder ist kein Text")
    if hoechstens and len(wert) > hoechstens:
        raise _Eintrag(f"`{feld}` ist länger als {hoechstens} Zeichen")
    return wert


def _name(e: dict) -> Text:
    """Anzeigename: übersetzbar, `werkzeuge/texte.py` sammelt ihn aus dem Katalog."""
    return Text(_text(e, "name", NAME_MAX))


def _key(e: dict, vorhanden) -> str:
    key = _text(e, "key")
    if not _SCHLUESSEL.fullmatch(key):
        raise _Eintrag("der Schlüssel darf nur a–z, 0–9 und _ enthalten (2 bis 32 Zeichen, zuerst ein Buchstabe)")
    if key in vorhanden:
        raise _Eintrag("diesen Schlüssel gibt es schon")
    return key


def _texte(e: dict, feld: str) -> list[str]:
    wert = e.get(feld, [])
    if not isinstance(wert, list) or not all(isinstance(x, str) for x in wert):
        raise _Eintrag(f"`{feld}` ist keine Liste von Texten")
    return wert


def pruefen_katalog(roh: dict) -> Katalog:
    """Katalog aus den TOML-Daten. Ungültige Einträge werden übersprungen und in `fehler` genannt (FR-005)."""
    fehler: list[str] = []
    bereiche: dict[str, str] = {}
    faecher: dict[str, Fach] = {}
    schulformen: dict[str, Schulform] = {}
    vorauswahl: dict[str, tuple[str, ...]] = {}

    def eintraege(tabelle: str, lesen) -> None:
        liste_ = roh.get(tabelle, [])
        for nr, e in enumerate(liste_ if isinstance(liste_, list) else [liste_], 1):
            try:
                if not isinstance(e, dict):
                    raise _Eintrag("kein Eintrag der Form [[…]]")
                lesen(e)
            except _Eintrag as ex:
                name = (e.get("key") or e.get("schulform")) if isinstance(e, dict) else None
                fehler.append(f"[[{tabelle}]] Nr. {nr}{f' („{name}“)' if name else ''}: {ex}")

    def bereich(e: dict) -> None:
        key = _key(e, bereiche)
        bereiche[key] = _name(e)

    def fach_(e: dict) -> None:
        key = _key(e, {**faecher, **ALTE_FAECHER})
        profil_ = _text(e, "profil")
        if profil_ not in PROFILE:
            raise _Eintrag(f"das Profil „{profil_}“ gibt es nicht")
        bereich_ = _text(e, "bereich")
        if bereich_ not in bereiche:
            raise _Eintrag(f"den Fachbereich „{bereich_}“ gibt es nicht")
        kurz = _text(e, "kurz", KURZ_MAX)
        faecher[key] = Fach(_name(e), _name(e) if kurz == e["name"] else kurz, profil_,   # „Physik“ wird mit übersetzt, „AM“ nicht
                            _text(e, "hinweis", pflicht=False), frozenset(_texte(e, "bloecke")), bereich_)

    def schulform(e: dict) -> None:
        key = _key(e, schulformen)
        richtungen: dict[str, str] = {}
        roh_ = e.get("fachrichtungen", [])
        if not isinstance(roh_, list) or not all(isinstance(r, dict) for r in roh_):
            raise _Eintrag("`fachrichtungen` ist keine Liste von Einträgen")
        for r in roh_:
            richtungen[_key(r, richtungen)] = _name(r)
        schulformen[key] = Schulform(key, _name(e), tuple(richtungen.items()))

    def vorauswahl_(e: dict) -> None:
        form, richtung = _text(e, "schulform"), _text(e, "fachrichtung", pflicht=False)
        if form not in schulformen:
            raise _Eintrag("diese Schulform gibt es nicht")
        if richtung and richtung not in dict(schulformen[form].fachrichtungen):
            raise _Eintrag(f"die Fachrichtung „{richtung}“ gibt es nicht")
        key = f"{form}/{richtung}" if richtung else form
        if key in vorauswahl:
            raise _Eintrag("diese Vorauswahl gibt es schon")
        keys = list(dict.fromkeys(_texte(e, "faecher")))
        vorauswahl[key] = tuple(k for k in keys if k in faecher and k != ALLGEMEIN)
        if fremd := [k for k in keys if k not in vorauswahl[key]]:   # nur diese Fächer fallen weg
            raise _Eintrag(f"unbekannte oder nicht erlaubte Fächer: {', '.join(fremd)}")

    eintraege("fachbereich", bereich)
    eintraege("fach", fach_)
    eintraege("schulform", schulform)
    eintraege("vorauswahl", vorauswahl_)
    if ALLGEMEIN not in faecher:
        fehler.append(f"Das Fach „{ALLGEMEIN}“ (Allgemein) fehlt.")
        faecher[ALLGEMEIN] = _NOTFALL
    bereiche.setdefault(faecher[ALLGEMEIN].bereich, tx("Allgemein"))
    return Katalog(bereiche, faecher, schulformen, vorauswahl, tuple(fehler))


@lru_cache(maxsize=8)
def laden(pfad: Path = KATALOG) -> Katalog:
    """Katalog lesen und prüfen. Eine unlesbare Datei ergibt nur „Allgemein“ samt Fehlertext: genUt startet trotzdem."""
    try:
        roh = tomllib.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        k = pruefen_katalog({})
        return Katalog(k.bereiche, k.faecher, k.schulformen, k.vorauswahl, (tx("Der Fächer-Katalog ist nicht lesbar: {grund}", grund=str(e)),))
    return pruefen_katalog(roh)


def katalog_fehler() -> list[str]:
    return list(laden().fehler)


FAECHER: dict[str, Fach] = laden().faecher   # nur der Katalog, ohne eigene Fächer


# ---------------------------------------------------------------- Nachschlagen (Katalog, eigene Fächer, sonst „Allgemein“)

def _eigenes(key: str) -> Fach | None:
    if not isinstance(key, str) or not key.startswith("eigen-"):
        return None
    from .faecherwahl import eigenes_fach   # erst hier: faecherwahl braucht dieses Modul
    return eigenes_fach(key)


def gibt_es(key: str) -> bool:
    """Steht das Fach im Katalog oder bei den eigenen Fächern?"""
    return key in FAECHER or _eigenes(key) is not None


def bekannt(key: str) -> str:
    """Der Schlüssel, unter dem ein Projekt erscheint: alte Werte umgesetzt, Unbekanntes als „Allgemein“."""
    key = ALTE_FAECHER.get(key, key)
    return key if gibt_es(key) else ALLGEMEIN


def fach(key: str) -> Fach:
    key = ALTE_FAECHER.get(key, key)
    return FAECHER.get(key) or _eigenes(key) or FAECHER[ALLGEMEIN]


def profil_von(key: str) -> str:
    return fach(key).profil


def profil(key: str) -> Profil:
    return PROFILE[profil_von(key)]


def erlaubte_bloecke(key: str) -> frozenset[str]:
    return GEMEINSAME_BLOECKE | profil(key).bloecke | fach(key).bloecke


def als_dict(key: str, f: Fach) -> dict:
    return {"key": key, "name": f.name, "kurz": f.kurz, "profil": f.profil, "profil_name": PROFILE[f.profil].name,
            "bereich": f.bereich, "bereich_name": EIGENE[1] if f.bereich == EIGENE[0] else laden().bereiche[f.bereich]}


def liste() -> list[dict]:
    """Alle Katalogfächer für die Oberfläche."""
    return [als_dict(k, f) for k, f in FAECHER.items()]
