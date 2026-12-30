"""Sprache der App, der Lernseiten und der Kommandozeile (Feature 017, contracts/sprache.md).

Der deutsche Text im Code ist der Schlüssel, Englisch steht in `daten/texte/en.json`. Übersetzt wird erst bei der Anzeige:
`tx(…)` baut den deutschen Satz und merkt sich Vorlage und Werte, `t(…)` übersetzt am Rand (Antwort, Vorlage, Terminal).
So erkennt `fehlertexte` Fehler weiter am deutschen Wortlaut, und Protokolle bleiben deutsch.

Nie `str(ausnahme)` zeigen, sondern `von(ausnahme)`: `str` vergisst die Vorlage.
"""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

SPRACHEN = ("de", "en")
PROBE = "xx"           # nur über GENUT_SPRACHE: setzt jeden Text in ⟦…⟧, ohne Klammern ist er vergessen (Tests)
TRENNER = "\u241f"     # zwischen Text und Kontext im Schlüssel
TEXTE_PFAD = Path(__file__).resolve().parent / "daten" / "texte" / "en.json"

_KONTEXT: ContextVar[str | None] = ContextVar("genut_sprache", default=None)
_vorlaeufig: str | None = None   # festgelegt, aber config.toml ließ sich nicht schreiben
_PLATZHALTER = re.compile(r"\{([a-z_][a-z0-9_]*)\}", re.I)


# ---------------------------------------------------------------- Welche Sprache gilt

def aktuell() -> str:
    """`mit_sprache` › `GENUT_SPRACHE` › `[app] sprache` › Deutsch."""
    umgebung = os.environ.get("GENUT_SPRACHE", "")
    if umgebung == PROBE:
        return PROBE
    gewaehlt = _KONTEXT.get()
    if gewaehlt:
        return gewaehlt
    if umgebung in SPRACHEN:
        return umgebung
    return _eingestellt() or _vorlaeufig or "de"


def _eingestellt() -> str | None:
    from .config import laden
    try:
        wert = laden().get("app", {}).get("sprache")
    except ValueError:   # config.toml von Anfang an kaputt
        return None
    return wert if wert in SPRACHEN else None


def vom_browser(accept_language: str | None) -> str:
    """Sprache des Browsers, solange in genUt noch keine festgelegt ist."""
    if os.environ.get("GENUT_SPRACHE") or _eingestellt():
        return aktuell()
    erste = (accept_language or "").split(",")[0].split(";")[0].strip().lower()
    return "de" if not erste or erste.split("-")[0] == "de" else "en"


def von_projekt(code: str | None) -> str:
    """Sprache eines Projekts oder Dokuments: alles außer `en` gilt als Deutsch."""
    return "en" if code == "en" else "de"


@contextmanager
def mit_sprache(code: str):
    """Alles im Block entsteht in dieser Sprache; gilt nur für diesen Thread bzw. diese Aufgabe."""
    marke = _KONTEXT.set(code if code in SPRACHEN else "de")
    try:
        yield
    finally:
        _KONTEXT.reset(marke)


def festlegen(accept_language: str | None) -> None:
    """Beim ersten Öffnen der Oberfläche die Sprache speichern (research R4). Wer schon ein Projekt hat oder den
    Starthinweis kennt, hat eine bestehende Installation und bleibt bei Deutsch."""
    global _vorlaeufig
    if os.environ.get("GENUT_SPRACHE") or _eingestellt():
        return
    from . import hinweise
    from .config import wert_setzen
    from .projekt import Projekt
    if Projekt.alle() or hinweise.start_bekannt():
        code = "de"
    else:
        code = vom_browser(accept_language)
    _vorlaeufig = code
    try:
        wert_setzen("app", "sprache", code)
    except (OSError, ValueError):
        pass   # nicht beschreibbar: die Wahl gilt bis zum Ende dieses Laufs


# ---------------------------------------------------------------- Texte

@lru_cache(maxsize=1)
def _texte() -> dict[str, str]:
    try:
        daten = json.loads(TEXTE_PFAD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in daten.items() if isinstance(v, str) and v} if isinstance(daten, dict) else {}


def platzhalter(text: str) -> set[str]:
    return set(_PLATZHALTER.findall(text))


def _einsetzen(vorlage: str, werte: dict) -> str:
    return _PLATZHALTER.sub(lambda m: str(werte[m[1]]) if m[1] in werte else m[0], vorlage) if werte else vorlage


class Text(str):
    """Deutscher Satz, der sich Vorlage und Werte merkt. Überall ein gewöhnlicher `str`, `t(…)` kann ihn übersetzen."""
    vorlage: str
    werte: dict

    def __new__(cls, vorlage: str, werte: dict | None = None):
        werte = werte or {}
        neu = super().__new__(cls, _einsetzen(vorlage, werte))
        neu.vorlage, neu.werte = vorlage, werte
        return neu

    def __reduce__(self):   # der Prüfer läuft in einem eigenen Prozess
        return Text, (self.vorlage, self.werte)

    def mit(self, fn) -> "Text":
        """Derselbe Satz, jeder Text unter den Werten durch `fn` geschickt (z. B. geschwärzt)."""
        return Text(self.vorlage, {k: w.mit(fn) if isinstance(w, Text) else fn(w) if isinstance(w, str) else w
                                   for k, w in self.werte.items()})


def tx(text: str, /, **werte) -> Text:
    """Deutscher Satz für Ausnahmen und Meldungen, übersetzt wird erst bei der Anzeige."""
    return Text(text, werte)


def t(text: str, kontext: str = "", /, **werte) -> str:
    """Text in der geltenden Sprache. Fehlt die Übersetzung oder passen ihre Platzhalter nicht: Deutsch."""
    if isinstance(text, Text):
        text, werte = text.vorlage, {**text.werte, **werte}
    werte = {k: t(w) if isinstance(w, Text) else w for k, w in werte.items()}
    code, satz = aktuell(), text
    if code == PROBE and text:
        satz = f"⟦{text}⟧"
    elif code == "en":
        texte = _texte()
        englisch = (texte.get(f"{text}{TRENNER}{kontext}") if kontext else None) or texte.get(text)
        if englisch and platzhalter(englisch) == platzhalter(text):
            satz = englisch
    return _einsetzen(satz, werte)


def uebersetzt(wert):
    """`wert` für eine Antwort: jeder `Text` darin (auch verschachtelt) übersetzt, alles andere unverändert."""
    if isinstance(wert, Text):
        return t(wert)
    if isinstance(wert, dict):
        return {k: uebersetzt(w) for k, w in wert.items()}
    if isinstance(wert, (list, tuple)):
        return [uebersetzt(w) for w in wert]
    return wert


@lru_cache(maxsize=1)
def _vorlagen() -> list[str]:
    """Vorlagen mit Platzhaltern, die mit dem meisten festen Text zuerst."""
    aus = []
    for schluessel in _texte():
        text = schluessel.split(TRENNER)[0]
        fest = _PLATZHALTER.sub("", text)
        if fest != text and len(re.findall(r"\w", fest)) >= 6:   # „{name}: {grund}“ passt auf alles
            aus.append((len(fest), text))
    return [v for _, v in sorted(aus, key=lambda x: -x[0])]


@lru_cache(maxsize=None)
def _muster(vorlage: str) -> re.Pattern:
    muster, gesehen = "", set()
    for i, stueck in enumerate(_PLATZHALTER.split(vorlage)):   # Text, Name, Text, Name, …
        if i % 2 == 0:
            muster += re.escape(stueck)
        else:
            muster += f"(?P={stueck})" if stueck in gesehen else f"(?P<{stueck}>.*?)"
            gesehen.add(stueck)
    return re.compile(muster, re.S)


def _werte(vorlage: str, text: str) -> dict[str, str] | None:
    """Werte der Platzhalter, wenn `text` aus `vorlage` entstanden sein kann, sonst None: jedes feste Stück an der ersten
    möglichen Stelle, das letzte am Ende. Dasselbe Ergebnis wie das Muster, aber ohne dessen Rückschritte."""
    fest, *paare = _PLATZHALTER.split(vorlage)
    if not text.startswith(fest):
        return None
    pos, werte = len(fest), {}
    for i in range(0, len(paare), 2):
        name, stueck = paare[i], paare[i + 1]
        if i + 2 == len(paare):
            ende = len(text) - len(stueck)
            if ende < pos or not text.endswith(stueck):
                return None
        else:
            ende = text.find(stueck, pos)
            if ende < 0:
                return None
        if name in werte:       # derselbe Wert zweimal: nur für kurze Sätze mit dem Muster
            m = _muster(vorlage).fullmatch(text) if len(text) <= 1000 else None
            return m.groupdict() if m else None
        werte[name] = text[pos:ende]
        pos = ende + len(stueck)
    return werte


def gespeichert(text: str, _tiefe: int = 0) -> str:
    """Eigener deutscher Satz aus einer Datei (Prüfmeldung, Hinweis zum Dokument): als Datei hat er seine Vorlage vergessen.
    Auf Englisch wird sie in der Textsammlung gesucht. Nur für Sätze, die genUt geschrieben hat."""
    if isinstance(text, Text) or not text or aktuell() == "de":
        return text
    if aktuell() == PROBE or text in _texte():
        return Text(text)
    if _tiefe > 8:      # ineinander steckende Sätze: So tief schreibt genUt keine
        return text
    for vorlage in _vorlagen():
        if (werte := _werte(vorlage, text)) is not None:
            return Text(vorlage, {k: gespeichert(w, _tiefe + 1) for k, w in werte.items()})
    return text


def roh(ausnahme: BaseException) -> str:
    """Text einer Ausnahme, noch deutsch, aber übersetzbar (zum Weiterreichen in eine andere Ausnahme)."""
    if ausnahme.args and isinstance(ausnahme.args[0], Text):
        return ausnahme.args[0]
    return str(ausnahme)


def von(ausnahme: BaseException) -> str:
    """Text einer Ausnahme in der geltenden Sprache."""
    return uebersetzt(roh(ausnahme))


def texte_fuer_browser() -> tuple[str, dict[str, str]]:
    """Sprache und Texte für `/texte.js`; auf Deutsch leer."""
    code = aktuell()
    return code, dict(_texte()) if code == "en" else {}


# ---------------------------------------------------------------- Zahlen und Datum

def zahl(x: float | int | str, stellen: int | None = None) -> str:
    """Dezimalkomma auf Deutsch, Punkt auf Englisch; `stellen` feste Nachkommastellen."""
    text = f"{x:.{stellen}f}" if stellen is not None else str(x)
    return text if aktuell() == "en" else text.replace(".", ",")


def datum(d: date | datetime) -> str:
    """29.12.2026 bzw. 29/12/2026 (de-AT, en-GB)."""
    return f"{d:%d/%m/%Y}" if aktuell() == "en" else f"{d:%d.%m.%Y}"
