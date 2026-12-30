"""KIs aus der Oberfläche einrichten (specs/005b-ein-genut/research.md R8 bis R10, contracts/api.md).

Gemini wird sofort erledigt (Schlüssel prüfen und speichern). Alles, was länger dauert, läuft als
Einrichtungsauftrag in einem eigenen Thread: Claude installieren und anmelden, ein Ollama-Modell laden, Ollama starten.
Aufträge liegen nur im Speicher, je KI läuft höchstens einer, fertige bleiben 10 Minuten abrufbar.
Nach jedem Auftrag wird der Zwischenspeicher der Erkennung geleert, bevor der Auftrag als beendet gilt:
wer danach die Zustände abfragt, bekommt eine frische Prüfung (SC-003).

Kein Text eines Auftrags und keine Antwort enthält einen Schlüssel (SC-005). Installiert wird nur von
claude.ai (R10); Ollama selbst installiert nur das Setup (FR-018).

Testhaken: `_popen` (Unterprozesse), `_schlafen`, `_uhr`; Netz über `erkennung.transport`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from urllib.parse import urlsplit

import httpx

from ... import einstellungen, installation
from ...config import laden, wert_setzen
from ...modelle.claude_code import umgebung as claude_umgebung
from ...modelle.cli_vorlagen import UMGEBUNG_ENTFERNEN
from ...prozess import CREATE_NEW_PROCESS_GROUP, losgeloest, ohne_fenster
from . import daten, env, erkennung, modellwahl, rechner
from .daten import Einrichtungsauftrag, KiZustand
from ... import sprache
from ...sprache import tx

HALTEZEIT = 600.0        # Sekunden, die ein beendeter Auftrag abrufbar bleibt
INSTALLER_FRIST = 900.0  # Sekunden, dann wird der Installer beendet
ANMELDE_FRIST = 300.0    # Sekunden für die Anmeldung bei Claude im Browser
ANMELDE_TAKT = 10.0      # Sekunden zwischen zwei Fragen an Claude, ob die Anmeldung schon steht
STARTFRIST = 10.0        # Sekunden, die nach `ollama serve` auf /api/tags gewartet wird
LESEZEIT = 120.0         # Sekunden ohne neue Zeile von Ollama, dann gilt der Download als abgebrochen
MELDUNG_MAX = 300
NAME_MAX = 200
_GIB = 1024 ** 3

_log = logging.getLogger(__name__)

CLAUDE_INSTALLER_SH = "https://claude.ai/install.sh"
CLAUDE_INSTALLER_PS1 = "https://claude.ai/install.ps1"
_TITEL = {"claude_code": "Claude", "gemini": "Gemini", "ollama": tx("Lokal")}

# Testhaken
_popen: Callable[..., subprocess.Popen] = subprocess.Popen
_schlafen: Callable[[float], None] = time.sleep
_uhr: Callable[[], float] = time.monotonic


class Fehler(Exception):
    """Abgelehnte Anfrage: die Route antwortet mit `status` und `meldung` als `detail`."""

    def __init__(self, status: int, meldung: str):
        super().__init__(meldung)
        self.status, self.meldung = status, meldung


class AuftragFehler(Exception):
    """Ein Auftrag scheitert; die Meldung (ohne Schlüssel, ohne Pfade) landet im Auftrag."""


# ---------------------------------------------------------------- Aufträge


@dataclass
class _Eintrag:
    auftrag: Einrichtungsauftrag
    ende: float | None = None  # `_uhr()` beim Beenden


_sperre = threading.Lock()
_auftraege: dict[str, _Eintrag] = {}


def _aufraeumen() -> None:
    """Vergisst beendete Aufträge nach HALTEZEIT. Nur mit `_sperre` aufrufen."""
    jetzt = _uhr()
    for kennung in [k for k, e in _auftraege.items() if e.ende is not None and jetzt - e.ende > HALTEZEIT]:
        del _auftraege[kennung]


def laufend(ki: str) -> str | None:
    """Kennung des laufenden Auftrags dieser KI oder None."""
    with _sperre:
        return next((k for k, e in _auftraege.items() if e.auftrag.ki == ki and e.auftrag.status == "laeuft"), None)


def auftrag(kennung: str) -> Einrichtungsauftrag | None:
    """Kopie des Auftrags oder None (unbekannt oder schon vergessen)."""
    with _sperre:
        _aufraeumen()
        eintrag = _auftraege.get(kennung)
        return eintrag.auftrag.model_copy() if eintrag else None


def mit_auftrag(z: KiZustand) -> KiZustand:
    """Trägt die Kennung eines laufenden Auftrags ein, egal in welchem Zustand die KI gerade ist (während
    einer Installation kann Claude schon „problem“ sein, während eines Downloads Lokal noch „bereit“)."""
    return z.model_copy(update={"auftrag": laufend(z.name)})


def vergessen() -> None:
    """Nur für Tests: alle Aufträge vergessen (laufende Threads schreiben dann ins Leere)."""
    with _sperre:
        _auftraege.clear()


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-_]")
_STEUER = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _saeubern(text: str) -> str:
    """Eine Ausgabezeile lesbar machen: Farbcodes weg, bei Fortschrittszeilen mit \\r das letzte Stück."""
    if isinstance(text, sprache.Text):   # genuts eigener Satz: nur die Werte säubern
        return text.mit(_saeubern)
    text = _ANSI.sub("", str(text))
    text = next((t for t in reversed(text.split("\r")) if t.strip()), "")
    text = " ".join(_STEUER.sub("", text).split())
    return text if len(text) <= MELDUNG_MAX else text[: MELDUNG_MAX - 1] + "…"


def _melden(kennung: str, meldung: str | None = None, fortschritt: int | None = None, link: str = "") -> None:
    with _sperre:
        eintrag = _auftraege.get(kennung)
        if eintrag is None or eintrag.auftrag.status != "laeuft":
            return
        if meldung is not None and (text := _saeubern(meldung)):
            eintrag.auftrag.meldung = text
        if fortschritt is not None:
            eintrag.auftrag.fortschritt = max(0, min(100, int(fortschritt)))
        if link:
            eintrag.auftrag.link = link


def _beenden(kennung: str, status: str, meldung: str) -> None:
    with _sperre:
        eintrag = _auftraege.get(kennung)
        if eintrag is None:
            return
        a = eintrag.auftrag
        a.status, a.beendet, a.link = status, datetime.now(), ""
        a.meldung = _saeubern(meldung) or a.meldung
        if status == "fertig" and a.fortschritt is not None:
            a.fortschritt = 100
        eintrag.ende = _uhr()


Melden = Callable[..., None]  # melden(meldung=None, fortschritt=None, link="")


def _lauf(kennung: str, arbeit: Callable[[Melden], str]) -> None:
    try:
        meldung = arbeit(lambda meldung=None, fortschritt=None, **mehr: _melden(kennung, meldung, fortschritt, **mehr))
        status = "fertig"
    except AuftragFehler as e:
        meldung, status = sprache.roh(e), "fehler"
    except Exception:  # nie einen fremden Fehlertext zeigen: er könnte Pfade enthalten
        meldung, status = tx("Unerwarteter Fehler bei der Einrichtung"), "fehler"
    # Erst leeren, dann beenden: wer „fertig“ sieht und neu abfragt, bekommt keinen alten Zustand.
    erkennung.leeren()
    _beenden(kennung, status, meldung)


def starten(ki: str, schritt: str, arbeit: Callable[[Melden], str]) -> str:
    """Legt einen Auftrag an und startet `arbeit(melden)` in einem Thread. `arbeit` liefert die
    Schlussmeldung oder wirft AuftragFehler. Fehler(409), wenn für die KI schon einer läuft."""
    with _sperre:
        _aufraeumen()
        if any(e.auftrag.ki == ki and e.auftrag.status == "laeuft" for e in _auftraege.values()):
            raise Fehler(409, tx("Für {titel} läuft schon eine Einrichtung", titel=_TITEL[ki]))
        while (kennung := f"ke-{secrets.token_hex(4)}") in _auftraege:
            pass
        _auftraege[kennung] = _Eintrag(Einrichtungsauftrag(
            id=kennung, ki=ki, schritt=schritt, status="laeuft", gestartet=datetime.now()))
    threading.Thread(target=_lauf, args=(kennung, arbeit), daemon=True, name=f"ki-einrichten-{ki}").start()
    return kennung


def _nicht_laufend(ki: str) -> None:
    if laufend(ki):
        raise Fehler(409, tx("Für {titel} läuft schon eine Einrichtung", titel=_TITEL[ki]))


def _standard_nachziehen(ki: str) -> None:
    """Die eben eingerichtete KI wird Standard für neue Projekte, wenn die bisherige gar nicht eingerichtet ist (die
    Vorlage nennt Gemini). Ist sie nur gerade nicht erreichbar, bleibt die Wahl der Person."""
    try:
        bisher = laden()["modell"].get("standard")
        if bisher == ki or bisher not in erkennung.GEPRUEFT:
            return
        z = erkennung.pruefen(bisher)
        if z.zustand == "nicht_eingerichtet" or z.aktion in ("anmelden", "schluessel"):
            erkennung.leeren()
            einstellungen.aendern({"modell.standard": ki})
    except (einstellungen.EinstellungFehler, OSError, ValueError, KeyError) as e:
        _log.warning("Standard-KI nicht umgestellt: %s", type(e).__name__)


# ---------------------------------------------------------------- Gemini


def gemini_schluessel(roh: object) -> KiZustand:
    """Prüft den Schlüssel bei Google und speichert ihn nur bei Erfolg in `.env` (R10). Danach gilt er
    auch im laufenden Server (Umgebungsvariable) und die Erkennung prüft neu."""
    if not isinstance(roh, str) or not (schluessel := "".join(roh.split())):
        raise Fehler(400, tx("Bitte gib einen Schlüssel ein"))
    if not env.schluessel_gueltig(schluessel):  # auch: länger als 200 Zeichen
        raise Fehler(400, erkennung.SCHLUESSEL_ABGELEHNT)
    ergebnis = erkennung.gemini_schluessel_pruefen(schluessel, laden().get("gemini", {}).get("basis_url"))
    if ergebnis == "abgelehnt":
        raise Fehler(400, erkennung.SCHLUESSEL_ABGELEHNT)
    if ergebnis != "ok":
        raise Fehler(503, tx("Keine Verbindung zu Google. Nichts gespeichert."))
    try:
        env.schluessel_speichern(schluessel)
    except (OSError, ValueError):
        raise Fehler(500, tx("Der Schlüssel funktioniert, ließ sich aber nicht in .env speichern")) from None
    # `gemini.schluessel()` liest zuerst die Umgebung: Ein alter Wert dort würde sonst weiter gelten. Der neue bleibt in `.env`,
    # in der Umgebung bekäme ihn jedes Programm, das genUt startet.
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        os.environ.pop(name, None)
    _standard_nachziehen("gemini")
    erkennung.leeren()
    return erkennung.gemini_zustand("ok")


# ---------------------------------------------------------------- Claude


def _installer_befehl() -> list[str]:
    """Offizieller Installer (R8): installiert ohne Admin-Rechte nach ~/.local/bin."""
    if erkennung._windows():
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                f"irm {CLAUDE_INSTALLER_PS1} | iex"]
    # erst ganz laden: Bricht die Verbindung ab, liefe sonst ein halbes Skript
    return ["bash", "-c",
            "set -e; s=$(mktemp); trap 'rm -f \"$s\"' EXIT; if command -v curl >/dev/null 2>&1; "
            f"then curl -fsSL --proto '=https' --proto-redir '=https' -o \"$s\" {CLAUDE_INSTALLER_SH}; else wget -qO \"$s\" {CLAUDE_INSTALLER_SH}; fi; bash \"$s\" </dev/null"]


def _claude_pfad_eintragen(pfad: str) -> None:
    """Der Adapter ruft `[claude_code] befehl` auf. Findet der Server diesen Befehl nicht (typisch: frisch
    nach ~/.local/bin installiert, das nicht im PATH des Servers liegt), wird der volle Pfad eingetragen."""
    konfiguriert = str(laden().get("claude_code", {}).get("befehl") or "claude").strip()
    if shutil.which(konfiguriert) is None:
        wert_setzen("claude_code", "befehl", pfad)


def _manifest_eintragen(programm: str, pfad: str) -> None:
    """Merkt im Manifest (011), dass die App dieses Programm selbst installiert hat. Die Deinstallation nennt es im
    Bericht (entfernt wird es nie). Ein Fehler dabei ist nur ein Logeintrag: die Installation gilt trotzdem."""
    try:
        installation.eintragen("fremd", "nie", programm, pfad)
    except (OSError, ValueError) as e:
        _log.warning("Manifest: %s ließ sich nicht eintragen (%s)", programm, e)


def ohne_schluessel() -> dict[str, str]:
    """Umgebung für Installer und Ollama: Die Schlüssel der Anbieter gehen sie nichts an."""
    return {k: v for k, v in os.environ.items() if k.upper() not in UMGEBUNG_ENTFERNEN}


def _claude_installieren(melden: Melden) -> str:
    melden(tx("Lade den Installer von claude.ai …"))
    # Modulpfad einer PowerShell 7 nicht vererben: die Windows PowerShell findet damit ihre eigenen Befehle nicht
    umgebung = {k: v for k, v in ohne_schluessel().items() if k.upper() != "PSMODULEPATH"} | {"NO_COLOR": "1"}
    try:
        p = _popen(_installer_befehl(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                   env=umgebung, **ohne_fenster())
    except OSError:
        raise AuftragFehler(tx("Der Installer ließ sich nicht starten")) from None
    wecker = threading.Timer(INSTALLER_FRIST, p.kill)
    wecker.daemon = True
    wecker.start()
    letzte = ""
    try:
        for zeile in p.stdout:
            if text := _saeubern(zeile):
                letzte = text
                melden(text)
        code = p.wait()
    finally:
        wecker.cancel()
    if code != 0:
        raise AuftragFehler(tx("Installation fehlgeschlagen: {letzte}", letzte=letzte) if letzte else tx("Installation fehlgeschlagen"))
    pfad = erkennung.claude_befehl()
    if pfad is None:
        raise AuftragFehler(tx("Claude Code wurde nach der Installation nicht gefunden"))
    _manifest_eintragen("claude", pfad)
    try:
        _claude_pfad_eintragen(pfad)
    except ValueError:
        raise AuftragFehler(tx("Claude ist installiert, aber der Pfad ließ sich nicht in config.toml eintragen")) from None
    return tx("Claude Code ist installiert. Jetzt fehlt nur noch die Anmeldung.")


def claude_installieren() -> str:
    _nicht_laufend("claude_code")
    if erkennung.claude_befehl():
        raise Fehler(409, tx("Claude Code ist schon installiert"))
    return starten("claude_code", "installieren", _claude_installieren)


@dataclass
class _Anmeldung:
    prozess: subprocess.Popen
    abbruch: threading.Event


_anmeldung: _Anmeldung | None = None   # höchstens eine, denn je KI läuft höchstens ein Auftrag
_CODE = re.compile(r"[A-Za-z0-9._~#-]{1,4096}")
_ADRESSE = re.compile(r"https://[^\s\"'<>]+(?=\s)")   # erst mit dem Leerraum danach ist sie ganz da
_CLAUDE_SEITEN = ("claude.ai", "claude.com", "anthropic.com")


def _anmeldeseite(text: str) -> str:
    """Die Anmeldeseite aus der Ausgabe von `claude auth login`; andere Adressen zählen nicht."""
    for adresse in _ADRESSE.findall(_ANSI.sub("", text)):
        try:
            host = urlsplit(adresse).hostname or ""
        except ValueError:
            continue
        if any(host == s or host.endswith("." + s) for s in _CLAUDE_SEITEN):
            return adresse
    return ""


def _anmeldung_beenden(p: subprocess.Popen) -> None:
    """Nur Claude, nicht die Prozessgruppe: Der Browser kann ein Kind davon sein und soll offen bleiben. `stdout` bleibt
    dem Lesethread, denn auch der Browser kann sie offen halten."""
    if p.poll() is None:
        if os.name == "nt":   # npm-Installation: claude.cmd → node
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, **ohne_fenster())
        else:
            p.terminate()
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    try:
        p.stdin.close()
    except OSError:
        pass


def _claude_anmelden(befehl: str, melden: Melden) -> str:
    """`claude auth login` öffnet den Browser und wartet auf dessen Rückmeldung. Geht keiner auf, führt der Link zur Seite,
    und der Code von dort kommt über `claude_code_senden`. Von der Ausgabe wird nur der Link weitergegeben."""
    global _anmeldung
    melden(tx("Melde dich im Browser bei Claude an."))
    try:
        p = _popen([befehl, "auth", "login", "--claudeai"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   env=claude_umgebung(befehl) | {"NO_COLOR": "1"}, start_new_session=os.name != "nt",
                   **ohne_fenster(CREATE_NEW_PROCESS_GROUP))
    except OSError:
        raise AuftragFehler(tx("Die Anmeldung ließ sich nicht starten")) from None
    stand = _anmeldung = _Anmeldung(p, threading.Event())

    def lesen() -> None:
        text, gefunden = "", False
        try:
            while stueck := p.stdout.read1(4096):
                text = (text + stueck.decode("utf-8", "replace"))[-20000:]
                if not gefunden and (link := _anmeldeseite(text)):
                    gefunden = True
                    melden(link=link)
        except (OSError, ValueError):   # beim Beenden geschlossen
            pass

    threading.Thread(target=lesen, daemon=True, name="claude-anmeldung").start()
    beginn = geprueft = time.monotonic()
    abgelaufen = False
    try:
        while p.poll() is None and not stand.abbruch.wait(0.1):
            jetzt = time.monotonic()
            if abgelaufen := jetzt - beginn > ANMELDE_FRIST:
                break
            if jetzt - geprueft > ANMELDE_TAKT:
                if erkennung.claude_angemeldet(befehl) == "ja":
                    break
                geprueft = time.monotonic()
    finally:
        _anmeldung = None
        _anmeldung_beenden(p)
    if stand.abbruch.is_set():
        raise AuftragFehler(tx("Die Anmeldung wurde abgebrochen"))
    if erkennung.claude_angemeldet(befehl) not in ("ja", "unbekannt"):
        raise AuftragFehler(tx("Die Zeit für die Anmeldung ist abgelaufen") if abgelaufen else tx("Die Anmeldung hat nicht geklappt"))
    _standard_nachziehen("claude_code")
    return tx("Claude ist angemeldet")


def claude_anmelden() -> str:
    _nicht_laufend("claude_code")
    befehl = erkennung.claude_befehl()
    if not befehl:
        raise Fehler(404, tx("Claude Code ist nicht installiert"))
    if erkennung.claude_angemeldet(befehl) == "ja":
        erkennung.leeren()   # der gespeicherte Zustand „nicht angemeldet“ ist veraltet
        raise Fehler(409, tx("Claude ist schon angemeldet"))
    return starten("claude_code", "anmelden", lambda melden: _claude_anmelden(befehl, melden))


def claude_code_senden(roh: object) -> dict:
    """Der Code von der Anmeldeseite geht nur an den wartenden Prozess, nie in ein Protokoll."""
    if (stand := _anmeldung) is None:
        raise Fehler(409, tx("Gerade läuft keine Anmeldung"))
    code = roh.strip() if isinstance(roh, str) else ""
    if not _CODE.fullmatch(code):
        raise Fehler(400, tx("Dieser Code ist ungültig"))
    try:
        stand.prozess.stdin.write(code.encode("ascii") + b"\n")
        stand.prozess.stdin.flush()
    except (OSError, ValueError):
        raise Fehler(409, tx("Gerade läuft keine Anmeldung")) from None
    return {"ok": True}


def claude_anmelden_abbrechen() -> dict:
    if (stand := _anmeldung) is None:
        raise Fehler(409, tx("Gerade läuft keine Anmeldung"))
    stand.abbruch.set()
    return {"ok": True}


def beenden() -> None:
    """Beim Herunterfahren: Eine wartende Anmeldung bliebe sonst als Prozess übrig."""
    if stand := _anmeldung:
        stand.abbruch.set()
        _anmeldung_beenden(stand.prozess)


# ---------------------------------------------------------------- Ollama


def _tags_oder_503(url: str) -> list[dict]:
    tags = erkennung.ollama_modelle(url)
    if tags is None:
        raise Fehler(503, tx("Ollama ist nicht erreichbar"))
    return tags


def _tag_name(m: dict) -> str:
    return str(m.get("name") or m.get("model") or "")


def versteht_bilder(url: str, name: str) -> bool:
    """`POST /api/show`: `capabilities` enthält `vision` (R9). Ohne diese Angabe: nein."""
    try:
        r = erkennung.anfrage(httpx.Timeout(erkennung.ZEITLIMIT, connect=erkennung.VERBINDUNGSZEIT),
                              "POST", f"{url}/api/show", json={"model": name})
        r.raise_for_status()
        faehigkeiten = r.json().get("capabilities")
    except (httpx.HTTPError, ValueError, AttributeError):
        return False
    return isinstance(faehigkeiten, list) and "vision" in faehigkeiten


def _vorschlagsnamen() -> list[str]:
    return [m.name for m in daten.modelle_laden()]


def _ist_vorschlag(tag: str, vorschlaege: list[str]) -> bool:
    return any(erkennung.ollama_hat_modell([{"name": tag}], v) for v in vorschlaege)


def vorhandene_mit_bildern(url: str, tags: list[dict]) -> list[dict]:
    """Geladene Modelle mit Bildverständnis, die keine Vorschläge sind (die zeigt die Liste als
    „schon geladen“), in der Reihenfolge von Ollama."""
    vorschlaege = _vorschlagsnamen()
    kandidaten = [m for m in tags if _tag_name(m) and not _ist_vorschlag(_tag_name(m), vorschlaege)]
    if not kandidaten:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(kandidaten))) as pool:
        bilder = list(pool.map(lambda m: versteht_bilder(url, _tag_name(m)), kandidaten))
    return [m for m, ja in zip(kandidaten, bilder) if ja]


def _groesse_gb(m: dict) -> float:
    groesse = m.get("size")
    return round(groesse / _GIB, 1) if isinstance(groesse, (int, float)) and groesse > 0 else 0.0


def ollama_vorschlaege() -> dict:
    url = erkennung.ollama_url()
    tags = _tags_oder_503(url)
    profil = rechner.profil()
    geladen = [n for n in _vorschlagsnamen() if erkennung.ollama_hat_modell(tags, n)]
    liste = modellwahl.vorschlaege(profil, geladen)
    return {
        "profil": profil.model_dump(include={"ram_gb", "grafik", "grafik_gb", "frei_gb"}),
        "vorschlaege": [v.model_dump() for v in liste],
        "vorhanden": [{"name": _tag_name(m), "groesse_gb": _groesse_gb(m)}
                      for m in vorhandene_mit_bildern(url, tags)],
        "keins_gut": modellwahl.keins_gut(liste),
    }


def _modell_setzen(name: str) -> None:
    try:
        wert_setzen("ollama", "modell", name)
    except ValueError:
        raise AuftragFehler(tx("Das Modell ließ sich nicht in config.toml eintragen")) from None


MAX_ZEILE = 1024 * 1024
MAX_TEILE = 1000       # ein Modell besteht aus etwa fünf


def _gb(wert: float) -> str:
    return f"{wert / _GIB:.1f}".replace(".", ",")


def _zeilen(r: httpx.Response):
    """Wie `r.iter_lines()`, aber eine Zeile ohne Ende füllt nicht den Speicher."""
    rest = b""
    for stueck in r.iter_bytes():
        *zeilen, rest = (rest + stueck).split(b"\n")
        yield from zeilen
        if len(rest) > MAX_ZEILE:
            raise AuftragFehler(tx("Download abgebrochen: Ollama antwortet unlesbar"))
    yield rest


def _laden(url: str, name: str, melden: Melden) -> str:
    """`POST /api/pull` mit `stream: true` (R9). Der Fortschritt summiert `completed/total` über alle
    Teile (je `digest`) und fällt nie, auch wenn ein neuer Teil die Gesamtgröße erhöht."""
    melden(tx("Lade {name} herunter …", name=name), 0)
    teile: dict[str, tuple[float, float]] = {}
    bisher, fertig = 0, False
    zeit = httpx.Timeout(LESEZEIT, connect=erkennung.ZEITLIMIT)
    try:
        with erkennung._client(zeit) as c, c.stream(
                "POST", f"{url}/api/pull", json={"model": name, "stream": True}) as r:
            if r.status_code != 200:
                raise AuftragFehler(tx("Download abgebrochen: Ollama antwortet mit Fehler {status}",
                                       status=r.status_code))
            for zeile in _zeilen(r):
                try:
                    obj = json.loads(zeile) if zeile.strip() else None
                except ValueError:
                    obj = None
                if not isinstance(obj, dict):
                    continue
                if obj.get("error"):
                    raise AuftragFehler(tx("Download abgebrochen: {grund}", grund=_saeubern(obj['error'])))
                if obj.get("status") == "success":
                    fertig = True
                    continue
                gesamt, erledigt = obj.get("total"), obj.get("completed") or 0
                teil = str(obj.get("digest") or obj.get("status") or "")
                if (isinstance(gesamt, (int, float)) and gesamt > 0 and isinstance(erledigt, (int, float))
                        and (teil in teile or len(teile) < MAX_TEILE)):
                    teile[teil] = (min(erledigt, gesamt), gesamt)
                    summe_e, summe_g = sum(t[0] for t in teile.values()), sum(t[1] for t in teile.values())
                    bisher = max(bisher, min(99, int(summe_e * 100 / summe_g)))
                    melden(tx("Lade {name}: {geladen} von {gesamt} GB", name=name, geladen=_gb(summe_e), gesamt=_gb(summe_g)), bisher)
    except httpx.HTTPError:
        raise AuftragFehler(tx("Download abgebrochen: die Verbindung zu Ollama ist abgerissen")) from None
    if not fertig:
        raise AuftragFehler(tx("Download abgebrochen"))
    _modell_setzen(name)
    _standard_nachziehen("ollama")
    melden(fortschritt=100)
    return tx("{name} ist geladen und eingestellt", name=name)


def ollama_modell(roh: object) -> KiZustand | str:
    """Wählt ein Modell: ein Vorschlag oder ein geladenes Modell mit Bildverständnis. Ist es schon geladen,
    wird es sofort eingestellt (Rückgabe KiZustand), sonst startet der Download (Rückgabe Auftragskennung)."""
    name = roh.strip() if isinstance(roh, str) else ""
    if not name or len(name) > NAME_MAX:
        raise Fehler(400, tx("Unbekanntes Modell"))
    _nicht_laufend("ollama")
    url = erkennung.ollama_url()
    tags = _tags_oder_503(url)
    if name not in _vorschlagsnamen():
        treffer = [_tag_name(m) for m in vorhandene_mit_bildern(url, tags)
                   if erkennung.ollama_hat_modell([m], name)]
        if not treffer:
            raise Fehler(400, tx("Unbekanntes Modell"))
        name = treffer[0]
    if erkennung.ollama_hat_modell(tags, name):
        try:
            _modell_setzen(name)
        except AuftragFehler as e:
            raise Fehler(500, sprache.roh(e)) from None
        _standard_nachziehen("ollama")
        erkennung.leeren()
        return mit_auftrag(erkennung.zustand("ollama", neu=True))
    return starten("ollama", "herunterladen", lambda melden: _laden(url, name, melden))


def _serve_umgebung(url: str) -> dict[str, str]:
    """Steht in config.toml ein anderer lokaler Port als 11434, soll `ollama serve` dort lauschen."""
    umgebung = ohne_schluessel()
    teile = urlsplit(url)
    if teile.hostname in ("localhost", "127.0.0.1") and teile.port and teile.port != 11434:
        umgebung["OLLAMA_HOST"] = f"{teile.hostname}:{teile.port}"
    return umgebung


def _ollama_starten(programm: str, url: str, melden: Melden) -> str:
    """`ollama serve` losgelöst vom Server (wie `nohup … &` in setup.sh), dann bis zu 10 s warten."""
    melden(tx("Starte Ollama …"))
    try:
        _popen([programm, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
               env=_serve_umgebung(url), **losgeloest())
    except OSError:
        raise AuftragFehler(tx("Ollama ließ sich nicht starten")) from None
    ende = _uhr() + STARTFRIST
    while erkennung.ollama_modelle(url) is None:
        if _uhr() >= ende:
            raise AuftragFehler(tx("Ollama antwortet nach dem Start nicht"))
        _schlafen(0.5)
    return tx("Ollama läuft")


def ollama_starten() -> str:
    programm = erkennung.ollama_programm()
    if not programm:
        raise Fehler(404, tx("Ollama ist nicht installiert"))
    _nicht_laufend("ollama")
    url = erkennung.ollama_url()
    if erkennung.ollama_modelle(url) is not None:
        erkennung.leeren()  # der gespeicherte Zustand „läuft nicht“ ist veraltet
        raise Fehler(409, tx("Ollama läuft schon"))
    return starten("ollama", "starten", lambda melden: _ollama_starten(programm, url, melden))
