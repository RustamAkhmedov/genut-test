"""Unterprozesse ohne eigenes Konsolenfenster (Feature 013, research R18).

Unter `pythonw.exe` hat genUt keine Konsole. Startet es dann ein Konsolenprogramm (claude, node, git, ollama …),
öffnet Windows dafür jedes Mal ein eigenes schwarzes Fenster. Deshalb übergibt jeder Prozessstart in `genut/`
`**ohne_fenster()` bzw. `**losgeloest()`; `tests/test_konsolenfenster.py` prüft das. Unter Linux und macOS wirkungslos.
"""
from __future__ import annotations

import sys

# Als Zahlen: `subprocess` kennt die Namen nur unter Windows
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def ohne_fenster(weitere_flags: int = 0) -> dict:
    """Zusatz-Argumente für `subprocess.run`/`Popen`; `weitere_flags` gelten ebenso nur unter Windows."""
    return {"creationflags": CREATE_NO_WINDOW | weitere_flags} if sys.platform == "win32" else {}


def losgeloest() -> dict:
    """Für Prozesse, die genUt überleben (`ollama serve`): kein Fenster, und Strg+C am Server trifft sie nicht."""
    return ohne_fenster(DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP) or {"start_new_session": True}
