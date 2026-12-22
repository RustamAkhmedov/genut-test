"""Schlüssel bleiben geheim (009 T018, User Story 3, SC-003, FR-013–FR-016).

Ein vollständiger Durchlauf (Einrichten → Transkribieren → Generieren → provozierte Störungen, deren Antworttext den
Schlüssel enthält → Projekt-Export und Paket → Pages-Export) gegen den Fake-Anbieter; danach wird der Schlüssel (und
seine URL-codierte Form) in allen Dateien, allen Server-Antworten, der Lernseite und allen Exporten gesucht. Er darf
nur in `.env` stehen.
"""
import json
import shutil
import subprocess
import time
import urllib.parse
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from genut import config, funktionen
from genut.funktionen.anbieter import modellliste, verbindungstest
from genut.funktionen.anbieter import routen as anbieter_routen
from genut.modelle import openai_kompatibel
from genut.pipeline import fotos_hinzufuegen
from genut.projekt import Projekt
from genut.server import JOBS, Job, app
from tests.conftest import FIX
from tests.fixtures.fake_openai import FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
# Ein Schlüssel ohne das bekannte `sk-`-Muster (wie bei xAI, Groq oder Mistral): Hier hilft nur das Schwärzen nach Wert.
OHNE_MUSTER = "xai-Geheim0123456789abcdefXYZ"
PROFILNAME = "Geheimprofil Fake"
KOPF = {"X-Genut": "1"}
BEISPIEL = Path(__file__).parents[3] / "genut" / "prompts" / "beispiele" / "mathe_nw.json"


class MitschreibClient(TestClient):
    """TestClient, der jede Antwort (Status, Kopfzeilen, Text) für die spätere Suche aufhebt."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.antworten: list[tuple[str, str]] = []

    def request(self, method, url, *a, **kw):
        r = super().request(method, url, *a, **kw)
        kopf = "\n".join(f"{k}: {v}" for k, v in r.headers.items())
        self.antworten.append((f"{method} {url} → {r.status_code}", f"{kopf}\n\n{r.text}"))
        return r


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[modell]\nstandard = "claude_code"\nauswahl = ["claude_code", "gemini"]\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    monkeypatch.setattr(verbindungstest, "_zufallszahl", lambda: 42)
    config.laden.cache_clear()
    openai_kompatibel._STUFE.clear()
    yield pfad
    verbindungstest.vergessen()
    config.laden.cache_clear()


@pytest.fixture
def fake():
    with FakeAnbieter() as f:
        yield f


@pytest.fixture
def client(cfg):
    return MitschreibClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def anhaengen(cfg: Path, text: str) -> None:
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")
    config.laden.cache_clear()


def formen(schluessel: str) -> set[str]:
    """Der Schlüssel und seine URL-codierten Formen."""
    return {schluessel, urllib.parse.quote(schluessel, safe=""), urllib.parse.quote_plus(schluessel)}


def treffer(text: str, schluessel: str) -> bool:
    return any(f in text for f in formen(schluessel))


def dateien_mit(ordner: Path, schluessel: str) -> list[str]:
    funde = []
    for f in sorted(ordner.rglob("*")):
        if not f.is_file():
            continue
        roh = f.read_bytes()
        if any(form.encode() in roh for form in formen(schluessel)):
            funde.append(str(f.relative_to(ordner)))
    return funde


def _testen(client, fake, schluessel, modell="ok", **extra):
    r = schreib(client, "POST", "/api/anbieter/test",
                json={"vorlage": "eigen", "url": fake.url, "modell": modell, "schluessel": schluessel, **extra})
    assert r.status_code == 202, r.text
    kennung = r.json()["test"]
    for _ in range(200):
        z = client.get(f"/api/anbieter/test/{kennung}").json()
        if z["zustand"] != "laeuft":
            return kennung, z
        time.sleep(0.05)
    raise AssertionError("Test endet nicht")


def neues_projekt(name: str, fotos: int = 2) -> Projekt:
    p = Projekt.anlegen(name, modell="claude_code")
    foto = (FIX / "fotos" / "001.jpg").read_bytes()
    fotos_hinzufuegen(p, [(f"heft{i}.jpg", foto + bytes([i])) for i in range(fotos)])
    return p


def starten(client, p: Projekt, art: str, **extra) -> Job:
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


def einrichten(client, fake, p: Projekt, schluessel: str) -> None:
    """Einrichten wie der Dialog: Modellliste, Verbindungstest, Speichern für das Projekt."""
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": fake.url,
                                                               "schluessel": schluessel})
    assert r.status_code == 200, r.text
    kennung, z = _testen(client, fake, schluessel)
    assert z["zustand"] == "bestanden", z
    r = schreib(client, "POST", "/api/anbieter/profile",
                json={"test": kennung, "name": PROFILNAME, "fuer": "projekt", "slug": p.slug})
    assert r.status_code == 201, r.text
    assert p.meta().modell == "api:eigen-1"


def pages_repo(tmp_path: Path) -> Path | None:
    """Ein lokales Git-Repository ohne Remote als Pages-Ziel (es wird nie gepusht)."""
    if shutil.which("git") is None:
        return None
    repo = tmp_path / "pages"
    repo.mkdir()
    for befehl in (["init", "-q"], ["config", "user.name", "Test"], ["config", "user.email", "test@example.invalid"],
                   ["config", "commit.gpgsign", "false"]):
        subprocess.run(["git", *befehl], cwd=repo, check=True, capture_output=True)
    return repo


# ---------------------------------------------------------------- SC-003: vollständiger Durchlauf

@pytest.mark.parametrize("schluessel", [SCHLUESSEL, OHNE_MUSTER], ids=["sk-muster", "ohne-muster"])
def test_durchlauf_schluessel_nur_in_env(client, fake, cfg, tmp_path, schluessel):
    repo = pages_repo(tmp_path)
    if repo is not None:
        anhaengen(cfg, f'[pages]\naktiv = true\nrepo_pfad = "{repo}"\nbasis_url = "https://seiten.example/"\n')
    p = neues_projekt("Geheimtest")
    einrichten(client, fake, p, schluessel)
    jobs: list[Job] = []

    # Transkribieren und Generieren
    jobs.append(ende(starten(client, p, "transkribieren")))
    assert jobs[-1].zustand == "fertig", jobs[-1].events[-1]
    kontrollieren(client, p)
    fake.antwort_json = json.loads(BEISPIEL.read_text(encoding="utf-8"))
    jobs.append(ende(starten(client, p, "generieren")))
    assert jobs[-1].zustand == "fertig", jobs[-1].events[-1]
    assert p.ausgabe.exists()

    # Provozierte Störungen, deren Antworttext den Schlüssel enthält
    fake.stoerung(401, text=f"Incorrect API key provided: {schluessel}")
    jobs.append(ende(starten(client, p, "ergaenzen", hinweis="Mehr Beispiele")))
    assert (jobs[-1].zustand, jobs[-1].events[-1]["fehler_art"]) == ("fehler", "schluessel_ungueltig")
    assert PROFILNAME in jobs[-1].events[-1]["titel"]
    fake.stoerung(400, text=json.dumps({"fehler": f"Bearer {schluessel} gesperrt",
                                        "url": f"{fake.url}?key={urllib.parse.quote(schluessel)}"}))
    jobs.append(ende(starten(client, p, "ergaenzen", hinweis="Mehr Beispiele")))
    assert jobs[-1].zustand == "fehler"
    fake.stoerung(200, text=f"kein JSON, aber {schluessel}")     # unlesbare Antwort mit Schlüssel im Rohtext
    jobs.append(ende(starten(client, p, "ergaenzen", hinweis="Mehr Beispiele")))
    assert (jobs[-1].zustand, jobs[-1].events[-1]["fehler_art"]) == ("fehler", "antwort_ungueltig")
    fake.stoerung(402, text=f"No credits left for key {schluessel}")
    r = schreib(client, "POST", "/api/modelle/api:eigen-1/test")
    assert r.json()["ok"] is False
    fake.stoerung(401, text=f"Incorrect API key provided: {schluessel}")    # Verbindungstest mit Ziel (Modell wechseln)
    _, z = _testen(client, fake, None, ziel="eigen-1")
    assert z["zustand"] == "durchgefallen" and z["punkte"][0]["grund"]

    # Projekt-Export, Paket (007) und Pages-Export
    exporte = tmp_path / "exporte"
    exporte.mkdir()
    r = client.get(f"/api/projekte/{p.slug}/download")
    assert r.status_code == 200
    (exporte / "lernseite.html").write_bytes(r.content)
    paket_geprueft = "austausch" in funktionen.vorhanden()
    if paket_geprueft:
        r = client.get(f"/api/austausch/projekte/{p.slug}/download")
        assert r.status_code == 200 and 'id="genutQuelle"' in r.text
        (exporte / "paket.html").write_bytes(r.content)
        client.get("/api/austausch/herkunft")
    if repo is not None:
        assert client.get(f"/api/projekte/{p.slug}/pages").json()["ok"] is True
        r = schreib(client, "POST", f"/api/projekte/{p.slug}/pages", json={"bestaetigt": True})
        assert r.status_code == 200, r.text
        assert (repo / p.slug / "index.html").is_file()

    # Alle lesenden Routen einmal abrufen (die Antworten werden mit durchsucht)
    for pfad in ("/api/ki", "/api/einstellungen", "/api/projekte", "/api/projektliste", "/api/jobs",
                 "/api/anbieter/vorlagen", f"/api/projekte/{p.slug}", f"/api/projekte/{p.slug}/inhalt",
                 f"/api/projekte/{p.slug}/seite", f"/api/projekte/{p.slug}/themen"):
        assert client.get(pfad).status_code == 200, pfad
    for f in p.meta().fotos:
        client.get(f"/api/projekte/{p.slug}/transkripte/{f.datei}")
    for job in jobs:
        assert client.get(f"/api/jobs/{job.id}/events").status_code == 200
        assert client.get(f"/api/jobs/{job.id}/protokoll").status_code == 200

    # ---- Suche: nirgends außer in .env
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert schluessel in env
    assert [f for f in dateien_mit(tmp_path, schluessel) if f != ".env"] == []
    assert not treffer(cfg.read_text(encoding="utf-8"), schluessel)
    assert list((p.ordner / "logs" / "vorgaenge").glob("*.txt")), "Vorgangsprotokolle fehlen"
    for was, text in client.antworten:
        assert not treffer(text, schluessel), was
    for job in jobs:
        assert not treffer(json.dumps(job.events, ensure_ascii=False), schluessel), job.art
        assert not treffer(json.dumps(job.lebenszeichen or {}, ensure_ascii=False), schluessel)

    # ---- Der Schlüssel ging nur als Kopfzeile an die Profiladresse, nie im Body
    assert fake.anfragen
    for a in fake.anfragen:
        assert a["pfad"].startswith("/v1/")
        assert a["kopf"].get("authorization") == f"Bearer {schluessel}"
        assert not treffer(json.dumps(a["body"]) + a["pfad"], schluessel)

    # ---- Lernseite und Exporte: weder `api:` noch Profilname noch Adresse (FR-014)
    seiten = {"lernseite": p.ausgabe.read_text(encoding="utf-8"),
              "download": (exporte / "lernseite.html").read_text(encoding="utf-8")}
    if paket_geprueft:
        seiten["paket"] = (exporte / "paket.html").read_text(encoding="utf-8")
    if repo is not None:
        for f in sorted(repo.rglob("*")):
            if f.is_file() and ".git" not in f.relative_to(repo).parts:
                seiten[f"pages/{f.relative_to(repo)}"] = f.read_text(encoding="utf-8")
    for name, text in seiten.items():
        assert "api:" not in text, name
        assert PROFILNAME not in text and "eigen-1" not in text, name
        assert f"127.0.0.1:{fake.port}" not in text, name


# ---------------------------------------------------------------- Einzelne Pflichten

def test_schwaerzen_kennt_die_schluessel_aus_der_env_datei_der_profile():
    """Zweites Netz: Auch ohne `sk-`-Muster schwärzt `vorgang.schwaerzen` jeden Schlüssel, der in der `.env` steht, in
    die die API-Profile schreiben (`env_datei.pfad()`), nicht nur in einer fest verdrahteten Datei."""
    from genut import env_datei, vorgang
    env_datei.setzen("GENUT_API_EIGEN_1_KEY", OHNE_MUSTER)
    assert vorgang.schwaerzen(f"Fehler: {OHNE_MUSTER}.") == "Fehler: ***."


def test_kaputter_body_an_jede_anbieter_route_ohne_echo(client, fake):
    """Keine 422-Antwort von FastAPI, die die Eingabe (den Schlüssel) zurückschickt."""
    kennung, _ = _testen(client, fake, SCHLUESSEL)
    # alle Routen des Moduls, auch spätere (010)
    pfade = [(m, p) for route in anbieter_routen.router.routes for m in route.methods - {"HEAD", "OPTIONS"}
             for p in [route.path.replace("{kennung}", kennung)]]
    assert {p for _, p in pfade} >= {"/api/anbieter/modelle", "/api/anbieter/test", "/api/anbieter/profile",
                                     "/api/anbieter/vorlagen", f"/api/anbieter/test/{kennung}",
                                     f"/api/anbieter/test/{kennung}/abbrechen"}
    rohe = [f'[{json.dumps(SCHLUESSEL)}]', f'{{"schluessel": "{SCHLUESSEL}"', SCHLUESSEL,
            json.dumps({"vorlage": SCHLUESSEL, "url": SCHLUESSEL, "schluessel": SCHLUESSEL, "modell": SCHLUESSEL,
                        "test": SCHLUESSEL, "name": SCHLUESSEL, "fuer": SCHLUESSEL, "slug": SCHLUESSEL,
                        "ziel": SCHLUESSEL}),
            json.dumps({"vorlage": "eigen", "url": f"http://{SCHLUESSEL}@127.0.0.1/v1", "schluessel": SCHLUESSEL})]
    for methode, pfad in pfade:
        for roh in rohe:
            r = client.request(methode, pfad, content=roh, headers={**KOPF, "Content-Type": "application/json"})
            assert r.status_code != 422 and r.status_code < 500, (methode, pfad, roh, r.status_code)
            assert not treffer(r.text, SCHLUESSEL), (methode, pfad, roh)
        r = client.request(methode, f"{pfad}?schluessel={SCHLUESSEL}", headers=KOPF)
        assert not treffer(r.text, SCHLUESSEL), (methode, pfad)


def test_weiterleitung_wird_nicht_verfolgt(client, fake, cfg):
    """Antwortet der Anbieter mit 302 auf eine andere Adresse, folgt genut nicht (der Schlüssel bliebe sonst nicht bei
    der Profiladresse)."""
    with FakeAnbieter() as fremd:
        p = neues_projekt("Weiterleitung", fotos=1)
        einrichten(client, fake, p, SCHLUESSEL)
        vorher = len(fake.anfragen)
        fake.stoerung(302, ort=f"{fremd.url}/chat/completions", text="Found")
        job = ende(starten(client, p, "transkribieren"))
        assert job.zustand == "fehler", job.events[-1]
        assert len(fake.anfragen) == vorher + 1
        # Auch der Verbindungstest folgt keiner Weiterleitung
        fake.stoerung(302, ort=f"{fremd.url}/chat/completions", text="Found")
        _, z = _testen(client, fake, SCHLUESSEL)
        assert z["zustand"] == "durchgefallen"
        assert fremd.anfragen == []


def test_http_adresse_ausserhalb_warnt(client, monkeypatch):
    aufrufe = []
    monkeypatch.setattr(modellliste, "laden", lambda *a: aufrufe.append(a) or {"modelle": [], "frei_eingeben": True})
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": "http://beispiel.at"})
    assert r.status_code == 200 and r.json()["warnung"] == "unverschluesselt"
    for url in ("https://beispiel.at/v1", "http://127.0.0.1:1234/v1", "http://localhost:1234/v1",
                "http://192.168.1.20:1234/v1"):
        r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": url})
        assert r.json()["warnung"] is None, url
    assert len(aufrufe) == 5   # nie ein echter Netzaufruf (laden ist ersetzt)


@pytest.mark.parametrize("url", ["https://user:pass@beispiel.at/v1", "http://u:p@127.0.0.1:1234/v1",
                                 f"https://{SCHLUESSEL}@beispiel.at/v1", f"https://user:{SCHLUESSEL}@beispiel.at/v1"])
def test_adresse_mit_zugangsdaten_400(client, url):
    for pfad in ("/api/anbieter/modelle", "/api/anbieter/test"):
        r = schreib(client, "POST", pfad, json={"vorlage": "eigen", "url": url, "modell": "ok",
                                                "schluessel": SCHLUESSEL})
        assert r.status_code == 400, (pfad, r.text)
        assert not treffer(r.text, SCHLUESSEL)


def _import(client, html: str):
    return client.post("/api/austausch/import", headers=KOPF,
                       files={"datei": ("paket.html", html.encode("utf-8"), "text/html")})


def test_import_uebernimmt_kein_api_modell(client, fake, cfg):
    if "austausch" not in funktionen.vorhanden():
        pytest.skip("Modul austausch (007) ist nicht vorhanden")
    p = neues_projekt("Mit API exportiert", fotos=1)
    einrichten(client, fake, p, SCHLUESSEL)
    assert ende(starten(client, p, "transkribieren")).zustand == "fertig"
    kontrollieren(client, p)
    fake.antwort_json = json.loads(BEISPIEL.read_text(encoding="utf-8"))
    assert ende(starten(client, p, "generieren")).zustand == "fertig"
    html = client.get(f"/api/austausch/projekte/{p.slug}/download").text
    assert "api:" not in html and PROFILNAME not in html

    # Empfänger ohne dieses API-Profil: es gilt seine Standard-KI
    r = _import(client, html)
    assert r.status_code == 200, r.text
    assert Projekt.laden(r.json()["slug"]).meta().modell == "claude_code"

    # Eine von Hand ergänzte Angabe `modell` im Paket wird nicht übernommen
    for einsetzen in ('"projekt":{"modell":"api:eigen-1",', '"inhalt":{"modell":"api:eigen-1",'):
        r = _import(client, html.replace('"projekt":{', einsetzen, 1) if einsetzen.startswith('"projekt"')
                    else html.replace('"inhalt":{', einsetzen, 1))
        if r.status_code == 200:
            assert Projekt.laden(r.json()["slug"]).meta().modell == "claude_code"
        else:
            assert r.status_code == 400


def test_lernseite_ohne_api_und_profilname(client, fake, cfg):
    """Auch wenn der Standard ein API-Profil ist: die Lernseite verrät weder Kennung noch Name noch Adresse."""
    p = neues_projekt("Seite ohne Profil", fotos=1)
    einrichten(client, fake, p, SCHLUESSEL)
    assert ende(starten(client, p, "transkribieren")).zustand == "fertig"
    kontrollieren(client, p)
    fake.antwort_json = json.loads(BEISPIEL.read_text(encoding="utf-8"))
    assert ende(starten(client, p, "generieren")).zustand == "fertig"
    for text in (p.ausgabe.read_text(encoding="utf-8"), client.get(f"/api/projekte/{p.slug}/seite").text):
        assert "api:" not in text and "eigen-1" not in text and PROFILNAME not in text
        assert f"127.0.0.1:{fake.port}" not in text and not treffer(text, SCHLUESSEL)
