"""Einstellungs-Register (Feature 010, research R1): Werte prüfen, ändern (alles oder nichts), Sichtbarkeit, Standards."""
import pytest

from genut import config, einstellungen, funktionen, sprache, vorgang
from genut.einstellungen import EinstellungFehler, Konflikt

VORLAGE = """\
# Kopfkommentar
[server]
host = "127.0.0.1"   # nur lokal
port = 8765

[modell]
standard = "claude_code"   # Kommentar bleibt
auswahl = ["claude_code", "gemini"]

[pages]
aktiv = false
"""

# je Register-Eintrag ein gültiger, vom Standard verschiedener Wert
GUELTIG = {
    "modell.standard": "claude_code",   # ohne Erkennung gilt jede eingebaute KI als wählbar
    "modell.auswahl": ["gemini"],
    "aussehen.schema": "ozean",
    "aussehen.modus": "dunkel",
    "aussehen.schrift": "sehr_gross",
    "aussehen.lernseiten": "kontrast",
    "standards.quiz_pro_thema": 8,
    "standards.karten": 4,
    "standards.probeaufgaben_pro_thema": 1,
    "standards.erklaerstil": "ausfuehrlich",
    "standards.max_korrekturrunden": 5,
    "standards.farbschema": "wald",
    "app.rolle": "unterrichten",
    "app.sprache": "en",
    "funktionen.lernplan": False, "funktionen.wiederholung": False, "funktionen.arbeitsblatt": False,
    "funktionen.austausch": False,
    "funktionen.pruefung": False,
    "vorgaenge.geduld": "doppelt",
    "aktualisierung.pruefen": False,
    "server.port": 9123,
    "pages.aktiv": True,
    "pages.repo_pfad": "/tmp/pages",
    "pages.basis_url": "https://beispiel.github.io/x/",
}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    pfad = tmp_path / "config.toml"
    pfad.write_text(VORLAGE, encoding="utf-8")
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    config.laden.cache_clear()
    yield pfad
    config.laden.cache_clear()


@pytest.fixture
def privat(monkeypatch):
    monkeypatch.setattr(vorgang, "ausgabe", lambda: "privat")
    monkeypatch.setattr(sprache, "ENGLISCH_FERTIG", True)   # sonst fehlt „Sprache“ (Feature 017, R4)


def test_register_und_testwerte_decken_sich(privat):
    assert {e.id for e in einstellungen.sichtbar()} == set(GUELTIG) == {e.id for e in einstellungen.EINSTELLUNGEN}


def test_jede_einstellung_aendern_und_lesen(cfg, privat):  # SC-001
    for id, wert in GUELTIG.items():
        einstellungen.aendern({id: wert})
        assert einstellungen.werte()[id] == wert, id
        e = einstellungen.NACH_ID[id]
        assert config.laden()[e.abschnitt][e.schluessel] == wert, id
    assert not einstellungen.ungueltige()


def test_aendern_laesst_andere_zeilen_bytegleich(cfg):
    einstellungen.aendern({"server.port": 9000, "modell.standard": "gemini"})
    erwartet = VORLAGE.replace("port = 8765", "port = 9000").replace('standard = "claude_code"', 'standard = "gemini"')
    assert cfg.read_text(encoding="utf-8") == erwartet


GRENZEN = [
    ("standards.quiz_pro_thema", 0, 10), ("standards.probeaufgaben_pro_thema", 0, 5),
    ("standards.max_korrekturrunden", 0, 5), ("standards.karten", 1, 10), ("server.port", 1024, 65535),
]


@pytest.mark.parametrize("id,unten,oben", GRENZEN)
def test_grenzen_plus_minus_eins(id, unten, oben):
    assert einstellungen.pruefen(id, unten) == unten
    assert einstellungen.pruefen(id, oben) == oben
    for falsch in (unten - 1, oben + 1, "5", 2.5, True, None):
        with pytest.raises(EinstellungFehler):
            einstellungen.pruefen(id, falsch)


def test_fehlertext_nennt_namen_und_bereich():
    with pytest.raises(EinstellungFehler) as e:
        einstellungen.pruefen("standards.quiz_pro_thema", 11)
    assert str(e.value) == "Quizfragen je Thema: erlaubt sind 0 bis 10."


def test_karten_auto_oder_zahl():
    assert einstellungen.pruefen("standards.karten", "auto") == "auto"
    for falsch in ("viele", 0, 11, False):
        with pytest.raises(EinstellungFehler):
            einstellungen.pruefen("standards.karten", falsch)


def test_wahlwerte_und_pruefung_drei_zustaende():
    for wert in (True, False, "auto"):
        assert einstellungen.pruefen("funktionen.pruefung", wert) == wert
    for falsch in ("ja", 1, 0, None):
        with pytest.raises(EinstellungFehler):
            einstellungen.pruefen("funktionen.pruefung", falsch)
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("aussehen.schema", "standard")  # nur Standards für Projekte kennen „standard“
    assert einstellungen.pruefen("standards.farbschema", "standard") == "standard"
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("aussehen.modus", "Dunkel")


def test_auswahl_nicht_leer_nur_bekannte(cfg):
    with pytest.raises(EinstellungFehler, match="Mindestens eine KI muss in der KI-Auswahl bleiben."):
        einstellungen.pruefen("modell.auswahl", [])
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("modell.auswahl", ["claude_code", "unbekannt"])
    assert einstellungen.pruefen("modell.auswahl", ["gemini", "gemini", "claude_code"]) == ["gemini", "claude_code"]


def test_standard_ki_nur_bereit(monkeypatch):
    monkeypatch.setattr(funktionen, "_ki_quelle", lambda name: name == "gemini")
    assert einstellungen.pruefen("modell.standard", "gemini") == "gemini"
    with pytest.raises(EinstellungFehler, match="Claude ist nicht eingerichtet"):
        einstellungen.pruefen("modell.standard", "claude_code")
    with pytest.raises(EinstellungFehler, match="unbekannt"):
        einstellungen.pruefen("modell.standard", "gpt-9")
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("modell.standard", "api:gibt-es-nicht")
    assert einstellungen.ki_wahl() == ["gemini"]


def test_pages_basis_url_und_text(privat):
    assert einstellungen.pruefen("pages.basis_url", "") == ""
    assert einstellungen.pruefen("pages.basis_url", " https://a.b/c ") == "https://a.b/c"
    for falsch in ("http://a.b", "ftp://x", "javascript:alert(1)"):
        with pytest.raises(EinstellungFehler):
            einstellungen.pruefen("pages.basis_url", falsch)
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("pages.repo_pfad", "x" * 501)
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("pages.repo_pfad", "a\nb")


def test_unbekannte_id():
    for id in ("gibt.es.nicht", "server.host", "claude_code.befehl", ""):
        with pytest.raises(EinstellungFehler, match="Diese Einstellung gibt es nicht"):
            einstellungen.pruefen(id, "x")


def test_modul_geloescht_nicht_sichtbar(monkeypatch):
    monkeypatch.setattr(funktionen, "vorhanden", lambda: ["austausch", "pruefung"])
    ids = {e.id for e in einstellungen.sichtbar()}
    assert "funktionen.lernplan" not in ids and "funktionen.austausch" in ids
    with pytest.raises(EinstellungFehler, match="gibt es nicht"):
        einstellungen.pruefen("funktionen.lernplan", False)
    assert "funktionen.lernplan" not in einstellungen.werte()


def test_pages_nur_bei_privat(monkeypatch):
    for ausgabe, da in (("privat", True), ("genut", False), ("schule", False)):
        monkeypatch.setattr(vorgang, "ausgabe", lambda a=ausgabe: a)
        assert ("pages.aktiv" in {e.id for e in einstellungen.sichtbar()}) is da, ausgabe
    with pytest.raises(EinstellungFehler, match="gibt es nicht"):
        einstellungen.pruefen("pages.aktiv", True)


def test_patch_alles_oder_nichts_bei_ungueltigem_zweiten_wert(cfg):  # SC-002
    vorher = cfg.read_bytes()
    with pytest.raises(EinstellungFehler):
        einstellungen.aendern({"server.port": 9000, "standards.quiz_pro_thema": 99})
    assert cfg.read_bytes() == vorher


def test_patch_alles_oder_nichts_bei_schreibfehler(cfg):
    # `server.port` lässt sich nicht ändern, wenn die Datei die Schreibweise `server = { … }` nutzt
    cfg.write_text('server = { port = 8765 }\n\n[aussehen]\nschrift = "normal"\n', encoding="utf-8")
    config.laden.cache_clear()
    vorher = cfg.read_bytes()
    with pytest.raises(Konflikt):
        einstellungen.aendern({"aussehen.schrift": "gross", "server.port": 9000})
    assert cfg.read_bytes() == vorher
    assert config.laden()["aussehen"]["schrift"] == "normal"


def test_patch_bei_kaputter_datei_konflikt(cfg):
    config.laden()
    cfg.write_text("[server\nport = 1\n", encoding="utf-8")
    kaputt = cfg.read_bytes()
    with pytest.raises(Konflikt, match="ist fehlerhaft"):
        einstellungen.aendern({"server.port": 9000})
    assert cfg.read_bytes() == kaputt


def test_patch_anzahl_grenzen():
    with pytest.raises(EinstellungFehler):
        einstellungen.aendern({})
    with pytest.raises(EinstellungFehler):
        einstellungen.aendern({f"x{i}": 1 for i in range(21)})


def test_ungueltiger_dateiwert_gilt_als_standard(cfg):
    cfg.write_text('[standards]\nquiz_pro_thema = 99\nerklaerstil = "knapp"\n[aussehen]\nschema = "gibt-es-nicht"\n',
                   encoding="utf-8")
    assert einstellungen.werte()["standards.quiz_pro_thema"] == 5
    assert einstellungen.werte()["aussehen.schema"] == "terrakotta"
    assert einstellungen.ungueltige() == {"standards.quiz_pro_thema", "aussehen.schema"}
    eintraege = {r["id"]: r for r in einstellungen.register_json()}
    assert eintraege["standards.quiz_pro_thema"]["ungueltig"] is True
    assert eintraege["standards.erklaerstil"]["ungueltig"] is False


def test_standards_mit_kaputtem_wert(cfg):
    cfg.write_text('[standards]\nquiz_pro_thema = 99\nkarten = 6\nerklaerstil = "ausfuehrlich"\nfarbschema = "x"\n',
                   encoding="utf-8")
    s = einstellungen.standards()
    assert s.quiz_pro_thema == 5          # ungültig → Code-Standard
    assert s.karten == 6 and s.erklaerstil == "ausfuehrlich"
    assert s.farbschema == "standard"
    assert einstellungen.standards().max_korrekturrunden == 3


def test_stand_enthaelt_nichts_geheimes(cfg):
    cfg.write_text(VORLAGE + '\n[api.x]\nname = "X"\nbase_url = "https://u:p@host/v1"\nmodell = "m"\nvorlage = "eigen"\n',
                   encoding="utf-8")
    s = einstellungen.stand(8765)
    text = str(s)
    assert "127.0.0.1\"" not in text and "u:p@" not in text and "host" not in s["werte"]
    assert s["server_port_aktiv"] == 8765
    assert s["lesefehler"] is None
    assert {x["kennung"] for x in s["schemata"]} == set(__import__("genut.farbschemata").farbschemata.KENNUNGEN)
    assert s["info"]["ausgabe"] == vorgang.ausgabe()


def test_ordner_oeffnen_ohne_shell(monkeypatch, projekte):
    aufrufe = []
    monkeypatch.setattr(einstellungen, "_starte", aufrufe.append)
    monkeypatch.setattr(einstellungen, "ordner_oeffnen_moeglich", lambda: True)
    monkeypatch.setattr("sys.platform", "linux")
    einstellungen.ordner_oeffnen()
    assert aufrufe == [["xdg-open", str(projekte)]]
    monkeypatch.setattr(einstellungen, "ordner_oeffnen_moeglich", lambda: False)
    with pytest.raises(EinstellungFehler, match="geht hier nicht"):
        einstellungen.ordner_oeffnen()


def test_ordner_oeffnen_nicht_in_schule(monkeypatch):
    monkeypatch.setattr(vorgang, "ausgabe", lambda: "schule")
    assert einstellungen.ordner_oeffnen_moeglich() is False


# ---------------------------------------------------------------- Server (T009)

KOPF = {"X-Genut": "1"}


@pytest.fixture
def client(cfg, projekte):
    from fastapi.testclient import TestClient
    from genut.server import app
    return TestClient(app, base_url="http://127.0.0.1:80", headers={"Host": "127.0.0.1:80", "X-Genut": "1"})


def test_get_enthaelt_nichts_geheimes(client, cfg):
    cfg.write_text(VORLAGE + '\n[api.x]\nname = "X"\nurl = "https://u:p@host/v1"\nmodell = "m"\nvorlage = "eigen"\n',
                   encoding="utf-8")
    r = client.get("/api/einstellungen")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"werte", "register", "ki_wahl", "schemata", "daten", "info", "lesefehler", "server_port_aktiv"}
    assert "u:p@" not in r.text and '"host"' not in r.text and "server.host" not in d["werte"]
    assert d["werte"]["server.port"] == 8765 and d["server_port_aktiv"] == 80
    assert d["lesefehler"] is None and d["daten"]["anzahl"] == 0


def test_patch_braucht_schutz(client, cfg):
    vorher = cfg.read_bytes()
    assert client.patch("/api/einstellungen", json={"server.port": 9000}, headers={"X-Genut": "0"}).status_code == 403
    assert client.patch("/api/einstellungen", json={"server.port": 9000}, headers={"Host": "evil.example"}).status_code == 403
    assert cfg.read_bytes() == vorher


def test_patch_aendert_und_meldet_port_neustart(client, cfg):
    r = client.patch("/api/einstellungen", json={"server.port": 9000, "aussehen.schema": "wald"}, headers=KOPF)
    assert r.status_code == 200
    d = r.json()
    assert d["werte"]["server.port"] == 9000 and d["werte"]["aussehen.schema"] == "wald"
    assert d["server_port_aktiv"] == 80  # läuft noch auf dem alten Port → die Oberfläche zeigt „wirkt nach Neustart“
    assert {x["id"]: x["neustart"] for x in d["register"]}["server.port"] is True
    assert "port = 9000" in cfg.read_text(encoding="utf-8")


@pytest.mark.parametrize("patch,status,text", [
    ({"gibt.es.nicht": 1}, 400, "Diese Einstellung gibt es nicht: gibt.es.nicht"),
    ({"standards.quiz_pro_thema": 11}, 400, "Quizfragen je Thema: erlaubt sind 0 bis 10."),
    ({"modell.auswahl": []}, 400, "Mindestens eine KI muss in der KI-Auswahl bleiben."),
    ({}, 400, "1 bis 20"),
])
def test_patch_fehlertabelle(client, cfg, patch, status, text):
    vorher = cfg.read_bytes()
    r = client.patch("/api/einstellungen", json=patch, headers=KOPF)
    assert r.status_code == status and text in r.json()["detail"]
    assert cfg.read_bytes() == vorher


def test_patch_standard_ki_nicht_bereit(client, cfg, monkeypatch):
    monkeypatch.setattr(funktionen, "_ki_quelle", lambda name: False)
    r = client.patch("/api/einstellungen", json={"modell.standard": "gemini"}, headers=KOPF)
    assert r.status_code == 400 and r.json()["detail"] == "Gemini ist nicht eingerichtet"


def test_kaputte_datei_get_lesefehler_patch_409(client, cfg):
    assert client.get("/api/einstellungen").json()["lesefehler"] is None
    cfg.write_text("[server\nport = 1\n", encoding="utf-8")
    d = client.get("/api/einstellungen").json()
    assert d["lesefehler"].startswith("Zeile 1")
    assert d["werte"]["server.port"] == 8765  # zuletzt gültiger Stand
    r = client.patch("/api/einstellungen", json={"server.port": 9000}, headers=KOPF)
    assert r.status_code == 409 and "fehlerhaft" in r.json()["detail"]


def test_put_ki_nutzt_dieselbe_pruefung(client, cfg, monkeypatch):
    monkeypatch.setattr(funktionen, "_ki_quelle", lambda name: name != "gemini")
    assert client.put("/api/ki", json={"standard": "gemini"}).status_code == 400
    assert client.put("/api/ki", json={"standard": "ollama"}).status_code == 200
    assert config.laden()["modell"]["standard"] == "ollama"


def test_ui_index_mit_aussehen(client, cfg):
    html = client.get("/ui/").text
    assert '<html lang="de" data-schema="terrakotta" data-schrift="normal">' in html
    cfg.write_text('[aussehen]\nschema = "wald"\nmodus = "dunkel"\nschrift = "sehr_gross"\n', encoding="utf-8")
    for pfad in ("/ui/", "/ui/index.html", "/ui/?v=6"):
        r = client.get(pfad)
        assert 'data-schema="wald" data-theme="dark" data-schrift="sehr_gross"' in r.text
        assert r.headers["cache-control"] == "no-cache"
    cfg.write_text('[aussehen]\nschema = "\\"><script>"\nmodus = "auto"\nschrift = "riesig"\n', encoding="utf-8")
    html = client.get("/ui/").text
    assert 'data-schema="terrakotta"' in html and "data-theme" not in html.split(">")[1] and 'data-schrift="normal"' in html
    assert "<script>" not in html.split("<head>")[0]


def test_schemata_css_route(client):
    from genut import farbschemata
    r = client.get("/schemata.css")
    assert r.status_code == 200 and r.text == farbschemata.css()
    assert r.headers["content-type"].startswith("text/css")


def test_ordner_oeffnen_route(client, monkeypatch, projekte):
    aufrufe = []
    monkeypatch.setattr(einstellungen, "_starte", aufrufe.append)
    monkeypatch.setattr(einstellungen, "ordner_oeffnen_moeglich", lambda: True)
    monkeypatch.setattr("sys.platform", "linux")
    assert client.post("/api/einstellungen/ordner_oeffnen", headers={"X-Genut": "0"}).status_code == 403
    r = client.post("/api/einstellungen/ordner_oeffnen", headers=KOPF)
    assert r.status_code == 200 and aufrufe == [["xdg-open", str(projekte)]]
    monkeypatch.setattr(einstellungen, "ordner_oeffnen_moeglich", lambda: False)
    r = client.post("/api/einstellungen/ordner_oeffnen", headers=KOPF)
    assert r.status_code == 400 and "geht hier nicht" in r.json()["detail"]


def test_hinweis_routen(client, projekte):
    d = client.get("/api/hinweise").json()
    assert d["start"]["bestaetigt"] is False and d["tour"] is False and "ki:gemini" in d["ki"]
    assert client.post("/api/hinweise/bestaetigen", json={"kennung": "start", "version": 1}, headers={"X-Genut": "0"}).status_code == 403
    assert client.post("/api/hinweise/bestaetigen", json={"kennung": "start", "version": 1}, headers=KOPF).status_code == 200
    assert client.post("/api/hinweise/bestaetigen", json={"kennung": "nix", "version": 1}, headers=KOPF).status_code == 404
    r = client.post("/api/hinweise/bestaetigen", json={"kennung": "ki:gemini", "version": 99}, headers=KOPF)
    assert r.status_code == 409 and "geändert" in r.json()["detail"]
    assert client.get("/api/hinweise").json()["start"]["bestaetigt"] is True
    assert client.post("/api/hinweise/tour", headers={"X-Genut": "0"}).status_code == 403
    assert client.post("/api/hinweise/tour", headers=KOPF).status_code == 200
    assert client.get("/api/hinweise").json()["tour"] is True


# ---------------------------------------------------------------- Standards für neue Projekte (T013, R15)

def test_neues_projekt_ohne_einstellungen_nimmt_standards(client, cfg):
    cfg.write_text(VORLAGE + "\n[standards]\nquiz_pro_thema = 8\nkarten = 4\nerklaerstil = \"ausfuehrlich\"\n", encoding="utf-8")
    config.laden.cache_clear()
    r = client.post("/api/projekte", json={"name": "Standardprojekt"})
    assert r.status_code == 200
    e = r.json()["einstellungen"]
    assert e["quiz_pro_thema"] == 8 and e["karten"] == 4 and e["erklaerstil"] == "ausfuehrlich"
    assert e["probeaufgaben_pro_thema"] == 2   # nicht gesetzt → Code-Standard


def test_neues_projekt_mit_einstellungen_nimmt_diese(client, cfg):
    cfg.write_text(VORLAGE + "\n[standards]\nquiz_pro_thema = 8\n", encoding="utf-8")
    config.laden.cache_clear()
    r = client.post("/api/projekte", json={"name": "Eigene Werte", "einstellungen": {"quiz_pro_thema": 3}})
    assert r.json()["einstellungen"]["quiz_pro_thema"] == 3


def test_aenderung_der_standards_laesst_bestehende_projekte_unberuehrt(client, cfg):
    p = client.post("/api/projekte", json={"name": "Altes Projekt"}).json()
    assert p["einstellungen"]["quiz_pro_thema"] == 5
    assert client.patch("/api/einstellungen", json={"standards.quiz_pro_thema": 9}, headers=KOPF).status_code == 200
    assert client.get(f"/api/projekte/{p['slug']}").json()["einstellungen"]["quiz_pro_thema"] == 5
    assert client.post("/api/projekte", json={"name": "Neues Projekt"}).json()["einstellungen"]["quiz_pro_thema"] == 9


# ---------------------------------------------------------------- Anheften (T044)

def _profil_in_datei(cfg, text):
    cfg.write_text(cfg.read_text(encoding="utf-8") + text, encoding="utf-8")
    config.laden.cache_clear()


def test_auswahl_nimmt_vorhandene_profile(cfg, monkeypatch):
    _profil_in_datei(cfg, '\n[api.eigen-1]\nname = "Eigen"\nvorlage = "eigen"\nurl = "http://x"\nmodell = "m"\n'
                          '\n[cli.codex-1]\nname = "Codex"\nvorlage = "codex"\nmodell = ""\n')
    assert einstellungen.pruefen("modell.auswahl", ["claude_code", "api:eigen-1", "cli:codex-1"]) == \
        ["claude_code", "api:eigen-1", "cli:codex-1"]
    with pytest.raises(EinstellungFehler):
        einstellungen.pruefen("modell.auswahl", ["claude_code", "api:gibt-es-nicht"])
    r = [x for x in einstellungen.register_json() if x["id"] == "modell.auswahl"][0]
    assert r["werte"] == ["claude_code", "gemini", "ollama", "api:eigen-1", "cli:codex-1"]


def test_abheften_der_standard_ki_stellt_standard_um_und_merkt_bekannte(cfg, monkeypatch):
    monkeypatch.setattr(funktionen, "_ki_quelle", lambda name: name == "gemini")
    einstellungen.aendern({"modell.auswahl": ["gemini"]})   # Claude (der Standard) wird abgeheftet
    neu = config.laden()["modell"]
    assert neu["auswahl"] == ["gemini"] and neu["standard"] == "gemini"
    assert neu["bekannt"] == ["claude_code", "gemini", "ollama"]
    assert config.auswahl_ergaenzen() == []   # ein Update hängt Abgeheftetes nicht wieder an
    assert config.laden()["modell"]["auswahl"] == ["gemini"]


# ---------------------------------------------------------------- Farbschema je Projekt (010 T028)

def test_projekt_patch_farbschema_streng(client, projekte):
    from genut.projekt import Projekt
    p = Projekt.anlegen("Schema")
    r = client.patch(f"/api/projekte/{p.slug}", json={"einstellungen": {"farbschema": "wald"}}, headers=KOPF)
    assert r.status_code == 200 and r.json()["einstellungen"]["farbschema"] == "wald"
    r = client.patch(f"/api/projekte/{p.slug}", json={"einstellungen": {"farbschema": "standard"}}, headers=KOPF)
    assert r.status_code == 200 and r.json()["einstellungen"]["farbschema"] == "standard"
    r = client.patch(f"/api/projekte/{p.slug}", json={"einstellungen": {"farbschema": "neon"}}, headers=KOPF)
    assert r.status_code == 400 and r.json()["detail"] == "Unbekanntes Farbschema"
    assert Projekt.laden(p.slug).meta().einstellungen.farbschema == "standard"   # nichts gespeichert


def test_neu_bauen_waehrend_vorgang_409(client, projekt_mit_inhalt, monkeypatch):
    from genut import server
    p = projekt_mit_inhalt
    monkeypatch.setattr(server.JOBS, "laufend", lambda slug: "job-1" if slug == p.slug else None)
    r = client.post(f"/api/projekte/{p.slug}/neu_bauen", headers=KOPF)
    assert r.status_code == 409 and "läuft gerade ein Vorgang" in r.json()["detail"]
