"""Nach dem Unterricht steht kein Name und keine Nachricht in einer Datei (T032, SC-006, FR-024).

Echter genUt-Server als eigener Prozess, damit auch seine Ausgabe und das Temp-Verzeichnis zählen."""
import gzip
import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from .hilfen import geraet
from .test_ui_fragen import quiz  # noqa: F401  (Fixture)
from .test_ui_raum import WURZEL, genut_server

NAME, SCHUELER, LEHRPERSON = "Zwetschkenkoenigin", "Marillenknoedel zu Mittag", "Kaiserschmarrn danach"   # ASCII: sonst fände die Suche \u00f6 nicht
AUSLASSEN = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "projekte"}


def _dateien(tmp_path: Path, seit: float):
    """Alles, was der Test angelegt hat, und alles, was sich seither im genUt-Ordner geändert hat."""
    for wurzel, ordner, namen in os.walk(tmp_path):
        yield from (Path(wurzel) / n for n in namen)
    for wurzel, ordner, namen in os.walk(WURZEL):
        ordner[:] = [o for o in ordner if o not in AUSLASSEN]
        for n in namen:
            p = Path(wurzel) / n
            try:
                if p.stat().st_mtime >= seit:
                    yield p
            except OSError:
                continue


def _treffer(tmp_path, seit, *geheim):
    gefunden = []
    for p in _dateien(tmp_path, seit):
        try:
            roh = p.read_bytes()
            roh += gzip.decompress(roh) if p.suffix == ".gz" else b""
        except (OSError, EOFError):
            continue
        gefunden += [(str(p), g) for g in geheim if g.encode() in roh or g in str(p)]
    return gefunden


@pytest.mark.parametrize("ende", ["beenden", "genut_schliessen", "abgeschossen"])
def test_nichts_bleibt(ende, tmp_path, projekte, quiz, monkeypatch):  # noqa: F811
    seit = time.time() - 1
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp))
    prozess: list[subprocess.Popen] = []
    with open(tmp_path / "ausgabe.log", "wb") as ausgabe, genut_server(tmp_path, projekte, ausgabe=ausgabe, prozess=prozess) as basis:
        c = httpx.Client(base_url=basis + "/api/lernraum", headers={"X-Genut": "1"}, timeout=20)
        c.post("/starten", json={"weg": "tunnel"}).raise_for_status()
        frist = time.monotonic() + 15
        while not (raum := c.get("/stand").json()["raum"]) or raum["zustand"] != "offen":
            assert time.monotonic() < frist
            time.sleep(0.05)
        k = httpx.Client(base_url=raum["link"])
        ich = k.post("/beitreten", json={"name": NAME, "geraet": geraet()}).json()
        k.headers["X-Raum-Sitzung"] = ich["sitzung"]
        assert k.post("/chat", json={"text": SCHUELER}).status_code == 204
        c.post("/chat", json={"text": LEHRPERSON}).raise_for_status()
        paket = c.post("/pakete", json={"slug": quiz.slug, "fragen": ["q-1"]}).json()["id"]
        assert k.post("/antwort", json={"paket": paket, "frage": "q-1", "option": 1}).status_code == 200
        voll = c.get("/stand").text
        assert NAME in voll and SCHUELER in voll
        geheim = (NAME, SCHUELER, LEHRPERSON, geraet(), ich["sitzung"], ich["abruf"], ich["id"])
        (auswertung,) = [a["datei"] for a in c.get("/auswertungen").json()["auswertungen"]]
        assert _treffer(tmp_path, seit, *geheim) == []                    # auch während des Unterrichts
        if ende == "beenden":
            c.post("/beenden").raise_for_status()
        else:
            getattr(prozess[0], "terminate" if ende == "genut_schliessen" else "kill")()
            prozess[0].wait(12)
        with pytest.raises(httpx.HTTPError):
            k.get("/stand")
    assert _treffer(tmp_path, seit, *geheim, raum["link"].rsplit("/", 1)[1]) == []
    # Die Suche schaut an der richtigen Stelle: Die Summen sind da
    d = json.loads((projekte / ".lernraum" / auswertung).read_text(encoding="utf-8"))
    assert d["pakete"][0]["fragen"][0]["antworten"] == [0, 1, 0, 0]
    assert _treffer(tmp_path, seit, d["pakete"][0]["titel"])
