"""Attrappen für ganze Läufe von `setup.sh` (Feature 015 T003/T006): nichts wird installiert, nichts geht ins Netz.

`Lauf` baut in `tmp_path` eine kleine Installation (Skripte, Paket genut, Symbole) mit eigenem HOME. Vorne im PATH stehen
Attrappen für python3 (legt eine `.venv` an, deren python `pip` nur protokolliert), uv, node, claude, ollama, curl und
xdg-open. Google und Ollama sind ein lokaler Server. Der Rechner hat für die Modellvorschläge immer dieselben Werte.

`terminal()` spielt eine Person am Terminal (eigenes Pseudoterminal), `gui()` den Installer (Protokoll über stdin/stdout),
`ohne_terminal()` einen Aufruf aus einem Skript.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from genut import pakete_stand

WURZEL = Path(__file__).resolve().parents[2]
AUSGABEN = Path(__file__).resolve().parent / "setup_ausgabe"
# Nur diese Systemprogramme sieht das Setup; ein echtes uv, claude, ollama, node … des Rechners bliebe sonst erreichbar
SYSTEM = ("awk", "basename", "bash", "cat", "chmod", "cp", "cut", "date", "dirname", "env", "git", "grep", "head", "id", "kill",
          "ln", "ls", "mkdir", "mkfifo", "mktemp", "mv", "nohup", "ps", "readlink", "rm", "sed", "sh", "sleep", "sort", "tail",
          "tar", "touch", "tr", "uname", "uniq", "wc", "xargs")
GUT, SCHLECHT = "gut-schluessel-4711", "falscher-schluessel-0815"   # Marker: dürfen nie in einer Ausgabe stehen

RECHNER = '''

def profil():  # Attrappe: überall dieselben Vorschläge
    return Rechnerprofil(ram_gb=16, grafik="keine", system="linux", frei_gb=100)
'''


class _Dienste(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        z: Path = self.server.zustand
        if self.path.startswith("/v1beta/models"):
            code, daten = (200, {"models": []}) if self.headers.get("x-goog-api-key") == GUT else \
                (400, {"error": {"message": "API key not valid"}})
        elif self.path.startswith("/api/tags") and (z / "ollama-laeuft").exists():
            namen = (z / "ollama-modelle").read_text().split() if (z / "ollama-modelle").exists() else []
            code, daten = 200, {"models": [{"name": n, "model": n, "size": 3} for n in namen]}
        else:
            code, daten = 500, {}
        b = json.dumps(daten).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class Lauf:
    def __init__(self, tmp: Path, *, venv: bool = True, python: bool = True, node: bool = True,
                 claude: str = "", ollama: bool = False, netz: bool = True):
        """claude: "" (fehlt), "abgemeldet" oder "angemeldet"; python/node False: nicht (passend) vorhanden."""
        self.tmp = tmp
        self.wurzel, self.home, self.att, self.zustand = (tmp / n for n in ("genUt Übung", "home", "att", "zustand"))
        for d in (self.wurzel / "versionen", self.home, self.att, self.zustand, tmp / "vorlagen"):
            d.mkdir(parents=True)
        for datei in ("setup.sh", "deinstallieren.sh", "pyproject.toml"):
            shutil.copy(WURZEL / datei, self.wurzel / datei)
        shutil.copytree(WURZEL / "genut", self.wurzel / "genut", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(WURZEL / "ui" / "symbol", self.wurzel / "ui" / "symbol")
        with open(self.wurzel / "genut/funktionen/ki_einrichtung/rechner.py", "a", encoding="utf-8") as f:
            f.write(RECHNER)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Dienste)
        self.server.zustand = self.zustand
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        basis = f"http://127.0.0.1:{self.port if netz else 9}"
        vorlage = (WURZEL / "versionen" / "genut.toml").read_text(encoding="utf-8")
        vorlage = vorlage.replace("[gemini]\n", f'[gemini]\nbasis_url = "{basis}/v1beta"\n').replace(
            "http://localhost:11434", f"http://127.0.0.1:{self.port}")
        (self.wurzel / "versionen" / "genut.toml").write_text(vorlage, encoding="utf-8")
        (self.tmp / "system").mkdir()
        for name in SYSTEM:
            if ort := shutil.which(name, path="/usr/bin:/bin:/usr/sbin:/sbin"):
                (self.tmp / "system" / name).symlink_to(ort)
        self._attrappen(python, node, ollama)
        if venv:
            self._sh_aufruf(f"cd {shlex.quote(str(self.wurzel))} && {shlex.quote(str(self.tmp / 'vorlagen/venv.sh'))}")
        if claude:
            self._sh_aufruf(f"sh {shlex.quote(str(self.tmp / 'vorlagen/claude-install.sh'))}")
            if claude == "angemeldet":
                (self.zustand / "claude-angemeldet").touch()
        self.env = {"HOME": str(self.home), "PATH": f"{self.att}:{self.tmp / 'system'}", "LANG": "C.UTF-8", "TERM": "xterm",
                    "GENUT_BROWSER": sys.executable, "PYTHONDONTWRITEBYTECODE": "1"}

    # ------------------------------------------------------------ Attrappen

    def _sh_aufruf(self, befehl: str) -> None:
        subprocess.run(["sh", "-c", befehl], check=True, env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"},
                       capture_output=True)

    def programm(self, pfad: Path, inhalt: str) -> None:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text("#!/bin/sh\n" + inhalt.strip() + "\n", encoding="utf-8")
        pfad.chmod(0o755)

    def _attrappen(self, python: bool, node: bool, ollama: bool) -> None:
        z, v, py = shlex.quote(str(self.zustand)), self.tmp / "vorlagen", shlex.quote(sys.executable)
        self.programm(v / "python", f'''
if [ "$1 $2" = "-m pip" ]; then
  echo "$*" >> {z}/pip.log
  if [ -e {z}/pip-kaputt ] && [ "$3" = install ]; then echo "ERROR: pip-Attrappe kaputt"; exit 1; fi
  echo "Successfully installed genut"; exit 0
fi
PYTHONPATH="$(cd "$(dirname "$0")/../.." && pwd)" exec {py} "$@"''')
        self.programm(v / "venv.sh", f"mkdir -p .venv/bin && cp {shlex.quote(str(v / 'python'))} .venv/bin/python")
        self.programm(v / "uv", f'''
echo "$*" >> {z}/uv.log
if [ "$1" = venv ]; then echo "uv: lege Umgebung an" >&2; exec {shlex.quote(str(v / 'venv.sh'))}; fi
if [ -e {z}/uv-kaputt ] && [ "$2" = install ]; then echo "error: uv-Attrappe kaputt" >&2; exit 2; fi
exit 0''')
        passend = f'''
case "$1" in
  -c) exit 0 ;;
  -m) exec {shlex.quote(str(v / 'venv.sh'))} ;;
  *) exec {py} "$@" ;;
esac''' if python else "exit 1"
        for name in ("python3", "python3.11", "python3.12", "python3.13", "python3.14"):
            self.programm(self.att / name, passend)
        self.programm(self.att / "node", 'case "$1" in --version) echo v22.0.0 ;; esac\nexit 0' if node else
                      'case "$1" in --version) echo v16.0.0 ;; -e) exit 1 ;; esac')
        self.programm(v / "claude", f'''
echo "claude $*" >> {z}/claude.log
case "$1 $2" in
  "auth status") if [ -e {z}/claude-angemeldet ]; then echo '{{"loggedIn": true}}'; else echo '{{"loggedIn": false}}'; exit 1; fi ;;
  "auth login")
    [ -t 0 ] && echo "TERMINAL" >> {z}/claude.log
    echo "Opening browser to sign in…"
    echo "If the browser didn't open, visit:"
    echo "https://claude.ai/oauth/authorize?z-test"
    printf "Paste code here if prompted > "
    if [ -e {z}/claude-haengt ]; then
      echo $$ > {z}/claude.pid
      read -r code; echo "code $code" >> {z}/claude.log
      if [ "$code" != 12ab#34cd ]; then exit 1; fi
    fi
    touch {z}/claude-angemeldet; echo "Login successful." ;;
  *) touch {z}/claude-angemeldet; echo "Claude (Attrappe)" ;;
esac''')
        (v / "claude-install.sh").write_text(
            f'mkdir -p "$HOME/.local/bin"\ncp {shlex.quote(str(v / "claude"))} "$HOME/.local/bin/claude"\n'
            'printf "\\033[32mClaude Code (Attrappe) installiert\\033[0m\\n"\n', encoding="utf-8")
        (v / "uv-install.sh").write_text(
            f'mkdir -p "$HOME/.local/bin"\ncp {shlex.quote(str(v / "uv"))} "$HOME/.local/bin/uv"\n'
            'echo "uv installiert"\n', encoding="utf-8")
        self.programm(self.att / "curl", f'''
for a in "$@"; do case "$a" in http*) url="$a" ;; esac; done
echo "$url" >> {z}/netz.log
case "$url" in
  https://claude.ai/install.sh) cat {shlex.quote(str(v / "claude-install.sh"))} ;;
  https://astral.sh/uv/install.sh) cat {shlex.quote(str(v / "uv-install.sh"))} ;;
  *) echo "curl: (6) Netz gesperrt (Attrappe): $url" >&2; exit 6 ;;
esac''')
        self.programm(self.att / "xdg-open", f'echo "$*" >> {z}/browser.log')
        self.programm(self.att / "update-desktop-database", "exit 0")
        if ollama:
            self.programm(self.att / "ollama", f'''
echo "ollama $*" >> {z}/ollama.log
case "$1" in
  list)
    [ -e {z}/ollama-laeuft ] || {{ echo "Error: could not connect to ollama app" >&2; exit 1; }}
    echo "NAME ID SIZE MODIFIED"
    [ -e {z}/ollama-modelle ] && while read -r m; do echo "$m abc 3 GB now"; done < {z}/ollama-modelle
    exit 0 ;;
  serve) touch {z}/ollama-laeuft ;;
  pull)
    printf "pulling manifest\\npulling abc:  35%%\\rpulling abc: 100%%\\nsuccess\\n"; echo "$2" >> {z}/ollama-modelle ;;
esac''')

    def mitbringen(self, **stand: str) -> Path:
        """Was der Komplett-Installer nach .werkzeuge/mitgebracht legt (installer/laufzeit.py), mit Attrappen."""
        mit = self.wurzel / ".werkzeuge" / "mitgebracht"
        shutil.copytree(self.tmp / "vorlagen", mit / "umgebung" / "bin", ignore=lambda _, n: set(n) - {"python"})
        (mit / "umgebung" / "neu").touch()
        self.programm(mit / "node" / "bin" / "node", 'case "$1" in --version) echo v24.24.0 ;; esac\nexit 0')
        system, arch = pakete_stand.rechner()
        werte = {"system": system, "arch": arch, "pakete": hashlib.sha256("\0".join(sorted(pakete_stand._pakete(self.wurzel))).encode()).hexdigest()}
        (mit / "stand.txt").write_text("".join(f"{k}={v}\n" for k, v in {**werte, **stand}.items()), encoding="utf-8")
        return mit

    # ------------------------------------------------------------ Läufe

    def _befehl(self, argumente) -> list[str]:
        return [os.environ.get("BASH_FUER_SETUP", "bash"), str(self.wurzel / "setup.sh"), *argumente]

    def ohne_terminal(self, *argumente: str, **env: str) -> tuple[int, str]:
        r = subprocess.run(self._befehl(argumente), env={**self.env, **env}, cwd=self.home, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, start_new_session=True)
        return r.returncode, self.normal(r.stdout.decode("utf-8"))

    def terminal(self, *argumente: str, antworten: str = "", **env: str) -> tuple[int, str]:
        """Pseudoterminal als steuerndes Terminal, ohne Echo (sonst hinge die Ausgabe vom Zeitpunkt der Eingabe ab)."""
        import fcntl
        import pty
        import termios

        meister, sklave = pty.openpty()
        attr = termios.tcgetattr(sklave)
        attr[1] &= ~termios.OPOST
        attr[3] &= ~termios.ECHO
        termios.tcsetattr(sklave, termios.TCSANOW, attr)
        os.write(meister, antworten.encode("utf-8"))

        def steuern() -> None:
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        p = subprocess.Popen(self._befehl(argumente), env={**self.env, **env}, cwd=self.home, stdin=sklave,
                             stdout=sklave, stderr=sklave, preexec_fn=steuern)
        os.close(sklave)
        aus, ende = b"", time.monotonic() + 90
        while time.monotonic() < ende:
            if not select.select([meister], [], [], 0.2)[0]:
                if p.poll() is not None:
                    break
                continue
            try:
                stueck = os.read(meister, 65536)
            except OSError:   # alle Enden zu
                break
            if not stueck:
                break
            aus += stueck
        os.close(meister)
        code = p.wait(10)
        return code, self.normal(aus.decode("utf-8"))

    def gui(self, *argumente: str, antworten: dict[str, list[str]] | None = None, bei=None,
            **env: str) -> tuple[int, list[str]]:
        """Spielt den Installer: antwortet auf jede Frage nach ihrer Kennung (ohne Eintrag leer = Standard). Die Antwort None
        schließt stdin (Fenster zu). `bei(felder)` sieht jede Zeile. Ohne steuerndes Terminal; Rückgabe: Exit-Code und alle
        Zeilen."""
        offen = {"jetzt_starten": ["n"], **{k: list(v) for k, v in (antworten or {}).items()}}   # genUt öffnet der Installer selbst
        p = subprocess.Popen(self._befehl(["--gui", *argumente]), env={**self.env, **env}, cwd=self.home,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        waechter = threading.Timer(90, p.kill)
        waechter.start()
        zeilen = []
        for roh in p.stdout:
            zeile = roh.decode("utf-8").removesuffix("\n")
            zeilen.append(zeile)
            f = zeile.split("\t")
            if bei:
                bei(f)
            if f[0] == "FRAGE":
                antwort = offen[f[1]].pop(0) if offen.get(f[1]) else ""
                if antwort is None:
                    p.stdin.close()
                else:
                    p.stdin.write((antwort + "\n").encode("utf-8"))
                    p.stdin.flush()
        code = p.wait(10)
        waechter.cancel()
        return code, self.normal("\n".join(zeilen)).split("\n")

    def log(self, name: str) -> str:
        p = self.zustand / name
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def normal(self, text: str) -> str:
        """Was von Rechner und Lauf abhängt, durch Platzhalter ersetzen."""
        for pfad, name in ((self.wurzel, "<GENUT>"), (self.home, "<HOME>"), (self.att, "<ATT>")):
            text = text.replace(str(pfad), name)
        return re.sub(r"Python 3\.\d+\.\d+\w*", "Python <V>", text)

    def ende(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        # Ein genUt, das dieser Lauf gestartet hat, bliebe sonst auf Port 8765 stehen (und Rustams App öffnete dann dieses)
        gestartet = [int(d.name) for d in Path("/proc").glob("[0-9]*") if _laeuft_in(d, self.wurzel)]
        for pid in gestartet:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)
        assert not gestartet, "Der Testlauf hat genUt gestartet und nicht beendet"


def _laeuft_in(prozess: Path, ordner: Path) -> bool:
    """Ein `python -m genut …` mit `ordner` als Arbeitsordner."""
    try:
        return (prozess / "cwd").readlink() == ordner and b"\0-m\0genut\0" in (prozess / "cmdline").read_bytes()
    except OSError:
        return False


def vergleichen(name: str, text: str) -> None:
    """Gegen die gespeicherte Ausgabe; `GENUT_AUSGABE_NEU=1` schreibt sie neu (nur bei gewollter Änderung)."""
    datei = AUSGABEN / name
    if os.environ.get("GENUT_AUSGABE_NEU"):
        datei.write_text(text, encoding="utf-8", newline="")
    assert text == datei.read_bytes().decode("utf-8"), f"{name}: Ausgabe hat sich geändert"
