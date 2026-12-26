"""genUt-Server für die Playwright-Tests: echt bis auf den Tunnel (tunnel_attrappe.py), ohne Netz.

    python -m tests.funktionen.lernraum.server_mit_attrappe <port>
"""
import ipaddress
import re
import sys
from pathlib import Path

import uvicorn

from genut import pipeline
from genut.funktionen.lernraum import programm, tunnel, verbinden

programm.vorhanden = lambda: Path("cloudflared")
tunnel._befehl = lambda _: [sys.executable, str(Path(__file__).with_name("tunnel_attrappe.py"))]
tunnel.ADRESSE = re.compile(r"http://127\.0\.0\.1:\d+")
verbinden.PRIVAT = (ipaddress.ip_network("127.0.0.0/8"),)
tunnel.im_dns = lambda host: ["127.0.0.1"]


class FakeKI:
    """Schreibt zum ersten Thema des Fixtures einen neuen Block, ohne Netz."""
    name = "fake"

    def text(self, prompt, bilder):
        raise AssertionError("nicht erwartet")

    def json(self, prompt, schema, bilder):
        neu = "Auftrag: Ergänzen" in prompt
        return {"neue_bloecke": [{"thema_id": "t-00000001", "block": {"typ": "text", "quelle": "ki", "md": "Denk an Kuchenstücke."}}]} if neu else {}


pipeline.waehlen = lambda name: FakeKI()

if __name__ == "__main__":
    uvicorn.run("genut.server:app", host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
