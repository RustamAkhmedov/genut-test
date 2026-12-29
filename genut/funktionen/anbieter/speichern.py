"""Profile speichern: genau das, was ein bestandener Verbindungstest geprüft hat (FR-011).

API-Profile: Der Schlüssel geht nur in die `.env` (`GENUT_API_<KENNUNG>_KEY`), alles andere in `config.toml` als
`[api.<kennung>]`. CLI-Profile (Abo-Programme, 009-Nachtrag): `[cli.<kennung>]` mit Name, Vorlage, Modell und Zeit des
Tests, nie ein Geheimnis. Kennungen und Namen sind über beide Tabellen eindeutig.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from ... import config, env_datei
from ...modelle import anbieter_vorlagen, api_profile, cli_profile
from ...projekt import Projekt
from . import verbindungstest
from .fehler import Fehler
from ...sprache import tx

MAX_NAME = 60


def url_pruefen(url: object) -> str:
    """Die Adresse bereinigt (ohne `/` am Ende) oder `Fehler(400)`: `http(s)://`, keine Zugangsdaten in der Adresse."""
    if not isinstance(url, str) or not re.fullmatch(r"https?://\S+", url.strip(), re.I):
        raise Fehler(400, tx("Die Adresse muss mit http:// oder https:// beginnen"))
    url = url.strip().rstrip("/")
    try:
        teile = urlsplit(url)
        zugangsdaten = teile.username is not None or teile.password is not None or "@" in teile.netloc
        host = teile.hostname
    except ValueError:
        raise Fehler(400, tx("Die Adresse ist ungültig")) from None
    if zugangsdaten:
        raise Fehler(400, tx("Die Adresse darf keinen Benutzernamen und kein Passwort enthalten"))
    if not host:
        raise Fehler(400, tx("Die Adresse ist ungültig"))
    return url


def kennung_neu(vorlage: str) -> str:
    """`<vorlage>-<n>`, n = höchste vorhandene Nummer dieser Vorlage + 1, gezählt über `[api.*]` und `[cli.*]` (auch
    ungültige Einträge zählen mit): eine Kennung gehört nie zu zwei Profilen."""
    cfg = config.laden()
    muster = re.compile(rf"{re.escape(vorlage)}-(\d+)")
    nummern = [int(m.group(1)) for tabelle in ("api", "cli") if isinstance(cfg.get(tabelle), dict)
               for k in cfg[tabelle] if (m := muster.fullmatch(k))]
    return f"{vorlage}-{max(nummern, default=0) + 1}"


def _namen() -> set[str]:
    """Alle Profilnamen (API und CLI), ohne Unterschied zwischen Groß und klein."""
    return {p.name.casefold() for p in (*api_profile.alle(), *cli_profile.alle())}


def name_waehlen(name: object, vorschlag: str, vorhanden: set[str] | None = None) -> str:
    """Der Name des neuen API-Profils: 1–60 Zeichen, eindeutig (Groß/klein egal). Leer → Vorschlag, bei Kollision
    mit „ 2“, „ 3“ …"""
    vorhanden = _namen() if vorhanden is None else vorhanden
    if name is None or (isinstance(name, str) and not name.strip()):
        kandidat, n = vorschlag.strip()[:MAX_NAME].strip(), 1
        basis = kandidat
        while kandidat.casefold() in vorhanden:
            n += 1
            zusatz = f" {n}"
            kandidat = basis[:MAX_NAME - len(zusatz)].strip() + zusatz
        return kandidat
    if not isinstance(name, str) or len(name.strip()) > MAX_NAME:
        raise Fehler(400, tx("Der Name darf höchstens {max} Zeichen haben", max=MAX_NAME))
    name = name.strip()
    if name.casefold() in vorhanden:
        raise Fehler(409, tx("Diesen Namen gibt es schon"))
    return name


def anlegen(test_id: object, name: object, fuer: object, slug: object) -> dict:
    """Speichert das getestete API-Profil. `Fehler(404)` bei unbekanntem/verfallenem Test, `Fehler(409)` bei nicht
    bestandenem Test oder doppeltem Namen. Alle Prüfungen laufen vor dem Entnehmen, damit ein Fehler den Test nicht
    verbraucht."""
    if not isinstance(test_id, str):
        raise Fehler(404, tx("Test nicht gefunden"))
    z = verbindungstest.zustand(test_id)
    if z is None:
        raise Fehler(404, tx("Test nicht gefunden"))
    if z["zustand"] != "bestanden":
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    cli = verbindungstest.art_von(test_id) == "cli"
    if fuer not in (None, "projekt", "standard"):
        raise Fehler(400, tx("Ungültige Angabe für „fuer“"))
    projekt = None
    if fuer == "projekt":
        if not isinstance(slug, str) or not slug:
            raise Fehler(400, tx("Projekt fehlt"))
        try:
            projekt = Projekt.laden(slug)
        except FileNotFoundError:
            raise Fehler(404, tx("Projekt {slug} nicht gefunden", slug=slug)) from None
    gewaehlt = name_waehlen(name, z["vorschlag_name"])
    werte = verbindungstest.entnehmen(test_id)
    if werte is None:   # zwischen Prüfung und Entnehmen von einem anderen Aufruf übernommen
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    if cli:
        return _cli_anlegen(werte, gewaehlt, fuer, projekt)
    url = url_pruefen(werte["url"])
    kennung = kennung_neu(werte["vorlage"])
    abschnitt = f"api.{kennung}"
    schluessel = werte["schluessel"]
    env = api_profile.env_name(kennung)
    try:
        if schluessel:
            env_datei.setzen(env, schluessel)
        config.wert_setzen(abschnitt, "name", gewaehlt)
        config.wert_setzen(abschnitt, "vorlage", werte["vorlage"])
        config.wert_setzen(abschnitt, "url", url)
        config.wert_setzen(abschnitt, "modell", werte["modell"])
        if werte["json_stufe"]:
            config.wert_setzen(abschnitt, "json_stufe", werte["json_stufe"])
        config.wert_setzen(abschnitt, "getestet", werte["getestet"])
    except (OSError, ValueError):
        # nichts halb gespeichert zurücklassen
        for aufraeumen in (lambda: config.abschnitt_entfernen(abschnitt), lambda: env_datei.entfernen(env)):
            try:
                aufraeumen()
            except (OSError, ValueError):
                pass
        raise Fehler(500, tx("Das API-Profil konnte nicht gespeichert werden")) from None
    ki = f"api:{kennung}"
    if fuer == "projekt" and projekt is not None:
        m = projekt.meta()
        m.modell = ki
        projekt.meta_speichern(m)
    elif fuer == "standard":
        config.wert_setzen("modell", "standard", ki)
    return {"ki": ki, "kennung": kennung, "name": gewaehlt, "modell": werte["modell"], "vorlage": werte["vorlage"],
            "maske": api_profile.maske(schluessel)}


def _cli_anlegen(werte: dict, name: str, fuer: object, projekt: Projekt | None) -> dict:
    """Schreibt `[cli.<kennung>]` und setzt es, wenn gewünscht, für das Projekt bzw. als Standard."""
    kennung = kennung_neu(werte["vorlage"])
    abschnitt = f"cli.{kennung}"
    try:
        config.wert_setzen(abschnitt, "name", name)
        config.wert_setzen(abschnitt, "vorlage", werte["vorlage"])
        config.wert_setzen(abschnitt, "modell", werte["modell"])
        config.wert_setzen(abschnitt, "getestet", werte["getestet"])
    except (OSError, ValueError):
        try:
            config.abschnitt_entfernen(abschnitt)
        except (OSError, ValueError):
            pass
        raise Fehler(500, tx("Das Profil konnte nicht gespeichert werden")) from None
    ki = f"cli:{kennung}"
    if fuer == "projekt" and projekt is not None:
        m = projekt.meta()
        m.modell = ki
        projekt.meta_speichern(m)
    elif fuer == "standard":
        config.wert_setzen("modell", "standard", ki)
    return {"ki": ki, "kennung": kennung, "name": name, "modell": werte["modell"], "vorlage": werte["vorlage"]}


def vorlagen_liste() -> list[dict]:
    return [{"kennung": v.kennung, "name": v.name, "url": v.url, "schluessel": v.schluessel, "lokal": v.lokal,
             "schluessel_seite": v.schluessel_seite, "empfohlen": v.empfohlen, "hinweis": v.hinweis}
            for v in anbieter_vorlagen.VORLAGEN.values()]


# ---------------------------------------------------------------- Verwalten (Grundlage für 010, FR-005a)

def _vorhandenes(kennung: object) -> api_profile.ApiProfil:
    if not isinstance(kennung, str) or (profil := api_profile.holen(kennung)) is None:
        raise Fehler(404, tx("Dieses API-Profil gibt es nicht"))
    return profil


def _projektzahl(ki: str) -> int:
    n = 0
    for p in Projekt.alle():
        try:
            n += p.meta().modell == ki
        except (OSError, ValueError):   # ein defektes Projekt darf die Verwaltung nicht stören
            continue
    return n


def liste() -> list[dict]:
    """Alle API-Profile für die Verwaltungsansicht (mit Adresse, aber nie mit Schlüssel)."""
    ergebnis = []
    for p in api_profile.alle():
        schluessel = api_profile.schluessel(p.kennung)
        ki = f"api:{p.kennung}"
        ergebnis.append({"ki": ki, "kennung": p.kennung, "name": p.name, "vorlage": p.vorlage, "url": p.url,
                         "modell": p.modell, "getestet": p.getestet, "schluessel_gesetzt": bool(schluessel),
                         "maske": api_profile.maske(schluessel), "bereit": api_profile.bereit(ki),
                         "projekte": _projektzahl(ki)})
    return ergebnis


def umbenennen(kennung: object, name: object) -> dict:
    """Neuer Name (1–60 Zeichen, eindeutig; der eigene alte Name zählt nicht als Kollision)."""
    profil = _vorhandenes(kennung)
    if not isinstance(name, str) or not name.strip():
        raise Fehler(400, tx("Bitte gib einen Namen ein"))
    andere = _namen() - {profil.name.casefold()}
    gewaehlt = name_waehlen(name, "", andere)
    config.wert_setzen(f"api.{profil.kennung}", "name", gewaehlt)
    return {"ki": f"api:{profil.kennung}", "kennung": profil.kennung, "name": gewaehlt}


def uebernehmen(kennung: object, test_id: object) -> dict:
    """Übernimmt Adresse, Modell, JSON-Stufe und – falls neu eingegeben – den Schlüssel aus einem bestandenen Test
    für genau dieses API-Profil (Modell wechseln, Schlüssel tauschen). Alle Prüfungen laufen vor dem Entnehmen."""
    profil = _vorhandenes(kennung)
    if not isinstance(test_id, str):
        raise Fehler(404, tx("Test nicht gefunden"))
    z = verbindungstest.zustand(test_id)
    if z is None:
        raise Fehler(404, tx("Test nicht gefunden"))
    if z["zustand"] != "bestanden":
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    if verbindungstest.art_von(test_id) != "api" or verbindungstest.ziel_von(test_id) != profil.kennung:
        raise Fehler(409, tx("Der Verbindungstest gehört zu einem anderen API-Profil"))
    werte = verbindungstest.entnehmen(test_id)
    if werte is None:
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    if werte["vorlage"] != profil.vorlage:
        raise Fehler(409, tx("Der Verbindungstest passt nicht zu diesem API-Profil"))
    url = url_pruefen(werte["url"])
    abschnitt = f"api.{profil.kennung}"
    schluessel = werte["schluessel"]
    try:
        if schluessel:
            env_datei.setzen(api_profile.env_name(profil.kennung), schluessel)
        config.wert_setzen(abschnitt, "url", url)
        config.wert_setzen(abschnitt, "modell", werte["modell"])
        if werte["json_stufe"]:
            config.wert_setzen(abschnitt, "json_stufe", werte["json_stufe"])
        config.wert_setzen(abschnitt, "getestet", werte["getestet"])
    except (OSError, ValueError):
        raise Fehler(500, tx("Das API-Profil konnte nicht geändert werden")) from None
    return {"ki": f"api:{profil.kennung}", "kennung": profil.kennung, "name": profil.name, "modell": werte["modell"],
            "vorlage": profil.vorlage, "maske": api_profile.maske(api_profile.schluessel(profil.kennung))}


def _ersatz_standard(ohne: str) -> str:
    """Die erste bereite KI aus `[modell] auswahl` (nicht `ohne`), sonst `claude_code`."""
    from ... import funktionen
    for ki in config.laden()["modell"].get("auswahl") or []:
        if ki == ohne or not isinstance(ki, str):
            continue
        if api_profile.kennung_von(ki):
            if api_profile.bereit(ki):
                return ki
        elif cli_profile.kennung_von(ki):
            if cli_profile.bereit(ki):
                return ki
        elif funktionen.ki_bereit(ki) is not False:
            return ki
    return "claude_code"


def loeschen(kennung: object) -> dict:
    """Entfernt `[api.<kennung>]` und den Schlüssel in der `.env`. Projekte bleiben unverändert (FR-005); war es der
    Standard für neue Projekte, wird er umgestellt."""
    profil = _vorhandenes(kennung)
    ki = f"api:{profil.kennung}"
    betroffen = _projektzahl(ki)
    try:
        config.abschnitt_entfernen(f"api.{profil.kennung}")
        env_datei.entfernen(api_profile.env_name(profil.kennung))
        config.auswahl_abheften(ki)
        if config.laden()["modell"].get("standard") == ki:
            config.wert_setzen("modell", "standard", _ersatz_standard(ki))
    except (OSError, ValueError):
        raise Fehler(500, tx("Das API-Profil konnte nicht gelöscht werden")) from None
    return {"projekte": betroffen}


# ---------------------------------------------------------------- CLI-Profile verwalten (eigene Pfade, 009-Nachtrag)

def _cli_vorhandenes(kennung: object) -> cli_profile.CliProfil:
    if not isinstance(kennung, str) or not cli_profile.KENNUNG.fullmatch(kennung) \
            or (profil := cli_profile.holen(kennung)) is None:
        raise Fehler(404, tx("Dieses Profil gibt es nicht"))
    return profil


def cli_liste() -> list[dict]:
    """Alle CLI-Profile für die Verwaltungsansicht (nie mit Pfaden)."""
    ergebnis = []
    for p in cli_profile.alle():
        ki = f"cli:{p.kennung}"
        ergebnis.append({"ki": ki, "kennung": p.kennung, "name": p.name, "vorlage": p.vorlage, "modell": p.modell,
                         "getestet": p.getestet, "bereit": cli_profile.bereit(ki), "projekte": _projektzahl(ki)})
    return ergebnis


def cli_umbenennen(kennung: object, name: object) -> dict:
    """Neuer Name (1–60 Zeichen, über API und CLI eindeutig; der eigene alte Name zählt nicht als Kollision)."""
    profil = _cli_vorhandenes(kennung)
    if not isinstance(name, str) or not name.strip():
        raise Fehler(400, tx("Bitte gib einen Namen ein"))
    andere = _namen() - {profil.name.casefold()}
    gewaehlt = name_waehlen(name, "", andere)
    config.wert_setzen(f"cli.{profil.kennung}", "name", gewaehlt)
    return {"ki": f"cli:{profil.kennung}", "kennung": profil.kennung, "name": gewaehlt}


def cli_uebernehmen(kennung: object, test_id: object) -> dict:
    """Übernimmt Modell und Testzeit aus einem bestandenen CLI-Test für genau dieses Profil (Modell wechseln)."""
    profil = _cli_vorhandenes(kennung)
    if not isinstance(test_id, str):
        raise Fehler(404, tx("Test nicht gefunden"))
    z = verbindungstest.zustand(test_id)
    if z is None:
        raise Fehler(404, tx("Test nicht gefunden"))
    if z["zustand"] != "bestanden":
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    if verbindungstest.art_von(test_id) != "cli" or verbindungstest.ziel_von(test_id) != profil.kennung:
        raise Fehler(409, tx("Der Verbindungstest gehört zu einem anderen Profil"))
    werte = verbindungstest.entnehmen(test_id)
    if werte is None:
        raise Fehler(409, tx("Der Verbindungstest ist nicht bestanden"))
    if werte["vorlage"] != profil.vorlage:
        raise Fehler(409, tx("Der Verbindungstest passt nicht zu diesem Profil"))
    abschnitt = f"cli.{profil.kennung}"
    try:
        config.wert_setzen(abschnitt, "modell", werte["modell"])
        config.wert_setzen(abschnitt, "getestet", werte["getestet"])
    except (OSError, ValueError):
        raise Fehler(500, tx("Das Profil konnte nicht geändert werden")) from None
    return {"ki": f"cli:{profil.kennung}", "kennung": profil.kennung, "name": profil.name, "modell": werte["modell"],
            "vorlage": profil.vorlage}


def cli_loeschen(kennung: object) -> dict:
    """Entfernt `[cli.<kennung>]`. Projekte bleiben unverändert; war es der Standard für neue Projekte, wird er
    umgestellt."""
    profil = _cli_vorhandenes(kennung)
    ki = f"cli:{profil.kennung}"
    betroffen = _projektzahl(ki)
    try:
        config.abschnitt_entfernen(f"cli.{profil.kennung}")
        config.auswahl_abheften(ki)
        if config.laden()["modell"].get("standard") == ki:
            config.wert_setzen("modell", "standard", _ersatz_standard(ki))
    except (OSError, ValueError):
        raise Fehler(500, tx("Das Profil konnte nicht gelöscht werden")) from None
    return {"projekte": betroffen}
