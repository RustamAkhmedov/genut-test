"""Fake-Anbieter mit OpenAI-kompatibler Schnittstelle für Tests und Handproben (009 research R13).

Als Kontextmanager in Tests::

    with FakeAnbieter() as fake:
        fake.url            # "http://127.0.0.1:<port>/v1"
        fake.anfragen       # Liste aller Anfragen: {"methode", "pfad", "kopf" (Namen klein), "body"}
        fake.antwort_json = {...}   # was ein json_schema-Aufruf liefert

Von Hand (Handprobe)::

    python tests/fixtures/fake_openai.py --port 8999

Routen: `GET /v1/models` und `POST /v1/chat/completions`. Das Verhalten hängt am Modellnamen:

| Modell | Verhalten |
|---|---|
| `ok` | antwortet bei `response_format.type == "json_schema"` (oder wenn der Prompt „Antwortformat“ enthält) mit `antwort_json`, bei Bild-Inhalt mit `bild_antwort` (Standard: `str(bild_zahl)`), sonst mit `"OK"` |
| `ohne-bild` | wie `ok`, antwortet bei Bild aber „Ich kann keine Bilder sehen.“ |
| `bild-400` | lehnt Bild-Inhalt mit 400 „This model does not support image input“ ab, sonst wie `ok` |
| `nur-json-object` | lehnt `json_schema` mit 400 „response_format json_schema is not supported“ ab, sonst wie `ok` |
| `nur-text` | lehnt jedes `response_format` mit 400 ab, sonst wie `ok` |
| `leer` | `content` besteht nur aus Leerzeichen |
| `laenge` | `finish_reason: "length"` |
| `langsam` | wartet `dauer` Sekunden (Standard 10) und bricht ab, sobald die Verbindung geschlossen wird |
| `text-embedding-3-small`, `whisper-1` | stehen nur in der Modellliste (Test des Filters) |

Einstellungen am Objekt (alle während des Betriebs änderbar):

- `antwort_json` (dict, Standard `STANDARD_JSON`) – Inhalt einer strukturierten Antwort
- `json_roh` (str | None) – statt `antwort_json` genau dieser Text (z. B. kaputtes JSON)
- `bild_zahl` (int, Standard 42) und `bild_antwort` (str | None) – Antwort auf ein Bild
- `dauer` (float, Standard 10) – Wartezeit von `langsam`
- `models_status` (int | None) – erzwingt diesen Statuscode bei `GET /v1/models` (z. B. 401, 404)
- `modelle` (Liste von Ids oder Dicts) – Inhalt von `GET /v1/models` (Standard: die Modelle der Tabelle)
- `stoerung(status, n=1, text="", retry_after=None, ort=None)` – die nächsten `n` Chat-Anfragen scheitern mit
  diesem Statuscode (401, 402, 404, 429, 500 …; `ort` setzt die Kopfzeile `Location`, z. B. für 302)

Jede erfolgreiche Chat-Antwort enthält `usage: {"prompt_tokens": 11, "completion_tokens": 7}`.
"""
from __future__ import annotations

import argparse
import json
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELLE = ["ok", "ohne-bild", "bild-400", "nur-json-object", "nur-text", "leer", "laenge", "langsam",
           "text-embedding-3-small", "whisper-1"]

# Passt zum Testschema des Verbindungstests (Objekt, Pflichtfeld, enum, Liste von Objekten, anyOf mit null).
STANDARD_JSON = {"antwort": "ok", "art": "a", "liste": [{"name": "x", "wert": 1}], "optional": None}

USAGE = {"prompt_tokens": 11, "completion_tokens": 7}


def _hat_bild(body: dict) -> bool:
    for nachricht in body.get("messages", []):
        inhalt = nachricht.get("content")
        if isinstance(inhalt, list) and any(isinstance(t, dict) and t.get("type") == "image_url" for t in inhalt):
            return True
    return False


def _prompt(body: dict) -> str:
    teile: list[str] = []
    for nachricht in body.get("messages", []):
        inhalt = nachricht.get("content")
        if isinstance(inhalt, str):
            teile.append(inhalt)
        elif isinstance(inhalt, list):
            teile += [t.get("text", "") for t in inhalt if isinstance(t, dict) and t.get("type") == "text"]
    return "\n".join(teile)


class FakeAnbieter:
    def __init__(self, port: int = 0, host: str = "127.0.0.1"):
        self.antwort_json: dict = dict(STANDARD_JSON)
        self.json_roh: str | None = None
        self.bild_zahl = 42
        self.bild_antwort: str | None = None
        self.dauer = 10.0
        self.models_status: int | None = None
        self.modelle: list = list(MODELLE)
        self.anfragen: list[dict] = []
        self._stoerungen: list[dict] = []
        self._sperre = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):   # still
                pass

            def _senden(self, status: int, daten: dict | str, kopf: dict | None = None) -> None:
                roh = (daten if isinstance(daten, str) else json.dumps(daten)).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(roh)))
                    for k, v in (kopf or {}).items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(roh)
                except (BrokenPipeError, ConnectionError):
                    pass

            def _lesen(self) -> dict | None:
                laenge = int(self.headers.get("Content-Length") or 0)
                roh = self.rfile.read(laenge) if laenge else b""
                try:
                    return json.loads(roh) if roh else None
                except ValueError:
                    return None

            def _merken(self, body) -> None:
                with fake._sperre:
                    fake.anfragen.append({"methode": self.command, "pfad": self.path,
                                          "kopf": {k.lower(): v for k, v in self.headers.items()}, "body": body})

            def do_GET(self):
                self._merken(None)
                if self.path.split("?")[0].rstrip("/") != "/v1/models":
                    return self._senden(404, {"error": {"message": "not found"}})
                if fake.models_status:
                    return self._senden(fake.models_status, {"error": {"message": "models nicht verfuegbar"}})
                daten = [m if isinstance(m, dict) else {"id": m, "object": "model"} for m in fake.modelle]
                self._senden(200, {"object": "list", "data": daten})

            def do_POST(self):
                body = self._lesen()
                self._merken(body)
                if self.path.split("?")[0].rstrip("/") != "/v1/chat/completions" or not isinstance(body, dict):
                    return self._senden(404, {"error": {"message": "not found"}})
                with fake._sperre:
                    stoerung = fake._stoerungen.pop(0) if fake._stoerungen else None
                if stoerung:
                    kopf = {}
                    if stoerung["retry_after"] is not None:
                        kopf["Retry-After"] = str(stoerung["retry_after"])
                    if stoerung["ort"]:
                        kopf["Location"] = stoerung["ort"]
                    text = stoerung["text"]
                    return self._senden(stoerung["status"], text if text.startswith("{") else
                                        {"error": {"message": text or f"Fehler {stoerung['status']}"}}, kopf)
                self._chat(body)

            def _fehler400(self, text: str) -> None:
                self._senden(400, {"error": {"message": text}})

            def _warten(self) -> bool:
                """Wartet `dauer` Sekunden; False, wenn der Client die Verbindung vorher geschlossen hat."""
                ende = time.monotonic() + fake.dauer
                while time.monotonic() < ende:
                    bereit, _, _ = select.select([self.connection], [], [], 0.05)
                    if bereit:
                        try:
                            if self.connection.recv(1, socket.MSG_PEEK) == b"":
                                return False
                        except OSError:
                            return False
                return True

            def _chat(self, body: dict) -> None:
                modell = body.get("model", "")
                fmt = (body.get("response_format") or {}).get("type")
                bild = _hat_bild(body)
                json_verlangt = fmt in ("json_schema", "json_object") or "Antwortformat" in _prompt(body)
                if modell == "bild-400" and bild:
                    return self._fehler400("This model does not support image input")
                if modell == "nur-json-object" and fmt == "json_schema":
                    return self._fehler400("response_format json_schema is not supported")
                if modell == "nur-text" and fmt:
                    return self._fehler400("response_format is not supported by this model")
                grund = "stop"
                if modell == "langsam" and not self._warten():
                    return
                if modell == "leer":
                    inhalt = "  "
                elif bild:
                    if modell == "ohne-bild":
                        inhalt = "Ich kann keine Bilder sehen."
                    else:
                        inhalt = fake.bild_antwort if fake.bild_antwort is not None else str(fake.bild_zahl)
                elif json_verlangt:
                    inhalt = fake.json_roh if fake.json_roh is not None else json.dumps(fake.antwort_json)
                else:
                    inhalt = "OK"
                if modell == "laenge":
                    grund = "length"
                self._senden(200, {"id": "chatcmpl-fake", "object": "chat.completion", "model": modell,
                                   "choices": [{"index": 0, "finish_reason": grund,
                                                "message": {"role": "assistant", "content": inhalt}}],
                                   "usage": dict(USAGE)})

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self.url = f"http://{host}:{self.port}/v1"
        self._thread: threading.Thread | None = None

    def stoerung(self, status: int, n: int = 1, text: str = "", retry_after: float | None = None,
                 ort: str | None = None) -> None:
        with self._sperre:
            self._stoerungen += [{"status": status, "text": text, "retry_after": retry_after, "ort": ort}
                                 for _ in range(n)]

    def chat_anfragen(self) -> list[dict]:
        """Nur die Anfragen an /chat/completions."""
        return [a for a in self.anfragen if a["pfad"].split("?")[0].endswith("/chat/completions")]

    def start(self) -> "FakeAnbieter":
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=5)

    def __enter__(self) -> "FakeAnbieter":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Fake-Anbieter mit OpenAI-kompatibler Schnittstelle")
    ap.add_argument("--port", type=int, default=8999)
    ap.add_argument("--dauer", type=float, default=10.0, help="Wartezeit des Modells „langsam“ in Sekunden")
    args = ap.parse_args()
    with FakeAnbieter(port=args.port) as f:
        f.dauer = args.dauer
        # Der Fake sieht das Testbild nicht: Der Verbindungstest nimmt eine zufällige zweistellige Zahl und sucht sie in
        # der Antwort. Von Hand antwortet der Fake daher mit allen zweistelligen Zahlen (`ohne-bild` bleibt durchgefallen).
        f.bild_antwort = " ".join(str(n) for n in range(10, 100))
        print(f"Fake-Anbieter läuft: {f.url}  (Modelle: {', '.join(MODELLE)})", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
