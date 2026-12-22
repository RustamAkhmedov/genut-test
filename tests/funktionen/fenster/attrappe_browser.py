"""Attrappe für Chrome/Edge: schreibt ihre Argumente als JSON-Zeile nach `$ATTRAPPE_LOG`, wartet `$ATTRAPPE_S`
Sekunden und endet. Kein Fenster, kein Netz."""
import json
import os
import sys
import time

if __name__ == "__main__":
    with open(os.environ["ATTRAPPE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"pid": os.getpid(), "args": sys.argv[1:]}) + "\n")
    time.sleep(float(os.environ.get("ATTRAPPE_S", "0")))
