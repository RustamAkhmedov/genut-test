#!/usr/bin/env python3
"""Fake-Programm, das sich wie `claude -p --output-format json` verhält (Tests und Handproben, kein Kontingent).

Liest den Prompt vollständig von stdin, startet einen Kindprozess, wartet und antwortet je nach Modus.

Umgebungsvariablen:
  FAKE_CLAUDE_PROTOKOLL  Datei, in die der Prompt (stdin) geschrieben wird (angehängt, falls gesetzt)
  FAKE_CLAUDE_PIDS       Datei, in die die PID des Kindprozesses (eine pro Zeile, angehängt) geschrieben wird
  FAKE_CLAUDE_STDERR     Text, der im Modus absturz auf stderr kommt (z. B. um Schwärzen zu prüfen)
  FAKE_CLAUDE_DAUER      Wartezeit in Sekunden vor der Antwort (Standard 0)
  FAKE_CLAUDE_JSON       Pfad zu einer JSON-Datei, deren Inhalt als structured_output kommt (Standard {})
  FAKE_CLAUDE_MODUS      ok (Standard) | absturz (Exit 1, keine Ausgabe, sofort nach dem Lesen)
                         | login | limit | ueberlastet (Fehlerantwort, Exit 1)
"""
import json
import os
import subprocess
import sys
import time


def main() -> int:
    prompt = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    protokoll = os.environ.get("FAKE_CLAUDE_PROTOKOLL")
    if protokoll:
        with open(protokoll, "a", encoding="utf-8") as f:
            f.write(prompt)
    modus = os.environ.get("FAKE_CLAUDE_MODUS", "ok")
    if modus == "absturz":
        stderr = os.environ.get("FAKE_CLAUDE_STDERR")
        if stderr:
            print(stderr, file=sys.stderr)
        return 1

    kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])
    pids = os.environ.get("FAKE_CLAUDE_PIDS")
    if pids:
        with open(pids, "a", encoding="utf-8") as f:
            f.write(f"{kind.pid}\n")
    try:
        time.sleep(float(os.environ.get("FAKE_CLAUDE_DAUER", "0") or 0))
        fehler = {
            "login": "Invalid API key · Please run /login",
            "limit": "Claude AI usage limit reached|1765000000",
            "ueberlastet": 'API Error: 529 {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}',
        }
        if modus in fehler:
            print(json.dumps({"type": "result", "is_error": True, "result": fehler[modus]}))
            return 1
        structured = {}
        pfad = os.environ.get("FAKE_CLAUDE_JSON")
        if pfad:
            with open(pfad, encoding="utf-8") as f:
                structured = json.load(f)
        print(json.dumps({"type": "result", "is_error": False, "result": "Text",
                          "structured_output": structured,
                          "usage": {"input_tokens": 10, "output_tokens": 5}}))
        return 0
    finally:
        kind.kill()


if __name__ == "__main__":
    sys.exit(main())
