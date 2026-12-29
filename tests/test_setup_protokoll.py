"""Setup-Protokoll v1: `setup.sh --gui` (Feature 015 T004–T008, contracts/setup-protokoll.md; seit 020 ohne KI) mit
Attrappen.

Die erwarteten Zeilenfolgen liegen in `tests/fixtures/setup_ausgabe/protokoll-*.txt`. `setup.ps1 -Gui` prüft der Workflow
„Setup-Skripte“ (`tests/setup_ci/pruefen.py`, Fall 15) mit derselben Reihenfolge der Kennungen.
"""
import re
import shlex
import shutil
import sys
import time
import tomllib

import pytest

from tests.fixtures.setup_attrappen import Lauf, vergleichen

pytestmark = pytest.mark.skipif(sys.platform != "linux" or shutil.which("bash") is None,
                                reason="Attrappen und Vergleichsdateien für Linux")
EREIGNISSE = {"PROTO", "SCHRITT", "FORTSCHRITT", "INFO", "OK", "WARN", "LOG", "FRAGE", "BROWSER", "ENDE"}


@pytest.fixture
def bauen(tmp_path):
    laeufe = []

    def neu(**bauart) -> Lauf:
        laeufe.append(Lauf(tmp_path, **bauart))
        return laeufe[-1]

    yield neu
    for l in laeufe:
        l.ende()


def form_pruefen(zeilen: list[str], code: int) -> None:
    """Was für jede Ausgabe gilt: Kopf, Ende, bekannte Ereignisse, keine Steuerzeichen."""
    assert zeilen[0] == "PROTO\t1"
    assert zeilen[-1].startswith(f"ENDE\t{code}\t") and sum(z.startswith("ENDE\t") for z in zeilen) == 1
    for z in zeilen:
        assert z.split("\t")[0] in EREIGNISSE, z
        assert not re.search(r"[\x00-\x08\x0a-\x1e]", z), repr(z)


def nur(zeilen: list[str], *arten: str) -> list[str]:
    return [z for z in zeilen if z.split("\t")[0] in arten]


def test_erste_einrichtung(bauen):
    l = bauen(venv=False, python=False)
    code, z = l.gui(antworten={"py_holen": ["j"], "jetzt_starten": ["n"]})
    assert code == 0
    form_pruefen(z, 0)
    vergleichen("protokoll-erste.txt", "\n".join(z) + "\n")
    assert l.log("netz.log").split() == ["https://astral.sh/uv/install.sh"]
    assert "-e ." in l.log("uv.log") and "install" not in l.log("pip.log"), "das eben geholte uv installiert, es ist schneller"
    schritte = [zeile.split("\t")[0] for zeile in (l.wurzel / ".werkzeuge/setup-zeiten.txt").read_text(encoding="utf-8").splitlines()]
    assert schritte == ["python", "pakete", "node", "config", "start", "verknuepfungen"]


def test_bestand_laesst_kis_in_ruhe(bauen):
    """Rustam, 2026-12-28: Der Installer installiert nur, die KI richtet man in genUt ein."""
    l = bauen(claude="abgemeldet", ollama=True)
    fremd = l.home / ".local/share/applications/genut-genut.desktop"
    fremd.parent.mkdir(parents=True)
    fremd.write_text("[Desktop Entry]\nPath=/opt/anderes\n", encoding="utf-8")
    code, z = l.gui(antworten={"verknuepfungen_ersetzen": ["j"], "jetzt_starten": ["n"]})
    assert code == 0
    form_pruefen(z, 0)
    vergleichen("protokoll-bestand.txt", "\n".join(z) + "\n")
    assert not l.log("ollama.log") and not l.log("claude.log") and not l.log("netz.log")
    assert "/opt/anderes" not in fremd.read_text(encoding="utf-8")


def test_nur_fragen_zur_installation(bauen):
    code, z = bauen(ollama=True).gui()
    assert code == 0 and [f.split("\t")[1] for f in nur(z, "FRAGE")] == ["jetzt_starten"]
    assert not {s.split("\t")[1] for s in nur(z, "SCHRITT")} & {"claude", "gemini", "lokal", "standard"}
    assert "setup.sh" not in "\n".join(nur(z, "WARN", "INFO"))


@pytest.mark.parametrize("argumente", [("--nur", "gemini"), ("--lokal-modell", "x"), ("--standard", "claude")])
def test_ki_schritte_lehnt_der_fenstermodus_ab(bauen, argumente):
    code, z = bauen().gui(*argumente)
    assert code == 1 and z[-1] == "ENDE\t1\t--gui richtet keine KI ein, das geht in genUt."


@pytest.mark.parametrize("kennung", ["py_holen", "jetzt_starten"])
def test_fenster_zu_beendet_mit_130(bauen, kennung):
    code, z = bauen(venv=False, python=False).gui(antworten={kennung: [None]})
    assert code == 130 and z[-1] == "ENDE\t130\tAbgebrochen"
    assert nur(z, "FRAGE")[-1].split("\t")[1] == kennung


def test_fehler_nennt_den_grund(bauen):
    l = bauen()
    (l.zustand / "pip-kaputt").touch()
    code, z = l.gui()
    assert code == 1
    form_pruefen(z, 1)
    assert "LOG\tERROR: pip-Attrappe kaputt" in z
    assert z[-1] == "ENDE\t1\tpip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge/pip.log)."


def test_scheitert_uv_installiert_pip(bauen):
    l = bauen(venv=False, python=False)
    (l.zustand / "uv-kaputt").touch()
    code, z = l.gui()
    assert code == 0 and "LOG\terror: uv-Attrappe kaputt" in z
    assert "-e ." in l.log("uv.log") and "-e ." in l.log("pip.log")


def test_ohne_uv_bleibt_pip(bauen):
    l = bauen()
    assert l.gui()[0] == 0 and "-e ." in l.log("pip.log") and not l.log("uv.log") and not l.log("netz.log")


def test_ohne_python_abgelehnt(bauen):
    code, z = bauen(venv=False, python=False).gui(antworten={"py_holen": ["n"]})
    assert code == 1 and z[-1].startswith("ENDE\t1\tOhne Python geht es nicht.")


def test_ja_beantwortet_nur_die_umgebung(bauen):
    code, z = bauen(venv=False, python=False).gui("--ja")
    assert code == 0 and [f.split("\t")[1] for f in nur(z, "FRAGE")] == ["jetzt_starten"]


# ---------------------------------------------------------------- Mitgebrachtes Python und Node.js (020 T004)

def _reste(l: Lauf) -> list[str]:
    return [n for n in ("mitgebracht", "mitgebracht.log", "venv-vorher") if (l.wurzel / ".werkzeuge" / n).exists()]


def test_komplett_neu_ohne_netz(bauen):
    l = bauen(venv=False, python=False, node=False)
    l.mitbringen()
    code, z = l.gui()
    assert code == 0, z
    form_pruefen(z, 0)
    vergleichen("protokoll-komplett.txt", "\n".join(z) + "\n")
    assert not l.log("netz.log") and not l.log("pip.log")
    assert (l.wurzel / ".venv/neu").exists() and (l.wurzel / ".werkzeuge/node/bin/node").exists() and not _reste(l)


@pytest.mark.parametrize("vermerk", [True, False])
def test_komplett_ersetzt_die_alte_umgebung(bauen, vermerk):
    l = bauen()
    (l.wurzel / ".venv/alt").touch()
    (l.wurzel / "node_modules").mkdir()
    if vermerk:
        (l.wurzel / "node_modules/.genut-stand").touch()
    (l.wurzel / ".werkzeuge/node/bin").mkdir(parents=True)
    l.mitbringen()
    assert l.gui()[0] == 0
    assert (l.wurzel / ".venv/neu").exists() and not (l.wurzel / ".venv/alt").exists() and not _reste(l)
    assert (l.wurzel / "node_modules").exists() != vermerk, "gelöscht wird nur, was das Setup selbst angelegt hat"


def test_passende_umgebung_bleibt(bauen):
    l = bauen()
    assert l.gui()[0] == 0          # der erste Lauf vermerkt den Stand
    (l.wurzel / ".venv/alt").touch()
    l.mitbringen()
    assert l.gui()[0] == 0
    assert (l.wurzel / ".venv/alt").exists() and not _reste(l)


@pytest.mark.parametrize("stand", [{"arch": "mips"}, {"system": "windows"}, {"pakete": "0"}])
def test_unpassendes_wird_nicht_eingesetzt(bauen, stand):
    l = bauen()
    l.mitbringen(**stand)
    code, z = l.gui()
    assert code == 0 and l.log("pip.log") and not (l.wurzel / ".venv/neu").exists() and not _reste(l)
    assert "WARN\tDas mitgelieferte Python läuft hier nicht. Python und Pakete werden stattdessen geladen." in z


def test_fehler_danach_bringt_die_alte_umgebung_zurueck(bauen):
    l = bauen()
    (l.wurzel / ".venv/alt").touch()
    l.mitbringen()
    (l.wurzel / "versionen/genut.toml").unlink()
    code, z = l.gui()
    assert code == 1 and "versionen/genut.toml fehlt" in z[-1]
    assert (l.wurzel / ".venv/alt").exists() and "venv-vorher" not in _reste(l)


def test_rest_eines_abgeschossenen_laufs(bauen):
    l = bauen()
    (l.wurzel / ".venv/halb").touch()
    (l.wurzel / ".werkzeuge").mkdir()
    shutil.copytree(l.wurzel / ".venv", l.wurzel / ".werkzeuge/venv-vorher", ignore=shutil.ignore_patterns("halb"))
    (l.wurzel / ".werkzeuge/venv-vorher/alt").touch()
    assert l.gui()[0] == 0
    assert (l.wurzel / ".venv/alt").exists() and not (l.wurzel / ".venv/halb").exists() and not _reste(l)


# ---------------------------------------------------------------- Zweisprachig (017 T041)

DEUTSCH = re.compile(r"[äöüßÄÖÜ„]|\b(ist|wird|wurde|nicht|und|oder|starten|Fertig|Verknüpfungen|Konfiguration|schon)\b")


def _app_sprache(l) -> str | None:
    return tomllib.loads((l.wurzel / "config.toml").read_text(encoding="utf-8")).get("app", {}).get("sprache")


def _ohne_pfade(zeilen) -> str:
    return "\n".join(z for z in zeilen if not z.startswith("LOG\t")).replace("<GENUT>", "")   # der Ordner heißt „genUt Übung“


@pytest.mark.parametrize("bauart, antworten", [({"venv": False, "python": False}, {"py_holen": ["j"]}),
                                                ({"node": False}, {"node_holen": ["n"]})])
def test_beide_sprachen_gleiche_schritte(tmp_path, bauart, antworten):
    """Schritte, Kennungen und Vorgaben gleich, nur die Texte sind englisch."""
    laeufe = {}
    for sprache in ("de", "en"):
        (tmp_path / sprache).mkdir()
        l = Lauf(tmp_path / sprache, **bauart)
        try:
            laeufe[sprache] = (*l.gui("--sprache", sprache, antworten=antworten), l)
        finally:
            l.ende()
    (code_de, de, _), (code_en, en, l) = laeufe["de"], laeufe["en"]
    assert code_de == code_en
    form_pruefen(en, code_en)
    felder = {"SCHRITT": 2, "FRAGE": 3, "FORTSCHRITT": 2, "ENDE": 2, "PROTO": 2}
    kern = lambda zeilen: [z.split("\t")[:felder.get(z.split("\t")[0], 1)] for z in zeilen]   # noqa: E731
    assert kern(de) == kern(en)
    assert not DEUTSCH.search(_ohne_pfade(en)), DEUTSCH.search(_ohne_pfade(en))
    if code_en == 0:
        assert en[-1] == "ENDE\t0\tgenUt is set up" and _app_sprache(l) == "en" and _app_sprache(laeufe["de"][2]) == "de"
        assert "keep this window open" in (l.wurzel / "start.sh").read_text(encoding="utf-8")


def test_sprache_im_paket_von_github(bauen):
    """Im Zip und im Installer liegt schon eine config.toml (wie versionen/genut.toml): trotzdem eine neue Installation.
    Am 2026-12-29 hielt das Setup sie für eine alte, und genUt war auf englischen Rechnern deutsch."""
    l = bauen()
    vorlage = (l.wurzel / "versionen" / "genut.toml").read_text(encoding="utf-8")
    (l.wurzel / "config.toml").write_text(vorlage, encoding="utf-8")
    assert l.gui()[0] == 0 and not _app_sprache(l)          # LANG=C: fragt die App den Browser
    assert l.gui("--sprache", "en")[0] == 0 and _app_sprache(l) == "en"


def test_sprache_ohne_schalter(bauen):
    """Kein --sprache: GENUT_SPRACHE vor der Sprache des Systems; LANG=C legt nichts fest, dann fragt die App den Browser."""
    l = bauen()
    assert l.gui()[1][-1] == "ENDE\t0\tgenUt ist eingerichtet" and not _app_sprache(l)
    (l.wurzel / "config.toml").unlink()
    assert l.gui(LANG="en_GB.UTF-8")[1][-1] == "ENDE\t0\tgenUt is set up" and _app_sprache(l) == "en"
    (l.wurzel / "config.toml").unlink()
    assert l.gui(LANG="en_GB.UTF-8", GENUT_SPRACHE="de")[1][-1] == "ENDE\t0\tgenUt ist eingerichtet" and _app_sprache(l) == "de"


def test_bestehende_installation_bleibt_deutsch(bauen):
    """FR: Wer genUt schon hatte, bekommt durch ein englisches Setup kein englisches genUt; eine Wahl bleibt."""
    l = bauen()
    vorlage = re.sub(r"\[app\]\nsprache = .*\n", "", (l.wurzel / "versionen/genut.toml").read_text(encoding="utf-8"))   # wie bis 0.4.14
    assert "sprache" not in vorlage
    (l.wurzel / "config.toml").write_text(vorlage, encoding="utf-8")
    assert l.gui("--sprache", "en")[0] == 0 and _app_sprache(l) == "de"
    (l.wurzel / "config.toml").write_text(vorlage + '\n[app]\nsprache = "en"\n', encoding="utf-8")
    assert l.gui("--sprache", "de")[0] == 0 and _app_sprache(l) == "en"


def test_terminal_auf_englisch(bauen):
    code, aus = bauen().terminal("--sprache=en", antworten="n\n", GENUT_SPRACHE="de")
    assert code == 0 and "Start genUt now? [Y/n]" in aus
    assert "genUt is set up." in aus and not DEUTSCH.search(aus.replace("<GENUT>", "")), aus


def test_gestartetes_genut_bekommt_die_sprache_nicht(bauen):
    """GENUT_SPRACHE ginge dem Umschalter in den Einstellungen vor. `y` gilt als Ja."""
    l = bauen()
    py = l.wurzel / ".venv/bin/python"   # nie wirklich starten
    py.write_text(py.read_text(encoding="utf-8").replace("#!/bin/sh\n", f"""#!/bin/sh
if [ "$*" = "-m genut fenster" ]; then echo "fenster sprache=$GENUT_SPRACHE" >> {shlex.quote(str(l.zustand))}/start.log; exit 0; fi
""", 1), encoding="utf-8")
    assert l.gui("--sprache", "en", antworten={"jetzt_starten": ["y"]})[0] == 0
    ende = time.monotonic() + 10
    while time.monotonic() < ende and not l.log("start.log"):
        time.sleep(0.05)
    assert l.log("start.log").strip() == "fenster sprache="


def test_unbekannte_sprache(bauen):
    code, aus = bauen().ohne_terminal("--sprache", "fr")
    assert code == 1 and "--sprache accepts de and en" in aus
