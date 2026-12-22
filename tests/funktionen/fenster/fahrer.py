"""Startet `genut fenster` wie die Kommandozeile, aber mit Testhaken im selben Prozess:

- `FAHRER_SYSTEM`: `start._system` (macOS-Sonderfall unter Linux prüfen)
- `FAHRER_JOB`: Datei; ein Fake-Vorgang läuft ab dem Serverstart und schreibt sein Ende hinein
  (`abgebrochen` oder nach `FAHRER_JOB_S` Sekunden `fertig`)
"""
import os
import sys
import threading
import time
from pathlib import Path


def _job(datei: Path, dauer: float) -> None:
    while "genut.server" not in sys.modules or not hasattr(sys.modules["genut.server"], "JOBS"):
        time.sleep(0.02)

    def arbeit(job):
        datei.write_text("laeuft", encoding="utf-8")
        abgebrochen = job.lauf.abbruch.wait(dauer)
        datei.write_text("abgebrochen" if abgebrochen else "fertig", encoding="utf-8")
        job.lauf.pruefen()

    sys.modules["genut.server"].JOBS.starten(None, "sicherung", arbeit)


if __name__ == "__main__":
    from genut.__main__ import main
    from genut.funktionen.fenster import start

    start._system = os.environ.get("FAHRER_SYSTEM", start._system)
    if ziel := os.environ.get("FAHRER_JOB"):
        threading.Thread(target=_job, args=(Path(ziel), float(os.environ.get("FAHRER_JOB_S", "60"))),
                         daemon=True).start()
    main(["fenster"])
