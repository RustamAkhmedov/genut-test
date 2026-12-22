"""Diagramme folgen dem Farbschema: `farbschemata.svg_variablen` (Feature 010, T006, research R4b).

Die Fixtures `diagramm_hell.svg`/`diagramm_dunkel.svg` sind echte Mermaid-11.17.2-SVGs (Flowchart, Themes wie
`MERMAID_THEMES` in `ui/app.js`), einmalig im Browser gezeichnet und durch `svg_bereinigen` gegangen.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from genut import farbschemata
from genut.farbschemata import MERMAID_FARBEN, VARIABLEN, svg_variablen

FIXTURES = Path(__file__).parent / "fixtures"
VAR = re.compile(r"var\(--[\w-]+, #[0-9a-f]{6}\)")


def _laden(art: str) -> str:
    return (FIXTURES / f"diagramm_{art}.svg").read_text(encoding="utf-8")


def _gerippe(svg: str) -> list[tuple[str, tuple[str, ...]]]:
    """Elemente in Reihenfolge mit ihren Attributnamen (ohne Werte)."""
    return [(el.tag, tuple(el.attrib)) for el in ET.fromstring(svg).iter()]


@pytest.mark.parametrize("art", ["hell", "dunkel"])
def test_echtes_diagramm(art):
    roh = _laden(art)
    aus = svg_variablen(roh)
    ET.fromstring(aus)  # wohlgeformt
    assert _gerippe(aus) == _gerippe(roh)
    assert "var(--accent, #" in aus and "var(--surface" in aus
    # keine Themefarbe mehr außerhalb eines var(…)-Fallbacks
    rest = VAR.sub("", aus).lower()
    for farbe in MERMAID_FARBEN:
        assert farbe not in rest, farbe
    # fremde Farben (von Mermaid selbst abgeleitet) bleiben
    assert roh.count("#000000") == aus.count("#000000") > 0
    # nur Werte geändert: Entfernt man die Ersetzungen wieder, ist alles wie vorher
    assert re.sub(r"var\(--[\w-]+, (#[0-9a-f]{6})\)", r"\1", aus) == roh
    assert svg_variablen(aus) == aus  # idempotent


def test_tabelle_nur_bekannte_variablen():
    assert set(MERMAID_FARBEN.values()) <= set(VARIABLEN)
    assert all(re.fullmatch(r"#[0-9a-f]{6}", k) for k in MERMAID_FARBEN)


def test_attribute_style_und_fremde_farbe():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg"><style>#a8482a .x{fill:#A8482A;stroke:#123456}</style>'
           '<rect fill="#efe6d6" stroke="#123456" style="color: #2B231D; fill:#a8482a"/>'
           '<stop stop-color="#e38b66"/><text data-x="#a8482a">#a8482a</text></svg>')
    aus = svg_variablen(svg)
    assert ".x{fill:var(--accent, #a8482a);stroke:#123456}" in aus
    assert "<style>#a8482a .x" in aus  # Selektor unberührt
    assert 'fill="var(--surface-2, #efe6d6)" stroke="#123456"' in aus
    assert 'style="color: var(--ink, #2b231d); fill:var(--accent, #a8482a)"' in aus
    assert 'stop-color="var(--accent, #e38b66)"' in aus
    assert 'data-x="#a8482a">#a8482a</text>' in aus  # anderes Attribut und Text bleiben
    ET.fromstring(aus)
    assert svg_variablen(aus) == aus


def test_rgb_form():
    svg = '<svg><rect style="fill: rgb(168, 72, 42); stroke: rgba(168,72,42,1)" fill="rgb(1, 2, 3)"/></svg>'
    aus = svg_variablen(svg)
    assert aus == ('<svg><rect style="fill: var(--accent, #a8482a); stroke: var(--accent, #a8482a)" '
                   'fill="rgb(1, 2, 3)"/></svg>')
    # halbtransparent bleibt (ein var() könnte die Deckkraft nicht tragen)
    assert svg_variablen('<svg fill="rgba(168, 72, 42, 0.5)"/>') == '<svg fill="rgba(168, 72, 42, 0.5)"/>'


def test_kurzform(monkeypatch):
    # Keine Themefarbe hat eine 3-stellige Form; die Erkennung prüft ein Testeintrag.
    monkeypatch.setitem(farbschemata.MERMAID_FARBEN, "#aabbcc", "accent")
    aus = svg_variablen('<svg><rect fill="#ABC" stroke="#fff"/></svg>')
    assert aus == '<svg><rect fill="var(--accent, #aabbcc)" stroke="#fff"/></svg>'
    assert svg_variablen(aus) == aus
