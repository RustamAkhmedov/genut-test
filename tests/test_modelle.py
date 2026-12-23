"""Adapter ohne echte Dienste: Anfrageformat und Antwort-Auswertung mit gemocktem httpx bzw. Fake-Claude."""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import httpx
import pytest

from genut.modelle import claude_code
from genut.modelle.base import ModellFehler, json_aus_text
from genut.modelle.claude_code import ClaudeCode
from genut.modelle.lauf import Abgebrochen, Lauf, mit_lauf
from genut.modelle import ollama as ollama_modul
from genut.modelle.ollama import Ollama
from tests.conftest import FIX

_SELBST_STARTEN = ollama_modul._selbst_starten   # echte Funktion, bevor conftest.py sie sperrt
FOTO = FIX / "fotos" / "001.jpg"


class Antwort:
    def __init__(self, status, daten):
        self.status_code, self._d = status, daten
        self.text = json.dumps(daten)

    def json(self):
        return self._d


def test_json_aus_text():
    assert json_aus_text('Hier:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert json_aus_text('bla {"a": {"b": 2}} bla') == {"a": {"b": 2}}
    with pytest.raises(ModellFehler):
        json_aus_text("kein json")


def test_ollama_anfrage(monkeypatch):
    gesendet = {}

    def post(url, json, timeout):
        gesendet.update(url=url, body=json)
        return Antwort(200, {"message": {"content": '{"x": 1}'}, "prompt_eval_count": 7, "eval_count": 3})

    monkeypatch.setattr(ollama_modul.netz, "post", post)
    verbrauch = []
    l = Lauf()
    l.verbrauch = lambda e, a: verbrauch.append((e, a))
    o = Ollama({"url": "http://h:1", "modell": "m"})
    with mit_lauf(l):
        assert o.json("{{bild_hinweis}}\nAufgabe", {"type": "object"}, [FOTO]) == {"x": 1}
    assert verbrauch == [(7, 3)]
    msg = gesendet["body"]["messages"][0]
    assert gesendet["url"] == "http://h:1/api/chat" and gesendet["body"]["format"] == {"type": "object"}
    assert len(msg["images"]) == 1 and "001.jpg" in msg["content"] and "{{" not in msg["content"]


@pytest.mark.parametrize("fehler, art", [
    (httpx.ConnectError("refused"), "lokal_aus"),
    (httpx.ReadTimeout("zu langsam"), "zeit"),
])
def test_ollama_netzfehler_art(monkeypatch, fehler, art):
    def post(url, json, timeout):
        raise fehler

    monkeypatch.setattr(ollama_modul.netz, "post", post)
    with pytest.raises(ModellFehler) as e:
        Ollama({"url": "http://h:1", "modell": "m"}).text("x", [])
    assert e.value.art == art


def test_ollama_startet_sich_bei_verbindungsfehler_selbst_und_wiederholt_einmal(monkeypatch):
    aufrufe = []

    def post(url, json, timeout):
        aufrufe.append(url)
        if len(aufrufe) == 1:
            raise httpx.ConnectError("refused")
        return Antwort(200, {"message": {"content": "hallo"}})

    gestartet = []
    monkeypatch.setattr(ollama_modul.netz, "post", post)
    monkeypatch.setattr(ollama_modul, "_selbst_starten", lambda basis: gestartet.append(basis) or True)
    assert Ollama({"url": "http://localhost:11434", "modell": "m"}).text("x", []) == "hallo"
    assert gestartet == ["http://localhost:11434"] and len(aufrufe) == 2


def test_ollama_start_ohne_erfolg_bleibt_lokal_aus(monkeypatch):
    def post(url, json, timeout):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(ollama_modul.netz, "post", post)
    monkeypatch.setattr(ollama_modul, "_selbst_starten", lambda basis: False)
    with pytest.raises(ModellFehler) as e:
        Ollama({"url": "http://localhost:11434", "modell": "m"}).text("x", [])
    assert e.value.art == "lokal_aus"


def test_ollama_selbst_starten_nur_lokal_und_nur_wenn_installiert(monkeypatch):
    gestartet = []
    monkeypatch.setattr(ollama_modul.subprocess, "Popen", lambda *a, **k: gestartet.append((a, k)))
    monkeypatch.setattr(ollama_modul, "_programm", lambda: "/usr/bin/ollama")
    assert _SELBST_STARTEN("http://fremd.example:11434") is False and gestartet == []
    monkeypatch.setattr(ollama_modul, "_programm", lambda: None)
    assert _SELBST_STARTEN("http://localhost:11434") is False and gestartet == []
    monkeypatch.setattr(ollama_modul, "_programm", lambda: "/usr/bin/ollama")
    monkeypatch.setattr(ollama_modul.netz, "get", lambda url, **k: Antwort(200, {"models": []}))
    assert _SELBST_STARTEN("http://localhost:11500") is True
    (args, kw), = gestartet
    assert args[0] == ["/usr/bin/ollama", "serve"] and kw["env"]["OLLAMA_HOST"] == "localhost:11500"


def test_ollama_http_fehler_art(monkeypatch):
    monkeypatch.setattr(ollama_modul.netz, "post", lambda url, json, timeout: Antwort(404, {"error": "model not found"}))
    with pytest.raises(ModellFehler) as e:
        Ollama({"url": "http://h:1", "modell": "m"}).text("x", [])
    assert e.value.art == "modell_fehlt"
    monkeypatch.setattr(ollama_modul.netz, "post", lambda url, json, timeout: Antwort(500, {"error": "x"}))
    with pytest.raises(ModellFehler) as e:
        Ollama({"url": "http://h:1", "modell": "m"}).text("x", [])
    assert e.value.art is None


def test_ollama_abbruch_wird_nicht_eingepackt(monkeypatch):
    def post(url, json, timeout):
        raise Abgebrochen()

    monkeypatch.setattr(ollama_modul.netz, "post", post)
    with pytest.raises(Abgebrochen):
        Ollama({"url": "http://h:1", "modell": "m"}).text("x", [])


FAKE_CLAUDE = Path(__file__).parent / "fixtures" / ("fake_claude.cmd" if os.name == "nt" else "fake_claude.py")
NUR_POSIX = pytest.mark.skipif(os.name == "nt", reason="Prozessgruppen-Prüfung nur unter POSIX")


class FakeClaude:
    """Echtes Fake-Programm statt `claude` (tests/fixtures/fake_claude.py); merkt Kommandozeile und PID jedes
    Starts, der Prompt (stdin) landet in `protokoll`, die PIDs der Kindprozesse in `pids`."""

    def __init__(self, tmp_path, monkeypatch):
        self.starts: list[dict] = []
        self.protokoll = tmp_path / "prompt.txt"
        self.pids = tmp_path / "pids.txt"
        self.json_datei = tmp_path / "antwort.json"
        self.json_datei.write_text('{"a": 1}', encoding="utf-8")
        self._mp = monkeypatch
        for name, wert in (("PROTOKOLL", self.protokoll), ("PIDS", self.pids), ("JSON", self.json_datei)):
            monkeypatch.setenv(f"FAKE_CLAUDE_{name}", str(wert))
        monkeypatch.delenv("FAKE_CLAUDE_DAUER", raising=False)
        monkeypatch.delenv("FAKE_CLAUDE_MODUS", raising=False)
        starts, echt = self.starts, subprocess.Popen

        class Merker(echt):
            def __init__(self, cmd, *args, **kwargs):
                super().__init__(cmd, *args, **kwargs)
                starts.append({"cmd": list(cmd), "pid": self.pid, "kwargs": kwargs})

        monkeypatch.setattr(claude_code.subprocess, "Popen", Merker)

    def setze(self, **werte):
        for name, wert in werte.items():
            self._mp.setenv(f"FAKE_CLAUDE_{name.upper()}", str(wert))

    def modell(self) -> ClaudeCode:
        return ClaudeCode({"befehl": str(FAKE_CLAUDE)})

    @property
    def cmd(self) -> list[str]:
        return self.starts[0]["cmd"]

    def prompt(self) -> str:
        return self.protokoll.read_text(encoding="utf-8")

    def kind_pids(self) -> list[int]:
        return [int(z) for z in self.pids.read_text().split()] if self.pids.exists() else []


@pytest.fixture
def fake(tmp_path, monkeypatch) -> FakeClaude:
    return FakeClaude(tmp_path, monkeypatch)


def _ist_beendet(pid: int, frist: float = 3.0) -> bool:
    """Prozess weg? Verwaiste Kindprozesse räumt init bzw. der Subreaper auf, das dauert einen Augenblick."""
    ende = time.monotonic() + frist
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() > ende:
            return False
        time.sleep(0.05)


def test_claude_code_aufruf(fake):
    """Ohne Lauf (z. B. Prüfung) dasselbe Ergebnis wie vor 008."""
    assert fake.modell().json("{{bild_hinweis}}\nX", {"type": "object"}, [FOTO]) == {"a": 1}
    cmd = fake.cmd
    assert cmd[cmd.index("--allowedTools") + 1] == "Read"
    assert "Bash" in cmd[cmd.index("--disallowedTools") + 1]
    assert cmd[cmd.index("--add-dir") + 1] == str(FOTO.resolve().parent)
    assert fake.starts[0]["kwargs"]["encoding"] == "utf-8"   # Windows: Ausgabe der CLI ist UTF-8, nicht cp1252
    assert str(FOTO.resolve()) in fake.prompt()
    if os.name == "nt":   # fake_claude.cmd: über cmd.exe geht das Schema in den Prompt
        assert "--json-schema" not in cmd and '{"type":"object"}' in fake.prompt()
    else:
        assert "--json-schema" in cmd
        assert fake.starts[0]["kwargs"]["start_new_session"] is True


def test_claude_code_modell_auf_der_kommandozeile(fake):
    c = ClaudeCode({"befehl": str(FAKE_CLAUDE), "modell": "sonnet"})
    assert c.text("x", []) == "Text"
    assert fake.cmd[fake.cmd.index("--model") + 1] == "sonnet" and "--add-dir" not in fake.cmd


def test_claude_code_grosser_prompt_ueber_stdin(fake):
    """Errno 7 „Argument list too long“: Der Prompt darf nie als Argument mitgehen
    (Linux: höchstens 128 KiB je Argument, Windows: 32767 Zeichen für die ganze Zeile)."""
    prompt = "Transkript " + "x" * 300_000
    assert fake.modell().text(prompt, []) == "Text"
    assert fake.prompt() == prompt
    assert all(len(a) < 1000 for a in fake.cmd) and "-p" in fake.cmd


def test_claude_code_zu_grosses_schema_kommt_in_den_prompt(fake):
    """Passt das Schema nicht als Argument auf die Kommandozeile, steht es im Prompt (über stdin)."""
    schema = {"type": "object", "description": "y" * 200_000}
    assert fake.modell().json("Aufgabe", schema, []) == {"a": 1}
    assert "--json-schema" not in fake.cmd
    assert fake.prompt().startswith("Aufgabe") and "y" * 1000 in fake.prompt()


def test_claude_code_grenzen_der_kommandozeile(monkeypatch):
    monkeypatch.setattr(claude_code.shutil, "which", lambda b: None)
    monkeypatch.setattr(claude_code.os, "name", "posix")   # der Test läuft auch auf dem Windows-Runner
    kurz, lang = ["claude", "-p", "x" * 20_000], ["claude", "-p", "x" * 40_000]
    assert claude_code._zeile_passt(kurz) and claude_code._zeile_passt(lang)
    assert not claude_code._zeile_passt(["claude", "x" * 130_000])        # Linux: ein Argument > 128 KiB
    monkeypatch.setattr(claude_code.os, "name", "nt")
    assert claude_code._zeile_passt(kurz) and not claude_code._zeile_passt(lang)   # Windows: 32767 Zeichen
    assert not claude_code._zeile_passt(["C:\\npm\\claude.cmd", "-p", "x" * 9_000])  # über cmd.exe: 8191


@pytest.mark.parametrize("modus, art, text", [
    ("limit", "tageslimit", "usage limit"),
    ("login", "nicht_angemeldet", "/login"),
    ("ueberlastet", "ueberlastet", "Overloaded"),
])
def test_claude_code_fehlerarten(fake, modus, art, text):
    fake.setze(modus=modus)
    with pytest.raises(ModellFehler, match=text) as e:
        fake.modell().text("x", [])
    assert e.value.art == art


@pytest.mark.parametrize("ausgabe, art", [
    ("Credit balance is too low", "guthaben"),
    ("Not logged in · Please run /login", "nicht_angemeldet"),
    ('API Error: 429 {"error":{"type":"rate_limit_error"}}', "zu_viele_anfragen"),
    ("You've hit your limit · resets 5pm", "tageslimit"),
    ("irgendwas anderes", None),
])
def test_claude_code_fehlermuster(ausgabe, art):
    assert claude_code._fehlerart(ausgabe) == art


def test_claude_code_programm_fehlt(monkeypatch, tmp_path):
    monkeypatch.setattr(claude_code, "_befehl_finden", lambda b: b)   # nie auf ein echtes `claude` ausweichen
    with pytest.raises(ModellFehler) as e:
        ClaudeCode({"befehl": str(tmp_path / "gibt-es-nicht")}).text("x", [])
    assert e.value.art == "programm_fehlt"


def test_claude_code_absturz_sofort_erkannt(fake):
    """SC-002: Stirbt der Prozess, kommt der Fehler ohne Wartezeit."""
    fake.setze(modus="absturz")
    start = time.monotonic()
    with pytest.raises(ModellFehler) as e:
        fake.modell().text("x", [])
    assert time.monotonic() - start < 2 and e.value.art is None


def test_claude_code_verbrauch_und_lebenszeichen(fake):
    fake.setze(dauer=1.6)
    zeichen, verbrauch = [], []
    lf = Lauf(bei_lebenszeichen=zeichen.append, bei_verbrauch=lambda e, a: verbrauch.append((e, a)))
    with mit_lauf(lf):
        assert fake.modell().text("x", []) == "Text"
    assert verbrauch == [(10, 5)]
    assert zeichen and set(zeichen) == {"Claude arbeitet"}


def test_claude_code_verbrauch_mit_cache():
    gemeldet = []
    with mit_lauf(Lauf(bei_verbrauch=lambda e, a: gemeldet.append((e, a)))):
        claude_code._verbrauch_melden({"usage": {"input_tokens": 3, "cache_read_input_tokens": 100,
                                                 "cache_creation_input_tokens": 20, "output_tokens": 7}})
        claude_code._verbrauch_melden({"usage": {"output_tokens": 7}})
        claude_code._verbrauch_melden({})
    assert gemeldet == [(123, 7), (None, 7)]


@NUR_POSIX
def test_claude_code_abbruch_beendet_prozessbaum(fake):
    """SC-003: Abbruch aus einem zweiten Thread → Abgebrochen in < 5 s, Prozess und Kindprozess beendet."""
    fake.setze(dauer=60)
    lf = Lauf()
    zeit = {}

    def abbrechen():
        ende = time.monotonic() + 10
        while not fake.kind_pids() and time.monotonic() < ende:   # Kindprozess läuft schon
            time.sleep(0.02)
        time.sleep(0.5)
        zeit["abbruch"] = time.monotonic()
        lf.abbruch.set()

    t = threading.Thread(target=abbrechen)
    t.start()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        fake.modell().text("x", [])
    t.join()
    assert time.monotonic() - zeit["abbruch"] < 5
    assert fake.kind_pids()
    assert _ist_beendet(fake.starts[0]["pid"], 0)
    assert all(_ist_beendet(p) for p in fake.kind_pids())


def test_claude_code_abbruch_vor_dem_start(fake):
    lf = Lauf()
    lf.abbruch.set()
    with mit_lauf(lf), pytest.raises(Abgebrochen):
        fake.modell().text("x", [])
    assert fake.starts == []


def test_claude_code_zeitgrenze(fake, monkeypatch):
    monkeypatch.setattr(claude_code, "TIMEOUT", 1)
    fake.setze(dauer=5)
    start = time.monotonic()
    with pytest.raises(ModellFehler) as e:
        fake.modell().text("x", [])
    assert e.value.art == "zeit" and time.monotonic() - start < 4.5
    if os.name != "nt":
        assert _ist_beendet(fake.starts[0]["pid"], 0)
        assert all(_ist_beendet(p) for p in fake.kind_pids())


class _Wartelos(Lauf):
    """Lauf ohne echtes Warten: merkt sich Wartezeiten und Hinweise."""

    def __init__(self, abbruch_beim_warten: bool = False):
        super().__init__(bei_hinweis=lambda t: self.hinweise.append(t),
                         bei_verbrauch=lambda e, a: self.verbrauch_liste.append((e, a)))
        self.hinweise: list[str] = []
        self.wartet: list[float] = []
        self.verbrauch_liste: list[tuple] = []
        self._abbruch_beim_warten = abbruch_beim_warten

    def warten(self, sekunden, text):
        self.hinweis(text)
        self.wartet.append(sekunden)
        if self._abbruch_beim_warten:
            raise Abgebrochen()


def _gemini(monkeypatch, antworten, modell="gemini-3.8-flash"):
    """Gemini mit festem Modell; `antworten` ist eine Liste von Antwort-Objekten oder Ausnahmen."""
    from genut.modelle import gemini as gm
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    aufrufe = []

    def post(url, json, headers, timeout):
        aufrufe.append(url)
        a = antworten[min(len(aufrufe), len(antworten)) - 1]
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(gm.netz, "post", post)
    return gm.Gemini({"modell": modell}), aufrufe


def test_gemini_abbruch_waehrend_des_wartens(monkeypatch):
    g, aufrufe = _gemini(monkeypatch, [Antwort(429, {"error": {}})])
    with mit_lauf(_Wartelos(abbruch_beim_warten=True)):
        with pytest.raises(Abgebrochen):
            g.text("x", [])
    assert len(aufrufe) == 1


GEMINI_WARTEN = ("Gemini ist gerade überlastet, das kann viele Minuten dauern. Du kannst warten oder abbrechen und es "
                 "später oder mit einer anderen KI versuchen.")


def test_gemini_hinweise_beim_warten(monkeypatch):
    ok = Antwort(200, {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
    g, _ = _gemini(monkeypatch, [Antwort(429, {"error": {}}), httpx.ConnectError("x"), Antwort(503, {}), ok])
    lf = _Wartelos()
    with mit_lauf(lf):
        assert g.text("x", []) == "OK"
    assert lf.hinweise == ["Zu viele Anfragen an Gemini, neuer Versuch in 10 s",
                           "Gemini-Verbindung unterbrochen, neuer Versuch in 20 s",
                           GEMINI_WARTEN, "Gemini ist ausgelastet, neuer Versuch in 5 s"]


@pytest.mark.parametrize("antwort,art", [
    (Antwort(429, {"error": {"details": [{"quotaId": "RequestsPerDay"}]}}), "tageslimit"),
    (Antwort(429, {"error": {}}), "zu_viele_anfragen"),
    (Antwort(503, {"error": {}}), "ueberlastet"),
    (Antwort(400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}), "schluessel_ungueltig"),
    (Antwort(403, {"error": {}}), "schluessel_ungueltig"),
    (Antwort(404, {"error": {}}), "modell_fehlt"),
    (Antwort(200, {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "x"}]}}]}),
     "abgeschnitten"),
    (httpx.ConnectError("x"), "keine_verbindung"),
    (httpx.ConnectTimeout("x"), "keine_verbindung"),
    (httpx.ReadTimeout("x"), "zeit"),
])
def test_gemini_fehlerarten(monkeypatch, antwort, art):
    from genut.modelle import gemini as gm
    monkeypatch.setattr(gm, "VERSUCHE", 1)
    g, _ = _gemini(monkeypatch, [antwort])
    with mit_lauf(_Wartelos()):
        with pytest.raises(ModellFehler) as e:
            g.text("x", [])
    assert e.value.art == art


def test_gemini_verbrauch(monkeypatch):
    g, _ = _gemini(monkeypatch, [Antwort(200, {"candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                                               "usageMetadata": {"promptTokenCount": 12,
                                                                 "candidatesTokenCount": 5}})])
    lf = _Wartelos()
    with mit_lauf(lf):
        g.text("x", [])
    assert lf.verbrauch_liste == [(12, 5)]


def test_gemini_anfrage_modellwahl_und_retry(monkeypatch):
    from genut.modelle import gemini as gm
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    aufrufe = []

    def get(url, params, headers, timeout):
        class R(Antwort):
            def raise_for_status(self):
                pass
        return R(200, {"models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.9-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.8-pro", "supportedGenerationMethods": ["generateContent"]}]})

    def post(url, json, headers, timeout):
        aufrufe.append((url, json, headers))
        if len(aufrufe) == 1:
            return Antwort(429, {"error": {"details": [{"retryDelay": "3s"}]}})
        return Antwort(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": "nachdenken", "thought": True}, {"text": '{"ok": 1}'}]}}]})

    monkeypatch.setattr(gm.netz, "get", get)
    monkeypatch.setattr(gm.netz, "post", post)
    g = gm.Gemini({"modell": ""})
    with mit_lauf(_Wartelos()):
        assert g.json("{{bild_hinweis}}\nAufgabe", {"type": "object"}, [FOTO]) == {"ok": 1}
    url, body, headers = aufrufe[-1]
    assert len(aufrufe) == 2 and url.endswith("/models/gemini-3.8-flash:generateContent")
    assert g._kandidaten() == ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.9-flash-lite"]  # lite zuletzt, 2.x/pro nie
    assert headers["x-goog-api-key"] == "test"
    teile = body["contents"][0]["parts"]
    assert "001.jpg" in teile[0]["text"] and teile[1]["inline_data"]["mime_type"] == "image/jpeg"
    assert body["generationConfig"]["responseJsonSchema"] == {"type": "object"}


def test_gemini_ohne_schluessel(monkeypatch, tmp_path):
    from genut.modelle import gemini as gm
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(gm, "WURZEL", tmp_path)
    with pytest.raises(ModellFehler, match="aistudio") as e:
        gm.Gemini({"modell": "x"}).text("hallo", [])
    assert e.value.art == "schluessel_fehlt"
    (tmp_path / ".env").write_text("# Kommentar\nGEMINI_API_KEY=abc123\n")
    assert gm.schluessel() == "abc123"


def test_gemini_weicht_bei_ueberlastung_aus(monkeypatch):
    from genut.modelle import gemini as gm
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    urls = []

    def post(url, json, headers, timeout):
        urls.append(url)
        if "3.8" in url:
            return Antwort(503, {"error": {"status": "UNAVAILABLE"}})
        return Antwort(200, {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})

    monkeypatch.setattr(gm.netz, "post", post)
    g = gm.Gemini({"modell": ""})
    g._liste = ["gemini-3.8-flash", "gemini-3.7-flash"]
    lf = _Wartelos()
    with mit_lauf(lf):
        assert g.text("x", []) == "OK" and "3.7" in urls[-1] and len(urls) == 3
        assert g.text("y", []) == "OK" and "3.7" in urls[-1]
    assert lf.hinweise == [GEMINI_WARTEN, "Gemini ist ausgelastet, neuer Versuch in 5 s",
                           "gemini-3.8-flash ist überlastet, nehme gemini-3.7-flash"]   # bleibt beim funktionierenden Modell


def test_gemini_zu_komplexes_schema_und_tageslimit(monkeypatch):
    from genut.modelle import gemini as gm
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(gm, "_ZU_KOMPLEX", set())
    aufrufe = []

    def post(url, json, headers, timeout):
        aufrufe.append((url, json))
        if "3.8" in url:
            return Antwort(429, {"error": {"details": [{"violations": [
                {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "4000s"}]}})
        if "responseJsonSchema" in json["generationConfig"]:
            return Antwort(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
        return Antwort(200, {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]})

    monkeypatch.setattr(gm.netz, "post", post)
    g = gm.Gemini({"modell": ""})
    g._liste = ["gemini-3.8-flash", "gemini-3.7-flash"]
    schema = {"type": "object", "properties": {"a": {"type": "integer"}}}
    lf = _Wartelos()
    with mit_lauf(lf):
        assert g.json("x", schema, []) == {"a": 1}
    assert "Tageslimit von gemini-3.8-flash erreicht, nehme gemini-3.7-flash" in lf.hinweise
    url, body = aufrufe[-1]
    assert "3.7" in url and '"properties"' in body["contents"][0]["parts"][0]["text"]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    n = len(aufrufe)
    with mit_lauf(lf):
        assert g.json("y", schema, []) == {"a": 1} and len(aufrufe) == n + 1   # gemerkt: kein 400-Versuch mehr


def test_ki_schalter_api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from genut.config import laden
    from genut.server import app
    cfg = tmp_path / "config.toml"
    cfg.write_text('[server]\nport = 8765\n\n[modell]\nstandard = "claude_code"   # Kommentar bleibt\n\n[ollama]\nmodell = "x"\n')
    monkeypatch.setenv("GENUT_CONFIG", str(cfg))
    laden.cache_clear()
    try:
        c = TestClient(app)
        assert c.get("/api/ki").json()["standard"] == "claude_code"
        r = c.put("/api/ki", json={"standard": "gemini"})
        assert r.status_code == 200 and r.json()["standard"] == "gemini"
        text = cfg.read_text(encoding="utf-8")
        assert 'standard = "gemini"   # Kommentar bleibt' in text and 'modell = "x"' in text
        assert c.put("/api/ki", json={"standard": "quatsch"}).status_code == 400
    finally:
        laden.cache_clear()
