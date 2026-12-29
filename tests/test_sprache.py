"""Baustein Sprache (Feature 017): t, tx, Text, mit_sprache, Festlegen beim ersten Start, /texte.js, ui/sprache.js."""
from __future__ import annotations

import asyncio
import json
import pickle
import subprocess
import threading
from datetime import date

import pytest
from starlette.testclient import TestClient

from genut import config, hinweise, sprache
from genut.projekt import Projekt
from genut.sprache import Text, t, tx, von

TEXTE = {
    "Speichern": "Save",
    "Projekt {name} fehlt": "Project {name} is missing",
    "Kaputt {name}": "Broken {nmae}",
    "offen": "open",
    "offen\u241fraum": "not started",
    "Nur {n} Zeichen, nicht {x}": "Not {x}, only {n} characters",
}


@pytest.fixture
def englisch(monkeypatch, tmp_path):
    """Schalter an, eigene Textsammlung, eigene config.toml ohne Sprache."""
    pfad = tmp_path / "en.json"
    pfad.write_text(json.dumps(TEXTE), encoding="utf-8")
    monkeypatch.setattr(sprache, "TEXTE_PFAD", pfad)
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", True)
    monkeypatch.setattr(sprache, "_vorlaeufig", None)
    monkeypatch.delenv("GENUT_SPRACHE", raising=False)
    monkeypatch.setenv("GENUT_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("GENUT_PROJEKTE", str(tmp_path / "projekte"))
    sprache._texte.cache_clear()
    sprache._vorlagen.cache_clear()
    config.laden.cache_clear()
    yield
    sprache._texte.cache_clear()
    sprache._vorlagen.cache_clear()
    config.laden.cache_clear()


# ---------------------------------------------------------------- t, tx, Text

def test_deutsch_ist_der_text_selbst():
    assert t("Speichern") == "Speichern"
    assert t("Projekt {name} fehlt", name="Bio") == "Projekt Bio fehlt"


def test_englisch(englisch):
    with sprache.mit_sprache("en"):
        assert t("Speichern") == "Save"
        assert t("Projekt {name} fehlt", name="Bio") == "Project Bio is missing"
        assert t("Nur {n} Zeichen, nicht {x}", n=1, x=2) == "Not 2, only 1 characters"


def test_kontext(englisch):
    with sprache.mit_sprache("en"):
        assert t("offen") == "open"
        assert t("offen", "raum") == "not started"
        assert t("offen", "anderswo") == "open"


def test_fehlender_eintrag_und_kaputter_platzhalter_ergeben_deutsch(englisch):
    with sprache.mit_sprache("en"):
        assert t("Gibt es nicht") == "Gibt es nicht"
        assert t("Kaputt {name}", name="Bio") == "Kaputt Bio"
        assert t("Projekt {name} fehlt") == "Project {name} is missing"   # Wert vergessen: keine Ausnahme


def test_text_bleibt_deutsch_und_wird_am_rand_uebersetzt(englisch):
    x = tx("Projekt {name} fehlt", name="Bio")
    assert x == "Projekt Bio fehlt" and isinstance(x, str) and isinstance(x, Text)
    with sprache.mit_sprache("en"):
        assert str(x) == "Projekt Bio fehlt"
        assert t(x) == "Project Bio is missing"
        assert sprache.uebersetzt({"a": [x, "Speichern", 3]}) == {"a": ["Project Bio is missing", "Speichern", 3]}


def test_text_im_text(englisch):
    with sprache.mit_sprache("en"):
        assert t(tx("Projekt {name} fehlt", name=tx("offen"))) == "Project open is missing"


def test_werte_werden_nicht_noch_einmal_eingesetzt():
    assert t("Projekt {name} fehlt", name="{name}") == "Projekt {name} fehlt"


def test_ausnahmen(englisch):
    e = ValueError(tx("Projekt {name} fehlt", name="Bio"))
    assert str(e) == "Projekt Bio fehlt"
    with sprache.mit_sprache("en"):
        assert von(e) == "Project Bio is missing"
        assert von(ValueError(sprache.roh(e))) == "Project Bio is missing"
        assert von(ValueError("Speichern")) == "Speichern"   # Fremdes wird nie nachgeschlagen
    assert von(KeyError("x")) == "'x'"
    assert von(ValueError()) == ""


def test_text_uebersteht_prozessgrenze_und_schwaerzen():
    x = pickle.loads(pickle.dumps(tx("Projekt {name} fehlt", name="Bio")))
    assert isinstance(x, Text) and x.vorlage == "Projekt {name} fehlt" and x == "Projekt Bio fehlt"
    y = x.mit(lambda s: s.replace("Bio", "***"))
    assert isinstance(y, Text) and y == "Projekt *** fehlt"


def test_mit_sprache_gilt_je_thread_und_aufgabe(englisch):
    gesehen = {}

    async def aufgabe(code):
        with sprache.mit_sprache(code):
            await asyncio.sleep(0.01)
            gesehen[code] = sprache.aktuell()

    async def beide():
        await asyncio.gather(aufgabe("en"), aufgabe("de"))

    asyncio.run(beide())
    assert gesehen == {"en": "en", "de": "de"}
    with sprache.mit_sprache("en"):
        th = threading.Thread(target=lambda: gesehen.update(thread=sprache.aktuell()))
        th.start(), th.join()
        assert sprache.aktuell() == "en"
    assert gesehen["thread"] == "de"
    assert sprache.aktuell() == "de"


def test_probe_sprache(monkeypatch):
    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    assert t("Projekt {name} fehlt", name="Bio") == "⟦Projekt Bio fehlt⟧"
    with sprache.mit_sprache("en"):
        assert t("Speichern") == "⟦Speichern⟧"
    assert t("") == ""


def test_zahl_und_datum(englisch):
    assert sprache.zahl(1.5) == "1,5" and sprache.zahl(2, 2) == "2,00"
    assert sprache.datum(date(2026, 12, 29)) == "29.12.2026"
    with sprache.mit_sprache("en"):
        assert sprache.zahl(1.5) == "1.5" and sprache.datum(date(2026, 12, 29)) == "29/12/2026"


# ---------------------------------------------------------------- Welche Sprache gilt

def test_vorrang(englisch, monkeypatch):
    assert sprache.aktuell() == "de"
    config.wert_setzen("app", "sprache", "en")
    assert sprache.aktuell() == "en"
    monkeypatch.setenv("GENUT_SPRACHE", "de")
    assert sprache.aktuell() == "de"
    with sprache.mit_sprache("en"):
        assert sprache.aktuell() == "en"


def test_ohne_schalter_gilt_ueberall_deutsch(englisch, monkeypatch):
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", False)
    config.wert_setzen("app", "sprache", "en")
    monkeypatch.setenv("GENUT_SPRACHE", "en")
    with sprache.mit_sprache("en"):
        assert sprache.aktuell() == "de"


@pytest.mark.parametrize("kopf, erwartet", [
    ("en-US,en;q=0.9,de;q=0.8", "en"), ("de-AT,de;q=0.9,en;q=0.8", "de"), ("de", "de"), ("fr-FR,de;q=0.5", "en"),
    (None, "de"), ("", "de"), ("DE-de", "de"), ("den", "en"),
])
def test_frische_installation_folgt_dem_browser(englisch, kopf, erwartet):
    sprache.festlegen(kopf)
    assert config.laden()["app"]["sprache"] == erwartet
    sprache.festlegen("de" if erwartet == "en" else "en")   # danach steht sie fest
    assert config.laden()["app"]["sprache"] == erwartet


def test_bestehende_installation_mit_projekt_bleibt_deutsch(englisch):
    """Update von 0.3.0: Projekte, aber noch kein zustand.json."""
    Projekt.anlegen("Alt")
    assert not (config.projekte_ordner() / "zustand.json").exists()
    sprache.festlegen("en-US")
    assert config.laden()["app"]["sprache"] == "de"


def test_bestehende_installation_mit_hinweis_bleibt_deutsch(englisch):
    hinweise.bestaetigen("start", hinweise.START.version)
    sprache.festlegen("en-US")
    assert config.laden()["app"]["sprache"] == "de"


def test_festlegen_ohne_schalter_speichert_nichts(englisch, monkeypatch):
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", False)
    sprache.festlegen("en-US")
    assert not config.config_pfad().exists()


def test_festlegen_wenn_die_datei_nicht_beschreibbar_ist(englisch, monkeypatch):
    def kaputt(*a):
        raise OSError("nur lesen")
    monkeypatch.setattr(config, "wert_setzen", kaputt)
    sprache.festlegen("en-US")
    assert sprache.aktuell() == "en"


def test_erste_anfrage_legt_fest(englisch):
    from genut.server import app
    c = TestClient(app)
    antwort = c.get("/ui/", headers={"Accept-Language": "en-GB"})
    assert '<html lang="en"' in antwort.text
    assert config.laden()["app"]["sprache"] == "en"


# ---------------------------------------------------------------- Einstellung

def test_einstellung_nur_mit_schalter(englisch, monkeypatch):
    from genut import einstellungen
    assert "app.sprache" in einstellungen.werte()
    einstellungen.aendern({"app.sprache": "en"})
    assert sprache.aktuell() == "en"
    with pytest.raises(einstellungen.EinstellungFehler):
        einstellungen.aendern({"app.sprache": "fr"})
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", False)
    assert "app.sprache" not in einstellungen.werte()


def test_nicht_festgelegte_sprache_ist_kein_ungueltiger_wert(englisch):
    from genut import einstellungen
    assert "app.sprache" not in einstellungen.ungueltige()
    assert einstellungen.werte()["app.sprache"] == "de"


# ---------------------------------------------------------------- Texte im Browser

def test_texte_js(englisch):
    from genut.server import app
    c = TestClient(app)
    r = c.get("/texte.js")
    assert r.headers["content-type"].startswith("text/javascript") and r.headers["cache-control"] == "no-cache"
    assert 'export const SPRACHE = "de"' in r.text and "Save" not in r.text
    assert c.get("/texte.js", headers={"If-None-Match": r.headers["etag"], "X-Genut": "1"}).status_code == 304
    config.wert_setzen("app", "sprache", "en")
    r2 = c.get("/texte.js")
    assert 'export const SPRACHE = "en"' in r2.text and "Save" in r2.text and r2.headers["etag"] != r.headers["etag"]


def test_feste_texte_der_index_seite(monkeypatch):
    from genut.server import app
    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    text = TestClient(app).get("/ui/").text
    for satz in ("Fotos → Lernseiten", "Projekte", "Einstellungen", "KI für neue Projekte und das geöffnete Projekt"):
        assert f"⟦{satz}⟧" in text, satz


def _im_browser(texte: dict, code: str, ausdruck: str, tmp_path):
    """`ui/sprache.js` in Node, mit einer eigenen `/texte.js`."""
    quelle = (config.WURZEL / "ui" / "sprache.js").read_text(encoding="utf-8")
    (tmp_path / "texte.mjs").write_text(f"export const SPRACHE = {json.dumps(code)};\nexport const TEXTE = {json.dumps(texte)};",
                                        encoding="utf-8")
    (tmp_path / "sprache.mjs").write_text(quelle.replace("'/texte.js'", "'./texte.mjs'"), encoding="utf-8")
    (tmp_path / "lauf.mjs").write_text(
        f"import * as s from './sprache.mjs';\nconst {{ t, zahl, datum, zeit, sortiert }} = s;\n"
        f"console.log(JSON.stringify({ausdruck}));", encoding="utf-8")
    r = subprocess.run([config.node_befehl(), str(tmp_path / "lauf.mjs")], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_ui_sprache_js_verhaelt_sich_wie_python(tmp_path):
    a = "[t('Speichern'), t('Projekt {name} fehlt', {name: 'Bio'}), t('Kaputt {name}', {name: 'Bio'}), t('offen', {}, 'raum'), " \
        "t('Neu'), zahl(1234.5), datum('2026-12-29'), sortiert([{n:'b'},{n:'Ä'},{n:'a'}], 'n').map(x => x.n)]"
    assert _im_browser(TEXTE, "en", a, tmp_path) == [
        "Save", "Project Bio is missing", "Kaputt Bio", "not started", "Neu", "1,234.5", "29/12/2026", ["a", "Ä", "b"]]
    de = _im_browser({}, "de", a, tmp_path)
    assert de[:5] == ["Speichern", "Projekt Bio fehlt", "Kaputt Bio", "offen", "Neu"] and de[6] == "29.12.2026"
    assert _im_browser({}, "xx", "[t('Projekt {name} fehlt', {name: 'Bio'})]", tmp_path) == ["⟦Projekt Bio fehlt⟧"]


# ---------------------------------------------------------------- Gespeicherte Sätze und Antworten des Servers

def test_gespeichert(englisch):
    with sprache.mit_sprache("en"):
        assert t(sprache.gespeichert("Projekt Bio fehlt")) == "Project Bio is missing"
        assert t(sprache.gespeichert("Projekt offen fehlt")) == "Project open is missing"   # auch die Werte
        assert t(sprache.gespeichert("Speichern")) == "Save"
        assert sprache.gespeichert("Etwas anderes") == "Etwas anderes"
    assert type(sprache.gespeichert("Projekt Bio fehlt")) is str   # deutsch: nichts zu tun


@pytest.fixture
def app_client(monkeypatch):
    from genut import server

    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    return TestClient(server.app, base_url="http://127.0.0.1:8765", headers={"X-Genut": "1"})


def test_antworten_des_servers(englisch, app_client):
    r = app_client.get("/api/projekte/gibt-es-nicht")
    assert (r.status_code, r.json()) == (404, {"detail": "⟦Projekt gibt-es-nicht nicht gefunden⟧"})
    faecher = app_client.get("/api/faecher").json()
    assert all(f["name"].startswith("⟦") for f in faecher)


def test_ereignis_uebersetzt_und_protokoll_deutsch(englisch, monkeypatch):
    from genut import server

    monkeypatch.setenv("GENUT_SPRACHE", "xx")
    ereignis = server._geschwaerzt({"text": tx("Projekt {name} fehlt", name="Bio"), "liste": [tx("offen")]})
    assert ereignis == {"text": "Projekt Bio fehlt", "liste": ["offen"]}
    zeile = server._sse(ereignis)
    assert "⟦Projekt Bio fehlt⟧" in zeile and "⟦offen⟧" in zeile


def test_keine_route_umgeht_die_uebersetzung():
    """Mit `-> dict` oder `response_model` schreibt FastAPI die Antwort selbst: Aus `Text` wird `str`, der Satz bliebe deutsch."""
    from genut import server
    schuld = [r.path for r in server.app.routes if getattr(r, "response_model", None) is not None]
    assert schuld == []
