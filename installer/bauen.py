"""Die Installer bauen (Features 015 und 020). Der Workflow `installer.yml` ruft nur dieses Skript auf.

    python installer/bauen.py windows|macos|linux --version 0.5.0 --aus _out/installer [--komplett <paket.zip>] [--go <pfad>]

Ohne `--komplett` entsteht der kleine Installer, der genUt von GitHub holt. Mit einem Paket aus `installer/laufzeit.py` steckt alles
drin: Programm, Python, Node.js und Pakete.

Windows und Linux lassen sich auf jedem System bauen, macOS nur auf einem Mac (lipo, codesign, ditto).
Braucht Go ab 1.22 und für Windows Netz: `goversioninfo` (MIT) erzeugt Symbol und Dateiinfos, landet aber nicht im Programm.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

INSTALLER = Path(__file__).resolve().parent
WURZEL = INSTALLER.parent
PAKET = INSTALLER / "paket"
DATEIEN = {"windows": "genUt-Installer-windows-x64.exe", "macos": "genUt-Installer-macos.zip",
           "linux": "genUt-Installer-linux-x64.tar.gz"}
KOMPLETT = {"windows": "genUt-Installer-komplett-windows-x64.exe", "macos": "genUt-Installer-komplett-macos-apple-chip.zip",
            "linux": "genUt-Installer-komplett-linux-x64.tar.gz"}
EINGEBETTET = INSTALLER / "internal" / "mitgebracht" / "paket.zip"   # nur während des Bauens da
GOVERSIONINFO = "github.com/josephspurrier/goversioninfo/cmd/goversioninfo@v1.7.0"
_ZEIT = 1767225600   # feste Zeit im Archiv: gleicher Stand, gleiche Prüfsumme


def _lauf(befehl: list, **env: str) -> None:
    subprocess.run([str(b) for b in befehl], cwd=INSTALLER, env={**os.environ, **env}, check=True)


def go_bauen(go: str, ziel: Path, version: str, system: str, arch: str) -> Path:
    fenster = " -H=windowsgui" if system == "windows" else ""
    tags = ["-tags", "komplett"] if EINGEBETTET.exists() else []
    _lauf([go, "build", *tags, "-trimpath", "-buildvcs=false", "-ldflags", f"-s -w{fenster} -X main.version={version}", "-o", ziel, "."],
          GOOS=system, GOARCH=arch, CGO_ENABLED="0")
    return ziel


def windows(go: str, aus: Path, version: str, tmp: Path) -> None:
    teile = dict(zip(("Major", "Minor", "Patch", "Build"), [*map(int, version.split(".")), 0]))
    info = tmp / "versioninfo.json"
    info.write_text(json.dumps({
        "FixedFileInfo": {"FileVersion": teile, "ProductVersion": teile, "FileFlagsMask": "3f", "FileFlags": "00",
                          "FileOS": "040004", "FileType": "01", "FileSubType": "00"},
        "StringFileInfo": {"FileDescription": "genUt-Installer", "ProductName": "genUt", "FileVersion": version,
                           "ProductVersion": version, "OriginalFilename": aus.name, "LegalCopyright": "MIT-Lizenz"},
        "VarFileInfo": {"Translation": {"LangID": "0C07", "CharsetID": "04B0"}}}), encoding="utf-8")
    ressource = INSTALLER / "resource_windows_amd64.syso"   # diesen Namen nimmt Go nur für Windows x64
    try:
        # GOOS/GOARCH leer: Das Werkzeug läuft auf diesem Rechner, nicht auf dem Zielsystem
        _lauf([go, "run", GOVERSIONINFO, "-64", "-icon", WURZEL / "ui" / "symbol" / "genut.ico",
               "-manifest", PAKET / "genut-installer.manifest", "-o", ressource, info], GOOS="", GOARCH="", GOFLAGS="-mod=mod")
        go_bauen(go, aus, version, "windows", "amd64")
    finally:
        ressource.unlink(missing_ok=True)


def linux(go: str, aus: Path, version: str, tmp: Path) -> None:
    programm = go_bauen(go, tmp / "genut-installer", version, "linux", "amd64")
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, quelle in (("genut-installer", programm), ("genUt-Installer.desktop", PAKET / "genut-installer.desktop")):
            daten = quelle.read_bytes()
            eintrag = tarfile.TarInfo(f"genUt-Installer/{name}")
            eintrag.size, eintrag.mode, eintrag.mtime = len(daten), 0o755, _ZEIT
            tar.addfile(eintrag, io.BytesIO(daten))
    aus.write_bytes(gzip.compress(puffer.getvalue(), 9, mtime=_ZEIT))


def app_anlegen(app: Path, programm: Path, version: str) -> None:
    inhalt = app / "Contents"
    (inhalt / "MacOS").mkdir(parents=True)
    (inhalt / "Resources").mkdir()
    shutil.copy2(programm, inhalt / "MacOS" / "genut-installer")
    (inhalt / "MacOS" / "genut-installer").chmod(0o755)
    shutil.copy2(WURZEL / "ui" / "symbol" / "genut.icns", inhalt / "Resources" / "genut.icns")
    (inhalt / "Info.plist").write_text((PAKET / "Info.plist").read_text(encoding="utf-8").replace("@VERSION@", version), encoding="utf-8")


def macos(go: str, aus: Path, version: str, tmp: Path) -> None:
    archs = ("arm64",) if EINGEBETTET.exists() else ("amd64", "arm64")   # das Komplett-Paket gibt es nur für Apple-Chips
    beide = [go_bauen(go, tmp / arch, version, "darwin", arch) for arch in archs]
    _lauf(["lipo", "-create", "-output", tmp / "genut-installer", *beide])
    app = tmp / "genUt-Installer.app"
    app_anlegen(app, tmp / "genut-installer", version)
    # Ad hoc, ohne Zertifikat: Ohne gültige Signatur nennt macOS die App „beschädigt“ statt nur unbekannt
    _lauf(["codesign", "--force", "--sign", "-", app])
    _lauf(["codesign", "--verify", "--strict", app])
    _lauf(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, aus])


def paket_version(paket: Path) -> str:
    with zipfile.ZipFile(paket) as z:
        name = next(n for n in z.namelist() if n.count("/") == 1 and n.endswith("/pyproject.toml"))
        return tomllib.loads(z.read(name).decode("utf-8"))["project"]["version"]


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description="Installer bauen")
    a.add_argument("system", choices=DATEIEN)
    a.add_argument("--version", required=True)
    a.add_argument("--aus", type=Path, required=True)
    a.add_argument("--komplett", type=Path, metavar="PAKET", help="Zip aus installer/laufzeit.py, das in den Installer kommt")
    a.add_argument("--go", default="go")
    o = a.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", o.version):
        a.error("--version braucht die Form X.Y.Z")
    if o.system == "macos" and sys.platform != "darwin":
        a.error("macOS geht nur auf einem Mac")
    if o.komplett and (drin := paket_version(o.komplett)) != o.version:
        a.error(f"Im Paket steckt genUt {drin}, nicht {o.version}")
    ordner = o.aus.resolve()
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / (KOMPLETT if o.komplett else DATEIEN)[o.system]
    ziel.unlink(missing_ok=True)
    EINGEBETTET.unlink(missing_ok=True)   # von einem abgebrochenen Lauf
    try:
        if o.komplett:
            shutil.copyfile(o.komplett, EINGEBETTET)
        with tempfile.TemporaryDirectory() as tmp:
            {"windows": windows, "linux": linux, "macos": macos}[o.system](o.go, ziel, o.version, Path(tmp))
    finally:
        EINGEBETTET.unlink(missing_ok=True)
    print(f"{ziel} ({ziel.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
