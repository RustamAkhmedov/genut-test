"""Was lässt sich deinstallieren, und was würde entfernt? (Feature 011, data-model „genut-Installation“.)

`zustand()` liefert alle Felder von `GET /api/deinstallation` außer `laeuft` (das kennt die Route). Die Regeln
stimmen mit `deinstallieren.sh`/`.ps1` überein: ein Git-Arbeitsordner wird nie entfernt, die Schul-Version nicht, der
Projektordner darf nie `$HOME`, eine Laufwerkswurzel oder ein Ordner über genUt sein. Die Prüfung ändert nichts.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from ... import config, installation
from ...prozess import ohne_fenster
from . import sicherung

PROGRAMME = ("claude", "uv", "ollama", "git")      # Reihenfolge wie im Bericht (research R12)
BEKANNTE_VERKNUEPFUNG = "gen_Ut.lnk"               # legt setup.ps1 auf den Desktop (ohne Manifest bekannt)
_FRIST_S = 5.0                                     # Zeitlimit für git und PowerShell


def _windows() -> bool:
    return os.name == "nt"


def _skript() -> str:
    return "deinstallieren.ps1" if _windows() else "deinstallieren.sh"


# ---------------------------------------------------------------- Pfade


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _unter(p, ordner) -> bool:
    """`p` ist `ordner` selbst oder liegt darin (wörtlich oder nach Auflösen von Verknüpfungen)."""
    for f in (os.path.abspath, os.path.realpath):
        a, b = os.path.normcase(f(str(p))), os.path.normcase(f(str(ordner)))
        if a == b or a.startswith(b.rstrip(os.sep) + os.sep):
            return True
    return False


# ---------------------------------------------------------------- Prüfungen


def _ist_git(wurzel: Path) -> bool:
    """`.git` (Ordner oder Datei, auch bei Worktrees) oder ein Git-Ordner darüber (`git rev-parse`, Zeitlimit)."""
    if os.path.lexists(wurzel / ".git"):
        return True
    git = shutil.which("git")
    if not git:
        return False
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    try:
        r = subprocess.run([git, "-C", str(wurzel), "rev-parse", "--is-inside-work-tree"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=_FRIST_S, env=env,
                           **ohne_fenster())
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def _ist_schule(wurzel: Path) -> bool:
    try:
        erste = (wurzel / "versionen" / "AKTIV").read_text(encoding="utf-8").splitlines()[:1]
    except (OSError, UnicodeDecodeError):
        return False
    return bool(erste) and erste[0].strip() == "schule"


def _projekte(wurzel: Path) -> tuple[dict, bool]:
    """({pfad, innen, anzahl}, gueltig). Ungültig: Laufwerkswurzel, `$HOME` oder ein Ordner, der genUt enthält."""
    p = config.projekte_ordner()
    if not p.is_absolute():
        p = config.WURZEL / p
    echt = Path(os.path.realpath(str(p)))
    try:
        home = Path(os.path.realpath(str(Path.home())))
    except (RuntimeError, OSError):
        home = None
    gueltig = not (echt.parent == echt or echt == home or _unter(wurzel, echt))
    anzahl = 0
    if gueltig and p.is_dir():
        try:
            anzahl = sum(1 for d in p.iterdir() if d.is_dir() and (d / "projekt.json").is_file())
        except OSError:
            anzahl = 0
    return {"pfad": str(p), "innen": gueltig and _unter(p, wurzel), "anzahl": anzahl}, gueltig


# ---------------------------------------------------------------- was entfernt wird


def _lnk_ziel(pfad) -> str | None:
    """Ziel einer Windows-Verknüpfung (PowerShell mit Zeitlimit); nicht lesbar → `None` (dann bleibt sie unberührt)."""
    literal = str(pfad).replace("'", "''")
    skript = f"(New-Object -ComObject WScript.Shell).CreateShortcut('{literal}').TargetPath"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", skript], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=_FRIST_S, **ohne_fenster())
    except (OSError, subprocess.SubprocessError):
        return None
    ziel = r.stdout.strip() if r.returncode == 0 else ""
    return ziel or None


def _app_zeigt_auf(buendel: Path, wurzel: Path) -> bool:
    """macOS-Bündel vom Setup: `Contents/MacOS/genut` enthält `cd "<wurzel>"` (maskiert wie in setup.sh)."""
    try:
        text = (buendel / "Contents" / "MacOS" / "genut").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any('cd "' + re.sub(r'([\\"`$])', r"\\\1", str(w)) + '"' in text for w in {wurzel, Path(config.WURZEL)})


def _desktop_zeigt_auf(datei: Path, wurzel: Path) -> bool:
    try:
        text = datei.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for zeile in text.splitlines():
        if zeile.startswith("Path="):
            if _unter(zeile[5:].strip().replace("\\\\", "\\"), wurzel):
                return True
        elif zeile.startswith("Exec="):
            try:
                teile = shlex.split(zeile[5:])
            except ValueError:
                teile = zeile[5:].split()
            if any(os.path.isabs(t) and _unter(t, wurzel) for t in teile):
                return True
    return False


def _zeigt_auf_genut(pfad: Path, wurzel: Path, art: str) -> bool:
    """Gehört die Verknüpfung nachweislich zu diesem genUt-Ordner? (`.lnk`: Ziel = start.bat oder pythonw.exe,
    Startmenü: Ziel in der Wurzel; `.desktop`: `Exec`/`Path` in der Wurzel; `.app`: der Starter wechselt in die Wurzel.)"""
    name = pfad.name.lower()
    if name.endswith(".lnk"):
        ziel = _lnk_ziel(pfad)
        if not ziel:
            return False
        if art == "startmenue":
            return _unter(ziel, wurzel)
        return _norm(ziel) in (_norm(wurzel / "start.bat"), _norm(wurzel / ".venv" / "Scripts" / "pythonw.exe"))
    if name.endswith(".desktop"):
        return _desktop_zeigt_auf(pfad, wurzel)
    if name.endswith(".app"):
        return _app_zeigt_auf(pfad, wurzel)
    return False


def _bekannte_orte() -> list[Path]:
    """Wo das Setup „genUt“ anlegt (013), für den Fall, dass das Manifest fehlt; dazu `gen_Ut.lnk` früherer Setups."""
    if _windows():
        orte = [sicherung.schreibtisch() / BEKANNTE_VERKNUEPFUNG]
        ordner = [sicherung.schreibtisch()]
        if appdata := os.environ.get("APPDATA"):
            ordner.append(Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
        return orte + [o / f"{n}.lnk" for o in ordner for n in ("genUt", "genUt privat")]
    home = Path.home()
    return [home / ".local" / "share" / "applications" / f"{n}.desktop" for n in ("genut-genut", "genut-privat")] \
        + [home / "Applications" / f"{n}.app" for n in ("genUt", "genUt privat")]


def _entfernt_wird(wurzel: Path) -> list[str]:
    """Die Wurzel, dazu Verknüpfungen außerhalb: Manifest-Einträge `genut` und die festen Orte des Setups, jeweils
    nur, wenn es sie gibt und sie auf diesen Ordner zeigen."""
    paket = config.app_paket()
    erg = [str(paket or config.WURZEL)]
    if paket:   # Einstellungen und Schlüssel liegen außerhalb der App
        erg += [str(p) for n in ("config.toml", "config.toml.bak", ".env") if (p := config.daten_ordner() / n).exists()]
    kandidaten: list[tuple[str, str]] = []
    for art, eigentum, *felder in installation.lesen().eintraege:
        if eigentum == "genut" and art in ("verknuepfung", "startmenue") and felder:
            kandidaten.append((art, felder[0]))
    kandidaten += [("bekannt", str(p)) for p in _bekannte_orte()]
    gesehen = {_norm(wurzel)}
    for art, roh in kandidaten:
        pfad = Path(roh)
        if not pfad.is_absolute() or _unter(pfad, wurzel) or _unter(wurzel, pfad) or _norm(pfad) in gesehen:
            continue                       # relativ = in der Wurzel, schon gezählt
        gesehen.add(_norm(pfad))
        if os.path.lexists(pfad) and _zeigt_auf_genut(pfad, wurzel, art):
            erg.append(str(pfad))
    return erg


def _fremd() -> list[dict]:
    """Programme, die genUt genutzt hat; `vom_setup`, wenn das Manifest sagt, dass Setup oder App sie installiert
    haben (sonst „falls vorhanden“). Entfernt wird nie eines davon."""
    vom_setup = {felder[0] for art, eigentum, *felder in installation.lesen().eintraege
                 if art == "fremd" and eigentum == "nie" and felder}
    return [{"programm": p, "vom_setup": p in vom_setup} for p in PROGRAMME]


def _von_hand(wurzel: Path) -> dict:
    if _windows():
        return {"datei": str(wurzel / "deinstallieren.bat"), "befehl": f'cd /d "{wurzel}" && deinstallieren.bat'}
    ordner = "'" + str(wurzel).replace("'", "'\\''") + "'"       # immer in Hochkommas, wie im Contract
    return {"datei": str(wurzel / "deinstallieren.sh"), "befehl": f"cd {ordner} && ./deinstallieren.sh"}


# ---------------------------------------------------------------- Ergebnis


def zustand() -> dict:
    """Alle Felder von `GET /api/deinstallation` außer `laeuft`."""
    wurzel = Path(config.WURZEL)
    projekte, gueltig = _projekte(wurzel)
    if _ist_git(wurzel):
        grund = "git"
    elif _ist_schule(wurzel):
        grund = "schule"
    elif not (wurzel / _skript()).is_file():
        grund = "kein_skript"
    elif not gueltig:
        grund = "projektordner_ungueltig"
    else:
        grund = None
    return {
        "moeglich": grund is None,
        "grund": grund,
        "wurzel": str(config.app_paket(wurzel) or wurzel),
        "projekte": projekte,
        "schreibtisch": str(sicherung.schreibtisch()),
        "entfernt_wird": _entfernt_wird(wurzel),
        "fremd": _fremd(),
        "von_hand": _von_hand(wurzel),
    }
