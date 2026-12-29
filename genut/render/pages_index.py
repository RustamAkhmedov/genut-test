"""Übersichtsseite für das GitHub-Pages-Repo, im selben Design wie die Lernseiten."""
from __future__ import annotations

import html
from pathlib import Path

from .. import faecher, farbschemata
from ..config import laden
from ..sprache import aktuell, t, uebersetzt

ASSETS = Path(__file__).resolve().parent / "assets"


def _fachname(key: str) -> str:
    """Name aus dem Katalog oder den eigenen Fächern; ohne (bekanntes) Fach „Lernseite“."""
    key = faecher.ALTE_FAECHER.get(key, key)
    return uebersetzt(faecher.fach(key).name) if faecher.gibt_es(key) else t("Lernseite")


def index_html(seiten: list[dict]) -> str:
    css = farbschemata.css() + (ASSETS / "seite.css").read_text(encoding="utf-8")
    try:
        schema = farbschemata.aufloesen("standard", laden().get("aussehen", {}).get("lernseiten"))
    except Exception:
        schema = "fach"
    kacheln = []
    for s in seiten:
        e = html.escape
        datum = s.get("aktualisiert", "")[:10]
        kacheln.append(
            f'<a class="tile" href="{e(s["slug"])}/"><span class="tile-b"><b>{e(s.get("titel", s["slug"]))}</b>'
            f'<span>{e(_fachname(s.get("fach", "")))}'
            f'{" · " + e(s["untertitel"]) if s.get("untertitel") else ""} · {e(t("aktualisiert {datum}", datum=datum))}</span></span></a>')
    liste = "\n".join(kacheln) or f'<p class="leer">{t("Noch keine Seiten.")}</p>'
    return f"""<!doctype html>
<html lang="{"en" if aktuell() == "en" else "de"}" data-schema="{html.escape(schema)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t("Lernseiten")}</title><style>{css}</style></head>
<body style="padding-bottom:40px"><main>
<div class="hero"><div class="eyebrow">{t("Übersicht")}</div><h1>{t("Lernseiten")}</h1>
<p class="lead">{t("Aus Heftfotos gebaut – zum Lernen am Handy oder Laptop.")}</p></div>
<div class="tiles">{liste}</div>
</main></body></html>
"""
