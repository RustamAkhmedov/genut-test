"""Farbschemata für App und Lernseite (Feature 010, research R4).

Alle Schemata sind Daten; `css()` erzeugt daraus das CSS, das die App (Route `/schemata.css`) **und** jede Lernseite
(eingebettet) nutzt. So können beide nicht auseinanderlaufen, und der Kontrasttest prüft genau das, was ausgeliefert wird.

Farbwerte der Schemata Ozean, Wald, Lavendel und Graphit: Radix Colors 3.0.0 (`@radix-ui/colors`, MIT-Lizenz,
Copyright (c) WorkOS, https://github.com/radix-ui/colors). Die Stufen stehen in der Datei `*.css` des Pakets
(hell `<name>.css`, dunkel `<name>-dark.css`); Zuordnung: Grund = Grauskala (hell bg 2 / surface 1 / surface-2 3,
dunkel bg 1 / surface 2 / surface-2 3), border 6, muted 11, text/ink 12, Akzent 11 mit accent-soft 3, Status
`grass`/`amber`/`red` Stufe 11 bzw. 3, Plots Akzent + drei Kontrastfarben (Stufe 11), plot-grid 4, plot-axis und
rand-feld 9. Abweichung: `warn` (hell) ist `#965c00` statt Radix amber 11 (`#ab6400`), sonst unter 4,5:1 auf `warn-soft`.
Terrakotta und „Nach Fach“ sind die bisherigen Werte der Lernseite und bleiben unverändert (Analyze-Entscheidung);
„Hoher Kontrast“ ist eigens gesetzt.
"""
from __future__ import annotations

import re

from .sprache import tx

#: Reihenfolge der CSS-Variablen (ohne führendes `--`)
VARIABLEN = (
    "bg", "surface", "surface-2", "border", "ink", "text", "muted",
    "accent", "accent-soft", "on-accent",
    "ok", "ok-soft", "warn", "warn-soft", "err", "err-soft",
    "plot-1", "plot-2", "plot-3", "plot-4", "plot-grid", "plot-axis",
    "rand-feld",
)


def _v(**werte: str) -> dict[str, str]:
    """Variablen eines Modus; `plot_1` → `plot-1`. Fehlt eine, ist das ein Programmierfehler (beim Import)."""
    daten = {k.replace("_", "-"): w for k, w in werte.items()}
    if set(daten) != set(VARIABLEN):
        raise ValueError(f"Farbschema unvollständig: {set(VARIABLEN) ^ set(daten)}")
    return daten


# Terrakotta: genau die Werte aus genut/render/assets/seite.css vor 010 (rand-feld = border)
_TERRAKOTTA_HELL = _v(
    bg="#f5efe4", surface="#fffcf6", surface_2="#efe6d6", border="#e0d4bf", ink="#2b231d", text="#3a3029",
    muted="#7d6f61", accent="#a8482a", accent_soft="#f6e3d9", on_accent="#fffaf4", ok="#3d7a4b",
    ok_soft="#e3efe2", warn="#a8740f", warn_soft="#f7ecd2", err="#b0393a", err_soft="#f8e1df",
    plot_1="#a8482a", plot_2="#2f6f8f", plot_3="#6b8a2e", plot_4="#8a4f9e", plot_grid="#e9dfcd",
    plot_axis="#8f8070", rand_feld="#e0d4bf",
)
_TERRAKOTTA_DUNKEL = _v(
    bg="#1b1714", surface="#241f1b", surface_2="#2e2823", border="#3d352e", ink="#f1e8dc", text="#e3d8ca",
    muted="#a99a89", accent="#e38b66", accent_soft="#3b2820", on_accent="#1b1714", ok="#7cc28c",
    ok_soft="#1f3324", warn="#e5b24f", warn_soft="#3a2e15", err="#ee8787", err_soft="#3d1f1f",
    plot_1="#e38b66", plot_2="#7fb8d6", plot_3="#a9c76a", plot_4="#c79be0", plot_grid="#332c26",
    plot_axis="#8c7d6d", rand_feld="#3d352e",
)

# Ozean: Radix slate + blue; Plots: Akzent + orange, grass, purple (Stufe 11)
_OZEAN_HELL = _v(
    bg="#f9f9fb", surface="#fcfcfd", surface_2="#f0f0f3", border="#d9d9e0", ink="#1c2024", text="#1c2024",
    muted="#60646c", accent="#0d74ce", accent_soft="#e6f4fe", on_accent="#fcfcfd", ok="#2a7e3b",
    ok_soft="#e9f6e9", warn="#965c00", warn_soft="#fff7c2", err="#ce2c31", err_soft="#feebec", plot_1="#0d74ce",
    plot_2="#cc4e00", plot_3="#2a7e3b", plot_4="#8145b5", plot_grid="#e8e8ec", plot_axis="#8b8d98",
    rand_feld="#8b8d98"
)
_OZEAN_DUNKEL = _v(
    bg="#111113", surface="#18191b", surface_2="#212225", border="#363a3f", ink="#edeef0", text="#edeef0",
    muted="#b0b4ba", accent="#70b8ff", accent_soft="#0d2847", on_accent="#111113", ok="#71d083",
    ok_soft="#1b2a1e", warn="#ffca16", warn_soft="#302008", err="#ff9592", err_soft="#3b1219", plot_1="#70b8ff",
    plot_2="#ffa057", plot_3="#71d083", plot_4="#d19dff", plot_grid="#272a2d", plot_axis="#696e77",
    rand_feld="#696e77"
)
# Wald: Radix sage + grass; Plots: Akzent + orange, blue, purple (Stufe 11)
_WALD_HELL = _v(
    bg="#f7f9f8", surface="#fbfdfc", surface_2="#eef1f0", border="#d7dad9", ink="#1a211e", text="#1a211e",
    muted="#5f6563", accent="#2a7e3b", accent_soft="#e9f6e9", on_accent="#fbfdfc", ok="#2a7e3b",
    ok_soft="#e9f6e9", warn="#965c00", warn_soft="#fff7c2", err="#ce2c31", err_soft="#feebec", plot_1="#2a7e3b",
    plot_2="#cc4e00", plot_3="#0d74ce", plot_4="#8145b5", plot_grid="#e6e9e8", plot_axis="#868e8b",
    rand_feld="#868e8b"
)
_WALD_DUNKEL = _v(
    bg="#101211", surface="#171918", surface_2="#202221", border="#373b39", ink="#eceeed", text="#eceeed",
    muted="#adb5b2", accent="#71d083", accent_soft="#1b2a1e", on_accent="#101211", ok="#71d083",
    ok_soft="#1b2a1e", warn="#ffca16", warn_soft="#302008", err="#ff9592", err_soft="#3b1219", plot_1="#71d083",
    plot_2="#ffa057", plot_3="#70b8ff", plot_4="#d19dff", plot_grid="#272a29", plot_axis="#63706b",
    rand_feld="#63706b"
)
# Lavendel: Radix mauve + violet; Plots: Akzent + orange, grass, cyan (Stufe 11)
_LAVENDEL_HELL = _v(
    bg="#faf9fb", surface="#fdfcfd", surface_2="#f2eff3", border="#dbd8e0", ink="#211f26", text="#211f26",
    muted="#65636d", accent="#6550b9", accent_soft="#f4f0fe", on_accent="#fdfcfd", ok="#2a7e3b",
    ok_soft="#e9f6e9", warn="#965c00", warn_soft="#fff7c2", err="#ce2c31", err_soft="#feebec", plot_1="#6550b9",
    plot_2="#cc4e00", plot_3="#2a7e3b", plot_4="#107d98", plot_grid="#eae7ec", plot_axis="#8e8c99",
    rand_feld="#8e8c99"
)
_LAVENDEL_DUNKEL = _v(
    bg="#121113", surface="#1a191b", surface_2="#232225", border="#3c393f", ink="#eeeef0", text="#eeeef0",
    muted="#b5b2bc", accent="#baa7ff", accent_soft="#291f43", on_accent="#121113", ok="#71d083",
    ok_soft="#1b2a1e", warn="#ffca16", warn_soft="#302008", err="#ff9592", err_soft="#3b1219", plot_1="#baa7ff",
    plot_2="#ffa057", plot_3="#71d083", plot_4="#4ccce6", plot_grid="#2b292d", plot_axis="#6f6d78",
    rand_feld="#6f6d78"
)
# Graphit: Radix gray + indigo; Plots: Akzent + orange, grass, cyan (Stufe 11)
_GRAPHIT_HELL = _v(
    bg="#f9f9f9", surface="#fcfcfc", surface_2="#f0f0f0", border="#d9d9d9", ink="#202020", text="#202020",
    muted="#646464", accent="#3a5bc7", accent_soft="#edf2fe", on_accent="#fcfcfc", ok="#2a7e3b",
    ok_soft="#e9f6e9", warn="#965c00", warn_soft="#fff7c2", err="#ce2c31", err_soft="#feebec", plot_1="#3a5bc7",
    plot_2="#cc4e00", plot_3="#2a7e3b", plot_4="#107d98", plot_grid="#e8e8e8", plot_axis="#8d8d8d",
    rand_feld="#8d8d8d"
)
_GRAPHIT_DUNKEL = _v(
    bg="#111111", surface="#191919", surface_2="#222222", border="#3a3a3a", ink="#eeeeee", text="#eeeeee",
    muted="#b4b4b4", accent="#9eb1ff", accent_soft="#182449", on_accent="#111111", ok="#71d083",
    ok_soft="#1b2a1e", warn="#ffca16", warn_soft="#302008", err="#ff9592", err_soft="#3b1219", plot_1="#9eb1ff",
    plot_2="#ffa057", plot_3="#71d083", plot_4="#4ccce6", plot_grid="#2a2a2a", plot_axis="#6e6e6e",
    rand_feld="#6e6e6e"
)

# Hoher Kontrast: eigens gesetzt (hell Weiß/Schwarz mit Akzent #0b4fa8, dunkel Schwarz/Weiß mit Akzent #ffd33d)
_KONTRAST_HELL = _v(
    bg="#ffffff", surface="#ffffff", surface_2="#ececec", border="#595959", ink="#000000", text="#000000",
    muted="#3d3d3d", accent="#0b4fa8", accent_soft="#dbe8f7", on_accent="#ffffff", ok="#0b6b1f",
    ok_soft="#dff3e3", warn="#7a4a00", warn_soft="#fbeccf", err="#a40000", err_soft="#fbe0e0",
    plot_1="#0b4fa8", plot_2="#b34700", plot_3="#0b6b1f", plot_4="#7a1f9e", plot_grid="#cccccc",
    plot_axis="#595959", rand_feld="#000000",
)
_KONTRAST_DUNKEL = _v(
    bg="#000000", surface="#0a0a0a", surface_2="#1a1a1a", border="#a0a0a0", ink="#ffffff", text="#ffffff",
    muted="#d0d0d0", accent="#ffd33d", accent_soft="#3a3000", on_accent="#000000", ok="#5fe37a",
    ok_soft="#0d2a14", warn="#ffb347", warn_soft="#3a2600", err="#ff7a7a", err_soft="#3a0d0d",
    plot_1="#ffd33d", plot_2="#6cc4ff", plot_3="#5fe37a", plot_4="#e0a0ff", plot_grid="#3a3a3a",
    plot_axis="#b0b0b0", rand_feld="#ffffff",
)

#: „Nach Fach“: Terrakotta-Grund, Akzent je Fach-Profil (die bisherigen `data-profil`-Regeln der Lernseite)
PROFILE = {
    "programmieren": {"hell": ("#2f5f8f", "#e2ebf4"), "dunkel": ("#84b6e0", "#1d2a37")},
    "datenbanken": {"hell": ("#1d6d68", "#dcedeb"), "dunkel": ("#6fc4bb", "#18302d")},
    "netzwerk": {"hell": ("#6a4a9c", "#ece5f5"), "dunkel": ("#b89ce8", "#2a2238")},
    "sprachen": {"hell": ("#4c7a2c", "#e5eedb"), "dunkel": ("#a6c97c", "#222c1a")},
    "wissen": {"hell": ("#8a5a10", "#f3e7d0"), "dunkel": ("#e2b466", "#34291a")},
    "wirtschaft": {"hell": ("#8e3b4a", "#f4e1e3"), "dunkel": ("#e0929f", "#3a2226")},   # Bordeaux (014)
}

#: Kennung → (Anzeigename, hell, dunkel). Reihenfolge = Reihenfolge in der Auswahl.
SCHEMATA: dict[str, tuple[str, dict[str, str], dict[str, str]]] = {
    "terrakotta": (tx("Terrakotta"), _TERRAKOTTA_HELL, _TERRAKOTTA_DUNKEL),
    "ozean": (tx("Ozean"), _OZEAN_HELL, _OZEAN_DUNKEL),
    "wald": (tx("Wald"), _WALD_HELL, _WALD_DUNKEL),
    "lavendel": (tx("Lavendel"), _LAVENDEL_HELL, _LAVENDEL_DUNKEL),
    "graphit": (tx("Graphit"), _GRAPHIT_HELL, _GRAPHIT_DUNKEL),
    "kontrast": (tx("Hoher Kontrast"), _KONTRAST_HELL, _KONTRAST_DUNKEL),
    "fach": (tx("Nach Fach"), _TERRAKOTTA_HELL, _TERRAKOTTA_DUNKEL),
}
KENNUNGEN = tuple(SCHEMATA)
#: Schemata mit eigenen Werten, die der Kontrasttest prüft (Terrakotta und „Nach Fach“ sind ausgenommen)
NEUE = ("ozean", "wald", "lavendel", "graphit", "kontrast")


def name(kennung: str) -> str:
    return SCHEMATA[kennung][0]


def werte(kennung: str, modus: str) -> dict[str, str]:
    """Variablen eines Schemas in `hell` oder `dunkel`."""
    _, hell, dunkel = SCHEMATA[kennung]
    return hell if modus == "hell" else dunkel


def vorschau(kennung: str) -> dict[str, list[str]]:
    """Drei Farben je Modus für die Auswahlkachel: Grund, Fläche, Akzent."""
    return {m: [werte(kennung, m)[v] for v in ("bg", "surface", "accent")] for m in ("hell", "dunkel")}


def liste() -> list[dict]:
    """Für `GET /api/einstellungen`: Kennung, Name, Vorschau."""
    return [{"kennung": k, "name": SCHEMATA[k][0], "vorschau": vorschau(k)} for k in KENNUNGEN]


def aufloesen(projekt_wert: str | None, standard_wert: str | None) -> str:
    """Startschema einer Lernseite: die Wahl des Projekts, bei „standard“ der globale Standard; Ungültiges → `fach`."""
    wert = projekt_wert if projekt_wert in KENNUNGEN else (standard_wert if projekt_wert == "standard" else None)
    if wert is None:
        wert = standard_wert
    return wert if wert in KENNUNGEN else "fach"


def _deklarationen(w: dict[str, str]) -> str:
    return "".join(f"--{v}:{w[v]};" for v in VARIABLEN)


def _profil_deklaration(farben: tuple[str, str]) -> str:
    return f"--accent:{farben[0]};--accent-soft:{farben[1]};--plot-1:{farben[0]}"


def css() -> str:
    """CSS aller Schemata. Ohne `data-schema` (und für `terrakotta`) gilt Terrakotta hell bzw. dunkel; jedes andere
    Schema überschreibt über eine spezifischere Auswahl (`[data-schema="…"]`). `data-theme` = `light`/`dark` erzwingt
    den Modus, sonst entscheidet `prefers-color-scheme`."""
    _, hell, dunkel = SCHEMATA["terrakotta"]
    teile = [
        f":root{{{_deklarationen(hell)}color-scheme:light}}",
        f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{_deklarationen(dunkel)}color-scheme:dark}}}}',
        f':root[data-theme="dark"]{{{_deklarationen(dunkel)}color-scheme:dark}}',
    ]
    for kennung in KENNUNGEN:
        if kennung in ("terrakotta", "fach"):
            continue
        _, hell, dunkel = SCHEMATA[kennung]
        sel = f':root[data-schema="{kennung}"]'
        teile.append(f"{sel}{{{_deklarationen(hell)}color-scheme:light}}")
        teile.append(f'@media (prefers-color-scheme:dark){{{sel}:not([data-theme="light"]){{{_deklarationen(dunkel)}color-scheme:dark}}}}')
        teile.append(f'{sel}[data-theme="dark"]{{{_deklarationen(dunkel)}color-scheme:dark}}')
    for profil, modi in PROFILE.items():
        sel = f':root[data-schema="fach"][data-profil="{profil}"]'
        teile.append(f"{sel}{{{_profil_deklaration(modi['hell'])}}}")
        teile.append(f'@media (prefers-color-scheme:dark){{{sel}:not([data-theme="light"]){{{_profil_deklaration(modi["dunkel"])}}}}}')
        teile.append(f':root[data-schema="fach"][data-theme="dark"][data-profil="{profil}"]{{{_profil_deklaration(modi["dunkel"])}}}')
    return "\n".join(teile) + "\n"


def _luminanz(farbe: str) -> float:
    h = farbe.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    kanaele = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in kanaele]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def kontrast(a: str, b: str) -> float:
    """WCAG-2.x-Kontrastverhältnis zweier `#rrggbb`-Farben (1 bis 21)."""
    hell, dunkel = sorted((_luminanz(a), _luminanz(b)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def _lab(farbe: str) -> tuple[float, float, float]:
    h = farbe.lstrip("#")
    lin = [(lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255)
           for i in (0, 2, 4)]
    x = (0.4124 * lin[0] + 0.3576 * lin[1] + 0.1805 * lin[2]) / 0.95047
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    z = (0.0193 * lin[0] + 0.1192 * lin[1] + 0.9505 * lin[2]) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116  # noqa: E731
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def farbabstand(a: str, b: str) -> float:
    """ΔE76 (Abstand im Lab-Raum) – reicht, um zu prüfen, dass zwei Farben unterscheidbar sind."""
    la, lb = _lab(a), _lab(b)
    return sum((p - q) ** 2 for p, q in zip(la, lb)) ** 0.5


# --- Diagramme (Mermaid) folgen dem Schema (research R4b) ---------------------------------------------------------

#: Farben der festen Terrakotta-Mermaid-Themes (`MERMAID_THEMES` in `ui/app.js`) → CSS-Variable der Lernseite.
#: Zuordnung nach der Rolle im Theme; fast alle Werte sind genau die gleichnamige Terrakotta-Variable. Hell und dunkel
#: haben keine gemeinsamen Werte, deshalb reicht eine Tabelle. Nur diese Namen landen je im SVG (Sicherheit).
MERMAID_FARBEN: dict[str, str] = {
    # hell
    "#efe6d6": "surface-2",    # primaryColor, actorBkg, labelBoxBkgColor, sectionBkgColor (Knotenfläche)
    "#a8482a": "accent",       # primaryBorderColor, actorBorder, taskBkgColor
    "#8a3a22": "accent",       # taskBorderColor (dunklere Akzentstufe, keine eigene Variable)
    "#f6e3d9": "accent-soft",  # secondaryColor
    "#fffcf6": "surface",      # tertiaryColor, altSectionBkgColor, edgeLabelBackground, attributeBackgroundColorOdd
    "#f5efe4": "bg",           # attributeBackgroundColorEven, clusterBkg
    "#2b231d": "ink",          # primaryTextColor, textColor, noteTextColor
    "#3a3029": "text",         # signalColor
    "#7d6f61": "muted",        # lineColor, doneTaskBkgColor
    "#e0d4bf": "border",       # gridColor, clusterBorder
    "#f7ecd2": "warn-soft",    # noteBkgColor
    "#fffaf4": "on-accent",    # taskTextColor
    "#b0393a": "err",          # critBkgColor
    # dunkel
    "#2e2823": "surface-2",    # primaryColor, actorBkg, labelBoxBkgColor, sectionBkgColor, clusterBkg, …Even
    "#e38b66": "accent",       # primaryBorderColor, actorBorder, taskBkgColor, taskBorderColor
    "#3b2820": "accent-soft",  # secondaryColor
    "#241f1b": "surface",      # tertiaryColor, altSectionBkgColor, edgeLabelBackground, attributeBackgroundColorOdd
    "#f1e8dc": "ink",          # primaryTextColor, textColor, noteTextColor
    "#e3d8ca": "text",         # signalColor
    "#a99a89": "muted",        # lineColor, doneTaskBkgColor
    "#3d352e": "border",       # gridColor, clusterBorder
    "#3a2e15": "warn-soft",    # noteBkgColor
    "#1b1714": "on-accent",    # taskTextColor
    "#ee8787": "err",          # critBkgColor
}

# Bereits ersetzte Stellen (bleiben stehen → idempotent) oder eine Farbe: #rrggbb, #rgb, rgb(r, g, b), rgba(…, 1)
_SVG_FARBE = re.compile(
    r"var\(\s*--[\w-]+\s*,[^()]*\)"
    r"|#(?P<hex>[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_-])"
    r"|rgba?\(\s*(?P<r>\d{1,3})\s*,\s*(?P<g>\d{1,3})\s*,\s*(?P<b>\d{1,3})\s*(?:,\s*(?P<a>1(?:\.0*)?)\s*)?\)",
)
_SVG_TAG = re.compile(r"<[A-Za-z][^<>]*>")
_SVG_ATTR = re.compile(r"(?<=\s)(?P<name>fill|stroke|color|stop-color|style)(?P<gl>\s*=\s*)(?P<q>[\"'])(?P<wert>.*?)(?P=q)",
                       re.S)
_SVG_STYLE = re.compile(r"(<style\b[^>]*>)(.*?)(</style\s*>)", re.S | re.I)
_CSS_BLOCK = re.compile(r"\{[^{}]*\}")


def _farbe_ersetzen(m: re.Match) -> str:
    if m.group("hex"):
        h = m.group("hex").lower()
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
    elif m.group("r") is not None:
        teile = [int(m.group(k)) for k in ("r", "g", "b")]
        if max(teile) > 255:
            return m.group(0)
        h = "".join(f"{t:02x}" for t in teile)
    else:
        return m.group(0)  # schon var(…)
    name = MERMAID_FARBEN.get("#" + h)
    return f"var(--{name}, #{h})" if name else m.group(0)


def _werte(text: str) -> str:
    return _SVG_FARBE.sub(_farbe_ersetzen, text)


def svg_variablen(svg: str) -> str:
    """Ersetzt in einem (bereinigten) Mermaid-SVG die Terrakotta-Themefarben durch `var(--name, #wert)`.

    Betroffen sind nur die Werte der Attribute `fill`, `stroke`, `color`, `stop-color`, `style` und die Deklarationen
    im `<style>`-Inhalt; Elemente und Attribute bleiben gleich. Fremde Farben bleiben, ein zweiter Lauf ändert nichts.
    Der Fallback ist die ursprüngliche Farbe, außerhalb der Lernseite sieht das SVG also aus wie vorher.
    """
    def tag(m: re.Match) -> str:
        return _SVG_ATTR.sub(lambda a: a.group("name") + a.group("gl") + a.group("q") + _werte(a.group("wert"))
                             + a.group("q"), m.group(0))

    teile = _SVG_STYLE.split(svg)  # [Markup, <style…>, Inhalt, </style>, Markup, …]
    aus = []
    for i, t in enumerate(teile):
        if i % 4 == 2:  # CSS: nur innerhalb von {…}, damit Selektoren (#id) unberührt bleiben
            aus.append(_CSS_BLOCK.sub(lambda b: _werte(b.group(0)), t))
        elif i % 4 == 0:  # Markup: nur Werte der Farb-Attribute in Start-Tags
            aus.append(_SVG_TAG.sub(tag, t))
        else:
            aus.append(t)
    return "".join(aus)
