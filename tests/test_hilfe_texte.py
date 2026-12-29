"""Hilfetexte der Oberfläche (Feature 010, FR-031): kurz, in du-Form, ohne Fachwort „Token“.

Liest `ui/hilfe.js` und die `H.hilfe({...})`-Blöcke der Module als Text (kein Browser nötig).
"""
import re
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ui"
EINTRAG = re.compile(r"""^\s*'(?P<k>[\w.]+)':\s*t\('(?P<t>(?:[^'\\]|\\.)*)'\),?\s*$""", re.M)


def _texte() -> dict[str, str]:
    quellen = [(UI / "hilfe.js").read_text(encoding="utf-8")]
    for datei in sorted((UI / "funktionen").glob("*.js")):
        s = datei.read_text(encoding="utf-8")
        quellen += re.findall(r"H\.hilfe\(\{(.*?)\}\);", s, re.S)
    out: dict[str, str] = {}
    for q in quellen:
        for m in EINTRAG.finditer(q):
            assert m["k"] not in out, f"Kennung doppelt: {m['k']}"
            out[m["k"]] = m["t"].replace("\\'", "'")
    return out


def test_hilfetexte_gefunden():
    t = _texte()
    assert len(t) > 40
    for k in ("feld.quiz", "knopf.transkribieren", "ki.schalter", "leer.projekte", "lernplan.feld.name", "pruefung.feld.fragen"):
        assert k in t, k


def test_jeder_hilfetext_kurz_und_ohne_token():
    for k, t in _texte().items():
        assert len(t) <= 300, f"{k}: {len(t)} Zeichen"
        assert "token" not in t.lower(), k
        assert t.strip() == t and t, k


def test_hilfetexte_duzen_nicht_siezen():
    for k, t in _texte().items():
        # „Sie gelten sofort“ (= die Farben) ist erlaubt; angesprochen wird mit „du“
        assert not re.search(r"\b(Ihre|Ihnen|Ihr|Sie (können|haben|müssen|sind|werden|dürfen|sollten|möchten))\b", t), k


def test_leere_ansichten_haben_titel_und_text():
    t = _texte()
    for name in ("projekte", "fotos", "transkripte", "generieren", "vorschau", "export", "formelsammlung"):
        assert f"leer.{name}.titel" in t and f"leer.{name}" in t, name
