"""Adapter für die Abo-Programme Codex, Grok Build und Mistral Vibe (009-Nachtrag CLI, nachtrag-cli-plan.md R-C1–R-C4).

Ein Adapter für alle drei: Aufruf, Abschottung und Auswertung kommen aus der Vorlage (`cli_vorlagen.py`). Je Aufruf
ein neuer, leerer Temp-Ordner mit Kopien der Fotos (`bild-01.jpg` …, bei Grok mit Zufallsteil im Namen); Prompt und
Schema gehen über stdin oder Dateien, nie als Argument; der Ordner wird danach gelöscht, auch bei Fehler und Abbruch
(FR-063). Vor dem ersten Aufruf prüft `vorab()` einmal je Instanz lokal und ohne Kontingent: Programm da, keine Sperrdatei, angemeldet, bei Codex die
Abschalt-Features, bei Grok `grok inspect` (FR-064, FR-068).

Die Anmeldedaten der Programme liest genUt nie: nur ein Statusbefehl oder `exists()` (Constitution VI).
"""
from __future__ import annotations

import glob
import json
import os
import re
import secrets
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import lauf, prozess
from .base import ModellFehler, anhang_hinweis, bild_hinweis_einsetzen, json_aus_text, schema_im_prompt
from .cli_vorlagen import UMGEBUNG_ENTFERNEN, CliVorlage
from ..config import WURZEL, config_pfad, daten_ordner, projekte_ordner
from ..sprache import tx

ZEITLIMIT: int | None = None        # Tests: überschreibt das Zeitlimit der Vorlage (Sekunden)
ANMELDUNG_ZEITLIMIT = 20            # Statusbefehl (lokal)
VORAB_ZEITLIMIT = 30                # `codex features list`, `grok inspect` (lokal)
AUSZUG = 800                        # so viele Zeichen einer Fehlermeldung zeigt genut höchstens

# Argument-Fehler (clap und Co.) nach einem Update des Programms: Exit 2 und eines dieser Muster
ARGUMENT_FEHLER = ("unexpected argument", "cannot be used with", "unrecognized", "unknown")
ARGUMENT_FEHLER_TEXT = (tx("Das Programm hat genuts Aufruf nicht verstanden (vielleicht eine neue Version). "
                           "Bitte melde das."))
# Ziel von `antwort_flag` im Arbeitsordner, je Ausgabeformat
ANTWORT_ZIEL = {"codex_jsonl": "antwort.txt", "vibe_json": "export"}
INSPECT_LISTEN = ("projectInstructions", "hooks", "mcpServers")


# ---------------------------------------------------------------- Hilfen (auch für Erkennung T037 und Verbindungstest T038)

def programmname(vorlage: CliVorlage) -> str:
    """Kurzer Programmname für Texte: „Codex“, „Grok“, „Vibe“."""
    return vorlage.befehl.capitalize()


def home_ordner(vorlage: CliVorlage) -> Path:
    """Ordner des Programms: die Umgebungsvariable der Vorlage (z. B. `CODEX_HOME`), sonst der Standardordner."""
    variable, standard = vorlage.home
    wert = os.environ.get(variable)
    return Path(wert) if wert else Path(standard).expanduser()


def befehl(vorlage: CliVorlage) -> str | None:
    """Das Programm im Suchpfad oder an einem bekannten Ort der Vorlage, sonst `None`."""
    return prozess.befehl_finden(vorlage.befehl, vorlage.orte)


def umgebung(vorlage: CliVorlage) -> dict[str, str]:
    """Umgebung für das Programm: Kopie von `os.environ` ohne genuts Variablen (`GENUT_*`) und ohne die API-Schlüssel
    der Anbieter (damit das Abo zählt, nicht API-Guthaben), dazu die Abschalt-Schalter der Vorlage. `HOME` und die
    Ordner der Programme bleiben, sonst fände das Programm seine Anmeldung nicht."""
    weg = {n.upper() for n in UMGEBUNG_ENTFERNEN}
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GENUT_") and k.upper() not in weg}
    env.update(vorlage.umgebung)
    return env


def anmeldung(vorlage: CliVorlage, befehl_pfad: str | None) -> str:
    """„ja“, „nein“ oder „unbekannt“, lokal und ohne Kontingent (R-C4).

    Mit Statusbefehl (Codex: `codex login status`): Exit 0 und das Ja-Muster → „ja“; „not logged in“ oder Exit ≠ 0 →
    „nein“; sonst „unbekannt“. Ohne Statusbefehl: liegt eine der Anmeldedateien im Home des Programms → „unbekannt“
    (vermutlich angemeldet, der Test zeigt es), sonst „nein“. Die Dateien werden nie gelesen, nur `exists()`."""
    if vorlage.anmeldung_befehl:
        if not befehl_pfad:
            return "nein"
        try:
            stdout, stderr, code = prozess.ausfuehren(
                [befehl_pfad, *vorlage.anmeldung_befehl], "", None, umgebung(vorlage), ANMELDUNG_ZEITLIMIT,
                tx("{programmname} prüft die Anmeldung", programmname=programmname(vorlage)), programmname(vorlage))
        except ModellFehler:
            return "unbekannt"
        text = (stdout + "\n" + stderr).lower()
        if code != 0 or "not logged in" in text:
            return "nein"
        if vorlage.anmeldung_ja and vorlage.anmeldung_ja in text:
            return "ja"
        return "unbekannt"
    home = home_ordner(vorlage)
    return "unbekannt" if any((home / name).exists() for name in vorlage.anmeldung_dateien) else "nein"


# Liegt der Temp-Ordner im Home (Windows), geht ein Verbot für das ganze Home nicht: dann die üblichen Orte.
_PRIVATE_ORTE = ("Documents", "Dokumente", "Desktop", "Schreibtisch", "Downloads", "Pictures", "Bilder", "OneDrive", ".ssh",
                 ".aws", ".config", ".gnupg", ".claude", ".codex", ".grok", ".vibe", "AppData/Roaming", "genut", "genUt")


def _nur_namen_mit(anfang: str) -> list[str]:
    """Verbotsregeln für jede Datei, deren Name nicht mit `anfang` beginnt (nur Kleinbuchstaben, Ziffern, `-`).

    Grok liest überall ohne Rückfrage, Verbote gewinnen immer und kennen keine Ausnahmen (22-permissions-and-safety.md in
    ~/.grok/docs). „Alles außer den Fotos“ geht darum nur als Gegenteil des Namens, Zeichen für Zeichen: `[!b]*`,
    `b[!i]*`, … und die zu kurzen Namen `b`, `bi`, …. `**/` gilt an jedem Ort: andere Laufwerke, Netzpfade, Kurznamen,
    andere Schreibweisen und `~/…` sind mit gesperrt, ohne dass genUt einen Ort kennen muss."""
    return [f"Read(**/{anfang[:i]}[!{zeichen}]*)" for i, zeichen in enumerate(anfang)] + \
           [f"Read(**/{anfang[:i]})" for i in range(1, len(anfang))]


def _neben_dem_weg(oben: Path, ziel: Path) -> list[Path]:
    """Alles in `oben` außer dem, was auf dem Weg zu `ziel` liegt, eine Ebene tief: Verbote kennen keine Ausnahmen."""
    try:
        erster = ziel.relative_to(oben).parts[0]
        return sorted(p for p in oben.iterdir() if p.name != erster)
    except (ValueError, IndexError, OSError):
        return []


def lesesperren(ordner: Path, anfang: str, einheitlich: bool = False) -> list[str]:
    """Verbotsregeln für das Lesewerkzeug: lesbar sind nur Dateien, deren Name mit `anfang` beginnt (die Fotokopien).

    `einheitlich` (Grok ab 2.0, „unified“): Dort verweigert das Lesewerkzeug bei Regeln mit `[…]` auch erlaubte Dateien, deshalb
    gelten Ortsregeln, unter Windows dazu für alles in `AppData/Local` neben dem Temp-Ordner.

    Dazu als zweite Schranke mit einfachen Mustern `Read(<Ort>/**)` für Orte, wo Dateien der Person und genUts Schlüssel
    liegen, nie für den Arbeitsordner selbst."""
    ordner = ordner.resolve()
    regeln = [] if einheitlich else _nur_namen_mit(anfang)
    regeln += ["Read(~/**)"] if not ordner.is_relative_to(Path.home().resolve()) else [f"Read(~/{o}/**)" for o in _PRIVATE_ORTE]
    orte = [o.resolve() for o in (projekte_ordner(), WURZEL, daten_ordner(), config_pfad().parent)]   # `.env` im Datenordner
    if os.name != "nt":
        # Aufgelöst (macOS: /var und /tmp sind Verweise nach /private): Was den Arbeitsordner enthält, fällt unten weg
        orte += [Path(o).resolve() for o in ("/proc", "/mnt", "/media", "/run/media", "/srv", "/Volumes", "/etc", "/opt", "/var", "/tmp")]
    # `)` beendet bei Grok die Regel, wenn kein `\` davor steht
    pfade = [glob.escape(o.as_posix()).replace(")", "\\)") for o in dict.fromkeys(orte) if not ordner.is_relative_to(o)]
    regeln += [f"Read({p}/**)" for p in pfade]
    lokal = Path.home().resolve() / "AppData" / "Local"
    if einheitlich and ordner.is_relative_to(lokal):
        for nachbar in _neben_dem_weg(lokal, ordner):
            p = glob.escape(nachbar.as_posix()).replace(")", "\\)")
            regeln += [f"Read({p})", f"Read({p}/**)"]
    return regeln


def _ordner_loeschen(ordner: Path) -> None:
    shutil.rmtree(ordner, ignore_errors=True)   # Windows: ein noch offener Griff darf genut nicht anhalten


# ---------------------------------------------------------------- Ausgabe lesen (R-C3)

@dataclass
class _Ergebnis:
    antwort: str | None = None
    fehler: str | None = None          # Fehlertext aus der Ausgabe (Ereignis, is_error, outcome)
    eingabe: int | None = None         # Tokens inkl. Cache
    ausgabe: int | None = None


def _zahl(wert) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else None


def _summe(usage: dict, schluessel: tuple[str, ...]) -> int | None:
    teile = [_zahl(usage.get(k)) for k in schluessel]
    teile = [t for t in teile if t is not None]
    return sum(teile) if teile else None


def _codex_lesen(stdout: str, ordner: Path) -> _Ergebnis:
    """stdout = JSON-Zeilen (`codex exec --json`); die Antwort steht bevorzugt in `antwort.txt` (`-o`)."""
    erg = _Ergebnis()
    fehler: list[str] = []
    gescheitert = False
    for zeile in stdout.splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        typ = e.get("type")
        if typ == "item.completed":
            item = e.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                erg.antwort = item["text"]
        elif typ == "turn.completed" and isinstance(e.get("usage"), dict):
            usage = e["usage"]
            erg.eingabe = _summe(usage, ("input_tokens", "cached_input_tokens", "cache_write_input_tokens"))
            erg.ausgabe = _zahl(usage.get("output_tokens"))
        elif typ == "error":
            fehler.append(str(e.get("message") or "Fehler"))
        elif typ == "turn.failed":
            gescheitert = True
            f = e.get("error")
            fehler.append(str((f.get("message") if isinstance(f, dict) else f) or "Fehler"))
    datei = ordner / ANTWORT_ZIEL["codex_jsonl"]
    if datei.is_file():
        text = datei.read_text(encoding="utf-8", errors="replace")
        if text.strip():
            erg.antwort = text
    # Ein `error`-Ereignis allein (z. B. „Reconnecting …“) ist kein Fehler, wenn danach eine Antwort kam
    if gescheitert or (fehler and not (erg.antwort or "").strip()):
        erg.fehler = "\n".join(dict.fromkeys(fehler))
    return erg


def _grok_lesen(stdout: str, ordner: Path) -> _Ergebnis:
    """stdout = ein JSON-Objekt (`--output-format json`): `result` bzw. `text`, `is_error`, `usage`."""
    erg = _Ergebnis()
    try:
        daten = json.loads(stdout)
    except ValueError:
        return erg
    if not isinstance(daten, dict):
        return erg
    if isinstance(daten.get("usage"), dict):
        usage = daten["usage"]
        erg.eingabe = _summe(usage, ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        erg.ausgabe = _zahl(usage.get("output_tokens"))
    text = daten.get("result") if isinstance(daten.get("result"), str) else daten.get("text")
    if daten.get("is_error"):
        erg.fehler = str(text or daten.get("subtype") or "Fehler")
    elif isinstance(text, str):
        erg.antwort = text
    return erg


def _vibe_lesen(stdout: str, ordner: Path) -> _Ergebnis:
    """stdout = JSON-Liste der Nachrichten (`--output json`); `export/export.json` mit `outcome`, `error`, `usage`."""
    erg = _Ergebnis()
    try:
        eintraege = json.loads(stdout)
    except ValueError:
        eintraege = None
    if isinstance(eintraege, list):
        for e in eintraege:
            if not isinstance(e, dict) or e.get("role") != "assistant":
                continue
            inhalt = e.get("content")
            if isinstance(inhalt, str):
                text = inhalt
            elif isinstance(inhalt, list):
                text = "".join(t.get("text") or "" for t in inhalt
                               if isinstance(t, dict) and t.get("type") == "text" and isinstance(t.get("text"), str))
            else:
                continue
            erg.antwort = text
    datei = ordner / ANTWORT_ZIEL["vibe_json"] / "export.json"
    try:
        export = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        export = None
    if isinstance(export, dict):
        if isinstance(export.get("usage"), dict):
            erg.eingabe = _zahl(export["usage"].get("input_tokens"))     # enthält den Cache schon
            erg.ausgabe = _zahl(export["usage"].get("output_tokens"))
        if export.get("outcome") not in (None, "finished"):
            erg.fehler = str(export.get("error") or export.get("outcome"))
    return erg


LESER = {"codex_jsonl": _codex_lesen, "grok_json": _grok_lesen, "vibe_json": _vibe_lesen}


class _SchemaAbgelehnt(ModellFehler):
    """Codex hat `--output-schema` abgelehnt: einmal mit Schema im Prompt wiederholen (FR-065)."""


# ---------------------------------------------------------------- Adapter

class CliProgramm:
    def __init__(self, ki: str, anzeige: str, vorlage: CliVorlage, modell: str = ""):
        self.name = ki
        self.anzeige = anzeige
        self.vorlage = vorlage
        self.modell = (modell or "").strip()
        self.programm = programmname(vorlage)
        self._befehl: str | None = None
        self._features: list[str] = []
        self._vorab_ok = False
        self._einheitlich: bool | None = None     # Grok ab 2.0, erst beim ersten Bedarf gefragt
        self._schema_im_prompt = False     # nach einer Ablehnung des Schema-Flags für die Lebensdauer der Instanz

    # ------------------------------------------------------------ Prüfung vor dem ersten Aufruf

    def _lokal(self, cmd: list[str], cwd: Path | None = None) -> tuple[str, str, int]:
        return prozess.ausfuehren(cmd, "", cwd, umgebung(self.vorlage), VORAB_ZEITLIMIT,
                                  f"{self.anzeige} arbeitet", self.programm)

    def vorab(self) -> None:
        """Einmal je Instanz, lokal und ohne Kontingent: Programm gefunden, keine Sperrdatei, angemeldet, Abschottung
        möglich (Codex-Features, Grok `inspect`). Fehler: `ModellFehler` (Abschottung ohne `art`)."""
        if self._vorab_ok:
            return
        lauf.aktuell().pruefen()
        v = self.vorlage
        gefunden = befehl(v)
        if not gefunden:
            raise ModellFehler(tx("Das Programm {programm} wurde nicht gefunden ({befehl}).",
                                  programm=self.programm, befehl=v.befehl), art="programm_fehlt")
        pfad = shutil.which(gefunden) or gefunden   # Windows: `codex` → `codex.cmd`
        if self.modell.startswith("-") or any(z.isspace() for z in self.modell):
            raise ModellFehler(tx("Der Modellname für {programm} ist ungültig: {modell}",
                                  programm=self.programm, modell=self.modell[:60]))
        home = home_ordner(v)
        if any((home / name).exists() for name in v.sperrdateien):
            raise ModellFehler(v.sperrhinweis or tx("genUt kann die Einstellungen von {programm} nicht abschalten.",
                                                    programm=self.programm))
        if anmeldung(v, pfad) == "nein":
            raise ModellFehler(tx("{programm} ist nicht angemeldet. Melde dich im Terminal mit „{anmelden}“ an.",
                                  programm=self.programm, anmelden=v.anmelden),
                               art="nicht_angemeldet")
        features: list[str] = []
        if v.features_aus:
            features = self._features_pruefen(pfad)
        if v.inspect:
            self._inspect_pruefen(pfad)
        self._befehl, self._features, self._vorab_ok = pfad, features, True

    def _ist_einheitlich(self) -> bool:
        """Grok gibt es zweimal: bis 1.x und ab 2.0 („unified“, ein anderes Programm mit dem Werkzeug `Read`). Lässt sich
        die Version nicht lesen, gilt die strengere alte Fassung: Dann scheitert höchstens das Lesen der Fotos."""
        if self._einheitlich is None:
            try:
                stdout, stderr, _ = self._lokal([self._befehl or self.vorlage.befehl, "--version"])
            except ModellFehler:
                stdout, stderr = "", ""
            text = (stdout + stderr).lower()
            self._einheitlich = "[unified]" in text or re.match(r"grok ([2-9]|\d\d)\.", text) is not None
        return self._einheitlich

    def _features_pruefen(self, pfad: str) -> list[str]:
        """Codex: alle Pflicht-Features muss die Version kennen (ein unbekanntes bei `--disable` wäre ein Fehler);
        die übrigen nur abschalten, wenn es sie gibt."""
        stdout, stderr, code = self._lokal([pfad, "features", "list"])
        namen = {z.split()[0] for z in stdout.splitlines() if z.split()}
        fehlen = [f for f in self.vorlage.features_aus if f not in namen]
        if code != 0 or fehlen:
            grund = (tx("diese Version kennt {namen} nicht", namen=", ".join(f"„{f}“" for f in fehlen)) if fehlen and code == 0
                     else tx("die Liste der Einstellungen ließ sich nicht lesen"))
            raise ModellFehler(tx("genUt kann die Einstellungen von {programm} nicht abschalten: {grund} (vielleicht "
                                  "eine neue Version). Bitte melde das.", programm=self.programm, grund=grund))
        return [*self.vorlage.features_aus, *(f for f in self.vorlage.features_aus_wenn_da if f in namen)]

    def _inspect_pruefen(self, pfad: str) -> None:
        """Grok: `grok inspect --json` in einem leeren Ordner mit der Aufrufumgebung; jeder Eintrag unter Anweisungen,
        Hooks und MCP-Servern muss abgeschaltet sein."""
        ordner = Path(tempfile.mkdtemp(prefix="genut-cli-"))
        try:
            stdout, _, code = self._lokal([pfad, "inspect", "--json"], ordner)
        finally:
            _ordner_loeschen(ordner)
        aktiv: list[str] = []
        try:
            daten = json.loads(stdout) if code == 0 else None
            if not isinstance(daten, dict):
                raise ValueError
            for liste in INSPECT_LISTEN:
                eintraege = daten.get(liste) or []
                if not isinstance(eintraege, list):
                    raise ValueError
                if any(not (isinstance(e, dict) and e.get("disabled") is True) for e in eintraege):
                    aktiv.append(liste)
            grund = f"aktiv bleiben: {', '.join(aktiv)}" if aktiv else ""
        except ValueError:
            grund = tx("die Prüfung ließ sich nicht lesen")
        if grund:
            raise ModellFehler(tx("genUt kann die Einstellungen deines {programm}-Programms nicht abschalten "
                                  "({grund}). Vielleicht hat eine neue Version die Schalter geändert. Bitte melde "
                                  "das.", programm=self.programm, grund=grund))

    # ------------------------------------------------------------ ein Aufruf

    def _bild_hinweis(self, kopien: list[Path]) -> str:
        if not kopien:
            return ""
        if self.vorlage.bild_weg == "flag":
            return anhang_hinweis(kopien)
        zeilen = "\n".join(f"- {k.name}" for k in kopien)
        werkzeug = "Read" if self.vorlage.lesesperre_flag and self._ist_einheitlich() else "read_file"
        return (f"Lies zuerst diese Fotos (in dieser Reihenfolge) mit dem Lese-Werkzeug {werkzeug}. "
                "Benutze sonst keine Werkzeuge.\n" + zeilen)

    def _befehlszeile(self, ordner: Path, kopien: list[Path], mit_flag: bool, anfang: str) -> list[str]:
        v = self.vorlage
        cmd = [self._befehl or v.befehl, *v.argumente, *(v.mit_fotos if kopien else v.ohne_fotos)]
        if v.lesesperre_flag:
            einheitlich = self._ist_einheitlich()
            regeln = lesesperren(ordner, anfang, einheitlich)
            if einheitlich:     # MCP-Werkzeuge bleiben trotz `--tools` an; ohne Fotos auch kein `Read`
                regeln += ["MCPTool(*)"] + ([] if kopien else ["Read"])
            for regel in regeln:
                cmd += [v.lesesperre_flag, regel]
        for f in self._features:
            cmd += ["--disable", f]
        if self.modell and v.modell_flag:
            cmd += [v.modell_flag, self.modell]
        if v.runden_flag:
            cmd += [v.runden_flag, str(len(kopien) + v.runden_extra)]
        if v.antwort_flag:
            cmd += [v.antwort_flag, str(ordner / ANTWORT_ZIEL[v.ausgabe])]
        if mit_flag and v.schema_datei_flag:
            cmd += [v.schema_datei_flag, str(ordner / "schema.json")]
        if v.prompt_weg == "datei" and v.prompt_datei_flag:
            cmd += [v.prompt_datei_flag, str(ordner / "prompt.txt")]
        if v.bild_weg == "flag" and v.bild_flag:
            # Codex' `-i` schluckt alle folgenden Werte bis zum nächsten Schalter: die Paare stehen vor `-C`
            for k in kopien:
                cmd += [v.bild_flag, k.name]
        cmd += [v.ordner_flag, str(ordner)]
        if v.prompt_weg == "stdin" and v.prompt_stdin_argument:
            cmd.append(v.prompt_stdin_argument)
        return cmd

    def _auszug(self, text: str, ordner: Path) -> str:
        for pfad in dict.fromkeys((str(ordner.resolve()), str(ordner))):
            text = text.replace(pfad, "<ordner>")
        home = str(Path.home())
        if len(home) > 1:
            text = text.replace(home, "~")
        return text.strip()[-AUSZUG:]

    def _einmal(self, prompt: str, bilder: list[Path], schema: dict | None, mit_flag: bool) -> str:
        v = self.vorlage
        ordner = Path(tempfile.mkdtemp(prefix="genut-cli-")).resolve()   # derselbe Pfad wie in den Verboten
        try:
            # Grok darf nur Dateien mit diesem Namensanfang lesen: zufällig, damit es sonst nirgends eine gibt
            anfang = f"bild-{secrets.token_hex(4)}-" if v.lesesperre_flag else "bild-"
            kopien = []
            for i, bild in enumerate(bilder, 1):
                kopie = ordner / f"{anfang}{i:02d}{Path(bild).suffix.lower()}"
                shutil.copyfile(bild, kopie)
                kopien.append(kopie)
            text = bild_hinweis_einsetzen(prompt, self._bild_hinweis(kopien))
            if schema is not None:
                if mit_flag:
                    (ordner / "schema.json").write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
                else:
                    text = schema_im_prompt(text, schema)
            if v.prompt_weg == "datei":
                (ordner / "prompt.txt").write_text(text, encoding="utf-8")
                eingabe = ""
            else:
                eingabe = text
            cmd = self._befehlszeile(ordner, kopien, mit_flag, anfang)
            zeitlimit = ZEITLIMIT if ZEITLIMIT is not None else v.zeitlimit
            stdout, stderr, code = prozess.ausfuehren(
                cmd, eingabe, ordner, umgebung(v), zeitlimit, f"{self.anzeige} arbeitet", self.programm,
                fehlt_text=tx("Das Programm {programm} wurde nicht gefunden ({befehl}).",
                              programm=self.programm, befehl=v.befehl))
            return self._auswerten(stdout, stderr, code, ordner, mit_flag)
        finally:
            _ordner_loeschen(ordner)

    def _auswerten(self, stdout: str, stderr: str, code: int, ordner: Path, mit_flag: bool) -> str:
        v = self.vorlage
        erg = LESER[v.ausgabe](stdout, ordner)
        if erg.eingabe is not None or erg.ausgabe is not None:
            lauf.aktuell().verbrauch(erg.eingabe, erg.ausgabe)
        if code != 0 or erg.fehler:
            klein = "\n".join(t for t in (erg.fehler, stderr, stdout) if t).lower()
            auszug = self._auszug(erg.fehler or stderr or stdout, ordner) or f"Exit {code}"
            if mit_flag and any(m in klein for m in v.schema_ablehnung):
                raise _SchemaAbgelehnt(tx("{anzeige} meldet Fehler: {auszug}", anzeige=self.anzeige, auszug=auszug))
            art = next((a for muster, a in v.fehlermuster if muster in klein), None)
            if art is None and code == 2 and any(m in klein for m in ARGUMENT_FEHLER):
                raise ModellFehler(ARGUMENT_FEHLER_TEXT)
            raise ModellFehler(tx("{anzeige} meldet Fehler: {auszug}", anzeige=self.anzeige, auszug=auszug), art=art)
        antwort = (erg.antwort or "").strip()
        if not antwort:
            raise ModellFehler(tx("{anzeige} hat keine Antwort geliefert.", anzeige=self.anzeige), art="antwort_ungueltig")
        return antwort

    def _aufruf(self, prompt: str, bilder: list[Path], schema: dict | None) -> str:
        self.vorab()
        mit_flag = schema is not None and self.vorlage.schema_weg == "flag" and not self._schema_im_prompt
        try:
            return self._einmal(prompt, bilder, schema, mit_flag)
        except _SchemaAbgelehnt:
            # Höchstens eine Wiederholung je Aufruf; spätere Aufrufe lassen das Flag gleich weg (FR-065)
            self._schema_im_prompt = True
            return self._einmal(prompt, bilder, schema, False)

    def text(self, prompt: str, bilder: list[Path]) -> str:
        return self._aufruf(prompt, bilder, None)

    def json(self, prompt: str, schema: dict, bilder: list[Path]) -> dict:
        daten = json_aus_text(self._aufruf(prompt, bilder, schema))
        if not isinstance(daten, dict):
            raise ModellFehler(tx("Die Antwort von {anzeige} ist kein JSON-Objekt.", anzeige=self.anzeige))
        return daten
