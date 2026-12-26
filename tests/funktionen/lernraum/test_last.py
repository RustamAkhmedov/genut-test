"""Eine ganze Klasse auf einmal (T031, SC-003, SC-004): echter Raum auf eigenem Port, 40 Personen fragen im Takt der
Raumseite ab, antworten und schreiben. Ohne Tunnel und ohne Browser, rund 10 s."""
import threading
import time

import httpx

from genut.funktionen.lernraum.raum_server import RaumServer
from genut.funktionen.lernraum.zustand import PaketFrage, Raum

from .hilfen import geraet

PERSONEN, FRAGEN, NACHRICHTEN, TAKT = 40, 5, 3, 2.0     # TAKT wie in oberflaeche/raum.js
DAUER = 8.0


def _frage(i) -> PaketFrage:
    return PaketFrage(f"q-{i}", "t-1", "Thema", "Thema", "mc", "<p>" + "Frage mit Formel " * 120 + "</p>", ["a", "b", "c", "d"], 4, 0, "weil")


class Person(threading.Thread):
    def __init__(self, link, i, gesendet):
        super().__init__(daemon=True)
        self.link, self.i, self.gesendet = link, i, gesendet
        self.fehler, self.dauern, self.gesehen, self.eigene, self.pakete = [], [], {}, {}, 0

    def _frage(self, k, methode, pfad, **kw):
        start = time.monotonic()
        r = k.request(methode, pfad, **kw)
        self.dauern.append(time.monotonic() - start)
        if r.status_code not in (200, 204):
            self.fehler.append((pfad, r.status_code, r.text))
        return r

    def run(self):
        try:
            self._lauf()
        except Exception as e:  # noqa: BLE001
            self.fehler.append(repr(e))

    def _lauf(self):
        with httpx.Client(base_url=self.link, timeout=10) as k:
            ich = self._frage(k, "POST", "/beitreten", json={"name": "Kind", "geraet": geraet(self.i)}).json()
            k.headers["X-Raum-Sitzung"] = ich["sitzung"]
            start = time.monotonic()
            aufgaben = [("antwort", n) for n in range(FRAGEN)] + [("chat", n) for n in range(NACHRICHTEN)]
            nr, paket, abfrage, naechste = 0, None, start, start + self.i / PERSONEN
            while (jetzt := time.monotonic()) < start + DAUER:
                if jetzt >= abfrage:
                    r = self._frage(k, "GET", "/stand", params={"seit": nr})
                    d, da = r.json(), time.monotonic()
                    nr = d["nr"]
                    if "paket" in d:
                        self.pakete, paket = self.pakete + 1, d["paket"]
                    self.eigene |= d.get("antworten", {}).get("fragen", {})
                    for n in d.get("chat", {}).get("neu", []):
                        assert n["text"] not in self.gesehen
                        self.gesehen[n["text"]] = da
                    abfrage = da + TAKT
                elif paket and aufgaben and jetzt >= naechste:
                    art, n = aufgaben.pop(0)
                    if art == "antwort":
                        self._frage(k, "POST", "/antwort", json={"paket": paket["id"], "frage": f"q-{n}", "option": self.i % 4})
                    else:
                        text = f"{self.i}-{n}"
                        self._frage(k, "POST", "/chat", json={"text": text})
                        self.gesendet[text] = time.monotonic()
                    naechste = jetzt + 0.4
                time.sleep(0.02)


def test_vierzig_personen():
    raum = Raum("tunnel")
    server = RaumServer(raum)
    server.starten()
    try:
        raum.oeffnen(f"http://127.0.0.1:{server.port}")
        raum.paket_stellen("p", "Test", [_frage(i) for i in range(FRAGEN)], "")
        gesendet: dict[str, float] = {}
        klasse = [Person(raum.link(), i, gesendet) for i in range(PERSONEN)]
        for p in klasse:
            p.start()
        for p in klasse:
            p.join(30)
        lokal = raum.stand_lokal(0)
    finally:
        server.beenden()

    assert [f for p in klasse for f in p.fehler] == []
    # Nichts geht verloren
    assert len({t["name"] for t in lokal["teilnehmer"]}) == PERSONEN
    assert raum.paket.summen == {f"q-{i}": [PERSONEN // 4] * 4 for i in range(FRAGEN)}
    assert len(gesendet) == PERSONEN * NACHRICHTEN
    for p in klasse:
        assert set(p.gesehen) == set(gesendet) and set(p.eigene) == {f"q-{i}" for i in range(FRAGEN)}
        # Das Paket kommt nur einmal, nicht nach jeder Antwort
        assert p.pakete == 1
    # Alle sehen eine Nachricht nach höchstens 3 s (SC-003); 95 %, damit ein Aussetzer des Testrechners nicht zählt
    wege = sorted(p.gesehen[t] - ab for p in klasse for t, ab in gesendet.items())
    dauern = sorted(d for p in klasse for d in p.dauern)
    print(f"\n{len(dauern)} Anfragen, 95 % unter {dauern[int(len(dauern) * .95)]:.3f} s, längste {dauern[-1]:.3f} s; "
          f"Nachricht bei allen: 95 % unter {wege[int(len(wege) * .95)]:.2f} s, längste {wege[-1]:.2f} s")
    assert wege[int(len(wege) * .95)] < 3
