"""Pipeline: Fotos → Transkript → Patch → Prüfen/Korrigieren → Rendern."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, ValidationError

from . import bilder as bildmod
from . import markierung, vorgang
from .config import PAKET
from .modelle import lauf
from .modelle.base import PLATZHALTER, Modell, ModellFehler, waehlen
from .patch import ersetzen, finden, patch_anwenden, patch_fehler
from .projekt import Projekt, atomar_schreiben
from .pruefer import elemente, pruefe
from .render.nachweis import belegt
from .render.renderer import rendern, vorlagen_stand
from .schema import (Aufgabe, Dokument, FotoEintrag, Karte, Korrektur, NeuAufgabe, NeuBlock, NeuFrage,
                     NeuKarte, Patch, ki_schema, nur_server_leeren)

from . import faecher
from .sprache import roh, tx, von_projekt

Log = Callable[..., None]


def prompt_laden(name: str, **werte) -> str:
    """Setzt alle Platzhalter in einem Durchgang ein: Was in eingesetztem Text wie ein Platzhalter aussieht, bleibt Text.
    `{{bild_hinweis}}` füllt erst der Adapter, in fremdem Text wird er deshalb gebrochen."""
    text = (PAKET / "prompts" / f"{name}.md").read_text(encoding="utf-8")

    def einsetzen(m: re.Match) -> str:
        if m[1] not in werte:
            return m[0]
        return str(werte[m[1]]).replace(PLATZHALTER, "{{ bild_hinweis }}")

    return re.sub(r"\{\{([a-z_]+)\}\}", einsetzen, text)


def als_daten(text: str, marke: str) -> str:
    """Fremder Text für den Bereich `<marke>…</marke>` eines Auftrags: Er kann den Bereich nicht selbst schließen."""
    return re.sub(rf"</\s*{marke}\s*>", f"&lt;/{marke}&gt;", text, flags=re.I)


def sprache_regel(code: str | None, fach: str) -> str:
    """Letzter Abschnitt jedes Auftrags: die Ausgabesprache. Auf Deutsch leer, so bleiben die deutschen Aufträge Zeichen für
    Zeichen gleich (017 R6). Die Anweisungen selbst sind immer deutsch."""
    if von_projekt(code) == "de":
        return ""
    regel = prompt_laden("sprache_en").strip()
    if faecher.fach(fach).profil == "sprachen":
        regel += "\n" + prompt_laden("sprache_en_sprachfach").strip()
    return "\n\n" + regel


NICHTS_UEBRIG = (tx("Bei allen kontrollierten Fotos ist „Nur Markiertes“ an, aber alle Markierungen sind abgewählt – "
                    "daraus würde nichts entstehen. Schalte „Nur Markiertes“ aus oder wähle die Abschnitte mit den "
                    "Markierungen in der Themenauswahl wieder an."))
ERGAENZEN_AUSNAHME = ("Ausnahme zu „Nur Markiertes“: Verlangt der Schüler oben ausdrücklich etwas, das in einem "
                      "Transkript mit `nur_markiert=\"ja\"` nur außerhalb der Markierungen steht, darfst du es von dort "
                      "übernehmen (`quelle: \"foto\"`).")


def fach_werte(fach: str) -> dict[str, str]:
    """Platzhalter, die jeder Prompt bekommt: Fachname, Fach-Hinweis, Profil-Regeln."""
    f = faecher.fach(fach)
    regeln = (PAKET / "prompts" / "profile" / f"{f.profil}.md").read_text(encoding="utf-8")
    return {"fach": f.name, "fach_hinweis": f.hinweis, "profil_regeln": regeln,
            "profil_transkript": faecher.PROFILE[f.profil].transkript}


def naechste_nr(p: Projekt, meta) -> int:
    vorhanden = [int(Path(f.datei).stem) for f in meta.fotos if Path(f.datei).stem.isdigit()]
    alle_nr = vorhanden + [int(x.stem.split("-")[0]) for x in p.fotos.glob("*.jpg") if x.stem.split("-")[0].isdigit()]
    alle_nr += [int(x.stem) for x in (p.fotos / "original").glob("*") if x.stem.isdigit()]
    return max(alle_nr, default=0)


def bild_speichern(im, ziel: Path) -> None:
    from PIL import Image

    from .einlesen import auf_weiss
    im = auf_weiss(im)
    im.thumbnail((bildmod.MAX_SEITE, bildmod.MAX_SEITE), Image.LANCZOS)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    im.save(ziel, "JPEG", quality=88)


def bild_name(nr: int, i: int) -> str:
    """Datei des i-ten Bildes aus dem Dokument `nr`."""
    return f"{nr:03d}-b{i:02d}.jpg"


def platzhalter_ersetzen(md: str, nr: int, bilder: list) -> str:
    for i, b in enumerate(bilder, 1):
        beschr = (b.alt or "Abbildung aus dem Dokument").replace('"', "'")
        md = md.replace(f"[[BILD {i}]]", f'[[SKIZZE art=bild foto={bild_name(nr, i)} bbox=0,0,1,1 beschreibung="{beschr}"]]')
    return md


def dokument_transkript(nr: int, eingelesen, fotos: Path) -> str:
    """Speichert die Bilder eines Dokuments als <nr>-bNN.jpg und ersetzt die Platzhalter durch SKIZZE-Zeilen."""
    for i, b in enumerate(eingelesen.bilder, 1):
        bild_speichern(b.bild, fotos / bild_name(nr, i))
    return platzhalter_ersetzen(eingelesen.md, nr, eingelesen.bilder)


def fotos_hinzufuegen(p: Projekt, dateien: list[tuple[str, bytes]], auswahl: list[str] | None = None) -> list[FotoEintrag]:
    """Fotos: Original speichern, vorbereiten (EXIF, 2000 px, JPEG). Dokumente: ohne KI einlesen; ihre Bilder
    werden Bilddateien, gescannte Seiten werden Fotos. Gibt alle neuen Einträge zurück. PDFs bleiben im Projekt gespeichert
    (Feature 021). `auswahl`: Hier landen die Kennungen langer PDFs, deren Seiten erst gewählt werden; ohne Liste zählt alles."""
    from . import unterlagen

    angelegt: list[str] = []
    try:
        return _hinzufuegen(p, dateien, auswahl, angelegt)
    except BaseException:
        for id_ in angelegt:
            unterlagen.entfernen(p, id_)
        raise


def _hinzufuegen(p: Projekt, dateien: list[tuple[str, bytes]], auswahl: list[str] | None, angelegt: list[str]) -> list[FotoEintrag]:
    from . import unterlagen
    from .einlesen import DOK_ENDUNGEN, EinleseFehler, einlesen

    meta = p.meta()
    nr = naechste_nr(p, meta)
    neu = []
    for name, daten in dateien:
        endung = Path(name).suffix.lower()
        if endung == ".pdf":
            try:
                u, frisch = unterlagen.anlegen(p, name, daten)
                if frisch:
                    angelegt.append(u.id)
                if auswahl is not None and u.seiten >= unterlagen.LANG_AB:
                    auswahl.append(u.id)
                    continue
                paare = unterlagen.eintraege_erzeugen(p, u, list(range(1, u.seiten + 1)), nr, kuerzen=True)
            except ValueError as ex:       # auch EinleseFehler
                raise ValueError(tx("{name}: {grund}", name=name, grund=roh(ex))) from ex
            unterlagen.merken(p, u, paare)
            nr += len(paare)
            meta.fotos += [f for f, _ in paare]
            neu += [f for f, _ in paare]
            continue
        if endung in DOK_ENDUNGEN:
            try:
                e = einlesen(name, daten)
            except EinleseFehler as ex:
                raise ValueError(tx("{name}: {grund}", name=name, grund=roh(ex))) from ex
            if e.md.strip():
                nr += 1
                (p.fotos / "original").mkdir(parents=True, exist_ok=True)
                (p.fotos / "original" / f"{nr:03d}{endung}").write_bytes(daten)
                eintrag = FotoEintrag(datei=f"{nr:03d}{endung}", original=name, status="transkribiert", art="dokument",
                                      hinweise=e.hinweise)
                p.transkript_speichern(eintrag.datei, dokument_transkript(nr, e, p.fotos))
                meta.fotos.append(eintrag)
                neu.append(eintrag)
            for k, seite in enumerate(e.scanseiten, 1):
                nr += 1
                bild_speichern(seite, p.fotos / f"{nr:03d}.jpg")
                eintrag = FotoEintrag(datei=f"{nr:03d}.jpg", original=f"{name} (Seite {k})",
                                      hinweise=e.hinweise if not e.md.strip() and k == 1 else [])
                meta.fotos.append(eintrag)
                neu.append(eintrag)
            continue
        if endung not in bildmod.ENDUNGEN:
            raise ValueError(tx("Dateityp {endung} wird nicht unterstützt ({name}). Möglich: Fotos (jpg, png, heic, "
                                "webp) und Dateien (pdf, docx, pptx, html, md, txt)", endung=endung or '?', name=name))
        nr += 1
        orig = p.fotos / "original" / f"{nr:03d}{endung}"
        orig.parent.mkdir(parents=True, exist_ok=True)
        orig.write_bytes(daten)
        ziel = p.fotos / f"{nr:03d}.jpg"
        try:
            bildmod.vorbereiten(orig, ziel)
        except Exception as e:
            orig.unlink(missing_ok=True)
            raise ValueError(tx("„{name}“ lässt sich nicht als Bild öffnen. Vielleicht ist die Datei beschädigt.", name=name)) from e
        eintrag = FotoEintrag(datei=ziel.name, original=name)
        meta.fotos.append(eintrag)
        neu.append(eintrag)
    p.meta_speichern(meta)
    return neu


def _code_zaun_weg(text: str) -> str:
    innen = text.strip()
    if not innen.endswith("\n```"):
        return text
    innen = innen[:-4]
    m = re.match(r"```(?:markdown|md)?\s*\n", innen)
    return innen[m.end():] if m else text


# Wie die KI die Position einer Skizze angibt. Gemini ist auf box_2d trainiert ([ymin, xmin, ymax, xmax], 0–1000),
# alle anderen bekommen das eigene Format. Gespeichert wird immer bbox=x,y,b,h (relativ 0–1).
SKIZZE_FORMAT = {
    "relativ": (
        '   `[[SKIZZE art=graph bbox=x,y,b,h beschreibung="…"]]`\n'
        "   - `bbox` = Position im Foto, relativ (0–1), Ursprung oben links: x, y = linke obere Ecke, b, h = Breite, "
        "Höhe. Großzügig umrahmen."),
    "box_2d": (
        '   `[[SKIZZE art=graph box_2d=ymin,xmin,ymax,xmax beschreibung="…"]]`\n'
        "   - `box_2d` = Rahmen um die Skizze als ganze Zahlen von 0 bis 1000 (auf die Bildgröße bezogen), in genau "
        "dieser Reihenfolge: ymin, xmin, ymax, xmax. Großzügig umrahmen."),
}

_ZAHL = r"\s*(-?\d+(?:\.\d+)?)"
_BOX_2D = re.compile(r"box_2d=\[?" + r"\s*,".join([_ZAHL] * 4) + r"(?:\s*\])?")


def box_2d_umrechnen(md: str) -> str:
    """`box_2d=ymin,xmin,ymax,xmax` (0–1000) in SKIZZE-Zeilen → `bbox=x,y,b,h` (relativ 0–1)."""
    def ersetzen(m: re.Match) -> str:
        y1, x1, y2, x2 = (min(max(float(v) / 1000, 0.0), 1.0) for v in m.groups())
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))
        return "bbox=" + ",".join(f"{v:.3f}".rstrip("0").rstrip(".") or "0" for v in (x1, y1, x2 - x1, y2 - y1))
    return "\n".join(_BOX_2D.sub(ersetzen, z) if "[[SKIZZE" in z else z for z in md.split("\n"))


def mengen_fehlen(doc: Dokument, themen_ids: set[str], e) -> dict[str, list[str]]:
    """Was je Thema im Vergleich zu den Einstellungen fehlt ({thema_id: ["2 Quizfragen", …]}, leer = alles da).
    Karteikarten: „auto“ heißt mindestens 3; Vokabel-Blöcke zählen mit (aus ihnen werden automatisch Karten)."""
    min_karten = 3 if e.karten == "auto" else int(e.karten)
    fehlt: dict[str, list[str]] = {}
    for t in doc.themen:
        if t.id not in themen_ids:
            continue
        z = []
        if not t.bloecke:
            z.append("Inhaltsblöcke (Erklärungen, Definitionen, Regeln … aus den Transkripten)")
        probe = sum(1 for a in doc.aufgaben if a.thema_id == t.id and a.art == "probe")
        if probe < e.probeaufgaben_pro_thema:
            z.append(f"{e.probeaufgaben_pro_thema - probe} Probeaufgabe(n)")
        karten = (sum(1 for k in doc.karten if k.thema_id == t.id) +
                  sum(1 for b in t.bloecke if b.typ == "vokabel"))
        if karten < min_karten:
            z.append(f"{min_karten - karten} Karteikarte(n)")
        fragen = sum(1 for q in doc.quiz if q.thema_id == t.id)
        if fragen < e.quiz_pro_thema:
            z.append(f"{e.quiz_pro_thema - fragen} Quizfrage(n)")
        if z:
            fehlt[t.id] = z
    return fehlt


def beispiel_text(profil: str) -> str:
    """Beispiel-Patch des Profils als Prompt-Abschnitt (nur für KIs mit `beispiele = True`)."""
    pfad = PAKET / "prompts" / "beispiele" / f"{profil}.json"
    if not pfad.exists():
        return ""
    js = json.dumps(json.loads(pfad.read_text(encoding="utf-8")), ensure_ascii=False, indent=1)
    return ("## Beispiel (nur fürs Format)\n\n"
            "So sieht ein kleiner, gültiger Patch für dieses Fach aus. Übernimm **keinen** Inhalt daraus: Themen, "
            "Texte und Dateinamen kommen nur aus den Transkripten oben. Deine Antwort ist meist deutlich umfangreicher "
            "als das Beispiel: so viele Themen, Blöcke und Aufgaben, wie die Transkripte hergeben, und Probeaufgaben, "
            "Karten und Quizfragen in der eingestellten Zahl.\n\n```json\n" + js + "\n```")


class Pipeline:
    def __init__(self, projekt: Projekt, log: Log | None = None, modell: Modell | None = None):
        self.p = projekt
        self._log = log or (lambda *a, **k: None)
        self._modell = modell
        self._nr: int | None = None  # Nummer des laufenden Schritts (für Details)

    # ---------------------------------------------------------------- Hilfen
    def log(self, text: str, **extra):
        self._log("log", text=text, **extra)

    def _plan(self, art: str, n: int = 0) -> None:
        """Meldet die Schritte des Vorgangs (`art` = Schlüssel in `vorgang.PLAENE`)."""
        self._nr = None
        self._log("plan", schritte=vorgang.PLAENE[art](n) if n or art != "transkribieren" else [])

    def _schritt(self, nr: int, zustand: str = "laeuft") -> None:
        if zustand == "laeuft":
            self._nr = nr
        self._log("schritt", nr=nr, zustand=zustand)

    def _detail(self, text: str, art: str = "info") -> None:
        self._log("detail", nr=self._nr, text=text, art=art)

    def _modell_info(self) -> dict:
        """Zusatz für Log-Dateien, z. B. welches Gemini-Modell wirklich geantwortet hat."""
        info = getattr(self.modell, "info", None)
        return {"modell_info": info()} if callable(info) else {}

    def _modell_kurz(self) -> str:
        m = self._modell_info().get("modell_info", {}).get("modell")
        return f" ({m})" if m else ""

    @property
    def modell(self) -> Modell:
        if self._modell is None:
            self._modell = waehlen(self.p.meta().modell)
        return self._modell

    def foto_status(self, datei: str, status: str) -> None:
        m = self.p.meta()
        for f in m.fotos:
            if f.datei == datei:
                f.status = status
        self.p.meta_speichern(m)

    def _ki_text(self, schritt: str, prompt: str, bilder: list[Path]) -> str:
        lauf.aktuell().pruefen()
        t = time.time()
        try:
            antwort = self.modell.text(prompt, bilder)
        finally:
            dauer = round(time.time() - t, 1)
        self.p.log(schritt, {"modell": self.modell.name, **self._modell_info(), "prompt": prompt,
                             "bilder": [b.name for b in bilder], "antwort": antwort, "dauer_s": dauer})
        self.log(f"{schritt}: Antwort nach {dauer} s{self._modell_kurz()}")
        return antwort

    def _ki_json(self, schritt: str, prompt: str, modell_cls: type[BaseModel], bilder: list[Path],
                 extra: Callable[[BaseModel], list[str]] | None = None):
        """Ruft das Modell auf, validiert per Pydantic; bei Fehlern genau ein Wiederholungsversuch."""
        schema = ki_schema(modell_cls, self.p.meta().fach)
        p = prompt
        for versuch in (1, 2):
            lauf.aktuell().pruefen()
            t = time.time()
            roh, fehler = None, ""
            try:
                roh = self.modell.json(p, schema, bilder)
                obj = nur_server_leeren(modell_cls.model_validate(roh))
                probleme = extra(obj) if extra else []
                if not probleme:
                    self.p.log(schritt, {"modell": self.modell.name, **self._modell_info(), "versuch": versuch,
                                         "prompt": p, "antwort": roh, "dauer_s": round(time.time() - t, 1)})
                    self.log(f"{schritt}: Antwort nach {round(time.time() - t, 1)} s{self._modell_kurz()}")
                    return obj
                fehler = "\n".join(probleme)
            except ValidationError as e:
                fehler = str(e)
            except ModellFehler as e:
                fehler = str(e)
                if "kein gültiges JSON" not in fehler:  # Verbindungs-/CLI-Fehler: nicht wiederholen
                    self.p.log(schritt, {"modell": self.modell.name, **self._modell_info(), "versuch": versuch,
                                         "prompt": p, "fehler": fehler})
                    raise
            self.p.log(schritt, {"modell": self.modell.name, **self._modell_info(), "versuch": versuch, "prompt": p,
                                 "antwort": roh, "fehler": fehler, "dauer_s": round(time.time() - t, 1)})
            self.log(f"{schritt}: Antwort ungültig ({fehler[:200]}) – neuer Versuch" if versuch == 1 else
                     f"{schritt}: Antwort wieder ungültig")
            if versuch == 1:
                self._detail(tx("Antwort unvollständig, neuer Versuch"), "warnung")
            p = (prompt + "\n\n## Deine letzte Antwort war ungültig\n\n" + fehler[:4000] +
                 "\n\nGib eine vollständige, korrigierte Antwort nach dem Schema.")
        raise ModellFehler(f"{schritt}: keine gültige Antwort nach 2 Versuchen: {fehler[:500]}")

    # ---------------------------------------------------------------- 2) Transkribieren
    def transkribieren(self, alle: bool = False, dateien: list[str] | None = None) -> list[str]:
        meta = self.p.meta()
        ziel = [f for f in meta.fotos if f.art == "foto" and ((dateien and f.datei in dateien) or
                (not dateien and (f.status == "hochgeladen" or (alle and f.status != "verarbeitet"))))]
        fertig = []
        self._plan("transkribieren", len(ziel))
        for i, f in enumerate(ziel):
            self._schritt(i)
            format_ = SKIZZE_FORMAT.get(getattr(self.modell, "bbox_format", "relativ"), SKIZZE_FORMAT["relativ"])
            prompt = prompt_laden("transkribieren", **fach_werte(meta.fach), skizze_format=format_)
            md = _code_zaun_weg(self._ki_text("transkribieren", prompt, [self.p.fotos / f.datei]))
            md = box_2d_umrechnen(md)
            self.p.transkript_speichern(f.datei, md)
            self.foto_status(f.datei, "transkribiert")
            fertig.append(f.datei)
            self._schritt(i, "fertig")
        return fertig

    # ---------------------------------------------------------------- 4–8) Generieren
    def _bestand(self, doc: Dokument) -> str:
        if not doc.themen:
            return "(noch leer – dies ist der erste Durchlauf)"
        z = []
        for t in doc.themen:
            z.append(f"- Thema `{t.id}`: {t.titel}")
            for b in t.bloecke:
                kurz = re.sub(r"\s+", " ", b.model_dump_json(include={"md", "tex", "begriff", "titel"}))[:70]
                z.append(f"  - Block `{b.id}` ({b.typ}): {kurz}")
            for a in doc.aufgaben:
                if a.thema_id == t.id:
                    z.append(f"  - Aufgabe ({a.art}): {a.titel}")
            n = sum(1 for k in doc.karten if k.thema_id == t.id)
            if n:
                z.append(f"  - {n} Karteikarten")
            n = sum(1 for q in doc.quiz if q.thema_id == t.id)
            if n:
                z.append(f"  - {n} Quizfragen")
        return "\n".join(z)

    def _zustand(self, f) -> str:
        """Wirksamer Zustand eines Eintrags beim Generieren: `ganz`, `nur_markiert` oder `nichts` (Feature 012)."""
        return markierung.zustand(f.art, f.nur_markiert, self.p.transkript(f.datei), f.ausgeschlossen)

    def _transkripte(self, eintraege) -> tuple[str, list[Path], bool]:
        """Transkripte ohne abgewählte Abschnitte; dazu die Fotos mit Graph-Skizzen (als Bild mitschicken) und ob
        mindestens ein Eintrag „nur Markiertes“ ist. Einträge im Zustand `nichts` fehlen, bei `ganz` fehlen die
        Markierungs-Kennzeichen (der Auftrag ist dann derselbe wie ohne Markierungen)."""
        from .einlesen import abschnitte_filtern
        teile, mit_graph, nur_markiert = [], [], False
        for f in eintraege:
            roh = self.p.transkript(f.datei)
            zustand = markierung.zustand(f.art, f.nur_markiert, roh, f.ausgeschlossen)
            if zustand == "nichts":
                continue
            md = abschnitte_filtern(roh, f.ausgeschlossen)
            if zustand == "ganz":
                md = markierung.ohne_kennzeichen(md)
            md = als_daten(md, "transkript")
            attribut = ' nur_markiert="ja"' if zustand == "nur_markiert" else ""   # nur der Server setzt es
            nur_markiert = nur_markiert or zustand == "nur_markiert"
            teile.append(f'<transkript datei="{f.datei}"{attribut}>\n{md}\n</transkript>')
            if f.art == "foto" and "art=graph" in md:
                mit_graph.append(self.p.fotos / f.datei)
        return "\n\n".join(teile), mit_graph, nur_markiert

    def generieren(self, neu: bool = False) -> dict:
        """`neu`: aus allen kontrollierten und schon verarbeiteten Texten eine ganz neue Seite. Die alte Fassung kommt in
        den Verlauf; bei Fehler oder Abbruch stellt `Projekt.sicherung` sie wieder her."""
        meta = self.p.meta()
        neue = [f for f in meta.fotos if f.status == "kontrolliert" or (neu and f.status == "verarbeitet")]
        if not neue:
            raise ValueError(tx("Keine kontrollierten Fotos oder Dateien zum Verarbeiten"))
        if all(self._zustand(f) == "nichts" for f in neue):   # nichts geändert, kein KI-Aufruf (FR-019)
            raise ValueError(NICHTS_UEBRIG)
        if neu:
            self.p.inhalt_weglegen()
        z = self._anreichern(neue, "", f"Anreichern ({len(neue)} Foto(s)/Datei(en))")
        for f in neue:
            self.foto_status(f.datei, "verarbeitet")
        return z

    def ergaenzen(self, hinweis: str) -> dict:
        """Fehlende Inhalte nachliefern: gleiche (verarbeitete) Transkripte, Wunsch des Schülers, nur Neues."""
        meta = self.p.meta()
        quellen = [f for f in meta.fotos if f.status in ("verarbeitet", "kontrolliert")]
        if not quellen:
            raise ValueError(tx("Es gibt noch keine verarbeiteten Fotos oder Dateien"))
        if not hinweis.strip():
            raise ValueError(tx("Bitte beschreiben, was fehlt"))
        zustaende = [self._zustand(f) for f in quellen]
        quellen = [f for f, z in zip(quellen, zustaende) if z != "nichts"]
        if not quellen:
            raise ValueError(NICHTS_UEBRIG)
        zusatz = ("## Auftrag: Ergänzen\n\nDie Seite existiert schon (siehe Bestand). Der Schüler vermisst Folgendes:\n\n"
                  f"> {hinweis.strip()}\n\nLiefere **nur** die fehlenden Inhalte aus den Transkripten: neue Themen oder "
                  "`neue_bloecke` in bestehende Themen, dazu passende Aufgaben, Karten und Quizfragen. Wiederhole nichts, "
                  "was im Bestand schon vorkommt. Gibt es dazu nichts in den Transkripten, ergänze es sinnvoll mit `quelle: \"ki\"`.")
        if "nur_markiert" in zustaende:   # der ausdrückliche Wunsch des Schülers geht vor (FR-017a)
            zusatz += "\n\n" + ERGAENZEN_AUSNAHME
        return self._anreichern(quellen, zusatz, "Ergänzen")

    def _anreichern_prompt(self, doc: Dokument, transkripte: str, zusatz: str, nur_markiert: bool = False) -> str:
        meta = self.p.meta()
        e = meta.einstellungen
        return prompt_laden(
            "anreichern", **fach_werte(meta.fach), transkripte=transkripte,
            markiert_regel=prompt_laden("nur_markiert").strip() if nur_markiert else "",
            bestand=als_daten(self._bestand(doc), "bestand"), probeaufgaben_pro_thema=e.probeaufgaben_pro_thema,
            quiz_pro_thema=e.quiz_pro_thema, zusatz=zusatz,
            beispiel=beispiel_text(faecher.profil_von(meta.fach)) if getattr(self.modell, "beispiele", False) else "",
            karten="auto" if e.karten == "auto" else f"{e.karten} je Thema", erklaerstil=e.erklaerstil,
            sprache_regel=sprache_regel(doc.projekt.sprache, meta.fach))

    def _anreichern(self, eintraege, zusatz: str, titel: str) -> dict:
        meta = self.p.meta()
        doc = self.p.inhalt()
        transkripte, mit_graph, nur_markiert = self._transkripte(eintraege)
        e = meta.einstellungen
        self._plan("generieren")
        self._schritt(0)
        patch = self._ki_json("anreichern", self._anreichern_prompt(doc, transkripte, zusatz, nur_markiert), Patch,
                              mit_graph, extra=lambda pt: patch_fehler(doc, pt))
        vorher = {t.id for t in doc.themen}
        neu_ids = patch_anwenden(doc, patch)
        self.log(f"{len(neu_ids)} neue Elemente eingefügt")
        self.p.inhalt_speichern(doc)
        neue_themen = {t.id for t in doc.themen} - vorher
        fehlt = mengen_fehlen(doc, neue_themen, e)
        if fehlt:
            neu_ids |= self._nachfordern(doc, fehlt, transkripte, mit_graph, nur_markiert)
            self.p.inhalt_speichern(doc)
        self._schritt(0, "fertig")
        self._schritt(1)
        zusammenfassung = self.pruefen_korrigieren(doc, neu_ids, e.max_korrekturrunden)
        self._schritt(1, "fertig")
        self._schritt(2)
        lauf.aktuell().pruefen()
        self.bauen(doc)
        self._schritt(2, "fertig")
        zusammenfassung["neu"] = len(neu_ids)
        zusammenfassung["nachgefordert"] = bool(fehlt)
        zusammenfassung["fehlt"] = mengen_fehlen(doc, neue_themen, e)
        return zusammenfassung

    def _nachfordern(self, doc: Dokument, fehlt: dict[str, list[str]], transkripte: str,
                     mit_graph: list[Path], nur_markiert: bool = False) -> set[str]:
        """Genau eine gezielte Nachforderung für Themen, denen Inhalte fehlen. Scheitert sie, bleibt die Seite,
        wie sie ist (die erste Antwort ist schon gespeichert). Gibt die IDs der neuen Elemente zurück."""
        themen = {t.id: t for t in doc.themen}
        text = "; ".join(f"{themen[tid].titel}: {', '.join(z)}" for tid, z in fehlt.items())
        self.log(f"Es fehlen noch Inhalte, fordere einmal nach ({text[:300]})")
        self._detail(tx("Fehlende Inhalte nachfordern"))
        zeilen = []
        for tid, z in fehlt.items():
            zeilen.append(f"- Thema `{tid}` ({themen[tid].titel}): es fehlen {', '.join(z)}")
            vorhanden = [q.frage_md for q in doc.quiz if q.thema_id == tid] + \
                        [k.vorne_md for k in doc.karten if k.thema_id == tid]
            if vorhanden:
                zeilen.append("  - schon vorhanden (nicht wiederholen): " +
                              " | ".join(re.sub(r"\s+", " ", v)[:80] for v in vorhanden))
        zusatz = ("## Auftrag: Fehlende Inhalte nachliefern\n\nDie Seite wurde gerade aus den Transkripten erzeugt "
                  "(siehe Bestand). Im Vergleich zu den Einstellungen fehlt noch Folgendes:\n\n" + "\n".join(zeilen) +
                  "\n\nLiefere **genau diese** fehlenden Elemente zu den genannten Themen: Probeaufgaben "
                  "(`neue_aufgaben` mit `art: \"probe\"`), `neue_karten` und `neue_fragen` jeweils mit `thema_ref` = "
                  "die Themen-`id` von oben, fehlende Inhaltsblöcke über `neue_bloecke` mit `thema_id`. Lege **keine** "
                  "neuen Themen an und wiederhole nichts, was schon vorhanden ist.")
        try:
            patch = self._ki_json("nachfordern", self._anreichern_prompt(doc, transkripte, zusatz, nur_markiert),
                                  Patch, mit_graph, extra=lambda pt: patch_fehler(doc, pt))
        except ModellFehler as ex:
            self.log(f"Nachfordern fehlgeschlagen, die Seite bleibt ohne die fehlenden Inhalte: {ex}")
            self._detail(tx("Nachfordern fehlgeschlagen, die Seite bleibt ohne diese Inhalte"), "warnung")
            return set()
        if patch.neue_themen:   # nicht verlangt: neue Themen samt ihren Elementen verwerfen
            refs = {t.ref for t in patch.neue_themen}
            self.log(f"Nachfordern: {len(refs)} ungefragte neue Themen verworfen")
            patch.neue_themen = []
            patch.neue_aufgaben = [a for a in patch.neue_aufgaben if a.thema_ref not in refs]
            patch.neue_karten = [k for k in patch.neue_karten if k.thema_ref not in refs]
            patch.neue_fragen = [q for q in patch.neue_fragen if q.thema_ref not in refs]
        patch.projekt = None
        ids = patch_anwenden(doc, patch)
        self.log(f"Nachfordern: {len(ids)} Elemente ergänzt")
        rest = mengen_fehlen(doc, set(fehlt), self.p.meta().einstellungen)
        if rest:
            self.log("Es fehlt weiterhin: " + "; ".join(f"{themen[t].titel}: {', '.join(z)}" for t, z in rest.items()))
        return ids

    def pruefen_korrigieren(self, doc: Dokument, ids: set[str], max_runden: int) -> dict:
        fotos = self.p.fotos
        ergebnis = pruefe(doc, ids, fotos)
        self._pruef_log(ergebnis)
        runde = 0
        while runde < max_runden:
            fehlerhaft = {i for i, pr in ergebnis.items() if pr.status == "fehler"}
            if not fehlerhaft:
                break
            runde += 1
            lauf.aktuell().pruefen()
            self.log(f"Korrekturrunde {runde}: {len(fehlerhaft)} Element(e)")
            self._detail(tx("Korrekturrunde {runde}: {anzahl} Elemente", runde=runde, anzahl=len(fehlerhaft)))
            try:
                k = self._korrektur(doc, fehlerhaft)
            except ModellFehler as e:
                self.log(f"Korrektur fehlgeschlagen: {e}")
                self._detail(tx("Korrektur fehlgeschlagen"), "warnung")
                break
            ersetzt = set()
            for liste, feld in ((k.bloecke, "block"), (k.aufgaben, "aufgabe"), (k.karten, "karte"), (k.fragen, "frage")):
                for ers in liste:
                    if ers.id in fehlerhaft:
                        try:
                            ersetzen(doc, ers.id, getattr(ers, feld))
                            ersetzt.add(ers.id)
                        except (KeyError, ValueError) as ex:
                            self.log(f"Ersetzung {ers.id} verworfen: {ex}")
            self.p.inhalt_speichern(doc)
            if not ersetzt:
                self.log("Die KI hat keine verwertbaren Korrekturen geliefert")
                break
            neu = pruefe(doc, ersetzt, fotos, runde=runde)
            self._pruef_log(neu)
            ergebnis.update(neu)
        self.p.inhalt_speichern(doc)
        zaehl: dict[str, int] = {}
        for pr in ergebnis.values():
            zaehl[pr.status] = zaehl.get(pr.status, 0) + 1
        return {"status": zaehl, "belegt": belegt(doc, ergebnis), "runden": runde}

    def _pruef_log(self, ergebnis):
        for i, pr in sorted(ergebnis.items()):
            self._log("pruefung", id=i, status=pr.status, meldungen=pr.meldungen,
                      text=f"{i}: {pr.status}" + (f" – {pr.meldungen[0][:160]}" if pr.meldungen else ""))

    def _korrektur(self, doc: Dokument, ids: set[str]) -> Korrektur:
        teile = []
        themen = {t.id: t for t in doc.themen}
        for i in sorted(ids):
            art, el, _, thema = finden(doc, i)
            th = thema or themen.get(getattr(el, "thema_id", ""))
            js = el.model_dump_json(indent=1, exclude={"pruefung", "gesperrt", "id", "thema_id"})
            teile.append(f"### {art} `{i}`" + (f" (Thema: {th.titel})" if th else "") +
                         "\n\nMeldungen:\n" + "\n".join(f"- {m}" for m in el.pruefung.meldungen) +
                         f"\n\nAktuell:\n```json\n{js}\n```")
        meta = self.p.meta()
        prompt = prompt_laden("korrigieren", **fach_werte(meta.fach), fehler=als_daten("\n\n".join(teile), "material"),
                              sprache_regel=sprache_regel(doc.projekt.sprache, meta.fach))
        return self._ki_json("korrigieren", prompt, Korrektur, [])

    # ---------------------------------------------------------------- Einzelnes Element neu
    def element_neu(self, id_: str, hinweis: str) -> dict:
        doc = self.p.inhalt()
        art, el, _, thema = finden(doc, id_)
        if art == "thema":
            raise ValueError(tx("Themen können nicht neu generiert werden"))
        th = thema or {t.id: t for t in doc.themen}.get(getattr(el, "thema_id", ""))
        kontext = f"Thema: {th.titel} – {th.kurz}" if th else "(kein Thema)"
        if th and art == "block":
            kontext += "\nAndere Blöcke dieses Themas: " + ", ".join(b.typ for b in th.bloecke if b.id != id_)
        meta = self.p.meta()
        js = el.model_dump_json(indent=1, exclude={"pruefung", "gesperrt", "id", "thema_id"})
        self._plan("element_neu")
        self._schritt(0)
        prompt = prompt_laden("block_neu", **fach_werte(meta.fach), element=als_daten(js, "material"),
                              kontext=als_daten(kontext, "material"), hinweis=hinweis or "(kein besonderer Wunsch – einfach besser machen)",
                              sprache_regel=sprache_regel(doc.projekt.sprache, meta.fach))
        cls, feld = {"block": (NeuBlock, "block"), "aufgabe": (NeuAufgabe, "aufgabe"), "karte": (NeuKarte, "karte"),
                     "frage": (NeuFrage, "frage")}[art]
        extra = (lambda o: [] if o.block.typ == el.typ else [f"typ muss {el.typ} bleiben"]) if art == "block" else None
        antwort = self._ki_json("block_neu", prompt, cls, [], extra=extra)
        ersetzen(doc, id_, getattr(antwort, feld))
        self.p.inhalt_speichern(doc)
        self._schritt(0, "fertig")
        self._schritt(1)
        z = self.pruefen_korrigieren(doc, {id_}, meta.einstellungen.max_korrekturrunden)
        self._schritt(1, "fertig")
        self._schritt(2)
        lauf.aktuell().pruefen()
        self.bauen(doc)
        self._schritt(2, "fertig")
        return z

    # ---------------------------------------------------------------- Prüfen + Bauen ohne KI
    def pruefen_bauen(self, ids: set[str] | None = None) -> dict:
        doc = self.p.inhalt()
        ziel = ids if ids is not None else set(elemente(doc))
        self._plan("pruefen_bauen")
        self._schritt(0)
        ergebnis = pruefe(doc, ziel, self.p.fotos)
        self._pruef_log(ergebnis)
        self.p.inhalt_speichern(doc)
        self._schritt(0, "fertig")
        self._schritt(1)
        lauf.aktuell().pruefen()
        self.bauen(doc)
        self._schritt(1, "fertig")
        zaehl: dict[str, int] = {}
        for pr in ergebnis.values():
            zaehl[pr.status] = zaehl.get(pr.status, 0) + 1
        return {"status": zaehl, "belegt": belegt(doc, ergebnis)}

    def bauen(self, doc: Dokument | None = None) -> dict:
        doc = doc or self.p.inhalt()
        m = self.p.meta()
        with _AUFFRISCHEN:
            info = rendern(doc, self.p.fotos, self.p.slug, self.p.ausgabe, self.p.ordner / "diagramme",
                           m.einstellungen.farbschema)
            atomar_schreiben(self.p.vorlagen_stand_pfad, vorlagen_stand())
        m.letzter_build = datetime.now().isoformat(timespec="seconds")
        self.p.meta_speichern(m)
        self.log(f"Seite gebaut: {info['log']}")
        if info["warnung"]:
            self.log("Warnung: Die Seite ist größer als 3 MB")
        return info


_AUFFRISCHEN = threading.Lock()


def seite_auffrischen(p: Projekt) -> None:
    """Eine Seite, die mit einer älteren genUt-Version oder vor dem Umbenennen gebaut wurde, ohne KI neu rendern.
    Scheitert das, bleibt die alte Seite. `letzter_build` ändert sich nicht, sonst spränge die Sortierung."""
    with _AUFFRISCHEN:
        try:
            if p.vorlagen_stand_pfad.read_text(encoding="utf-8") == vorlagen_stand():
                return
        except OSError:
            pass
        if not p.ausgabe.exists() or not p.hat_inhalt():
            return
        alt = p.ausgabe.read_bytes()
        try:
            rendern(p.inhalt(), p.fotos, p.slug, p.ausgabe, p.ordner / "diagramme", p.meta().einstellungen.farbschema)
            atomar_schreiben(p.vorlagen_stand_pfad, vorlagen_stand())
        except Exception as e:  # noqa: BLE001  lieber die alte Seite als keine
            logging.getLogger("genut").warning("Seite von %s ließ sich nicht auffrischen: %s", p.slug, e)
            p.ausgabe.write_bytes(alt)


__all__ = ["Pipeline", "seite_auffrischen", "fotos_hinzufuegen", "prompt_laden", "json", "Aufgabe", "Karte"]
