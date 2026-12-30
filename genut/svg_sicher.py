"""Gezeichnete Diagramme sicher machen (Constitution VI): Texte in einem Mermaid-SVG kommen aus fremden Dateien oder der KI.

Das SVG wird als XML gelesen und nur mit erlaubten Elementen und Attributen neu geschrieben.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

_SVG = "{http://www.w3.org/2000/svg}"
_MAX = 2_000_000
_ELEMENTE = {"svg", "g", "defs", "style", "title", "desc", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
             "text", "tspan", "textPath", "marker", "symbol", "use", "clipPath", "mask", "pattern", "linearGradient",
             "radialGradient", "stop", "filter", "switch"}
_ATTRIBUT = re.compile(r"(?!on)[a-z][a-zA-Z0-9-]*")
_EXTERN = re.compile(r"url\(\s*(?!['\"]?#)[^)]*\)|image-set\([^)]*\)|@import[^;]*;?|javascript:", re.I)


def _putzen(e: ET.Element) -> None:
    for name, wert in list(e.attrib.items()):
        kurz = name.rsplit("}", 1)[-1]
        if kurz == "href":   # nur Verweise innerhalb des Diagramms
            del e.attrib[name]
            if wert.startswith("#"):
                e.set("href", wert)
        elif name.startswith("{") or kurz in ("src", "action", "formaction") or not _ATTRIBUT.fullmatch(kurz):
            del e.attrib[name]
        else:
            e.set(name, _css(wert))
    if e.tag == _SVG + "style":
        e.text = _css(e.text or "").replace("<", "")
    for kind in list(e):
        if kind.tag == _SVG + "a":   # verlinkter Knoten: ohne Link, aber mit Beschriftung
            kind.tag = _SVG + "g"
        art = kind.tag[len(_SVG):] if isinstance(kind.tag, str) and kind.tag.startswith(_SVG) else ""
        if art in _ELEMENTE or (art.startswith("fe") and art != "feImage"):
            _putzen(kind)
        else:
            e.remove(kind)


def _css(text: str) -> str:
    # Mit Rückstrichen ließe sich `url(` verstecken; Mermaid schreibt keine
    return _EXTERN.sub("", text.replace("\\", "")) if re.search(r"[\\(@:]", text) else text


def bereinigen(svg: str) -> str:
    """Wirft `ValueError`, wenn das kein lesbares SVG ist."""
    svg = svg.strip()
    if not svg.startswith("<svg") or not svg.endswith("</svg>") or len(svg) > _MAX or re.search(r"<!(DOCTYPE|ENTITY)|<\?", svg, re.I):
        raise ValueError
    try:
        wurzel = ET.fromstring(svg)
        if wurzel.tag != _SVG + "svg":
            raise ValueError
        _putzen(wurzel)
    except (ET.ParseError, RecursionError):
        raise ValueError from None
    for e in wurzel.iter():
        e.tag = e.tag[len(_SVG):]
    wurzel.set("xmlns", _SVG[1:-1])
    # HTML liest den Inhalt von <style> im SVG wie normalen Text, XML-Schreibweise (&gt;) ist also richtig
    return ET.tostring(wurzel, encoding="unicode")
