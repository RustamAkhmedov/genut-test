"""inhalt.json → eine eigenständige Offline-HTML-Datei. Keine KI."""
from __future__ import annotations

import base64
import functools
import hashlib
import html
import json
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markdown_it import MarkdownIt
from markupsafe import Markup

from .. import faecher, farbschemata, sprache
from ..bilder import ausschnitt_base64, foto_pfad
from ..config import PAKET, WURZEL, laden, node_befehl
from ..prozess import ohne_fenster
from ..schema import Dokument, FormelBlock, Frage, GraphBlock, SqlErgebnis
from ..sprache import t
from ..textstellen import ersetzen, klammern
from .nachweis import nachweis

HIER = Path(__file__).resolve().parent
ASSETS = HIER / "assets"
GROESSE_WARNUNG = 3 * 1024 * 1024

# Ohne Bilder: Sie kämen nur aus dem Internet, und die Lernseite lädt nichts nach. Eigene Bilder sind bild-Blöcke
_md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table").disable("image")


_FORMELN = re.compile(r"<p>((?:GENUTTEX\d+XETTUNEG[\s,;]*){2,})</p>")


def _formeln_untereinander(m: re.Match, stellen: list[str]) -> str:
    """Ein Absatz nur aus mehreren Rechnungen („F(3) = … F(1) = …“): je Rechnung eine Zeile, sonst liest sie sich als eine."""
    nummern = re.findall(r"GENUTTEX(\d+)XETTUNEG", m.group(1))
    if not all("=" in stellen[int(n)] or r"\approx" in stellen[int(n)] for n in nummern):
        return m.group(0)
    return "<p>" + "<br>".join(f"GENUTTEX{n}XETTUNEG" for n in nummern) + "</p>"


def _tex_sicher(tex: str) -> str:
    """Auch für Attribute (Link-Titel), markdown-it schreibt sie immer in doppelte Anführungszeichen. Ein `'` bleibt
    stehen: Als `&#x27;` machte es Formeln mit Ableitungen länger, und `prerender.js` bräche sie anders um."""
    return html.escape(tex, quote=False).replace('"', "&quot;")


def md(text: str | None, inline: bool = False) -> Markup:
    """Markdown → HTML; TeX-Stellen werden vorher geschützt, damit Markdown sie nicht zerlegt."""
    if not text:
        return Markup("")
    stellen: list[str] = []

    def weg(s):
        stellen.append(text[s.von:s.bis])
        return f"GENUTTEX{len(stellen) - 1}XETTUNEG"

    roh = ersetzen(text, klammern(text), weg)
    out = _md.renderInline(roh) if inline else _md.render(roh)
    out = _FORMELN.sub(lambda m: _formeln_untereinander(m, stellen), out)
    out = re.sub(r"GENUTTEX(\d+)XETTUNEG", lambda m: _tex_sicher(stellen[int(m.group(1))]), out)
    return Markup(out)


_LUECKE = re.compile(r"\[\[([^\[\]]*)\]\]")


def luecken(text: str | None) -> Markup:
    """Lückentext: [[Lösung|Alternative]] → Eingabefeld; die Lösungen stehen im data-Attribut."""
    if not text:
        return Markup("")
    loes: list[list[str]] = []

    def weg(m):
        loes.append([x.strip() for x in m.group(1).split("|")])
        return f"GENUTLUECKE{len(loes) - 1}X"

    out = str(md(_LUECKE.sub(weg, text)))

    def ein(m):
        i = int(m.group(1))
        breite = max(4, max(len(x) for x in loes[i]) + 1)
        return (f'<input class="lk" type="text" size="{breite}" autocomplete="off" autocapitalize="off" '
                f'spellcheck="false" aria-label="{html.escape(t("Lücke {nr}", nr=i + 1))}" data-loesung="{html.escape(json.dumps(loes[i], ensure_ascii=False))}">')

    return Markup(re.sub(r"GENUTLUECKE(\d+)X", ein, out))


def betrag(wert: str, block) -> str:
    """Hat ein Betrag im Buchungssatz Cent, bekommen auch die glatten „,00“ (sonst steht 600 neben 600,00)."""
    komma, tausender = (".", ",") if sprache.aktuell() == "en" else (",", ".")
    if (any(re.search(rf"\{komma}\d\d$", x.betrag.strip()) for x in [*block.soll, *block.haben])
            and re.fullmatch(rf"\d[\d\{tausender}]*", wert.strip())):
        return wert.strip() + komma + "00"
    return wert


MONATE = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]


def _zahl(v: float) -> str:
    text = f"{v:.1f}".rstrip("0").rstrip(".") if v % 1 else f"{v:.0f}"
    return text if sprache.aktuell() == "en" else text.replace(".", ",")


def klima(b) -> dict:
    """Klimadiagramm nach Walter/Lieth als SVG: 10 °C entsprechen 20 mm, 0 °C und 0 mm auf einer Linie.
    x-Koordinaten in Prozent, y in Pixeln: Das Diagramm wird nur breiter, die Schrift bleibt lesbar."""
    # Grenzen wie im Prüfer: Ein Wert von 1e9 ergäbe Millionen Rasterlinien
    T = [min(50.0, max(-70.0, x)) for x in (list(b.temperatur) + [0.0] * 12)[:12]]
    N = [min(3000.0, max(0.0, x)) for x in (list(b.niederschlag) + [0.0] * 12)[:12]]
    H, O, U, XL, XR = 260, 24, 24, 11.0, 89.0
    tmin = min(0, int((min(T) // 10) * 10))
    nmax = max(max(N), 2 * max(max(T), 10))
    tmax = max(10, -(-nmax // 20) * 10)            # aufrunden auf 10 °C, Niederschlagsachse = 2 × Temperatur
    ih = H - O - U
    Y = lambda t: O + (tmax - t) / (tmax - tmin) * ih  # noqa: E731
    X = lambda i: XL + (i + 0.5) * (XR - XL) / 12      # noqa: E731
    T_FARBE, N_FARBE = "var(--err)", "var(--plot-2)"
    teile = [f'<svg width="100%" height="{H}" role="img" aria-label="'
             f'{html.escape(t("Klimadiagramm {ort}: Temperatur und Niederschlag je Monat", ort=b.ort))}" style="font-family:var(--sans);font-size:12px">']
    for grad in range(tmin, int(tmax) + 1, 10):
        y = Y(grad)
        teile.append(f'<line x1="{XL}%" x2="{XR}%" y1="{y:.1f}" y2="{y:.1f}" style="stroke:var(--plot-grid)" '
                     f'stroke-width="{1.5 if grad == 0 else 1}"/>')
        teile.append(f'<text x="{XL - 1.5}%" y="{y + 4:.1f}" text-anchor="end" style="fill:{T_FARBE}">{grad}</text>')
        if grad >= 0:
            teile.append(f'<text x="{XR + 1.5}%" y="{y + 4:.1f}" style="fill:{N_FARBE}">{2 * grad}</text>')
    teile.append(f'<text x="{XL - 1.5}%" y="11" text-anchor="end" font-weight="600" style="fill:{T_FARBE}">°C</text>')
    teile.append(f'<text x="{XR + 1.5}%" y="11" font-weight="600" style="fill:{N_FARBE}">mm</text>')
    bw = (XR - XL) / 12 * 0.62
    for i, n in enumerate(N):
        y0, y1 = Y(0), Y(n / 2)
        teile.append(f'<rect x="{X(i) - bw / 2:.2f}%" y="{y1:.1f}" width="{bw:.2f}%" height="{max(0, y0 - y1):.1f}" '
                     f'rx="2" fill-opacity=".75" style="fill:{N_FARBE}"><title>{MONATE[i]}: {_zahl(n)} mm</title></rect>')
    for i in range(11):
        teile.append(f'<line x1="{X(i):.2f}%" y1="{Y(T[i]):.1f}" x2="{X(i + 1):.2f}%" y2="{Y(T[i + 1]):.1f}" '
                     f'stroke-width="2.5" stroke-linecap="round" style="stroke:{T_FARBE}"/>')
    for i, grad in enumerate(T):
        teile.append(f'<circle cx="{X(i):.2f}%" cy="{Y(grad):.1f}" r="3.5" style="fill:{T_FARBE}"><title>{MONATE[i]}: {_zahl(grad)} °C</title></circle>')
    for i, m in enumerate(MONATE):
        teile.append(f'<text x="{X(i):.2f}%" y="{H - 7}" text-anchor="middle" style="fill:var(--muted)">{m}</text>')
    teile.append("</svg>")
    return {"svg": Markup("".join(teile)), "mittel": _zahl(round(sum(T) / 12, 1)), "summe": _zahl(round(sum(N))),
            "monate": [t("Jän"), t("Feb"), t("Mär"), t("Apr"), t("Mai", "kurz"), t("Jun"), t("Jul"), t("Aug"), t("Sep"),
                       t("Okt"), t("Nov"), t("Dez")], "fmt": _zahl}


def sql_tabelle(e: SqlErgebnis | None) -> Markup:
    if e is None:
        return Markup("")
    if e.fehler:
        return Markup(f'<div class="sql-err">{html.escape(t(sprache.gespeichert(e.fehler)))}</div>')
    if not e.spalten:
        return Markup(f'<p class="sql-status">{html.escape(t("Anweisung ausgeführt (kein Ergebnis)."))}</p>')
    kopf = "".join(f"<th>{html.escape(str(s))}</th>" for s in e.spalten)
    zeilen = "".join("<tr>" + "".join(f"<td>{'NULL' if v is None else html.escape(str(v))}</td>" for v in z) + "</tr>"
                     for z in e.zeilen)
    return Markup(f'<div class="tbl-wrap" tabindex="0"><table><thead><tr>{kopf}</tr></thead><tbody>{zeilen}</tbody></table></div>')


def _svg_mindestbreite(svg: str) -> str:
    """Breite Diagramme nicht unter 65 % ihrer natürlichen Breite stauchen – lieber im Container scrollen."""
    m = re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) [\d.]+"', svg[:2000])
    if not m:
        return svg
    minw = round(float(m.group(1)) * 0.65)
    if 'style="' in svg[:svg.find(">")]:
        return svg.replace('style="', f'style="min-width:{minw}px;', 1)
    return svg.replace("<svg", f'<svg style="min-width:{minw}px"', 1)


def diagramm_hash(mermaid: str) -> str:
    import hashlib
    return hashlib.sha256(mermaid.strip().encode()).hexdigest()[:16]


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(HIER / "templates"), autoescape=select_autoescape(["j2", "html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["md"] = md
    env.filters["mdi"] = lambda t: md(t, inline=True)
    env.filters["tex"] = lambda t: Markup(html.escape(t or "", quote=False))  # Markup: sonst escaped Jinja ein 2. Mal
    env.filters["luecken"] = luecken
    env.filters["betrag"] = betrag
    env.filters["meldung"] = lambda m: t(sprache.gespeichert(m))   # gespeichert wird deutsch
    env.filters["anzeige"] = sprache.uebersetzt                   # nur `Text`, also nichts vom Nutzer
    from .struktur import struktur
    env.globals.update(klima=klima, sql_tabelle=sql_tabelle, struktur=struktur, nachweis=nachweis, t=t)
    env.tests["match"] = lambda wert, muster: re.match(muster, wert or "") is not None
    return env


def _graphen(doc: Dokument) -> dict[str, dict]:
    """Alle Graphen nach Block-ID; nur mit von SymPy erzeugtem JS (ausdruck_js)."""
    out = {}
    bloecke = [b for t in doc.themen for b in t.bloecke]
    bloecke += [b for a in doc.aufgaben for s in a.schritte for b in s.bloecke]
    for b in bloecke:
        if isinstance(b, (FormelBlock, GraphBlock)) and b.graph is not None:
            g = b.graph
            if not g.funktionen or any(f.ausdruck_js is None for f in g.funktionen):
                continue
            out[b.id] = {
                "x": [g.x_min, g.x_max], "y": [g.y_min, g.y_max],
                "f": [{"js": f.ausdruck_js, "label": f.label} for f in g.funktionen],
                "p": [p.model_dump() for p in g.parameter],
                "fl": g.flaeche.model_dump() if g.flaeche else None,
            }
    return out


def _font_css() -> str:
    f = ASSETS / "fonts" / "source-serif-4-latin-600-normal.woff2"
    if not f.exists():
        return ""
    b64 = base64.b64encode(f.read_bytes()).decode()
    return ("@font-face{font-family:'Source Serif 4';font-style:normal;font-weight:600;font-display:swap;"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")


def _sqljs() -> str:
    """sql.js (SQLite als WebAssembly) für das SQL-Übungsfeld; nur eingebettet, wenn die Seite SQL-Blöcke hat."""
    d = WURZEL / "node" / "paket"
    js, wasm = d / "sql-wasm.js", d / "sql-wasm.wasm"
    if not js.exists() or not wasm.exists():
        return ""
    return (js.read_text(encoding="utf-8").replace("</script", "<\\/script") +
            f"\nwindow.GENUT_SQL_WASM='{base64.b64encode(wasm.read_bytes()).decode()}';")


def startschema(wahl: str | None = "standard") -> str:
    """Startschema der Lernseite: Wahl des Projekts (`projekt.json` → `einstellungen.farbschema`), bei „standard“ der
    globale Standard aus `[aussehen] lernseiten`; Ungültiges → `fach`."""
    try:
        standard = laden().get("aussehen", {}).get("lernseiten")
    except Exception:  # kaputte config.toml darf das Bauen nicht verhindern
        standard = None
    return farbschemata.aufloesen(wahl, standard if isinstance(standard, str) else None)


def quiz_brauchbar(q: Frage) -> bool:
    """Strukturell kaputte Quizfragen (nicht beantwortbar) erscheinen nicht, wie kaputte Graphen."""
    if q.art == "mc":
        return len(q.optionen) >= 2 and q.richtig is not None and 0 <= q.richtig < len(q.optionen)
    return q.wahr is not None


_JS_TEXT = re.compile(r"\bt\('((?:[^'\\]|\\.)*)'")


def _seitentexte(js: str) -> Markup | None:
    """Übersetzungen für `seite.js`: genau die Texte, die es benutzt. Auf Deutsch steht nichts in der Seite."""
    if sprache.aktuell() == "de":
        return None
    texte = {text: neu for text in sorted({x.replace("\\'", "'") for x in _JS_TEXT.findall(js)}) if (neu := t(text)) != text}
    return Markup(json.dumps(texte, ensure_ascii=False).replace("<", "\\u003c"))


def html_bauen(doc: Dokument, fotos: Path | None, slug: str, diagramme: Path | None = None,
               schema: str | None = "standard") -> str:
    """Rendert das HTML mit TeX-Quelltext (noch ohne MathJax), in der Sprache des Dokuments und nicht der App (017)."""
    with sprache.mit_sprache(sprache.von_projekt(doc.projekt.sprache)):
        return _html_bauen(doc, fotos, slug, diagramme, schema)


def medien(fotos: Path | None, diagramme: Path | None):
    """`bild(block)` und `diagramm(block)` für `bloecke.html.j2`: Ausschnitt als data-URL, gezeichnete SVGs."""
    bilder = {}

    def diagramm(b) -> dict:
        h = diagramm_hash(b.mermaid)
        out = {"hash": h, "hell": None, "dunkel": None, "fehler": None}
        if diagramme is not None:
            for art in ("hell", "dunkel"):
                f = diagramme / f"{h}-{art}.svg"
                if f.exists():
                    # Farben als var(--…, #alt): das Diagramm folgt dem Schema der Seite (010 R4b); die Datei im Projekt bleibt unverändert
                    out[art] = Markup(farbschemata.svg_variablen(_svg_mindestbreite(f.read_text(encoding="utf-8"))))
            if (diagramme / f"{h}.fehler").exists():
                out["fehler"] = sprache.gespeichert((diagramme / f"{h}.fehler").read_text(encoding="utf-8"))
        return out

    def bild(b):
        if b.id not in bilder:
            pfad = foto_pfad(fotos, b.foto)
            bilder[b.id] = ausschnitt_base64(pfad, b.bbox) if pfad else ""
        return bilder[b.id]

    return bild, diagramm


def _html_bauen(doc: Dokument, fotos: Path | None, slug: str, diagramme: Path | None, schema: str | None) -> str:
    themen = {t.id: t for t in doc.themen}
    bild, diagramm = medien(fotos, diagramme)
    spick = [(t, [b for b in t.bloecke if b.spick]) for t in doc.themen]
    spick = [(t, bl) for t, bl in spick if bl]
    graphen = _graphen(doc)
    # Vokabeln werden automatisch zu Karteikarten (ohne KI)
    vokabeln = [(t, b) for t in doc.themen for b in t.bloecke if b.typ == "vokabel"]
    alle_bloecke = [b for t in doc.themen for b in t.bloecke] + [b for a in doc.aufgaben for s in a.schritte for b in s.bloecke]
    hat_sql = any(b.typ == "sql" for b in alle_bloecke)
    daten = {
        "slug": slug,
        "graphen": graphen,
        "themen": [t.id for t in doc.themen],
        "aufgaben": [a.id for a in doc.aufgaben],
        "karten": [k.id for k in doc.karten] + [f"v-{b.id}" for _, b in vokabeln],
        "quiz": [q.id for q in doc.quiz],
    }
    fach = faecher.fach(doc.projekt.fach)
    quiz = [q for q in doc.quiz if quiz_brauchbar(q)]
    daten["quiz"] = [q.id for q in quiz]
    # Ohne jedes "<": Sonst könnte Text wie "<!--<script>" den Rest der Seite verschlucken
    daten_json = json.dumps(daten, ensure_ascii=False).replace("<", "\\u003c")
    js = (ASSETS / "seite.js").read_text(encoding="utf-8")
    return _env().get_template("seite.html.j2").render(
        sprache="en" if sprache.aktuell() == "en" else "de", texte=_seitentexte(js),
        doc=doc, p=doc.projekt, themen=doc.themen, thema=themen, aufgaben=doc.aufgaben, karten=doc.karten,
        spick=spick, graphen=graphen, bild=bild, daten_json=Markup(daten_json), quiz=quiz, vokabeln=vokabeln,
        fach=fach, diagramm=diagramm, nachweise={nachweis(b) for t in doc.themen for b in t.bloecke}, sqljs=Markup(_sqljs()) if hat_sql else "",
        css=Markup((ASSETS / "seite.css").read_text(encoding="utf-8")), font_css=Markup(_font_css()),
        schema=startschema(schema), schemata_css=Markup(farbschemata.css()),
        schemata=[(k, sprache.uebersetzt(farbschemata.name(k))) for k in farbschemata.KENNUNGEN],
        js=Markup(js),
    )


@functools.lru_cache(maxsize=1)
def vorlagen_stand() -> str:
    """Prüfsumme über alles, was das Aussehen einer Lernseite bestimmt. Ändert sie sich (Update), sind Seiten veraltet."""
    h = hashlib.sha256()
    for pfad in [*sorted(HIER.rglob("*")), PAKET / "farbschemata.py", PAKET / "daten" / "faecher.toml", sprache.TEXTE_PFAD,
                 WURZEL / "node" / "prerender.js"]:
        if pfad.is_file() and pfad.suffix in (".py", ".j2", ".css", ".js", ".toml", ".json"):
            h.update(pfad.name.encode() + b"\0" + pfad.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


def _formeln_setzen(ein: Path, aus: Path, frist: float = 300) -> str:
    """TeX zwischen den Markierungen `MATH-START` und `MATH-END` in SVG umwandeln; liefert die Ausgabe von prerender.js."""
    r = subprocess.run([node_befehl(), str(WURZEL / "node" / "prerender.js"), str(ein), str(aus)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=WURZEL, timeout=frist,
                       **ohne_fenster())
    if r.returncode != 0:
        raise RuntimeError(f"prerender.js fehlgeschlagen: {r.stderr[-1500:]}")
    return r.stdout.strip()


_CODE = re.compile(r"<code\b.*?</code>", re.S)


def stueck(text: str, inline: bool = False) -> str:
    """Markdown → HTML für `stuecke_rendern`. In Code bleibt TeX stehen: Ein halbes Formelzeichen darin darf sich keine
    Ergänzung im nächsten Stück suchen."""
    return _CODE.sub(lambda m: m.group(0).replace("\\", "&#92;"), str(md(text, inline)))


def formeln_setzen(roh: str) -> str:
    """Eine ganze Seite mit Markierungen (`MATH-START` …) umwandeln, ohne eine Datei zu hinterlassen."""
    with tempfile.TemporaryDirectory() as tmp:
        ein, aus = Path(tmp) / "ein.html", Path(tmp) / "aus.html"
        ein.write_text(roh, encoding="utf-8", newline="")
        _formeln_setzen(ein, aus)
        return aus.read_text(encoding="utf-8")


def stuecke_rendern(stuecke: list[str], frist: float = 300) -> tuple[list[str], str]:
    """Einzelne HTML-Stücke (aus `stueck`) mit TeX in **einem** Lauf umwandeln: (fertige Stücke, gemeinsamer Zeichenvorrat).
    Die Formeln verweisen nur auf den Vorrat, er muss auf derselben Seite stehen (Feature 016, research R9)."""
    marke = f"<!--{secrets.token_hex(12)}-->"   # zufällig: Kein Inhalt kann sie nachahmen
    with tempfile.TemporaryDirectory() as tmp:
        ein, aus = Path(tmp) / "ein.html", Path(tmp) / "aus.html"
        ein.write_text("<!--MATH-STYLE--><!--MATH-START-->" + marke + marke.join(stuecke) + marke + "<!--MATH-END-->",
                       encoding="utf-8", newline="")
        _formeln_setzen(ein, aus, frist)
        zeichen, *fertig, _ = aus.read_text(encoding="utf-8").split(marke)
    if len(fertig) != len(stuecke):
        raise RuntimeError("prerender.js hat die Stücke vermischt")
    return fertig, zeichen.strip()


def rendern(doc: Dokument, fotos: Path | None, slug: str, ziel: Path, diagramme: Path | None = None,
            schema: str | None = "standard") -> dict:
    roh = html_bauen(doc, fotos, slug, diagramme, schema)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False, dir=ziel.parent) as f:
        f.write(roh)
        tmp = Path(f.name)
    try:
        log = _formeln_setzen(tmp, ziel)
    finally:
        tmp.unlink(missing_ok=True)
    groesse = ziel.stat().st_size
    return {"datei": str(ziel), "bytes": groesse, "warnung": groesse > GROESSE_WARNUNG, "log": log}
