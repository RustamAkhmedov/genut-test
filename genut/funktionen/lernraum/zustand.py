"""Der Raum im Arbeitsspeicher (specs/016-lernraum/data-model.md).

Eine Sperre und eine laufende Nummer für alles: Jede Änderung stempelt ihren Abschnitt mit der nächsten Nummer, eine
Abfrage bekommt nur die Abschnitte, die jünger sind als ihre letzte (research R6). Die Nummern laufen über Räume und
Neustarts hinweg weiter, damit keine offene Seite etwas verpasst.

Namen, Sitzungen und Geräte stehen nur hier, nie in einer Datei oder einem Protokoll (FR-024).
"""
from __future__ import annotations

import itertools
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

MAX_TEILNEHMER = 60     # Plätze je Quelle (Adresse), für eine ganze Klasse reichlich
MAX_GESAMT = 180        # Plätze im Raum
MAX_NAME = 30
DA_S = 30             # „da“ heißt: Abfrage in den letzten 30 s
NIE_DA_S = 10         # wer nach dem Beitreten nie etwas abgefragt hat, verliert in einem vollen Raum so schnell den Platz
MAX_VERSUCHE = 90     # neue Leute je Minute und Quelle: Eine ganze Klasse im Schulnetz teilt sich eine Adresse
MAX_VERDRAENGT = 240  # so viele Leute ohne Platz merkt sich der Raum
MAX_DATEIEN = 20
MAX_FRAGEN = 30
MAX_TEXT = 500
MAX_NACHRICHTEN = 300
NAME_ANZAHL, NAME_S = 3, 60   # höchstens so viele Namenswechsel je Person in so vielen Sekunden
CHAT_ANZAHL, CHAT_S = 5, 10   # höchstens so viele Nachrichten je Person in so vielen Sekunden
LEHRPERSON = "lehrperson"     # Absender der Lehrperson; IDs von Teilnehmern sind Hex, können also nie so lauten
WENIGE = 5            # darunter lässt sich aus den Summen auf Einzelne schließen (FR-020)

SPERRE = threading.RLock()
_zaehler = itertools.count(int(time.time() * 1000))
_letzte = next(_zaehler)

_GERAET = re.compile(r"[A-Za-z0-9_-]{16,64}")


def naechste_nr() -> int:
    """Nur mit gehaltener `SPERRE` aufrufen."""
    global _letzte
    _letzte = next(_zaehler)
    return _letzte


def letzte_nr() -> int:
    return _letzte


class Abgelehnt(Exception):
    """`grund` geht als Kennung an die Seite, sie hat die Texte dazu."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


def name_bereinigen(roh) -> str:
    """Fremde Eingabe zu 1 bis 30 Zeichen ohne Steuer- und Richtungszeichen. `Abgelehnt("name")` sonst."""
    if not isinstance(roh, str) or len(roh) > 500:
        raise Abgelehnt("name")
    text = re.sub(r"\s", " ", unicodedata.normalize("NFC", roh))
    text = "".join(c for c in text if not unicodedata.category(c).startswith("C"))
    text = re.sub(r" +", " ", text).strip()
    if not 1 <= len(text) <= MAX_NAME:
        raise Abgelehnt("name")
    return text


def text_bereinigen(roh) -> str:
    """Chatnachricht mit 1 bis 500 Zeichen: Zeilen bleiben, Leerzeilen, Steuer- und Richtungszeichen nicht."""
    if not isinstance(roh, str) or len(roh) > 4 * MAX_TEXT:
        raise Abgelehnt("text")
    text = re.sub(r"[^\S\n]+", " ", re.sub(r"\r\n?", "\n", unicodedata.normalize("NFC", roh)))
    # U+200D verbindet zusammengesetzte Emojis
    text = "".join(c for c in text if c in "\n\u200d" or not unicodedata.category(c).startswith("C"))
    text = re.sub(r" *\n[ \n]*", "\n", text).strip(" \n\u200d")
    if not 1 <= len(text) <= MAX_TEXT:
        raise Abgelehnt("text")
    return text


@dataclass(eq=False)
class Teilnehmer:
    id: str
    name: str
    sitzung: str
    abruf: str
    blick: str              # nur in der Adresse einer Lernseite, die ihr Skript lesen kann: öffnet nichts anderes
    geraet: str
    zuletzt_da: float
    war_da: bool = False    # hat schon einmal etwas abgefragt
    stumm: bool = False
    nr: int = 0             # letzte Änderung des Abschnitts „ich“
    nr_antworten: int = 0   # … und des Abschnitts „antworten“
    quelle: str = ""        # Adresse beim Beitritt, nur im Speicher (FR-024)
    chat_zeiten: deque[float] = field(default_factory=lambda: deque(maxlen=CHAT_ANZAHL))
    name_zeiten: deque[float] = field(default_factory=lambda: deque(maxlen=NAME_ANZAHL))


@dataclass(eq=False)
class Nachricht:
    von: str                # Teilnehmer-ID oder `LEHRPERSON`, nie aus der Anfrage (FR-023)
    name: str               # folgt einer Namensänderung, bei der Lehrperson leer
    text: str
    zeit: int               # Sekunden seit 1970, die Seite zeigt die Uhrzeit
    nr: int
    id: str = field(default_factory=lambda: secrets.token_hex(8))


@dataclass(eq=False)
class Freigabe:
    """Lernseite oder Datei als Kopie zum Zeitpunkt der Freigabe. `ansicht` und `laden` zeigen auf fertige Dateien,
    `gepackt` heißt: daneben liegt dieselbe Datei als `.gz`."""
    id: str
    art: str                       # "lernseite" | "datei"
    titel: str
    groesse: int
    laden: Path                    # Herunterladen
    dateiname: str
    ansicht: Path | None = None    # nur Lernseite
    slug: str | None = None        # nur lokal sichtbar
    nr: int = 0


@dataclass(eq=False)
class PaketFrage:
    """Fertig gerendert (fragen.py). `optionen_html` ist bei wahr/falsch leer: 0 heißt „Wahr“, 1 heißt „Falsch“."""
    id: str
    thema_id: str
    thema: str
    thema_html: str
    art: str                       # "mc" | "wahrfalsch"
    frage_html: str
    optionen_html: list[str]
    anzahl: int                    # Zahl der Antwortmöglichkeiten
    richtig: int
    erklaerung_html: str


@dataclass(eq=False)
class Paket:
    slug: str                      # nur lokal sichtbar
    titel: str
    fragen: list[PaketFrage]
    zeichen: str                   # Zeichenvorrat der Formeln und deren CSS (R9)
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    offen: bool = True
    nr: int = 0                    # Zeitpunkt der Freigabe
    summen: dict[str, list[int]] = field(default_factory=dict)              # Frage -> Anzahl je Option
    antworten: dict[str, dict[str, int]] = field(default_factory=dict)      # Teilnehmer-ID -> Frage -> Option

    def __post_init__(self):
        self.summen = {f.id: [0] * f.anzahl for f in self.fragen}


def frage_dict(f: PaketFrage) -> dict:
    """Mit Lösung: nur für die Lehrperson."""
    return {"id": f.id, "art": f.art, "thema_html": f.thema_html, "frage_html": f.frage_html,
            "optionen_html": f.optionen_html, "richtig": f.richtig, "erklaerung_html": f.erklaerung_html}


def auswerten(fragen: list[tuple[str, list[int], int]]) -> dict:
    """Aus (Frage-ID, Anzahl je Option, richtige Option) die Auswertung: schwierigste Frage zuerst, ohne KI."""
    zeilen = []
    for id, antworten, richtig in fragen:  # noqa: A001
        anzahl = sum(antworten)
        falsche = [(n, -i) for i, n in enumerate(antworten) if i != richtig and n]
        zeilen.append({"id": id, "antworten": list(antworten), "richtig": richtig, "anzahl": anzahl,
                       "falsch": round(100 * (anzahl - antworten[richtig]) / anzahl) if anzahl else None,
                       "haeufigste_falsche": -max(falsche)[1] if falsche else None})
    teilnehmer = max((z["anzahl"] for z in zeilen), default=0)
    zeilen.sort(key=lambda z: (z["anzahl"] == 0, -(1 - z["antworten"][z["richtig"]] / z["anzahl"]) if z["anzahl"] else 0,
                               -z["anzahl"]))
    return {"teilnehmer": teilnehmer, "wenige": teilnehmer < WENIGE, "fragen": zeilen}


@dataclass(eq=False)
class Raum:
    weg: str                                   # "tunnel" | "wlan"
    uhr: Callable[[], float] = time.monotonic
    geheimnis: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    kennung: str = field(default_factory=lambda: secrets.token_hex(4))
    zustand: str = "startet"                   # startet → offen ⇄ abgesperrt → beendet; startet → fehler
    adresse: str | None = None                 # erst, wenn nachweislich erreichbar (FR-003)
    adresse_probe: str | None = None
    adresse_neu: bool = False                  # der Tunnel hat mitten in der Stunde eine neue Adresse bekommen
    getrennt: bool = False                     # der Tunnel ist gerade ohne Verbindung
    schritt: str = "start"                     # Fortschritt beim Starten, für die Oberfläche
    fehler: dict | None = None
    chat_an: bool = True
    teilnehmer: dict[str, Teilnehmer] = field(default_factory=dict)
    freigaben: dict[str, Freigabe] = field(default_factory=dict)
    pakete: list[Paket] = field(default_factory=list)     # höchstens das letzte ist offen
    bei_antwort: Callable[[], None] | None = None         # Speichern anstoßen (auswertungen.py)

    def __post_init__(self):
        self._gesperrte_geraete: set[str] = set()
        self._versuche: deque[tuple[float, str]] = deque()   # (Zeit, Quelle) jedes neuen Beitritts
        self._verdraengt: OrderedDict[str, Teilnehmer] = OrderedDict()   # Sitzung → Person ohne Platz (`_platz`)
        self._freigabe_ids: dict[str, str] = {}   # slug -> id, bleibt nach dem Zurücknehmen (Lernfortschritt)
        self._da_zuletzt: frozenset[str] = frozenset()
        self._chat: deque[Nachricht] = deque(maxlen=MAX_NACHRICHTEN)
        self._geloescht: list[tuple[int, str]] = []   # (Nummer, Nachricht), damit sie auch auf offenen Seiten verschwindet
        self._umbenannt: dict[str, tuple[int, str]] = {}   # Person → (Nummer, neuer Name) für offene Seiten
        with SPERRE:
            self._anfang = naechste_nr()
            self._nr = dict.fromkeys(("raum", "lokal", "teilnehmer", "freigaben", "paket", "summen", "chat"), self._anfang)

    def _geaendert(self, *abschnitte: str) -> int:
        nr = naechste_nr()
        for a in abschnitte:
            self._nr[a] = nr
        return nr

    # ---------------------------------------------------------------- Raum

    def laeuft(self) -> bool:
        return self.zustand in ("offen", "abgesperrt")

    def hosts(self) -> set[str]:
        """Erlaubte `Host`-Werte. Die Adresse in der Prüfung zählt mit, sonst scheitert die Prüfung selbst."""
        with SPERRE:
            return {urlsplit(a).netloc for a in (self.adresse, self.adresse_probe) if a}

    def link(self) -> str | None:
        return f"{self.adresse}/r/{self.geheimnis}" if self.adresse else None

    def melden(self, schritt: str) -> None:
        with SPERRE:
            if self.schritt != schritt:
                self.schritt = schritt
                self._geaendert("lokal")

    def probe_adresse(self, adresse: str | None) -> None:
        with SPERRE:
            self.adresse_probe = adresse

    def oeffnen(self, adresse: str) -> None:
        """Die Adresse ist geprüft: Link zeigen. Beim zweiten Mal hat der Tunnel eine neue bekommen."""
        with SPERRE:
            if self.zustand == "startet":
                self.zustand = "offen"
            elif not self.laeuft():
                return
            self.adresse_neu = self.adresse not in (None, adresse)
            self.adresse, self.adresse_probe, self.getrennt, self.fehler = adresse, None, False, None
            self._geaendert("raum", "lokal")

    def scheitern(self, art: str, text: str) -> None:
        """Kein Zugang: beim Start das Ende, mitten in der Stunde nur eine Meldung (der Raum im Speicher bleibt)."""
        with SPERRE:
            if self.zustand == "startet":
                self.zustand = "fehler"
            elif self.laeuft():
                self.getrennt = True
            else:
                return
            self.fehler = {"art": art, "text": text}
            self._geaendert("lokal")

    def trennung(self, getrennt: bool) -> None:
        with SPERRE:
            if self.laeuft() and self.getrennt != getrennt:
                self.getrennt = getrennt
                self._geaendert("lokal")

    def absperren(self, an: bool) -> None:
        with SPERRE:
            if self.laeuft():
                self.zustand = "abgesperrt" if an else "offen"
                self._geaendert("raum", "lokal")

    def beenden(self) -> None:
        with SPERRE:
            self.zustand = "beendet"
            self._geaendert("raum", "lokal")

    # ---------------------------------------------------------------- Teilnehmer

    def _versuche_pruefen(self, quelle: str) -> None:
        """Nur neue Leute zählen, und je Quelle: Sonst sperrt ein Einzelner mit lauter Versuchen die Klasse aus."""
        jetzt = self.uhr()
        while self._versuche and jetzt - self._versuche[0][0] > 60:
            self._versuche.popleft()
        if sum(q == quelle for _, q in self._versuche) >= MAX_VERSUCHE:
            raise Abgelehnt("zu_viele")

    def _platz(self, quelle: str) -> None:
        """Hat die Quelle oder der Raum alle Plätze belegt, macht Platz, wer am längsten nichts mehr abgefragt hat, zuerst wer
        nie da war (bei voller Quelle nur aus ihr). Wer da war, bekommt den Platz samt Antworten und Stummschaltung wieder, sobald
        seine Seite sich meldet (`person`). Eine ganze Klasse teilt sich im Schulnetz eine Adresse, ihr steht alles Übliche offen."""
        eigene = [t for t in self.teilnehmer.values() if t.quelle == quelle]
        if len(eigene) >= MAX_TEILNEHMER:
            leute = eigene
        elif len(self.teilnehmer) >= MAX_GESAMT:
            leute = list(self.teilnehmer.values())
        else:
            return
        jetzt = self.uhr()
        weg = [t for t in leute if jetzt - t.zuletzt_da > (DA_S if t.war_da else NIE_DA_S)]
        if not weg:
            raise Abgelehnt("voll")
        t = min(weg, key=lambda t: (t.war_da, t.zuletzt_da))
        del self.teilnehmer[t.id]
        if t.war_da:
            self._verdraengt[t.sitzung] = t
            if len(self._verdraengt) > MAX_VERDRAENGT:
                self._verdraengt.popitem(last=False)

    def _zurueckholen(self, t: Teilnehmer) -> Teilnehmer:
        self._platz(t.quelle)
        del self._verdraengt[t.sitzung]
        t.name = self._freier_name(t.name)
        t.zuletzt_da = self.uhr()
        t.nr = self._geaendert("teilnehmer")
        self.teilnehmer[t.id] = t
        return t

    def _freier_name(self, name: str, ausser: Teilnehmer | None = None) -> str:
        vergeben = {t.name.casefold() for t in self.teilnehmer.values() if t is not ausser}
        kandidat, n = name, 2
        while kandidat.casefold() in vergeben:
            zusatz = f" {n}"
            kandidat, n = name[:MAX_NAME - len(zusatz)].rstrip() + zusatz, n + 1
        return kandidat

    def beitreten(self, name, geraet, quelle: str = "") -> Teilnehmer:
        """Neue Person, oder dieselbe noch einmal, wenn das Gerät schon drin ist: Dann ging die erste Antwort verloren,
        oder sie ändert ihren Namen."""
        if not isinstance(geraet, str) or not _GERAET.fullmatch(geraet):
            raise Abgelehnt("geraet")
        with SPERRE:
            if not self.laeuft():
                raise Abgelehnt("abgesperrt")
            if geraet in self._gesperrte_geraete:
                raise Abgelehnt("entfernt")
            da = next((t for t in self.teilnehmer.values() if t.geraet == geraet), None)
            if da is None and (alt := next((t for t in self._verdraengt.values() if t.geraet == geraet), None)):
                name_bereinigen(name)
                da = self._zurueckholen(alt)
            if da is None and self.zustand == "abgesperrt":
                raise Abgelehnt("abgesperrt")
            name = self._freier_name(name_bereinigen(name), da)
            if da is not None:
                if da.name != name:
                    self._umbenennen(da, name)
                return da
            self._versuche_pruefen(quelle)
            self._platz(quelle)
            self._versuche.append((self.uhr(), quelle))
            t = Teilnehmer(secrets.token_hex(8), name, secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(24), geraet,
                           self.uhr(), quelle=quelle)
            t.nr = self._geaendert("teilnehmer")
            self.teilnehmer[t.id] = t
            return t

    def _umbenennen(self, t: Teilnehmer, name: str) -> None:
        """Der neue Name gilt auch für alte Nachrichten: Die Lehrperson muss sehen, von wem sie sind (stummschalten)."""
        jetzt = self.uhr()
        if len(t.name_zeiten) == NAME_ANZAHL and jetzt - t.name_zeiten[0] <= NAME_S:
            raise Abgelehnt("zu_oft")
        t.name_zeiten.append(jetzt)
        t.name = name
        t.nr = self._geaendert("teilnehmer")
        if eigene := [n for n in self._chat if n.von == t.id]:
            for n in eigene:
                n.name = name
            self._umbenannt[t.id] = (self._geaendert("chat"), name)

    # Nachschlagen über ein dict-Attribut wäre schneller, bei 60 Personen ist der Vergleich in fester Zeit wichtiger
    def _finden(self, feld: str, wert, leute=None) -> Teilnehmer | None:
        if not isinstance(wert, str) or not wert or not wert.isascii():
            return None
        treffer = None
        with SPERRE:
            for t in (self.teilnehmer if leute is None else leute).values():
                if secrets.compare_digest(getattr(t, feld), wert):
                    treffer = t
        return treffer

    def person(self, sitzung) -> Teilnehmer | None:
        """`Abgelehnt("voll")`, wenn die Person ihren Platz abgeben musste und gerade keiner frei ist."""
        with SPERRE:
            if (t := self._finden("sitzung", sitzung)) is None \
                    and (alt := self._finden("sitzung", sitzung, self._verdraengt)) is not None:
                t = self._zurueckholen(alt)
            return t

    def person_abruf(self, abruf) -> Teilnehmer | None:
        return self._finden("abruf", abruf)

    def person_blick(self, blick) -> Teilnehmer | None:
        return self._finden("blick", blick)

    def gesehen(self, t: Teilnehmer) -> None:
        t.zuletzt_da = self.uhr()
        t.war_da = True

    def _da(self) -> frozenset[str]:
        jetzt = self.uhr()
        return frozenset(t.id for t in self.teilnehmer.values() if jetzt - t.zuletzt_da <= DA_S)

    def anzahl_da(self) -> int:
        with SPERRE:
            return len(self._da())

    def entfernen(self, tid: str) -> bool:
        with SPERRE:
            t = self.teilnehmer.pop(tid, None)
            if t is None:
                return False
            self._gesperrte_geraete.add(t.geraet)
            self._geaendert("teilnehmer")
            return True

    def stumm_schalten(self, tid: str, an: bool) -> bool:
        with SPERRE:
            t = self.teilnehmer.get(tid)
            if t is None:
                return False
            if t.stumm != an:
                t.stumm = an
                t.nr = self._geaendert("teilnehmer")
            return True

    # ---------------------------------------------------------------- Freigaben

    def freigabe_id(self, slug: str) -> str:
        """Bleibt je Projekt gleich: Daran hängt der Lernfortschritt im Browser der Schüler."""
        with SPERRE:
            return self._freigabe_ids.setdefault(slug, secrets.token_hex(8))

    def dateien_voll(self) -> bool:
        with SPERRE:
            return sum(f.art == "datei" for f in self.freigaben.values()) >= MAX_DATEIEN

    def freigeben(self, f: Freigabe) -> Freigabe | None:
        """Trägt ein oder ersetzt den Stand mit derselben `id`; liefert den ersetzten. `Abgelehnt`, wenn der Raum
        inzwischen zu ist oder voll."""
        with SPERRE:
            if not self.laeuft():
                raise Abgelehnt("kein_raum")
            if f.art == "datei" and f.id not in self.freigaben and self.dateien_voll():
                raise Abgelehnt("dateien_voll")
            alt = self.freigaben.get(f.id)
            f.nr = self._geaendert("freigaben")
            self.freigaben[f.id] = f
            return alt

    def zuruecknehmen(self, fid: str) -> Freigabe | None:
        with SPERRE:
            f = self.freigaben.pop(fid, None)
            if f is not None:
                self._geaendert("freigaben")
            return f

    def freigabe(self, fid) -> Freigabe | None:
        with SPERRE:
            return self.freigaben.get(fid)

    @staticmethod
    def _freigabe_dict(f: Freigabe) -> dict:
        return {"id": f.id, "art": f.art, "titel": f.titel, "groesse": f.groesse, "nr": f.nr}

    # ---------------------------------------------------------------- Live-Fragen

    @property
    def paket(self) -> Paket | None:
        """Das letzte Paket: Nur dieses sieht die Klasse."""
        return self.pakete[-1] if self.pakete else None

    def paket_offen(self) -> bool:
        with SPERRE:
            return self.paket is not None and self.paket.offen

    def paket_stellen(self, slug: str, titel: str, fragen: list[PaketFrage], zeichen: str) -> Paket:
        with SPERRE:
            if not self.laeuft():
                raise Abgelehnt("kein_raum")
            if self.paket_offen():
                raise Abgelehnt("paket_offen")
            p = Paket(slug, titel, fragen, zeichen)
            p.nr = self._geaendert("paket", "summen")
            self.pakete.append(p)
            return p

    def paket_schliessen(self, pid: str) -> bool:
        with SPERRE:
            p = self.paket
            if p is None or p.id != pid:
                return False
            if p.offen:
                p.offen = False
                self._geaendert("paket")
            return True

    @staticmethod
    def _antwort_dict(f: PaketFrage, option: int) -> dict:
        return {"option": option, "richtig": f.richtig, "erklaerung_html": f.erklaerung_html}

    def antworten(self, t: Teilnehmer, pid, fid, option) -> dict:
        """Die erste Antwort zählt; noch einmal liefert dieselbe Auskunft. Erst hier verlässt die Lösung den Laptop (FR-019)."""
        with SPERRE:
            p = self.paket
            if p is None or p.id != pid or self.teilnehmer.get(t.id) is not t:
                raise Abgelehnt("geschlossen")
            f = next((f for f in p.fragen if f.id == fid), None)
            if f is None or type(option) is not int or not 0 <= option < f.anzahl:
                raise Abgelehnt("frage")
            eigene = p.antworten.setdefault(t.id, {})
            if f.id in eigene:
                return self._antwort_dict(f, eigene[f.id])
            if not p.offen or not self.laeuft():
                raise Abgelehnt("geschlossen")
            eigene[f.id] = option
            p.summen[f.id][option] += 1
            t.nr_antworten = self._geaendert("summen")
        if self.bei_antwort:
            self.bei_antwort()
        return self._antwort_dict(f, option)

    def zum_speichern(self) -> list[dict]:
        """Alle Pakete mit Antworten, nur Summen (FR-020, FR-024)."""
        with SPERRE:
            return [{"projekt": p.slug, "titel": p.titel, "teilnehmer": max(sum(s) for s in p.summen.values()),
                     "fragen": [{"id": f.id, "thema_id": f.thema_id, "antworten": list(p.summen[f.id]), "richtig": f.richtig}
                                for f in p.fragen]}
                    for p in self.pakete if any(any(s) for s in p.summen.values())]

    # ---------------------------------------------------------------- Chat

    def schreiben(self, t: Teilnehmer | None, text) -> None:
        """Nachricht von `t`, `None` = die Lehrperson: Sie schreibt auch in der Pause und ohne Grenze."""
        text = text_bereinigen(text)
        with SPERRE:
            if not self.laeuft():
                raise Abgelehnt("kein_raum")
            if t is not None:
                if self.teilnehmer.get(t.id) is not t:
                    raise Abgelehnt("sitzung")
                if t.stumm:
                    raise Abgelehnt("stumm")
                if not self.chat_an:
                    raise Abgelehnt("pausiert")
                jetzt = self.uhr()
                if len(t.chat_zeiten) == CHAT_ANZAHL and jetzt - t.chat_zeiten[0] <= CHAT_S:
                    raise Abgelehnt("zu_schnell")
                t.chat_zeiten.append(jetzt)
            self._chat.append(Nachricht(t.id if t else LEHRPERSON, t.name if t else "", text, int(time.time()),
                                        self._geaendert("chat")))

    def nachricht_loeschen(self, nid: str) -> bool:
        with SPERRE:
            n = next((n for n in self._chat if n.id == nid), None)
            if n is None:
                return False
            self._chat.remove(n)
            self._geloescht.append((self._geaendert("chat"), nid))
            return True

    def chat_pausieren(self, an: bool) -> None:
        with SPERRE:
            if self.chat_an == an:
                self.chat_an = not an
                self._geaendert("raum", "lokal")

    def _chat_dict(self, seit: int) -> dict:
        """Nur Neues, die IDs gelöschter Nachrichten und geänderte Namen; `voll` heißt: ersetzt alles, was die Seite schon hat."""
        voll = seit < self._anfang
        return {"voll": voll, "weg": [] if voll else [nid for nr, nid in self._geloescht if nr > seit],
                "neu": [{"id": n.id, "von": n.von, "name": n.name, "text": n.text, "zeit": n.zeit}
                        for n in self._chat if n.nr > seit],
                "namen": {} if voll else {tid: name for tid, (nr, name) in self._umbenannt.items() if nr > seit}}

    # ---------------------------------------------------------------- Abfragen

    def stand_aussen(self, t: Teilnehmer, seit: int) -> dict:
        """Was eine Person im Raum sieht: nur Eigenes und Freigegebenes, Namen anderer nur an ihren Nachrichten."""
        with SPERRE:
            d: dict = {"nr": letzte_nr()}
            if self._nr["raum"] > seit:
                d["raum"] = {"zustand": self.zustand, "chat_an": self.chat_an}
            if t.nr > seit:
                d["ich"] = {"id": t.id, "name": t.name, "stumm": t.stumm}
            if self._nr["freigaben"] > seit:
                d["freigaben"] = [self._freigabe_dict(f) for f in self.freigaben.values()]
            if self._nr["chat"] > seit:
                d["chat"] = self._chat_dict(seit)
            if (p := self.paket) is not None:
                if self._nr["paket"] > seit:
                    d["paket"] = {"id": p.id, "titel": p.titel, "zustand": "offen" if p.offen else "geschlossen"}
                    if p.nr > seit:   # beim Schließen kommen die Fragen nicht noch einmal
                        d["paket"] |= {"zeichen": p.zeichen, "fragen": [
                            {"id": f.id, "art": f.art, "thema_html": f.thema_html, "frage_html": f.frage_html,
                             "optionen_html": f.optionen_html} for f in p.fragen]}
                if max(p.nr, t.nr_antworten) > seit:
                    nach_id = {f.id: f for f in p.fragen}
                    d["antworten"] = {"paket": p.id, "fragen": {
                        fid: self._antwort_dict(nach_id[fid], o) for fid, o in p.antworten.get(t.id, {}).items()}}
            return d

    def stand_lokal(self, seit: int) -> dict:
        """Was die Lehrperson sieht. `sitzung`, `abruf`, `blick` und `geraet` bleiben auch hier draußen."""
        with SPERRE:
            da = self._da()
            if da != self._da_zuletzt:   # „weg“ ist kein Ereignis, es fällt erst bei der Abfrage auf
                self._da_zuletzt = da
                self._geaendert("teilnehmer")
            d: dict = {"nr": letzte_nr()}
            if self._nr["lokal"] > seit:
                d["raum"] = {"zustand": self.zustand, "weg": self.weg, "kennung": self.kennung, "link": self.link(),
                             "schritt": self.schritt, "fehler": self.fehler, "adresse_neu": self.adresse_neu,
                             "getrennt": self.getrennt, "chat_an": self.chat_an}
            if self._nr["teilnehmer"] > seit:
                d["teilnehmer"] = [{"id": t.id, "name": t.name, "stumm": t.stumm, "da": t.id in da}
                                   for t in self.teilnehmer.values()]
            if self._nr["freigaben"] > seit:
                d["freigaben"] = [{**self._freigabe_dict(f), "slug": f.slug} for f in self.freigaben.values()]
            if self._nr["chat"] > seit:
                d["chat"] = self._chat_dict(seit)
            p = self.paket
            if self._nr["paket"] > seit:
                d["paket"] = p and {"id": p.id, "slug": p.slug, "titel": p.titel, "nummer": len(self.pakete) - 1,
                                    "zustand": "offen" if p.offen else "geschlossen", "zeichen": p.zeichen,
                                    "fragen": [frage_dict(f) for f in p.fragen]}
            if self._nr["summen"] > seit:
                d["summen"] = p and {"paket": p.id, **auswerten([(f.id, p.summen[f.id], f.richtig) for f in p.fragen])}
            return d
