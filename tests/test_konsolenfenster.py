"""Unterprozesse öffnen unter Windows kein Konsolenfenster (Feature 013, FR-002, research R18)."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

from genut import prozess

GENUT = Path(prozess.__file__).resolve().parent
STARTER = {"run", "Popen", "check_output", "check_call", "call"}
VARIABLEN = {"_popen", "_run"}          # Modulvariablen (Testhaken), die auf subprocess.* zeigen
HELFER = {"ohne_fenster", "losgeloest"}


def test_nur_unter_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert prozess.ohne_fenster() == {} and prozess.ohne_fenster(0x200) == {}
    assert prozess.losgeloest() == {"start_new_session": True}
    monkeypatch.setattr(sys, "platform", "win32")
    assert prozess.ohne_fenster() == {"creationflags": 0x08000000}
    assert prozess.ohne_fenster(0x200) == {"creationflags": 0x08000200}
    assert prozess.losgeloest() == {"creationflags": 0x08000208}
    assert "start_new_session" not in prozess.losgeloest()


def test_konstante_stimmt():
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        assert prozess.CREATE_NO_WINDOW == subprocess.CREATE_NO_WINDOW


def _ohne_schutz(quelle: str) -> list[int]:
    """Zeilen mit einem Prozessstart, der weder `**ohne_fenster()`/`**losgeloest()` noch `creationflags` übergibt."""
    zeilen = []
    for k in ast.walk(ast.parse(quelle)):
        if not isinstance(k, ast.Call):
            continue
        f = k.func
        startet = (isinstance(f, ast.Attribute) and f.attr in STARTER and isinstance(f.value, ast.Name)
                   and f.value.id == "subprocess") or (isinstance(f, ast.Name) and f.id in VARIABLEN | {"Popen"})
        if startet and not any(
                kw.arg == "creationflags"
                or kw.arg is None and isinstance(kw.value, ast.Call)
                and getattr(kw.value.func, "id", getattr(kw.value.func, "attr", "")) in HELFER
                for kw in k.keywords):
            zeilen.append(k.lineno)
    return zeilen


@pytest.mark.parametrize("quelle, treffer", [
    ("subprocess.run(['x'])", [1]),
    ("\n_popen(['x'], stdin=1)", [2]),
    ("subprocess.Popen(['x'], **kw)", [1]),
    ("subprocess.run(['x'], **ohne_fenster())", []),
    ("subprocess.Popen(['x'], **prozess.losgeloest())", []),
    ("_popen(['x'], creationflags=flags)", []),
    ("p.run()", []),
])
def test_suche_erkennt_aufrufe(quelle, treffer):
    assert _ohne_schutz(quelle) == treffer


def test_kein_aufruf_ohne_schutz():
    fehler = [f"{datei.relative_to(GENUT.parent)}:{zeile}" for datei in sorted(GENUT.rglob("*.py"))
              for zeile in _ohne_schutz(datei.read_text(encoding="utf-8"))]
    assert not fehler, "Prozessstart ohne **ohne_fenster() (genut/prozess.py): " + ", ".join(fehler)


def test_kein_import_an_der_suche_vorbei():
    """`from subprocess import run` und `os.system`/`os.popen` sähe die Suche oben nicht."""
    fehler = []
    for datei in sorted(GENUT.rglob("*.py")):
        for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            if isinstance(k, ast.ImportFrom) and k.module == "subprocess" and {a.name for a in k.names} & STARTER:
                fehler.append(f"{datei}:{k.lineno}")
            if isinstance(k, ast.Attribute) and k.attr in ("system", "popen") and getattr(k.value, "id", "") == "os":
                fehler.append(f"{datei}:{k.lineno}")
    assert not fehler
