"""Golden-Dateien der 13 Fächer, die es vor Feature 014 gab (`tests/fixtures/faecher_golden/`).

`golden.json` hält je Fach die Prüfsummen von Abschreib- und Anreichern-Prompt, KI-Schema und Lernseite (ohne Stil) und
die Blocktypen/Prüfarten im KI-Schema fest, `stil.css` den Stil der Lernseite. Erzeugt wurden sie auf dem Stand **vor**
014 (Commit d877cca). `tests/test_faecher_kompat.py` vergleicht damit: 014 darf an den alten Fächern nichts ändern.

Neu erzeugen nur, wenn sich Prompts, Vorlage oder Stil **absichtlich** für alle Fächer ändern:

    .venv/bin/python -m tests.fixtures.faecher_golden_erzeugen
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
ZIEL = HIER / "faecher_golden"
# Fach → Fixture-Dokument seines Profils. Fest hier, damit der Vergleich nicht vom geprüften Code abhängt.
FAECHER = {"mathe": "integral", "physik": "naturwiss", "chemie": "naturwiss", "pos": "programmieren",
           "wmc": "programmieren", "dsai": "programmieren", "dbi": "datenbanken", "nscs": "netzwerk",
           "englisch": "sprachen", "deutsch": "sprachen", "geographie": "wissen", "syp": "wissen", "sonstiges": "wissen",
           "netzwerk": "netzwerk"}   # „netzwerk“: alter Schlüssel, wird beim Laden zu „nscs“

STIL = re.compile(r"<style>.*?</style>", re.S)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _Modell:
    """Fake-KI: merkt sich die Prompts. `beispiele`: der Prompt enthält auch den Beispiel-Patch des Profils."""
    name, beispiele = "fake", True

    def __init__(self):
        self.prompts = []

    def text(self, prompt, bilder):
        self.prompts.append(prompt)
        return "# Heft"


def _arten(knoten, blocktypen: set, pruefarten: set) -> None:
    if isinstance(knoten, dict):
        for name, d in knoten.get("$defs", {}).items():
            for feld, ziel, passt in (("typ", blocktypen, name.endswith("Block")), ("art", pruefarten, name.startswith("Check"))):
                wert = d.get("properties", {}).get(feld, {}).get("const")
                if passt and wert:
                    ziel.add(wert)


def werte(fach: str) -> dict:
    """Alles, was sich an einem Fach nicht ändern darf. Braucht `GENUT_PROJEKTE` in einem Wegwerf-Ordner."""
    from genut.pipeline import Pipeline, fotos_hinzufuegen
    from genut.projekt import Projekt
    from genut.render import renderer
    from genut.schema import Dokument, Patch, ki_schema

    p = Projekt.anlegen("Golden", fach=fach)
    fotos_hinzufuegen(p, [("heft.jpg", (HIER / "integral" / "fotos" / "001.jpg").read_bytes())])
    m = _Modell()
    pl = Pipeline(p, modell=m)
    pl.transkribieren()
    schema = ki_schema(Patch, p.meta().fach)
    bloecke, checks = set(), set()
    _arten(schema, bloecke, checks)
    roh = json.loads((HIER / FAECHER[fach] / "inhalt.json").read_text(encoding="utf-8"))
    roh["projekt"]["fach"] = fach
    sqljs, renderer._sqljs = renderer._sqljs, lambda: "/* sql.js */"   # Inhalt aus node_modules zählt nicht mit
    try:
        seite = renderer.html_bauen(Dokument.model_validate(roh), None, "golden", schema="fach")
    finally:
        renderer._sqljs = sqljs
    return {"abschreiben": _sha(m.prompts[0]), "anreichern": _sha(pl._anreichern_prompt(p.inhalt(), "(Transkripte)", "")),
            "schema": _sha(json.dumps(schema, ensure_ascii=False)), "bloecke": sorted(bloecke), "pruefarten": sorted(checks),
            "seite": _sha(STIL.sub("<style></style>", seite))}


def stil() -> str:
    """Der Stil der Lernseite ohne die Schriften (die kommen aus node_modules)."""
    from genut import farbschemata
    from genut.render.renderer import ASSETS

    return farbschemata.css() + "\n" + (ASSETS / "seite.css").read_text(encoding="utf-8")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["GENUT_PROJEKTE"] = tmp
        golden = {fach: werte(fach) for fach in FAECHER}
    ZIEL.mkdir(exist_ok=True)
    (ZIEL / "golden.json").write_text(json.dumps(golden, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (ZIEL / "stil.css").write_text(stil(), encoding="utf-8")


if __name__ == "__main__":
    main()
