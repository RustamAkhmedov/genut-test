"""Live-Fragen (specs/016-lernraum/research.md R9): rendern, antworten, Summen, speichern."""
import json
import re
import time

import pytest

from genut.funktionen.lernraum import auswertungen, fragen
from genut.funktionen.lernraum.zustand import Abgelehnt
from genut.schema import Dokument, Pruefung

from .hilfen import beitreten, geraet, kopf, kunde, offener_raum

THEMA = "t-00000001"


def mc(id, frage_md="Was ist $x$?", optionen=("1", "2", "3", "4"), richtig=1, erklaerung_md="So.", **kw):
    return {"id": id, "thema_id": THEMA, "quelle": "ki", "art": "mc", "frage_md": frage_md, "optionen": list(optionen),
            "richtig": richtig, "erklaerung_md": erklaerung_md, **kw}


def wf(id, wahr=True, frage_md="Stimmt das?", **kw):
    return {"id": id, "thema_id": THEMA, "quelle": "foto", "art": "wahrfalsch", "frage_md": frage_md, "wahr": wahr,
            "erklaerung_md": "Darum.", **kw}


def mit_quiz(doc: Dokument, *quiz) -> Dokument:
    return Dokument.model_validate({**json.loads(doc.model_dump_json()), "quiz": list(quiz)})


TEX = [mc("q-1", r"Was ist \(\int_0^1 x^2\,dx\)?", (r"\(\frac{1}{3}\)", r"\(\frac{1}{2}\)", r"\(\pi\)", "0"), 0,
          r"Stammfunktion \(\frac{x^3}{3}\), also LOESUNGSTEXT."),
       wf("q-2", False, r"\(\sqrt{2}\) ist rational."),
       mc("q-3", "Was gibt `\\(` aus?\n\n```\na < b \\( und noch viel mehr Text\n```", ("<b>x</b>", "`\\)`"), 1)]


@pytest.fixture
def gerendert(doc):
    return fragen.rendern(mit_quiz(doc, *TEX), ["q-1", "q-2", "q-3"])


# ---------------------------------------------------------------- Rendern

def test_rendern_formeln_mit_gemeinsamem_zeichenvorrat(gerendert):
    liste, zeichen = gerendert
    assert [f.id for f in liste] == ["q-1", "q-2", "q-3"]
    a, b, c = liste
    assert "<svg" in a.frage_html and all("<svg" in o for o in a.optionen_html[:3]) and "<svg" in a.erklaerung_html
    assert (a.richtig, a.anzahl, b.richtig, b.anzahl, b.optionen_html) == (0, 4, 1, 2, [])
    alles = "".join(f.thema_html + f.frage_html + "".join(f.optionen_html) + f.erklaerung_html for f in liste)
    ziele = set(re.findall(r'href="#([^"]+)"', alles))
    vorrat = set(re.findall(r' id="([^"]+)"', zeichen))
    assert ziele and ziele <= vorrat                               # kein Verweis ohne Ziel
    assert r"\(" not in re.sub(r"<code.*?</code>", "", alles, flags=re.S)
    # Code bleibt Code, auch mit halben Formelzeichen darin; HTML bleibt Text
    assert r"<code>\(</code>" in c.frage_html and "und noch viel mehr Text" in c.frage_html
    assert c.optionen_html[1].strip() == r"<p><code>\)</code></p>"
    assert "<b>" not in alles and "&lt;b&gt;x" in c.optionen_html[0]
    assert a.thema == "Bestimmtes Integral" and "Bestimmtes Integral" in a.thema_html


def test_kaputte_fragen_fehlen(doc):
    d = mit_quiz(doc, mc("q-1"), mc("q-2", optionen=("1",), richtig=0), mc("q-3", richtig=7), mc("q-4", richtig=None),
                 {**wf("q-5"), "wahr": None})
    assert [f.id for f in fragen.brauchbare(d)] == ["q-1"]
    assert [f.id for f in fragen.rendern(d, ["q-1", "q-2", "q-3"])[0]] == ["q-1"]
    with pytest.raises(Abgelehnt, match="keine_fragen"):
        fragen.rendern(d, ["q-5", "gibt-es-nicht"])
    with pytest.raises(Abgelehnt, match="zu_viele_fragen"):
        fragen.rendern(d, [f"q-{i}" for i in range(31)])


def test_pruefmeldung_steht_erst_bei_der_erklaerung(doc):
    """Eine Meldung wie „erwartet 8/3“ verriete die Lösung (FR-019). Dass etwas nicht bestätigt ist, steht trotzdem dabei."""
    d = mit_quiz(doc, mc("q-1"))
    d.quiz[0].pruefung = Pruefung(status="fehler", meldungen=["erwartet GEHEIM"])
    f = fragen.rendern(d, ["q-1"])[0][0]
    assert "GEHEIM" not in f.frage_html and "nicht bestätigt" in f.frage_html and "GEHEIM" in f.erklaerung_html


# ---------------------------------------------------------------- Antworten von außen

@pytest.fixture
def raum(gerendert):
    r = offener_raum()
    r.paket_stellen("integral", "Integral", *gerendert)
    return r


def test_antwort_erste_zaehlt_und_loesung_erst_danach(raum):
    k = kunde(raum)
    ich = beitreten(k)
    voll = k.get("stand", headers=kopf(ich))
    d = voll.json()
    assert [f["id"] for f in d["paket"]["fragen"]] == ["q-1", "q-2", "q-3"] and d["paket"]["zustand"] == "offen"
    assert d["antworten"] == {"paket": d["paket"]["id"], "fragen": {}}
    assert set(d["paket"]["fragen"][0]) == {"id", "art", "thema_html", "frage_html", "optionen_html"}
    assert "projekt" not in d["paket"] and "slug" not in voll.text
    assert "LOESUNGSTEXT" not in voll.text and "richtig" not in voll.text and "erklaerung" not in voll.text

    antwort = {"paket": d["paket"]["id"], "frage": "q-1", "option": 2}
    r = k.post("antwort", json=antwort, headers=kopf(ich))
    assert r.status_code == 200
    assert r.json()["option"] == 2 and r.json()["richtig"] == 0 and "LOESUNGSTEXT" in r.json()["erklaerung_html"]
    assert k.post("antwort", json={**antwort, "option": 0}, headers=kopf(ich)).json() == r.json()
    assert raum.paket.summen["q-1"] == [0, 0, 1, 0]

    # Das Paket kommt nicht noch einmal, nur die eigene Antwort; andere merken nichts
    neu = k.get(f"stand?seit={d['nr']}", headers=kopf(ich)).json()
    assert set(neu) == {"nr", "antworten"} and set(neu["antworten"]["fragen"]) == {"q-1"}
    andere = beitreten(k, "Ben", 2)
    assert "LOESUNGSTEXT" not in k.get("stand", headers=kopf(andere)).text


@pytest.mark.parametrize("daten, status", [
    ({"frage": "q-9", "option": 0}, 422), ({"frage": ["q-1"], "option": 0}, 422), ({"frage": "q-1", "option": 4}, 422),
    ({"frage": "q-1", "option": -1}, 422), ({"frage": "q-1", "option": True}, 422), ({"frage": "q-1", "option": "0"}, 422),
    ({"frage": "q-2", "option": 2}, 422), ({"frage": "q-1", "option": 0, "paket": "x"}, 409),
    ({"frage": "q-1", "option": 0, "paket": {}}, 409)])
def test_falsche_antworten_zaehlen_nicht(raum, daten, status):
    k = kunde(raum)
    ich = beitreten(k)
    assert k.post("antwort", json={"paket": raum.paket.id, **daten}, headers=kopf(ich)).status_code == status
    assert k.post("antwort", json={"paket": raum.paket.id, "frage": "q-1", "option": 0}).status_code == 403
    assert not any(any(s) for s in raum.paket.summen.values())


def test_schliessen_und_neues_paket(raum, gerendert):
    k = kunde(raum)
    ich = beitreten(k)
    a = raum.paket
    k.post("antwort", json={"paket": a.id, "frage": "q-1", "option": 0}, headers=kopf(ich))
    with pytest.raises(Abgelehnt, match="paket_offen"):
        raum.paket_stellen("integral", "Integral", *gerendert)
    nr = k.get("stand", headers=kopf(ich)).json()["nr"]
    assert raum.paket_schliessen(a.id) and not raum.paket_schliessen("x")
    d = k.get(f"stand?seit={nr}", headers=kopf(ich)).json()
    assert d["paket"] == {"id": a.id, "titel": "Integral", "zustand": "geschlossen"}   # die Fragen kommen nicht noch einmal
    r = k.post("antwort", json={"paket": a.id, "frage": "q-2", "option": 0}, headers=kopf(ich))
    assert r.status_code == 409 and r.json() == {"fehler": "geschlossen"}

    b = raum.paket_stellen("integral", "Integral", *gerendert)
    d = k.get(f"stand?seit={d['nr']}", headers=kopf(ich)).json()
    assert d["paket"]["id"] == b.id != a.id and len(d["paket"]["fragen"]) == 3
    assert d["antworten"] == {"paket": b.id, "fragen": {}}


# ---------------------------------------------------------------- Auswertung

def _summen(**kw):
    return fragen.auswerten([(id.replace("_", "-"), antworten, richtig) for id, (antworten, richtig) in kw.items()])


def test_auswerten_schwierigste_zuerst():
    a = _summen(q_1=([3, 14, 2, 1], 1), q_2=([0, 0], 0), q_3=([1, 9], 0), q_4=([5, 0], 0))
    assert [f["id"] for f in a["fragen"]] == ["q-3", "q-1", "q-4", "q-2"]
    assert a["teilnehmer"] == 20 and a["wenige"] is False
    assert a["fragen"][0] == {"id": "q-3", "antworten": [1, 9], "richtig": 0, "anzahl": 10, "falsch": 90, "haeufigste_falsche": 1}
    assert a["fragen"][1]["falsch"] == 30 and a["fragen"][1]["haeufigste_falsche"] == 0
    assert a["fragen"][2]["haeufigste_falsche"] is None and a["fragen"][3]["falsch"] is None
    assert _summen(q_1=([4, 0], 0))["wenige"] is True and _summen(q_1=([5, 0], 0))["wenige"] is False


def test_lehrperson_sieht_nur_summen(raum):
    k = kunde(raum)
    leute = [beitreten(k, f"Person{i}", i) for i in range(3)]
    s = raum.stand_lokal(0)
    assert s["paket"]["fragen"][0]["richtig"] == 0 and "LOESUNGSTEXT" in s["paket"]["fragen"][0]["erklaerung_html"]
    for i, ich in enumerate(leute):
        k.post("antwort", json={"paket": raum.paket.id, "frage": "q-2", "option": i % 2}, headers=kopf(ich))
    d = raum.stand_lokal(s["nr"])
    assert set(d) == {"nr", "summen"}                              # das Paket selbst kommt nicht noch einmal
    assert d["summen"]["paket"] == raum.paket.id and d["summen"]["fragen"][0]["antworten"] == [2, 1]
    text = json.dumps(d)
    assert "Person" not in text and not any(ich["id"] in text or ich["sitzung"] in text for ich in leute)


# ---------------------------------------------------------------- Speichern

def test_gespeichert_werden_nur_summen(raum, projekte, monkeypatch):
    monkeypatch.setattr(auswertungen, "TAKT_S", 0.1)
    ablage = auswertungen.Ablage(raum)
    raum.bei_antwort = ablage.melden
    k = kunde(raum)
    ablage.jetzt()
    assert not (projekte / ".lernraum").exists()                   # ohne Antwort keine Datei
    ich = beitreten(k, "Annabella")
    k.post("antwort", json={"paket": raum.paket.id, "frage": "q-1", "option": 2}, headers=kopf(ich))
    ende = time.monotonic() + 5
    while not ablage.pfad.exists() and time.monotonic() < ende:
        time.sleep(0.02)
    text = ablage.pfad.read_text(encoding="utf-8")
    d = json.loads(text)
    assert ablage.pfad.parent == projekte / ".lernraum" and re.fullmatch(rf"\d{{4}}-\d\d-\d\d-{raum.kennung}\.json", ablage.pfad.name)
    assert set(d) == {"format", "beendet", "pakete"} and re.fullmatch(r"\d{4}-\d\d-\d\d", d["beendet"])
    assert d["pakete"] == [{"projekt": "integral", "titel": "Integral", "teilnehmer": 1, "fragen": [
        {"id": "q-1", "thema_id": THEMA, "antworten": [0, 0, 1, 0], "richtig": 0},
        {"id": "q-2", "thema_id": THEMA, "antworten": [0, 0], "richtig": 1},
        {"id": "q-3", "thema_id": THEMA, "antworten": [0, 0], "richtig": 1}]}]
    for geheim in ("Annabella", ich["id"], ich["sitzung"], ich["abruf"], geraet(), raum.geheimnis):
        assert geheim not in text


def test_nur_echte_namen(projekte):
    ordner = projekte / ".lernraum"
    ordner.mkdir(parents=True)
    gut = "2027-01-08-0123abcd.json"
    (ordner / gut).write_text(json.dumps({"format": 1, "beendet": "2027-01-08", "pakete": []}), encoding="utf-8")
    (ordner / "2027-01-07-0123abcd.json").write_text("{kaputt", encoding="utf-8")
    (ordner / "2027-01-06-0123abcd.json").write_text('{"format": 1, "beendet": "x", "pakete": [{"fragen": 3}]}', encoding="utf-8")
    (projekte / "projekt.json").write_text("{}", encoding="utf-8")
    assert [a["datei"] for a in auswertungen.liste()] == [gut]
    for name in ("../projekt.json", "projekt.json", "2027-01-07-0123abcd.json", "2027-01-06-0123abcd.json", "", gut + "x"):
        assert auswertungen.lesen(name) is None
    assert not auswertungen.loeschen("../projekt.json") and (projekte / "projekt.json").exists()
    assert auswertungen.loeschen(gut) and not auswertungen.loeschen(gut)
