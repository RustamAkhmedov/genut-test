"""`pruefung = "auto"` (specs/005b-ein-genut/research.md R3): die Prüfung gibt es nur, solange Claude bereit ist."""
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from genut import funktionen
from genut.config import laden
from genut.funktionen import pruefung
from genut.server import app

from .fake import FakeModell, einsetzen

T1 = "t-00000001"


def _config(monkeypatch, tmp_path, wert: str) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(f"[funktionen]\npruefung = {wert}\n", encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    laden.cache_clear()


@pytest.fixture(autouse=True)
def _auto(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, '"auto"')
    yield
    laden.cache_clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def s(projekt_mit_inhalt):
    return projekt_mit_inhalt.slug


def quelle(monkeypatch, zustand: dict) -> list:
    """Fake-Erkennung; `zustand["claude_code"]` lässt sich im Test ändern. Gibt die Abfragen zurück."""
    abfragen = []

    def fn(name):
        abfragen.append(name)
        return zustand.get(name)

    monkeypatch.setattr(funktionen, "_ki_quelle", fn)
    return abfragen


def verfuegbar(c) -> bool:
    r = c.get("/api/pruefung/verfuegbar")
    assert r.status_code == 200, r.text
    return r.json()["verfuegbar"]


def alle_routen(c, s, pid="pr-00000000"):
    b = f"/api/projekte/{s}/pruefungen"
    for methode, pfad, kw in [("get", b, {}), ("post", b, {"json": {"themen": [T1], "fragen": 3}}),
                              ("get", f"{b}/{pid}", {}), ("post", f"{b}/{pid}/antwort", {"json": {"text": "x"}}),
                              ("post", f"{b}/{pid}/weiter", {}), ("post", f"{b}/{pid}/beenden", {}),
                              ("delete", f"{b}/{pid}", {})]:
        yield methode, pfad, getattr(c, methode)(pfad, **kw)


@pytest.mark.parametrize("wert,an", [(True, True), ("auto", True), (False, False), ("ja", False), (1, False)])
def test_aktiv_ohne_ki_abfrage(monkeypatch, wert, an):
    abfragen = quelle(monkeypatch, {"claude_code": False})
    assert pruefung.aktiv({"funktionen": {"pruefung": wert}}) is an
    assert abfragen == []


def test_wechsel_ohne_neustart(client, s, monkeypatch):
    einsetzen(monkeypatch, FakeModell())
    zustand = {"claude_code": True, "gemini": False}
    quelle(monkeypatch, zustand)
    assert verfuegbar(client) is True
    r = client.post(f"/api/projekte/{s}/pruefungen", json={"themen": [T1], "fragen": 3})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    zustand["claude_code"] = False
    assert verfuegbar(client) is False
    for methode, pfad, antwort in alle_routen(client, s, pid):
        assert antwort.status_code == 404, (methode, pfad)

    zustand["claude_code"] = True
    assert verfuegbar(client) is True
    assert client.get(f"/api/projekte/{s}/pruefungen/{pid}").status_code == 200  # nichts ging verloren


@pytest.mark.parametrize("fn", [None, lambda name: None, lambda name: 1 / 0])
def test_ohne_quelle_oder_unbekannt(client, s, monkeypatch, fn):
    monkeypatch.setattr(funktionen, "_ki_quelle", fn)
    assert verfuegbar(client) is False
    for methode, pfad, antwort in alle_routen(client, s):
        assert antwort.status_code == 404, (methode, pfad)


def test_ohne_modul_ki_einrichtung(monkeypatch, tmp_path, s):
    """Gelöschter Ordner genut/funktionen/ki_einrichtung/: niemand registriert eine Quelle, die Prüfung ist aus."""
    ohne = tmp_path / "ohne"
    ohne.mkdir()
    for n in funktionen.vorhanden():
        if n != "ki_einrichtung":
            (ohne / n).symlink_to(Path(funktionen.__path__[0]) / n, target_is_directory=True)
    monkeypatch.setattr(funktionen, "__path__", [str(ohne)])
    neu = FastAPI()
    assert "ki_einrichtung" not in funktionen.einhaengen_alle(neu)
    c = TestClient(neu)
    assert verfuegbar(c) is False
    for methode, pfad, antwort in alle_routen(c, s):
        assert antwort.status_code == 404, (methode, pfad)


def test_ki_status_fragt_pruefung_nicht_ab(client, monkeypatch):
    """`GET /api/ki` läuft bei jedem Seitenwechsel: `aktiv()` darf keine Erkennung auslösen."""
    def verboten(name):
        raise AssertionError("keine Erkennung beim Abruf von `module`")

    gerufen = []
    monkeypatch.setattr(funktionen, "_ki_quelle", lambda name: gerufen.append(name) or verboten(name))
    ki = client.get("/api/ki").json()
    assert "pruefung" in ki["module"] and gerufen == []


def test_true_immer_verfuegbar(client, s, monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, "true")
    abfragen = quelle(monkeypatch, {"claude_code": False})
    assert verfuegbar(client) is True
    assert client.get(f"/api/projekte/{s}/pruefungen").status_code == 200
    assert abfragen == []


def test_false_ueberall_404(client, s, monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, "false")
    quelle(monkeypatch, {"claude_code": True})
    assert client.get("/api/pruefung/verfuegbar").status_code == 404  # Modul aus wie in 005
    for methode, pfad, antwort in alle_routen(client, s):
        assert antwort.status_code == 404, (methode, pfad)
    assert "pruefung" not in client.get("/api/ki").json()["module"]


# ---------------------------------------------------------------- seit 2026-12-18: jede KI genügt, die KI des Projekts prüft

@pytest.mark.parametrize("ki", ["gemini", "ollama"])
def test_jede_bereite_ki_genuegt(client, s, monkeypatch, ki):
    quelle(monkeypatch, {"claude_code": False, ki: True})
    assert verfuegbar(client) is True
    assert client.get(f"/api/projekte/{s}/pruefungen").status_code == 200


def test_api_profil_und_abo_programm_genuegen(client, s, monkeypatch, tmp_path):
    from genut.modelle import api_profile, cli_profile

    quelle(monkeypatch, {"claude_code": False, "gemini": False, "ollama": False})
    assert verfuegbar(client) is False
    monkeypatch.setattr(api_profile, "alle", lambda: [api_profile.ApiProfil("x-1", "X", "eigen", "http://a", "m")])
    monkeypatch.setattr(api_profile, "bereit", lambda k: True)
    assert verfuegbar(client) is True
    monkeypatch.setattr(api_profile, "alle", lambda: [])
    assert verfuegbar(client) is False
    monkeypatch.setattr(cli_profile, "alle", lambda: [cli_profile.CliProfil("codex-1", "Codex", "codex")])
    monkeypatch.setattr(cli_profile, "bereit", lambda k: True)
    assert verfuegbar(client) is True
    monkeypatch.setattr(cli_profile, "bereit", lambda k: False)
    assert verfuegbar(client) is False


@pytest.mark.parametrize("ki", ["claude_code", "gemini", "ollama", "api:eigen-1", "cli:codex-1"])
def test_pruefung_laeuft_mit_der_ki_des_projekts(client, s, monkeypatch, ki):
    from genut.projekt import Projekt

    fake = einsetzen(monkeypatch, FakeModell())
    quelle(monkeypatch, {"claude_code": True})
    p = Projekt.laden(s)
    m = p.meta()
    m.modell = ki
    p.meta_speichern(m)
    r = client.post(f"/api/projekte/{s}/pruefungen", json={"themen": [T1], "fragen": 3})
    assert r.status_code == 200, r.text
    assert fake.kis and set(fake.kis) == {ki}


def test_mikrofon_hinweis_gehoert_zum_modul(client, tmp_path, monkeypatch):
    """013 US7: Der Hinweis zur Spracherkennung ist da, solange das Modul an ist, und verschwindet mit ihm."""
    h = client.get("/api/hinweise").json()["weitere"]["mikrofon"]
    assert h["titel"] == "Spracherkennung: wohin deine Stimme geht" and h["version"] == 1
    assert "Chrome an Google, Edge an Microsoft" in h["absaetze"][0]["text"] and "titel" not in h["absaetze"][0]
    assert h["absaetze"][1] == {"text": "Du kannst deine Antwort auch einfach tippen."}
    _config(monkeypatch, tmp_path, "false")
    assert "mikrofon" not in client.get("/api/hinweise").json()["weitere"]
