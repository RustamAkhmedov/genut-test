"""Projekte auf der Platte: projekte/<slug>/ mit projekt.json, fotos/, transkript/, inhalt.json …"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .config import projekte_ordner
from .schema import Dokument, ProjektKopf, ProjektMeta

VERLAUF_MAX = 20
# Projektordner mit laufender Sicherung: dort wird der Verlauf erst nach dem Block gekürzt, sonst ginge beim
# Zurücksetzen der älteste Eintrag verloren (Sicherung merkt sich nur die Namen, nicht die Inhalte).
_GESICHERT: dict[Path, int] = {}
_GESICHERT_SPERRE = threading.Lock()


NAME_MAX = 120    # Zeichen im Projektnamen (wie NAME_MAX in ui/app.js)
SLUG_MAX = 60     # Ordnername: Windows erlaubt nur 260 Zeichen für den ganzen Pfad


def slug_aus(name: str) -> str:
    s = name.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:SLUG_MAX].strip("-")
    return s or "projekt"


def atomar_schreiben(pfad: Path, text: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=pfad.parent, prefix=f".{pfad.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, pfad)


def bytes_atomar(pfad: Path, daten: bytes) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=pfad.parent, prefix=f".{pfad.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
        os.replace(tmp, pfad)
    except OSError:     # Platte voll: keine halbe Datei liegen lassen
        Path(tmp).unlink(missing_ok=True)
        raise


def ordner_schuetzen() -> None:
    """Fotos, Protokolle und Lernseiten sind privat: Nur dieses Konto kommt in den Projektordner (unter Windows regelt das der
    Benutzerordner). Nimmt nur Rechte weg, und nur beim eigenen Ordner."""
    basis = projekte_ordner()
    try:
        st = basis.stat()
        if os.name != "nt" and st.st_uid == os.getuid() and st.st_mode & 0o077:
            basis.chmod(st.st_mode & 0o700)
    except OSError:
        pass   # gibt es noch nicht, oder das Dateisystem kennt keine Rechte


class Projekt:
    def __init__(self, ordner: Path):
        self.ordner = ordner
        self.slug = ordner.name

    # ---------------------------------------------------------------- Pfade
    @property
    def fotos(self) -> Path:
        return self.ordner / "fotos"

    @property
    def unterlagen(self) -> Path:
        """Gespeicherte PDFs (genut/unterlagen.py): oft geschützt, deshalb nie in Export, Lernseite oder Lernraum."""
        return self.ordner / "unterlagen"

    @property
    def transkripte(self) -> Path:
        return self.ordner / "transkript"

    @property
    def inhalt_pfad(self) -> Path:
        return self.ordner / "inhalt.json"

    @property
    def ausgabe(self) -> Path:
        return self.ordner / "out" / "index.html"

    @property
    def vorlagen_stand_pfad(self) -> Path:
        """Mit welchem Stand der Vorlagen `ausgabe` gebaut wurde (renderer.vorlagen_stand)."""
        return self.ordner / "out" / "vorlagen-stand.txt"

    @property
    def dateiname(self) -> str:
        """Name der heruntergeladenen Lernseite: folgt dem Projektnamen, auch nach dem Umbenennen."""
        return f"{slug_aus(self.meta().name)}.html"

    @property
    def logs(self) -> Path:
        return self.ordner / "logs"

    # ---------------------------------------------------------------- Anlegen / Laden
    @classmethod
    def anlegen(cls, name: str, **meta) -> "Projekt":
        basis = projekte_ordner()
        slug = slug_aus(name)
        kandidat, n = slug, 2
        while (basis / kandidat).exists():
            kandidat, n = f"{slug}-{n}", n + 1
        ordner = basis / kandidat
        for d in ("fotos/original", "transkript", "verlauf", "logs", "out"):
            (ordner / d).mkdir(parents=True, exist_ok=True)
        ordner_schuetzen()
        p = cls(ordner)
        p.meta_speichern(ProjektMeta(name=name, slug=kandidat, **meta))
        return p

    @classmethod
    def laden(cls, slug: str) -> "Projekt":
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            raise FileNotFoundError(slug)
        ordner = projekte_ordner() / slug
        if not (ordner / "projekt.json").exists():
            raise FileNotFoundError(slug)
        return cls(ordner)

    @classmethod
    def alle(cls) -> list["Projekt"]:
        basis = projekte_ordner()
        if not basis.exists():
            return []
        return [cls(d) for d in sorted(basis.iterdir()) if (d / "projekt.json").exists()]

    def meta(self) -> ProjektMeta:
        return ProjektMeta.model_validate_json((self.ordner / "projekt.json").read_text(encoding="utf-8"))

    def meta_speichern(self, m: ProjektMeta) -> None:
        atomar_schreiben(self.ordner / "projekt.json", m.model_dump_json(indent=2))

    def loeschen(self) -> None:
        papierkorb = projekte_ordner() / ".geloescht"
        papierkorb.mkdir(exist_ok=True)
        ziel = papierkorb / f"{self.slug}-{datetime.now():%Y%m%d-%H%M%S}"
        shutil.move(str(self.ordner), ziel)
        shutil.rmtree(Projekt(ziel).unterlagen, ignore_errors=True)   # die PDFs kommen nicht in den Papierkorb

    # ---------------------------------------------------------------- Inhalt
    def hat_inhalt(self) -> bool:
        return self.inhalt_pfad.exists()

    def inhalt(self) -> Dokument:
        if not self.inhalt_pfad.exists():
            m = self.meta()
            return Dokument(projekt=ProjektKopf(titel=m.name, fach=m.fach, sprache=m.einstellungen.sprache))
        return Dokument.model_validate_json(self.inhalt_pfad.read_text(encoding="utf-8"))

    def _in_den_verlauf(self) -> None:
        if self.inhalt_pfad.exists():
            verlauf = self.ordner / "verlauf"
            verlauf.mkdir(exist_ok=True)
            shutil.copy2(self.inhalt_pfad, verlauf / f"inhalt.{datetime.now():%Y%m%d-%H%M%S-%f}.json")
            if self._schluessel() not in _GESICHERT:
                self._verlauf_kuerzen()

    def inhalt_weglegen(self) -> None:
        """Für eine ganz neue Lernseite: Der bisherige Inhalt liegt danach nur noch im Verlauf."""
        self._in_den_verlauf()
        self.inhalt_pfad.unlink(missing_ok=True)

    def inhalt_speichern(self, doc: Dokument) -> None:
        self._in_den_verlauf()
        atomar_schreiben(self.inhalt_pfad, doc.model_dump_json(indent=2))

    def _schluessel(self) -> Path:
        return self.ordner.resolve()

    def _verlauf_kuerzen(self) -> None:
        alte = sorted((self.ordner / "verlauf").glob("inhalt.*.json"))
        for f in alte[:-VERLAUF_MAX]:
            f.unlink(missing_ok=True)

    # ---------------------------------------------------------------- Sicherung
    @contextmanager
    def sicherung(self):
        """Alles oder nichts: Bei einer Ausnahme im Block wird der Stand davor wiederhergestellt."""
        verlauf = self.ordner / "verlauf"
        dateien = [self.inhalt_pfad, self.ausgabe]
        alt = {d: (d.read_bytes() if d.exists() else None) for d in dateien}
        m0 = self.meta()
        status = {f.datei: f.status for f in m0.fotos}
        build = m0.letzter_build
        namen = {f.name for f in verlauf.iterdir()} if verlauf.exists() else set()
        schluessel = self._schluessel()
        with _GESICHERT_SPERRE:
            _GESICHERT[schluessel] = _GESICHERT.get(schluessel, 0) + 1
        try:
            yield
        except BaseException:
            for d, b in alt.items():
                if b is None:
                    d.unlink(missing_ok=True)
                else:
                    bytes_atomar(d, b)
            m = self.meta()
            for f in m.fotos:
                if f.datei in status:
                    f.status = status[f.datei]
            m.letzter_build = build
            self.meta_speichern(m)
            if verlauf.exists():
                for f in verlauf.iterdir():
                    if f.name not in namen:
                        f.unlink(missing_ok=True)
            raise
        finally:
            with _GESICHERT_SPERRE:
                if _GESICHERT.get(schluessel, 0) <= 1:
                    _GESICHERT.pop(schluessel, None)
                else:
                    _GESICHERT[schluessel] -= 1
        if verlauf.exists() and schluessel not in _GESICHERT:
            self._verlauf_kuerzen()

    # ---------------------------------------------------------------- Transkripte
    def transkript_pfad(self, datei: str) -> Path:
        return self.transkripte / (Path(datei).stem + ".md")

    def transkript(self, datei: str) -> str:
        p = self.transkript_pfad(datei)
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def transkript_speichern(self, datei: str, md: str) -> None:
        atomar_schreiben(self.transkript_pfad(datei), md)

    def log(self, schritt: str, daten: dict) -> None:
        self.logs.mkdir(exist_ok=True)
        (self.logs / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{schritt}.json").write_text(
            json.dumps(daten, ensure_ascii=False, indent=2), encoding="utf-8")
