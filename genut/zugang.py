"""Wer die Oberfläche öffnen darf: nur, wer genUt über das Symbol startet.

`127.0.0.1` erreicht jedes Konto am selben Rechner, zum Beispiel am Schul-PC. Deshalb gibt es je Start einen Schlüssel:

    Schlüssel   im Speicher und in `.werkzeuge/server.zugang`, nur für dieses Konto lesbar. Ein zweiter Klick aufs Symbol
                liest ihn dort, prüft damit die laufende Instanz (`beweis`) und öffnet ein weiteres Fenster.
    Code        `/?zugang=…` in der Adresse, die der Browser bekommt; gilt genau einmal. Unter Linux und macOS liest jedes
                Konto die Aufrufzeilen aller Programme, deshalb prüft der Server zusätzlich, ob die Verbindung aus dem
                eigenen Konto kommt. Windows zeigt fremden Konten keine Aufrufzeilen.
    Cookie      `genut_<port>`, danach bei jeder Anfrage. Browser trennen Cookies nicht nach Ports, daher der Name.

Geprüft wird in `schutz.NurEigeneOberflaeche`. Ohne `aktivieren` (`uvicorn genut.server:app`) kommt niemand hinein, außer die
Umgebung nennt einen Schlüssel in `GENUT_ZUGANG_SCHLUESSEL` (Tests und Werkzeuge).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

from . import installation
from .prozess import ohne_fenster

PARAMETER = "zugang"
COOKIE_S = 30 * 24 * 3600   # übersteht den Neustart des Browsers; der Schlüssel gilt ohnehin nur für diesen Start
PROC = (Path("/proc/net/tcp"), Path("/proc/net/tcp6"))


class Zugang:
    """Schlüssel eines Starts und alles, was sich daraus ergibt."""

    def __init__(self, schluessel: str | None = None):
        self.schluessel = schluessel or secrets.token_hex(24)
        self._benutzt: set[str] = set()
        self._sperre = threading.Lock()

    def _siegel(self, zweck: str, wert: str = "") -> str:
        return hmac.new(self.schluessel.encode(), f"{zweck}\0{wert}".encode("utf-8", "replace"), hashlib.sha256).hexdigest()

    @property
    def ausweis(self) -> str:
        """Wert des Cookies. Der Schlüssel selbst verlässt den Rechner und die Datei nie."""
        return self._siegel("ausweis")

    def beweis(self, frage: str) -> str:
        """Zeigt einem zweiten Start, dass am Port wirklich diese Instanz antwortet und nicht ein anderes Programm."""
        return self._siegel("beweis", frage)

    def adresse(self, port: int, host: str = "127.0.0.1", **parameter: str) -> str:
        """Öffnet die Oberfläche genau einmal; jeder Aufruf liefert eine neue."""
        nummer = secrets.token_hex(16)
        mehr = "".join(f"{k}={v}&" for k, v in parameter.items())
        return f"http://{host}:{port}/?{mehr}{PARAMETER}={nummer}.{self._siegel('oeffnen', nummer)}"

    def ausweis_gilt(self, wert: str | None) -> bool:
        return wert is not None and hmac.compare_digest(wert.encode("utf-8", "replace"), self.ausweis.encode())

    def einloesen(self, code: str, von=None, an=None) -> bool:
        """`True` beim ersten Mal. Ein fremdes Konto verbraucht den Code nicht, sonst käme das eigene Fenster nicht hinein."""
        nummer, _, siegel = code[:200].partition(".")
        if not nummer or not hmac.compare_digest(siegel.encode("utf-8", "replace"), self._siegel("oeffnen", nummer).encode()):
            return False
        if fremdes_konto(von, an):
            return False
        with self._sperre:
            if nummer in self._benutzt:
                return False
            self._benutzt.add(nummer)
            return True


def cookie_name(port: int) -> str:
    return f"genut_{port}"


# ---------------------------------------------------------------- Der Schlüssel dieses Starts

_aktiv: Zugang | None = None


def aktivieren(port: int) -> Zugang:
    """Neuer Schlüssel für diesen Start. Erst aufrufen, wenn der Port belegt ist, sonst überschriebe ein zweiter Start den
    Schlüssel der laufenden Instanz."""
    global _aktiv
    _aktiv = Zugang()
    ziel = datei()
    neu = ziel.with_name(f"{ziel.name}.{secrets.token_hex(6)}")
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump({"port": port, "schluessel": _aktiv.schluessel}, f)
        os.replace(neu, ziel)
    except OSError as e:   # genUt läuft trotzdem, nur ein zweiter Klick aufs Symbol öffnet dann kein weiteres Fenster
        print(f"Hinweis: {ziel} nicht geschrieben ({e})", file=sys.stderr)
        neu.unlink(missing_ok=True)
    return _aktiv


def aktueller() -> Zugang:
    global _aktiv
    if _aktiv is None:
        _aktiv = Zugang(os.environ.get("GENUT_ZUGANG_SCHLUESSEL") or None)
    return _aktiv


def datei() -> Path:
    return installation.pid_datei().with_name("server.zugang")


def lesen() -> Zugang | None:
    """Zugang zur laufenden Instanz dieser Installation; `None`, wenn keine läuft oder die Datei unbrauchbar ist."""
    try:
        schluessel = json.loads(datei().read_text(encoding="utf-8"))["schluessel"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return Zugang(schluessel) if isinstance(schluessel, str) and len(schluessel) >= 32 else None


def loeschen() -> None:
    """Beim Beenden, aber nur die Datei dieses Starts."""
    da = lesen()
    if da and _aktiv and da.schluessel == _aktiv.schluessel:
        datei().unlink(missing_ok=True)


# ---------------------------------------------------------------- Port

def feste_adresse(host: str) -> str:
    """Zieladresse für bind und Abfragen; `localhost` wird fest zu 127.0.0.1 (sonst träfe es je nach System ::1)."""
    return "::1" if host == "::1" else "127.0.0.1"


def binden(adresse: str, port: int) -> socket.socket | None:
    """Belegt den Port für diesen Start; `None`, wenn er vergeben ist. Wer den Socket hat, ist Eigentümer: Bei zwei
    gleichzeitigen Starts gewinnt genau einer."""
    s = socket.socket(socket.AF_INET6 if ":" in adresse else socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:   # sonst sperrt der eben beendete Server den Port noch eine Minute
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((adresse, port))
        s.listen(128)   # sofort: Linux lässt mehrere Sockets mit SO_REUSEADDR binden, solange keiner lauscht
    except OSError:
        s.close()
        return None
    return s


# ---------------------------------------------------------------- Aus welchem Konto kommt die Verbindung?

def fremdes_konto(von: tuple | None, an: tuple | None) -> bool:
    """Gehört die Gegenstelle `von` dieser Verbindung auf diesem Rechner einem anderen Konto? Lässt sich das System nicht
    fragen, hält das niemanden auf."""
    if not von or not an or os.name == "nt":
        return False
    if sys.platform == "darwin":
        return _fremd_macos(von[:2], an[:2], _lsof)
    return _fremd_linux(von[:2], an[:2], os.getuid(), PROC)


def _kernel(host: str, port: int) -> set[str]:
    """Adresse wie in /proc/net/tcp: 32-Bit-Wörter in der Bytefolge des Rechners. IPv4 auch in der Schreibweise für IPv6."""
    def hexa(roh: bytes) -> str:
        return "".join("%08X" % w for w in struct.unpack(f"={len(roh) // 4}I", roh)) + ":%04X" % port
    if ":" in host:
        return {hexa(socket.inet_pton(socket.AF_INET6, host))}
    roh = socket.inet_aton(host)
    return {hexa(roh), hexa(b"\0" * 10 + b"\xff\xff" + roh)}


def _fremd_linux(von, an, ich: int, dateien) -> bool:
    try:
        v, a = _kernel(*von), _kernel(*an)
    except OSError:
        return True
    lesbar = False
    for d in dateien:
        try:
            zeilen = Path(d).read_text(encoding="ascii", errors="replace").splitlines()
        except OSError:
            continue
        lesbar = True
        for zeile in zeilen:
            f = zeile.split()   # sl local_address rem_address st tx:rx tr:tm retrnsmt uid …
            if len(f) > 7 and f[1] in v and f[2] in a:
                return f[7] not in (str(ich), "0")   # root darf ohnehin alles; unter WSL kommt der Windows-Browser so an
    return lesbar


def _lsof(port: int) -> str:
    try:
        return subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-u", str(os.getuid()), f"-iTCP:{port}", "-Fn"], stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=5, **ohne_fenster()).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _fremd_macos(von, an, fragen) -> bool:
    """lsof zeigt ohne Adminrechte nur Verbindungen des eigenen Kontos: Steht dort nur die Seite des Servers, gehört die andere
    jemand anderem."""
    def name(a):
        return f"[{a[0]}]:{a[1]}" if ":" in a[0] else f"{a[0]}:{a[1]}"
    zeilen = set(fragen(von[1]).splitlines())
    return f"n{name(an)}->{name(von)}" in zeilen and f"n{name(von)}->{name(an)}" not in zeilen
