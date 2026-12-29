"""Schritt-Pläne, Schwellen, Schwärzen und Protokoll für laufende Vorgänge."""
from __future__ import annotations

import os
import re
import time
import tomllib
from importlib import metadata
from pathlib import Path

from . import env_datei
from .config import WURZEL, laden
from .sprache import tx

MAX_PROTOKOLLE = 50
_TRENNER = "-" * 60

# Schwelle „Das dauert länger als üblich“ je Schritt-Art (Sekunden), vor dem Faktor.
_LANG_BASIS = {"foto": 180, "erzeugen": 600, "sonst": 300}


def _faktor() -> float:
    try:
        f = float(os.environ.get("GENUT_LANG_FAKTOR", "1"))
    except ValueError:
        return 1.0
    return f if f > 0 else 1.0


_GEDULD_FAKTOR = {"normal": 1.0, "doppelt": 2.0}


def lange_dauer_s(art: str = "sonst") -> float | None:
    """Schwelle je Schritt-Art; `[vorgaenge] geduld` (normal 1, doppelt 2, nie → `None`) und `GENUT_LANG_FAKTOR`
    multiplizieren (beides zur Laufzeit gelesen). `None` heißt: nie nachfragen."""
    geduld = laden().get("vorgaenge", {}).get("geduld", "normal")
    if geduld == "nie":
        return None
    return _LANG_BASIS.get(art, _LANG_BASIS["sonst"]) * _faktor() * _GEDULD_FAKTOR.get(geduld, 1.0)


LANGE_DAUER_S = {art: s * _faktor() for art, s in _LANG_BASIS.items()}


def _schritt(text: str, gewicht: int, art: str) -> dict:
    return {"text": text, "gewicht": gewicht, "lang_nach_s": lange_dauer_s(art)}


def _plan_transkribieren(n: int = 1) -> list[dict]:
    return [_schritt(tx("Foto {nr} von {gesamt} wird gelesen", nr=i, gesamt=n), 1, "foto") for i in range(1, max(n, 1) + 1)]


def _plan_generieren(n: int = 0) -> list[dict]:
    return [
        _schritt("Inhalte erzeugen", 6, "erzeugen"),
        _schritt(tx("Inhalte prüfen und korrigieren"), 3, "sonst"),
        _schritt(tx("Lernseite bauen"), 1, "sonst"),
    ]


def _plan_element_neu(n: int = 0) -> list[dict]:
    return [
        _schritt(tx("Element neu erzeugen"), 5, "sonst"),
        _schritt(tx("Prüfen und korrigieren"), 4, "sonst"),
        _schritt(tx("Lernseite bauen"), 1, "sonst"),
    ]


def _plan_pruefen_bauen(n: int = 0) -> list[dict]:
    return [_schritt(tx("Inhalte prüfen"), 3, "sonst"), _schritt(tx("Lernseite bauen"), 1, "sonst")]


def _plan_sicherung(n: int = 0) -> list[dict]:
    """Zip der Projekte vor dem Deinstallieren (011). Das Packen großer Fotoordner darf dauern: nie „länger als üblich“."""
    return [{"text": tx("Projekte zählen"), "gewicht": 1, "lang_nach_s": None},
            {"text": tx("Projekte packen"), "gewicht": 8, "lang_nach_s": None},
            {"text": tx("Zip prüfen"), "gewicht": 1, "lang_nach_s": None}]


# Vorgangsart -> Funktion(n) -> Schrittliste (n = Anzahl Fotos, nur beim Transkribieren relevant)
PLAENE = {
    "sicherung": _plan_sicherung,
    "transkribieren": _plan_transkribieren,
    "generieren": _plan_generieren,
    "ergaenzen": _plan_generieren,
    "element_neu": _plan_element_neu,
    "pruefen_bauen": _plan_pruefen_bauen,
}


# ---------- Schwärzen ----------

_MUSTER = re.compile(r"AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9_-]{16,}")
_GEHEIM_NAME = re.compile(r"(_KEY|_TOKEN|_SECRET)$")


def _env_datei_werte() -> dict[str, str]:
    pfad = env_datei.pfad()   # dieselbe Datei, in die Gemini- und API-Profil-Schlüssel geschrieben werden
    werte: dict[str, str] = {}
    try:
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
    except OSError:
        return werte
    for z in zeilen:
        z = z.strip()
        if not z or z.startswith("#") or "=" not in z:
            continue
        name, _, wert = z.partition("=")
        name = name.strip().removeprefix("export ").strip()
        werte[name] = wert.strip().strip("'\"")
    return werte


def _geheime_werte() -> list[str]:
    quellen = {**_env_datei_werte(), **os.environ}
    werte = {w for n, w in quellen.items() if _GEHEIM_NAME.search(n) and len(w) >= 8}
    return sorted(werte, key=len, reverse=True)


def schwaerzen(text: str) -> str:
    for w in _geheime_werte():
        text = text.replace(w, "***")
    return _MUSTER.sub("***", text)


# ---------- Version / Ausgabe ----------

def genut_version() -> str:
    try:
        daten = tomllib.loads((WURZEL / "pyproject.toml").read_text(encoding="utf-8"))
        return str(daten["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        pass
    try:
        return metadata.version("genut")
    except metadata.PackageNotFoundError:
        return "unbekannt"


def ausgabe() -> str:
    v = WURZEL / "versionen"
    if (v / "privat.toml").exists():
        return "privat"
    return "genut"


# ---------- Protokoll ----------

def _mmss(sekunden: float) -> str:
    s = max(int(sekunden), 0)
    return f"{s // 60:02d}:{s % 60:02d}"


def _dauer(sekunden: float) -> str:
    s = max(int(round(sekunden)), 0)
    return f"{s // 60}:{s % 60:02d}"


class Protokoll:
    """Schreibt Kopf und je Ereignis eine Zeile `[mm:ss] …` in eine Textdatei (angehängt, UTF-8)."""

    def __init__(self, pfad: Path | str, kopf: str | list[str] = ""):
        self.pfad = Path(pfad)
        self.kopf = kopf if isinstance(kopf, str) else "\n".join(kopf)
        self._start = time.monotonic()
        self._angelegt = False

    def _t(self, t: float | None) -> float:
        return time.monotonic() - self._start if t is None else t

    def _schreiben(self, text: str) -> None:
        if not self._angelegt:
            self.pfad.parent.mkdir(parents=True, exist_ok=True)
            self._aufraeumen()
            self._angelegt = True
            if self.kopf:
                text = f"{self.kopf}\n{_TRENNER}\n{text}"
        with self.pfad.open("a", encoding="utf-8") as f:
            f.write(schwaerzen(text) + "\n")

    def _aufraeumen(self) -> None:
        andere = sorted(
            (p for p in self.pfad.parent.iterdir() if p.is_file() and p != self.pfad),
            key=lambda p: (p.stat().st_mtime, p.name),
        )
        for p in andere[: max(len(andere) - (MAX_PROTOKOLLE - 1), 0)]:
            try:
                p.unlink()
            except OSError:
                pass

    def zeile(self, text: str, t: float | None = None, einzug: int = 0) -> None:
        text = str(text).replace("\r", "")
        zeilen = text.split("\n")
        pre = f"[{_mmss(self._t(t))}] " + " " * einzug
        self._schreiben("\n".join([pre + zeilen[0]] + [" " * (len(pre)) + z for z in zeilen[1:]]))

    def schritt_start(self, nr: int, gesamt: int, text: str, t: float | None = None) -> None:
        self.zeile(f"Schritt {nr}/{gesamt}: {text}", t)

    def schritt_ende(self, text: str, dauer_s: float, ok: bool = True, t: float | None = None) -> None:
        self.zeile(f"{'✓' if ok else '✗'} {text} ({_dauer(dauer_s)})", t)

    def detail(self, text: str, t: float | None = None) -> None:
        self.zeile(f"… {text}", t)

    def log(self, text: str, t: float | None = None) -> None:
        self.zeile(text, t)

    def pruefung(self, text: str, t: float | None = None) -> None:
        self.zeile(text, t, einzug=2)

    def verbrauch(self, eingabe: int, ausgabe_: int, t: float | None = None) -> None:
        self.zeile(f"Verbrauch: {eingabe} Eingabe-Tokens, {ausgabe_} Ausgabe-Tokens", t)

    def ende(
        self,
        zustand: str,
        dauer_s: float,
        eingabe: int = 0,
        ausgabe_: int = 0,
        aufrufe: int = 0,
        fehler: tuple[str, str] | None = None,
        trace: str = "",
    ) -> None:
        """`fehler` = (art, original)."""
        zeilen = [_TRENNER]
        if fehler:
            zeilen.append(f"Fehler ({fehler[0]}): {fehler[1]}")
            if trace:
                zeilen.append(trace.rstrip())
        zeilen.append(
            f"Ende: {zustand} nach {_dauer(dauer_s)} · Verbrauch gesamt: "
            f"{eingabe} Eingabe, {ausgabe_} Ausgabe ({aufrufe} Aufrufe)"
        )
        self._schreiben("\n".join(zeilen))

    def text(self) -> str:
        try:
            return self.pfad.read_text(encoding="utf-8")
        except OSError:
            return ""
