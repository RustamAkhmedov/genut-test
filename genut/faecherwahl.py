"""Fächerwahl des Nutzers und eigene Fächer (Feature 014): `<projekte>/faecher.json`.

Die Wahl bestimmt nur, welche Fächer „Neues Projekt“ anbietet. Projekte in abgewählten Fächern bleiben unverändert.
Ohne Datei gelten die 13 Fächer, die es vor 014 gab. Eine beschädigte Datei wird nie überschrieben, bevor der Nutzer
etwas ändert: bis dahin gilt der letzte gültige Stand (oder der Standard), danach liegt sie als `faecher.json.kaputt` da.
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import string
import threading
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field, replace

from . import faecher
from .config import projekte_ordner
from .faecher import ALLGEMEIN, EIGENE, KURZ_MAX, NAME_MAX, PROFILE, Fach
from .projekt import Projekt, atomar_schreiben
from .sprache import tx

# Die Fächer vor 014, ohne „Allgemein“ (das ist immer aktiv)
STANDARD = ("mathe", "physik", "chemie", "pos", "wmc", "dsai", "dbi", "nscs", "englisch", "deutsch", "geographie", "syp")
BESCHAEDIGT = (tx("Deine Fächerwahl (faecher.json im Projektordner) ist nicht lesbar. Bis du etwas änderst, gelten die "
                  "zuletzt gültigen Fächer."))
_EIGEN = re.compile(r"eigen-[a-z0-9]{4}")
_ZEICHEN = string.ascii_lowercase + string.digits


class WahlFehler(ValueError):
    """Ungültige Eingabe; der Text ist für die Oberfläche."""


class FachUnbekannt(KeyError):
    """Es gibt kein eigenes Fach mit diesem Schlüssel."""


class HatProjekte(Exception):
    """Ein eigenes Fach mit Projekten lässt sich nicht löschen."""

    def __init__(self, anzahl: int):
        super().__init__(anzahl)
        self.anzahl = anzahl


@dataclass(frozen=True)
class EigenesFach:
    key: str
    name: str
    kurz: str
    profil: str


@dataclass(frozen=True)
class Wahl:
    gesehen: bool = False                    # Dialog „Deine Schule“ war einmal da („Fertig“ oder „Später“)
    schulform: str | None = None
    fachrichtung: str | None = None
    aktiv: tuple[str, ...] = STANDARD        # ohne „Allgemein“
    eigene: tuple[EigenesFach, ...] = field(default=())


# ---------------------------------------------------------------- Lesen

_sperre = threading.RLock()
_stand: dict = {"schluessel": None, "wahl": Wahl(), "meldung": "", "pfad": None}


def _pfad():
    return projekte_ordner() / "faecher.json"


def _dateischluessel(pfad) -> tuple:
    try:
        st = pfad.stat()
    except FileNotFoundError:
        return (str(pfad), None)
    except OSError as e:
        return (str(pfad), type(e).__name__)
    return (str(pfad), st.st_mtime_ns, st.st_size, st.st_ino)


def _wahl_aus(d) -> Wahl:
    """`ValueError`/`KeyError`/`TypeError` bei falscher Form. Fächer und Schulformen, die es nicht mehr gibt, fallen still
    weg."""
    if not isinstance(d, dict) or not isinstance(d.get("gesehen", False), bool):
        raise ValueError("Form")
    eigene: dict[str, EigenesFach] = {}
    for e in d.get("eigene", []):
        f = EigenesFach(e["key"], e["name"], e["kurz"], e["profil"])
        if not all(isinstance(x, str) for x in asdict(f).values()) or not _EIGEN.fullmatch(f.key) or not f.name.strip():
            raise ValueError("eigenes Fach")
        eigene[f.key] = f if f.profil in PROFILE else replace(f, profil="wissen")
    aktiv = d.get("aktiv", list(STANDARD))
    if not isinstance(aktiv, list) or not all(isinstance(k, str) for k in aktiv):
        raise ValueError("aktiv")
    form, richtung = d.get("schulform"), d.get("fachrichtung")
    if not all(x is None or isinstance(x, str) for x in (form, richtung)):
        raise ValueError("schulform")
    formen = faecher.laden().schulformen
    if form not in formen:
        form = richtung = None
    elif richtung not in dict(formen[form].fachrichtungen):
        richtung = None
    return Wahl(d.get("gesehen", False), form, richtung, _bereinigt(aktiv, eigene), tuple(eigene.values()))


def _bereinigt(aktiv, eigene) -> tuple[str, ...]:
    return tuple(k for k in dict.fromkeys(aktiv) if k != ALLGEMEIN and (k in faecher.FAECHER or k in eigene))


def _aktualisieren() -> None:
    pfad = _pfad()
    schluessel = _dateischluessel(pfad)
    if schluessel == _stand["schluessel"]:
        return
    gleicher_ordner = _stand["pfad"] == str(pfad)
    if schluessel[1] is None:
        wahl, meldung = Wahl(), ""
    else:
        try:
            wahl, meldung = _wahl_aus(json.loads(pfad.read_text(encoding="utf-8"))), ""
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Die Datei gab es schon, der Dialog war also da: nicht noch einmal von selbst zeigen
            wahl = replace(_stand["wahl"] if gleicher_ordner else Wahl(), gesehen=True)
            meldung = BESCHAEDIGT
    _stand.update(schluessel=schluessel, wahl=wahl, meldung=meldung, pfad=str(pfad))


def laden() -> Wahl:
    with _sperre:
        _aktualisieren()
        return _stand["wahl"]


def meldung() -> str:
    """Text für die Einstellungen, wenn die Datei beschädigt ist; sonst leer."""
    with _sperre:
        _aktualisieren()
        return _stand["meldung"]


# ---------------------------------------------------------------- Schreiben

def speichern(wahl: Wahl) -> Wahl:
    with _sperre:
        pfad = _pfad()
        if meldung():
            shutil.copy2(pfad, pfad.with_name(pfad.name + ".kaputt"))   # kopieren: scheitert das Schreiben, bleibt alles
        atomar_schreiben(pfad, json.dumps({"version": 1, **asdict(wahl)}, ensure_ascii=False, indent=2))
        return laden()


def setzen(schulform: str | None, fachrichtung: str | None, aktiv: list[str]) -> Wahl:
    """Wahl aus dem Dialog; `WahlFehler` nennt den unbekannten Wert. „Allgemein“ wird ignoriert."""
    formen = faecher.laden().schulformen
    if schulform is not None and schulform not in formen:
        raise WahlFehler(tx("Unbekannte Schulform „{schulform}“.", schulform=schulform))
    if fachrichtung is not None and (schulform is None or fachrichtung not in dict(formen[schulform].fachrichtungen)):
        raise WahlFehler(tx("Unbekannte Fachrichtung „{fachrichtung}“.", fachrichtung=fachrichtung))
    with _sperre:
        w = laden()
        eigene = {e.key for e in w.eigene}
        if fremd := [k for k in aktiv if k not in faecher.FAECHER and k not in eigene]:
            raise WahlFehler(tx("Unbekanntes Fach „{fremd}“.", fremd=fremd[0]))
        return speichern(replace(w, gesehen=True, schulform=schulform, fachrichtung=fachrichtung,
                                 aktiv=_bereinigt(aktiv, eigene)))


def spaeter() -> Wahl:
    with _sperre:
        return speichern(replace(laden(), gesehen=True))


def zuruecksetzen() -> Wahl:
    """Wieder die 13 alten Fächer; eigene Fächer bleiben bestehen (ausgeblendet)."""
    with _sperre:
        return speichern(replace(laden(), gesehen=True, schulform=None, fachrichtung=None, aktiv=STANDARD))


# ---------------------------------------------------------------- Abfragen

def aktiv() -> list[str]:
    return [*laden().aktiv, ALLGEMEIN]


def ist_aktiv(key: str) -> bool:
    return key in aktiv()


def vorauswahl(schulform: str | None, fachrichtung: str | None = None) -> list[str]:
    v = faecher.laden().vorauswahl
    return list(v.get(f"{schulform}/{fachrichtung}") or v.get(schulform or "", ()))


def projektzahlen() -> Counter:
    """Projekte je Fach, gezählt nach dem Fach, unter dem sie erscheinen (Unbekanntes bei „Allgemein“)."""
    zahlen: Counter = Counter()
    for p in Projekt.alle():
        try:
            zahlen[faecher.bekannt(p.meta().fach)] += 1
        except (OSError, ValueError):   # kaputtes Projekt: zählt nicht
            continue
    return zahlen


def projektzahl(key: str) -> int:
    return projektzahlen()[key]


# ---------------------------------------------------------------- Eigene Fächer

def eigenes_fach(key: str) -> Fach | None:
    """Für `faecher.fach()`: das eigene Fach ohne Hinweistext, es folgt nur seinem Profil."""
    e = next((e for e in laden().eigene if e.key == key), None)
    return Fach(e.name, e.kurz, e.profil, bereich=EIGENE[0]) if e else None


def _sauber(text: str) -> str:
    """Eine Zeile ohne Steuerzeichen, Leerraum zusammengefasst."""
    text = "".join(" " if unicodedata.category(c) == "Cc" else c for c in text if unicodedata.category(c) != "Cs")
    return " ".join(unicodedata.normalize("NFC", text).split())


def _name_pruefen(name: str, wahl: Wahl, eigener_key: str | None = None) -> str:
    name = _sauber(name)
    if not name:
        raise WahlFehler(tx("Gib dem Fach einen Namen."))
    if len(name) > NAME_MAX:
        raise WahlFehler(tx("Der Name darf höchstens {max} Zeichen haben.", max=NAME_MAX))
    vergeben = [f.name for f in faecher.FAECHER.values()] + [e.name for e in wahl.eigene if e.key != eigener_key]
    if name.casefold() in {v.casefold() for v in vergeben}:
        raise WahlFehler(tx("Ein Fach mit dem Namen „{name}“ gibt es schon.", name=name))
    return name


def _kurz_pruefen(kurz: str, name: str) -> str:
    """Kurzname; leer → Anfangsbuchstaben der Wörter bzw. bei einem Wort die ersten 4 Zeichen."""
    kurz = _sauber(kurz)
    if len(kurz) > KURZ_MAX:
        raise WahlFehler(tx("Der Kurzname darf höchstens {max} Zeichen haben.", max=KURZ_MAX))
    if kurz:
        return kurz
    woerter = [w for w in name.split() if w[0].isalnum()]
    return "".join(w[0] for w in woerter)[:KURZ_MAX] if len(woerter) > 1 else (woerter[0] if woerter else name)[:4]


def _profil_pruefen(profil: str) -> str:
    if profil not in PROFILE:
        raise WahlFehler(tx("Unbekanntes Profil „{profil}“.", profil=profil))
    return profil


def _holen(wahl: Wahl, key: str) -> EigenesFach:
    for e in wahl.eigene:
        if e.key == key:
            return e
    raise FachUnbekannt(key)


def eigenes_anlegen(name: str, kurz: str = "", profil: str = "wissen") -> EigenesFach:
    """Neues Fach, sofort aktiv."""
    with _sperre:
        w = laden()
        name = _name_pruefen(name, w)
        kurz, profil = _kurz_pruefen(kurz, name), _profil_pruefen(profil)
        # Auch Schlüssel meiden, die schon in Projekten stehen (Import eines Freundes): sie gehören zu einem anderen Fach
        vergeben = {e.key for e in w.eigene} | _schluessel_in_projekten()
        while (key := "eigen-" + "".join(secrets.choice(_ZEICHEN) for _ in range(4))) in vergeben:
            pass
        e = EigenesFach(key, name, kurz, profil)
        speichern(replace(w, eigene=(*w.eigene, e), aktiv=(*w.aktiv, key)))
        return e


def _schluessel_in_projekten() -> set[str]:
    keys = set()
    for p in Projekt.alle():
        try:
            keys.add(p.meta().fach)
        except (OSError, ValueError):
            continue
    return keys


def eigenes_aendern(key: str, name: str | None = None, kurz: str | None = None, profil: str | None = None) -> EigenesFach:
    with _sperre:
        w = laden()
        alt = _holen(w, key)
        name_neu = alt.name if name is None else _name_pruefen(name, w, key)
        neu = EigenesFach(key, name_neu, alt.kurz if kurz is None else _kurz_pruefen(kurz, name_neu),
                          alt.profil if profil is None else _profil_pruefen(profil))
        speichern(replace(w, eigene=tuple(neu if e.key == key else e for e in w.eigene)))
        return neu


def eigenes_loeschen(key: str) -> None:
    """`HatProjekte`, solange es Projekte in diesem Fach gibt: dann lässt es sich nur ausblenden."""
    with _sperre:
        w = laden()
        _holen(w, key)
        if n := projektzahl(key):
            raise HatProjekte(n)
        speichern(replace(w, eigene=tuple(e for e in w.eigene if e.key != key), aktiv=tuple(k for k in w.aktiv if k != key)))
