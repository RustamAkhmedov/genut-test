"""Vorgänge mit einem API-Profil (009 T016, T019): Ende zu Ende gegen den Fake-Anbieter, Verbrauch, Abbruch, Fehler."""
import hashlib
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config, env_datei
from genut.modelle import openai_kompatibel
from genut.pipeline import fotos_hinzufuegen
from genut.projekt import Projekt
from genut.server import JOBS, Job, app
from tests.conftest import FIX
from tests.fixtures.fake_openai import FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
KOPF = {"X-Genut": "1"}
BEISPIEL = Path(__file__).parent.parent / "genut" / "prompts" / "beispiele" / "mathe_nw.json"


def _profil(kennung: str, url: str, modell: str = "ok", schluessel: str | None = SCHLUESSEL) -> str:
    if schluessel:
        env_datei.setzen(f"GENUT_API_{kennung.upper().replace('-', '_')}_KEY", schluessel)
    return f'[api.{kennung}]\nname = "Mein {kennung}"\nvorlage = "eigen"\nurl = "{url}"\nmodell = "{modell}"\n'


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code", "gemini"]\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    openai_kompatibel._STUFE.clear()
    yield pfad
    config.laden.cache_clear()


def profile_anlegen(cfg, *profile: str) -> None:
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n" + "\n".join(profile), encoding="utf-8")
    config.laden.cache_clear()


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        f.antwort_json = json.loads(BEISPIEL.read_text(encoding="utf-8"))
        yield f


@pytest.fixture
def client(cfg):
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def neues_projekt(name: str, ki: str, fotos: int = 2) -> Projekt:
    p = Projekt.anlegen(name, modell=ki)
    foto = (FIX / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", foto + bytes([i])) for i in range(fotos)])   # verschiedene Bytes
    return p


def starten(client, p: Projekt, art: str, **extra):
    r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": art, **extra})
    assert r.status_code == 200, r.text
    return JOBS.jobs[r.json()["job_id"]]


def ende(job: Job, timeout: float = 60) -> Job:
    with job.bedingung:
        assert job.bedingung.wait_for(lambda: job.fertig, timeout), "Vorgang endet nicht"
    return job


def kontrollieren(client, p: Projekt) -> None:
    for f in p.meta().fotos:
        r = schreib(client, "PUT", f"/api/projekte/{p.slug}/transkripte/{f.datei}",
                    json={"md": p.transkript(f.datei) or "OK", "kontrolliert": True})
        assert r.status_code == 200, r.text


def fertig_mit_lernseite(client, p: Projekt) -> None:
    """Transkribieren und Generieren über die API; danach gibt es eine Lernseite."""
    assert ende(starten(client, p, "transkribieren")).zustand == "fertig"
    kontrollieren(client, p)
    job = ende(starten(client, p, "generieren"))
    assert job.zustand == "fertig", job.events[-1]


# ---------------------------------------------------------------- SC-002: Ende zu Ende

def test_transkribieren_und_generieren_mit_verbrauch(client, fake, cfg):
    profile_anlegen(cfg, _profil("eigen-1", fake.url))
    p = neues_projekt("Mit API", "api:eigen-1")

    job = ende(starten(client, p, "transkribieren"))
    assert job.zustand == "fertig"
    assert job.events[-1]["ergebnis"]["dateien"] == ["001.jpg", "002.jpg"]
    n_text = len(fake.chat_anfragen())
    assert n_text == 2   # ein Aufruf je Foto
    assert job.events[-1]["verbrauch"] == {"eingabe": 11 * n_text, "ausgabe": 7 * n_text, "aufrufe": n_text}

    kontrollieren(client, p)
    vorher = len(fake.chat_anfragen())
    job = ende(starten(client, p, "generieren"))
    assert job.zustand == "fertig", job.events[-1]
    n = len(fake.chat_anfragen()) - vorher
    assert n >= 1
    assert job.events[-1]["verbrauch"] == {"eingabe": 11 * n, "ausgabe": 7 * n, "aufrufe": n}
    assert p.ausgabe.exists() and p.inhalt().themen        # Lernseite gebaut
    assert all(f.status == "verarbeitet" for f in p.meta().fotos)
    # jeder Aufruf trug den Schlüssel, nur an die Profiladresse
    assert {a["kopf"].get("authorization") for a in fake.chat_anfragen()} == {f"Bearer {SCHLUESSEL}"}


def test_ergaenzen_element_neu_und_pruefen_bauen(client, fake, cfg):
    profile_anlegen(cfg, _profil("eigen-1", fake.url))
    p = neues_projekt("Mit API 2", "api:eigen-1", fotos=1)
    fertig_mit_lernseite(client, p)
    themen = len(p.inhalt().themen)

    job = ende(starten(client, p, "ergaenzen", hinweis="Mehr Beispiele bitte"))
    assert job.zustand == "fertig", job.events[-1]
    assert len(p.inhalt().themen) > themen
    assert job.events[-1]["verbrauch"]["aufrufe"] >= 1

    karte = p.inhalt().karten[0]
    fake.antwort_json = {"karte": {"quelle": "ki", "vorne_md": "Neu vorne", "hinten_md": "Neu hinten"}}
    job = ende(starten(client, p, "block_neu", id=karte.id, hinweis="anders"))
    assert job.zustand == "fertig", job.events[-1]
    assert next(k for k in p.inhalt().karten if k.id == karte.id).vorne_md == "Neu vorne"

    vorher = len(fake.chat_anfragen())
    job = ende(starten(client, p, "pruefen_bauen"))
    assert job.zustand == "fertig"
    assert len(fake.chat_anfragen()) == vorher           # Prüfen & bauen braucht keine KI
    assert "verbrauch" not in job.events[-1] or job.events[-1]["verbrauch"]["aufrufe"] == 0


# ---------------------------------------------------------------- SC-005: Abbruch

def _bytes(p: Projekt) -> dict[str, str]:
    return {str(f.relative_to(p.ordner)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(p.ordner.rglob("*")) if f.is_file() and "logs" not in f.relative_to(p.ordner).parts}


def test_abbruch_waehrend_langsam_laesst_projekt_unveraendert(client, fake, cfg):
    fake.dauer = 30
    profile_anlegen(cfg, _profil("eigen-1", fake.url, modell="langsam"))
    p = neues_projekt("Langsam", "api:eigen-1", fotos=1)
    vorher = _bytes(p)
    job = starten(client, p, "transkribieren")
    for _ in range(100):          # warten, bis die Anfrage beim Fake angekommen ist
        if fake.chat_anfragen():
            break
        time.sleep(0.05)
    assert fake.chat_anfragen()
    t = time.monotonic()
    assert schreib(client, "POST", f"/api/jobs/{job.id}/abbrechen").status_code == 200
    assert ende(job, 5).zustand == "abgebrochen"
    assert time.monotonic() - t < 5
    assert _bytes(p) == vorher


# ---------------------------------------------------------------- Fehler

def test_stoerung_402_zeigt_guthaben_und_profilnamen(client, fake, cfg):
    profile_anlegen(cfg, _profil("eigen-1", fake.url))
    p = neues_projekt("Ohne Guthaben", "api:eigen-1", fotos=1)
    fake.stoerung(402, n=5, text="Insufficient credits")
    job = ende(starten(client, p, "transkribieren"))
    e = job.events[-1]
    assert job.zustand == "fehler" and e["fehler_art"] == "guthaben"
    assert "Mein eigen-1" in e["titel"]
    assert SCHLUESSEL not in json.dumps(job.events)


def test_fehlendes_api_profil_409_und_kein_job(client, cfg):
    p = neues_projekt("Profil weg", "api:gibtsnicht", fotos=1)
    vorher = _bytes(p)
    for art, extra in [("transkribieren", {}), ("generieren", {}), ("ergaenzen", {"hinweis": "x"}),
                       ("block_neu", {"id": "k1"}), ("pruefen_bauen", {})]:
        r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": art, **extra})
        assert r.status_code == 409, (art, r.text)
        assert r.json()["detail"].startswith("Das API-Profil dieses Projekts gibt es nicht mehr")
    assert JOBS.laufend(p.slug) is None
    assert _bytes(p) == vorher


def test_api_profil_ohne_schluessel_409(client, fake, cfg):
    profile_anlegen(cfg, '[api.openai-1]\nvorlage = "openai"\nurl = "https://api.openai.com/v1"\nmodell = "gpt-6-luna"\n')
    p = neues_projekt("Ohne Schlüssel", "api:openai-1", fotos=1)
    r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": "transkribieren"})
    assert r.status_code == 409 and "Schlüssel" in r.json()["detail"]
    assert JOBS.laufend(p.slug) is None


def test_andere_ki_wird_nicht_blockiert(client, cfg):
    """Die Prüfung gilt nur für api:-KIs: ein Projekt auf Gemini erreicht den Start wie bisher."""
    p = neues_projekt("Gemini", "gemini", fotos=1)
    r = schreib(client, "POST", f"/api/projekte/{p.slug}/jobs", json={"art": "unbekannt"})
    assert r.status_code == 400


# ---------------------------------------------------------------- US4: mehrere API-Profile nebeneinander (T019)

KEY_A = "sk-aaaa-0123456789abcdefAAA"
KEY_B = "sk-bbbb-0123456789abcdefBBB"


def test_zwei_profile_auf_zwei_anbietern_gleichzeitig(client, cfg):
    with FakeAnbieter() as fa, FakeAnbieter() as fb:
        fa.antwort_json = fb.antwort_json = json.loads(BEISPIEL.read_text(encoding="utf-8"))
        profile_anlegen(cfg, _profil("eigen-1", fa.url, schluessel=KEY_A), _profil("eigen-2", fb.url, schluessel=KEY_B))
        pa = neues_projekt("Projekt A", "api:eigen-1", fotos=1)
        pb = neues_projekt("Projekt B", "api:eigen-2", fotos=2)
        ja, jb = starten(client, pa, "transkribieren"), starten(client, pb, "transkribieren")   # laufen gleichzeitig
        assert ende(ja).zustand == "fertig" and ende(jb).zustand == "fertig"
        assert len(fa.chat_anfragen()) == 1 and len(fb.chat_anfragen()) == 2          # nur die Anfragen des eigenen Projekts
        assert {a["kopf"].get("authorization") for a in fa.anfragen} == {f"Bearer {KEY_A}"}
        assert {a["kopf"].get("authorization") for a in fb.anfragen} == {f"Bearer {KEY_B}"}

        kontrollieren(client, pa), kontrollieren(client, pb)
        ja, jb = starten(client, pa, "generieren"), starten(client, pb, "generieren")
        assert ende(ja).zustand == "fertig" and ende(jb).zustand == "fertig"
        assert {a["kopf"].get("authorization") for a in fa.anfragen} == {f"Bearer {KEY_A}"}
        assert {a["kopf"].get("authorization") for a in fb.anfragen} == {f"Bearer {KEY_B}"}
        assert pa.ausgabe.exists() and pb.ausgabe.exists()


def test_zwei_profile_gleiche_adresse_verschiedene_schluessel(client, fake, cfg):
    profile_anlegen(cfg, _profil("eigen-1", fake.url, schluessel=KEY_A), _profil("eigen-2", fake.url, schluessel=KEY_B))
    pa = neues_projekt("Projekt A", "api:eigen-1", fotos=1)
    pb = neues_projekt("Projekt B", "api:eigen-2", fotos=1)
    assert ende(starten(client, pa, "transkribieren")).zustand == "fertig"
    assert {a["kopf"].get("authorization") for a in fake.anfragen} == {f"Bearer {KEY_A}"}
    fake.anfragen.clear()
    assert ende(starten(client, pb, "transkribieren")).zustand == "fertig"
    assert {a["kopf"].get("authorization") for a in fake.anfragen} == {f"Bearer {KEY_B}"}


# ---------------------------------------------------------------- Sperre benutzter Profile (010 T017, R11)

def test_profil_waehrend_eines_vorgangs_nicht_aenderbar(client, fake, cfg):
    fake.dauer = 30
    profile_anlegen(cfg, _profil("eigen-1", fake.url, modell="langsam"))
    p = neues_projekt("Gesperrt", "api:eigen-1", fotos=1)
    job = starten(client, p, "transkribieren")
    for _ in range(100):
        if fake.chat_anfragen():
            break
        time.sleep(0.05)
    r = schreib(client, "DELETE", "/api/anbieter/profile/eigen-1")
    assert r.status_code == 409 and "wird gerade benutzt" in r.json()["detail"]
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "Neu"}).status_code == 409
    assert "[api.eigen-1]" in cfg.read_text(encoding="utf-8")
    assert schreib(client, "POST", f"/api/jobs/{job.id}/abbrechen").status_code == 200
    ende(job, 5)
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "Neu"}).status_code == 200
    assert schreib(client, "DELETE", "/api/anbieter/profile/eigen-1").status_code == 200


def test_cli_profil_waehrend_eines_vorgangs_nicht_aenderbar(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[cli.codex-1]\nname = "Mein Codex"\nvorlage = "codex"\nmodell = ""\n',
                   encoding="utf-8")
    config.laden.cache_clear()
    p = Projekt.anlegen("Mit Codex", modell="cli:codex-1")
    job = Job(p.slug, "generieren")
    job.ki()
    JOBS.jobs[job.id] = job     # läuft, bis er beendet wird
    try:
        r = schreib(client, "DELETE", "/api/anbieter/cli-profile/codex-1")
        assert r.status_code == 409 and "wird gerade benutzt" in r.json()["detail"]
        assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "Neu"}).status_code == 409
    finally:
        job.zustand = "fertig"
    assert schreib(client, "PATCH", "/api/anbieter/cli-profile/codex-1", json={"name": "Neu"}).status_code == 200
    JOBS.jobs.pop(job.id, None)


def test_loeschen_heftet_das_profil_ab(client, fake, cfg):
    profile_anlegen(cfg, _profil("eigen-1", fake.url))
    cfg.write_text(cfg.read_text(encoding="utf-8").replace('auswahl = ["claude_code", "gemini"]',
                                                           'auswahl = ["claude_code", "api:eigen-1"]'), encoding="utf-8")
    config.laden.cache_clear()
    assert schreib(client, "DELETE", "/api/anbieter/profile/eigen-1").status_code == 200
    assert config.laden()["modell"]["auswahl"] == ["claude_code"]
