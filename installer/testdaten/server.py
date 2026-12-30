"""Test-Release-Quelle für den Installer: antwortet wie die GitHub-API und liefert das Mini-Release aus `mini/`.

    python installer/testdaten/server.py [--port 8099] [--version 0.5.0] [--fehler summe|limit|weg]
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import re
import secrets
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MINI = Path(__file__).resolve().parent / "mini"
REPO = "RustamAkhmedov/genut-test"


def mini_zip(version: str, dazu: dict[str, str] | None = None) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(MINI.rglob("*")):
            if p.is_file():
                daten = p.read_bytes()
                if p.name == "pyproject.toml":
                    daten = daten.replace(b"0.0.0", version.encode())
                info = zipfile.ZipInfo(f"genut-v{version}/{p.relative_to(MINI).as_posix()}", (2026, 12, 22, 12, 0, 0))
                info.external_attr = (0o755 if p.suffix == ".sh" else 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, daten)
        for name, text in (dazu or {}).items():
            z.writestr(f"genut-v{version}/{name}", text)
    return puffer.getvalue()


def adresse(sperre: Path) -> str:
    """Neue Adresse für das Fenster eines laufenden Installers, wie `zugang.Adresse` in Go; jede gilt genau einmal."""
    z = json.loads((sperre / "laeuft.json").read_text(encoding="utf-8"))
    nummer = secrets.token_hex(24)
    siegel = hmac.new(z["schluessel"].encode(), b"oeffnen\0" + nummer.encode(), hashlib.sha256).hexdigest()
    return f"http://{z['host']}/?t={nummer}.{siegel}"


class MiniRelease(ThreadingHTTPServer):
    """`version` und `fehler` lassen sich im Betrieb ändern."""

    daemon_threads = True

    def __init__(self, port: int = 0, version: str = "0.5.0", fehler: str = ""):
        self.version, self.fehler = version, fehler
        super().__init__(("127.0.0.1", port), _Antworten)

    @property
    def adresse(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Antworten(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _senden(self, code: int, daten: bytes = b"") -> None:
        self.send_response(code)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def do_GET(self):
        s: MiniRelease = self.server
        name = f"genut-v{s.version}.zip"
        if s.fehler == "weg":
            return self._senden(502)
        if self.path == f"/repos/{REPO}/releases/latest":
            if s.fehler == "limit":
                return self._senden(403)
            basis = f"{s.adresse}/{REPO}/releases/download/genut-v{s.version}"
            return self._senden(200, json.dumps({
                "tag_name": f"genut-v{s.version}", "draft": False, "prerelease": False,
                "assets": [{"name": n, "browser_download_url": f"{basis}/{n}"} for n in (name, "SHA256SUMS")]}).encode())
        if re.fullmatch(rf"/{REPO}/releases/(latest/download|download/[^/]+)/[^/]+", self.path):
            zip_daten = mini_zip(s.version)
            if self.path.endswith("/SHA256SUMS"):
                return self._senden(200, f"{hashlib.sha256(zip_daten).hexdigest()}  {name}\n".encode())
            if self.path.endswith("/" + name):
                return self._senden(200, zip_daten + (b"manipuliert" if s.fehler == "summe" else b""))
        self._senden(404)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--version", default="0.5.0")
    ap.add_argument("--fehler", default="", choices=["", "summe", "limit", "weg"])
    a = ap.parse_args()
    server = MiniRelease(a.port, a.version, a.fehler)
    print(f"Mini-Release {a.version} auf {server.adresse}", flush=True)
    server.serve_forever()
