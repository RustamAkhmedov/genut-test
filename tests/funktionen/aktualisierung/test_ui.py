"""Leiste „Neue Version verfügbar“ im Browser (Feature 015 T018)."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from tests.conftest import alle_hinweise_bestaetigen

WURZEL = Path(__file__).resolve().parents[3]


class _Release(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        daten = json.dumps({"tag_name": "genut-v99.0.0"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *a):
        pass


def test_leiste_zeigen_und_spaeter(tmp_path):
    shot = pytest.importorskip("tests.shot")
    if shot.browser_pfad() is None:
        pytest.skip("kein Chrome/Chromium gefunden")
    from playwright.sync_api import expect, sync_playwright

    quelle = HTTPServer(("127.0.0.1", 0), _Release)
    threading.Thread(target=quelle.serve_forever, daemon=True).start()
    projekte = tmp_path / "projekte"
    alle_hinweise_bestaetigen(projekte)
    cfg = tmp_path / "config.toml"
    cfg.write_text("[funktionen]\nki_einrichtung = false\n", encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "genut.server:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                            cwd=WURZEL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, "GENUT_PROJEKTE": str(projekte), "GENUT_CONFIG": str(cfg),
                                 "GENUT_RELEASE_QUELLE": f"http://127.0.0.1:{quelle.server_port}/latest"})
    try:
        for _ in range(150):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/gruppen", timeout=1).close()
                break
            except OSError:
                assert proc.poll() is None, "Server startet nicht"
                time.sleep(0.2)
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=shot.browser_pfad(), args=["--no-sandbox"])
            s = b.new_context(viewport={"width": 375, "height": 800}).new_page()
            s.goto(f"http://127.0.0.1:{port}/")
            leiste = s.get_by_role("region", name="Neue Version")
            expect(leiste).to_contain_text("Neue Version verfügbar (99.0.0).")
            expect(leiste.get_by_role("link", name="Zur Download-Seite")).to_have_attribute("href", "https://rustamakhmedov.github.io/genut-test/download.html")
            assert s.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            if ordner := os.environ.get("GENUT_BILDER"):
                s.screenshot(path=f"{ordner}/leiste.png")
            leiste.get_by_role("button", name="Später").click()
            expect(leiste).to_have_count(0)
            s.reload()
            s.wait_for_load_state("networkidle")
            expect(leiste).to_have_count(0)
            b.close()
    finally:
        proc.terminate()
        proc.wait(10)
        quelle.shutdown()
