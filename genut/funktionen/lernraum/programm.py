"""Das Tunnel-Programm `cloudflared`: feste Version, nur mit passender Prüfsumme (specs/016-lernraum/research.md R7).

Geladen wird erst auf Klick nach bestätigtem Hinweis, nach `.werkzeuge/lernraum/` und nie in einen Temp-Ordner (dort
schlagen Virenscanner eher an). Unter macOS kommt ein Archiv; es bleibt als geprüfte Quelle liegen.
"""
from __future__ import annotations

import hashlib
import io
import os
import platform
import tarfile
import tempfile
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from ... import config
from ... import sprache
from ...sprache import tx

MAX_BYTES = 150 * 1024 * 1024
STUECK = 256 * 1024


class ProgrammFehler(Exception):
    """`art`: netz, pruefsumme, gesperrt, platte, system. Die Texte stehen in der Oberfläche."""

    def __init__(self, art: str, text: str = ""):
        super().__init__(text or art)
        self.art = art


class Abgebrochen(Exception):
    pass


@dataclass(frozen=True)
class Datei:
    name: str
    sha256: str
    url: str


def ordner() -> Path:
    return Path(os.environ.get("GENUT_LERNRAUM_ORDNER") or config.WURZEL / ".werkzeuge" / "lernraum")


def _transport() -> httpx.BaseTransport | None:
    return None   # Tests


def _datei() -> Datei:
    daten = tomllib.loads((Path(__file__).parent / "tunnel_programm.toml").read_text(encoding="utf-8"))
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine().lower())
    eintrag = daten["datei"].get(f"{platform.system().lower()}-{arch}")
    if eintrag is None:
        raise ProgrammFehler("system", f"{platform.system()} {platform.machine()}")
    return Datei(eintrag["name"], eintrag["sha256"], daten["quelle"] + eintrag["name"])


def _programm_pfad(d: Datei) -> Path:
    if d.name.endswith(".tgz"):
        return ordner() / "cloudflared"
    return ordner() / ("cloudflared.exe" if d.name.endswith(".exe") else "cloudflared")


def _summe(pfad: Path) -> str | None:
    try:
        with pfad.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return None


def _schreiben(ziel: Path, daten: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=ziel.parent, prefix=".neu-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
        os.chmod(tmp, 0o755)
        os.replace(tmp, ziel)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _auspacken(archiv: Path, ziel: Path) -> None:
    """Genau eine gewöhnliche Datei `cloudflared`; Pfade und Verweise aus dem Archiv werden nie benutzt."""
    try:
        with tarfile.open(fileobj=io.BytesIO(archiv.read_bytes()), mode="r:gz") as t:
            eintrag = t.getmember("cloudflared")
            if not eintrag.isreg() or eintrag.size > MAX_BYTES:
                raise ProgrammFehler("pruefsumme", tx("unerwartetes Archiv"))
            daten = t.extractfile(eintrag).read()
    except (KeyError, tarfile.TarError, EOFError) as e:
        raise ProgrammFehler("pruefsumme", tx("unerwartetes Archiv: {grund}", grund=sprache.roh(e))) from None
    if _summe(ziel) != hashlib.sha256(daten).hexdigest():
        _schreiben(ziel, daten)


def vorhanden() -> Path | None:
    """Pfad des Programms, wenn es da ist und seine Prüfsumme gerade eben stimmt; vor jedem Start aufrufen."""
    d = _datei()
    ziel = _programm_pfad(d)
    if not d.name.endswith(".tgz"):
        return ziel if _summe(ziel) == d.sha256 else None
    archiv = ordner() / d.name
    if _summe(archiv) != d.sha256:
        return None
    try:
        _auspacken(archiv, ziel)
    except (ProgrammFehler, OSError):
        return None
    return ziel


def laden(fortschritt: Callable[[float], None] = lambda _: None, abbruch: threading.Event | None = None) -> Path:
    """Lädt das Programm, wenn es fehlt. `ProgrammFehler` oder `Abgebrochen`; es bleibt nie eine halbe Datei liegen."""
    if pfad := vorhanden():
        return pfad
    d = _datei()
    tmp = None
    try:
        ordner().mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=ordner(), prefix=".neu-")
        tmp, summe, geladen = Path(name), hashlib.sha256(), 0
        with (os.fdopen(fd, "wb") as f, httpx.Client(follow_redirects=True, timeout=30, transport=_transport()) as c,
              c.stream("GET", d.url) as r):
            r.raise_for_status()
            gesamt = int(r.headers.get("content-length") or 0)
            for stueck in r.iter_bytes(STUECK):
                if abbruch is not None and abbruch.is_set():
                    raise Abgebrochen
                geladen += len(stueck)
                if geladen > MAX_BYTES:
                    raise ProgrammFehler("pruefsumme", tx("unerwartet groß"))
                summe.update(stueck)
                f.write(stueck)
                if gesamt:
                    fortschritt(min(1.0, geladen / gesamt))
        if summe.hexdigest() != d.sha256:
            raise ProgrammFehler("pruefsumme")
        os.chmod(tmp, 0o755)
        os.replace(tmp, ordner() / d.name if d.name.endswith(".tgz") else _programm_pfad(d))
    except httpx.HTTPError as e:
        raise ProgrammFehler("netz", type(e).__name__) from None
    except PermissionError as e:   # unter Windows hält oder löscht der Virenschutz die Datei
        raise ProgrammFehler("gesperrt", str(e)) from None
    except OSError as e:
        raise ProgrammFehler("platte", str(e)) from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    if d.name.endswith(".tgz"):
        _auspacken(ordner() / d.name, _programm_pfad(d))
    if pfad := vorhanden():
        return pfad
    raise ProgrammFehler("gesperrt", tx("Die Datei ist nach dem Laden verschwunden"))
