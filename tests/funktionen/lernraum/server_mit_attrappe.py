"""genUt-Server für die Playwright-Tests: echt bis auf den Tunnel (tunnel_attrappe.py), ohne Netz.

    python -m tests.funktionen.lernraum.server_mit_attrappe <port>
"""
import ipaddress
import os
import re
import sys
from pathlib import Path

import uvicorn

from genut import env_datei, pipeline
from genut.funktionen.lernraum import eigen, programm, raum_server, tunnel, verbinden

programm.vorhanden = lambda: Path("cloudflared")
tunnel._befehl = lambda _: [sys.executable, str(Path(__file__).with_name("tunnel_attrappe.py"))]
tunnel.ADRESSE = re.compile(r"http://127\.0\.0\.1:\d+")
verbinden.PRIVAT = (ipaddress.ip_network("127.0.0.0/8"),)
tunnel.im_dns = lambda host: ["127.0.0.1"]
env_datei.pfad = lambda: Path(os.environ["GENUT_CONFIG"]).with_name(".env")   # nie die echte
verbinden._aufloesen = lambda host: ["192.168.1.1"]                            # ein Name, der ins eigene Netz zeigt
if aussen := os.environ.get("GENUT_ATTRAPPE_EIGEN"):                           # eigene Adresse (019)
    eigen.ursprung = lambda host: f"http://127.0.0.1:{aussen.split(':')[0]}"
if os.environ.get("GENUT_ADRESSE_SPAET"):   # der Eintrag im DNS kommt nicht, das WLAN geht
    tunnel.im_dns = lambda host: []
    tunnel.LANGE_S = 1
    raum_server.wlan_adresse = lambda: "127.0.0.1"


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
