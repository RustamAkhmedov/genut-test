"""Attrappe von `cloudflared` für Tests ohne Netz: gleiche Aufrufzeile, gleiche Meldungen, eigener kleiner Port-Umleiter.

Die „Adresse“ ist `http://127.0.0.1:<port>`; endet die Attrappe, ist sie tot wie beim echten Tunnel. Verhalten über
`GENUT_ATTRAPPE`: `gut` (Standard), `nur_http2`, `nie`, `endet`, `faellt_um` (endet kurz nach dem Verbinden),
`trennt` (verliert die Verbindung und kommt wieder), `limit` (Cloudflare lehnt mit 429 ab, zu viele Tunnel aus diesem Netz).
`GENUT_ATTRAPPE_DATEI`: steht dort etwas, gilt das. So ändern Tests das Verhalten eines laufenden Servers.

Mit `run` spielt sie den Tunnel mit eigener Domain (019): Der Schlüssel kommt aus `TUNNEL_TOKEN`, das Ziel kennt sonst nur Cloudflare,
hier steht es in `GENUT_ATTRAPPE_EIGEN` als `<Port von außen>:<Port des Raums>`. Dazu `schluessel_falsch` (Cloudflare lehnt ab, das
Programm versucht es weiter) und `schluessel_kaputt` (Programm endet).
"""
import os
import socket
import sys
import threading
import time
from pathlib import Path


def sag(text: str) -> None:
    print(f"2026-12-25T10:00:00Z INF {text}", file=sys.stderr, flush=True)


def pumpen(a: socket.socket, b: socket.socket) -> None:
    try:
        while daten := a.recv(65536):
            b.sendall(daten)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def umleiten(lauscher: socket.socket, ziel: int) -> None:
    while True:
        c, _ = lauscher.accept()
        try:
            z = socket.create_connection(("127.0.0.1", ziel))
        except OSError:
            c.close()
            continue
        for paar in ((c, z), (z, c)):
            threading.Thread(target=pumpen, args=paar, daemon=True).start()


def main() -> None:
    arg = sys.argv[1:]
    assert arg[0] == "tunnel" and "--no-autoupdate" in arg and "--config" in arg
    art, eigen, aussen = arg[arg.index("--protocol") + 1], arg[-1] == "run", 0
    if eigen:
        assert os.environ["TUNNEL_TOKEN"].startswith("eyJ") and "--url" not in arg and "--token" not in arg
        aussen, ziel = map(int, os.environ["GENUT_ATTRAPPE_EIGEN"].split(":"))
    else:
        assert "TUNNEL_TOKEN" not in os.environ
        ziel = int(arg[arg.index("--url") + 1].rsplit(":", 1)[1])
    verhalten = os.environ.get("GENUT_ATTRAPPE", "gut")
    if (datei := os.environ.get("GENUT_ATTRAPPE_DATEI")) and Path(datei).exists():
        verhalten = Path(datei).read_text(encoding="utf-8").strip()
    if verhalten == "limit":   # wörtlich von cloudflared 2026.12.2, 2026-12-28
        sag("Requesting new quick Tunnel on trycloudflare.com...")
        print("quick tunnel provisioning failed with status 429", file=sys.stderr, flush=True)
        sys.exit(1)
    if verhalten == "endet":
        sag('failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel"')
        sys.exit(1)
    if verhalten == "schluessel_kaputt":   # wörtlich von cloudflared 2026.12.1, ohne Netz
        print("Provided Tunnel token is not valid.", file=sys.stderr, flush=True)
        sys.exit(1)
    if verhalten == "schluessel_falsch":   # Wortlaut nur aus Berichten anderer, nicht selbst gesehen
        sag('Register tunnel error from server side error="Unauthorized: Invalid tunnel secret" connIndex=0 event=0')
        time.sleep(60)
    lauscher = socket.create_server(("127.0.0.1", aussen))
    sag(f"|  http://127.0.0.1:{lauscher.getsockname()[1]}  |" if not eigen else "Starting tunnel tunnelID=11111111-2222-3333-4444-555555555555")
    if verhalten == "nie" or (verhalten == "nur_http2" and art == "quic"):
        time.sleep(60)
    sag(f"Registered tunnel connection connIndex=0 protocol={art}")
    threading.Thread(target=umleiten, args=(lauscher, ziel), daemon=True).start()
    if verhalten == "faellt_um":
        time.sleep(1)
        sys.exit(1)
    if verhalten == "trennt":
        time.sleep(1)
        sag("Lost connection with the edge")
        time.sleep(1)
        sag("Registered tunnel connection connIndex=0")
    time.sleep(600)


if __name__ == "__main__":
    main()
