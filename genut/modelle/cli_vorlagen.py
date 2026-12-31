"""CLI-Vorlagen: Abo-Programme (Codex, Grok Build, Mistral Vibe) als reine Daten (009-Nachtrag CLI, nachtrag-cli-plan.md).

Eine Vorlage sagt dem einen Adapter (`cli_programm.py`), wie das Programm aufgerufen, abgeschottet und gelesen wird
und was der Dialog dazu zeigt. Gemeinsamer Code für alle Versionen (harmlos, wenn es kein `[cli.*]` gibt).

Verifiziert mit codex-cli 0.178.0, grok 1.0.112 und vibe 3.2.4 (Handprobe 2026-12-17, T033 am 2026-12-17: nur lokale
Befehle und ein lokaler Mock-Server, keine Anfrage an einen Anbieter). Die Ergebnisse stehen in
`specs/009-weitere-anbieter-api/nachtrag-cli-plan.md` (R-C2, R-C4, R-C5) und in `DECISIONS.md`.

Sicherheit (Constitution VI): nur das Lese-Werkzeug, fremde Konfiguration aus, keine Schlüssel in der Umgebung; die
Anmeldedaten der Programme liest genut nie (nur ihr Vorhandensein oder ein Statusbefehl).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..sprache import tx

SYSTEME = ("linux", "macos", "windows")

# Die beiden Sätze, die der Dialog bei jedem Abo-Programm zeigt (eine Quelle, auch für den KI-Hinweis in 010).
SICHERHEIT = (tx("genUt startet das Programm nur in einem leeren Ordner mit Kopien deiner Fotos und erlaubt ihm "
                 "nur das Lesen. Deine eigenen Einstellungen (Hooks, MCP-Server) und genuts Schlüssel bleiben draußen."))
VERBRAUCH = (tx("Abo-Programme brauchen pro Anfrage viele Tokens für ihre eigenen Anweisungen (schon bei einer "
                "Mini-Frage 12.000 bis 23.000) und verbrauchen dein Kontingent schneller als eine API. "
                "genUt zeigt nur Tokens, nie Kosten."))
KEINE_PERSONENDATEN = tx("Fotografiere keine Namen oder Personendaten mit.")

# Für alle gleich: Umgebungsvariablen, die das Programm nie sehen soll (genuts Schlüssel und die API-Schlüssel der
# Anbieter, damit das Abo genutzt wird und kein API-Guthaben). Präfix `GENUT_` fliegt immer raus.
UMGEBUNG_ENTFERNEN = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "XAI_API_KEY",
                      "GROK_CODE_XAI_API_KEY", "MISTRAL_API_KEY", "ANTHROPIC_API_KEY")


@dataclass(frozen=True)
class CliVorlage:
    kennung: str                                # codex | grok | vibe
    name: str                                   # Anzeigename der Vorlage
    befehl: str                                 # Programmname im Suchpfad
    orte: tuple[str, ...]                       # weitere bekannte Orte (`~` und Umgebungsvariablen werden aufgelöst)
    prompt_weg: Literal["stdin", "datei"]
    schema_weg: Literal["flag", "prompt"]
    bild_weg: Literal["flag", "lesewerkzeug"]
    ausgabe: Literal["codex_jsonl", "grok_json", "vibe_json"]
    argumente: tuple[str, ...]                  # feste Schalter (Unterbefehl, Abschottung); nie Prompt oder Pfade
    ordner_flag: str                            # Arbeitsordner (der Temp-Ordner)
    prompt_datei_flag: str | None               # nur bei prompt_weg == "datei"
    prompt_stdin_argument: str | None           # nur bei prompt_weg == "stdin": letztes Argument („-“)
    schema_datei_flag: str | None               # nur bei schema_weg == "flag"
    bild_flag: str | None                       # nur bei bild_weg == "flag" (je Foto einmal)
    antwort_flag: str | None                    # Datei bzw. Ordner für die Antwort/den Export (Codex -o, Vibe --output-dir)
    runden_flag: str | None
    modell_flag: str | None
    home: tuple[str, str]                       # (Umgebungsvariable, Standardordner) des Programms
    anmeldung_befehl: tuple[str, ...] | None    # Statusbefehl (lokal, ohne Kontingent); Exit 0 und „ja“-Muster = angemeldet
    anmeldung_ja: str | None                    # Muster (Kleinbuchstaben) in der Ausgabe des Statusbefehls
    anmeldung_dateien: tuple[str, ...]          # sonst: Vorhandensein dieser Dateien im Home (nie gelesen)
    fehlermuster: tuple[tuple[str, str], ...]   # (Muster in Kleinbuchstaben, Fehlerart), von oben nach unten
    installieren: dict[str, str | None]         # System → offizieller Befehl; None = gibt es dort nicht
    anmelden: str                               # Befehl, den die Person selbst im Terminal ausführt
    agb: tuple[Literal["dokumentiert", "unklar"], str, str]   # (Einstufung, Link, Hinweis)
    alter: tuple[str, str]                      # (Satz, Link)
    training: tuple[str, str]                   # (Satz, Link)
    zeitlimit: int = 900
    runden_extra: int = 2                       # Rundengrenze = Fotos + runden_extra (wo es runden_flag gibt)
    mit_fotos: tuple[str, ...] = ()             # Schalter nur bei Aufträgen mit Fotos (Lese-Werkzeug)
    ohne_fotos: tuple[str, ...] = ()            # … und nur ohne Fotos (gar kein Werkzeug)
    lesesperre_flag: str | None = None          # Grok: Verbotsregeln (`cli_programm.lesesperren`)
    umgebung: dict[str, str] = field(default_factory=dict)
    features_aus: tuple[str, ...] = ()          # Codex: müssen in `codex features list` stehen, sonst „Abschottung“
    features_aus_wenn_da: tuple[str, ...] = ()  # Codex: nur abschalten, wenn die Version sie kennt
    schema_ablehnung: tuple[str, ...] = ()      # Muster (Kleinbuchstaben): Programm lehnt das Schema-Flag ab →
                                                # einmal mit Schema im Prompt wiederholen (nur bei schema_weg flag)
    inspect: bool = False                       # Grok: `grok inspect --json` muss alles Fremde als disabled zeigen
    warndateien: tuple[str, ...] = ()           # Dateien im Home, die mitlaufen und im Dialog einen Hinweis auslösen
    warnhinweis: str | None = None
    sperrdateien: tuple[str, ...] = ()          # Dateien im Home, die sich nicht abschalten lassen: Abschottungsfehler
    sperrhinweis: str | None = None
    installieren_hinweis: str | None = None
    hinweise: dict[str, str] = field(default_factory=lambda: {"sicherheit": SICHERHEIT, "verbrauch": VERBRAUCH,
                                                              "personen": KEINE_PERSONENDATEN})


VORLAGEN: dict[str, CliVorlage] = {v.kennung: v for v in (
    CliVorlage(
        kennung="codex", name="Codex (ChatGPT-Abo)", befehl="codex",
        orte=("~/.npm-global/bin", "~/.local/bin", "%APPDATA%\\npm"),
        prompt_weg="stdin", schema_weg="flag", bild_weg="flag", ausgabe="codex_jsonl",
        # `-s read-only` allein erlaubt lesende Shell-Befehle auch außerhalb des Ordners: ohne Shell (T033). Bleiben:
        # apply_patch (die Sandbox verbietet das Schreiben), leere MCP-Ressourcen, eine Uhr. `-c web_search=…`: der
        # Wert ist kein gültiges TOML und gilt dann als Text. `--ignore-user-config` lässt config.toml (MCP, Profile) weg.
        argumente=("exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
                   "--ignore-user-config", "--ignore-rules", "--json", "-c", "web_search=disabled"),
        ordner_flag="-C", prompt_datei_flag=None, prompt_stdin_argument="-",
        schema_datei_flag="--output-schema", bild_flag="-i", antwort_flag="-o",
        runden_flag=None, modell_flag="-m",
        home=("CODEX_HOME", "~/.codex"),
        anmeldung_befehl=("login", "status"), anmeldung_ja="logged in", anmeldung_dateien=(),
        fehlermuster=(
            ("not logged in", "nicht_angemeldet"),
            ("please sign in again", "nicht_angemeldet"),
            ("codex login", "nicht_angemeldet"),
            ("usage limit", "tageslimit"),
            ("usage_limit_exceeded", "tageslimit"),
            ("spend limit", "tageslimit"),
            ("try again at", "tageslimit"),
            ("rate_limit_exceeded", "zu_viele_anfragen"),
            ("too many requests", "zu_viele_anfragen"),
            ("server_overloaded", "ueberlastet"),
            ("overloaded", "ueberlastet"),
            ("model_not_found", "modell_fehlt"),
        ),
        installieren={"linux": "npm install -g @openai/codex", "macos": "npm install -g @openai/codex",
                      "windows": "npm install -g @openai/codex"},
        installieren_hinweis=tx("Braucht Node.js (https://nodejs.org). Auf dem Mac geht auch: brew install --cask codex"),
        anmelden="codex login",
        agb=("dokumentiert", "https://learn.chatgpt.com/docs/non-interactive-mode",
             tx("OpenAI beschreibt den Einsatz in Skripten („nicht interaktiver Modus“) ausdrücklich. genUt ruft das "
                "unveränderte Programm mit deinem eigenen Konto auf.")),
        alter=(tx("OpenAI: ab 13 Jahren (in Österreich ab 14), unter 18 nur mit Erlaubnis der Eltern."),
               "https://openai.com/policies/eu-terms-of-use/"),
        training=(tx("Deine Eingaben können zum Training verwendet werden. Das lässt sich in den ChatGPT-Einstellungen "
                     "abschalten."), "https://help.openai.com/en/articles/11369540"),
        # T033 (codex features list, 0.178.0; Mock-Server-Test mit den Schaltern): diese müssen vorhanden sein
        features_aus=("shell_tool", "unified_exec", "hooks", "plugins", "apps", "browser_use", "computer_use",
                      "image_generation", "view_image"),
        features_aus_wenn_da=("multi_agent", "browser_use_external", "browser_use_full_cdp_access", "in_app_browser",
                              "in_app_chat", "in_app_dictation", "in_app_local_automation", "in_app_updates",
                              "in_app_voice", "skill_mcp_dependency_install", "tool_suggest", "remote_plugin",
                              "plugin_sharing"),
        # Form im Fake, echtes Muster bestätigt T047
        schema_ablehnung=("invalid schema", "invalid_json_schema", "output_schema", "response_format"),
        # Codex lädt die globale Anweisungsdatei immer (auch mit --ignore-user-config): Text, kein Werkzeug.
        # Entscheidung Rustam 2026-12-17: zulassen, im Dialog darauf hinweisen (Constitution 3.2.1).
        warndateien=("AGENTS.md", "AGENTS.override.md"),
        warnhinweis=(tx("Codex lädt deine globale Datei ~/.codex/AGENTS.md immer mit. Ihre Anweisungen fließen in die "
                        "Antworten ein. Werkzeuge, Hooks und MCP-Server von dir bleiben aus.")),
    ),
    CliVorlage(
        kennung="grok", name="Grok Build (SuperGrok)", befehl="grok",
        orte=("~/.local/bin", "~/.grok/bin"),
        # `--json-schema` verhindert das Lesen des Bildes (Handprobe): das Schema steht im Prompt.
        # Kein `-p`: es schließt sich mit `--prompt-file` aus (Exit 2).
        prompt_weg="datei", schema_weg="prompt", bild_weg="lesewerkzeug", ausgabe="grok_json",
        argumente=("--output-format", "json", "--no-subagents", "--no-memory", "--no-plan", "--disable-web-search"),
        # Ein `--tools`-Eintrag ohne echtes Werkzeug ließe alle anderen an: deshalb erlauben und verbieten (Verbot gewinnt).
        # Lesen fragt Grok nie nach, auch außerhalb des Ordners: verboten ist jeder Dateiname außer den Fotokopien.
        # `--sandbox strict` startet nicht überall, lässt /tmp und /var lesbar und wirkt unter Windows nicht (18-sandbox.md
        # in ~/.grok/docs).
        mit_fotos=("--tools", "read_file"),
        ohne_fotos=("--tools", "read_file", "--disallowed-tools", "read_file"), lesesperre_flag="--deny",
        ordner_flag="--cwd", prompt_datei_flag="--prompt-file", prompt_stdin_argument=None,
        schema_datei_flag=None, bild_flag=None, antwort_flag=None,
        runden_flag="--max-turns", modell_flag="-m",
        home=("GROK_HOME", "~/.grok"),
        # Es gibt keinen lokalen Statusbefehl (`grok usage` fragt den Anbieter): nur das Vorhandensein der Datei.
        anmeldung_befehl=None, anmeldung_ja=None, anmeldung_dateien=("auth.json",),
        # Undokumentierte Schalter (aus dem Programm gelesen, mit `grok inspect` bestätigt): fremde Skills, Regeln,
        # Agenten, MCP-Server, Hooks und Sitzungen von Claude, Codex und Cursor abschalten.
        umgebung={f"GROK_{anbieter}_{teil}_ENABLED": "0"
                  for anbieter in ("CLAUDE", "CODEX", "CURSOR")
                  for teil in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS", "SESSIONS")},
        inspect=True,
        fehlermuster=(
            ("grok login", "nicht_angemeldet"),
            ("authentication required", "nicht_angemeldet"),
            ("session expired", "nicht_angemeldet"),
            ("free-usage-exhausted", "tageslimit"),
            ("usage limit", "tageslimit"),
            ("rate limited", "zu_viele_anfragen"),
            ("rate_limit", "zu_viele_anfragen"),
            ("too many requests", "zu_viele_anfragen"),
            ("temporarily overloaded", "ueberlastet"),
            ("overloaded", "ueberlastet"),
        ),
        installieren={"linux": "curl -fsSL https://x.ai/cli/unified/install.sh | bash",
                      "macos": "curl -fsSL https://x.ai/cli/unified/install.sh | bash",
                      "windows": "irm https://x.ai/cli/unified/install.ps1 | iex"},
        anmelden="grok login",
        agb=("dokumentiert", "https://docs.grok.com/build/overview",
             tx("xAI beschreibt Grok Build als Programm für die Einbindung in andere Anwendungen und für Skripte. "
                "genUt ruft das unveränderte Programm mit deinem eigenen Konto auf.")),
        # Die Verbraucher-AGB von xAI ließen sich nicht lesen: Alterssatz neutral (TODO.md).
        alter=(tx("Alter: siehe die Bedingungen von xAI."), "https://docs.grok.com/build/overview"),
        training=(tx("Deine Eingaben können zum Training verwendet werden. Schau in den Einstellungen deines xAI-Kontos, "
                     "ob du das abschalten kannst."), "https://docs.grok.com/build/overview"),
    ),
    CliVorlage(
        kennung="vibe", name="Mistral Vibe", befehl="vibe",
        orte=("~/.local/bin",),
        # `--enabled-tools read_file`: im Headless-Modus sind alle anderen Werkzeuge aus (verifiziert: ein bash-Versuch
        # wurde abgelehnt). `--trust` nur für den Temp-Ordner, damit keine Vertrauensfrage das Programm anhält.
        prompt_weg="datei", schema_weg="prompt", bild_weg="lesewerkzeug", ausgabe="vibe_json",
        # `--approval-policy ask`: Lesen außerhalb des Ordners verlangt eine Freigabe, und ohne Fenster heißt das nein.
        argumente=("-p", "--output", "json", "--trust", "--approval-policy", "ask"),
        mit_fotos=("--enabled-tools", "read_file"), ohne_fotos=("--enabled-tools", "kein_werkzeug"),
        ordner_flag="--workdir", prompt_datei_flag="--prompt-file", prompt_stdin_argument=None,
        schema_datei_flag=None, bild_flag=None, antwort_flag="--output-dir",
        runden_flag="--max-turns", modell_flag="--model",
        home=("VIBE_HOME", "~/.vibe"),
        anmeldung_befehl=None, anmeldung_ja=None,
        anmeldung_dateien=("auth_mechanism.json", "oidc_tokens.json", "oidc_tokens.sealed.json", ".env"),
        # Vibe liest jede Einstellung auch aus VIBE_*-Umgebungsvariablen (höchste Schicht nach dem Admin, T033): MCP,
        # Connectors, Subagenten, Hintergrundprozesse, Telemetrie und Remote-Plugins aus; kein Projektkontext (damit
        # auch keine AGENTS.md aus ~/.vibe und dem Ordner); Skills auf einen nicht vorhandenen Namen beschränkt.
        umgebung={"VIBE_ENABLE_MCP": "false", "VIBE_ENABLE_CONNECTORS": "false", "VIBE_ENABLE_SUBAGENTS": "false",
                  "VIBE_ENABLE_BACKGROUND_PROCESSES": "false", "VIBE_INCLUDE_PROJECT_CONTEXT": "false",
                  "VIBE_ENABLE_TELEMETRY": "false", "VIBE_ENABLE_UPDATE_CHECKS": "false",
                  "VIBE_EXPERIMENTAL_ENABLE_REMOTE_PLUGINS": "false",
                  "VIBE_EXPERIMENTAL_ENABLE_REGISTRY_SKILLS": "false",
                  "VIBE_ENABLED_SKILLS": '["genut-keine-skills"]'},
        # Hooks (hooks.toml) lassen sich nicht abschalten: gibt es die Datei, läuft Vibe nicht.
        sperrdateien=("hooks.toml",),
        sperrhinweis=(tx("Vibe führt die Hooks aus ~/.vibe/hooks.toml immer aus, genUt kann sie nicht abschalten. "
                         "Benenne die Datei um, solange du Vibe über genUt nutzt.")),
        fehlermuster=(
            ("vibe --setup", "nicht_angemeldet"),
            ("missing mistral_api_key", "nicht_angemeldet"),   # echt gesehen ohne Login (Workflow „CLI-Programme“ 2026-12-18)
            ("sign in again", "nicht_angemeldet"),
            ("sign-in has expired", "nicht_angemeldet"),
            ("sign-in was rejected", "nicht_angemeldet"),
            ("rate limit exceeded", "zu_viele_anfragen"),
            ("rate_limit", "zu_viele_anfragen"),
            ("usage limit", "tageslimit"),
            ("overloaded", "ueberlastet"),
        ),
        installieren={"linux": "curl -LsSf https://mistral.ai/vibe/install.sh | bash",
                      "macos": "curl -LsSf https://mistral.ai/vibe/install.sh | bash",
                      "windows": "uv tool install --python 3.14 mistral-vibe"},
        installieren_hinweis="Windows: braucht zuerst uv (https://docs.astral.sh/uv/).",
        anmelden="vibe --setup",
        agb=("unklar", "https://legal.mistral.ai/terms/eu-consumers-terms-of-service",
             tx("Die Verbraucher-AGB von Mistral verbieten, die Produkte mit Angeboten für Dritte zu kombinieren. genUt "
                "versteht die Nutzung als persönliche Nutzung mit deinem eigenen Konto. Das ist kein Rechtsrat, "
                "entscheide selbst.")),
        alter=(tx("Mistral: ab 13 Jahren, als Minderjährige/r mit Erlaubnis der Eltern."),
               "https://help.mistral.ai/en/articles/347631"),
        training=(tx("Deine Eingaben können zum Training verwendet werden. Das lässt sich in deinem Mistral-Konto "
                     "abschalten."), "https://help.mistral.ai/en/articles/455207"),
    ),
)}


def vorlage(kennung: str) -> CliVorlage:
    """Die Vorlage zur Kennung; unbekannt → `KeyError` (CLI-Profile mit unbekannter Vorlage werden nie angelegt)."""
    return VORLAGEN[kennung]
