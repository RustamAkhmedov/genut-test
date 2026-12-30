"""Importierbare Datei: gebaute Seite + Datenblock `genutQuelle` + Fußzeile (research.md R3, R6).

Die gebaute Seite wird nur gelesen; die Datei entsteht erst beim Herunterladen.
"""
from __future__ import annotations

import json
import re

from ...bilder import ausschnitt_base64, foto_pfad
from ...projekt import Projekt
from ...sprache import mit_sprache, t, von_projekt
from .schema import FORMAT, bild_bloecke

AUS_DOKUMENT = re.compile(r"-b\d+\.jpg$")  # aus einem Dokument gelöstes Bild

_FUSSZEILE = (
    '<footer class="genut-austausch"><style>'
    ".genut-austausch{margin:32px auto 0;padding:16px;max-width:40rem;text-align:center;"
    "font:13px/1.5 var(--sans,system-ui,sans-serif);color:var(--muted,#6f6f6f);"
    "border-top:1px solid var(--border,#ccc)}"
    ".genut-austausch a{color:var(--accent,#a8482a)}"
    '</style>{satz} <a href="https://github.com/RustamAkhmedov/genut-test">{link}</a></footer>'
)


def _fusszeile(paket: dict) -> str:
    """In der Sprache der Lernseite (017)."""
    with mit_sprache(von_projekt(paket.get("inhalt", {}).get("projekt", {}).get("sprache"))):
        return (_FUSSZEILE.replace("{satz}", t("Diese Datei kann in genUt als Projekt importiert werden."))
                .replace("{link}", t("genUt auf GitHub")))


def paket_bauen(p: Projekt) -> dict:
    """Paket aus `projekt.json` und dem aktuellen Inhalt (data-model.md „Paket“)."""
    m, doc = p.meta(), p.inhalt()
    bilder = {}
    for b in bild_bloecke(doc):
        pfad = foto_pfad(p.fotos, b.foto)
        bilder[b.id] = {"art": "datei" if AUS_DOKUMENT.search(b.foto) else "foto",
                        "daten": ausschnitt_base64(pfad, b.bbox) if pfad else ""}
    return {
        "art": "genut-projekt",
        "format": FORMAT,
        "projekt": {"name": m.name[:200], "fach": m.fach,
                    # `sprache` steht im Inhalt; ältere genUt lehnen das unbekannte Feld ab (017, R5)
                    "einstellungen": m.einstellungen.model_dump(mode="json", exclude={"sprache"})},
        "inhalt": doc.model_dump(mode="json"),
        "bilder": bilder,
    }


def einbetten(html: str, paket: dict) -> str:
    """Setzt Datenblock und Fußzeile vor das letzte </body> (fehlt es: ans Ende)."""
    # Ohne jedes "<" kann kein Inhalt den Block beenden (</script>, <!--)
    daten = json.dumps(paket, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    zusatz = f'<script type="application/json" id="genutQuelle">{daten}</script>\n{_fusszeile(paket)}\n'
    stellen = [m.start() for m in re.finditer("</body>", html, re.IGNORECASE)]
    i = stellen[-1] if stellen else len(html)
    return html[:i] + zusatz + html[i:]


def importierbar(p: Projekt) -> str:
    """Die gebaute Seite als importierbare Datei."""
    # read_bytes statt read_text: Zeilenenden bleiben, wie sie sind
    return einbetten(p.ausgabe.read_bytes().decode("utf-8"), paket_bauen(p))
