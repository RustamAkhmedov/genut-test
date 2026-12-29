"""Lädt config.toml aus dem Projektwurzelordner."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import tomllib
from pathlib import Path

from .sprache import tx

WURZEL = Path(__file__).resolve().parent.parent
PAKET = Path(__file__).resolve().parent

STANDARD = {
    "server": {"host": "127.0.0.1", "port": 8765},
    "modell": {"standard": "claude_code", "auswahl": ["claude_code", "gemini"]},
    "claude_code": {"befehl": "claude", "modell": ""},
    "gemini": {"modell": ""},
    "ollama": {"url": "http://localhost:11434", "modell": "gemma3:4b"},
    "openai": {"base_url": "", "modell": "", "schluessel_datei": ""},   # Schul-KI (006), siehe waehlen()
    "pages": {"aktiv": False, "repo_pfad": "", "basis_url": ""},
    "funktionen": {"lernplan": True, "wiederholung": True, "arbeitsblatt": True, "pruefung": "auto",
                   "ki_einrichtung": True, "austausch": True, "anbieter": True, "lernraum": True},
    # Feature 010: Aussehen der App, Standards für neue Projekte, Geduld bei langen Vorgängen
    "aussehen": {"schema": "terrakotta", "modus": "auto", "schrift": "normal", "lernseiten": "fach"},
    "standards": {"quiz_pro_thema": 5, "karten": "auto", "probeaufgaben_pro_thema": 2, "erklaerstil": "knapp",
                  "max_korrekturrunden": 3, "farbschema": "standard"},
    "vorgaenge": {"geduld": "normal"},
    # rolle (016): „unterrichten“ zeigt auf der Startseite „Unterricht starten“. sprache (017): de | en, leer = noch nicht
    # festgelegt (genut/sprache.py: festlegen)
    "app": {"rolle": "lernen", "sprache": ""},
    # Feature 019: eigene Adresse für den Unterricht, leer = Gratis-Tunnel. Der Schlüssel dazu steht in .env.
    "lernraum": {"adresse": "", "port": 18765},
    # Feature 015: Hinweis auf neue Versionen. Die Adressen stehen nur hier, damit alte config.toml sie nicht festhalten.
    "aktualisierung": {"pruefen": True, "seite": "https://rustamakhmedov.github.io/genut-test/download.html",
                       "quelle": "https://api.github.com/repos/RustamAkhmedov/genut-test/releases/latest"},
}


def app_paket(wurzel: Path | None = None) -> Path | None:
    """`…/genUt.app`, wenn das Programm in einem Mac-Paket liegt (`….app/Contents/Resources/genut`), sonst None.
    Dieselbe Regel steht in setup.sh, deinstallieren.sh und im Installer (paket.go)."""
    w = Path(wurzel if wurzel is not None else WURZEL)
    if w.parts[-3:] == ("Contents", "Resources", "genut") and len(w.parts) > 4 and w.parts[-4].endswith(".app"):
        return w.parents[2]
    return None


def daten_ordner(wurzel: Path | None = None) -> Path:
    """Wo `projekte`, `config.toml` und `.env` liegen: im genUt-Ordner, beim Mac-Paket außerhalb der App. Wer die App
    löscht, verliert so keine Projekte."""
    if app_paket(wurzel):
        return Path.home() / "Library" / "Application Support" / "genUt"
    return Path(wurzel if wurzel is not None else WURZEL)


def config_pfad() -> Path:
    return Path(os.environ.get("GENUT_CONFIG") or daten_ordner() / "config.toml")


# Die Konfiguration wird bei jeder Anfrage über `laden()` gelesen, aber nur neu eingelesen, wenn sich die Datei
# geändert hat (Feature 010, research R3): Einstellungen wirken sofort, auch bei einer Änderung von Hand.
_lesesperre = threading.RLock()
_stand: dict = {"schluessel": None, "cfg": None, "fehler": None, "letzter": None, "letzter_pfad": None}


def _dateischluessel(pfad: Path) -> tuple:
    try:
        st = pfad.stat()
    except OSError:
        return (str(pfad), None)
    return (str(pfad), st.st_mtime_ns, st.st_size, st.st_ino)


def _fehlertext(fehler: Exception) -> str:
    """„Zeile n, Spalte m: <Text>“ aus einem TOML-Lesefehler."""
    text = str(fehler)
    treffer = re.search(r"\(at line (\d+), column (\d+)\)", text)
    if treffer:
        return f"Zeile {treffer[1]}, Spalte {treffer[2]}: {text[:treffer.start()].strip()}"
    zeile = getattr(fehler, "lineno", None)
    spalte = getattr(fehler, "colno", None)
    if zeile:
        return f"Zeile {zeile}, Spalte {spalte}: {text}"
    return text


def laden() -> dict:
    pfad = config_pfad()
    schluessel = _dateischluessel(pfad)
    with _lesesperre:
        if _stand["schluessel"] == schluessel and _stand["cfg"] is not None:
            return _stand["cfg"]
        try:
            daten = tomllib.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else {}
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as fehler:
            if _stand["letzter"] is None or _stand["letzter_pfad"] != str(pfad):
                raise  # ganz am Anfang bleibt eine kaputte Datei ein harter Fehler
            _stand.update(schluessel=schluessel, cfg=_stand["letzter"], fehler=_fehlertext(fehler))
            return _stand["cfg"]
        cfg = {k: dict(v) for k, v in STANDARD.items()}
        for abschnitt, werte in daten.items():
            cfg.setdefault(abschnitt, {}).update(werte)
        _stand.update(schluessel=schluessel, cfg=cfg, fehler=None, letzter=cfg, letzter_pfad=str(pfad))
        return cfg


def _zwischenspeicher_leeren() -> None:
    with _lesesperre:
        _stand.update(schluessel=None, cfg=None, fehler=None)  # `letzter` bleibt: der Rückfall bei kaputter Datei


laden.cache_clear = _zwischenspeicher_leeren  # type: ignore[attr-defined]  # Tests und Module rufen es weiter


def lesefehler() -> str | None:
    """Text mit Zeile und Spalte, wenn config.toml gerade nicht lesbar ist (dann gelten die zuletzt gültigen Werte)."""
    try:
        laden()
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as fehler:
        return _fehlertext(fehler)
    return _stand["fehler"]


def _wert_toml(wert: str | int | bool | list[str]) -> str:
    # JSON-Zeichenketten sind gültige TOML-Zeichenketten
    if isinstance(wert, list):
        return "[" + ", ".join(_wert_toml(w) for w in wert) + "]"
    if isinstance(wert, bool):  # vor int: bool ist eine Unterklasse von int
        return "true" if wert else "false"
    if isinstance(wert, int):
        return str(wert)
    return json.dumps(wert, ensure_ascii=False)


def _als_toml(text: str) -> dict | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def _kommentar(zuweisung: str) -> str:
    """Leerraum und Kommentar hinter dem Wert einer vollständigen Zuweisung (sonst leer)."""
    zuweisung = zuweisung.rstrip("\r\n")
    ganz = _als_toml(zuweisung)
    for treffer in re.finditer("#", zuweisung):
        davor = zuweisung[: treffer.start()]
        if _als_toml(davor) == ganz:  # dieses # steht nicht im Wert
            return zuweisung[len(davor.rstrip()):]
    return ""


def _ersetzt(text: str, abschnitt: str, schluessel: str, wert: str) -> str:
    """`text` mit `schluessel = wert` im Abschnitt; alle anderen Zeilen bleiben unverändert."""
    ende_zeichen = "\r\n" if "\r\n" in text else "\n"
    zeilen = re.findall(r"[^\n]*\n|[^\n]+$", text)
    name = re.escape(schluessel)
    zuweisung = f"{schluessel} = {wert}"
    im_abschnitt, einfuegen, i = False, None, 0
    while i < len(zeilen):
        kopf = re.match(r"\s*(\[\[?)\s*([^\[\]=]+?)\s*\]\]?\s*(#.*)?$", zeilen[i].rstrip("\r\n"))
        if kopf:
            im_abschnitt = kopf[1] == "[" and kopf[2] == abschnitt
            i += 1
            if im_abschnitt:
                einfuegen = i
            continue
        if "=" not in zeilen[i] or zeilen[i].lstrip().startswith("#"):
            i += 1
            continue
        # ein Wert kann über mehrere Zeilen gehen (Listen, mehrzeilige Zeichenketten)
        ende = i + 1
        while ende < len(zeilen) and _als_toml("".join(zeilen[i:ende])) is None:
            ende += 1
        if im_abschnitt:
            treffer = re.match(rf"""(\s*(?:{name}|"{name}"|'{name}')\s*=\s*)""", zeilen[i])
            if treffer:
                alt = "".join(zeilen[i:ende])
                zeilenende = alt[len(alt.rstrip("\r\n")):]
                zeilen[i:ende] = [treffer[1] + wert + _kommentar(alt) + zeilenende]
                return "".join(zeilen)
            einfuegen = ende
        i = ende
    if einfuegen is None:  # Abschnitt fehlt
        if text and not text.endswith("\n"):
            text += ende_zeichen
        if text:
            text += ende_zeichen
        return f"{text}[{abschnitt}]{ende_zeichen}{zuweisung}{ende_zeichen}"
    if not zeilen[einfuegen - 1].endswith("\n"):
        zeilen[einfuegen - 1] += ende_zeichen
    zeilen.insert(einfuegen, zuweisung + ende_zeichen)
    return "".join(zeilen)


_schreibsperre = threading.Lock()  # Einrichtungsaufträge laufen in Threads und schreiben gleichzeitig


def wert_setzen(abschnitt: str, schluessel: str, wert: str | int | bool | list[str]) -> None:
    """Einen Wert in config.toml schreiben (atomar), Kommentare und andere Zeilen bleiben bytegleich."""
    with _schreibsperre:  # Lesen, Ändern, Schreiben am Stück: sonst ginge eine gleichzeitige Änderung verloren
        _wert_setzen(abschnitt, schluessel, wert)


def sprache_vom_setup(code: str) -> None:
    """Sprache der App nach dem Setup (017); `code` ist "" , wenn das System keine nennt. Leer in der Datei heißt neu: Sie kommt
    aus dem Zip oder der Vorlage. Fehlt die Zeile, ist die Installation älter als 017 und bleibt deutsch."""
    pfad = config_pfad()
    app = (_als_toml(pfad.read_text(encoding="utf-8")) or {}).get("app", {}) if pfad.exists() else {}
    if "sprache" not in app:
        wert_setzen("app", "sprache", "de")
    elif not app["sprache"] and code in ("de", "en"):
        wert_setzen("app", "sprache", code)


def _im_pfad(daten: dict, abschnitt: str) -> dict:
    """Tabelle entlang des Punkt-Pfads (`api.openai-1` → daten["api"]["openai-1"]); fehlt sie, ein leeres dict."""
    for teil in abschnitt.split("."):
        daten = daten.get(teil, {}) if isinstance(daten, dict) else {}
    return daten if isinstance(daten, dict) else {}


def _wert_setzen(abschnitt: str, schluessel: str, wert: str | int | bool | list[str]) -> None:
    pfad = config_pfad().resolve()  # ein Symlink bleibt erhalten
    text = pfad.read_bytes().decode("utf-8") if pfad.exists() else ""
    neu = _ersetzt(text, abschnitt, schluessel, _wert_toml(wert))
    # Schreibweisen wie `modell = { … }` kann _ersetzt nicht ändern: dann lieber nichts schreiben
    if _im_pfad(_als_toml(neu) or {}, abschnitt).get(schluessel) != wert:
        raise ValueError(tx("[{abschnitt}] {schluessel} lässt sich in {name} nicht automatisch ändern",
                            abschnitt=abschnitt, schluessel=schluessel, name=pfad.name))
    _atomar_schreiben(pfad, neu.encode("utf-8"))


def _atomar_schreiben(pfad: Path, daten: bytes) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=pfad.parent, prefix=f".{pfad.name}.")
    try:
        with os.fdopen(fd, "wb") as f:  # binär: Zeilenenden nicht umwandeln
            f.write(daten)
        if pfad.exists():
            shutil.copymode(pfad, tmp)
        os.replace(tmp, pfad)
    finally:
        Path(tmp).unlink(missing_ok=True)
    laden.cache_clear()


def rohbytes() -> bytes | None:
    """Der heutige Inhalt von config.toml (für `zuruecksetzen`); None, wenn die Datei fehlt."""
    pfad = config_pfad().resolve()
    return pfad.read_bytes() if pfad.exists() else None


def zuruecksetzen(bytes_vorher: bytes | None) -> None:
    """config.toml auf den Stand `bytes_vorher` zurücksetzen (atomar; alles oder nichts bei mehreren Werten).
    None: die Datei hat vorher nicht existiert."""
    with _schreibsperre:
        _zuruecksetzen(bytes_vorher)


def _zuruecksetzen(bytes_vorher: bytes | None) -> None:
    pfad = config_pfad().resolve()
    if bytes_vorher is None:
        pfad.unlink(missing_ok=True)
        laden.cache_clear()
    else:
        _atomar_schreiben(pfad, bytes_vorher)


def _ohne_abschnitt(text: str, abschnitt: str) -> str:
    """`text` ohne die Tabelle `[abschnitt]` (Kopfzeile bis zur nächsten Kopfzeile). Kommentare direkt über der
    nächsten Kopfzeile gehören zu dieser und bleiben; alle anderen Zeilen bleiben unverändert."""
    zeilen = re.findall(r"[^\n]*\n|[^\n]+$", text)
    start = ende = None
    i = 0
    while i < len(zeilen):
        kopf = re.match(r"\s*(\[\[?)\s*([^\[\]=]+?)\s*\]\]?\s*(#.*)?$", zeilen[i].rstrip("\r\n"))
        if kopf:
            if start is not None:
                ende = i
                break
            if kopf[1] == "[" and kopf[2] == abschnitt:
                start = i
            i += 1
            continue
        if "=" not in zeilen[i] or zeilen[i].lstrip().startswith("#"):
            i += 1
            continue
        fertig = i + 1  # ein Wert kann über mehrere Zeilen gehen
        while fertig < len(zeilen) and _als_toml("".join(zeilen[i:fertig])) is None:
            fertig += 1
        i = fertig
    if start is None:
        return text
    if ende is None:
        ende = len(zeilen)
        while start > 0 and not zeilen[start - 1].strip():  # letzter Abschnitt: keine Leerzeilen davor zurücklassen
            start -= 1
    else:
        while ende - 1 > start and zeilen[ende - 1].lstrip().startswith("#"):
            ende -= 1  # Kommentar der nächsten Tabelle
    return "".join(zeilen[:start] + zeilen[ende:])


def abschnitt_entfernen(abschnitt: str) -> None:
    """Die Tabelle `[abschnitt]` aus config.toml entfernen (atomar); andere Zeilen bleiben bytegleich. Fehlt sie:
    nichts tun."""
    with _schreibsperre:
        pfad = config_pfad().resolve()
        if not pfad.exists():
            return
        text = pfad.read_bytes().decode("utf-8")
        neu = _ohne_abschnitt(text, abschnitt)
        if neu == text:
            return
        daten = _als_toml(neu)
        if daten is None or _im_pfad(daten, abschnitt):
            raise ValueError(tx("[{abschnitt}] lässt sich in {name} nicht automatisch entfernen",
                                abschnitt=abschnitt, name=pfad.name))
        fd, tmp = tempfile.mkstemp(dir=pfad.parent, prefix=f".{pfad.name}.")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(neu.encode("utf-8"))
            shutil.copymode(pfad, tmp)
            os.replace(tmp, pfad)
        finally:
            Path(tmp).unlink(missing_ok=True)
        laden.cache_clear()


def auswahl_ergaenzen() -> list[str]:
    """Fehlende **neue** KIs hinten an [modell] auswahl anhängen (vorher config.toml.bak). Was jemand abgeheftet hat,
    kommt nicht wieder: `[modell] bekannt` merkt sich die eingebauten KIs, die die Datei schon kannte (Feature 010,
    T044). Fehlt `bekannt` (Datei nie über die Oberfläche geändert), gelten alle fehlenden als neu und `bekannt` wird nicht angelegt. Liefert die ergänzten."""
    laden.cache_clear()
    modell = laden()["modell"]
    auswahl = list(modell.get("auswahl") or [])
    eingebaut = ("claude_code", "gemini", "ollama")
    bekannt = modell.get("bekannt")
    fehlend = [ki for ki in eingebaut if ki not in auswahl and (bekannt is None or ki not in bekannt)]
    if fehlend:
        pfad = config_pfad()
        if pfad.exists():
            shutil.copy(pfad, pfad.with_name(pfad.name + ".bak"))
        wert_setzen("modell", "auswahl", auswahl + fehlend)
        if bekannt is not None:   # nur Dateien, die schon über die Oberfläche angeheftet wurden, führen die Liste
            wert_setzen("modell", "bekannt", list(eingebaut))
    return fehlend


def auswahl_abheften(ki: str) -> None:
    """Nimmt `ki` aus [modell] auswahl (ein gelöschtes Profil wird so automatisch abgeheftet). Bleibt nichts übrig,
    gilt `claude_code`."""
    auswahl = list(laden()["modell"].get("auswahl") or [])
    if ki not in auswahl:
        return
    rest = [k for k in auswahl if k != ki] or ["claude_code"]
    wert_setzen("modell", "auswahl", rest)


def node_befehl() -> str:
    """Node.js: GENUT_NODE, sonst die vom Setup mitgebrachte Version in .werkzeuge/node, sonst `node` aus dem PATH."""
    if os.environ.get("GENUT_NODE"):
        return os.environ["GENUT_NODE"]
    for kandidat in (WURZEL / ".werkzeuge" / "node" / "bin" / "node", WURZEL / ".werkzeuge" / "node" / "node.exe"):
        if kandidat.exists():
            return str(kandidat)
    return "node"


def projekte_ordner() -> Path:
    return Path(os.environ.get("GENUT_PROJEKTE") or daten_ordner() / "projekte")
