"""Was „✓ geprüft“ bedeutet (specs/018-finetuning, User Story 1): nur Nachgerechnetes trägt den Haken."""
import pytest

from genut.pruefer import elemente, pruefe
from genut.render.nachweis import belegt, nachweis
from genut.render.renderer import html_bauen
from genut.schema import Dokument
from tests.conftest import FIX

GRAPH = {"x_min": -3, "x_max": 3, "funktionen": [{"ausdruck": "x**2", "label": "f"}], "parameter": []}
CHECK = {"art": "gleich", "ausdruck": "1+1", "erwartet": "2"}


def _aufgabe(id_, check=None, bloecke=()):
    return {"id": id_, "art": "probe", "quelle": "ki", "thema_id": "t-1", "titel": id_, "angabe_md": "Rechne.",
            "schritte": [{"titel": "S", "quelle": "ki", "bloecke": list(bloecke)}], "ergebnis": {"md": "2", "check": check}}


@pytest.fixture(scope="module")
def doc():
    d = Dokument.model_validate({
        "projekt": {"titel": "T", "fach": "mathe"},
        "themen": [{"id": "t-1", "titel": "A", "quelle": "foto", "bloecke": [
            {"id": "b-formel", "typ": "formel", "quelle": "foto", "titel": "F", "tex": "x^2", "graph": GRAPH},
            {"id": "b-graph", "typ": "graph", "quelle": "foto", "titel": "G", "graph": GRAPH},
            {"id": "b-kaputt", "typ": "formel", "quelle": "foto", "titel": "K", "tex": "x^2",
             "graph": {**GRAPH, "funktionen": [{"ausdruck": "log(x-9)"}]}},
            {"id": "b-sql", "typ": "sql", "quelle": "foto", "titel": "Q", "schema_sql": "CREATE TABLE a(x); INSERT INTO a VALUES (1);",
             "abfrage": "SELECT x FROM a"},
            {"id": "b-reaktion", "typ": "reaktion", "quelle": "foto", "gleichung": "2H2 + O2 -> 2H2O"},
            {"id": "b-text", "typ": "text", "quelle": "foto", "md": "Text"}]}],
        "aufgaben": [_aufgabe("a-check", CHECK),
                     _aufgabe("a-graph", None, [{"id": "b-s", "typ": "graph", "quelle": "ki", "titel": "S", "graph": GRAPH}])],
        "karten": [],
        "quiz": [{"id": f"q-{n}", "thema_id": "t-1", "quelle": "foto", "art": "wahrfalsch", "frage_md": f"Frage {n}", "wahr": True,
                  "erklaerung_md": "E", "check": c} for n, c in (("check", CHECK), ("ohne", None))]})
    pruefe(d, set(elemente(d)))
    return d


def test_nachweis_je_element(doc):
    el = elemente(doc)
    assert {i: nachweis(e) for i, e in el.items() if i != "b-s"} == {
        "b-formel": "graph", "b-graph": "graph", "b-kaputt": "", "b-sql": "sql", "b-reaktion": "gerechnet", "b-text": "",
        "a-check": "gerechnet", "a-graph": "", "q-check": "gerechnet", "q-ohne": ""}
    assert el["a-graph"].pruefung.status == "ok"     # der Status bleibt, nur seine Bedeutung wird genannt


def _teil(html, id_):
    return html.split(f'id="el-{id_}"', 1)[1].split(' id="el-', 1)[0]


def test_zeichen_auf_der_seite(doc):
    h = html_bauen(doc, None, "t")
    for id_ in ("b-formel", "b-graph"):
        assert "Graph geprüft" in _teil(h, id_) and "✓" not in _teil(h, id_)
    assert "Ob die Formel stimmt" in _teil(h, "b-formel") and "Ob er zur Aufgabe passt" in _teil(h, "b-graph")
    assert "Graph geprüft" not in _teil(h, "b-kaputt") and "Konnte nicht bestätigt werden" in _teil(h, "b-kaputt")
    assert "SQL ausgeführt" in _teil(h, "b-sql") and "✓" not in _teil(h, "b-sql")
    assert "✓ geprüft" in _teil(h, "b-reaktion")
    assert "✓ geprüft" in _teil(h, "a-check") and "✓ geprüft" not in _teil(h, "a-graph")


def test_legende_nennt_nur_was_vorkommt(doc):
    legende = html_bauen(doc, None, "t").split('class="legende"', 1)[1].split("</p>")[0]
    assert "Graph geprüft" in legende and "SQL ausgeführt" in legende
    ohne = doc.model_copy(deep=True)
    ohne.themen[0].bloecke = [b for b in ohne.themen[0].bloecke if b.typ in ("text", "reaktion")]
    legende = html_bauen(ohne, None, "t").split('class="legende"', 1)[1].split("</p>")[0]
    assert "Graph geprüft" not in legende and "SQL ausgeführt" not in legende and "✓ geprüft" in legende


def test_alte_seite_ohne_neue_pruefung(doc):
    """Eine gespeicherte inhalt.json mit Status „ok“ bekommt beim Bauen die richtigen Zeichen, ohne Prüfer und ohne KI."""
    alt = Dokument.model_validate_json(doc.model_dump_json())
    assert html_bauen(alt, None, "t") == html_bauen(doc, None, "t")


def test_zaehler(doc):
    erg = {i: e.pruefung for i, e in elemente(doc).items() if e.pruefung}
    assert belegt(doc, erg) == {"gerechnet": 3, "graph": 2, "sql": 1}


def test_fragen_im_lernraum(doc):
    pytest.importorskip("genut.funktionen.lernraum")
    from genut.funktionen.lernraum.fragen import _abzeichen

    q = {f.id: f for f in doc.quiz}
    assert "✓ geprüft" in _abzeichen(q["q-check"]) and _abzeichen(q["q-ohne"]) == ""


def test_fixture_formel_mit_graph_ohne_haken():
    d = Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8"))
    pruefe(d, set(elemente(d)), FIX / "fotos")
    h = html_bauen(d, FIX / "fotos", "integral")
    assert "Graph geprüft" in _teil(h, "b-00000003") and "✓ geprüft" not in _teil(h, "b-00000003")
