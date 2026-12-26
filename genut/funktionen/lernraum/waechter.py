"""Wächter zwischen genUt und dem Tunnel: Endet genUt, auch durch einen Absturz, endet der Tunnel (FR-005, research R7).

    python -I waechter.py <pid-datei> <programm> <argumente …>

genUt hält die Standardeingabe offen. Kommt dort das Dateiende, gibt es genUt nicht mehr. Das geht auf Windows, macOS und
Linux gleich. Läuft als einzelne Datei nur mit der Standardbibliothek, damit er schnell da ist.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

NACHFRIST_S = 2


def beenden(kind: subprocess.Popen) -> None:
    kind.terminate()
    try:
        kind.wait(NACHFRIST_S)
    except subprocess.TimeoutExpired:
        kind.kill()


def main(argumente: list[str]) -> int:
    pid_datei, befehl = Path(argumente[0]), argumente[1:]
    try:
        kind = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
    except OSError as e:
        print(f"waechter: startet nicht: {type(e).__name__}", flush=True)
        return 127
    signal.signal(signal.SIGTERM, lambda *_: beenden(kind))
    try:
        pid_datei.write_text(f"{kind.pid}\n", encoding="utf-8")
    except OSError:
        pass   # nur für das Aufräumen beim nächsten Start

    def warten() -> None:
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        beenden(kind)

    threading.Thread(target=warten, daemon=True).start()
    code = kind.wait()
    pid_datei.unlink(missing_ok=True)
    return code


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]) & 0xFF)   # der Lesefaden hängt sonst an der Standardeingabe
