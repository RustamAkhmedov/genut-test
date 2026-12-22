"""Kurzer Selbsttest des Fake-Anbieters (tests/fixtures/fake_openai.py)."""
import json
import threading
import time

import httpx

from tests.fixtures.fake_openai import STANDARD_JSON, FakeAnbieter


def _chat(fake, modell, inhalt="Hallo", **extra):
    return httpx.post(fake.url + "/chat/completions", json={
        "model": modell, "messages": [{"role": "user", "content": inhalt}], **extra}, timeout=10)


BILD = [{"type": "text", "text": "Zahl?"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AA=="}}]


def test_modelle_und_text():
    with FakeAnbieter() as fake:
        r = httpx.get(fake.url + "/models", timeout=5)
        assert {m["id"] for m in r.json()["data"]} >= {"ok", "whisper-1"}
        antwort = _chat(fake, "ok").json()
        assert antwort["choices"][0]["message"]["content"] == "OK"
        assert antwort["usage"] == {"prompt_tokens": 11, "completion_tokens": 7}
        fake.models_status = 401
        assert httpx.get(fake.url + "/models", timeout=5).status_code == 401
        assert len(fake.anfragen) == 3 and fake.anfragen[1]["body"]["model"] == "ok"


def test_json_bild_und_ablehnungen():
    with FakeAnbieter() as fake:
        fmt = {"type": "json_schema", "json_schema": {"name": "a", "schema": {}}}
        inhalt = _chat(fake, "ok", response_format=fmt).json()["choices"][0]["message"]["content"]
        assert json.loads(inhalt) == STANDARD_JSON
        assert _chat(fake, "ok", BILD).json()["choices"][0]["message"]["content"] == "42"
        assert "keine Bilder" in _chat(fake, "ohne-bild", BILD).json()["choices"][0]["message"]["content"]
        assert _chat(fake, "bild-400", BILD).status_code == 400
        assert _chat(fake, "nur-json-object", response_format=fmt).status_code == 400
        assert _chat(fake, "nur-json-object", response_format={"type": "json_object"}).status_code == 200
        assert _chat(fake, "nur-text", response_format={"type": "json_object"}).status_code == 400
        assert _chat(fake, "leer").json()["choices"][0]["message"]["content"].strip() == ""
        assert _chat(fake, "laenge").json()["choices"][0]["finish_reason"] == "length"


def test_stoerung_und_langsam():
    with FakeAnbieter() as fake:
        fake.stoerung(429, n=2, text="zu viele", retry_after=3)
        r = _chat(fake, "ok")
        assert r.status_code == 429 and r.headers["retry-after"] == "3"
        assert _chat(fake, "ok").status_code == 429
        assert _chat(fake, "ok").status_code == 200
        fake.dauer = 0.3
        t0 = time.monotonic()
        assert _chat(fake, "langsam").status_code == 200 and time.monotonic() - t0 >= 0.3


def test_langsam_bricht_bei_geschlossener_verbindung_ab():
    with FakeAnbieter() as fake:
        fake.dauer = 30
        def anfrage():
            try:
                httpx.post(fake.url + "/chat/completions", json={"model": "langsam", "messages": []}, timeout=0.5)
            except httpx.TimeoutException:
                pass
        t = threading.Thread(target=anfrage)
        t0 = time.monotonic()
        t.start()
        t.join(5)
        assert time.monotonic() - t0 < 5
        fake.stop()   # darf nicht an dem wartenden Handler hängen bleiben
