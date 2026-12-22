import os

import pytest

from genut import vorgang
from genut.vorgang import PLAENE, Protokoll, schwaerzen


def test_plaene_und_gewichte():
    t = PLAENE["transkribieren"](3)
    assert [s["text"] for s in t] == [f"Foto {i} von 3 wird gelesen" for i in (1, 2, 3)]
    assert all(s["gewicht"] == 1 and s["lang_nach_s"] == 180 for s in t)
    for art in ("generieren", "ergaenzen"):
        p = PLAENE[art](0)
        assert [(s["text"], s["gewicht"], s["lang_nach_s"]) for s in p] == [
            ("Inhalte erzeugen", 6, 600),
            ("Inhalte prüfen und korrigieren", 3, 300),
            ("Lernseite bauen", 1, 300),
        ]
    assert [(s["text"], s["gewicht"], s["lang_nach_s"]) for s in PLAENE["element_neu"]()] == [
        ("Element neu erzeugen", 5, 300),
        ("Prüfen und korrigieren", 4, 300),
        ("Lernseite bauen", 1, 300),
    ]
    assert [(s["text"], s["gewicht"], s["lang_nach_s"]) for s in PLAENE["pruefen_bauen"]()] == [
        ("Inhalte prüfen", 3, 300),
        ("Lernseite bauen", 1, 300),
    ]


def test_faktor_wirkt(monkeypatch):
    monkeypatch.setenv("GENUT_LANG_FAKTOR", "0.01")
    assert PLAENE["generieren"]()[0]["lang_nach_s"] == pytest.approx(6)
    assert PLAENE["transkribieren"](1)[0]["lang_nach_s"] == pytest.approx(1.8)
    monkeypatch.setenv("GENUT_LANG_FAKTOR", "quatsch")
    assert PLAENE["generieren"]()[0]["lang_nach_s"] == 600


def test_schwaerzen_umgebung_und_env_datei(monkeypatch, tmp_path):
    monkeypatch.setattr(vorgang, "WURZEL", tmp_path)
    (tmp_path / ".env").write_text("MEIN_TOKEN=geheim-aus-datei\nX_SECRET=kurz\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "umgebungswert-123")
    monkeypatch.setenv("GEMINI_KEY_KURZ_KEY", "abc")
    monkeypatch.setenv("ANDERES", "normaler-wert-lang")
    t = schwaerzen("a umgebungswert-123 b geheim-aus-datei c kurz abc normaler-wert-lang")
    assert t == "a *** b *** c kurz abc normaler-wert-lang"


def test_schwaerzen_muster():
    key = "AIza" + "a1B2" * 9
    sk = "sk-" + "x" * 20
    assert schwaerzen(f"k={key}; s={sk}") == "k=***; s=***"
    assert schwaerzen("sk-kurz AIzakurz") == "sk-kurz AIzakurz"


def test_version_und_ausgabe(monkeypatch, tmp_path):
    assert vorgang.genut_version()[0].isdigit()
    monkeypatch.setattr(vorgang, "WURZEL", tmp_path)
    (tmp_path / "versionen").mkdir()
    assert vorgang.ausgabe() == "genut"
    (tmp_path / "versionen" / "privat.toml").write_text("")
    assert vorgang.ausgabe() == "privat"
    (tmp_path / "versionen" / "schule.toml").write_text("")
    assert vorgang.ausgabe() == "schule"


def test_protokollformat(tmp_path):
    pfad = tmp_path / "logs" / "vorgaenge" / "a.txt"
    p = Protokoll(pfad, "genut 0.3.0 (genut) · Vorgang: Generieren\nStart: heute")
    assert not pfad.parent.exists() and p.text() == ""
    p.schritt_start(1, 3, "Inhalte erzeugen", t=0)
    p.detail("Gemini ist ausgelastet", t=95)
    p.log("anreichern: Antwort nach 242.9 s", t=243)
    p.verbrauch(18234, 9120, t=243)
    p.schritt_ende("Inhalte erzeugen", 243, t=243)
    p.pruefung("b-12: fehler – x", t=250)
    p.schritt_ende("Lernseite bauen", 3, ok=False, t=253)
    p.ende("fehler", 302, 20000, 9800, 2, fehler=("zeit", "Original"), trace="Traceback x")
    t = p.text()
    zeilen = t.splitlines()
    assert zeilen[0].startswith("genut 0.3.0") and zeilen[1] == "Start: heute"
    assert zeilen[2] == "-" * 60
    assert "[00:00] Schritt 1/3: Inhalte erzeugen" in zeilen
    assert "[01:35] … Gemini ist ausgelastet" in zeilen
    assert "[04:03] Verbrauch: 18234 Eingabe-Tokens, 9120 Ausgabe-Tokens" in zeilen
    assert "[04:03] ✓ Inhalte erzeugen (4:03)" in zeilen
    assert "[04:10]   b-12: fehler – x" in zeilen
    assert "[04:13] ✗ Lernseite bauen (0:03)" in zeilen
    assert zeilen[-4:] == [
        "-" * 60,
        "Fehler (zeit): Original",
        "Traceback x",
        "Ende: fehler nach 5:02 · Verbrauch gesamt: 20000 Eingabe, 9800 Ausgabe (2 Aufrufe)",
    ]
    # angehängt, nicht überschrieben
    Protokoll(pfad).zeile("mehr", t=1)
    assert p.text().endswith("[00:01] mehr\n")


def test_protokoll_aufraeumen_auf_50(tmp_path):
    ordner = tmp_path / "v"
    ordner.mkdir()
    for i in range(60):
        f = ordner / f"2026{i:04d}.txt"
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    Protokoll(ordner / "neu.txt", "k").zeile("a")
    namen = sorted(p.name for p in ordner.iterdir())
    assert len(namen) == 50 and "neu.txt" in namen
    assert "20260000.txt" not in namen and "20260059.txt" in namen


def test_protokoll_ohne_schluessel(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "super-geheimer-wert")
    p = Protokoll(tmp_path / "p.txt", "Kopf super-geheimer-wert")
    p.log("Aufruf mit super-geheimer-wert und sk-" + "y" * 20)
    p.ende("fehler", 1, fehler=("unbekannt", "boom super-geheimer-wert"))
    assert "super-geheimer-wert" not in p.text()
    assert "sk-yyy" not in (tmp_path / "p.txt").read_text(encoding="utf-8")
    assert "***" in p.text()


def test_geduld_drei_stufen(monkeypatch, tmp_path):
    """[vorgaenge] geduld: normal = 1, doppelt = 2, nie = keine Schwelle (010 R12)."""
    pfad = tmp_path / "config.toml"
    monkeypatch.setenv("GENUT_CONFIG", str(pfad))
    from genut import config
    for geduld, erwartet in (("normal", 600), ("doppelt", 1200), ("nie", None)):
        pfad.write_text(f'[vorgaenge]\ngeduld = "{geduld}"\n', encoding="utf-8")
        config.laden.cache_clear()
        assert PLAENE["generieren"]()[0]["lang_nach_s"] == erwartet
        assert all(s["lang_nach_s"] == (None if erwartet is None else s["lang_nach_s"])
                   for s in PLAENE["transkribieren"](2))
    config.laden.cache_clear()
