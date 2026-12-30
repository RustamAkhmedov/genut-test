"""Adapter für die Claude-Code-CLI (`claude -p`), läuft über das Abo des Nutzers.

Verifiziert mit Claude Code 2.1.x: Bei --output-format json und
--json-schema liegt das Ergebnis im Feld `structured_output`, der Text in `result`.
Bilder werden nicht angehängt, sondern per absolutem Pfad genannt und mit dem Read-Tool gelesen.

Abschottung: Fotos und Projekttexte sind fremde Daten. Jeder Aufruf läuft in einem eigenen Temp-Ordner mit Kopien der
Fotos; lesen darf Claude nur dort, ohne Fotos gibt es gar kein Werkzeug. MCP-Server, Hooks, Rechte und CLAUDE.md der
Person bleiben draußen (`--strict-mcp-config`, `--setting-sources ""`), ebenso genuts Schlüssel.

Abbrechbar (008, research R2): Der Prozess läuft in eigener Prozessgruppe, `communicate` mit 1 s Takt; bei Abbruch
oder Zeitgrenze endet der ganze Prozessbaum.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import subprocess  # noqa: F401  (Tests stellen `claude_code.subprocess.Popen` um)
from pathlib import Path

from . import lauf, prozess
from .base import TEXT_GRENZE_GROSS, ModellFehler, bild_hinweis_einsetzen, json_aus_text, schema_im_prompt
from .cli_vorlagen import UMGEBUNG_ENTFERNEN
from ..sprache import tx

TIMEOUT = 900
ZU_ALT = tx("Claude Code ist zu alt für genUt. Aktualisiere es im Terminal mit „claude update“.")

# Fehlerarten aus der Ausgabe der CLI (research R9), Muster in Kleinbuchstaben, von oben nach unten geprüft.
# Gefunden als Zeichenketten in Claude Code 2.1.x.
FEHLERMUSTER: tuple[tuple[str, str], ...] = (
    ("credit balance is too low", "guthaben"),
    ("not logged in", "nicht_angemeldet"),
    ("please run /login", "nicht_angemeldet"),
    ("invalid api key", "nicht_angemeldet"),
    ("failed to authenticate", "nicht_angemeldet"),   # abgelaufen; `auth status` sagt vorher trotzdem „loggedIn“
    ("rate_limit_error", "zu_viele_anfragen"),
    ("overloaded_error", "ueberlastet"),
    ("usage limit", "tageslimit"),
    ("hit your limit", "tageslimit"),
    ("limit reached", "tageslimit"),
)


def _fehlerart(ausgabe: str) -> str | None:
    klein = ausgabe.lower()
    for muster, art in FEHLERMUSTER:
        if muster in klein:
            return art
    return None


def _verbrauch_melden(daten: dict) -> None:
    usage = daten.get("usage")
    if not isinstance(usage, dict):
        return
    teile = [usage.get(k) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    teile = [t for t in teile if isinstance(t, int)]
    ausgabe = usage.get("output_tokens")
    lauf.aktuell().verbrauch(sum(teile) if teile else None, ausgabe if isinstance(ausgabe, int) else None)


_zeile_passt = prozess.zeile_passt


# Orte neben dem Suchpfad: offizieller Installer, Homebrew, npm. Aus dem Finder oder einem Menüeintrag gestartet fehlt
# der PATH des Terminals.
ORTE_POSIX = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin", "~/.claude/local")


def _windows_programm(pfad: Path) -> Path:
    """npm legt unter Windows nur `claude.cmd` an (dazu `claude`, ein Shell-Skript). Das eigentliche Programm liegt
    daneben in `node_modules`: direkt gestartet entfallen cmd.exe und dessen Grenzen (Länge, Sonderzeichen)."""
    if pfad.suffix.lower() == ".exe":
        return pfad
    exe = pfad.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    if exe.is_file():
        return exe
    cmd = pfad.with_name(pfad.name + ".cmd")
    return cmd if not pfad.suffix and cmd.is_file() else pfad


def befehl_finden(befehl: str = "claude", windows: bool | None = None) -> str | None:
    """Voller Pfad der Claude-CLI oder None. Reihenfolge: `befehl`, `claude` im Suchpfad, die bekannten Orte.
    Erkennung, Setup und Adapter nutzen nur diese Suche: was „bereit“ heißt, wird auch genau so gestartet.
    Nie nur der Name: `Popen(["claude"])` findet unter Windows kein `claude.cmd`."""
    windows = os.name == "nt" if windows is None else windows
    for kandidat in (str(befehl or "").strip(), "claude"):
        if kandidat and (gefunden := shutil.which(kandidat)):
            return str(_windows_programm(Path(gefunden))) if windows else gefunden
    if windows:
        heim = Path(os.environ.get("USERPROFILE") or Path.home())
        dateien = [heim / ".local" / "bin" / "claude.exe"]
        if appdata := os.environ.get("APPDATA"):
            dateien.append(Path(appdata) / "npm" / "claude.cmd")
    else:
        dateien = [Path(str(Path.home()) + ort[1:] if ort.startswith("~") else ort) / "claude" for ort in ORTE_POSIX]
    for datei in dateien:
        if datei.is_file() and (windows or os.access(datei, os.X_OK)):
            return str(_windows_programm(datei)) if windows else str(datei)
    return None


def umgebung(befehl: str) -> dict[str, str]:
    """Umgebung für die CLI: ihr Ordner steht vorne im PATH. Ein npm-Claude startet `node` von dort (nvm, Homebrew),
    und das fehlt sonst, wenn genUt nicht aus dem Terminal gestartet wurde. Ohne genuts Variablen und fremde Schlüssel."""
    weg = set(UMGEBUNG_ENTFERNEN) - {"ANTHROPIC_API_KEY"}
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GENUT_") and k.upper() not in weg}
    ordner = os.path.dirname(befehl)
    if ordner:
        env["PATH"] = os.pathsep.join(t for t in (ordner, env.get("PATH", "")) if t)
    return env


def _befehl_finden(befehl: str) -> str:
    return befehl_finden(befehl) or befehl


class ClaudeCode:
    name = "claude_code"
    text_grenze = TEXT_GRENZE_GROSS

    def __init__(self, cfg: dict):
        self.befehl = _befehl_finden(cfg.get("befehl") or "claude")
        self.modell = cfg.get("modell") or ""

    def _hinweis(self, bilder: list[Path]) -> str:
        if not bilder:
            return ""
        zeilen = "\n".join(f"- {b}" for b in bilder)
        return ("Lies zuerst diese Fotos (in dieser Reihenfolge) mit dem Read-Tool. "
                "Benutze sonst keine Werkzeuge.\n" + zeilen)

    def _aufruf(self, prompt: str, bilder: list[Path], schema: dict | None) -> dict:
        with tempfile.TemporaryDirectory(prefix="genut-claude-", ignore_cleanup_errors=True) as t:
            ordner = Path(t).resolve()      # macOS: /var ist ein Link, Claude vergleicht echte Pfade
            kopien: list[Path] = []
            for i, bild in enumerate(bilder, 1):
                kopie = ordner / Path(bild).name
                kopien.append(kopie if kopie not in kopien else ordner / f"{i}-{kopie.name}")
                shutil.copyfile(bild, kopien[-1])
            return self._im_ordner(prompt, ordner, kopien, schema)

    def _im_ordner(self, prompt: str, ordner: Path, bilder: list[Path], schema: dict | None) -> dict:
        prompt = bild_hinweis_einsetzen(prompt, self._hinweis(bilder))
        # Der Prompt geht über stdin, nie als Argument: Transkripte machen ihn leicht größer,
        # als eine Kommandozeile sein darf (Errno 7 „Argument list too long“).
        cmd = [self.befehl, "-p", "--output-format", "json",
               "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
               "--tools", "Read" if bilder else "",
               "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent"]
        if bilder:
            cmd += ["--allowedTools", "Read(./**)"]
        if self.modell:
            cmd += ["--model", self.modell]
        if schema is not None:
            # --json-schema nimmt nur JSON, keinen Dateipfad. Passt es nicht auf die Zeile (Windows:
            # das Patch-Schema allein hat maskiert rund 31 500 Zeichen), steht es im Prompt.
            mit_schema = cmd + ["--json-schema", json.dumps(schema, ensure_ascii=False)]
            # Über cmd.exe (altes npm) nie: es wertet | & % auch in Anführungszeichen aus.
            if _zeile_passt(mit_schema) and not self.befehl.lower().endswith((".cmd", ".bat")):
                cmd = mit_schema
            else:
                prompt = schema_im_prompt(prompt, schema)
        stdout, stderr, returncode = self._ausfuehren(cmd, prompt, ordner)
        try:
            daten = json.loads(stdout)
        except json.JSONDecodeError as e:
            ausgabe = stderr or stdout
            if "unknown option" in ausgabe:
                raise ModellFehler(ZU_ALT) from e
            raise ModellFehler(tx("Claude Code (Exit {returncode}): {ausgabe}",
                                  returncode=returncode, ausgabe=ausgabe[-800:]), art=_fehlerart(ausgabe)) from e
        if not isinstance(daten, dict):
            raise ModellFehler(tx("Claude Code (Exit {returncode}): {stdout}", returncode=returncode, stdout=stdout[-800:]))
        _verbrauch_melden(daten)
        if returncode != 0 or daten.get("is_error"):
            meldung = str(daten.get("result") or stderr)
            raise ModellFehler(tx("Claude Code meldet Fehler: {meldung}", meldung=meldung[-800:]),
                               art=_fehlerart(meldung + "\n" + (stderr or "")))
        return daten

    def _ausfuehren(self, cmd: list[str], prompt: str, cwd: Path | None) -> tuple[str, str, int]:
        """Startet die CLI über das gemeinsame Prozessmodul (Prompt über stdin, Abbruch, Zeitgrenze, Lebenszeichen)."""
        return prozess.ausfuehren(cmd, prompt, cwd, umgebung(self.befehl), TIMEOUT, "Claude arbeitet", "Claude Code",
                                  fehlt_text=tx("Claude-Code-CLI nicht gefunden ({befehl})", befehl=self.befehl))

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return (self._aufruf(prompt, bilder, None).get("result") or "").strip()

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        daten = self._aufruf(prompt, bilder, schema)
        if isinstance(daten.get("structured_output"), dict):
            return daten["structured_output"]
        return json_aus_text(daten.get("result") or "")
