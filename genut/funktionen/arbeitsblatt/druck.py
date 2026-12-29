"""Die Druckseite: Blatt A, Blatt B, Lösung A, Lösung B (bei einer Gruppe Blatt und Lösung, auf Wunsch ohne Lösungen), je neue Seite, in der Sprache des Projekts (FR-023).

Alles ist eingebettet, die CSP erlaubt nichts von außen und als Skript nur den Druckknopf. Inhalte können aus einem
importierten Projekt kommen: Text geht durch `md` bzw. Jinja (maskiert), Formeln durch prerender.js.
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

from jinja2 import ChoiceLoader, FileSystemLoader
from markupsafe import Markup

from ... import faecher, sprache
from ...projekt import Projekt
from ...render.renderer import _LUECKE, _env, _font_css, formeln_setzen, md, medien
from ...schema import Dokument
from .logik import blaetter
from .stand import Stand

ORDNER = Path(__file__).resolve().parent / "oberflaeche"
SKRIPT = ("const k=document.getElementById('drucken');"
          "if(k){if(self!==top)k.hidden=true;k.onclick=()=>print();}")   # in der Vorschau druckt der Knopf der App
CSP = ("default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; "
       f"script-src 'sha256-{base64.b64encode(hashlib.sha256(SKRIPT.encode()).digest()).decode()}'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


def _geloest(text: str | None) -> Markup:
    """Lückentext mit eingesetzten Lösungen."""
    return md(_LUECKE.sub(lambda m: f"**{m.group(1).split('|')[0].strip()}**", text or ""))


def html(doc: Dokument, stand: Stand, name: str, fotos: Path | None = None, diagramme: Path | None = None) -> str:
    """Die Seite mit rohem TeX. `name`: Titel, wenn keiner eingetragen ist."""
    with sprache.mit_sprache(sprache.von_projekt(doc.projekt.sprache)):
        env = _env()
        env.loader = ChoiceLoader([env.loader, FileSystemLoader(ORDNER)])
        env.filters["geloest"] = _geloest
        bild, diagramm = medien(fotos, diagramme)
        fach = faecher.fach(doc.projekt.fach)
        return env.get_template("blatt.html.j2").render(
            sprache="en" if sprache.aktuell() == "en" else "de", titel=stand.titel.strip() or name, fach=fach,
            blaetter=blaetter(doc, stand.aufgaben, stand.fragen, stand.startwert, stand.gruppen), mit_loesungen=stand.loesungen, graphen={}, bild=bild, diagramm=diagramm,
            css=Markup((ORDNER / "blatt.css").read_text(encoding="utf-8")), font_css=Markup(_font_css()), skript=Markup(SKRIPT))


def seite(p: Projekt, stand: Stand) -> str:
    return formeln_setzen(html(p.inhalt(), stand, p.meta().name, p.fotos, p.ordner / "diagramme"))
