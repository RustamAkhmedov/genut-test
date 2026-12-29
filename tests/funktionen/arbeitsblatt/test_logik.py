"""Mischen und Lösungen (data-model.md, FR-024, SC-008): 100 zufällige Blätter, jede Lösung passt zu ihrer Frage."""
from __future__ import annotations

import html as html_
import random
import re

from genut.funktionen.arbeitsblatt import druck
from genut.funktionen.arbeitsblatt.logik import blaetter, reihenfolgen
from genut.funktionen.arbeitsblatt.stand import Stand
from genut.schema import Aufgabe, Dokument, Frage, ProjektKopf


def _doc(n_aufgaben: int, n_fragen: int, rng: random.Random) -> Dokument:
    fragen = []
    for i in range(n_fragen):
        if rng.random() < .25:
            fragen.append(Frage(id=f"q-{i}", quelle="ki", art="wahrfalsch", frage_md=f"Aussage {i}", wahr=rng.random() < .5, erklaerung_md=f"weil {i}"))
        else:
            r = rng.randrange(4)
            fragen.append(Frage(id=f"q-{i}", quelle="ki", art="mc", frage_md=f"Frage {i}", richtig=r, erklaerung_md=f"weil {i}",
                                optionen=[f"richtig-{i}" if o == r else f"falsch-{i}-{o}" for o in range(4)]))
    return Dokument(projekt=ProjektKopf(titel="P"), themen=[], quiz=fragen, aufgaben=[
        Aufgabe.model_validate({"id": f"a-{i}", "art": "probe", "quelle": "ki", "titel": f"Aufgabe {i}", "angabe_md": f"Rechne {i}",
                                "schritte": [], "ergebnis": {"md": f"Ergebnis {i}"}}) for i in range(n_aufgaben)])


def _text(s: str) -> str:
    return " ".join(html_.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def _stuecke(seite: str, art: str, gruppe: str) -> dict[str, tuple[str, str]]:
    """ID -> (Nummer, HTML) aus dem Abschnitt der Druckseite, so wie es auf dem Papier steht."""
    abschnitt = re.search(rf'<section[^>]*data-{art}="{gruppe}">(.*?)</section>', seite, re.S).group(1)
    return {i: (re.search(r'class="nr">(\d+)\.', h).group(1), h) for i, h in re.findall(r'<article[^>]*data-id="([^"]+)">(.*?)</article>', abschnitt, re.S)}


def test_100_zufaellige_blaetter_jede_loesung_passt():
    rng = random.Random(17)
    for _ in range(100):
        doc = _doc(rng.randint(0, 8), rng.randint(1, 12), rng)
        s = Stand(aufgaben=[a.id for a in doc.aufgaben], fragen=[q.id for q in doc.quiz], startwert=rng.randint(1, 999_999))
        seite = druck.html(doc, s, "P")
        assert seite == druck.html(doc, s, "P")   # gleicher Startwert, gleiches Blatt
        fragen = {q.id: q for q in doc.quiz}
        folgen = {}
        for g in "AB":
            blatt, loesung = _stuecke(seite, "blatt", g), _stuecke(seite, "loesung", g)
            assert list(blatt) == list(loesung) and set(blatt) == {*s.aufgaben, *s.fragen}
            folgen[g] = blatt
            for i, (nr, h) in blatt.items():
                nr_l, l = loesung[i]
                assert nr == nr_l
                if i in fragen:
                    q, richtig = fragen[i], _text(re.search(r'class="richtig">(.*?)</b>', l).group(1))
                    if q.art == "mc":
                        optionen = {_text(b): _text(o) for b, o in re.findall(r"<b>([A-Z])</b>(.*?)</li>", h, re.S)}
                        assert list(optionen) == list("ABCD") and optionen[richtig] == f"richtig-{i[2:]}" and f"richtig-{i[2:]}" in l
                    else:
                        assert richtig == ("Wahr" if q.wahr else "Falsch")
                    assert f"weil {i[2:]}" in l and "weil" not in h
                else:
                    assert f"Ergebnis {i[2:]}" in l and "Ergebnis" not in h
        for ids in (s.aufgaben, s.fragen):
            if len(ids) > 1:
                assert [i for i in folgen["A"] if i in ids] != [i for i in folgen["B"] if i in ids]


def test_ab_zwei_eintraegen_ist_b_nie_gleich_a():
    for startwert in range(300):
        for n in (2, 3):
            r = reihenfolgen(range(n), startwert, "x")
            assert r["A"] != r["B"] and sorted(r["A"]) == sorted(r["B"]) == list(range(n))
    assert reihenfolgen(["a"], 1, "x") == {"A": ["a"], "B": ["a"]} and reihenfolgen([], 1, "x") == {"A": [], "B": []}


def test_reihenfolge_ist_festgeschrieben():
    """Schon gedruckte Blätter müssen nach jedem Update dieselben bleiben."""
    assert reihenfolgen([f"q-{i}" for i in range(5)], 4711, "fragen") == {
        "A": ["q-1", "q-4", "q-3", "q-2", "q-0"], "B": ["q-2", "q-0", "q-3", "q-4", "q-1"]}


def test_antworten_sind_je_gruppe_anders_gemischt():
    doc = _doc(0, 12, random.Random(1))
    a, b = blaetter(doc, [], [q.id for q in doc.quiz], 5)
    je = {f.frage.id: f.optionen for f in b.fragen}
    assert all(f.optionen != je[f.frage.id] for f in a.fragen if f.frage.art == "mc")


def test_fehlende_und_kaputte_werden_uebergangen():
    doc = _doc(2, 2, random.Random(3))
    doc.quiz[0].art, doc.quiz[0].optionen, doc.quiz[0].richtig = "mc", [], None
    a, _ = blaetter(doc, ["a-0", "weg"], ["q-0", "q-1", "weg"], 1)
    assert [x.id for x in a.aufgaben] == ["a-0"] and [f.frage.id for f in a.fragen] == ["q-1"]
