"""Den fertigen Installer ohne Fenster gegen das Mini-Release laufen lassen: Neuinstallation, Update, Update mit Fehler.

    python installer/testdaten/probe.py <programm, .zip oder .tar.gz>

Die Komplett-Fassung bringt das echte genUt mit und läuft ohne Netz: Neuinstallation, dann noch einmal über Projekte. Sie legt
dabei echte Einträge an und läuft deshalb nur mit eigenem HOME (macOS, Linux) bzw. unter Windows nur auf einem Wegwerf-Rechner.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server import MiniRelease  # noqa: E402


def auspacken(paket: Path, tmp: Path) -> Path:
    if paket.name.endswith(".tar.gz"):
        with tarfile.open(paket) as t:
            t.extractall(tmp, filter="data")
        return tmp / "genUt-Installer" / "genut-installer"
    if paket.suffix == ".zip":   # ditto behält Ausführrecht und Signatur
        subprocess.run(["ditto", "-x", "-k", str(paket), str(tmp)], check=True)
        app = tmp / "genUt-Installer.app"
        subprocess.run(["codesign", "--verify", "--strict", str(app)], check=True)
        return app / "Contents" / "MacOS" / "genut-installer"
    return paket


def komplett(programm: Path, tmp: Path) -> None:
    ziel = tmp / "Lea Müller" / "genUt"
    env = {**os.environ, "GENUT_SPRACHE": "en", "GENUT_INSTALLER_TEST": "1", "GENUT_INSTALLER_SPERRE": str(tmp / "sperre"),
           **{n: "http://127.0.0.1:9" for n in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy")}}
    if os.name != "nt":
        env["HOME"] = str(tmp / "home")
        (tmp / "home").mkdir()
    elif not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("Unter Windows nur auf einem Wegwerf-Rechner: Die Probe legt echte Einträge im Startmenü an.")

    def lauf(name: str) -> None:
        beginn = time.monotonic()
        e = subprocess.run([str(programm), "--ohne-fenster", "--ziel", str(ziel)], env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=300)
        text = (e.stdout + e.stderr).decode("utf-8", "replace")
        print(f"--- {name}: Exit {e.returncode} nach {time.monotonic() - beginn:.0f} s\n{text}", flush=True)
        zeiten = ziel / ".werkzeuge" / "setup-zeiten.txt"
        print(zeiten.read_text(encoding="utf-8-sig") if zeiten.is_file() else "keine Zeiten", flush=True)
        assert e.returncode == 0, name
        python = ziel / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        for teil in (["-m", "genut.pakete_stand", "pruefen"],
                     ["-c", "import fastapi, uvicorn, numpy, sympy, pypdfium2, rdkit, mammoth, pptx, pi_heif\n"
                            "from genut.render.renderer import stuecke_rendern\n"
                            "assert '<svg' in str(stuecke_rendern([r'<p>\\(x^2\\)</p>']))"]):
            subprocess.run([str(python), *teil], cwd=ziel, env=env, check=True, timeout=120)
        text = (ziel / "config.toml").read_text(encoding="utf-8")   # echtes Paket mit fertiger config.toml: trotzdem neu
        assert re.search(r'^sprache = "en"', text, re.M), "genUt hat nicht die Sprache des Installers"
        assert not [n for n in ("mitgebracht", "venv-vorher") if (ziel / ".werkzeuge" / n).exists()], "Reste"

    lauf("Neuinstallation ohne Netz")
    (ziel / "projekte" / "mathe").mkdir(parents=True)
    (ziel / "projekte" / "mathe" / "dokument.json").write_text("{}", encoding="utf-8")
    (ziel / ".env").write_text("KEY=1", encoding="utf-8")
    lauf("noch einmal darüber")
    assert (ziel / "projekte/mathe/dokument.json").read_text(encoding="utf-8") == "{}" and (ziel / ".env").read_text(encoding="utf-8") == "KEY=1"


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        (tmp / "programm").mkdir()
        programm = auspacken(Path(sys.argv[1]).resolve(), tmp / "programm")
        if "komplett" in Path(sys.argv[1]).name:
            komplett(programm, tmp)
            print("PROBE-OK")
            return 0
        ziel, fehler = tmp / "Lea Müller" / "genUt", tmp / "fehler"
        release = MiniRelease()
        threading.Thread(target=release.serve_forever, daemon=True).start()
        env = {**os.environ, "GENUT_SPRACHE": "de", "GENUT_INSTALLER_TEST": "1", "GENUT_MINI_FEHLER": str(fehler), "GENUT_INSTALLER_SPERRE": str(tmp / "sperre")}

        def lauf(name: str, code: int, *mehr: str) -> str:
            e = subprocess.run([str(programm), "--ohne-fenster", "--ziel", str(ziel), "--quelle", release.adresse, *mehr],
                               env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
            text = (e.stdout + e.stderr).decode("utf-8", "replace")
            print(f"--- {name}: Exit {e.returncode}\n{text}", flush=True)
            assert e.returncode == code, f"{name}: Exit {e.returncode} statt {code}"
            return text

        def lesen(name: str) -> str:
            return (ziel / name).read_text(encoding="utf-8-sig")

        lauf("Neuinstallation", 0)
        assert "0.5.0" in lesen("pyproject.toml")
        assert lesen("antworten.txt").split() == ["py_holen=j", "browser=", "starten=n"], lesen("antworten.txt")

        (ziel / ".env").write_text("KEY=1", encoding="utf-8")
        (ziel / "projekte" / "mathe").mkdir(parents=True)
        (ziel / "projekte" / "mathe" / "dokument.json").write_text("{}", encoding="utf-8")
        release.version = "0.6.0"
        fehler.touch()
        lauf("Update mit Fehler", 1)
        assert "0.5.0" in lesen("pyproject.toml"), "nach dem Fehler fehlt der alte Stand"
        fehler.unlink()
        lauf("Update", 0)
        assert "0.6.0" in lesen("pyproject.toml") and lesen("projekte/mathe/dokument.json") == "{}" and lesen(".env") == "KEY=1"
        assert not (ziel.parent / ".genut-installer-temp").exists()
        release.shutdown()
    print("PROBE-OK")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
