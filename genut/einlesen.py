"""Dokumente ohne KI in Markdown-Transkripte umwandeln: md, txt, docx, pptx, pdf, html.

Bilder aus den Dokumenten werden herausgelöst und im Markdown durch Platzhalter `[[BILD n]]`
ersetzt; der Aufrufer speichert sie als Bilddatei und macht daraus eine SKIZZE-Zeile.
PDF-Seiten ohne Textebene (Scans) kommen als Bilder zurück und laufen den normalen Foto-Weg.
"""
from __future__ import annotations

import base64
import hashlib
import io
import itertools
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .bilder import MAX_SEITE, oeffnen
from .markierung import ohne_kennzeichen_zeile
from . import sprache
from .sprache import tx

DOK_ENDUNGEN = {".md", ".markdown", ".txt", ".docx", ".pptx", ".pdf", ".html", ".htm"}
MAX_BILDER = 40
MIN_BILD_PIXEL = 140 * 140       # kleinere Bilder sind fast immer Icons/Aufzählungszeichen
MAX_BILD_PIXEL = 50_000_000      # größere Bilder in Dokumenten fehlen im Transkript wie unlesbare
MAX_SCANS = 100                  # Seiten ohne Text je Datei: Jede geht einzeln an die KI
MAX_TEILE = 10_000               # Dateien in einem Word- oder PowerPoint-Archiv
MAX_ENTPACKT = 400 * 1024 * 1024
MAX_XML = 60 * 1024 * 1024       # je Archiv alles, was kein Bild ist: Daraus wird ein Vielfaches im Speicher
SCAN_MIN_ZEICHEN = 40            # PDF-Seite mit weniger Text gilt als Scan


@dataclass
class Bild:
    bild: Image.Image
    alt: str = ""


@dataclass
class Eingelesen:
    md: str = ""
    bilder: list[Bild] = field(default_factory=list)
    scanseiten: list[Image.Image] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)


GOOGLE_HINWEIS = (tx("Diese Datei ist eine gespeicherte Google-Docs-Bearbeitungsansicht. Der Text steckt darin nur als Bild, "
                     "und es sind nur die Seiten dabei, die beim Speichern sichtbar waren – längere Dokumente sind unvollständig. "
                     "Die enthaltenen Seiten werden wie Fotos abgeschrieben. Besser: in Google Docs „Datei → Herunterladen → "
                     "Microsoft Word (.docx)“ wählen und die .docx hochladen."))


def _google_editor_seiten(html: str) -> list[Image.Image] | None:
    """Gespeicherter Google-Docs-Editor (Canvas-Darstellung): Text fehlt, Seiten sind als Bilder eingebettet."""
    if "kix-" not in html or ("docs.google.com" not in html and "Google Docs" not in html):
        return None
    seiten = []
    for m in re.finditer(r"data:image/(?:png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", html):
        if len(seiten) >= MAX_SCANS:
            break
        try:
            im = _oeffnen(base64.b64decode(m.group(1)))
            if im.width >= 700 and 1.25 <= im.height / im.width <= 1.6:  # A4/Letter-Seite
                seiten.append(_verkleinert(im))
        except Exception:  # noqa: BLE001
            continue
    return seiten


class EinleseFehler(ValueError):
    pass


def auf_weiss(im: Image.Image) -> Image.Image:
    """Transparente Bilder (PNG-Diagramme, Canvas-Kacheln) auf Weiß legen – sonst werden sie als JPEG schwarz."""
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        weiss = Image.new("RGB", im.size, (255, 255, 255))
        weiss.paste(im, mask=im.getchannel("A"))
        return weiss
    return im.convert("RGB")


def _oeffnen(daten: bytes) -> Image.Image:
    """Bild aus einem Dokument, noch nicht dekodiert. Zu große fallen hier heraus, bevor sie Speicher brauchen."""
    im = oeffnen(io.BytesIO(daten), "GIF", "BMP", "TIFF")
    if im.width * im.height > MAX_BILD_PIXEL:
        raise ValueError("too big")
    return im


def _verkleinert(im: Image.Image) -> Image.Image:
    """So groß, wie es gespeichert wird: Bis dahin liegen alle Bilder eines Dokuments gleichzeitig im Speicher."""
    im = auf_weiss(im)
    im.thumbnail((MAX_SEITE, MAX_SEITE), Image.LANCZOS)
    return im


class _Sammler:
    """Sammelt Bilder ohne Duplikate und Icons; gibt Platzhalter zurück."""

    def __init__(self):
        self.bilder: list[Bild] = []
        self._gesehen: set[str] = set()

    def add(self, daten: bytes | Image.Image, alt: str = "") -> str:
        if len(self.bilder) >= MAX_BILDER:
            return ""
        try:
            im = daten if isinstance(daten, Image.Image) else _oeffnen(daten)
            if im.width * im.height < MIN_BILD_PIXEL:
                return ""
            im.load()
        except Exception:  # noqa: BLE001 – kaputte/unbekannte Bildformate (z. B. WMF) überspringen
            return ""
        h = hashlib.sha1(im.tobytes()[:200000]).hexdigest()
        if h in self._gesehen:
            return ""
        self._gesehen.add(h)
        self.bilder.append(Bild(_verkleinert(im), " ".join(alt.split())[:200]))
        return f"\n\n[[BILD {len(self.bilder)}]]\n\n"


# ---------------------------------------------------------------- Markdown aufräumen

def _aufraeumen(md: str) -> str:
    md = md.replace("\r\n", "\n").replace(" ", " ").replace("​", "")
    *zeilen, rest = md.split("\n")
    md = "\n".join([*(z.rstrip(" \t") for z in zeilen), rest])
    md = re.sub(r"\n{3,}", "\n\n", md)
    md = re.sub(r"^(#{1,6})\s*\*\*(.+?)\*\*\s*$", r"\1 \2", md, flags=re.M)  # **fett** in Überschriften
    md = re.sub(r"^#{1,6}\s*$\n?", "", md, flags=re.M)                       # leere Überschriften
    # Absatz nur aus kurzem Fettdruck (ohne Satzende) = Überschrift ohne Formatvorlage
    md = re.sub(r"(?<=\n\n)\*\*([^*\n]{3,80}?)\*\*:?[ \t]*(?=\n\n|\n?$)", r"### \1", "\n\n" + md)[2:]
    return md.strip() + "\n"


# ---------------------------------------------------------------- HTML (gespeicherte Webseiten, docx über mammoth)

_WEG_TAGS = ["script", "style", "noscript", "nav", "footer", "aside", "form", "button", "iframe", "template",
             "select", "input", "svg", "canvas", "video", "audio", "object", "embed", "link", "meta"]


def _mathe_retten(soup) -> None:
    """KaTeX-, MathJax- und MathML-Formeln durch \\( … \\) bzw. \\[ … \\] ersetzen, bevor Tags entfernt werden."""
    for sel, auf, zu in (("span.katex-display", "\\[", "\\]"), ("span.katex", "\\(", "\\)")):
        for k in soup.select(sel):  # erst abgesetzte, dann übrige Inline-Formeln
            ann = k.find("annotation", attrs={"encoding": "application/x-tex"})
            if ann is not None and k.parent is not None:
                k.replace_with(f"{auf}{ann.get_text().strip()}{zu}")
    for s in soup.find_all("script", attrs={"type": re.compile(r"^math/tex")}):
        tex = s.get_text().strip()
        s.replace_with(f"\\[{tex}\\]" if "mode=display" in s.get("type", "") else f"\\({tex}\\)")
    for m in soup.find_all("math"):
        ann = m.find("annotation", attrs={"encoding": re.compile("tex", re.I)})
        if ann is not None:
            tex = ann.get_text().strip()
            m.replace_with(f"\\[{tex}\\]" if m.get("display") == "block" else f"\\({tex}\\)")
    for c in soup.find_all("mjx-container"):  # MathJax 3 ohne Quelltext: Text der Assistive-MathML
        c.replace_with(f"\\({' '.join(c.get_text().split())}\\)" if c.get_text().strip() else "")


def html_zu_md(html: str, sammler: _Sammler, extra_bilder: dict[str, tuple[bytes, str]] | None = None) -> str:
    from bs4 import BeautifulSoup
    from markdownify import markdownify

    soup = BeautifulSoup(html, "html.parser")
    titel = soup.title.get_text(" ", strip=True) if soup.title else ""
    _mathe_retten(soup)
    for t in soup(_WEG_TAGS):
        t.decompose()
    for t in soup.find_all(attrs={"aria-hidden": "true"}):
        t.decompose()
    for t in soup.find_all(attrs={"hidden": True}):
        t.decompose()
    for t in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        t.decompose()
    for tab in soup.find_all("table"):  # Layout-Tabellen (1 Spalte oder 1 Zeile) in Absätze auflösen
        zeilen = tab.find_all("tr")
        spalten = max((len(z.find_all(["td", "th"])) for z in zeilen), default=0)
        if spalten <= 1 or len(zeilen) <= 1:
            ersatz = soup.new_tag("div")
            for zelle in tab.find_all(["td", "th"]):
                zelle.name = "div"
                ersatz.append(zelle.extract())
            tab.replace_with(ersatz)
    for img in soup.find_all("img"):
        src = img.get("src") or ""
        alt = img.get("alt") or img.get("title") or ""
        ersatz = ""
        if src.startswith("data:image"):
            try:
                ersatz = sammler.add(base64.b64decode(src.split(",", 1)[1]), alt)
            except (ValueError, IndexError):
                ersatz = ""
        elif extra_bilder and src in extra_bilder:
            daten, alt2 = extra_bilder[src]
            ersatz = sammler.add(daten, alt or alt2)
        elif alt.strip():
            ersatz = f" *[Bild: {alt.strip()}]* "
        img.replace_with(ersatz)
    wurzel = soup.find("main") or soup.find("article") or soup.find(attrs={"role": "main"}) or soup.body or soup
    md = markdownify(str(wurzel), heading_style="ATX", bullets="-", escape_underscores=False, escape_asterisks=False,
                     escape_misc=False, strip=["a"], code_language="", table_infer_header=True)
    md = _aufraeumen(md)
    if titel and not re.search(r"^# ", md, re.M):
        titel = re.sub(r"\s*[-–|]\s*Google (Docs|Präsentationen|Slides)$", "", titel)
        md = f"# {titel}\n\n{md}"
    return md


# ---------------------------------------------------------------- Einzelne Formate

def _text(daten: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return daten.decode(enc)
        except UnicodeDecodeError:
            continue
    return daten.decode("utf-8", errors="replace")


_BILD_MD = re.compile(r"!\[([^\]]*)\]\([^)]*\)")


def _markdown(daten: bytes) -> str:
    md = _text(daten)
    ende = md.rfind(")") + 1    # danach kann kein Bild mehr stehen
    md = _BILD_MD.sub(lambda m: f"*[Bild: {m.group(1)}]*" if m.group(1) else "", md[:ende]) + md[ende:]
    md = re.sub(r"(?<!\\)\$\$(.+?)\$\$", lambda m: f"\\[{m.group(1).strip()}\\]", md, flags=re.S)
    md = re.sub(r"(?<![\\$\w])\$([^$\n]+?)\$(?!\w)", lambda m: f"\\({m.group(1).strip()}\\)", md)
    return _aufraeumen(md)


def _archiv_pruefen(daten: bytes) -> None:
    """Word- und PowerPoint-Dateien sind ZIP-Archive. Vor dem Entpacken zählen, was herauskäme; `zipfile` liest nie mehr als
    die angegebene Größe. Kaputte Archive melden die Bibliotheken danach selbst."""
    try:
        with zipfile.ZipFile(io.BytesIO(daten)) as z:
            teile = z.infolist()
    except zipfile.BadZipFile:
        return
    xml = sum(t.file_size for t in teile if t.filename.lower().endswith((".xml", ".rels")))
    if len(teile) > MAX_TEILE or sum(t.file_size for t in teile) > MAX_ENTPACKT or xml > MAX_XML:
        raise EinleseFehler(tx("Die Datei ist entpackt zu groß. Teile sie auf oder speichere sie als PDF."))


def _docx(daten: bytes, sammler: _Sammler) -> str:
    import mammoth

    _archiv_pruefen(daten)

    bilder: dict[str, tuple[bytes, str]] = {}

    def bild(image):
        with image.open() as f:
            roh = f.read()
        key = f"genut-bild-{len(bilder)}"
        bilder[key] = (roh, image.alt_text or "")
        return {"src": key}

    try:
        erg = mammoth.convert_to_html(io.BytesIO(daten), convert_image=mammoth.images.img_element(bild))
    except Exception as e:  # noqa: BLE001
        raise EinleseFehler(tx("Word-Datei nicht lesbar ({grund})", grund=sprache.roh(e))) from e
    hinweis = ""
    if b"<m:oMath" in _docx_xml(daten):
        hinweis = ("\n\n> [?] Diese Datei enthält Word-Formeln (Formel-Editor). Sie konnten nicht übernommen "
                   "werden – bitte im Transkript als \\( … \\) ergänzen.\n")
    return html_zu_md(erg.value, sammler, bilder) + hinweis


def _docx_xml(daten: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(daten)) as z:
            return z.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile):
        return b""


def _pptx(daten: bytes, sammler: _Sammler) -> str:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    _archiv_pruefen(daten)
    try:
        prs = Presentation(io.BytesIO(daten))
    except Exception as e:  # noqa: BLE001
        raise EinleseFehler(tx("PowerPoint-Datei nicht lesbar ({grund})", grund=sprache.roh(e))) from e
    teile = []

    def formen(shapes):
        for s in sorted(shapes, key=lambda s: ((s.top or 0) // 20, s.left or 0)):
            yield s

    def shape_md(s, titel_id) -> list[str]:
        out = []
        if s.shape_type == MSO_SHAPE_TYPE.GROUP:
            for x in formen(s.shapes):
                out += shape_md(x, titel_id)
            return out
        if getattr(s, "shape_id", None) == titel_id:
            return out
        if s.shape_type == MSO_SHAPE_TYPE.PICTURE or hasattr(s, "image") and getattr(s, "image", None) is not None:
            try:
                out.append(sammler.add(s.image.blob, s.name if not s.name.lower().startswith(("picture", "grafik", "bild")) else ""))
            except Exception:  # noqa: BLE001
                pass
            return out
        if getattr(s, "has_table", False) and s.has_table:
            zeilen = [[" ".join(c.text.split()) for c in r.cells] for r in s.table.rows]
            if zeilen:
                out.append("| " + " | ".join(zeilen[0]) + " |\n|" + "---|" * len(zeilen[0]) + "\n" +
                           "\n".join("| " + " | ".join(z) + " |" for z in zeilen[1:]))
            return out
        if getattr(s, "has_text_frame", False) and s.has_text_frame:
            for p in s.text_frame.paragraphs:
                t = " ".join("".join(r.text for r in p.runs).split())
                if t:
                    out.append("  " * p.level + "- " + t)
        return out

    for i, slide in enumerate(prs.slides, 1):
        titel = slide.shapes.title.text.strip() if slide.shapes.title is not None and slide.shapes.title.has_text_frame else ""
        tid = slide.shapes.title.shape_id if slide.shapes.title is not None else None
        zeilen = []
        for s in formen(slide.shapes):
            zeilen += shape_md(s, tid)
        if not titel:  # ohne Titel-Platzhalter: erste Textzeile als Titel
            erste = next((z.strip().lstrip("- ").strip() for z in zeilen if z.strip().startswith("- ")), "")
            titel = erste[:70] + ("…" if len(erste) > 70 else "")
        teile.append(f"## Folie {i}" + (f": {' '.join(titel.split())}" if titel else ""))
        teile.append("\n".join(z for z in zeilen if z.strip()))
        if slide.has_notes_slide:
            notiz = " ".join(slide.notes_slide.notes_text_frame.text.split()) if slide.notes_slide.notes_text_frame else ""
            if notiz:
                teile.append(f"> Notiz: {notiz}")
    return _aufraeumen("\n\n".join(teile))


def _pdf(daten: bytes, sammler: _Sammler) -> tuple[str, list[Image.Image], int]:
    """Text, gescannte Seiten und wie viele gescannte Seiten wegen der Grenze fehlen."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    try:
        pdf = pdfium.PdfDocument(daten)
    except Exception as e:  # noqa: BLE001
        raise EinleseFehler(tx("PDF nicht lesbar ({grund})", grund=sprache.roh(e))) from e
    teile, scans, fehlen = [], [], 0
    try:
        for i in range(len(pdf)):
            seite = pdf[i]
            text = seite.get_textpage().get_text_range()
            if len(text.strip()) < SCAN_MIN_ZEICHEN:
                if len(scans) < MAX_SCANS:   # die Seitengröße steht in der Datei, ein Plakat hätte sonst Hunderte Megapixel
                    groesse = seite.render(scale=min(2, MAX_SEITE / max(1, *seite.get_size())))
                    scans.append(groesse.to_pil().convert("RGB"))
                else:
                    fehlen += 1
                continue
            text = re.sub(r"(\w)-\r?\n(\w)", r"\1\2", text)          # Silbentrennung am Zeilenende
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            teile.append(f"## Seite {i + 1}\n\n{text.strip()}")
            for obj in seite.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
                try:
                    if len(sammler.bilder) >= MAX_BILDER or math.prod(obj.get_px_size()) > MAX_BILD_PIXEL:
                        continue
                    marke = sammler.add(obj.get_bitmap(render=True).to_pil().convert("RGB"))
                except Exception:  # noqa: BLE001
                    marke = ""
                if marke:
                    teile.append(marke.strip())
    finally:
        pdf.close()
    return _aufraeumen("\n\n".join(teile)) if teile else "", scans, fehlen


def einlesen(name: str, daten: bytes) -> Eingelesen:
    endung = Path(name).suffix.lower()
    if endung not in DOK_ENDUNGEN:
        raise EinleseFehler(tx("Dateityp {endung} wird nicht unterstützt", endung=endung or '?'))
    sammler = _Sammler()
    scans: list[Image.Image] = []
    fehlen = 0
    if endung in (".md", ".markdown"):
        md = _markdown(daten)
    elif endung == ".txt":
        md = _aufraeumen(_text(daten))
    elif endung == ".docx":
        md = _docx(daten, sammler)
    elif endung == ".pptx":
        md = _pptx(daten, sammler)
    elif endung == ".pdf":
        md, scans, fehlen = _pdf(daten, sammler)
    else:
        html = _text(daten)
        seiten = _google_editor_seiten(html)
        if seiten is not None:
            if not seiten:
                raise EinleseFehler(tx("Diese Datei ist eine gespeicherte Google-Docs-Bearbeitungsansicht. Es wurden keine Seiten "
                                       "gefunden. Bitte in Google Docs „Datei → Herunterladen → Microsoft Word (.docx)“ wählen."))
            return Eingelesen(scanseiten=seiten, hinweise=[GOOGLE_HINWEIS])
        md = html_zu_md(html, sammler)
    if not md.strip() and not scans:
        raise EinleseFehler(tx("In {name} wurde kein Text gefunden", name=name))
    hinweise = [tx("Gescannte PDF-Seiten ohne Text werden wie Fotos von der KI abgeschrieben.")] if scans else []
    if fehlen:
        hinweise.append(tx("Nur die ersten {max} gescannten Seiten sind dabei, {fehlen} fehlen. Teile die PDF auf und lade den Rest einzeln hoch.",
                           max=MAX_SCANS, fehlen=fehlen))
    return Eingelesen(md=md if md.strip() else "", bilder=sammler.bilder, scanseiten=scans, hinweise=hinweise)


# ---------------------------------------------------------------- Themenauswahl

_UEBERSCHRIFT = re.compile(r"(#{1,6})\s")


def ueberschrift(zeile: str) -> tuple[int, str] | None:
    """`## Titel ##` → (2, „Titel“). Die Rauten am Ende ohne Suchmuster, das ist schneller."""
    m = _UEBERSCHRIFT.match(zeile)
    if not m:
        return None
    text = zeile[m.end():].lstrip()
    if not text:    # nur Leerraum: Das letzte Zeichen ist der Text, wenn vorher noch eines trennt
        return (len(m.group(1)), zeile[-1]) if len(zeile) > m.end() else None
    return len(m.group(1)), text.rstrip().rstrip("#").rstrip() or text[0]


def ueberschriften(md: str) -> list[dict]:
    """Alle Überschriften (außerhalb von Codeblöcken) mit Ebene und Textlänge des Abschnitts."""
    out, im_code = [], False
    zeilen = md.split("\n")
    for i, z in enumerate(zeilen):
        if z.strip().startswith("```"):
            im_code = not im_code
            continue
        u = None if im_code else ueberschrift(z)
        if u:
            # Markierungs-Kennzeichen (Feature 012) gehören nicht zum Überschriftstext der Themenauswahl
            out.append({"zeile": i, "ebene": u[0], "text": ohne_kennzeichen_zeile(u[1])})
    summe = [0, *itertools.accumulate(len(z) for z in zeilen)]
    ende = [len(zeilen)] * 7                # je Ebene: Zeile der nächsten gleich hohen oder höheren Überschrift
    for u in reversed(out):
        u["zeichen"] = summe[ende[u["ebene"]]] - summe[u["zeile"] + 1]
        ende[u["ebene"]:] = [u["zeile"]] * (7 - u["ebene"])
    return out


def abschnitte_filtern(md: str, ausgeschlossen: list[str]) -> str:
    """Entfernt Abschnitte, deren Überschrift abgewählt wurde – samt Unterabschnitten."""
    if not ausgeschlossen:
        return md
    weg = set(ausgeschlossen)
    zeilen = md.split("\n")
    grenzen = {u["zeile"]: u for u in ueberschriften(md)}
    behalten, ohne = [], 0                  # ohne: Ebene des abgewählten Abschnitts, in dem die Zeile steht
    for i, z in enumerate(zeilen):
        if u := grenzen.get(i):
            if ohne and u["ebene"] <= ohne:
                ohne = 0
            if not ohne and u["text"] in weg:
                ohne = u["ebene"]
        if not ohne:
            behalten.append(z)
    return "\n".join(behalten)


__all__ = ["einlesen", "Eingelesen", "EinleseFehler", "DOK_ENDUNGEN", "ueberschriften", "abschnitte_filtern",
           "html_zu_md"]
