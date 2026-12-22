"""Routen /api/anbieter/… und Speichern (009 T011): Einrichten gegen den Fake-Anbieter, Schreibschutz, Fehler."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from genut import config
from genut.funktionen.anbieter import modellliste, verbindungstest
from genut.modelle import openai_kompatibel
from genut.projekt import Projekt
from genut.server import app
from tests.fixtures.fake_openai import FakeAnbieter

SCHLUESSEL = "sk-geheim-0123456789abcdefXYZ"
KOPF = {"X-Genut": "1"}


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('# Kommentar\n[modell]\nstandard = "claude_code"\nauswahl = ["claude_code", "gemini"]\n',
                    encoding="utf-8")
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
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


def schreib(client, methode, pfad, **kw):
    return client.request(methode, pfad, headers=KOPF, **kw)


def _testen(client, fake, modell="ok", schluessel=SCHLUESSEL, vorlage="eigen", **extra):
    """Startet den Verbindungstest und wartet auf sein Ende; liefert (id, Zustand)."""
    r = schreib(client, "POST", "/api/anbieter/test",
                json={"vorlage": vorlage, "url": fake.url, "modell": modell, "schluessel": schluessel, **extra})
    assert r.status_code == 202, r.text
    kennung = r.json()["test"]
    for _ in range(200):
        z = client.get(f"/api/anbieter/test/{kennung}").json()
        if z["zustand"] != "laeuft":
            return kennung, z
        time.sleep(0.05)
    raise AssertionError("Test endet nicht")


def toml_api(cfg):
    import tomllib
    return tomllib.loads(cfg.read_text(encoding="utf-8")).get("api", {})


# ---------------------------------------------------------------- kompletter Ablauf

def test_kompletter_ablauf_speichert_profil_und_schluessel_getrennt(client, fake, cfg, tmp_path):
    kennung, z = _testen(client, fake)
    assert z["zustand"] == "bestanden" and z["json_stufe"] == 1
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung, "name": "Mein Fake"})
    assert r.status_code == 201
    assert r.json() == {"ki": "api:eigen-1", "kennung": "eigen-1", "name": "Mein Fake", "modell": "ok",
                        "vorlage": "eigen", "maske": SCHLUESSEL[:3] + "…" + SCHLUESSEL[-4:]}
    profil = toml_api(cfg)["eigen-1"]
    assert (profil["name"], profil["vorlage"], profil["url"], profil["modell"], profil["json_stufe"]) == (
        "Mein Fake", "eigen", fake.url, "ok", 1)
    assert "getestet" in profil
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert env == f"GENUT_API_EIGEN_1_KEY={SCHLUESSEL}\n"
    assert SCHLUESSEL not in cfg.read_text(encoding="utf-8") and SCHLUESSEL not in r.text
    ki = client.get("/api/ki").json()
    assert [(p["ki"], p["bereit"]) for p in ki["api_profile"]] == [("api:eigen-1", True)]
    assert client.get(f"/api/anbieter/test/{kennung}").json()["zustand"] == "bestanden"   # Test bleibt lesbar


def test_nicht_bestandener_test_speichert_nichts(client, fake, cfg, tmp_path):
    kennung, z = _testen(client, fake, modell="ohne-bild")
    assert z["zustand"] == "durchgefallen"
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung, "name": "X"})
    assert (r.status_code, r.json()["detail"]) == (409, "Der Verbindungstest ist nicht bestanden")
    assert toml_api(cfg) == {} and not (tmp_path / ".env").exists()


def test_test_nur_einmal_speicherbar(client, fake):
    kennung, _ = _testen(client, fake)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung}).status_code == 201
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung}).status_code == 409


def test_unbekannter_test(client):
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": "at-gibtesnicht"}).status_code == 404
    assert client.get("/api/anbieter/test/at-gibtesnicht").status_code == 404
    assert schreib(client, "POST", "/api/anbieter/test/at-gibtesnicht/abbrechen").status_code == 404
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": 5}).status_code == 404


def test_namen_vorschlag_und_doppelt(client, fake):
    k1, _ = _testen(client, fake)
    r1 = schreib(client, "POST", "/api/anbieter/profile", json={"test": k1, "name": ""})
    assert r1.json()["name"] == "Eigener Anbieter ok"            # Vorschlag
    k2, _ = _testen(client, fake)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k2, "name": "eigener ANBIETER ok"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")
    r2 = schreib(client, "POST", "/api/anbieter/profile", json={"test": k2})   # Fehler hat den Test nicht verbraucht
    assert r2.status_code == 201 and r2.json()["name"] == "Eigener Anbieter ok 2" and r2.json()["kennung"] == "eigen-2"


def test_name_zu_lang(client, fake):
    k, _ = _testen(client, fake)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "x" * 61}).status_code == 400


def test_kennung_hoechste_nummer_plus_eins(client, fake, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[api.eigen-5]\nname = "alt"\nurl = "http://x"\nmodell = "m"\n',
                   encoding="utf-8")
    config.laden.cache_clear()
    k, _ = _testen(client, fake)
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k}).json()["kennung"] == "eigen-6"


def test_fuer_projekt_und_standard(client, fake, cfg):
    p = Projekt.anlegen("Mein Projekt")
    k, _ = _testen(client, fake)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "A", "fuer": "projekt", "slug": p.slug})
    assert r.status_code == 201 and p.meta().modell == "api:eigen-1"
    k, _ = _testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "name": "B", "fuer": "standard"})
    assert client.get("/api/ki").json()["standard"] == "api:eigen-2"


def test_fuer_projekt_unbekanntes_projekt_verbraucht_den_test_nicht(client, fake):
    k, _ = _testen(client, fake)
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "projekt", "slug": "gibt-es-nicht"})
    assert r.status_code == 404
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "projekt"}).status_code == 400
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k, "fuer": "foo"}).status_code == 400
    assert schreib(client, "POST", "/api/anbieter/profile", json={"test": k}).status_code == 201


def test_eigen_ohne_schluessel_kein_env_eintrag(client, fake, cfg, tmp_path):
    k, z = _testen(client, fake, schluessel=None)
    assert z["zustand"] == "bestanden"
    assert "authorization" not in fake.anfragen[-1]["kopf"]
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": k})
    assert r.status_code == 201 and r.json()["maske"] is None
    assert not (tmp_path / ".env").exists()
    assert client.get("/api/ki").json()["api_profile"][0]["bereit"] is True


def test_schluessel_geht_nur_an_die_profiladresse(client, fake):
    _testen(client, fake)
    assert {a["kopf"].get("authorization") for a in fake.anfragen} == {f"Bearer {SCHLUESSEL}"}


# ---------------------------------------------------------------- Vorlagen und Modellliste

def test_vorlagen(client):
    daten = client.get("/api/anbieter/vorlagen").json()["vorlagen"]
    assert [v["kennung"] for v in daten] == ["openai", "xai", "openrouter", "mistral", "groq", "deepseek", "lmstudio",
                                            "eigen"]
    openai = daten[0]
    assert openai["url"] == "https://api.openai.com/v1" and openai["schluessel"] == "pflicht"
    assert openai["empfohlen"] == "gpt-6-luna" and "ChatGPT-Plus-Abo" in openai["hinweis"]
    assert daten[-1]["url"] is None and daten[-1]["schluessel"] == "optional"


def test_mistral_vorlage_warnt_vor_der_api_regel(client):
    """Mistrals Verbraucher-AGB schließen API und Studio aus („limited to business customers“, Stand 2026-12-18)."""
    mistral = next(v for v in client.get("/api/anbieter/vorlagen").json()["vorlagen"] if v["kennung"] == "mistral")
    assert "Geschäftskunden" in mistral["hinweis"] and "Vibe" in mistral["hinweis"]


def test_modelle_route(client, fake):
    fake.modelle = ["ok", "whisper-1"]
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": fake.url,
                                                               "schluessel": SCHLUESSEL})
    assert r.status_code == 200
    assert r.json() == {"modelle": [{"id": "ok", "bilder": None, "empfohlen": False, "versteckt": False},
                                    {"id": "whisper-1", "bilder": None, "empfohlen": False, "versteckt": True}],
                        "frei_eingeben": False, "warnung": None}
    assert SCHLUESSEL not in r.text


def test_modelle_warnung_unverschluesselt(client, monkeypatch):
    monkeypatch.setattr(modellliste, "laden", lambda *a: {"modelle": [], "frei_eingeben": True})
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": "http://beispiel.at/v1"})
    assert r.json()["warnung"] == "unverschluesselt" and r.json()["frei_eingeben"] is True


def test_modelle_fehler_vom_anbieter(client, fake):
    fake.models_status = 401
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": fake.url, "schluessel": "k"})
    assert (r.status_code, r.json()["detail"]) == (400, "Der Schlüssel wird nicht angenommen")
    fake.models_status = 404
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": fake.url})
    assert r.status_code == 200 and r.json()["frei_eingeben"] is True   # /models 404 → frei eingeben


def test_modelle_mit_ziel_nimmt_gespeicherten_schluessel(client, fake):
    k, _ = _testen(client, fake)
    schreib(client, "POST", "/api/anbieter/profile", json={"test": k})
    r = schreib(client, "POST", "/api/anbieter/modelle", json={"vorlage": "eigen", "url": fake.url, "ziel": "eigen-1"})
    assert r.status_code == 200
    assert fake.anfragen[-1]["kopf"]["authorization"] == f"Bearer {SCHLUESSEL}"


# ---------------------------------------------------------------- Eingaben prüfen

@pytest.mark.parametrize("body, text", [
    ({"vorlage": "gibts-nicht"}, "Bitte wähle einen Anbieter"),
    ({}, "Bitte wähle einen Anbieter"),
    ({"vorlage": "openai"}, "Bitte gib einen Schlüssel ein"),
    ({"vorlage": "openai", "schluessel": "a b"}, "Schlüssel hat eine unzulässige Form"),
    ({"vorlage": "openai", "schluessel": 5}, "Schlüssel hat eine unzulässige Form"),
    ({"vorlage": "eigen", "url": "ftp://x"}, "Die Adresse muss mit http:// oder https:// beginnen"),
    ({"vorlage": "eigen", "url": ""}, "Die Adresse muss mit http:// oder https:// beginnen"),
    ({"vorlage": "eigen"}, "Die Adresse muss mit http:// oder https:// beginnen"),
    ({"vorlage": "eigen", "url": "https://u:p@x.example/v1"}, "Die Adresse darf keinen Benutzernamen und kein Passwort enthalten"),
    ({"vorlage": "eigen", "url": "https://u@x.example/v1"}, "Die Adresse darf keinen Benutzernamen und kein Passwort enthalten"),
])
def test_eingaben_werden_geprueft(client, body, text):
    for pfad in ("/api/anbieter/modelle", "/api/anbieter/test"):
        r = schreib(client, "POST", pfad, json={**body, "modell": "m"})
        assert (r.status_code, r.json()["detail"]) == (400, text), pfad


def test_test_braucht_ein_modell(client, fake):
    r = schreib(client, "POST", "/api/anbieter/test", json={"vorlage": "eigen", "url": fake.url})
    assert (r.status_code, r.json()["detail"]) == (400, "Bitte wähle ein Modell")
    r = schreib(client, "POST", "/api/anbieter/test", json={"vorlage": "eigen", "url": fake.url, "modell": "x" * 201})
    assert r.status_code == 400


def test_kaputter_body_ohne_echo_des_schluessels(client):
    for pfad in ("/api/anbieter/modelle", "/api/anbieter/test", "/api/anbieter/profile"):
        for roh in (f'[{json.dumps(SCHLUESSEL)}]', f'{{"schluessel": "{SCHLUESSEL}"', SCHLUESSEL):
            r = client.post(pfad, content=roh, headers={**KOPF, "Content-Type": "application/json"})
            assert r.status_code in (400, 404) and SCHLUESSEL not in r.text, (pfad, roh)


def test_zweiter_test_waehrend_des_ersten_409(client, fake):
    fake.dauer = 30
    r = schreib(client, "POST", "/api/anbieter/test", json={"vorlage": "eigen", "url": fake.url, "modell": "langsam"})
    assert r.status_code == 202
    r2 = schreib(client, "POST", "/api/anbieter/test", json={"vorlage": "eigen", "url": fake.url, "modell": "ok"})
    assert (r2.status_code, r2.json()["detail"]) == (409, "Es läuft schon ein Verbindungstest")
    a = schreib(client, "POST", f"/api/anbieter/test/{r.json()['test']}/abbrechen")
    assert a.status_code == 200
    for _ in range(100):
        if client.get(f"/api/anbieter/test/{r.json()['test']}").json()["zustand"] == "abgebrochen":
            break
        time.sleep(0.05)
    else:
        raise AssertionError("nicht abgebrochen")


# ---------------------------------------------------------------- Schreibschutz und Modulschalter

def test_ohne_x_genut_403_auf_jeder_schreibenden_route(client):
    for pfad in ("/api/anbieter/modelle", "/api/anbieter/test", "/api/anbieter/test/at-x/abbrechen",
                 "/api/anbieter/profile"):
        assert client.post(pfad, json={}).status_code == 403, pfad
        assert client.post(pfad, json={}, headers={"X-Genut": "1", "Origin": "http://evil.example"}).status_code == 403
        assert client.post(pfad, json={}, headers={"X-Genut": "1", "Host": "evil.example:80"}).status_code == 403


def test_modul_aus_404(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[funktionen]\nanbieter = false\n", encoding="utf-8")
    config.laden.cache_clear()
    assert client.get("/api/anbieter/vorlagen").status_code == 404
    assert schreib(client, "POST", "/api/anbieter/test", json={}).status_code == 404
    assert schreib(client, "POST", "/api/anbieter/profile", json={}).status_code == 404


# ---------------------------------------------------------------- Grundlage für 010: Verwaltung (T022)

NEUER_SCHLUESSEL = "sk-neu-9876543210fedcbaQRS"


def _einrichten(client, fake, name=None, **extra):
    """Test + Speichern; liefert die Antwort der POST-Route."""
    kennung, z = _testen(client, fake, **extra)
    assert z["zustand"] == "bestanden", z
    r = schreib(client, "POST", "/api/anbieter/profile", json={"test": kennung, **({"name": name} if name else {})})
    assert r.status_code == 201, r.text
    return r.json()


def test_verwaltung_liste_mit_projektzahl_ohne_schluessel(client, fake):
    assert client.get("/api/anbieter/profile").json() == {"api_profile": [], "cli_profile": []}
    p = _einrichten(client, fake, "Mein Fake")
    Projekt.anlegen("Eins", modell=p["ki"])
    Projekt.anlegen("Zwei", modell=p["ki"])
    Projekt.anlegen("Drei", modell="gemini")
    r = client.get("/api/anbieter/profile")
    assert r.status_code == 200 and SCHLUESSEL not in r.text
    eintrag = r.json()["api_profile"][0]
    assert eintrag["ki"] == "api:eigen-1" and eintrag["name"] == "Mein Fake" and eintrag["vorlage"] == "eigen"
    assert eintrag["url"] == fake.url and eintrag["modell"] == "ok" and eintrag["bereit"] is True
    assert eintrag["schluessel_gesetzt"] is True and eintrag["maske"] == SCHLUESSEL[:3] + "…" + SCHLUESSEL[-4:]
    assert eintrag["projekte"] == 2 and eintrag["getestet"]


def test_verwaltung_umbenennen(client, fake, cfg):
    _einrichten(client, fake, "Eins")
    _einrichten(client, fake, "Zwei")
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "  Neuer Name  "})
    assert r.status_code == 200 and r.json()["name"] == "Neuer Name"
    assert toml_api(cfg)["eigen-1"]["name"] == "Neuer Name"
    # Groß-/Kleinschreibung des eigenen Namens ändern ist erlaubt, ein fremder Name nicht
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "NEUER NAME"}).status_code == 200
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "zwei"})
    assert (r.status_code, r.json()["detail"]) == (409, "Diesen Namen gibt es schon")
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "  "}).status_code == 400
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"name": "x" * 61}).status_code == 400
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={}).status_code == 400
    assert toml_api(cfg)["eigen-1"]["name"] == "NEUER NAME"


def test_verwaltung_modell_wechseln_nur_mit_bestandenem_test_fuer_genau_dieses_profil(client, fake, cfg):
    _einrichten(client, fake)
    _einrichten(client, fake)                                        # eigen-2
    vorher = toml_api(cfg)["eigen-1"]
    k_fremd, _ = _testen(client, fake, modell="nur-json-object", ziel="eigen-2", schluessel=None)
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": k_fremd})
    assert r.status_code == 409 and toml_api(cfg)["eigen-1"] == vorher         # Test eines anderen API-Profils
    k_durch, z = _testen(client, fake, modell="ohne-bild", ziel="eigen-1", schluessel=None)
    assert z["zustand"] == "durchgefallen"
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": k_durch}).status_code == 409
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": "at-gibtsnicht"}).status_code == 404
    k, z = _testen(client, fake, modell="nur-json-object", ziel="eigen-1", schluessel=None)
    assert z["zustand"] == "bestanden"
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": k})
    assert r.status_code == 200 and r.json()["modell"] == "nur-json-object" and SCHLUESSEL not in r.text
    neu = toml_api(cfg)["eigen-1"]
    assert (neu["modell"], neu["json_stufe"], neu["name"], neu["url"]) == ("nur-json-object", 2, vorher["name"], vorher["url"])
    assert neu["getestet"]
    assert schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": k}).status_code == 409   # nur einmal


def test_verwaltung_schluessel_tauschen_ohne_modellwechsel(client, fake, cfg, tmp_path):
    _einrichten(client, fake)
    modell = toml_api(cfg)["eigen-1"]["modell"]
    k, z = _testen(client, fake, modell=modell, ziel="eigen-1", schluessel=NEUER_SCHLUESSEL)
    assert z["zustand"] == "bestanden"
    assert fake.anfragen[-1]["kopf"]["authorization"] == f"Bearer {NEUER_SCHLUESSEL}"
    r = schreib(client, "PATCH", "/api/anbieter/profile/eigen-1", json={"test": k})
    assert r.status_code == 200 and NEUER_SCHLUESSEL not in r.text
    assert (tmp_path / ".env").read_text(encoding="utf-8") == f"GENUT_API_EIGEN_1_KEY={NEUER_SCHLUESSEL}\n"
    assert toml_api(cfg)["eigen-1"]["modell"] == modell
    assert NEUER_SCHLUESSEL not in cfg.read_text(encoding="utf-8")
    assert client.get("/api/anbieter/profile").json()["api_profile"][0]["maske"] == NEUER_SCHLUESSEL[:3] + "…" + NEUER_SCHLUESSEL[-4:]


def test_verwaltung_loeschen_entfernt_beides_und_laesst_den_rest_bytegleich(client, fake, cfg, tmp_path):
    _einrichten(client, fake, "Eins")
    config_mit_eins = cfg.read_bytes()
    env_mit_eins = (tmp_path / ".env").read_bytes()
    zwei = _einrichten(client, fake, "Zwei", schluessel=NEUER_SCHLUESSEL)
    Projekt.anlegen("Mit Zwei", modell=zwei["ki"])
    Projekt.anlegen("Auch Zwei", modell=zwei["ki"])
    r = schreib(client, "DELETE", "/api/anbieter/profile/eigen-2")
    assert r.status_code == 200 and r.json() == {"projekte": 2}
    assert cfg.read_bytes() == config_mit_eins and (tmp_path / ".env").read_bytes() == env_mit_eins
    assert [p["kennung"] for p in client.get("/api/anbieter/profile").json()["api_profile"]] == ["eigen-1"]
    # Projekte bleiben unverändert und zeigen jetzt ins Leere: Job-Start → 409, nichts angelegt
    projekt = Projekt.laden("mit-zwei")
    assert projekt.meta().modell == "api:eigen-2"
    r = schreib(client, "POST", "/api/projekte/mit-zwei/jobs", json={"art": "pruefen_bauen"})
    assert r.status_code == 409
    assert schreib(client, "DELETE", "/api/anbieter/profile/eigen-2").status_code == 404


def test_verwaltung_loeschen_stellt_den_standard_um(client, fake, cfg):
    p = _einrichten(client, fake)
    config.wert_setzen("modell", "standard", p["ki"])
    assert client.get("/api/ki").json()["standard"] == "api:eigen-1"
    assert schreib(client, "DELETE", "/api/anbieter/profile/eigen-1").status_code == 200
    assert client.get("/api/ki").json()["standard"] == "claude_code"       # erste KI aus `auswahl`
    # ein anderer Standard bleibt, wie er ist
    q = _einrichten(client, fake)
    config.wert_setzen("modell", "standard", "gemini")
    assert schreib(client, "DELETE", f"/api/anbieter/profile/{q['kennung']}").status_code == 200
    assert client.get("/api/ki").json()["standard"] == "gemini"


def test_verwaltung_unbekannte_kennung_und_schreibschutz(client, fake):
    _einrichten(client, fake)
    for kennung in ("gibtsnicht", "GROSS", "a" * 40):
        assert schreib(client, "PATCH", f"/api/anbieter/profile/{kennung}", json={"name": "x"}).status_code == 404
        assert schreib(client, "DELETE", f"/api/anbieter/profile/{kennung}").status_code == 404
    for methode in ("PATCH", "DELETE"):
        pfad = "/api/anbieter/profile/eigen-1"
        assert client.request(methode, pfad, json={"name": "x"}).status_code == 403
        assert client.request(methode, pfad, json={"name": "x"},
                              headers={"X-Genut": "1", "Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/anbieter/profile").json()["api_profile"][0]["name"]      # nichts verändert


def test_verwaltung_modul_aus_404(client, cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[funktionen]\nanbieter = false\n", encoding="utf-8")
    config.laden.cache_clear()
    assert client.get("/api/anbieter/profile").status_code == 404
    assert schreib(client, "DELETE", "/api/anbieter/profile/eigen-1").status_code == 404
