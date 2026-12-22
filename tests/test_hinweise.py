"""Hinweise (Feature 010, research R7/R8): Zustand, Versionen, Reihenfolge, Texte."""
import json
import re

import pytest

from genut import config, hinweise
from genut.hinweise import HinweisFehlt

pytestmark = pytest.mark.ohne_hinweise


@pytest.fixture
def cfg(tmp_path, monkeypatch, projekte):
    pfad = tmp_path / "config.toml"
    pfad.write_text('[api.mein-openai]\nname = "Mein OpenAI"\nvorlage = "openai"\nurl = "https://api.openai.com/v1"\n'
                    'modell = "gpt-x"\n', encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


def test_frisch_ist_nichts_bestaetigt(projekte):
    assert not hinweise.bestaetigt("start") and not hinweise.bestaetigt("ki:gemini")
    s = hinweise.stand()
    assert s["start"]["bestaetigt"] is False and s["tour"] is False
    assert all(not h["bestaetigt"] for h in s["ki"].values())
    assert [a["titel"] for a in s["start"]["absaetze"]] == [
        "Deine Daten", "Die KI kann Fehler machen", "Fotos von Unterlagen und Teilen", "Hobbyprojekt ohne Haftung"]


def test_bestaetigen_und_neue_version_macht_wieder_offen(projekte, monkeypatch):
    hinweise.bestaetigen("start", 1)
    assert hinweise.bestaetigt("start")
    assert json.loads((projekte / "zustand.json").read_text(encoding="utf-8"))["hinweise"] == {"start": 1}
    neu = hinweise.Hinweis("start", 2, "2027-03", hinweise.START.titel, hinweise.START.absaetze)
    monkeypatch.setattr(hinweise, "START", neu)
    assert not hinweise.bestaetigt("start")
    with pytest.raises(ValueError, match="geändert"):
        hinweise.bestaetigen("start", 1)  # veraltet
    hinweise.bestaetigen("start", 2)
    assert hinweise.bestaetigt("start")


def test_unbekannte_kennung(projekte):
    with pytest.raises(KeyError):
        hinweise.bestaetigen("ki:gibt-es-nicht", 1)
    assert hinweise.bestaetigt("ki:gibt-es-nicht") is False


def test_pruefen_reihenfolge_start_dann_ki(projekte):
    with pytest.raises(HinweisFehlt) as e:
        hinweise.pruefen("gemini")
    assert e.value.kennung == "start"
    hinweise.bestaetigen("start", 1)
    with pytest.raises(HinweisFehlt) as e:
        hinweise.pruefen("gemini")
    assert e.value.kennung == "ki:gemini"
    hinweise.bestaetigen("ki:gemini", 1)
    hinweise.pruefen("gemini")  # nichts mehr offen
    with pytest.raises(HinweisFehlt):
        hinweise.pruefen("ollama")  # eine andere KI hat ihren eigenen Hinweis


def test_pruefen_ohne_hinweis_fuer_unbekannte_ki(projekte):
    hinweise.bestaetigen("start", 1)
    hinweise.pruefen("irgendwas")
    hinweise.pruefen(None)


def test_api_profil_ueber_die_vorlage(cfg):
    assert hinweise.ki_schluessel("api:mein-openai") == "ki:api:openai"
    assert hinweise.stand()["zuordnung"]["api:mein-openai"] == "ki:api:openai"
    hinweise.bestaetigen("start", 1)
    with pytest.raises(HinweisFehlt) as e:
        hinweise.pruefen("api:mein-openai")
    assert e.value.kennung == "ki:api:openai"


def test_unbekanntes_profil_ist_eigener_anbieter(cfg):
    assert hinweise.ki_schluessel("api:gibt-es-nicht") == "ki:api:eigen"


def test_alle_eingebauten_kis_haben_einen_hinweis(projekte):
    for ki in ("claude_code", "gemini", "ollama"):
        assert hinweise.ki_schluessel(ki) == f"ki:{ki}"
    from genut.modelle.anbieter_vorlagen import VORLAGEN
    for kennung in VORLAGEN:
        assert f"ki:api:{kennung}" in hinweise.KI, kennung


def test_kaputte_datei_wird_gesichert(projekte):
    projekte.mkdir(parents=True)
    (projekte / "zustand.json").write_text("{kaputt", encoding="utf-8")
    assert not hinweise.bestaetigt("start")
    assert (projekte / "zustand.json.kaputt").read_text(encoding="utf-8") == "{kaputt"
    hinweise.bestaetigen("start", 1)
    assert hinweise.bestaetigt("start")


def test_falsche_form_der_datei(projekte):
    projekte.mkdir(parents=True)
    (projekte / "zustand.json").write_text('{"hinweise": [1], "tour": true}', encoding="utf-8")
    assert hinweise.tour_erledigt() is False  # Form falsch → leer
    assert (projekte / "zustand.json.kaputt").exists()


def test_tour_gesehen_bleibt_bei_neuer_version(projekte):
    assert hinweise.tour_erledigt() is False
    hinweise.tour_gesehen()
    assert hinweise.tour_erledigt() is True
    hinweise.bestaetigen("start", 1)
    assert hinweise.tour_erledigt() is True


def test_texte_laenge_links_und_inhalt():
    for h in hinweise.alle().values():
        gesamt = sum(len(x) + len(t or "") for t, x in h.absaetze)
        assert gesamt <= (1300 if h.kennung == "start" else 1200), (h.kennung, gesamt)   # start: 013 Protokoll-Satz
        assert h.geprueft == "2026-12" and h.version >= 1
    for kennung, h in hinweise.KI.items():
        assert h.kurz and len(h.kurz) <= 300
        lokal = kennung in ("ki:ollama", "ki:api:lmstudio", "ki:api:eigen")
        if lokal:
            assert h.link is None
        else:
            assert h.link and re.fullmatch(r"https://\S+", h.link[1]), kennung
    popup = " ".join(x for _, x in hinweise.START.absaetze)
    assert "Mindestalter" in popup and "Stand Dezember 2026" in popup and "kein Rechtsrat" in popup
    # 011 R13: der Datenschutz-Abschnitt sagt, wie man genut samt Daten wieder entfernt
    assert "Einstellungen → Daten, Module und Info → genut deinstallieren" in popup
    assert hinweise.START.version == 1      # 010 war nie veröffentlicht: die Textversion bleibt


def test_altersangaben_neutral_genannt():
    assert "mindestens 18" in " ".join(x for _, x in hinweise.KI["ki:claude_code"].absaetze)
    assert "mindestens 18" in " ".join(x for _, x in hinweise.KI["ki:gemini"].absaetze)
    assert "EU" in " ".join(x for _, x in hinweise.KI["ki:gemini"].absaetze)
    mistral = " ".join(x for _, x in hinweise.KI["ki:api:mistral"].absaetze)
    assert "Geschäftskunden" in mistral and "Vibe" in mistral and "kostenlos" not in mistral


# ---------------------------------------------------------------- Sperre im Server (T010, SC-007)

from types import SimpleNamespace  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from genut import server  # noqa: E402
from genut.projekt import Projekt  # noqa: E402

KOPF = {"X-Genut": "1"}


@pytest.fixture
def client(cfg):
    return TestClient(server.app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80"})


@pytest.fixture
def jobs_stub(monkeypatch):
    """Ersetzt den Start eines Vorgangs: zählt nur, ob ein Job angelegt würde (keine KI, kein Thread)."""
    gestartet = []

    def starten(slug, art, fn):
        gestartet.append((slug, art))
        return SimpleNamespace(id="job-1")

    monkeypatch.setattr(server.JOBS, "starten", starten)
    return gestartet


ARTEN = [{"art": "transkribieren"}, {"art": "generieren"}, {"art": "pruefen_bauen"},
         {"art": "ergaenzen", "hinweis": "mehr"}, {"art": "block_neu", "id": "b-1"}]


@pytest.mark.parametrize("auftrag", ARTEN, ids=[a["art"] for a in ARTEN])
def test_jede_vorgangsart_wird_gesperrt(client, projekte, jobs_stub, auftrag):
    p = Projekt.anlegen("Chemie", modell="gemini")
    url = f"/api/projekte/{p.slug}/jobs"
    jobs_vorher = dict(server.JOBS.jobs)
    r = client.post(url, json=auftrag, headers=KOPF)
    assert r.status_code == 409
    assert r.json() == {"detail": "Bitte lies zuerst den Hinweis.", "hinweis": "start"}
    hinweise.bestaetigen("start", 1)
    r = client.post(url, json=auftrag, headers=KOPF)
    assert r.status_code == 409 and r.json()["hinweis"] == "ki:gemini"
    assert jobs_stub == [] and server.JOBS.jobs == jobs_vorher  # SC-007: kein Job nach 409
    hinweise.bestaetigen("ki:gemini", 1)
    r = client.post(url, json=auftrag, headers=KOPF)
    assert r.status_code == 200 and r.json() == {"job_id": "job-1"}
    assert jobs_stub == [(p.slug, auftrag["art"])]


def test_hinweis_kommt_vor_fehlendem_profil(client, projekte, jobs_stub):
    p = Projekt.anlegen("Chemie", modell="api:gibt-es-nicht")
    r = client.post(f"/api/projekte/{p.slug}/jobs", json={"art": "generieren"}, headers=KOPF)
    assert r.status_code == 409 and r.json()["hinweis"] == "start"  # nicht erst „Profil fehlt“


def test_pruefung_start_gesperrt(client, cfg, projekte):
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n[funktionen]\npruefung = true\n", encoding="utf-8")
    p = Projekt.anlegen("Chemie", modell="gemini")
    r = client.post(f"/api/projekte/{p.slug}/pruefungen", json={"themen": ["t-1"]}, headers=KOPF)
    assert r.status_code == 409 and r.json()["hinweis"] == "start"
    hinweise.bestaetigen("start", 1)
    r = client.post(f"/api/projekte/{p.slug}/pruefungen", json={"themen": ["t-1"]}, headers=KOPF)
    assert r.status_code == 409 and r.json()["hinweis"] == "ki:gemini"


def test_vorgaenge_ohne_ki_und_modelltest_ohne_hinweis(client, projekte, monkeypatch):
    p = Projekt.anlegen("Chemie", modell="gemini")
    r = client.post(f"/api/projekte/{p.slug}/neu_bauen", headers=KOPF)
    assert "hinweis" not in r.json()
    monkeypatch.setattr(server, "waehlen", lambda name: SimpleNamespace(text=lambda *a, **k: "OK"))
    r = client.post("/api/modelle/gemini/test", headers=KOPF)
    assert r.status_code == 200 and r.json()["ok"] is True


# ---------------------------------------------------------------- Abo-Programme (T042)

@pytest.fixture
def cfg_cli(cfg):
    cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[cli.codex-1]\nname = "Mein Codex"\nvorlage = "codex"\nmodell = ""\n',
                   encoding="utf-8")
    config.laden.cache_clear()
    return cfg


@pytest.mark.parametrize("vorlage", ["codex", "grok", "vibe"])
def test_cli_hinweis_je_vorlage(vorlage):
    from genut.modelle import cli_vorlagen
    h = hinweise.KI[f"ki:cli:{vorlage}"]
    v = cli_vorlagen.VORLAGEN[vorlage]
    assert h.link and h.link[1].startswith("https://")
    gesamt = " ".join(t for _, t in h.absaetze)
    assert len(gesamt) <= 1200
    # eine Quelle: Alter, Training und Sicherheitssatz stammen unverändert aus der Vorlage
    assert v.alter[0] in gesamt and v.training[0] in gesamt and v.hinweise["sicherheit"] in gesamt
    assert h.kurz and v.alter[0] in h.kurz


def test_cli_vibe_enthaelt_den_agb_hinweis():
    from genut.modelle import cli_vorlagen
    gesamt = " ".join(t for _, t in hinweise.KI["ki:cli:vibe"].absaetze)
    assert cli_vorlagen.VORLAGEN["vibe"].agb[2] in gesamt and "Bedingungen unklar" in gesamt
    assert "Bedingungen unklar" not in " ".join(t for _, t in hinweise.KI["ki:cli:codex"].absaetze)


def test_cli_profil_verlangt_den_hinweis_seiner_vorlage(cfg_cli):
    assert hinweise.ki_schluessel("cli:codex-1") == "ki:cli:codex"
    assert hinweise.stand()["zuordnung"]["cli:codex-1"] == "ki:cli:codex"
    hinweise.bestaetigen("start", 1)
    with pytest.raises(HinweisFehlt) as e:
        hinweise.pruefen("cli:codex-1")
    assert e.value.kennung == "ki:cli:codex"
    hinweise.bestaetigen("ki:cli:codex", hinweise.KI["ki:cli:codex"].version)
    hinweise.pruefen("cli:codex-1")


def test_cli_profil_fehlt_gibt_keinen_hinweis(cfg):
    assert hinweise.ki_schluessel("cli:gibt-es-nicht") is None
    hinweise.bestaetigen("start", 1)
    hinweise.pruefen("cli:gibt-es-nicht")   # der Job-Start scheitert ohnehin mit „Profil fehlt“


# ---------------------------------------------------------------- Hinweise von Modulen (Feature 013, research R16)

@pytest.fixture
def leer_eingetragen(monkeypatch):
    monkeypatch.setattr(hinweise, "_WEITERE", {})


def _probe(version=1, titel="Probe"):
    return hinweise.Hinweis("probe", version, "2026-12", titel, ((None, "Text."),))


def test_eintragen_und_bestaetigen(projekte, leer_eingetragen):
    assert hinweise.stand()["weitere"] == {}
    hinweise.eintragen(_probe())
    assert hinweise.stand()["weitere"] == {"probe": {
        "kennung": "probe", "version": 1, "geprueft": "2026-12", "titel": "Probe", "absaetze": [{"text": "Text."}],
        "bestaetigt": False}}
    with pytest.raises(ValueError, match="geändert"):
        hinweise.bestaetigen("probe", 2)
    hinweise.bestaetigen("probe", 1)
    assert hinweise.bestaetigt("probe") and hinweise.stand()["weitere"]["probe"]["bestaetigt"] is True


def test_eintragen_doppelt(leer_eingetragen):
    hinweise.eintragen(_probe())
    hinweise.eintragen(_probe())   # derselbe Hinweis noch einmal (Modul an einer zweiten App eingehängt)
    with pytest.raises(ValueError, match="probe"):
        hinweise.eintragen(_probe(titel="Anderer Text"))
    for kennung in ("start", "ki:gemini"):
        with pytest.raises(ValueError, match=kennung):
            hinweise.eintragen(hinweise.Hinweis(kennung, 1, "2026-12", "x", ()))


def test_hinweis_nur_mit_eingeschaltetem_modul(projekte, leer_eingetragen, monkeypatch):
    from genut import funktionen

    hinweise.eintragen(_probe(), modul="probemodul")
    monkeypatch.setattr(funktionen, "aktive", lambda cfg: ["probemodul"])
    assert "probe" in hinweise.stand()["weitere"]
    monkeypatch.setattr(funktionen, "aktive", lambda cfg: [])
    assert hinweise.stand()["weitere"] == {}
    with pytest.raises(KeyError):
        hinweise.bestaetigen("probe", 1)


def test_weitere_ueber_die_routen(client, leer_eingetragen):
    hinweise.eintragen(_probe())
    assert client.get("/api/hinweise").json()["weitere"]["probe"]["titel"] == "Probe"
    b = "/api/hinweise/bestaetigen"
    assert client.post(b, json={"kennung": "probe", "version": 1}).status_code == 403   # Schutz
    assert client.post(b, json={"kennung": "probe", "version": 7}, headers=KOPF).status_code == 409
    assert client.post(b, json={"kennung": "gibtsnicht", "version": 1}, headers=KOPF).status_code == 404
    assert client.post(b, json={"kennung": "probe", "version": 1}, headers=KOPF).json() == {"ok": True}
    assert client.get("/api/hinweise").json()["weitere"]["probe"]["bestaetigt"] is True


def test_start_hinweis_nennt_die_protokolle_ohne_neue_version():
    daten = dict(hinweise.START.absaetze)["Deine Daten"]
    assert ("Protokolle der KI-Aufrufe (für die Fehlersuche) bleiben 30 Tage im Projektordner und werden dann "
            "automatisch gelöscht.") in daten
    assert hinweise.START.version == 1


def test_jede_ki_nennt_alter_und_kosten():
    """Die Website liest Alter und Kosten von hier (015 contracts/website.md), damit sie nirgends doppelt stehen."""
    from genut.modelle import cli_vorlagen
    for k, h in hinweise.KI.items():
        assert h.alter and h.kosten, k
        text, quelle = h.alter
        assert text.endswith("."), k
        assert quelle is None or quelle.startswith("https://"), k
    for v in cli_vorlagen.VORLAGEN.values():
        assert hinweise.KI[f"ki:cli:{v.kennung}"].alter == v.alter
