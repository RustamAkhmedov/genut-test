"""Wrapper `codex`, `grok`, `vibe` für das Fake-Programm `fake_cli.py` und die Fixture `fake_cli` (009-Nachtrag CLI, T032).

Die Wrapper stehen in einem eigenen Ordner, den die Fixture vorne in den `PATH` stellt: genut findet dann „sein“
Programm im Suchpfad, ohne dass ein echtes gebraucht wird. `HOME` (und `CODEX_HOME`, `GROK_HOME`, `VIBE_HOME`) zeigen in
den Temp-Ordner, Anmeldedateien legt `angemeldet()` an bzw. entfernt sie. Kein Test fasst echte Anmeldedaten an.

In einem Test::

    def test_x(fake_cli):
        fake_cli.setze(modus="limit")
        fake_cli.antwort({"zahl": 50})
        ...
        aufruf = fake_cli.aufrufe()[0]      # argv, cwd, dateien, umgebung, stdin, prompt_datei
"""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

FAKE = Path(__file__).with_name("fake_cli.py")
PROGRAMME = ("codex", "grok", "vibe")
# Anmeldedateien je Programm (Name im Home des Programms), so wie die Vorlage sie prüft
ANMELDEDATEI = {"grok": "auth.json", "vibe": "auth_mechanism.json"}


def wrapper_erzeugen(ordner: Path) -> Path:
    """Legt `codex`, `grok`, `vibe` (unter Windows `.cmd`) in `ordner` an und gibt ihn zurück."""
    ordner.mkdir(parents=True, exist_ok=True)
    for name in PROGRAMME:
        if os.name == "nt":
            (ordner / f"{name}.cmd").write_text(
                f'@echo off\r\nset FAKE_CLI_PROGRAMM={name}\r\n"{sys.executable}" "{FAKE}" %*\r\n', encoding="utf-8")
        else:
            datei = ordner / name
            datei.write_text(f'#!/bin/sh\nFAKE_CLI_PROGRAMM={name} exec "{sys.executable}" "{FAKE}" "$@"\n',
                             encoding="utf-8")
            datei.chmod(datei.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return ordner


class FakeCli:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self._mp = monkeypatch
        self.bin = wrapper_erzeugen(tmp_path / "fake-bin")
        self.home = tmp_path / "fake-home"
        self.protokoll_datei = tmp_path / "fake-cli-protokoll.jsonl"
        self.pids = tmp_path / "fake-cli-pids.txt"
        self.antwort_datei = tmp_path / "fake-cli-antwort.txt"
        self.antwort({"a": 1})
        monkeypatch.setenv("PATH", str(self.bin) + os.pathsep + os.environ.get("PATH", ""))
        for name, wert in (("PROTOKOLL", self.protokoll_datei), ("PIDS", self.pids), ("ANTWORT", self.antwort_datei)):
            monkeypatch.setenv(f"FAKE_CLI_{name}", str(wert))
        for name in ("MODUS", "DAUER", "ANGEMELDET", "FEATURES_FEHLEN", "STDERR"):
            monkeypatch.delenv(f"FAKE_CLI_{name}", raising=False)
        self.home.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("USERPROFILE", str(self.home))
        for programm, ordner in (("CODEX", ".codex"), ("GROK", ".grok"), ("VIBE", ".vibe")):
            monkeypatch.setenv(f"{programm}_HOME", str(self.home / ordner))
        for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "XAI_API_KEY", "MISTRAL_API_KEY", "GEMINI_API_KEY"):
            monkeypatch.delenv(name, raising=False)
        for programm in ANMELDEDATEI:
            self.angemeldet(programm, True)

    def setze(self, **werte) -> None:
        """`setze(modus="limit", dauer=2)` setzt `FAKE_CLI_MODUS`, `FAKE_CLI_DAUER` …; `None` entfernt die Variable."""
        for name, wert in werte.items():
            if wert is None:
                self._mp.delenv(f"FAKE_CLI_{name.upper()}", raising=False)
            else:
                self._mp.setenv(f"FAKE_CLI_{name.upper()}", str(wert))

    def antwort(self, antwort: dict | str) -> None:
        text = antwort if isinstance(antwort, str) else json.dumps(antwort, ensure_ascii=False)
        self.antwort_datei.write_text(text, encoding="utf-8")

    def angemeldet(self, programm: str, ja: bool) -> None:
        """Grok und Vibe: legt die Anmeldedatei an bzw. entfernt sie (der Inhalt ist leer, genut liest ihn nie).
        Codex: `login status` meldet „Not logged in“, wenn `ja` falsch ist."""
        if programm == "codex":
            self.setze(angemeldet=None if ja else "0")
            return
        ordner = Path(os.environ[f"{programm.upper()}_HOME"])
        datei = ordner / ANMELDEDATEI[programm]
        if ja:
            ordner.mkdir(parents=True, exist_ok=True)
            datei.write_text("{}", encoding="utf-8")
        elif datei.exists():
            datei.unlink()

    def aufrufe(self, programm: str | None = None) -> list[dict]:
        """Alle protokollierten Aufrufe (`exec`/Hauptaufruf, nicht `--version` & Co.), optional eines Programms."""
        if not self.protokoll_datei.exists():
            return []
        zeilen = [json.loads(z) for z in self.protokoll_datei.read_text(encoding="utf-8").splitlines() if z.strip()]
        return [z for z in zeilen if programm in (None, z["programm"])]

    def kind_pids(self) -> list[int]:
        return [int(z) for z in self.pids.read_text().split()] if self.pids.exists() else []


@pytest.fixture
def fake_cli(tmp_path, monkeypatch) -> FakeCli:
    return FakeCli(tmp_path, monkeypatch)
