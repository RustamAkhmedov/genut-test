"""Vorgänge mit einem CLI-Profil (Abo-Programm; 009-Nachtrag CLI, T044): Ende zu Ende gegen das Fake-Programm für Codex,
Grok und Vibe, Verbrauch ohne Kosten, Abbruch, Limit, fehlendes oder abgemeldetes Programm. Nie ein echtes Programm."""
import hashlib
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.modelle import cli_programm
from genut.pipeline import fotos_hinzufuegen
from genut.projekt import Projekt
from genut.server import JOBS, Job, app
from tests.conftest import FIX

ALLE = ("codex", "grok", "vibe")
KOPF = {"X-Genut": "1"}
BEISPIEL = json.loads((Path(__file__).parent.parent / "genut" / "prompts" / "beispiele" / "mathe_nw.json").read_text(encoding="utf-8"))
NAME = {"codex": "Mein Codex", "grok": "Mein Grok", "vibe": "Mein Vibe"}
# Fake-Verbrauch je Aufruf: 100 Eingabe + 20 Cache (Vibe: 120 inkl. Cache), 10 Ausgabe; Kosten gibt es nie
EIN, AUS = 120, 10


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    abschnitte = "".join(f'\n[cli.{k}-1]\nname = "{NAME[k]}"\nvorlage = "{k}"\nmodell = ""\n' for k in ALLE)
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code", "gemini"]\n' + abschnitte, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


@pytest.fixture
def client(cfg, fake_cli):
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def neues_projekt(name: str, ki: str, fotos: int = 1) -> Projekt:
    p = Projekt.anlegen(name, modell=ki)
    foto = (FIX / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", foto + bytes([i])) for i in range(fotos)])
    return p


def starten(client, p: Projekt, art: str, **extra):
    r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": art, **extra})
    assert r.status_code == 200, r.text
    return JOBS.jobs[r.json()["job_id"]]


def ende(job: Job, timeout: float = 90) -> Job:
    with job.bedingung:
        assert job.bedingung.wait_for(lambda: job.fertig, timeout), "Vorgang endet nicht"
    return job


def kontrollieren(client, p: Projekt) -> None:
    for f in p.meta().fotos:
        r = schreib(client, "PUT", f"/api/projekte/{p.slug}/transkripte/{f.datei}",
                    json={"md": p.transkript(f.datei) or "OK", "kontrolliert": True})
        assert r.status_code == 200, r.text


def _bytes(p: Projekt) -> dict[str, str]:
    return {str(f.relative_to(p.ordner)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(p.ordner.rglob("*")) if f.is_file() and "logs" not in f.relative_to(p.ordner).parts}


def lernseite_bauen(client, fake_cli, p: Projekt) -> Job:
    """Transkribieren mit Text-Antwort, kontrollieren, Generieren mit der Beispiel-Antwort; gibt den Generieren-Job zurück."""
    fake_cli.antwort("# Heft\n\\(x^2\\)")
    assert ende(starten(client, p, "transkribieren")).zustand == "fertig"
    kontrollieren(client, p)
    fake_cli.antwort(BEISPIEL)
    job = ende(starten(client, p, "generieren"))
    assert job.zustand == "fertig", job.events[-1]
    return job


# ---------------------------------------------------------------- Lernseite aus einem Foto, Verbrauch ohne Kosten

@pytest.mark.parametrize("kennung", ALLE)
def test_lernseite_aus_einem_foto_mit_verbrauch_ohne_kosten(client, fake_cli, kennung):
    p = neues_projekt(f"Mit {kennung}", f"cli:{kennung}-1")
    fake_cli.antwort("# Heft\n\\(x^2\\)")
    job = ende(starten(client, p, "transkribieren"))
    assert job.zustand == "fertig" and job.events[-1]["ergebnis"]["dateien"] == ["001.jpg"]
    assert job.events[-1]["verbrauch"] == {"eingabe": EIN, "ausgabe": AUS, "aufrufe": 1}
    assert p.transkript("001.jpg").startswith("# Heft")

    kontrollieren(client, p)
    fake_cli.antwort(BEISPIEL)
    vorher = len(fake_cli.aufrufe(kennung))
    job = ende(starten(client, p, "generieren"))
    assert job.zustand == "fertig", job.events[-1]
    n = len(fake_cli.aufrufe(kennung)) - vorher
    assert n >= 1
    assert job.events[-1]["verbrauch"] == {"eingabe": EIN * n, "ausgabe": AUS * n, "aufrufe": n}
    assert p.ausgabe.exists() and p.inhalt().themen
    assert all(f.status == "verarbeitet" for f in p.meta().fotos)
    # SC-006 analog: nur Tokens, nirgends Kosten (weder in den Ereignissen noch im Protokoll des Vorgangs)
    for e in job.events:
        assert not any("kosten" in str(k).lower() or "cost" in str(k).lower() for k in e)
    protokoll = "\n".join(f.read_text(encoding="utf-8") for f in p.ordner.rglob("*.log") if f.is_file()).lower()
    assert "usd" not in protokoll and "kosten" not in protokoll.replace("kosten: -", "")
    # Aufruf mit dem Foto, jeder Temp-Ordner danach weg
    assert all(not Path(a["cwd"]).exists() for a in fake_cli.aufrufe(kennung))
    assert any("bild-01.jpg" in a["dateien"] for a in fake_cli.aufrufe(kennung))


@pytest.mark.parametrize("kennung", ALLE)
def test_ergaenzen_mit_dem_programm(client, fake_cli, kennung):
    p = neues_projekt(f"Ergänzen {kennung}", f"cli:{kennung}-1")
    lernseite_bauen(client, fake_cli, p)
    themen = len(p.inhalt().themen)
    job = ende(starten(client, p, "ergaenzen", hinweis="Mehr Beispiele bitte"))
    assert job.zustand == "fertig", job.events[-1]
    assert len(p.inhalt().themen) > themen
    assert job.events[-1]["verbrauch"]["aufrufe"] >= 1
    assert any("Mehr Beispiele bitte" in json.dumps(a, ensure_ascii=False) for a in fake_cli.aufrufe(kennung))


# ---------------------------------------------------------------- Korrekturrunde

def _falsche_aufgabe(erwartet: str) -> dict:
    return {"art": "foto", "quelle": "foto", "foto": "001.jpg", "titel": "Fläche", "angabe_md": r"\(\int_0^2 x^2\,dx\)",
            "schritte": [{"titel": "Stammfunktion", "quelle": "ki", "bloecke": [{"typ": "text", "quelle": "ki", "md": r"\(x^3/3\)"}]}],
            "ergebnis": {"md": erwartet, "check": {"art": "gleich", "ausdruck": "integrate(x**2, (x, 0, 2))", "erwartet": erwartet}}}


@pytest.mark.parametrize("kennung", ALLE)
def test_korrekturrunde_mit_dem_programm(client, fake_cli, monkeypatch, kennung):
    p = neues_projekt(f"Korrektur {kennung}", f"cli:{kennung}-1")
    fake_cli.antwort("# Heft\n\\(x^2\\)")
    assert ende(starten(client, p, "transkribieren")).zustand == "fertig"
    kontrollieren(client, p)
    patch = {"projekt": {"titel": "Integrale"},
             "neue_themen": [{"ref": "T1", "titel": "Fläche", "quelle": "foto",
                              "bloecke": [{"typ": "formel", "quelle": "foto", "tex": r"\int_a^b f\,dx", "spick": True}]}],
             "neue_aufgaben": [{**_falsche_aufgabe("4/3"), "thema_ref": "T1"}],      # SymPy rechnet 8/3
             "neue_karten": [{"thema_ref": "T1", "quelle": "ki", "vorne_md": "?", "hinten_md": "!"}]}
    fake_cli.antwort(patch)
    korrekturen = []
    echt = cli_programm.CliProgramm.json

    def json_mit_korrektur(self, prompt, schema, bilder):
        if "Fehlerhafte Elemente" in prompt:       # die Korrektur-Antwort braucht die vergebene ID
            korrekturen.append(prompt)
            fake_cli.antwort({"aufgaben": [{"id": p.inhalt().aufgaben[0].id, "aufgabe": _falsche_aufgabe("8/3")}]})
        return echt(self, prompt, schema, bilder)

    monkeypatch.setattr(cli_programm.CliProgramm, "json", json_mit_korrektur)
    job = ende(starten(client, p, "generieren"))
    assert job.zustand == "fertig", job.events[-1]
    assert len(korrekturen) == 1 and "SymPy berechnet 8/3" in korrekturen[0]
    assert job.events[-1]["ergebnis"]["runden"] == 1
    assert p.inhalt().aufgaben[0].pruefung.status == "ok"
    assert job.events[-1]["verbrauch"]["aufrufe"] == len(fake_cli.aufrufe(kennung)) - 1      # ohne die Transkription


# ---------------------------------------------------------------- Abbruch, Limit, Programm weg, abgemeldet

@pytest.mark.skipif(os.name == "nt", reason="Prozessgruppen-Prüfung nur unter POSIX")
@pytest.mark.parametrize("kennung", ALLE)
def test_abbruch_in_unter_fuenf_sekunden_und_projekt_unveraendert(client, fake_cli, kennung):
    fake_cli.setze(modus="langsam")
    p = neues_projekt(f"Langsam {kennung}", f"cli:{kennung}-1")
    vorher = _bytes(p)
    job = starten(client, p, "transkribieren")
    for _ in range(200):          # warten, bis das Programm läuft
        if fake_cli.kind_pids():
            break
        time.sleep(0.05)
    assert fake_cli.kind_pids()
    t = time.monotonic()
    assert schreib(client, "POST", f"/api/jobs/{job.id}/abbrechen").status_code == 200
    assert ende(job, 10).zustand == "abgebrochen"
    assert time.monotonic() - t < 5
    assert _bytes(p) == vorher
    aufruf, = fake_cli.aufrufe(kennung)
    assert not Path(aufruf["cwd"]).exists()


@pytest.mark.parametrize("kennung", ALLE)
def test_tageslimit_nennt_das_programm(client, fake_cli, kennung):
    fake_cli.setze(modus="limit")
    p = neues_projekt(f"Limit {kennung}", f"cli:{kennung}-1")
    job = ende(starten(client, p, "transkribieren"))
    e = job.events[-1]
    assert job.zustand == "fehler"
    assert e["fehler_art"] == ("zu_viele_anfragen" if kennung == "vibe" else "tageslimit")      # Vibe: „Rate limit exceeded“
    assert NAME[kennung] in e["titel"]
    assert p.transkript("001.jpg") in (None, "")


def test_programm_entfernt_gibt_409_und_startet_keinen_job(client, fake_cli, monkeypatch, tmp_path):
    p = neues_projekt("Programm weg", "cli:codex-1")
    vorher = _bytes(p)
    leer = tmp_path / "leer"
    leer.mkdir()
    monkeypatch.setenv("PATH", str(leer))
    for art, extra in [("transkribieren", {}), ("generieren", {}), ("ergaenzen", {"hinweis": "x"}),
                       ("block_neu", {"id": "k1"}), ("pruefen_bauen", {})]:
        r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": art, **extra})
        assert r.status_code == 409, (art, r.text)
        assert r.json()["detail"] == "Das Programm dieses Profils wurde nicht gefunden. Wähle oben eine andere KI."
    assert JOBS.laufend(p.slug) is None and _bytes(p) == vorher
    assert fake_cli.aufrufe() == []


def test_profil_geloescht_gibt_409(client, cfg):
    p = neues_projekt("Profil weg", "cli:gibtsnicht-1")
    r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": "transkribieren"})
    assert r.status_code == 409 and "Das Profil dieses Projekts gibt es nicht mehr" in r.json()["detail"]
    assert JOBS.laufend(p.slug) is None


@pytest.mark.parametrize("kennung", ALLE)
def test_abgemeldet_gibt_vorab_fehler_ohne_aufruf(client, fake_cli, kennung):
    fake_cli.angemeldet(kennung, False)
    p = neues_projekt(f"Abgemeldet {kennung}", f"cli:{kennung}-1")
    vorher = _bytes(p)
    job = ende(starten(client, p, "transkribieren"))
    e = job.events[-1]
    assert job.zustand == "fehler" and e["fehler_art"] == "nicht_angemeldet"
    assert NAME[kennung] in e["titel"] and "nicht angemeldet" in e["titel"]
    assert fake_cli.aufrufe() == []            # Vorab-Prüfung: das Programm wurde nie mit dem Auftrag aufgerufen
    assert _bytes(p) == vorher
