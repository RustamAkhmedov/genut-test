"""Setup-Protokoll v1: `setup.sh --gui` (Feature 015 T004–T008, contracts/setup-protokoll.md) mit Attrappen.

Die erwarteten Zeilenfolgen liegen in `tests/fixtures/setup_ausgabe/protokoll-*.txt`. `setup.ps1 -Gui` prüft der Workflow
„Setup-Skripte“ (`tests/setup_ci/pruefen.py`, Fall 15) mit derselben Reihenfolge der Kennungen.
"""
import re
import shutil
import sys
import time

import pytest

from tests.fixtures.setup_attrappen import GUT, SCHLECHT, Lauf, vergleichen

pytestmark = pytest.mark.skipif(sys.platform != "linux" or shutil.which("bash") is None,
                                reason="Attrappen und Vergleichsdateien für Linux")
EREIGNISSE = {"PROTO", "SCHRITT", "FORTSCHRITT", "INFO", "OK", "WARN", "LOG", "FRAGE", "EINGABE", "WAHL", "BROWSER", "LINK",
              "WARTEN", "WARTEN_ENDE", "ENDE"}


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


def ohne_link(zeilen: list[str]) -> str:
    """Die Adresse der Anmeldung kommt je nach Tempo der Attrappe oder gar nicht."""
    return "\n".join(z for z in zeilen if "claude.ai/oauth" not in z) + "\n"


def test_erste_einrichtung(bauen):
    l = bauen(venv=False, python=False)
    code, z = l.gui(antworten={"py_holen": ["j"], "claude_installieren": ["j"], "claude_anmelden": ["j"],
                               "gemini_schluessel": [SCHLECHT, GUT], "standard_ki": ["2"], "jetzt_starten": ["n"]})
    assert code == 0
    form_pruefen(z, 0)
    vergleichen("protokoll-erste.txt", ohne_link(z))
    assert "TERMINAL" not in l.log("claude.log") and "claude auth login --claudeai" in l.log("claude.log")
    assert (l.wurzel / "config.toml").read_text(encoding="utf-8").count('standard = "gemini"') == 1
    assert not (l.wurzel / ".werkzeuge" / "anmeldung").exists()
    assert not l.log("browser.log"), "Browser öffnet der Installer bzw. claude selbst"


def test_bestand_mit_lokalem_modell(bauen):
    l = bauen(claude="abgemeldet", ollama=True)
    (l.zustand / "ollama-laeuft").touch()
    fremd = l.home / ".local/share/applications/genut-genut.desktop"
    fremd.parent.mkdir(parents=True)
    fremd.write_text("[Desktop Entry]\nPath=/opt/anderes\n", encoding="utf-8")
    code, z = l.gui(antworten={"claude_anmelden": ["n"], "lokal_einrichten": ["j"], "lokal_modell": ["2"],
                               "verknuepfungen_ersetzen": ["j"], "jetzt_starten": ["n"]})
    assert code == 0
    form_pruefen(z, 0)
    vergleichen("protokoll-bestand.txt", ohne_link(z))
    assert "pull qwen3-vl:8b" in l.log("ollama.log")
    assert "/opt/anderes" not in fremd.read_text(encoding="utf-8")


def test_alles_standard_ist_wie_ueberspringen(bauen):
    """Leere Antworten: nichts wird installiert, das Setup läuft durch."""
    l = bauen()
    code, z = l.gui(antworten={"jetzt_starten": ["n"]})
    assert code == 0
    form_pruefen(z, 0)
    assert [f.split("\t")[1] for f in nur(z, "FRAGE", "EINGABE", "WAHL")] == [
        "claude_installieren", "gemini_schluessel", "lokal_einrichten", "jetzt_starten"]
    assert not l.log("netz.log")
    assert "setup.sh" not in "\n".join(nur(z, "WARN", "INFO"))


def test_gleiche_wirkung_wie_im_terminal(bauen, tmp_path_factory):
    """Regel 3: gleiche Dateien und gleiches Manifest wie bei denselben Antworten am Terminal."""
    a = bauen()
    a.gui(antworten={"claude_installieren": ["j"], "claude_anmelden": ["j"], "gemini_schluessel": [GUT], "jetzt_starten": ["n"]})
    b = Lauf(tmp_path_factory.mktemp("terminal"))
    try:
        b.terminal(antworten=f"j\nj\nn\n{GUT}\nn\n\nn\n")
    finally:
        b.ende()

    def stand(l: Lauf) -> dict:
        w = l.wurzel
        text = {n: l.normal((w / n).read_text(encoding="utf-8")).replace(str(l.port), "<PORT>")
                for n in ("config.toml", ".env", "start.sh", ".werkzeuge/installation.tsv", ".werkzeuge/fenster/pfad.txt")}
        text[".werkzeuge/installation.tsv"] = re.sub(r"geaendert\t\S+", "", text[".werkzeuge/installation.tsv"])
        text["baum"] = sorted(p.relative_to(w).as_posix() for p in w.rglob("*") if "__pycache__" not in p.parts)
        return text

    assert stand(a) == stand(b)


def test_schluessel_nur_in_env(bauen):
    """SC-008: Der Schlüssel steht in keiner Zeile und in keiner Datei außer `.env`."""
    l = bauen()
    code, z = l.gui(antworten={"gemini_schluessel": [SCHLECHT, GUT], "jetzt_starten": ["n"]})
    assert code == 0 and "OK\tSchlüssel funktioniert" in "\n".join(z)
    for marke in (GUT, SCHLECHT):
        assert marke not in "\n".join(z)
        funde = [p.relative_to(l.tmp).as_posix() for p in l.tmp.rglob("*")
                 if p.is_file() and not p.is_symlink() and marke.encode() in p.read_bytes()]
        assert funde == (["genUt Übung/.env"] if marke == GUT else [])


def test_ungeprueft_speichern(bauen):
    l = bauen(netz=False)
    code, z = l.gui(antworten={"gemini_schluessel": [GUT], "gemini_ungeprueft": ["j"], "jetzt_starten": ["n"]})
    assert code == 0 and "FRAGE\tgemini_ungeprueft\tn\tSchlüssel trotzdem ungeprüft speichern?" in z
    assert GUT in (l.wurzel / ".env").read_text(encoding="utf-8")


@pytest.mark.parametrize("kennung", ["claude_installieren", "gemini_schluessel", "jetzt_starten"])
def test_fenster_zu_beendet_mit_130(bauen, kennung):
    code, z = bauen().gui(antworten={kennung: [None]})
    assert code == 130 and z[-1] == "ENDE\t130\tAbgebrochen"
    assert nur(z, "FRAGE", "EINGABE", "WAHL")[-1].split("\t")[1] == kennung


def test_fehler_nennt_den_grund(bauen):
    l = bauen()
    (l.zustand / "pip-kaputt").touch()
    code, z = l.gui()
    assert code == 1
    form_pruefen(z, 1)
    assert "LOG\tERROR: pip-Attrappe kaputt" in z
    assert z[-1] == "ENDE\t1\tpip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge/pip.log)."


def test_ohne_python_abgelehnt(bauen):
    code, z = bauen(venv=False, python=False).gui(antworten={"py_holen": ["n"]})
    assert code == 1 and z[-1].startswith("ENDE\t1\tOhne Python geht es nicht.")


def test_ja_beantwortet_nur_die_umgebung(bauen):
    code, z = bauen(venv=False, python=False).gui("--ja", antworten={"jetzt_starten": ["n"]})
    kennungen = [f.split("\t")[1] for f in nur(z, "FRAGE")]
    assert code == 0 and "py_holen" not in kennungen and "claude_installieren" in kennungen


# ---------------------------------------------------------------- Anmeldung bei Claude (T007)

def _haengt(l: Lauf) -> None:
    (l.zustand / "claude-haengt").touch()


def _lebt(l: Lauf) -> bool:
    from pathlib import Path

    stat = Path(f"/proc/{l.log('claude.pid').strip()}/stat")
    return stat.exists() and stat.read_text().split()[2] != "Z"


def test_anmeldung_abbrechen(bauen):
    l = bauen(claude="abgemeldet")
    _haengt(l)

    def bei(f, senden):
        if f[0] == "LINK" and "oauth" in f[1]:
            assert _lebt(l)
            senden("abbruch")

    # auf WARTEN_ENDE darf dann kein „ok“ mehr kommen
    code, z = l.gui(antworten={"claude_anmelden": ["j"], "jetzt_starten": ["n"]}, bei=bei)
    text = "\n".join(z)
    assert code == 0 or "Abgebrochen" in z[-1]
    assert "WARTEN\tclaude_anmelden\t300\tMelde dich im Browser bei Claude an." in z
    assert "LINK\thttps://claude.ai/oauth/authorize?z-test\tKein Browser aufgegangen? Anmeldeseite öffnen" in z
    assert "WARN\tClaude ist noch nicht angemeldet." in text and not _lebt(l)


def test_anmeldung_mit_code(bauen):
    l = bauen(claude="abgemeldet")
    _haengt(l)

    def bei(f, senden):
        if f[0] == "LINK" and "oauth" in f[1]:
            senden("code falsch; rm -rf /")   # wird abgewiesen, bevor claude ihn sieht
            senden("code 12ab#34cd")

    code, z = l.gui(antworten={"claude_anmelden": ["j"], "jetzt_starten": ["n"]}, bei=bei)
    assert code == 0 and "WARN\tDieser Code ist ungültig." in z and "OK\tClaude ist angemeldet und bereit" in z
    assert "code 12ab#34cd" in l.log("claude.log") and "rm -rf" not in l.log("claude.log")
    assert "12ab#34cd" not in "\n".join(z)


def test_anmeldung_anderswo_erkannt(bauen):
    """Meldet sich jemand in einem anderen Fenster an, endet das Warten über `claude auth status`."""
    l = bauen(claude="abgemeldet")
    _haengt(l)
    code, z = l.gui(antworten={"claude_anmelden": ["j"], "jetzt_starten": ["n"]},
                    bei=lambda f, s: (l.zustand / "claude-angemeldet").touch() if f[0] == "LINK" else None)
    assert code == 0 and "OK\tClaude ist angemeldet und bereit" in z and not _lebt(l)


def test_fenster_zu_beim_warten(bauen):
    l = bauen(claude="abgemeldet")
    _haengt(l)
    beginn = []

    def bei(f, senden):
        if f[0] == "LINK" and "oauth" in f[1]:
            beginn.append(time.monotonic())
            senden(None)

    code, z = l.gui(antworten={"claude_anmelden": ["j"]}, bei=bei)
    assert code == 130 and z[-1] == "ENDE\t130\tAbgebrochen" and time.monotonic() - beginn[0] < 5
    assert not _lebt(l) and not (l.wurzel / ".werkzeuge" / "anmeldung").exists()


# ---------------------------------------------------------------- KI-Liste und Texte aus einer Quelle (T008)

def test_hinweise_und_reihenfolge_aus_der_quelle(bauen):
    l = bauen()
    quelle = l.wurzel / "genut" / "hinweise.py"
    with open(quelle, "a", encoding="utf-8") as f:
        f.write('\n_alle = alle\n\n\ndef alle():\n    return {k: v.model_copy(update={"kurz": f"Satz zu {k}"}) if hasattr(v, "model_copy")'
                ' else __import__("dataclasses").replace(v, kurz=f"Satz zu {k}") for k, v in _alle().items()}\n')
    vorlage = l.wurzel / "versionen" / "genut.toml"
    vorlage.write_text(vorlage.read_text(encoding="utf-8").replace('["claude_code", "gemini", "ollama"]', '["gemini", "claude_code"]'),
                       encoding="utf-8")
    code, z = l.gui(antworten={"jetzt_starten": ["n"]})
    assert code == 0
    assert [s.split("\t")[1] for s in nur(z, "SCHRITT") if s.split("\t")[1] in ("claude", "gemini", "lokal")] == ["gemini", "claude"]
    assert sum(x.startswith("INFO\tSatz zu ") for x in z) == 2
