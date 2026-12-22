"""Den fertigen Installer ohne Fenster gegen das Mini-Release laufen lassen: Neuinstallation, Update, Update mit Fehler.

    python installer/testdaten/probe.py <programm, .zip oder .tar.gz>
"""
from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
import threading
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


def main() -> int:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        (tmp / "programm").mkdir()
        programm = auspacken(Path(sys.argv[1]).resolve(), tmp / "programm")
        ziel, fehler = tmp / "Lea Müller" / "genUt", tmp / "fehler"
        release = MiniRelease()
        threading.Thread(target=release.serve_forever, daemon=True).start()
        env = {**os.environ, "GENUT_INSTALLER_TEST": "1", "GENUT_MINI_FEHLER": str(fehler), "GENUT_INSTALLER_SPERRE": str(tmp / "sperre")}

        def lauf(name: str, code: int, *mehr: str) -> str:
            e = subprocess.run([str(programm), "--ohne-fenster", "--ziel", str(ziel), "--quelle", release.adresse, *mehr],
                               env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
            text = (e.stdout + e.stderr).decode("utf-8", "replace")
            print(f"--- {name}: Exit {e.returncode}\n{text}", flush=True)
            assert e.returncode == code, f"{name}: Exit {e.returncode} statt {code}"
            assert "mini-schluessel-0815" not in text, "Schlüssel steht in der Ausgabe"
            return text

        def lesen(name: str) -> str:
            return (ziel / name).read_text(encoding="utf-8-sig")

        # Claude: nein. Bei „ja“ wartet das Setup auf die Anmeldung im Browser, und die gibt es hier nicht.
        antworten = tmp / "antworten.txt"
        antworten.write_text("n\nmini-schluessel-0815\n2\n", encoding="utf-8")
        lauf("Neuinstallation", 0, "--antworten", str(antworten))
        assert "mini-schluessel-0815" in lesen(".env") and "0.5.0" in lesen("pyproject.toml")
        assert lesen("antworten.txt").split() == ["py_holen=j", "claude=n", "standard=2", "starten=n"], lesen("antworten.txt")

        (ziel / "projekte" / "mathe").mkdir(parents=True)
        (ziel / "projekte" / "mathe" / "dokument.json").write_text("{}", encoding="utf-8")
        release.version = "0.6.0"
        fehler.touch()
        lauf("Update mit Fehler", 1)
        assert "0.5.0" in lesen("pyproject.toml"), "nach dem Fehler fehlt der alte Stand"
        fehler.unlink()
        lauf("Update", 0)
        assert "0.6.0" in lesen("pyproject.toml") and lesen("projekte/mathe/dokument.json") == "{}" and "mini-schluessel" in lesen(".env")
        assert not (ziel.parent / ".genut-installer-temp").exists()
        release.shutdown()
    print("PROBE-OK")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
