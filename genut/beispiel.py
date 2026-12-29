"""Beispielprojekt „Integralrechnung“ (Feature 017, US4): eine fertige Lernseite ohne KI und ohne Netz.

`daten/beispiel/<de|en>/` hat Inhalt, Foto und Transkript; die Website zeigt dieselbe deutsche Fassung. Nach dem Anlegen
verhält es sich wie jedes andere Projekt, die Oberfläche nennt es „Beispiel“."""
from __future__ import annotations

import shutil
import threading

from . import einstellungen, sprache
from .config import PAKET, laden
from .pipeline import Pipeline
from .projekt import Projekt, atomar_schreiben
from .schema import Dokument, FotoEintrag
from .sprache import tx

ORDNER = PAKET / "daten" / "beispiel"
VERMERK = "beispiel.json"   # im Projektordner statt in `projekt.json`: Ältere Versionen lehnen dort unbekannte Felder ab
_sperre = threading.Lock()   # Doppelklick


def ist_beispiel(p: Projekt) -> bool:
    return (p.ordner / VERMERK).exists()


def anlegen() -> Projekt:
    """Legt das Beispiel in der Sprache der App an, prüft und baut es; gibt es schon eines, kommt dieses zurück.
    `RuntimeError`, wenn nichts angelegt wurde."""
    with _sperre:
        schon = next((p for p in Projekt.alle() if ist_beispiel(p)), None)
        if schon is not None:
            return schon
        code, p = sprache.von_projekt(sprache.aktuell()), None
        quelle = ORDNER / code
        try:
            doc = Dokument.model_validate_json((quelle / "inhalt.json").read_text(encoding="utf-8"))
            fotos = sorted((quelle / "fotos").glob("*.jpg"))
            p = Projekt.anlegen(doc.projekt.titel, fach=doc.projekt.fach, modell=laden()["modell"]["standard"],
                                einstellungen=einstellungen.standards().model_copy(update={"sprache": code}),
                                fotos=[FotoEintrag(datei=f.name, original=f.name, status="verarbeitet") for f in fotos])
            atomar_schreiben(p.ordner / VERMERK, "{}\n")
            for f in fotos:
                shutil.copyfile(f, p.fotos / f.name)
                p.transkript_speichern(f.name, (quelle / "transkript.md").read_text(encoding="utf-8"))
            p.inhalt_speichern(doc)
            Pipeline(p).pruefen_bauen()
        except Exception as e:
            if p is not None:
                shutil.rmtree(p.ordner, ignore_errors=True)
            raise RuntimeError(tx("Das Beispiel ließ sich nicht anlegen: {grund}", grund=sprache.roh(e))) from e
        return p
