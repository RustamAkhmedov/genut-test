#!/usr/bin/env python3
"""Fake-Programm, das sich wie `codex`, `grok` und `vibe` verhält (009-Nachtrag CLI, plan R-C9; Tests und Handproben,
kein Kontingent). Die Ausgabeformate entsprechen den Rohausgaben der Handprobe (`specs/planung-2026-12-17-cli-anbieter/
probe-roh/`), die Schalter dem verifizierten Stand (codex-cli 0.178.0, grok 1.0.112, vibe 3.2.4).

Aufruf über Wrapper (`tests/fixtures/fake_cli_bin.py` erzeugt `codex`, `grok`, `vibe`, unter Windows `.cmd`), der
`FAKE_CLI_PROGRAMM` setzt. Unbekannte Schalter und Grok `-p` + `--prompt-file` enden wie bei clap mit Exit 2.

Umgebungsvariablen:
  FAKE_CLI_PROGRAMM   codex | grok | vibe (vom Wrapper gesetzt)
  FAKE_CLI_MODUS      ok (Standard) | nicht_angemeldet | limit | ueberlastet | langsam (schläft FAKE_CLI_DAUER, Standard
                      60 s, mit Kindprozess) | kaputt (Müll auf stdout, Exit 1) | text_davor (Text vor dem JSON) |
                      schema_abgelehnt (Codex lehnt `--output-schema` ab) | hooks_aktiv (Grok `inspect` zeigt aktive Hooks)
  FAKE_CLI_ANTWORT    Datei mit dem Antworttext (Standard: {"a": 1})
  FAKE_CLI_PROTOKOLL  Datei; je Aufruf eine JSON-Zeile: programm, argv, cwd, dateien (relativ zum cwd), umgebung
                      (ausgewählte Variablen), stdin (Text), prompt_datei (Text der --prompt-file)
  FAKE_CLI_PIDS       Datei, in die die PID des Kindprozesses (Modus langsam) angehängt wird
  FAKE_CLI_DAUER      Wartezeit in Sekunden vor der Antwort (Standard 0; im Modus langsam 60)
  FAKE_CLI_ANGEMELDET 0 = `login status` meldet „Not logged in“, ohne dass der Modus es für Aufrufe erzwingt
  FAKE_CLI_FEATURES_FEHLEN  Komma-Liste von Codex-Features, die `features list` und `--disable` nicht kennen
  FAKE_CLI_STDERR     Text, der im Modus kaputt auf stderr kommt
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

VERSION = {"codex": "codex-cli 0.178.0", "grok": "grok 1.0.112 (87734434fd21) [stable]", "vibe": "vibe 3.2.4"}

# Auf Rustams Laptop mit `codex features list` gelesen (0.178.0), gekürzt auf das, was genut anfasst, und ein paar mehr.
CODEX_FEATURES = ("shell_tool", "unified_exec", "hooks", "plugins", "apps", "browser_use", "browser_use_external",
                  "browser_use_full_cdp_access", "computer_use", "image_generation", "view_image", "multi_agent",
                  "in_app_browser", "in_app_chat", "in_app_dictation", "in_app_local_automation", "in_app_updates",
                  "in_app_voice", "skill_mcp_dependency_install", "tool_suggest", "remote_plugin", "plugin_sharing",
                  "goals", "sleep_tool", "code_mode_host", "memories")

SPEZ = {  # Schalter → Anzahl der Werte (0, 1, "*" = so viele, wie folgen)
    "codex": {"exec": 0, "--skip-git-repo-check": 0, "--ephemeral": 0, "-s": 1, "--ignore-user-config": 0,
              "--ignore-rules": 0, "--json": 0, "-c": 1, "--enable": 1, "--disable": 1, "-C": 1, "-o": 1,
              "--output-schema": 1, "-i": "*", "-m": 1, "--color": 1, "--trust": 0},
    "grok": {"--prompt-file": 1, "--output-format": 1, "--tools": 1, "--no-subagents": 0, "--no-memory": 0,
             "--no-plan": 0, "--disable-web-search": 0, "--cwd": 1, "--max-turns": 1, "-m": 1, "--json-schema": 1,
             "-p": 0, "--single": 0, "--always-approve": 0, "--sandbox": 1, "--allow": 1, "--deny": 1},
    "vibe": {"-p": 0, "--prompt-file": 1, "--output": 1, "--enabled-tools": 1, "--disabled-tools": 1, "--trust": 0,
             "--workdir": 1, "--output-dir": 1, "--max-turns": 1, "--model": 1, "--max-price": 1, "--max-tokens": 1,
             "--time-limit": 1, "--system-prompt-file": 1, "--auto-approve": 0},
}
FRAGE_ENV = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY",
             "ANTHROPIC_API_KEY", "HOME", "CODEX_HOME", "GROK_HOME", "VIBE_HOME")


def fehler_clap(programm: str, text: str) -> int:
    print(f"error: {text}\n\nUsage: {programm} [OPTIONS] [PROMPT]...\n\nFor more information, try '--help'.",
          file=sys.stderr)
    return 2


def parsen(programm: str, argv: list[str]) -> tuple[dict[str, list[str]], list[str], str | None]:
    """→ (Schalter → Werte, Positionsargumente, Fehlertext). Wie clap: unbekannter Schalter → Fehler."""
    spez = SPEZ[programm]
    schalter: dict[str, list[str]] = {}
    positionen: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in spez:
            n = spez[a]
            if n == "*":
                werte = []
                while i + 1 < len(argv) and (not argv[i + 1].startswith("-") or argv[i + 1] == "-"):
                    werte.append(argv[i + 1])
                    i += 1
                if not werte:
                    return schalter, positionen, f"a value is required for '{a} <FILE>...' but none was supplied"
            elif n == 1:
                if i + 1 >= len(argv):
                    return schalter, positionen, f"a value is required for '{a} <VALUE>' but none was supplied"
                werte = [argv[i + 1]]
                i += 1
            else:
                werte = []
            schalter.setdefault(a, []).extend(werte)
        elif a.startswith("-") and a != "-":
            return schalter, positionen, f"unexpected argument '{a}' found"
        else:
            positionen.append(a)
        i += 1
    return schalter, positionen, None


def protokollieren(programm: str, argv: list[str], stdin_text: str | None, prompt_datei: str | None) -> None:
    pfad = os.environ.get("FAKE_CLI_PROTOKOLL")
    if not pfad:
        return
    cwd = Path.cwd()
    dateien = sorted(str(p.relative_to(cwd)).replace(os.sep, "/") for p in cwd.rglob("*") if p.is_file())
    umgebung = {k: v for k, v in os.environ.items()
                if k.startswith(("GENUT_", "GROK_", "VIBE_", "FAKE_CLI_")) or k in FRAGE_ENV}
    with open(pfad, "a", encoding="utf-8") as f:
        f.write(json.dumps({"programm": programm, "argv": argv, "cwd": str(cwd), "dateien": dateien,
                            "umgebung": umgebung, "stdin": stdin_text, "prompt_datei": prompt_datei,
                            "pid": os.getpid()}, ensure_ascii=False) + "\n")


def antwort_text() -> str:
    pfad = os.environ.get("FAKE_CLI_ANTWORT")
    if pfad:
        with open(pfad, encoding="utf-8") as f:
            return f.read()
    return '{"a": 1}'


def warten() -> None:
    """Startet einen Kindprozess (für die Abbruchprüfung des Prozessbaums) und schläft die eingestellte Zeit."""
    modus = os.environ.get("FAKE_CLI_MODUS", "ok")
    dauer = float(os.environ.get("FAKE_CLI_DAUER") or (60 if modus == "langsam" else 0))
    if modus != "langsam" and not dauer:
        return
    kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])
    pids = os.environ.get("FAKE_CLI_PIDS")
    if pids:
        with open(pids, "a", encoding="utf-8") as f:
            f.write(f"{kind.pid}\n")
    try:
        time.sleep(dauer)
    finally:
        kind.kill()


# ---------------------------------------------------------------- Codex

def codex(argv: list[str]) -> int:
    modus = os.environ.get("FAKE_CLI_MODUS", "ok")
    fehlen = set(filter(None, os.environ.get("FAKE_CLI_FEATURES_FEHLEN", "").split(",")))
    if argv[:1] == ["--version"]:
        print(VERSION["codex"])
        return 0
    if argv[:2] == ["login", "status"]:
        if modus == "nicht_angemeldet" or os.environ.get("FAKE_CLI_ANGEMELDET") == "0":
            print("Not logged in", file=sys.stderr)
            return 1
        print("Logged in using ChatGPT")
        return 0
    if argv[:2] == ["features", "list"]:
        for f in CODEX_FEATURES:
            if f not in fehlen:
                print(f"{f:<40} {'stable':<18} true")
        return 0
    schalter, positionen, fehler = parsen("codex", argv)
    if fehler:
        return fehler_clap("codex", fehler)
    if "exec" not in schalter:
        return fehler_clap("codex", "nur `codex exec` ist nachgebildet")
    if schalter.get("-s", ["read-only"])[0] not in ("read-only", "workspace-write", "danger-full-access"):
        return fehler_clap("codex", f"invalid value '{schalter['-s'][0]}' for '--sandbox <SANDBOX_MODE>'")
    for f in schalter.get("--disable", []) + schalter.get("--enable", []):
        if f in fehlen or f not in CODEX_FEATURES:
            print(f"Error: Unknown feature flag: {f}", file=sys.stderr)
            return 1
    stdin_text = sys.stdin.read() if ("-" in positionen or not positionen) else None
    protokollieren("codex", argv, stdin_text, None)
    warten()
    ausgabe_datei = (schalter.get("-o") or [None])[0]

    def ereignis(**kw) -> None:
        print(json.dumps(kw, ensure_ascii=False))

    ereignis(type="thread.started", thread_id="01a284a0-0000-7000-8000-000000000000")
    ereignis(type="turn.started")
    if modus == "schema_abgelehnt" and "--output-schema" in schalter:
        meldung = ("Invalid schema for response_format 'codex_output_schema': In context=(), "
                   "'additionalProperties' is required to be supplied and to be false.")
        ereignis(type="error", message=meldung)
        ereignis(type="turn.failed", error={"message": meldung})
        print(meldung, file=sys.stderr)
        return 1
    fehler_texte = {
        "nicht_angemeldet": "Not logged in. Run `codex login` to sign in.",
        "limit": "You've hit your usage limit. Upgrade to Pro or try again at 3:00 PM.",
        "ueberlastet": '{"error":{"code":"server_overloaded","message":"Our servers are currently overloaded."}}',
    }
    if modus in fehler_texte:
        ereignis(type="error", message=fehler_texte[modus])
        ereignis(type="turn.failed", error={"message": fehler_texte[modus]})
        print(f"ERROR: {fehler_texte[modus]}", file=sys.stderr)
        return 1
    if modus == "kaputt":
        print("das ist kein JSON-Ereignis")
        print(os.environ.get("FAKE_CLI_STDERR", ""), file=sys.stderr)
        return 1
    text = antwort_text()
    if modus == "text_davor":
        text = "Ich lese die Zahl auf dem Bild.\n\n" + text
    ereignis(type="item.completed", item={"id": "item_0", "type": "agent_message", "text": text,
                                          "phase": "final_answer"})
    ereignis(type="turn.completed", usage={"input_tokens": 100, "cached_input_tokens": 20,
                                           "cache_write_input_tokens": 0, "output_tokens": 10,
                                           "reasoning_output_tokens": 0})
    if ausgabe_datei:
        Path(ausgabe_datei).write_text(text, encoding="utf-8")
    return 0


# ---------------------------------------------------------------- Grok

def grok_inspect(json_ausgabe: bool) -> int:
    modus = os.environ.get("FAKE_CLI_MODUS", "ok")
    aus = all(os.environ.get(f"GROK_{a}_{t}_ENABLED") == "0" for a in ("CLAUDE", "CODEX", "CURSOR")
              for t in ("SKILLS", "RULES", "AGENTS", "MCPS", "HOOKS", "SESSIONS"))
    hook_aktiv = modus == "hooks_aktiv" or not aus
    daten = {
        "grokVersion": "1.0.112", "cwd": str(Path.cwd()), "projectTrusted": True,
        "projectInstructions": [{"path": "/home/test/.claude/CLAUDE.md", "scope": "global", "vendor": "claude",
                                 "disabled": aus, "compatibilityStatus": "disabled" if aus else "active"}],
        "hooks": [{"event": "session_start", "hookType": "command", "target": "python3 hook.py",
                   "vendor": "claude", "disabled": not hook_aktiv,
                   "compatibilityStatus": "active" if hook_aktiv else "disabled"}],
        "mcpServers": [{"name": "beispiel", "transport": "stdio", "vendor": "claude", "disabled": aus,
                        "compatibilityStatus": "disabled" if aus else "active"}],
        "skills": [], "agents": [], "plugins": [], "marketplaces": [], "lspServers": [],
    }
    if json_ausgabe:
        print(json.dumps(daten, ensure_ascii=False, indent=2))
    else:
        print("  Hooks (1)\n  └ command  user [claude]" + ("" if hook_aktiv else " [disabled]"))
    return 0


def grok(argv: list[str]) -> int:
    modus = os.environ.get("FAKE_CLI_MODUS", "ok")
    if argv[:1] in (["--version"], ["-v"], ["version"]):
        print(VERSION["grok"])
        return 0
    if argv[:1] == ["inspect"]:
        return grok_inspect("--json" in argv)
    schalter, positionen, fehler = parsen("grok", argv)
    if fehler:
        return fehler_clap("grok", fehler)
    if ("-p" in schalter or "--single" in schalter) and "--prompt-file" in schalter:
        return fehler_clap("grok", "the argument '--single [<PROMPT>]' cannot be used with '--prompt-file <PATH>'")
    if "--prompt-file" not in schalter:
        return fehler_clap("grok", "nur der Aufruf mit `--prompt-file` ist nachgebildet")
    prompt_datei = Path(schalter["--prompt-file"][0]).read_text(encoding="utf-8")
    sys.stdin.read()   # stdin ist zu: EOF
    protokollieren("grok", argv, None, prompt_datei)
    warten()
    fehler_texte = {
        "nicht_angemeldet": "Authentication required. Run `grok login` to re-authenticate.",
        "limit": "subscription:free-usage-exhausted: You have reached your usage limit.",
        "ueberlastet": "Grok is temporarily overloaded. Please try again in a moment. (HTTP 503)",
    }
    if modus in fehler_texte:
        print(json.dumps({"type": "result", "subtype": "error", "is_error": True, "result": fehler_texte[modus]}))
        print(fehler_texte[modus], file=sys.stderr)
        return 1
    if modus == "kaputt":
        print("das ist kein JSON")
        print(os.environ.get("FAKE_CLI_STDERR", ""), file=sys.stderr)
        return 1
    text = antwort_text()
    if modus == "text_davor":
        text = "Ich lese die Zahl auf dem Bild.\n\n" + text
    print(json.dumps({
        "text": text, "stopReason": "end_turn", "sessionId": "01a284a1-0000-7000-8000-000000000000",
        "cwd": str(Path.cwd()),
        "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "cache_creation_input_tokens": 0,
                  "output_tokens": 10, "reasoning_tokens": 5, "total_tokens": 130},
        "num_turns": 2, "total_cost_usd": 0.0336, "type": "result", "subtype": "success", "is_error": False,
        "duration_ms": 5817, "result": text,
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- Vibe

def vibe(argv: list[str]) -> int:
    modus = os.environ.get("FAKE_CLI_MODUS", "ok")
    if argv[:1] in (["--version"], ["-v"]):
        print(VERSION["vibe"])
        return 0
    schalter, positionen, fehler = parsen("vibe", argv)
    if fehler:
        return fehler_clap("vibe", fehler)
    if "--prompt-file" not in schalter:
        return fehler_clap("vibe", "nur der Aufruf mit `--prompt-file` ist nachgebildet")
    if schalter.get("--workdir"):
        os.chdir(schalter["--workdir"][0])
    prompt_datei = Path(schalter["--prompt-file"][0]).read_text(encoding="utf-8")
    sys.stdin.read()
    protokollieren("vibe", argv, None, prompt_datei)
    warten()
    export_ordner = Path(schalter["--output-dir"][0]) if schalter.get("--output-dir") else None

    def export(**kw) -> None:
        if export_ordner is None:
            return
        export_ordner.mkdir(parents=True, exist_ok=True)
        grund = {"outcome": "finished", "stop_reason": None, "error": None, "session_id": "x",
                 "usage": {"input_tokens": 120, "output_tokens": 10, "cached_input_tokens": 20, "total_tokens": 130},
                 "cost_usd": 0.0, "steps": 3, "warnings": [], "schema_version": 1, "vibe_version": "3.2.4",
                 "exit_code": 0}
        grund.update(kw)
        (export_ordner / "export.json").write_text(json.dumps(grund, indent=2), encoding="utf-8")

    fehler_texte = {
        "nicht_angemeldet": "Your Mistral sign-in has expired. Run `vibe --setup` to sign in, then retry.",
        "limit": "Rate limit exceeded for model mistral-large.",
        "ueberlastet": "The model is overloaded. Please try again later.",
    }
    if modus in fehler_texte:
        export(outcome="error", error=fehler_texte[modus], exit_code=1)
        print(fehler_texte[modus], file=sys.stderr)
        return 1
    if modus == "kaputt":
        print("das ist kein JSON")
        print(os.environ.get("FAKE_CLI_STDERR", ""), file=sys.stderr)
        return 1
    text = antwort_text()
    if modus == "text_davor":
        text = "Ich lese die Zahl auf dem Bild.\n\n" + text
    eintraege = [
        {"id": "message-1", "type": "message", "role": "user", "generationStatus": "completed",
         "content": [{"type": "text", "text": prompt_datei}], "source": "turn_start"},
        {"id": "reasoning-1", "type": "reasoning", "text": "Ich lese zuerst das Bild.", "generationStatus": "completed"},
        {"id": "effect-1", "type": "effect", "title": "file_system.read_file", "generationStatus": "completed"},
        {"id": "message-2", "type": "message", "role": "assistant", "generationStatus": "completed",
         "content": [{"type": "text", "text": text}], "source": "harness"},
    ]
    export()
    print(json.dumps(eintraege, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    programm = os.environ.get("FAKE_CLI_PROGRAMM", "")
    if programm not in SPEZ:
        print("FAKE_CLI_PROGRAMM fehlt (codex | grok | vibe); den Wrapper aus fake_cli_bin.py benutzen", file=sys.stderr)
        return 64
    return {"codex": codex, "grok": grok, "vibe": vibe}[programm](sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
