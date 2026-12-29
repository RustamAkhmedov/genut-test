"""Farbschemata (Feature 010, research R4/R4a): Vollständigkeit, Kontrast, Unterscheidbarkeit, Größe."""
import itertools
import re
from pathlib import Path

import pytest

from genut import farbschemata as fs

MODI = ("hell", "dunkel")

# Terrakotta und „Nach Fach“ sind die bisherigen Werte der Lernseite (vor 010) und bleiben unverändert
TERRAKOTTA_ALT = {
    "hell": {
        "bg": "#f5efe4", "surface": "#fffcf6", "surface-2": "#efe6d6", "border": "#e0d4bf",
        "ink": "#2b231d", "text": "#3a3029", "muted": "#7d6f61",
        "accent": "#a8482a", "accent-soft": "#f6e3d9", "on-accent": "#fffaf4",
        "ok": "#3d7a4b", "ok-soft": "#e3efe2", "warn": "#a8740f", "warn-soft": "#f7ecd2",
        "err": "#b0393a", "err-soft": "#f8e1df",
        "plot-1": "#a8482a", "plot-2": "#2f6f8f", "plot-3": "#6b8a2e", "plot-4": "#8a4f9e",
        "plot-grid": "#e9dfcd", "plot-axis": "#8f8070",
    },
    "dunkel": {
        "bg": "#1b1714", "surface": "#241f1b", "surface-2": "#2e2823", "border": "#3d352e",
        "ink": "#f1e8dc", "text": "#e3d8ca", "muted": "#a99a89",
        "accent": "#e38b66", "accent-soft": "#3b2820", "on-accent": "#1b1714",
        "ok": "#7cc28c", "ok-soft": "#1f3324", "warn": "#e5b24f", "warn-soft": "#3a2e15",
        "err": "#ee8787", "err-soft": "#3d1f1f",
        "plot-1": "#e38b66", "plot-2": "#7fb8d6", "plot-3": "#a9c76a", "plot-4": "#c79be0",
        "plot-grid": "#332c26", "plot-axis": "#8c7d6d",
    },
}
PROFILE_ALT = {
    "programmieren": {"hell": ("#2f5f8f", "#e2ebf4"), "dunkel": ("#84b6e0", "#1d2a37")},
    "datenbanken": {"hell": ("#1d6d68", "#dcedeb"), "dunkel": ("#6fc4bb", "#18302d")},
    "netzwerk": {"hell": ("#6a4a9c", "#ece5f5"), "dunkel": ("#b89ce8", "#2a2238")},
    "sprachen": {"hell": ("#4c7a2c", "#e5eedb"), "dunkel": ("#a6c97c", "#222c1a")},
    "wissen": {"hell": ("#8a5a10", "#f3e7d0"), "dunkel": ("#e2b466", "#34291a")},
}

# (Vordergrund, Hintergrund, Mindestverhältnis) aus research R4a
PAARE = (
    [(v, g, 7.0) for v in ("text", "ink") for g in ("bg", "surface", "surface-2")]
    + [("muted", g, 4.5) for g in ("bg", "surface", "surface-2")]
    + [("accent", "bg", 4.5), ("accent", "surface", 4.5), ("on-accent", "accent", 4.5)]
    + [(s, g, 4.5) for s in ("ok", "warn", "err") for g in (s + "-soft", "surface")]
    + [(v, "surface", 3.0) for v in ("rand-feld", "plot-1", "plot-2", "plot-3", "plot-4", "plot-axis")]
    + [("border", "surface", 1.3)]
)


def test_alle_schemata_vollstaendig_und_hex():
    assert fs.KENNUNGEN == ("terrakotta", "ozean", "wald", "lavendel", "graphit", "kontrast", "fach")
    for kennung, modus in itertools.product(fs.KENNUNGEN, MODI):
        w = fs.werte(kennung, modus)
        assert set(w) == set(fs.VARIABLEN), (kennung, modus)
        assert all(re.fullmatch(r"#[0-9a-f]{6}", f) for f in w.values()), (kennung, modus)
        assert fs.name(kennung)


@pytest.mark.parametrize("kennung", fs.NEUE)
@pytest.mark.parametrize("modus", MODI)
def test_kontrast_der_neuen_schemata(kennung, modus):
    w = fs.werte(kennung, modus)
    fehler = [
        f"{kennung}/{modus}: {a} ({w[a]}) auf {b} ({w[b]}) = {fs.kontrast(w[a], w[b]):.2f} < {minimum}"
        for a, b, minimum in PAARE if fs.kontrast(w[a], w[b]) < minimum
    ]
    assert not fehler, "\n".join(fehler)


@pytest.mark.parametrize("kennung", fs.NEUE)
@pytest.mark.parametrize("modus", MODI)
def test_farben_unterscheidbar(kennung, modus):
    w = fs.werte(kennung, modus)
    for gruppe in (("plot-1", "plot-2", "plot-3", "plot-4"), ("ok", "warn", "err")):
        for a, b in itertools.combinations(gruppe, 2):
            abstand = fs.farbabstand(w[a], w[b])
            assert abstand >= 20, f"{kennung}/{modus}: {a} ({w[a]}) und {b} ({w[b]}) nur ΔE {abstand:.1f}"


def test_css_hoechstens_12_kb():
    assert len(fs.css().encode()) <= 12 * 1024


def test_terrakotta_und_fach_gleich_den_bisherigen_werten():
    for kennung in ("terrakotta", "fach"):
        for modus in MODI:
            w = fs.werte(kennung, modus)
            assert {k: w[k] for k in TERRAKOTTA_ALT[modus]} == TERRAKOTTA_ALT[modus], (kennung, modus)
            assert w["rand-feld"] == w["border"]  # Terrakotta sieht aus wie vorher
    assert {k: v for k, v in fs.PROFILE.items() if k != "wirtschaft"} == PROFILE_ALT   # die bisherigen Profile bleiben


def test_css_enthaelt_alle_schemata_und_profile():
    css = fs.css()
    assert css.startswith(":root{--bg:#f5efe4;")
    for kennung in fs.KENNUNGEN:
        if kennung not in ("terrakotta", "fach"):
            assert f':root[data-schema="{kennung}"]{{' in css
            assert f':root[data-schema="{kennung}"][data-theme="dark"]{{' in css
            assert f'{{:root[data-schema="{kennung}"]:not([data-theme="light"]){{' in css.replace("@media (prefers-color-scheme:dark)", "")
    for profil in fs.PROFILE:
        assert f'[data-schema="fach"][data-profil="{profil}"]' in css
        assert f'[data-schema="fach"][data-theme="dark"][data-profil="{profil}"]' in css
    # nur feste Zeichen: nichts, was eine Auswahl oder ein Attribut aufbrechen könnte
    assert "<" not in css and ">" not in css


def test_aufloesen():
    assert fs.aufloesen("standard", "wald") == "wald"
    assert fs.aufloesen("ozean", "wald") == "ozean"
    assert fs.aufloesen("unbekannt", "wald") == "wald"
    assert fs.aufloesen("standard", "unbekannt") == "fach"
    assert fs.aufloesen(None, None) == "fach"


def test_kontrast_rechnung():
    assert fs.kontrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert fs.kontrast("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert fs.kontrast("#fff", "#000") == pytest.approx(21.0)


def test_liste_und_vorschau():
    liste = fs.liste()
    assert [e["kennung"] for e in liste] == list(fs.KENNUNGEN)
    for eintrag in liste:
        assert set(eintrag["vorschau"]) == {"hell", "dunkel"}
        assert all(len(farben) == 3 for farben in eintrag["vorschau"].values())


@pytest.mark.parametrize("profil", ["wirtschaft"])   # die älteren Profile sind eingefroren (SC-003)
@pytest.mark.parametrize("modus", MODI)
def test_kontrast_der_profil_akzente(profil, modus):
    """Akzent und Akzentfläche des Profils „Wirtschaft“ (Feature 014) sind auf allen Flächen von „Nach Fach“ lesbar."""
    w = fs.werte("fach", modus)
    akzent, flaeche = fs.PROFILE[profil][modus]
    fehler = [f"{profil}/{modus}: Akzent {akzent} auf {g} = {fs.kontrast(akzent, w[g]):.2f} < 4.5"
              for g in ("bg", "surface", "surface-2") if fs.kontrast(akzent, w[g]) < 4.5]
    if fs.kontrast(akzent, flaeche) < 4.5:
        fehler.append(f"{profil}/{modus}: Akzent {akzent} auf Akzentfläche {flaeche} = {fs.kontrast(akzent, flaeche):.2f} < 4.5")
    assert not fehler, "\n".join(fehler)


@pytest.mark.parametrize("modus", MODI)
@pytest.mark.parametrize("kennung", fs.KENNUNGEN)
def test_textmarker_bleibt_lesbar(kennung, modus):
    """Titel des aktuellen Schritts: Tinte auf 28 % Akzent über dem Seitengrund (`--marker` in ui/app.css, 018 FR-015)."""
    css = (Path(__file__).parent.parent / "ui" / "app.css").read_text(encoding="utf-8")
    anteil = int(re.search(r"--marker:color-mix\(in srgb,var\(--accent\) (\d+)%,transparent\)", css).group(1)) / 100
    w = fs.werte(kennung, modus)
    def mischen(a, b):
        z = [[int(f.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)] for f in (a, b)]
        return "#" + "".join(f"{round(x * anteil + y * (1 - anteil)):02x}" for x, y in zip(*z))
    akzente = {w["accent"], *((p[modus][0] for p in fs.PROFILE.values()) if kennung == "fach" else ())}
    for akzent in akzente:
        assert fs.kontrast(w["ink"], mischen(akzent, w["bg"])) >= 7, (akzent, w["bg"])
