"""Setup-Skripte (setup.sh, setup.ps1, setup.bat): Syntax, Schalter, keine alten Versionsnamen, --hilfe ohne Seiteneffekte."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
SH = WURZEL / "setup.sh"
PS1 = WURZEL / "setup.ps1"
BAT = WURZEL / "setup.bat"
ALTE_VERSIONEN = ("versionen/claude.toml", "versionen/gemini.toml", "versionen/lokal.toml")


def lesen(pfad: Path) -> str:
    return pfad.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("pfad", [SH, PS1, BAT])
def test_skript_existiert(pfad):
    assert pfad.is_file(), f"{pfad.name} fehlt"


@pytest.mark.parametrize("pfad", [SH, PS1, BAT])
def test_keine_alten_versionsdateien(pfad):
    text = lesen(pfad)
    for alt in ALTE_VERSIONEN:
        assert alt not in text, f"{pfad.name} verweist noch auf {alt}"


@pytest.mark.parametrize(
    "pfad, schalter",
    [
        (SH, ("--nur", "--standard")),
        (PS1, ("-Nur", "-Standard")),
        (BAT, ("-Nur", "-Standard")),
    ],
)
def test_schalter_bekannt(pfad, schalter):
    text = lesen(pfad)
    for s in schalter:
        assert s in text, f"{pfad.name} kennt {s} nicht"


def test_setup_sh_hilfe_kennt_alle_schalter():
    text = lesen(SH)
    assert "--hilfe" in text and "--nur" in text and "--standard" in text


def test_setup_ps1_hilfe_kennt_alle_schalter():
    text = lesen(PS1)
    assert "-Hilfe" in text and "-Nur" in text and "-Standard" in text


def test_setup_bat_reicht_argumente_weiter():
    text = lesen(BAT)
    assert "setup.ps1" in text and "%*" in text
    rem_zeilen = [z for z in text.splitlines() if z.lower().startswith("rem")]
    rem_text = "\n".join(rem_zeilen)
    assert "-Nur" in rem_text and "-Standard" in rem_text


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_setup_sh_syntax_ok():
    ergebnis = subprocess.run(["bash", "-n", str(SH)], capture_output=True, text=True, encoding="utf-8")
    assert ergebnis.returncode == 0, ergebnis.stderr


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="pwsh nicht installiert")
def test_setup_ps1_parst_ohne_fehler():
    pfad = str(PS1).replace("'", "''")
    befehl = (
        "$fehler = $null; $t = $null; "
        "[System.Management.Automation.Language.Parser]::ParseFile("
        f"'{pfad}', [ref]$t, [ref]$fehler) | Out-Null; "
        "if ($fehler) { $fehler | ForEach-Object { $_.Message }; exit 1 }"
    )
    ergebnis = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", befehl], capture_output=True, text=True, encoding="utf-8"
    )
    assert ergebnis.returncode == 0, ergebnis.stdout + ergebnis.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_setup_sh_hilfe_legt_nichts_an(tmp_path):
    kopie = tmp_path / "setup.sh"
    shutil.copy(SH, kopie)
    vorher = {p.relative_to(tmp_path) for p in tmp_path.rglob("*")}

    ergebnis = subprocess.run(
        ["bash", str(kopie), "--hilfe"], capture_output=True, text=True, encoding="utf-8", cwd=tmp_path
    )

    assert ergebnis.returncode == 0, ergebnis.stderr
    assert "--nur" in ergebnis.stdout and "--standard" in ergebnis.stdout
    nachher = {p.relative_to(tmp_path) for p in tmp_path.rglob("*")}
    assert nachher == vorher, f"--hilfe hat Dateien angelegt: {sorted(nachher - vorher)}"


def test_setup_sh_klammert_variablen_vor_sonderzeichen():
    """Die Bash 3.2 von macOS zählt das erste Byte eines folgenden Nicht-ASCII-Zeichens (z. B. “ oder …) zum
    Variablennamen: "„$X“" bricht mit „unbound variable“ ab. Dort muss ${X} stehen."""
    text = (Path(__file__).resolve().parent.parent / "setup.sh").read_text(encoding="utf-8")
    funde = [f"Zeile {n}: {m.group(0)}" for n, zeile in enumerate(text.splitlines(), 1)
             for m in re.finditer(r"\$[A-Za-z_][A-Za-z0-9_]*(?=[^\x00-\x7f])", zeile)]
    assert not funde, funde


def test_setup_skripte_zeigen_den_kurzen_hinweis_zu_claude_und_gemini():
    """010 T040 / FR-051: die Sätze kommen aus `python -m genut ki hinweis` (genut/hinweise.py), nicht aus den Skripten."""
    sh = SH.read_text(encoding="utf-8")
    ps1 = PS1.read_text(encoding="utf-8")
    assert "kurz_zeigen claude_code" in sh and "kurz_zeigen gemini" in sh
    assert "ki hinweis" in sh
    assert 'KiKurz "claude_code"' in ps1 and 'KiKurz "gemini"' in ps1
    assert "ki hinweis --json" in ps1
    for text in (sh, ps1):   # keine eigenen Texte zu Alter und Training in den Skripten
        assert "Mindestalter" not in text


# ---------------------------------------------------------------- Deinstallation (011 T009)
DSH = WURZEL / "deinstallieren.sh"
DPS1 = WURZEL / "deinstallieren.ps1"
DBAT = WURZEL / "deinstallieren.bat"
D_ABSCHNITTE = ("== Entfernt ==", "== Nicht entfernt ==", "== Deine Projekte ==",
                "== Programme, die genUt genutzt hat ==", "== Schlüssel und Browserdaten ==")
D_PFLICHT = ("Andere Programme können es ebenfalls nutzen.", "genUt hat es nicht entfernt.",
             "Widerrufe deine API-Schlüssel beim Anbieter, wenn du sie nicht mehr brauchst.")


@pytest.mark.parametrize("pfad", [DSH, DPS1, DBAT])
def test_deinstallieren_existiert(pfad):
    assert pfad.is_file(), f"{pfad.name} fehlt"


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_deinstallieren_sh_syntax_ok():
    ergebnis = subprocess.run(["bash", "-n", str(DSH)], capture_output=True, text=True, encoding="utf-8")
    assert ergebnis.returncode == 0, ergebnis.stderr


def test_deinstallieren_sh_ist_ausfuehrbar():
    """Git-Modus 755, damit ./deinstallieren.sh nach dem Entpacken/Klonen direkt läuft."""
    ergebnis = subprocess.run(["git", "ls-files", "-s", "deinstallieren.sh"], cwd=WURZEL, capture_output=True,
                              text=True, encoding="utf-8")
    if not ergebnis.stdout.strip():
        pytest.skip("deinstallieren.sh noch nicht in Git (oder kein Git-Arbeitsordner)")
    assert ergebnis.stdout.split()[0] == "100755"


def test_deinstallieren_sh_klammert_variablen_vor_sonderzeichen():
    """Wie bei setup.sh: Bash 3.2 (macOS) zählt das erste Byte eines Nicht-ASCII-Zeichens zum Variablennamen."""
    text = DSH.read_text(encoding="utf-8")
    funde = [f"Zeile {n}: {m.group(0)}" for n, zeile in enumerate(text.splitlines(), 1)
             for m in re.finditer(r"\$[A-Za-z_][A-Za-z0-9_]*(?=[^\x00-\x7f])", zeile)]
    assert not funde, funde


def test_deinstallieren_sh_nur_bash_32():
    """Keine Bash-4-Mittel (macOS hat /bin/bash 3.2)."""
    text = "\n".join(z for z in DSH.read_text(encoding="utf-8").splitlines() if not z.lstrip().startswith("#"))
    for verboten in ("declare -A", "local -A", "mapfile", "readarray", ",,}", "^^}", "&>>", "|&"):
        assert verboten not in text, verboten
    assert text.rstrip().splitlines()[-1] == 'main "$@"; exit $?'


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="pwsh nicht installiert")
def test_deinstallieren_ps1_parst_ohne_fehler():
    pfad = str(DPS1).replace("'", "''")
    befehl = (
        "$fehler = $null; $t = $null; "
        "[System.Management.Automation.Language.Parser]::ParseFile("
        f"'{pfad}', [ref]$t, [ref]$fehler) | Out-Null; "
        "if ($fehler) { $fehler | ForEach-Object { $_.Message }; exit 1 }"
    )
    ergebnis = subprocess.run(["pwsh", "-NoProfile", "-Command", befehl], capture_output=True, text=True,
                              encoding="utf-8")
    assert ergebnis.returncode == 0, ergebnis.stdout + ergebnis.stderr


def test_deinstallieren_ps1_utf8_mit_bom():
    assert DPS1.read_bytes().startswith(b"\xef\xbb\xbf"), "Windows PowerShell 5.1 liest UTF-8 nur mit BOM richtig"
    assert SH.read_bytes()[:3] != b"\xef\xbb\xbf" and DSH.read_bytes()[:3] != b"\xef\xbb\xbf"


def test_deinstallieren_ps1_ohne_typografische_anfuehrungszeichen_im_code():
    """PowerShell hält „ “ ” ‚ ‘ ’ für normale Anführungszeichen: in Zeichenketten beenden sie die Zeichenkette."""
    funde = []
    for n, zeile in enumerate(lesen(DPS1).splitlines(), 1):
        if zeile.lstrip().startswith("#"):
            continue
        if any(c in zeile for c in "„“”‚‘’"):
            funde.append(f"Zeile {n}: {zeile.strip()}")
    assert not funde, funde


def test_deinstallieren_bat_eine_befehlszeile():
    """cmd liest .bat-Dateien zeilenweise nach; die Datei ist beim Weiterlesen schon gelöscht (research R6)."""
    roh = DBAT.read_bytes()
    assert b"\r\n" in roh and roh.endswith(b"\r\n"), "CRLF"
    zeilen = [z for z in roh.decode("ascii").split("\r\n") if z.strip()]
    befehle = [z for z in zeilen if not z.lower().lstrip("@").startswith("rem")]
    assert len(befehle) == 1, befehle
    zeile = befehle[0]
    assert zeilen[-1] == zeile, "nach der Befehlszeile steht nichts mehr"
    for teil in ('cd /d "%USERPROFILE%"', "%TEMP%", "-Wurzel", "%*", "-ExecutionPolicy Bypass"):
        assert teil in zeile, teil
    # Die Batchdatei ist beim Weiterlesen schon gelöscht: `(goto) 2>nul` beendet sie mitten in der Zeile, die
    # Exit-Codes des Skripts (0–3) gibt eine if-errorlevel-Kette weiter, ohne dass cmd noch aus der Datei liest
    assert zeile.count("(goto) 2>nul") == 4
    for code in (0, 1, 2, 3):
        assert f"cmd /c exit {code}" in zeile, code
    assert "& exit /b" not in zeile


@pytest.mark.parametrize("pfad", [DSH, DPS1])
def test_deinstallieren_abschnitte_und_pflichtsaetze(pfad):
    text = lesen(pfad)
    for satz in D_ABSCHNITTE + D_PFLICHT:
        assert satz in text, f"{pfad.name}: {satz}"


def test_deinstallieren_gleiche_quellen():
    """Beide Skripte nennen dieselben Anleitungen der Anbieter (research R12)."""
    muster = re.compile(r"https://[A-Za-z0-9./_-]+[A-Za-z0-9/_-]")
    sh = set(muster.findall(lesen(DSH)))
    ps1 = set(muster.findall(lesen(DPS1)))
    assert sh == ps1, (sh ^ ps1)
    for url in ("https://code.claude.com/docs/en/setup", "https://docs.astral.sh/uv/getting-started/installation/",
                "https://docs.ollama.com/linux", "https://docs.ollama.com/macos", "https://docs.ollama.com/windows",
                "https://aistudio.google.com/apikey"):
        assert url in sh, url


@pytest.mark.parametrize("pfad", [DSH, DPS1, DBAT])
def test_deinstallieren_laedt_nichts(pfad):
    """FR-002: nichts aus dem Internet (URLs im Anleitungstext sind erlaubt)."""
    text = lesen(pfad)
    for befehl in (r"\bcurl\b", r"\bwget\b", r"Invoke-WebRequest", r"Invoke-RestMethod", r"\birm\b", r"\biwr\b",
                   r"Start-BitsTransfer"):
        assert not re.search(befehl, text, re.IGNORECASE), f"{pfad.name}: {befehl}"


def test_deinstallieren_im_oeffentlichen_spiegel():
    """deinstallieren.* gehören zur App (öffentlich), tests/setup_ci/ bleibt privat."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("oeffentlich_test", WURZEL / "werkzeuge" / "oeffentlich.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    for datei in ("deinstallieren.sh", "deinstallieren.ps1", "deinstallieren.bat",
                  "genut/funktionen/deinstallation/sicherung.py"):
        assert not any(datei == p or (p.endswith("/") and datei.startswith(p)) for p in modul.PRIVAT), datei
    assert "tests/setup_ci/" in modul.PRIVAT


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_deinstallieren_sh_hilfe_aendert_nichts(tmp_path):
    kopie = tmp_path / "deinstallieren.sh"
    shutil.copy(DSH, kopie)
    vorher = {p.relative_to(tmp_path) for p in tmp_path.rglob("*")}
    ergebnis = subprocess.run(["bash", str(kopie), "--hilfe"], capture_output=True, text=True, encoding="utf-8",
                              cwd=tmp_path)
    assert ergebnis.returncode == 0 and "--projekte" in ergebnis.stdout
    assert {p.relative_to(tmp_path) for p in tmp_path.rglob("*")} == vorher


# ---------------------------------------------------------------- Manifest im Setup (011 T012/T013)
def _funktion_aus_sh(name: str) -> str:
    """Holt eine Bash-Funktion samt führenden Kommentaren aus setup.sh (Beginn `name() {`, Ende `}` in Spalte 0)."""
    text = SH.read_text(encoding="utf-8")
    treffer = re.search(rf"^{name}\(\) \{{.*?^\}}\n", text, re.S | re.M)
    assert treffer, f"{name}() fehlt in setup.sh"
    return treffer.group(0)


def _manifest_aufruf(wurzel: Path, *aufrufe: list[str]) -> subprocess.CompletedProcess:
    """Lädt `manifest_eintrag` aus setup.sh isoliert (mit `set -euo pipefail` wie das Setup) und ruft es auf."""
    skript = "set -euo pipefail\nWURZEL=" + "'" + str(wurzel) + "'\ncd \"$WURZEL\"\n"
    skript += "warn() { echo \"WARN $*\" >&2; }\n" + _funktion_aus_sh("manifest_eintrag")
    for a in aufrufe:
        skript += "manifest_eintrag " + " ".join("'" + x.replace("'", "'\\''") + "'" for x in a) + "\n"
    skript += "echo fertig\n"
    return subprocess.run(["bash", "-c", skript], capture_output=True, text=True, encoding="utf-8")


@pytest.fixture
def wurzel_mit_pyproject(tmp_path):
    shutil.copy(WURZEL / "pyproject.toml", tmp_path / "pyproject.toml")
    return tmp_path


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_setup_sh_manifest_eintrag_ohne_duplikat(wurzel_mit_pyproject, monkeypatch):
    from genut import config, installation

    w = wurzel_mit_pyproject
    gleich = ["fremd", "nie", "claude", "/home/lea/.local/bin/claude"]
    e = _manifest_aufruf(w, gleich, ["ordner", "genut", "."], gleich)
    assert e.returncode == 0 and "fertig" in e.stdout, e.stderr
    roh = (w / ".werkzeuge" / "installation.tsv").read_bytes()
    assert not roh.startswith(b"\xef\xbb\xbf") and b"\r" not in roh
    zeilen = roh.decode("utf-8").splitlines()
    assert zeilen[0] == installation.KOPF
    assert zeilen[1] == "format\t1"
    assert zeilen[2] == f"version\t{installation.genut_version()}"
    assert re.fullmatch(r"geaendert\t20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d", zeilen[3])
    assert zeilen[4:] == ["eintrag\tfremd\tnie\tclaude\t/home/lea/.local/bin/claude", "eintrag\tordner\tgenut\t."]
    assert not (w / ".werkzeuge" / "installation.tsv.neu").exists()
    monkeypatch.setattr(config, "WURZEL", w)          # …und mit genut.installation lesbar
    m = installation.lesen()
    assert m.format == 1 and not m.format_unbekannt
    assert m.eintraege == [("fremd", "nie", "claude", "/home/lea/.local/bin/claude"), ("ordner", "genut", ".")]


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_setup_sh_manifest_eintrag_zusammen_mit_python(wurzel_mit_pyproject, monkeypatch):
    """Bash und `genut.installation.eintragen` ergänzen dieselbe Datei, keine Zeile geht verloren."""
    from genut import config, installation

    w = wurzel_mit_pyproject
    monkeypatch.setattr(config, "WURZEL", w)
    assert _manifest_aufruf(w, ["fremd", "nie", "uv", "/h/.local/bin/uv"]).returncode == 0
    assert installation.eintragen("fremd", "nie", "claude", "/h/.local/bin/claude")
    assert _manifest_aufruf(w, ["startbefehl", "genut", "start.sh"], ["fremd", "nie", "uv", "/h/.local/bin/uv"]).returncode == 0
    assert installation.lesen().eintraege == [("fremd", "nie", "uv", "/h/.local/bin/uv"),
                                              ("fremd", "nie", "claude", "/h/.local/bin/claude"),
                                              ("startbefehl", "genut", "start.sh")]


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
@pytest.mark.parametrize("feld", ["/a\tb", "/a\nb", "", "/a\rb"])
def test_setup_sh_manifest_eintrag_lehnt_tab_und_zeilenumbruch_ab(wurzel_mit_pyproject, feld):
    w = wurzel_mit_pyproject
    e = _manifest_aufruf(w, ["fremd", "nie", "claude", feld])
    assert e.returncode == 0 and "fertig" in e.stdout          # das Setup bricht deswegen nie ab
    assert "WARN" in e.stderr
    assert not (w / ".werkzeuge" / "installation.tsv").exists()


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
def test_setup_sh_manifest_eintrag_laesst_unbekanntes_format_in_ruhe(wurzel_mit_pyproject):
    w = wurzel_mit_pyproject
    datei = w / ".werkzeuge" / "installation.tsv"
    datei.parent.mkdir()
    inhalt = "# neuer\nformat\t2\nversion\t9.9\neintrag\tzukunft\tgenut\tx\n"
    datei.write_text(inhalt, encoding="utf-8", newline="\n")
    e = _manifest_aufruf(w, ["ordner", "genut", "."])
    assert e.returncode == 0 and "fertig" in e.stdout and "WARN" in e.stderr
    assert datei.read_text(encoding="utf-8") == inhalt


def test_setup_sh_schreibt_das_manifest_an_den_richtigen_stellen():
    sh = SH.read_text(encoding="utf-8")
    for aufruf in ('manifest_eintrag fremd nie uv "$UV"', 'manifest_eintrag fremd nie claude',
                   "manifest_eintrag fremd nie ollama", "manifest_eintrag ordner genut .",
                   "manifest_eintrag startbefehl genut start.sh", "manifest_eintrag startbefehl genut start.command"):
        assert aufruf in sh, aufruf
    assert "brew" in sh[sh.index("manifest_eintrag fremd nie ollama"):][:80] or "ollama brew" in sh
    assert "ollama installer" in sh
    assert "Entfernen: ./deinstallieren.sh" in sh


def test_setup_ps1_schreibt_das_manifest_an_den_richtigen_stellen():
    """T013: ManifestEintrag mit denselben Regeln wie setup.sh (statisch geprüft, Lauf im Workflow „Setup-Skripte“)."""
    from genut import installation

    ps1 = lesen(PS1)
    assert "function ManifestEintrag" in ps1
    assert installation.KOPF in ps1                                    # derselbe Kopf wie in Python und Bash
    assert "installation.tsv" in ps1 and "UTF8Encoding($false)" in ps1 and "$Utf8" in ps1
    assert ".neu" in ps1 and "Move-Item" in ps1                        # atomar über .neu
    assert "`t" in ps1                                                 # Tab als Trenner
    for aufruf in ('ManifestEintrag @("fremd", "nie", "uv", $Uv)',
                   'ManifestEintrag @("fremd", "nie", "claude",',
                   'ManifestEintrag @("fremd", "nie", "git", "winget:Git.Git")',
                   'ManifestEintrag @("fremd", "nie", "ollama", "installer")',
                   'ManifestEintrag @("ordner", "genut", ".")',
                   'ManifestEintrag @("startbefehl", "genut", "start.bat")'):
        assert aufruf in ps1, aufruf
    assert "Entfernen: deinstallieren.bat doppelklicken" in ps1
    # Das Manifest hat nur LF (wie von Python und Bash geschrieben): kein CRLF im Manifest-Teil
    anfang = ps1.index("function ManifestEintrag")
    assert "`r`n" not in ps1[anfang:ps1.index("\n}\n", anfang)]


# ---------------------------------------------------------------- Einträge im System (013 T013–T016)
import hashlib
import os
import sys

nur_unix = pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="braucht bash (macOS/Linux)")
RUSTAMS = "[Desktop Entry]\nName=genut\nExec=/home/r/.local/bin/genut\nStartupWMClass=genut\n"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Kopie:
    """Kleine Installation in tmp_path: Skripte, das Paket genut und Symbole, `.venv/bin/python` als Hülle um dieses
    Python, eigenes HOME mit einem handgemachten genut.desktop (wie auf dem Entwicklungsrechner)."""

    def __init__(self, tmp: Path, name: str = "Mein genut für Übung"):
        self.wurzel, self.home, self.att = tmp / name, tmp / "home", tmp / "att"
        self.home.mkdir(parents=True, exist_ok=True)
        for d in (self.wurzel / ".venv" / "bin", self.wurzel / "versionen", self.att):
            d.mkdir(parents=True)
        for datei in ("setup.sh", "deinstallieren.sh", "pyproject.toml"):
            shutil.copy(WURZEL / datei, self.wurzel / datei)
        ignorieren = shutil.ignore_patterns("__pycache__")
        shutil.copytree(WURZEL / "genut", self.wurzel / "genut", ignore=ignorieren)
        shutil.copytree(WURZEL / "ui" / "symbol", self.wurzel / "ui" / "symbol")
        py = self.wurzel / ".venv" / "bin" / "python"
        py.write_text(f'#!/bin/sh\nPYTHONPATH="$(cd "$(dirname "$0")/../.." && pwd)" exec "{sys.executable}" "$@"\n',
                      encoding="utf-8")
        py.chmod(0o755)
        self.apps = self.home / ".local" / "share" / "applications"
        self.apps.mkdir(parents=True)
        self.rustams = self.apps / "genut.desktop"
        self.rustams.write_text(RUSTAMS, encoding="utf-8")
        self.env = {"HOME": str(self.home), "PATH": f"{self.att}:/usr/bin:/bin", "LANG": "C.UTF-8",
                    "GENUT_BROWSER": sys.executable, "PYTHONDONTWRITEBYTECODE": "1"}

    def attrappe(self, name: str, inhalt: str) -> None:
        (self.att / name).write_text("#!/bin/sh\n" + inhalt + "\n", encoding="utf-8")
        (self.att / name).chmod(0o755)

    def lauf(self, *argumente: str, skript: str = "setup.sh", **env: str) -> str:
        r = subprocess.run(["bash", str(self.wurzel / skript), *argumente], env={**self.env, **env}, cwd=self.home,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert self.rustams.read_text(encoding="utf-8") == RUSTAMS, "handgemachter Eintrag verändert"
        return r.stdout + r.stderr

    def manifest(self) -> list[str]:
        datei = self.wurzel / ".werkzeuge" / "installation.tsv"
        return [z for z in datei.read_text(encoding="utf-8").splitlines() if z.startswith("eintrag")] \
            if datei.exists() else []

    def eintraege(self) -> list[str]:
        return sorted(p.name for ordner in (self.apps, self.home / "Applications") if ordner.exists()
                      for p in ordner.iterdir() if p != self.rustams and not p.name.endswith(".cache"))


@pytest.fixture
def kopie(tmp_path):
    return Kopie(tmp_path)


@pytest.fixture
def mac(kopie):
    kopie.attrappe("uname", 'case "$1" in -m) echo arm64 ;; *) echo Darwin ;; esac')
    kopie.attrappe("open", "exit 0")
    return kopie


@nur_unix
def test_eintrag_linux_wie_vorlage(kopie):
    aus = kopie.lauf("--nur", "verknuepfung")
    assert "Eingerichtet: genUt in der App-Suche" in aus and "./start.sh" in aus
    w = kopie.wurzel
    datei = kopie.apps / "genut-genut.desktop"
    assert datei.read_text(encoding="utf-8") == f"""[Desktop Entry]
Type=Application
Name=genUt
GenericName=Lernseiten-Generator
Comment=Aus Mitschriften werden Lernseiten
Exec="{w}/.venv/bin/python" -m genut fenster
Path={w}
Icon={w}/ui/symbol/genut-256.png
Terminal=false
StartupNotify=true
StartupWMClass=genut-genut
Categories=Education;
Keywords=genut;genUt;lernen;lernseite;
Actions=beenden;

[Desktop Action beenden]
Name=genUt beenden
Exec="{w}/.venv/bin/python" -m genut beenden
"""
    assert kopie.manifest() == [f"eintrag\tstartmenue\tgenut\t{datei}"]
    assert kopie.eintraege() == ["genut-genut.desktop"]
    assert str(kopie.home / ".local/bin") in (w / ".werkzeuge/fenster/pfad.txt").read_text(encoding="utf-8").splitlines()
    if pruefer := shutil.which("desktop-file-validate"):
        r = subprocess.run([pruefer, str(datei)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0 and "error" not in r.stdout, r.stdout


@nur_unix
def test_eintrag_zweiter_lauf_ohne_doppel(kopie):
    kopie.lauf("--nur", "verknuepfung")
    vorher = kopie.manifest(), kopie.eintraege(), _sha(kopie.apps / "genut-genut.desktop")
    kopie.lauf("--nur", "verknuepfung")
    assert (kopie.manifest(), kopie.eintraege(), _sha(kopie.apps / "genut-genut.desktop")) == vorher


@nur_unix
def test_eintrag_privat(kopie):
    (kopie.wurzel / "versionen" / "AKTIV").write_text("privat\n", encoding="utf-8")
    assert "Eingerichtet: genUt privat in der App-Suche" in kopie.lauf("--nur", "verknuepfung")
    text = (kopie.apps / "genut-privat.desktop").read_text(encoding="utf-8")
    assert "\nName=genUt privat\n" in text and "genut-privat-256.png" in text and "StartupWMClass=genut-privat" in text


@nur_unix
@pytest.mark.parametrize("argumente", [[], ["--ja"]])
@pytest.mark.parametrize("art", ["datei", "symlink"])
def test_fremder_eintrag_bleibt(kopie, tmp_path, argumente, art):
    """Ohne Terminal und mit --ja wird ein Eintrag, der nicht von hier stammt, nie ersetzt."""
    ziel = kopie.apps / "genut-genut.desktop"
    inhalt = "[Desktop Entry]\nName=anderes\nPath=/opt/anderes\n"
    if art == "symlink":
        (tmp_path / "echt.desktop").write_text(inhalt, encoding="utf-8")
        ziel.symlink_to(tmp_path / "echt.desktop")
    else:
        ziel.write_text(inhalt, encoding="utf-8")
    aus = kopie.lauf("--nur", "verknuepfung", *argumente)
    assert "Eintrag nicht angelegt" in aus and "Eingerichtet" not in aus
    assert ziel.read_text(encoding="utf-8") == inhalt and ziel.is_symlink() == (art == "symlink")
    assert kopie.manifest() == []


@nur_unix
def test_eigener_eintrag_ohne_manifest_wird_erneuert(kopie):
    """Manifest verloren: Der Eintrag zeigt auf diesen Ordner, also darf er ersetzt werden."""
    kopie.lauf("--nur", "verknuepfung")
    (kopie.wurzel / ".werkzeuge" / "installation.tsv").unlink()
    assert "Eingerichtet" in kopie.lauf("--nur", "verknuepfung") and len(kopie.manifest()) == 1


@nur_unix
@pytest.mark.skipif(shutil.which("git") is None, reason="kein git")
def test_git_arbeitsordner_ohne_eintraege(kopie):
    subprocess.run(["git", "init", "-q", str(kopie.wurzel)], check=True, capture_output=True)
    aus = kopie.lauf("--nur", "verknuepfung")
    assert "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung)." in aus
    assert kopie.eintraege() == [] and kopie.manifest() == []
    assert not (kopie.wurzel / ".werkzeuge" / "fenster").exists()


@nur_unix
def test_ohne_verknuepfung(kopie):
    kopie.lauf("--nur", "verknuepfung", "--ohne-verknuepfung")
    assert kopie.eintraege() == [] and kopie.manifest() == []


@nur_unix
def test_ohne_browser_nur_warnung(kopie):
    aus = kopie.lauf("--nur", "verknuepfung", GENUT_BROWSER="keiner")
    assert "genUt braucht Chrome oder Edge" in aus and "Eingerichtet: genUt" in aus   # FR-015
    assert kopie.eintraege() == ["genut-genut.desktop"]


@nur_unix
def test_ohne_modul_fenster_kein_eintrag(kopie):
    shutil.rmtree(kopie.wurzel / "genut" / "funktionen" / "fenster")
    assert "Keine Einträge im System" in kopie.lauf("--nur", "verknuepfung") and kopie.eintraege() == []


@nur_unix
def test_pfad_datei_mit_claude_node_und_ollama(kopie):
    for n, inhalt in (("node", "echo v22.0.0"), ("ollama", "exit 0"), ("claude", "exit 0")):
        kopie.attrappe(n, inhalt)
    (kopie.wurzel / "config.toml").write_text('[ollama]\nmodell = "gemma3:4b"\n', encoding="utf-8")
    kopie.lauf("--nur", "verknuepfung")
    zeilen = (kopie.wurzel / ".werkzeuge/fenster/pfad.txt").read_text(encoding="utf-8").splitlines()
    assert zeilen == [str(kopie.att), str(kopie.home / ".local/bin")]   # jeder Ordner einmal


@nur_unix
def test_eintrag_macos_wie_vorlage(mac):
    import plistlib

    assert "Eingerichtet: genUt in Programme (~/Applications)" in mac.lauf("--nur", "verknuepfung")
    app = mac.home / "Applications" / "genUt.app"
    assert plistlib.loads((app / "Contents/Info.plist").read_bytes()) == {
        "CFBundleName": "genUt", "CFBundleDisplayName": "genUt", "CFBundleIdentifier": "at.genut.genut-genut",
        "CFBundleExecutable": "genut", "CFBundleIconFile": "genut.icns", "CFBundlePackageType": "APPL",
        "LSMinimumSystemVersion": "11.0", "LSArchitecturePriority": ["arm64", "x86_64"]}
    starter = app / "Contents/MacOS/genut"
    assert os.access(starter, os.X_OK)
    assert f'\ncd "{mac.wurzel}" || exit 1\n' in starter.read_text(encoding="utf-8")
    assert _sha(app / "Contents/Resources/genut.icns") == _sha(WURZEL / "ui/symbol/genut.icns")
    assert mac.manifest() == [f"eintrag\tstartmenue\tgenut\t{app}"] and mac.eintraege() == ["genUt.app"]
    mac.lauf("--nur", "verknuepfung")
    assert len(mac.manifest()) == 1 and mac.eintraege() == ["genUt.app"]


@nur_unix
def test_macos_starter_startet_losgeloest(mac):
    """Der Starter endet sofort (sonst hielte macOS genUt für geöffnet) und ruft `python -m genut fenster` auf."""
    mac.lauf("--nur", "verknuepfung")
    zettel = mac.home / "aufruf.txt"
    (mac.wurzel / "genut" / "__main__.py").write_text(
        f"import os, sys, time\nopen({str(zettel)!r}, 'w').write(' '.join(sys.argv[1:]) + '|' + os.getcwd())\n"
        "time.sleep(1.5)\n", encoding="utf-8")
    # Popen nimmt sys.executable; die Hülle setzt PYTHONPATH, das vererbt sich
    beginn = __import__("time").monotonic()
    subprocess.run([str(mac.home / "Applications/genUt.app/Contents/MacOS/genut")], env=mac.env, check=True, timeout=10)
    assert __import__("time").monotonic() - beginn < 1.2
    for _ in range(50):
        if zettel.exists() and zettel.read_text(encoding="utf-8"):
            break
        __import__("time").sleep(0.1)
    assert zettel.read_text(encoding="utf-8") == f"fenster|{mac.wurzel}"


@nur_unix
def test_fremdes_buendel_bleibt(mac):
    app = mac.home / "Applications" / "genUt.app" / "Contents" / "MacOS"
    app.mkdir(parents=True)
    (app / "genut").write_text('#!/bin/bash\ncd "/opt/anderes" || exit 1\n', encoding="utf-8")
    aus = mac.lauf("--nur", "verknuepfung", "--ja")
    assert "Eintrag nicht angelegt" in aus and "/opt/anderes" in (app / "genut").read_text(encoding="utf-8")


@nur_unix
@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_sonderzeichen_im_pfad(tmp_path, system):
    """`$`, `` ` ``, `"`, `\\`, `%`, `&`: nichts davon wird ausgeführt oder umgedeutet, die Deinstallation erkennt es wieder."""
    k = Kopie(tmp_path, name='g$HOME `id` "x" \\ 100% & <ü>')
    if system == "Darwin":
        k.attrappe("uname", 'case "$1" in -m) echo arm64 ;; *) echo Darwin ;; esac')
    k.lauf("--nur", "verknuepfung")
    if system == "Darwin":
        starter = (k.home / "Applications/genUt.app/Contents/MacOS/genut").read_text(encoding="utf-8")
        cd = next(z for z in starter.splitlines() if z.startswith("cd "))
        r = subprocess.run(["bash", "-c", cd + "; pwd"], capture_output=True, text=True, encoding="utf-8", env=k.env)
        assert r.stdout == f"{k.wurzel}\n"
    else:
        text = (k.apps / "genut-genut.desktop").read_text(encoding="utf-8")
        roh = next(z for z in text.splitlines() if z.startswith("Exec="))[5:].replace("\\\\", "\\")   # Text-Maskierung
        programm = roh[1:roh.index('" -m genut')]
        assert re.sub(r'\\(["`$\\])', r"\1", programm).replace("%%", "%") == f"{k.wurzel}/.venv/bin/python"
        assert next(z for z in text.splitlines() if z.startswith("Path=")) == "Path=" + str(k.wurzel).replace("\\", "\\\\")
        if pruefer := shutil.which("desktop-file-validate"):
            r = subprocess.run([pruefer, str(k.apps / "genut-genut.desktop")], capture_output=True, text=True)
            assert r.returncode == 0, r.stdout
    k.lauf("--ja", "--kein-zip", "--projekte", "loeschen", skript="deinstallieren.sh")
    assert k.eintraege() == [] and not k.wurzel.exists()


@nur_unix
@pytest.mark.parametrize("system", ["Linux", "Darwin"])
@pytest.mark.parametrize("mit_manifest", [True, False])
def test_deinstallieren_entfernt_eigene_eintraege(tmp_path, system, mit_manifest):
    """SC-004, auch ohne Manifest; der Eintrag einer anderen Installation mit ähnlichem Pfad bleibt."""
    k = Kopie(tmp_path, name="genut")
    if system == "Darwin":
        k.attrappe("uname", 'case "$1" in -m) echo arm64 ;; *) echo Darwin ;; esac')
    k.lauf("--nur", "verknuepfung")
    if system == "Darwin":
        fremd = k.home / "Applications" / "genUt privat.app"
        shutil.copytree(k.home / "Applications" / "genUt.app", fremd)
        d = fremd / "Contents/MacOS/genut"
    else:
        fremd = d = k.apps / "genut-privat.desktop"
        shutil.copy(k.apps / "genut-genut.desktop", d)
    d.write_text(d.read_text(encoding="utf-8").replace(str(k.wurzel), str(k.wurzel) + "2"), encoding="utf-8")
    if not mit_manifest:
        (k.wurzel / ".werkzeuge" / "installation.tsv").unlink()
    aus = k.lauf("--ja", "--kein-zip", "--projekte", "loeschen", skript="deinstallieren.sh")
    assert k.eintraege() == [fremd.name] and not k.wurzel.exists()
    assert "(Eintrag „genUt“)" in aus.split("== Nicht entfernt ==")[0]


def test_setup_ps1_eintraege_statisch():
    """Der echte Lauf ist im Workflow „Setup-Skripte“ (kein pwsh auf dem Entwicklungsrechner)."""
    ps1 = lesen(PS1)
    for satz in ("-OhneVerknuepfung", "-Nur verknuepfung", "pythonw.exe", "-X utf8 -m genut fenster",
                 "Aus Mitschriften werden Lernseiten", "pfad.txt", "gen_Ut.lnk",
                 "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung).",
                 "genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung.",
                 "der nicht von dieser Installation stammt.", "dieses genUt startest du mit start.bat in seinem Ordner. Ersetzen?", "genUt jetzt starten?",
                 'ManifestEintrag @("startmenue", "genut",', 'ManifestEintrag @("verknuepfung", "genut",'):
        assert satz in ps1, satz
    assert "Verknüpfung 'gen_Ut' auf dem Desktop anlegen?" not in ps1
    sh = SH.read_text(encoding="utf-8")
    for satz in ("genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung.",
                 "der nicht von dieser Installation stammt.", "dieses genUt startest du mit ${start} in seinem Ordner. Ersetzen?", "genUt jetzt starten?"):
        assert satz in sh, satz


def test_setup_ps1_ohne_typografische_anfuehrungszeichen_im_code():
    funde = [f"Zeile {n}: {z.strip()}" for n, z in enumerate(lesen(PS1).splitlines(), 1)
             if not z.lstrip().startswith("#") and any(c in z.split(" # ")[0] for c in "„“”‚‘’")]
    assert not funde, funde


# ---------------------------------------------------------------- Ausgabe im Terminal bleibt gleich (015 T003, SC-007)
from tests.fixtures.setup_attrappen import GUT, SCHLECHT, Lauf, vergleichen  # noqa: E402

nur_linux = pytest.mark.skipif(sys.platform != "linux" or shutil.which("bash") is None, reason="Vergleichsdateien von Linux")
FREMDER_EINTRAG = "[Desktop Entry]\nName=anderes\nPath=/opt/anderes\n"


def _fremder_eintrag(l: Lauf) -> None:
    d = l.home / ".local/share/applications/genut-genut.desktop"
    d.parent.mkdir(parents=True)
    d.write_text(FREMDER_EINTRAG, encoding="utf-8")


def _alte_config(l: Lauf) -> None:
    text = (l.wurzel / "versionen/genut.toml").read_text(encoding="utf-8")
    (l.wurzel / "config.toml").write_text(text.replace(', "ollama"]', "]"), encoding="utf-8")


# Name → (Bauart, Vorbereitung, Art, Argumente, Antworten/Umgebung)
AUSGABE_FAELLE = {
    "sh-ohne-terminal": ({}, None, "ohne", [], {}),
    "sh-ohne-terminal-schluessel": ({"claude": "angemeldet"}, None, "ohne", [], {"GEMINI_API_KEY": GUT}),
    "sh-ja-lokal": ({"ollama": True}, None, "ohne", ["--ja", "--nur", "lokal", "--lokal-modell", "test:1b"], {}),
    "sh-pip-kaputt": ({}, lambda l: (l.zustand / "pip-kaputt").touch(), "ohne", [], {}),
    # uv holen; nach der KI fragt das Setup nicht mehr (2026-12-29), jede kommt nur mit --nur dran
    "sh-terminal-alles": ({"venv": False, "python": False}, None, "terminal", [], "j\nn\n"),
    # Claude einrichten und anmelden
    "sh-terminal-claude": ({}, None, "terminal", ["--nur", "claude"], "j\nj\nn\n"),
    # Google-Seite, falscher und richtiger Schlüssel
    "sh-terminal-gemini": ({}, None, "terminal", ["--nur", "gemini"], f"j\n{SCHLECHT}\n{GUT}\n"),
    "sh-terminal-lokal": ({"ollama": True}, None, "terminal", ["--nur", "lokal"], "2\n"),
    # alte config.toml, Claude abgemeldet und Ollama läuft: beide bleiben in Ruhe, fremder Eintrag bleibt
    "sh-terminal-bestand": ({"claude": "abgemeldet", "ollama": True},
                            lambda l: (_alte_config(l), _fremder_eintrag(l), (l.zustand / "ollama-laeuft").touch()),
                            "terminal", [], "n\nn\n"),
    "sh-terminal-kein-python": ({"venv": False, "python": False}, None, "terminal", [], "n\n"),
    "sh-terminal-ungeprueft": ({"netz": False}, None, "terminal", ["--nur", "gemini"], f"n\n{GUT}\nj\n"),
}


@nur_linux
@pytest.mark.parametrize("name", sorted(AUSGABE_FAELLE))
def test_ausgabe_unveraendert(name, tmp_path):
    """SC-007: Ohne `--gui` bleibt jedes Byte der Ausgabe wie vor 015, bis auf gewollte Änderungen."""
    bauart, vorbereiten, art, argumente, eingabe = AUSGABE_FAELLE[name]
    l = Lauf(tmp_path, **bauart)
    try:
        if vorbereiten:
            vorbereiten(l)
        code, aus = l.terminal(*argumente, antworten=eingabe) if art == "terminal" else \
            l.ohne_terminal(*argumente, **eingabe)
    finally:
        l.ende()
    assert GUT not in aus and SCHLECHT not in aus
    vergleichen(name + ".txt", f"{aus}\nExit {code}\n")


# ---------------------------------------------------------------- macOS: alles in einem Paket (2026-12-23)

IM_PAKET = "home/Applications/genUt.app/Contents/Resources/genut"


@pytest.fixture
def paket(tmp_path):
    k = Kopie(tmp_path, name=IM_PAKET)
    k.attrappe("uname", 'case "$1" in -m) echo arm64 ;; *) echo Darwin ;; esac')
    k.attrappe("open", "exit 0")
    k.app, k.daten = k.home / "Applications/genUt.app", k.home / "Library/Application Support/genUt"
    return k


@nur_unix
def test_paket_bekommt_nur_den_starter(paket):
    import plistlib

    for _ in range(2):   # auch beim Aktualisieren bleibt das Programm in der App unberührt
        aus = paket.lauf("--nur", "verknuepfung", "--ohne-verknuepfung")
        assert "Eingerichtet: genUt in Programme (~/Applications)" in aus
        assert (paket.wurzel / "pyproject.toml").is_file() and paket.eintraege() == ["genUt.app"]
        assert plistlib.loads((paket.app / "Contents/Info.plist").read_bytes())["CFBundleIdentifier"] == "at.genut.genut-genut"
        assert sorted(p.name for p in (paket.app / "Contents").iterdir()) == ["Info.plist", "MacOS", "Resources"]
        assert paket.manifest() == []   # die App ist kein Eintrag außerhalb, sondern genUt selbst


@nur_unix
def test_paket_startet_auch_verschoben(paket):
    paket.lauf("--nur", "verknuepfung")
    zettel = paket.home / "aufruf.txt"
    (paket.wurzel / "genut" / "__main__.py").write_text(
        f"import os, sys\nopen({str(zettel)!r}, 'w').write(' '.join(sys.argv[1:]) + '|' + os.getcwd())\n", encoding="utf-8")
    neu = paket.home / "Programme & mehr" / "genUt.app"
    neu.parent.mkdir()
    paket.app.rename(neu)
    subprocess.run([str(neu / "Contents/MacOS/genut")], env=paket.env, check=True, timeout=10, cwd="/")
    for _ in range(50):
        if zettel.exists() and zettel.read_text(encoding="utf-8"):
            break
        __import__("time").sleep(0.1)
    assert zettel.read_text(encoding="utf-8") == f"fenster|{neu}/Contents/Resources/genut"


@nur_unix
def test_ordner_setup_ueberschreibt_kein_paket(tmp_path, paket):
    paket.lauf("--nur", "verknuepfung")
    vorher = (paket.app / "Contents/MacOS/genut").read_text(encoding="utf-8")
    anderes = tmp_path / "zip" / "genUt"
    shutil.copytree(paket.wurzel, anderes)
    r = subprocess.run(["bash", str(anderes / "setup.sh"), "--nur", "verknuepfung", "--ja"], env=paket.env, cwd=paket.home,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert "schon ein vollständiges genUt" in r.stdout + r.stderr
    assert (paket.app / "Contents/MacOS/genut").read_text(encoding="utf-8") == vorher and (paket.wurzel / "pyproject.toml").is_file()


@nur_unix
@pytest.mark.parametrize("wahl", ["behalten", "loeschen"])
def test_paket_deinstallieren(paket, wahl):
    paket.lauf("--nur", "verknuepfung")
    (paket.daten / "projekte" / "mathe").mkdir(parents=True)
    (paket.daten / "projekte" / "mathe" / "projekt.json").write_text("{}", encoding="utf-8")
    for n in ("config.toml", ".env"):
        (paket.daten / n).write_text("x", encoding="utf-8")
    aus = paket.lauf("--ja", "--kein-zip", "--projekte", wahl, skript="deinstallieren.sh")
    assert paket.eintraege() == [] and str(paket.app) in aus and "== Nicht entfernt ==\n- nichts" in aus
    if wahl == "loeschen":
        assert not paket.daten.exists() and "Schlüsseldatei .env ist gelöscht" in aus
    else:
        assert sorted(p.name for p in paket.daten.iterdir()) == ["LIESMICH.txt", "projekte"]
        assert (paket.daten / "projekte/mathe/projekt.json").is_file() and "gleich wieder da" in aus


@nur_unix
def test_paket_deinstallieren_ohne_projekte_laesst_nichts_uebrig(paket):
    (paket.daten / "projekte").mkdir(parents=True)
    (paket.daten / "projekte" / "zustand.json").write_text("{}", encoding="utf-8")
    paket.lauf("--ja", skript="deinstallieren.sh")
    assert paket.eintraege() == [] and not paket.daten.exists()


# ---------------------------------------------------------------- Zweisprachig (017 T041, T043)

def _code_zeilen(pfad: Path) -> list[tuple[int, str]]:
    """Ohne Kommentare und ohne die Hilfetexte (die prüft test_hilfe_in_beiden_sprachen)."""
    aus, im_text = [], ""
    for n, z in enumerate(lesen(pfad).lstrip("\ufeff").splitlines(), 1):
        if im_text:
            im_text = "" if z == im_text else im_text
        elif z.rstrip().endswith("<<'EOF'"):
            im_text = "EOF"
        elif z.rstrip().endswith("@'"):
            im_text = "'@"
        elif not z.lstrip().startswith("#"):
            aus.append((n, re.sub(r"\s#\s.*$", "", z)))
    return aus


@pytest.mark.parametrize("pfad", [SH, PS1, DSH, DPS1])
def test_kein_deutscher_text_ohne_englisch(pfad):
    """Jeder Text steht als `L "deutsch" "english"` da. Nur Eingaben und der Erkennungstext von `ki` bleiben deutsch."""
    erlaubt = ("löschen)", 'eq "löschen"', "*ergänzt:*", "# genut-Installation", "# genUt starten")
    funde = [f"{n}: {z.strip()[:140]}" for n, z in _code_zeilen(pfad)
             if re.search(r"[äöüßÄÖÜ„]", z) and not re.search(r"\b(L|zeile) [\"'l]", z) and not any(e in z for e in erlaubt)]
    assert not funde, funde


@pytest.mark.parametrize("pfad", [SH, PS1, DSH, DPS1])
def test_uebersetzungen_haben_dieselben_werte(pfad):
    """Gleiche Variablen und Schalter in beiden Fassungen, kein deutscher Rest im englischen Text."""
    paare = re.findall(r'\b(?:L|zeile) "((?:[^"\\]|\\.)*)" "((?:[^"\\]|\\.)*)"', lesen(pfad))
    assert len(paare) > 60
    variable = re.compile(r"\$\{?[A-Za-z_][A-Za-z0-9_:]*|(?<![\w:-])--?[A-Za-z][a-z-]{2,}")
    for de, en in paare:
        assert sorted(set(variable.findall(de))) == sorted(set(variable.findall(en))), (de, en)
        assert not re.search(r"[äöüßÄÖÜ„]", en), en


def test_sprachwahl_in_setup_und_deinstallation_gleich():
    def block(pfad, von, bis):
        text = lesen(pfad).replace("\r\n", "\n")
        i = text.index(von)
        return text[i:text.index(bis, i)]
    assert block(SH, "SPRACHE_BEKANNT=1", 'export GENUT_SPRACHE="') == block(DSH, "SPRACHE_BEKANNT=1", 'export GENUT_SPRACHE="')
    assert block(PS1, "$AlteSprache =", "\n\n") == block(DPS1, "$AlteSprache =", "\n\n")


def test_antwort_von_ki_auswahl_ergaenzen_wird_erkannt():
    """setup.* erkennt am Text, ob config.toml ergänzt wurde."""
    en = json.loads((WURZEL / "genut/daten/texte/en.json").read_text(encoding="utf-8"))["Auswahl ergänzt: {namen}"]
    anfang = en.split("{")[0].strip()
    assert f'"{anfang}"*)' in lesen(SH) and f'-like "{anfang}*"' in lesen(PS1)


@pytest.mark.skipif(shutil.which("bash") is None, reason="kein bash (z. B. Windows)")
@pytest.mark.parametrize("pfad", [SH, DSH])
def test_hilfe_in_beiden_sprachen(pfad):
    def hilfe(sprache):
        return subprocess.run(["bash", str(pfad), "--hilfe", "--sprache", sprache], capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout
    schalter = lambda text: set(re.findall(r"(?<!\S)--[a-z-]+", text))   # noqa: E731
    assert schalter(hilfe("de")) == schalter(hilfe("en")) >= {"--sprache"}
    assert not re.search(r"[äöüß„]", hilfe("en"))


def test_hilfe_ps1_in_beiden_sprachen():
    for pfad in (PS1, DPS1):
        en, de = re.findall(r"Write-Output @'\r?\n(.*?)\r?\n'@", lesen(pfad), re.S)
        schalter = lambda text: set(re.findall(r"(?<!\S)-{1,2}[A-Za-z-]{2,}", text))   # noqa: E731
        assert schalter(en) == schalter(de) and "-Sprache" in schalter(en), schalter(en) ^ schalter(de)
        assert not re.search(r"[äöüß]", en)
