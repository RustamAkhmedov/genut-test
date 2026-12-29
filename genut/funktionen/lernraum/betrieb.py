"""Der eine laufende Raum dieser Installation: starten, beenden, Tunnel-Programm laden (FR-001, FR-005).

Beim Beenden bekommen die Seiten der Schüler noch 3 s lang „beendet“, erst danach gehen Tunnel und Port zu.
"""
from __future__ import annotations

import logging
import threading
import time

from . import auswertungen, eigen, freigaben, programm, raum_server, tunnel
from .raum_server import KeinWlan, RaumServer
from .zustand import SPERRE, Raum, letzte_nr, naechste_nr

ABSCHIED_S = 3   # etwas länger als der Takt der Abfragen (2 s)
_log = logging.getLogger("genut.lernraum")


class NichtMoeglich(Exception):
    """`grund` ist eine Kennung für die Oberfläche: laeuft, programm_fehlt, kein_wlan, kein_raum …"""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


class Betrieb:
    def __init__(self):
        self.raum: Raum | None = None
        self.ablage: auswertungen.Ablage | None = None   # Summen der Live-Fragen
        self._server: RaumServer | None = None
        self._tunnel: tunnel.Tunnel | None = None
        self._ablauf = threading.Lock()          # Starten und Beenden nie gleichzeitig
        self._abbruch = threading.Event()
        self._laden: threading.Thread | None = None
        self._test: dict | None = None           # „Testen“ der eigenen Adresse (019)
        self._test_abbruch = threading.Event()
        self._programm: dict | None = None       # erst bei der ersten Abfrage geprüft (liest rund 40 MB)
        with SPERRE:
            self._nr_raum = self._nr_programm = naechste_nr()

    # ---------------------------------------------------------------- Tunnel-Programm

    def _programm_melden(self, zustand: str, anteil: float = 0, fehler: str | None = None) -> None:
        with SPERRE:
            neu = {"zustand": zustand, "prozent": int(anteil * 100), "fehler": fehler}
            if neu != self._programm:
                self._programm = neu
                self._nr_programm = naechste_nr()

    def programm_pruefen(self) -> None:
        if self._programm is None:
            try:
                self._programm_melden("bereit" if programm.vorhanden() else "fehlt")
            except programm.ProgrammFehler as e:
                self._programm_melden("fehler", fehler=e.art)

    def programm_laden(self) -> None:
        with SPERRE:
            if self._laden is not None and self._laden.is_alive():
                return
            self._abbruch.clear()
            self._programm_melden("laedt")
            self._laden = threading.Thread(target=self._programm_holen, name="tunnel-programm", daemon=True)
            self._laden.start()

    def _programm_holen(self) -> None:
        try:
            programm.laden(lambda anteil: self._programm_melden("laedt", anteil), self._abbruch)
            self._programm_melden("bereit")
        except programm.Abgebrochen:
            self._programm_melden("fehlt")
        except programm.ProgrammFehler as e:
            _log.warning("Tunnel-Programm nicht geladen: %s (%s)", e.art, e)
            self._programm_melden("fehler", fehler=e.art)
        except Exception:  # noqa: BLE001  die Anzeige darf nicht bei „lädt“ stehen bleiben
            _log.exception("Tunnel-Programm nicht geladen")
            self._programm_melden("fehler", fehler="netz")

    def _programm_pfad(self):
        """Geprüft bei jedem Start."""
        pfad = None
        try:
            pfad = programm.vorhanden()
        except programm.ProgrammFehler as e:
            self._programm_melden("fehler", fehler=e.art)
        if pfad is None:
            if self._programm is None or self._programm["zustand"] == "bereit":
                self._programm_melden("fehlt")   # z. B. vom Virenschutz entfernt
            raise NichtMoeglich("programm_fehlt")
        return pfad

    # ---------------------------------------------------------------- Raum

    def _sperren(self) -> None:
        """Nur ein Ablauf zur Zeit; `_ablauf` danach freigeben."""
        if not self._ablauf.acquire(blocking=False):
            raise NichtMoeglich("test_laeuft" if self._test_laeuft() else "laeuft")

    def offener_raum(self) -> Raum:
        raum = self.raum
        if raum is None or not raum.laeuft():
            raise NichtMoeglich("kein_raum")
        return raum

    def starten(self, weg: str) -> None:
        """Solange der Tunnel noch auf seine Adresse wartet, darf die Lehrperson ins WLAN wechseln."""
        self._sperren()
        try:
            wechsel = self.raum is not None and self.raum.zustand == "startet" and weg == "wlan"
            if self.raum is not None and self.raum.zustand != "fehler" and not wechsel:
                raise NichtMoeglich("laeuft")
            if wechsel:   # ohne WLAN soll der Tunnel weiter warten
                try:
                    raum_server.wlan_adresse()
                except KeinWlan:
                    raise NichtMoeglich("kein_wlan") from None
            zugang = eigen.zugang() if weg == "eigen" else None
            if weg == "eigen" and zugang is None:
                raise NichtMoeglich("eigen_fehlt")
            pfad = None if weg == "wlan" else self._programm_pfad()
            self._abbauen()
            raum = Raum(weg)
            try:
                server = RaumServer(raum, zugang.port if zugang else 0)
                server.starten()
            except KeinWlan:
                raise NichtMoeglich("kein_wlan") from None
            except OSError as e:
                _log.warning("Der Raum startet nicht: %s", e)
                raise NichtMoeglich("port_belegt" if zugang else "port") from None
            ablage = auswertungen.Ablage(raum)
            raum.bei_antwort = ablage.melden
            with SPERRE:
                self.raum, self._server, self.ablage = raum, server, ablage
                self._nr_raum = naechste_nr()
            if pfad is None:
                raum.oeffnen(f"http://{server.host}:{server.port}")
            else:
                tunnel.aufraeumen(pfad)
                self._tunnel = tunnel.Tunnel(raum, server.port, pfad, zugang)
                self._tunnel.starten()
        finally:
            self._ablauf.release()

    def beenden(self) -> None:
        """Kehrt zurück, wenn von außen nichts mehr erreichbar ist. Bricht auch das Laden des Programms ab."""
        self._abbruch.set()
        self._test_abbruch.set()
        with self._ablauf:
            raum = self.raum
            if raum is None:
                return
            jemand_da = raum.laeuft() and raum.anzahl_da() > 0
            raum.beenden()
            if self.ablage:
                self.ablage.jetzt()
            if jemand_da:
                time.sleep(ABSCHIED_S)
            self._abbauen()

    def _abbauen(self) -> None:
        """Zuerst der Zugang von außen, dann alles andere. Ein Fehler hält den Rest nicht auf."""
        for schritt in (self._tunnel and self._tunnel.beenden, self._server and self._server.beenden,
                        self.ablage and self.ablage.jetzt, freigaben.leeren):
            try:
                if schritt:
                    schritt()
            except Exception:  # noqa: BLE001
                _log.exception("Der Raum ließ sich nicht sauber abbauen")
        with SPERRE:
            self._tunnel = self._server = self.raum = self.ablage = None
            self._nr_raum = naechste_nr()

    # ---------------------------------------------------------------- Eigene Adresse (019)

    def _test_laeuft(self) -> bool:
        return self._test is not None and self._test["zustand"] == "laeuft"

    def eigen_stand(self) -> dict:
        return {**eigen.stand(), "test": self._test}

    def eigen_aendern(self, tun) -> None:
        """`tun()` ändert die Angaben, aber nie unter einem laufenden Raum oder Test."""
        self._sperren()
        try:
            if self.raum is not None and self.raum.zustand != "fehler":
                raise NichtMoeglich("laeuft")
            tun()
            self._test = None
        finally:
            self._ablauf.release()

    def eigen_testen(self) -> None:
        """Baut kurz einen leeren Raum auf, dessen Link niemand kennt, prüft ihn von außen und baut ihn wieder ab."""
        self._sperren()
        try:
            if self.raum is not None and self.raum.zustand != "fehler":
                raise NichtMoeglich("laeuft")
            if (zugang := eigen.zugang()) is None:
                raise NichtMoeglich("eigen_fehlt")
            pfad = self._programm_pfad()
            self._abbauen()   # ein gescheiterter Raum hält noch den Port
            self._test_abbruch.clear()
            self._test = {"zustand": "laeuft", "fehler": None}
            threading.Thread(target=self._eigen_pruefen, args=(zugang, pfad), name="tunnel-test", daemon=True).start()
        except BaseException:
            self._ablauf.release()
            raise

    def _eigen_pruefen(self, zugang: eigen.Zugang, pfad) -> None:
        raum, server, verbindung, fehler = Raum("eigen"), None, None, "netz"
        try:
            try:
                server = RaumServer(raum, zugang.port)
                server.starten()
            except OSError:
                fehler = "port_belegt"
                return
            tunnel.aufraeumen(pfad)
            verbindung = tunnel.Tunnel(raum, server.port, pfad, zugang)
            verbindung.starten()
            while raum.zustand == "startet" and not self._test_abbruch.wait(0.1):
                pass
            fehler = None if raum.laeuft() else (raum.fehler or {}).get("art", "netz")
        except Exception:  # noqa: BLE001  die Anzeige darf nicht bei „läuft“ stehen bleiben
            _log.exception("Test der eigenen Adresse: unerwarteter Fehler")
        finally:
            raum.beenden()
            for teil in (verbindung, server):
                try:
                    if teil:
                        teil.beenden()
                except Exception:  # noqa: BLE001
                    _log.exception("Test der eigenen Adresse ließ sich nicht sauber abbauen")
            self._test = None if self._test_abbruch.is_set() else {"zustand": "fehler" if fehler else "gut", "fehler": fehler}
            self._ablauf.release()

    def herunterfahren(self) -> None:
        self.beenden()

    # ---------------------------------------------------------------- Abfrage

    def stand(self, seit: int) -> dict:
        self.programm_pruefen()
        with SPERRE:
            if self.raum is not None:
                d = self.raum.stand_lokal(seit)
            else:
                d = {"raum": None, "teilnehmer": [], "freigaben": [], "paket": None, "summen": None, "chat": None} if self._nr_raum > seit else {}
            if d.get("paket"):
                d["paket"]["auswertung"] = self.ablage.pfad.name
            if self._nr_programm > seit:
                d["programm"] = self._programm
            d["nr"] = letzte_nr()
            return d


BETRIEB = Betrieb()
