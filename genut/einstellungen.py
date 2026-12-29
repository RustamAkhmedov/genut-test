"""Register der Einstellungen, die die Oberfläche ändern darf (Feature 010, research R1).

Nur was hier steht, lässt sich über `PATCH /api/einstellungen` ändern; alles andere (`[server] host`,
`[claude_code] befehl`, API-Profile …) bleibt in `config.toml`. Das Register ist die eine Quelle für Prüfung,
Oberfläche und Tests (SC-001).
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

from . import config, farbschemata, funktionen, sprache, vorgang
from .modelle import api_profile, cli_profile
from .prozess import ohne_fenster
from .schema import Einstellungen
from .sprache import t, tx

KI_NAMEN = {"claude_code": "Claude", "gemini": "Gemini", "ollama": tx("Lokal")}
MAX_EINTRAEGE = 20

_AN_AUS_AUTO = (True, False, "auto")


class EinstellungFehler(ValueError):
    """Ungültiger Wunsch (400)."""
    status = 400


class Konflikt(EinstellungFehler):
    """Die Datei lässt sich gerade nicht ändern (409)."""
    status = 409


@dataclass(frozen=True)
class Einstellung:
    bereich: str                      # ki | aussehen | standards | daten
    abschnitt: str
    schluessel: str
    typ: str                          # int | bool | wahl | text | liste | wahl_oder_int
    name: str                         # Anzeigename (auch in Fehlermeldungen)
    min: int | None = None
    max: int | None = None
    werte: tuple | None = None        # erlaubte Werte (wahl); None = dynamisch bzw. frei
    neustart: bool = False
    modul: str | None = None          # nur anzeigen/ändern, wenn dieses Modul vorhanden ist
    nur_ausgabe: str | None = None    # nur in dieser Ausgabe (privat für Pages)
    max_laenge: int = 500             # text

    @property
    def id(self) -> str:
        return f"{self.abschnitt}.{self.schluessel}"

    @property
    def hilfe(self) -> str:
        return f"einst.{self.id}"

    @property
    def standard(self):
        return config.STANDARD[self.abschnitt][self.schluessel]


def _e(bereich, abschnitt, schluessel, typ, name, **kw) -> Einstellung:
    return Einstellung(bereich, abschnitt, schluessel, typ, name, **kw)


_SCHEMEN = tuple(farbschemata.KENNUNGEN)

EINSTELLUNGEN: tuple[Einstellung, ...] = (
    _e("ki", "modell", "standard", "wahl", tx("Standard-KI")),
    _e("ki", "modell", "auswahl", "liste", tx("KIs in der KI-Auswahl"), werte=tuple(KI_NAMEN)),
    _e("aussehen", "app", "sprache", "wahl", tx("Sprache"), werte=sprache.SPRACHEN),   # erst mit ENGLISCH_FERTIG sichtbar
    _e("aussehen", "aussehen", "schema", "wahl", tx("Farbschema der App"), werte=_SCHEMEN),
    _e("aussehen", "aussehen", "modus", "wahl", tx("Modus"), werte=("auto", "hell", "dunkel")),
    _e("aussehen", "aussehen", "schrift", "wahl", tx("Schriftgröße"), werte=("normal", "gross", "sehr_gross")),
    _e("aussehen", "aussehen", "lernseiten", "wahl", tx("Standard-Farbschema der Lernseiten"), werte=_SCHEMEN),
    _e("standards", "standards", "quiz_pro_thema", "int", tx("Quizfragen je Thema"), min=0, max=10),
    _e("standards", "standards", "karten", "wahl_oder_int", tx("Karteikarten"), min=1, max=10),
    _e("standards", "standards", "probeaufgaben_pro_thema", "int", tx("Probeaufgaben je Thema"), min=0, max=5),
    _e("standards", "standards", "erklaerstil", "wahl", tx("Erklärstil"), werte=("knapp", "ausfuehrlich")),
    _e("standards", "standards", "max_korrekturrunden", "int", tx("Korrekturrunden"), min=0, max=5),
    _e("standards", "standards", "farbschema", "wahl", tx("Farbschema der Lernseite"), werte=("standard", *_SCHEMEN)),
    _e("daten", "app", "rolle", "wahl", tx("Ich benutze genUt zum"), werte=("lernen", "unterrichten"), modul="lernraum"),
    _e("daten", "funktionen", "lernplan", "bool", tx("Lernplan"), modul="lernplan"),
    _e("daten", "funktionen", "wiederholung", "bool", tx("Heute fällig"), modul="wiederholung"),
    _e("daten", "funktionen", "arbeitsblatt", "bool", tx("Arbeitsblatt"), modul="arbeitsblatt"),
    _e("daten", "funktionen", "austausch", "bool", tx("Projekte teilen"), modul="austausch"),
    _e("daten", "funktionen", "pruefung", "wahl", tx("Mündliche Prüfung"), werte=_AN_AUS_AUTO, modul="pruefung"),
    _e("daten", "vorgaenge", "geduld", "wahl", tx("Nachfrage bei langer Dauer"), werte=("normal", "doppelt", "nie")),
    _e("daten", "aktualisierung", "pruefen", "bool", tx("Nach neuen Versionen suchen"), modul="aktualisierung"),
    _e("daten", "server", "port", "int", tx("Port"), min=1024, max=65535, neustart=True),
    _e("daten", "pages", "aktiv", "bool", tx("GitHub Pages"), nur_ausgabe="privat"),
    _e("daten", "pages", "repo_pfad", "text", tx("Pages-Ordner"), nur_ausgabe="privat"),
    _e("daten", "pages", "basis_url", "text", tx("Pages-Adresse"), nur_ausgabe="privat"),
)
NACH_ID = {e.id: e for e in EINSTELLUNGEN}


# ---------------------------------------------------------------- Sichtbarkeit und Werte

def sichtbar() -> list[Einstellung]:
    """Die Einträge, die es in dieser Version gibt: Modul vorhanden, Ausgabe passt."""
    module = set(funktionen.vorhanden())
    ausgabe = vorgang.ausgabe()
    return [e for e in EINSTELLUNGEN
            if (e.modul is None or e.modul in module) and (e.nur_ausgabe is None or e.nur_ausgabe == ausgabe)
            and (e.id != "app.sprache" or sprache.ENGLISCH_FERTIG)]


def _wert_in_datei(cfg: dict, e: Einstellung):
    wert = cfg.get(e.abschnitt, {}).get(e.schluessel, e.standard)
    return wert or "de" if e.id == "app.sprache" else wert   # leer = noch nicht festgelegt, gilt als Deutsch


def _erlaubt_text(e: Einstellung) -> str:
    if e.typ == "int":
        return tx("erlaubt sind {min} bis {max}", min=e.min, max=e.max)
    if e.typ == "wahl_oder_int":
        return tx("erlaubt sind „auto“ oder {min} bis {max}", min=e.min, max=e.max)
    if e.typ == "bool":
        return tx("erlaubt sind An und Aus")
    if e.typ == "liste":
        return tx("erlaubt sind {werte}", werte=", ".join(e.werte or ()))
    if e.typ == "text":
        return tx("erlaubt ist Text bis {max} Zeichen", max=e.max_laenge)
    if e.werte:
        return tx("erlaubt sind {werte}", werte=", ".join(
            t("An") if w is True else t("Aus") if w is False else str(w) for w in e.werte))
    return tx("ungültiger Wert")


def _form(e: Einstellung, wert):
    """Wert in Form und Bereich prüfen (ohne den Zustand der KIs). Liefert den normalisierten Wert oder wirft."""
    fehler = EinstellungFehler(tx("{name}: {erlaubt}.", name=e.name, erlaubt=_erlaubt_text(e)))
    if e.typ == "int":
        if isinstance(wert, bool) or not isinstance(wert, int) or not e.min <= wert <= e.max:
            raise fehler
        return wert
    if e.typ == "wahl_oder_int":
        if wert == "auto":
            return "auto"
        if isinstance(wert, bool) or not isinstance(wert, int) or not e.min <= wert <= e.max:
            raise fehler
        return wert
    if e.typ == "bool":
        if not isinstance(wert, bool):
            raise fehler
        return wert
    if e.typ == "text":
        if not isinstance(wert, str) or len(wert) > e.max_laenge or any(c in wert for c in "\r\n\x00"):
            raise fehler
        wert = wert.strip()
        if e.id == "pages.basis_url" and wert and not wert.startswith("https://"):
            raise EinstellungFehler(tx("{name}: erlaubt ist eine Adresse mit https:// oder leer.", name=e.name))
        return wert
    if e.typ == "liste":
        if not isinstance(wert, list) or not all(isinstance(w, str) for w in wert):
            raise fehler
        if not wert:
            raise EinstellungFehler(tx("Mindestens eine KI muss in der KI-Auswahl bleiben."))
        erlaubt = auswahl_moeglich() if e.id == "modell.auswahl" else (e.werte or ())
        if any(w not in erlaubt for w in wert):
            raise fehler
        return list(dict.fromkeys(wert))
    if e.id == "modell.standard":
        if not isinstance(wert, str) or not wert:
            raise fehler
        return wert
    # wahl
    if not any(wert == w and type(wert) is type(w) for w in (e.werte or ())):
        raise fehler
    return wert


def auswahl_moeglich() -> list[str]:
    """Alles, was im KI-Schalter angeheftet sein darf: die eingebauten KIs und die vorhandenen Profile (T044)."""
    return [*KI_NAMEN, *(f"api:{p.kennung}" for p in api_profile.alle()), *(f"cli:{p.kennung}" for p in cli_profile.alle())]


def werte(cfg: dict | None = None) -> dict:
    """Aktuelle Werte der sichtbaren Einträge; ein ungültiger Wert in der Datei gilt als Standard."""
    cfg = cfg if cfg is not None else config.laden()
    ergebnis = {}
    for e in sichtbar():
        try:
            ergebnis[e.id] = _form(e, _wert_in_datei(cfg, e))
        except EinstellungFehler:
            ergebnis[e.id] = e.standard
    return ergebnis


def ungueltige(cfg: dict | None = None) -> set[str]:
    """Kennungen, deren Wert in der Datei ungültig ist (die Oberfläche zeigt dann den Standard)."""
    cfg = cfg if cfg is not None else config.laden()
    schlecht = set()
    for e in sichtbar():
        try:
            _form(e, _wert_in_datei(cfg, e))
        except EinstellungFehler:
            schlecht.add(e.id)
    return schlecht


# ---------------------------------------------------------------- KI prüfen (gemeinsam mit PUT /api/ki)

def ki_pruefen(ki: str, eingerichtet: bool = True) -> None:
    """EinstellungFehler, wenn `ki` keine wählbare KI ist: bekannt, bei Profilen vorhanden und bereit. Mit
    `eingerichtet` zusätzlich: eine eingebaute KI darf nicht als „nicht eingerichtet“ erkannt sein."""
    if api_profile.kennung_von(ki):
        if api_profile.holen(ki) is None:
            raise EinstellungFehler(tx("Dieses API-Profil gibt es nicht (mehr)"))
        if not api_profile.bereit(ki):
            raise EinstellungFehler(tx("Dieses API-Profil hat keinen Schlüssel"))
        return
    if cli_profile.kennung_von(ki):
        if cli_profile.holen(ki) is None:
            raise EinstellungFehler(tx("Dieses Profil gibt es nicht (mehr)"))
        if not cli_profile.bereit(ki):
            raise EinstellungFehler(tx("Das Programm dieses Profils wurde nicht gefunden"))
        return
    if ki not in KI_NAMEN:
        raise EinstellungFehler(tx("unbekanntes Modell {ki}", ki=repr(ki)))
    if eingerichtet and funktionen.ki_bereit(ki) is False:  # None = unbekannt (ohne Modul ki_einrichtung)
        raise EinstellungFehler(tx("{ki} ist nicht eingerichtet", ki=KI_NAMEN[ki]))


def ki_wahl(cfg: dict | None = None) -> list[str]:
    """KIs, die als Standard wählbar sind: eingebaute KIs, die nicht als „nicht eingerichtet“ erkannt sind
    (ohne Erkennung: die aus `auswahl`), dazu bereite API- und CLI-Profile."""
    cfg = cfg if cfg is not None else config.laden()
    auswahl = cfg["modell"].get("auswahl") or []
    wahl = [n for n in KI_NAMEN
            if (funktionen.ki_bereit(n) is True) or (funktionen.ki_bereit(n) is None and n in auswahl)]
    wahl += [f"api:{p.kennung}" for p in api_profile.alle() if api_profile.bereit(p.kennung)]
    wahl += [f"cli:{p.kennung}" for p in cli_profile.alle() if cli_profile.bereit(p.kennung)]
    return wahl


def _wahlbar(ki: str) -> bool:
    try:
        ki_pruefen(ki)
    except EinstellungFehler:
        return False
    return True


def pruefen(id: str, wert):
    """Normalisierter Wert, oder `EinstellungFehler` mit einem Text für Menschen."""
    e = NACH_ID.get(id)
    if e is None or e not in sichtbar():
        raise EinstellungFehler(tx("Diese Einstellung gibt es nicht: {id}", id=id))
    wert = _form(e, wert)
    if e.id == "modell.standard":
        ki_pruefen(wert)
    return wert


# ---------------------------------------------------------------- Ändern (alles oder nichts)

def aendern(patch: dict) -> None:
    """Mehrere Werte in config.toml ändern: erst alles prüfen, dann nacheinander schreiben. Scheitert ein Wert beim
    Schreiben, ist die Datei danach bytegleich wie vorher."""
    if not isinstance(patch, dict) or not 1 <= len(patch) <= MAX_EINTRAEGE:
        raise EinstellungFehler(tx("Es sind 1 bis {max} Einstellungen auf einmal erlaubt.", max=MAX_EINTRAEGE))
    geprueft = {id: pruefen(id, wert) for id, wert in patch.items()}
    if "modell.auswahl" in geprueft and "modell.standard" not in geprueft:
        # Die Standard-KI darf abgeheftet werden: dann wird die erste bereite KI aus der Auswahl der neue Standard.
        neu_auswahl = geprueft["modell.auswahl"]
        if config.laden()["modell"].get("standard") not in neu_auswahl:
            geprueft["modell.standard"] = next((k for k in neu_auswahl if _wahlbar(k)), neu_auswahl[0])
    fehler = config.lesefehler()
    if fehler:
        raise Konflikt(tx("{name} ist fehlerhaft ({fehler}). Behebe den Fehler in der Datei.",
                          name=config.config_pfad().name, fehler=fehler))
    with config._schreibsperre:
        vorher = config.rohbytes()
        try:
            for id, wert in geprueft.items():
                e = NACH_ID[id]
                config._wert_setzen(e.abschnitt, e.schluessel, wert)
            if "modell.auswahl" in geprueft:   # was jemand abgeheftet hat, kommt beim Update nicht wieder
                config._wert_setzen("modell", "bekannt", list(KI_NAMEN))
        except Exception as fehler_beim_schreiben:
            config._zuruecksetzen(vorher)
            if isinstance(fehler_beim_schreiben, ValueError):
                raise Konflikt(sprache.roh(fehler_beim_schreiben)) from fehler_beim_schreiben
            raise


# ---------------------------------------------------------------- Standards für neue Projekte

def standards() -> Einstellungen:
    """`[standards]` als Projekt-Einstellungen; fehlende oder ungültige Werte → Code-Standard (R15)."""
    tabelle = config.laden().get("standards") or {}
    felder = {}
    for schluessel in Einstellungen.model_fields:
        if schluessel not in tabelle:
            continue
        try:
            Einstellungen.model_validate({schluessel: tabelle[schluessel]})
        except ValueError:
            continue
        felder[schluessel] = tabelle[schluessel]
    return Einstellungen(**felder)


# ---------------------------------------------------------------- Daten: Projektordner

def ordner_oeffnen_moeglich() -> bool:
    if vorgang.ausgabe() == "schule":
        return False
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _starte(befehl: list[str]) -> None:
    """Programm ohne Shell und ohne Ausgabe starten (Tests ersetzen das)."""
    subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, **ohne_fenster())


def ordner_oeffnen() -> None:
    if not ordner_oeffnen_moeglich():
        raise EinstellungFehler(tx("Ordner öffnen geht hier nicht"))
    ordner = config.projekte_ordner()
    ordner.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(ordner))  # noqa: S606  (nur Windows)
    elif sys.platform == "darwin":
        _starte(["open", str(ordner)])
    else:
        _starte(["xdg-open", str(ordner)])


# ---------------------------------------------------------------- Antwort von GET /api/einstellungen

def register_json() -> list[dict]:
    schlecht = ungueltige()
    ergebnis = []
    for e in sichtbar():
        eintrag = {"id": e.id, "bereich": e.bereich, "typ": e.typ, "name": e.name, "standard": e.standard,
                   "neustart": e.neustart, "hilfe": e.hilfe, "ungueltig": e.id in schlecht}
        if e.min is not None:
            eintrag["min"], eintrag["max"] = e.min, e.max
        if e.id == "modell.auswahl":
            eintrag["werte"] = auswahl_moeglich()
        elif e.werte is not None:
            eintrag["werte"] = list(e.werte)
        if e.typ == "text":
            eintrag["max_laenge"] = e.max_laenge
        ergebnis.append(eintrag)
    return ergebnis


def stand(aktiver_port: int | None = None) -> dict:
    """Alles, was die Einstellungsseite braucht (contracts/api.md). Keine Schlüssel, kein `host`, keine Adressen."""
    from .projekt import Projekt

    cfg = config.laden()
    return {
        "werte": werte(cfg),
        "register": register_json(),
        "ki_wahl": ki_wahl(cfg),
        "schemata": farbschemata.liste(),
        "daten": {"projekte_ordner": str(config.projekte_ordner()), "anzahl": len(Projekt.alle()),
                  "ordner_oeffnen": ordner_oeffnen_moeglich()},
        "info": {"version": vorgang.genut_version(), "ausgabe": vorgang.ausgabe(),
                 "config_pfad": str(config.config_pfad()), "module": funktionen.vorhanden()},
        "lesefehler": config.lesefehler(),
        "server_port_aktiv": aktiver_port if aktiver_port is not None else cfg["server"]["port"],
    }
