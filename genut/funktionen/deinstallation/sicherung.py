"""Projekte als Zip sichern (Feature 011, data-model „Sicherung“, research R7/R8).

Läuft als Teil des Servers (Vorgang „Sicherung“) **und** eigenständig, aufgerufen von deinstallieren.sh/.ps1:

    python sicherung.py --quelle <projektordner> --ziel <ordner>

stdout: `fortschritt <n> <m> <name>` je Projekt, `hinweis <text>` (z. B. übersprungene Verknüpfung), am Ende
`fertig <zip-pfad>`. Fehler: Text auf stderr, Exit 3 ziel_fehlt, 4 kein_platz, 5 keine_rechte, 6 pruefung,
7 abgebrochen, 1 unbekannt (2 = falsche Argumente).

Nur Standardbibliothek, lauffähig ab Python 3.8, **kein** `import genut`: Die Skripte nehmen das Python, das sie
finden (`.venv`, `python3`, `python`), auch wenn die genut-Umgebung kaputt ist.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path


class Satz(str):
    """Deutscher Satz mit Vorlage und Werten; `routen.py` macht daraus einen `genut.sprache.Text` (Übersetzung)."""


def tx(text, **werte):
    """Wie `genut.sprache.tx`, aber ohne genut (s. o.)."""
    fertig = text
    for name, wert in werte.items():
        fertig = fertig.replace("{" + name + "}", str(wert))
    satz = Satz(fertig)
    satz.vorlage, satz.werte = text, werte
    return satz

PRAEFIX = "genut-Projekte"
PAPIERKORB = ".geloescht"
RESERVE = 50 * 1024 * 1024  # frei > Summe der Größen + 50 MB

# Art -> (Titel, Tipp), Muster wie genut/fehlertexte.py (008)
FEHLER = {
    "ziel_fehlt": (tx("Der Ordner für das Zip fehlt."),
                   tx("Wähle einen Ordner, den es gibt, zum Beispiel deinen Schreibtisch.")),
    "kein_platz": (tx("Für das Zip ist nicht genug Platz."),
                   tx("Mach Platz frei oder wähle ein anderes Ziel, zum Beispiel einen USB-Stick.")),
    "keine_rechte": (tx("genUt darf in diesem Ordner nichts anlegen."),
                     tx("Wähle einen anderen Ordner, zum Beispiel deinen Schreibtisch.")),
    "pruefung": (tx("Das Zip ist nicht vollständig."),
                 tx("Es wurde gelöscht. Versuch es nochmal, am besten mit einem anderen Ziel.")),
    "abgebrochen": (tx("Die Sicherung wurde abgebrochen."),
                    tx("Es wurde nichts gelöscht. Du kannst sie jederzeit neu starten.")),
    "unbekannt": (tx("Die Sicherung ist fehlgeschlagen."),
                  tx("Es wurde nichts gelöscht. Die technischen Details sagen, woran es lag.")),
}
EXIT = {"ziel_fehlt": 3, "kein_platz": 4, "keine_rechte": 5, "pruefung": 6, "abgebrochen": 7, "unbekannt": 1}


class SicherungsFehler(Exception):
    def __init__(self, art: str, text: str):
        super().__init__(text)
        self.art = art if art in FEHLER else "unbekannt"
        self.text = text

    @property
    def exit_code(self) -> int:
        return EXIT[self.art]


# ---------------------------------------------------------------- Schreibtisch (research R7)


def _xdg_user_dir():
    try:
        r = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))   # ohne `import genut` (s. o.)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def _user_dirs(home: Path):
    basis = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    try:
        zeilen = (basis / "user-dirs.dirs").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    for z in zeilen:
        z = z.strip()
        if z.startswith("XDG_DESKTOP_DIR="):
            wert = z.split("=", 1)[1].strip().strip('"')
            return wert.replace("$HOME", str(home))
    return None


def _windows_desktop():
    try:
        import ctypes
        from ctypes import wintypes
        import uuid

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        u = uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")  # FOLDERID_Desktop
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        zeiger = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(zeiger)) != 0:
            return None
        try:
            return zeiger.value
        finally:
            ctypes.windll.ole32.CoTaskMemFree(zeiger)
    except Exception:
        return None


def schreibtisch() -> Path:
    """Schreibtisch des Benutzers (Zip-Ziel, Bericht); ohne Schreibtisch der Benutzerordner."""
    if os.name == "nt":
        profil = Path(os.environ.get("USERPROFILE") or Path.home())
        for k in (_windows_desktop(), profil / "Desktop"):
            if k and Path(k).is_dir():
                return Path(k)
        return profil
    home = Path.home()
    if sys.platform == "darwin":
        kandidaten = [home / "Desktop"]
    else:
        kandidaten = [_xdg_user_dir(), _user_dirs(home), home / "Desktop"]
    for k in kandidaten:
        if k and Path(k).is_dir() and Path(k) != home:
            return Path(k)
    return home


# ---------------------------------------------------------------- Zip (research R8)


def zip_name(ziel: Path, jetzt: datetime) -> Path:
    """`genut-Projekte-JJJJ-MM-TT.zip`; belegt → `…-HHMMSS.zip`; belegt → `…-HHMMSS (2).zip` …"""
    def frei(p: Path) -> bool:
        return not os.path.lexists(p) and not os.path.lexists(str(p) + ".teil")

    kandidat = ziel / f"{PRAEFIX}-{jetzt:%Y-%m-%d}.zip"
    if frei(kandidat):
        return kandidat
    stamm = f"{PRAEFIX}-{jetzt:%Y-%m-%d-%H%M%S}"
    kandidat = ziel / f"{stamm}.zip"
    n = 2
    while not frei(kandidat):
        kandidat = ziel / f"{stamm} ({n}).zip"
        n += 1
    return kandidat


def _sammeln(quelle: Path, hinweis):
    """Liste (Pfad, Zip-Name, Größe oder None für leere Ordner) und dieselben Einträge je oberstem Eintrag.

    Ohne `.geloescht/`; Symlinks werden nicht verfolgt (übersprungen und gemeldet)."""
    eintraege = []
    oben = {}
    for wurzel, ordner, dateien in os.walk(str(quelle)):
        rel_wurzel = os.path.relpath(wurzel, str(quelle))
        if rel_wurzel == ".":
            ordner[:] = [o for o in ordner if o != PAPIERKORB]
        for name in list(ordner):
            voll = os.path.join(wurzel, name)
            if os.path.islink(voll):
                ordner.remove(name)
                hinweis(tx("Verknüpfung übersprungen: {pfad}", pfad=os.path.relpath(voll, str(quelle))))
        ordner.sort()
        if rel_wurzel != "." and not ordner and not dateien:
            eintraege.append((Path(wurzel), PRAEFIX + "/" + Path(rel_wurzel).as_posix() + "/", None))
        for name in sorted(dateien):
            voll = os.path.join(wurzel, name)
            rel = os.path.relpath(voll, str(quelle))
            if os.path.islink(voll):
                hinweis(tx("Verknüpfung übersprungen: {pfad}", pfad=rel))
                continue
            if rel_wurzel == "." and name == PAPIERKORB:
                continue
            eintraege.append((Path(voll), PRAEFIX + "/" + Path(rel).as_posix(), os.path.getsize(voll)))
    for e in eintraege:
        oben.setdefault(e[1][len(PRAEFIX) + 1:].split("/", 1)[0], []).append(e)
    return eintraege, oben


def _pruefen(teil: Path, erwartet: dict) -> None:
    try:
        with zipfile.ZipFile(str(teil)) as z:
            kaputt = z.testzip()
            ist = {i.filename: i.file_size for i in z.infolist() if not i.is_dir()}
    except (zipfile.BadZipFile, OSError) as e:
        raise SicherungsFehler("pruefung", tx("Zip lässt sich nicht lesen: {grund}", grund=str(e)))
    if kaputt is not None:
        raise SicherungsFehler("pruefung", tx("Eintrag beschädigt: {kaputt}", kaputt=kaputt))
    if len(ist) != len(erwartet):
        raise SicherungsFehler("pruefung", tx("{ist} statt {soll} Dateien im Zip",
                                              ist=len(ist), soll=len(erwartet)))
    abweichend = [n for n, g in erwartet.items() if ist.get(n) != g]
    if abweichend:
        raise SicherungsFehler("pruefung", tx("Größe weicht ab: {abweichend}", abweichend=abweichend[0]))


def sichern(quelle, ziel, melden=None, abbruch=None, hinweis=None, schritt=None, jetzt=None) -> Path:
    """Sichert den Projektordner `quelle` als Zip in den Ordner `ziel` und gibt den Zip-Pfad zurück.

    melden(n, m, name): vor jedem Projekt (Unterordner mit projekt.json); abbruch(): True → abbrechen (je Datei
    geprüft); hinweis(text): z. B. übersprungene Verknüpfung; schritt(name): „zaehlen“, „packen“, „pruefen“.
    Schreibt nach `<name>.teil`, prüft und benennt erst dann um; bei Abbruch oder Fehler bleibt nichts liegen."""
    quelle, ziel = Path(quelle), Path(ziel)
    melden = melden or (lambda n, m, name: None)
    abbruch = abbruch or (lambda: False)
    hinweis = hinweis or (lambda text: None)
    schritt = schritt or (lambda name: None)

    schritt("zaehlen")
    if not ziel.is_dir():
        raise SicherungsFehler("ziel_fehlt", tx("Ordner {ziel} gibt es nicht.", ziel=ziel))
    if not quelle.is_dir():
        raise SicherungsFehler("unbekannt", tx("Projektordner {quelle} gibt es nicht.", quelle=quelle))
    if not os.access(str(ziel), os.W_OK):
        raise SicherungsFehler("keine_rechte", tx("Keine Schreibrechte in {ziel}.", ziel=ziel))
    try:
        eintraege, oben = _sammeln(quelle, hinweis)
    except OSError as e:
        raise SicherungsFehler("unbekannt", tx("Projektordner nicht lesbar: {grund}", grund=str(e)))
    summe = sum(g or 0 for _, _, g in eintraege)
    try:
        frei = shutil.disk_usage(str(ziel)).free
    except OSError as e:
        raise SicherungsFehler("ziel_fehlt", tx("Ziel nicht erreichbar: {grund}", grund=str(e)))
    if frei <= summe + RESERVE:
        raise SicherungsFehler("kein_platz", tx("Frei: {frei} MB, nötig: {noetig} MB.",
                                                frei=frei // 2**20, noetig=(summe + RESERVE) // 2**20))
    projekte = sorted(n for n in oben if (quelle / n / "projekt.json").is_file())
    erwartet = {name: g for _, name, g in eintraege if g is not None}

    endgueltig = zip_name(ziel, jetzt or datetime.now())
    teil = Path(str(endgueltig) + ".teil")
    try:
        schritt("packen")
        reihenfolge = [n for n in sorted(oben) if n not in projekte] + projekte
        with open(str(teil), "xb", opener=_nur_ich) as f, \
                zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, allowZip64=True, strict_timestamps=False) as z:
            for oberster in reihenfolge:
                if oberster in projekte:
                    melden(projekte.index(oberster) + 1, len(projekte), oberster)
                for pfad, name, _ in oben[oberster]:
                    if abbruch():
                        raise SicherungsFehler("abgebrochen", "Abgebrochen.")
                    z.write(str(pfad), name)
        schritt("pruefen")
        if abbruch():
            raise SicherungsFehler("abgebrochen", "Abgebrochen.")
        _pruefen(teil, erwartet)
        os.replace(str(teil), str(endgueltig))
    except SicherungsFehler:
        _weg(teil)
        raise
    except PermissionError as e:
        _weg(teil)
        raise SicherungsFehler("keine_rechte", tx("Keine Schreibrechte: {grund}", grund=str(e)))
    except OSError as e:
        _weg(teil)
        import errno
        if e.errno == errno.ENOSPC:
            raise SicherungsFehler("kein_platz", tx("Kein Platz mehr: {grund}", grund=str(e)))
        raise SicherungsFehler("unbekannt", str(e))
    except BaseException:
        _weg(teil)
        raise
    return endgueltig


def _nur_ich(pfad: str, flags: int) -> int:
    """Für `open`: Andere Konten am Computer lesen die Datei nicht (unter Windows gelten die Rechte des Ordners)."""
    return os.open(pfad, flags, 0o600)


def _weg(teil: Path) -> None:
    try:
        teil.unlink()
    except OSError:
        pass


# ---------------------------------------------------------------- eigenständig


def _zeile(text: str) -> str:
    return " ".join(str(text).split())


def _t(text: str) -> str:
    """Für die Skripte: der Satz in der Sprache aus GENUT_SPRACHE (en.json wie die App, fehlt sie, bleibt es deutsch)."""
    if os.environ.get("GENUT_SPRACHE") != "en":
        return str(text)
    try:
        texte = json.loads((Path(__file__).resolve().parents[2] / "daten/texte/en.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return str(text)
    satz = texte.get(getattr(text, "vorlage", str(text))) or str(text)
    return str(tx(satz, **getattr(text, "werte", {})))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sicherung.py", description="genut-Projekte als Zip sichern")
    ap.add_argument("--quelle", required=True, help="Projektordner")
    ap.add_argument("--ziel", required=True, help="Ordner für das Zip")
    a = ap.parse_args(argv)

    def beenden(*_):
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, beenden)
    except (ValueError, OSError, AttributeError):
        pass
    try:
        pfad = sichern(a.quelle, a.ziel,
                       melden=lambda n, m, name: print(f"fortschritt {n} {m} {_zeile(name)}", flush=True),
                       hinweis=lambda text: print(f"hinweis {_zeile(_t(text))}", flush=True))
    except SicherungsFehler as e:
        print(f"{_t(FEHLER[e.art][0])} {_t(e.text)}", file=sys.stderr)
        return e.exit_code
    except KeyboardInterrupt:
        print(_t(FEHLER["abgebrochen"][0]), file=sys.stderr)
        return EXIT["abgebrochen"]
    except Exception as e:  # noqa: BLE001  eigenständig: nie mit Traceback enden
        print(f"{_t(FEHLER['unbekannt'][0])} {e}", file=sys.stderr)
        return EXIT["unbekannt"]
    print(f"fertig {pfad}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
