"""Hinweise beim ersten Start und vor dem ersten Vorgang mit einer KI (Feature 010, research R7/R8/R8a).

Die Texte stehen hier an einer Stelle (Quelle: die verlinkten Bedingungen, Stand Dezember 2026, kein Rechtsrat). Ändert
sich ein Inhalt, wird `version` erhöht: dann muss er wieder bestätigt werden. Vor jedem Release gegen die Quellen prüfen
und `geprueft` setzen (TODO.md).

Was bestätigt ist, steht in `<projekte>/zustand.json`. Den Zwang setzt der Server (`pruefen`), nicht nur die Oberfläche.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass

from . import config, funktionen
from .modelle import api_profile, cli_profile, cli_vorlagen
from .projekt import atomar_schreiben
from .sprache import tx


@dataclass(frozen=True)
class Hinweis:
    kennung: str                       # "start" | "ki:<schluessel>" | Kennung eines Moduls („mikrofon“)
    version: int
    geprueft: str                      # "2026-12" → „Stand Dezember 2026“
    titel: str
    absaetze: tuple[tuple[str | None, str], ...]   # (Zwischentitel oder None, Text) – reiner Text
    link: tuple[str, str] | None = None            # (Text, https-Adresse)
    kurz: str | None = None            # ein Satz zu Alter, Kosten und Training (Setup, Installer; nur KI-Hinweise)
    alter: tuple[str, str | None] | None = None    # (Satz, Quelle) für die Website und die KI-Auswahl in der App
    kosten: str | None = None                      # ein bis drei Sätze, ebenda


class HinweisFehlt(Exception):
    """Ein Hinweis ist in der aktuellen Version noch nicht bestätigt."""

    def __init__(self, kennung: str):
        super().__init__(f"Hinweis {kennung} fehlt")
        self.kennung = kennung


_STAND = "2026-12"

START = Hinweis(
    "start", 1, _STAND, tx("Bevor du loslegst"),
    (
        (tx("Deine Daten"),
         tx("genUt läuft auf deinem Rechner. Deine Projekte, Fotos und Lernseiten bleiben in deinem Projektordner. Nur wenn "
            "du die KI etwas lesen oder schreiben lässt, gehen die dafür nötigen Fotos und Texte an den Anbieter der KI, "
            "die du gewählt hast. Manche KI-Anbieter verlangen ein Mindestalter. Prüfe ihre Bedingungen. "
            "Protokolle der KI-Aufrufe (für die Fehlersuche) bleiben 30 Tage im Projektordner und werden dann "
            "automatisch gelöscht. "
            "Entfernen: Einstellungen → Daten, Module und Info → genUt deinstallieren.")),
        (tx("Die KI kann Fehler machen"),
         tx("Die KI liest Handschrift manchmal falsch und kann sich Dinge ausdenken. Kontrolliere jedes Transkript, bevor "
            "du eine Lernseite bauen lässt, und rechne Wichtiges selbst nach. Das Zeichen „✓ geprüft“ gilt nur für "
            "Dinge, die genUt selbst nachrechnen kann.")),
        (tx("Fotos von Unterlagen und Teilen"),
         tx("Fotografiere nur deine eigenen Mitschriften. Lass Namen, Gesichter und private Daten weg. Skripten und "
            "Bücher sind oft urheberrechtlich geschützt: Gib fertige Lernseiten nur weiter, wenn du das darfst.")),
        (tx("Hobbyprojekt ohne Haftung"),
         tx("genUt ist ein kostenloses Hobbyprojekt ohne Gewähr. Es gibt keine Haftung für Fehler in Lernseiten oder für "
            "Kosten bei deinem KI-Anbieter. Du bist selbst dafür verantwortlich, was du hochlädst und was du lernst. "
            "Stand Dezember 2026, kein Rechtsrat.")),
    ),
)

_EINGABE_VORSICHT = tx("Schick keine Fotos mit Namen oder privaten Daten.")


def _ki(schluessel: str, titel: str, absaetze: tuple[str, ...], link: tuple[str, str] | None, kurz: str,
        version: int = 1, *, alter: tuple[str, str | None], kosten: str) -> Hinweis:
    return Hinweis(f"ki:{schluessel}", version, _STAND, titel, tuple((None, a) for a in absaetze), link, kurz, alter, kosten)


KI: dict[str, Hinweis] = {h.kennung: h for h in (
    _ki("claude_code", tx("Claude: was mit deinen Daten passiert"),
        (tx("Deine Fotos und Texte gehen für jeden Vorgang an Anthropic, die Firma hinter Claude."),
         tx("Laut Anthropic entscheidest du bei Free, Pro und Max in den Claude-Einstellungen, ob Anthropic deine Chats und "
            "Coding-Sitzungen zum Training verwenden darf. Erlaubst du es, werden sie bis zu 5 Jahre gespeichert, sonst "
            "30 Tage. Laut Anthropic musst du mindestens 18 sein."),
         _EINGABE_VORSICHT),
        (tx("Bedingungen von Anthropic"), "https://www.anthropic.com/legal/consumer-terms"),
        tx("Claude (Abo): Fotos und Texte gehen an Anthropic, Training lässt sich in den Claude-Einstellungen abschalten, "
           "Mindestalter laut Anthropic 18."),
        alter=(tx("Ab 18 Jahren."), "https://www.anthropic.com/legal/consumer-terms"),
        kosten=tx("Du brauchst ein Claude-Abo, Pro oder höher. Pro kostet laut Anthropic 20 Dollar im Monat plus Steuer.")),
    _ki("gemini", tx("Gemini: was mit deinen Daten passiert"),
        (tx("Deine Fotos und Texte gehen für jeden Vorgang an Google."),
         tx("Für Nutzer in der EU, der Schweiz und Großbritannien gelten laut Google auch im Gratis-Kontingent die "
            "Datenregeln des bezahlten Zugangs: keine Nutzung zur Produktverbesserung, kurze Speicherung zur "
            "Missbrauchserkennung. Außerhalb davon darf Google Eingaben im Gratis-Kontingent zur Verbesserung nutzen, und "
            "Menschen können sie lesen."),
         tx("Laut Google musst du für die Gemini-API mindestens 18 sein; sie ist für berufliche Nutzung gedacht. "
            "Schick keine sensiblen oder persönlichen Daten.")),
        (tx("Bedingungen von Google"), "https://aistudio.google.com/docs/terms"),
        tx("Gemini: Fotos und Texte gehen an Google; in der EU gelten auch im Gratis-Kontingent die Datenregeln des "
           "bezahlten Zugangs; Mindestalter laut Google 18."),
        alter=(tx("Ab 18 Jahren."), "https://aistudio.google.com/docs/terms"),
        kosten=tx("Gratis mit einem Tageslimit. Ist es erreicht, geht es am nächsten Tag weiter. Du brauchst nur ein Google-Konto.")),
    _ki("ollama", tx("Lokal (Ollama): was mit deinen Daten passiert"),
        (tx("Alles bleibt auf deinem Rechner. Nichts geht ins Internet, außer wenn du ein Modell herunterlädst."),
         tx("Kleine lokale Modelle machen mehr Fehler als die großen Dienste. Kontrolliere ihre Ergebnisse besonders genau.")),
        None,
        tx("Lokal: Alles bleibt auf deinem Rechner, es entstehen keine Kosten."),
        alter=(tx("Ab 18 Jahren, laut den Nutzungsbedingungen von Ollama."), "https://ollama.com/terms"),
        kosten=tx("Gratis. Du brauchst nur genug Speicher.")),
    _ki("api:openai", tx("OpenAI: was mit deinen Daten passiert"),
        (tx("Deine Fotos und Texte gehen an OpenAI."),
         tx("Laut OpenAI werden Daten, die über die API kommen, nicht zum Training genutzt (außer du stimmst zu) und bis zu "
            "30 Tage zur Missbrauchserkennung gespeichert."),
         _EINGABE_VORSICHT),
        (tx("Datenschutz bei OpenAI"), "https://developers.openai.com/api/docs/guides/your-data"),
        tx("OpenAI (API): kostet Guthaben, Daten werden laut OpenAI nicht zum Training genutzt."),
        alter=(tx("Kein festes Mindestalter genannt, Minderjährige brauchen die Zustimmung der Eltern."), "https://openai.com/policies/services-agreement/"),
        kosten=tx("Guthaben ab 5 Dollar. Ein ChatGPT-Abo zählt dafür nicht.")),
    _ki("api:xai", tx("xAI (Grok): was mit deinen Daten passiert"),
        (tx("Deine Fotos und Texte gehen an xAI."),
         tx("Laut xAI werden Anfragen 30 Tage zur Missbrauchserkennung gespeichert. Training findet laut xAI nicht ohne "
            "Hinweis oder Zustimmung statt."),
         _EINGABE_VORSICHT),
        (tx("Sicherheit bei xAI"), "https://docs.x.ai/docs/faq/security"),
        tx("xAI (API): kostet Guthaben, Anfragen werden laut xAI 30 Tage gespeichert."),
        alter=(tx("Ab 18 Jahren."), "https://x.ai/legal/terms-of-service-enterprise"),
        kosten=tx("Du zahlst Guthaben direkt bei xAI.")),
    _ki("api:openrouter", tx("OpenRouter: was mit deinen Daten passiert"),
        (tx("OpenRouter leitet deine Fotos und Texte an den eigentlichen Anbieter des Modells weiter. Dessen Regeln gelten, "
            "und manche Anbieter trainieren mit Eingaben."),
         tx("In den Datenschutzeinstellungen von OpenRouter lässt sich das einschränken."),
         _EINGABE_VORSICHT),
        (tx("Datenschutz bei OpenRouter"), "https://openrouter.ai/docs/guides/privacy/logging"),
        tx("OpenRouter: leitet an den Modell-Anbieter weiter, dessen Regeln gelten; kostet Guthaben."),
        alter=(tx("Ab 18 Jahren."), "https://openrouter.ai/terms"),
        kosten=tx("Guthaben ab 5 Dollar plus Gebühr. Modelle mit „:free“ sind gratis, mit wenigen Anfragen pro Tag.")),
    _ki("api:mistral", tx("Mistral: was du wissen solltest"),
        (tx("Laut den Bedingungen von Mistral sind die Mistral-API und Mistral Studio nur für Geschäftskunden gedacht. "
            "Privatpersonen nutzen Mistral Vibe (als Abo-Programm). Laut Mistral gilt dafür ein Mindestalter von 13, "
            "mit Erlaubnis der Eltern."),
         tx("Mistral darf Eingaben zum Training verwenden, bei Vibe standardmäßig. Du kannst "
            "in deinem Konto widersprechen."),
         tx("Schick keine Namen oder Personendaten auf Fotos. Lies vorher die Bedingungen von Mistral.")),
        (tx("Bedingungen von Mistral"), "https://legal.mistral.ai"),
        tx("Mistral: API nur für Geschäftskunden, Privatpersonen nutzen Vibe (ab 13, mit Erlaubnis der Eltern); Eingaben "
           "können zum Training verwendet werden."),
        alter=(tx("Die API ist nur für Geschäftskunden gedacht."), "https://legal.mistral.ai"),
        kosten=tx("Die API kostet Geld. Eine kostenlose gibt es nicht mehr.")),
    _ki("api:groq", tx("Groq: was mit deinen Daten passiert"),
        (tx("Deine Fotos und Texte gehen an Groq."),
         tx("Laut Groq werden Anfragen standardmäßig nicht gespeichert und nicht zum Training genutzt."),
         _EINGABE_VORSICHT),
        (tx("Daten bei Groq"), "https://console.groq.com/docs/your-data"),
        tx("Groq (API): Anfragen werden laut Groq standardmäßig nicht gespeichert und nicht zum Training genutzt."),
        alter=(tx("Ab 18 Jahren."), "https://console.groq.com/docs/legal/services-agreement"),
        kosten=tx("Es gibt einen kostenlosen Zugang mit Limits und einen bezahlten.")),
    _ki("api:deepseek", tx("DeepSeek: was mit deinen Daten passiert"),
        (tx("DeepSeek ist eine Firma mit Sitz in China. Laut ihrer Datenschutzerklärung werden Daten auf Servern in China "
            "gespeichert, so lange wie nötig."),
         tx("Sei besonders vorsichtig mit persönlichen Daten."),
         _EINGABE_VORSICHT),
        (tx("Datenschutzerklärung von DeepSeek"), "https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html"),
        tx("DeepSeek (API): Firma mit Sitz in China, Daten werden laut Datenschutzerklärung dort gespeichert."),
        alter=(tx("Keine feste Altersgrenze, Minderjährige sollen die Bedingungen mit den Eltern lesen."), "https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html"),
        kosten=tx("Du lädst Guthaben auf und zahlst davon.")),
    _ki("api:lmstudio", tx("LM Studio: was mit deinen Daten passiert"),
        (tx("Alles bleibt auf deinem Rechner. Nichts geht ins Internet, außer wenn du ein Modell herunterlädst."),
         tx("Kleine lokale Modelle machen mehr Fehler als die großen Dienste. Kontrolliere ihre Ergebnisse besonders genau.")),
        None,
        tx("LM Studio: Alles bleibt auf deinem Rechner, es entstehen keine Kosten."),
        alter=(tx("In den Bedingungen von LM Studio haben wir kein Mindestalter gefunden."), "https://lmstudio.ai/app-terms"),
        kosten=tx("Gratis. Du brauchst nur genug Speicher.")),
    _ki("api:eigen", tx("Eigener Anbieter: was mit deinen Daten passiert"),
        (tx("genUt kennt die Regeln dieses Anbieters nicht. Deine Fotos und Texte gehen an ihn."),
         tx("Lies seine Datenschutzerklärung, bevor du Fotos schickst.")),
        None,
        tx("Eigener Anbieter: genUt kennt seine Regeln nicht, lies seine Datenschutzerklärung."),
        alter=(tx("Steht in den Bedingungen deines Anbieters."), None),
        kosten=tx("Hängt von deinem Anbieter ab.")),
)}


# ---------------------------------------------------------------- Abo-Programme (Nachtrag CLI, T042)

def _cli_hinweis(v: cli_vorlagen.CliVorlage) -> Hinweis:
    """Hinweis zu einem Abo-Programm. Alter, Training, AGB-Einstufung und Sicherheitssatz kommen aus der Vorlage
    (`genut/modelle/cli_vorlagen.py`): dort stehen sie an einer Stelle und werden nicht abgeschrieben."""
    einstufung, agb_link, agb_text = v.agb
    absaetze = (
        tx("genUt ruft das Programm {name} mit deinem eigenen Abo-Konto auf. Deine Fotos und Texte gehen dabei an "
           "den Anbieter des Abos.", name=v.name),
        v.alter[0], v.training[0],
        tx("Bedingungen unklar: {text}", text=agb_text) if einstufung == "unklar" else tx("Bedingungen: {text}", text=agb_text),
        v.hinweise.get("sicherheit", ""),
        v.hinweise.get("personen", _EINGABE_VORSICHT),
    )
    kurz = tx("{name} (Abo-Programm, kein API-Schlüssel): {alter} {training}",
              name=v.name, alter=v.alter[0], training=tx("Deine Eingaben können zum Training verwendet werden."))
    return _ki(f"cli:{v.kennung}", tx("{name}: was mit deinen Daten passiert", name=v.name),
               tuple(a for a in absaetze if a), (tx("Bedingungen: {text}", text=v.name), agb_link), kurz,
               alter=v.alter, kosten=tx("Läuft über dein Abo und verbraucht dessen Kontingent, kein API-Guthaben."))


KI.update({h.kennung: h for h in (_cli_hinweis(v) for v in cli_vorlagen.VORLAGEN.values())})


# ---------------------------------------------------------------- KI → Hinweis

def ki_schluessel(ki: str) -> str | None:
    """Kennung des KI-Hinweises zu einer KI-Kennung (`claude_code`, `api:<profil>` …); None, wenn es keinen gibt.
    API-Profile gehören zum Hinweis ihres Anbieters (über die Vorlage); fehlt das Profil, gilt `api:eigen`."""
    if api_profile.kennung_von(ki):
        profil = api_profile.holen(ki)
        kennung = f"ki:api:{profil.vorlage}" if profil else "ki:api:eigen"
        return kennung if kennung in KI else "ki:api:eigen"
    if cli_profile.kennung_von(ki):   # Abo-Programm: Hinweis der Vorlage; fehlt das Profil, scheitert der Start ohnehin
        profil = cli_profile.holen(ki)
        kennung = f"ki:cli:{profil.vorlage}" if profil else None
        return kennung if kennung in KI else None
    kennung = f"ki:{ki}"
    return kennung if kennung in KI else None


# ---------------------------------------------------------------- Hinweise von Modulen (Feature 013, research R16)

_WEITERE: dict[str, tuple[Hinweis, str | None]] = {}   # Kennung → (Hinweis, Modulname)


def eintragen(hinweis: Hinweis, modul: str | None = None) -> None:
    """Ein Modul meldet seinen Hinweis an; er gilt nur, solange das Modul da und eingeschaltet ist.
    `ValueError`, wenn es die Kennung schon mit anderem Inhalt gibt. Derselbe Hinweis noch einmal ist erlaubt
    (`einhaengen` kann für mehrere Apps laufen)."""
    vorhanden = {START.kennung: START, **KI, **{k: h for k, (h, _) in _WEITERE.items()}}.get(hinweis.kennung)
    if vorhanden is not None and vorhanden != hinweis:
        raise ValueError(f"Hinweis {hinweis.kennung} gibt es schon")
    if vorhanden is None:
        _WEITERE[hinweis.kennung] = (hinweis, modul)


_DATENSCHUTZ: dict[str, str] = {}   # Modulname → Satz


def datenschutz_ergaenzen(text: str, modul: str) -> None:
    """Satz eines Moduls für „Deine Daten“ im Starthinweis (Feature 015); ohne das Modul fehlt er."""
    _DATENSCHUTZ[modul] = text


def _weitere() -> dict[str, Hinweis]:
    if not _WEITERE:
        return {}
    aktiv = funktionen.aktive(config.laden())
    return {k: h for k, (h, modul) in _WEITERE.items() if modul is None or modul in aktiv}


def alle() -> dict[str, Hinweis]:
    return {START.kennung: START, **KI, **_weitere()}


# ---------------------------------------------------------------- Zustand (<projekte>/zustand.json)

_sperre = threading.RLock()


def _pfad():
    return config.projekte_ordner() / "zustand.json"


def _lesen() -> dict:
    pfad = _pfad()
    leer = {"schema_version": 1, "hinweise": {}, "tour": False}
    if not pfad.exists():
        return leer
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        hinweise = daten["hinweise"]
        if not isinstance(daten, dict) or not isinstance(hinweise, dict):
            raise ValueError("Form")
        module = {k: v for k, v in daten.items() if k not in leer and isinstance(v, dict)}   # siehe `modul_zustand`
        return {**module, "schema_version": 1, "tour": daten.get("tour") is True,
                "hinweise": {k: v for k, v in hinweise.items() if isinstance(v, int) and not isinstance(v, bool)}}
    except (OSError, ValueError, KeyError, TypeError):
        try:  # kaputte Datei sichern, ohne etwas zu verlieren; weiter mit leerem Zustand
            pfad.replace(pfad.with_name(pfad.name + ".kaputt"))
        except OSError:
            pass
        return leer


def _schreiben(daten: dict) -> None:
    atomar_schreiben(_pfad(), json.dumps(daten, ensure_ascii=False, indent=2))


def modul_zustand(name: str) -> dict:
    """Was sich ein Modul in `zustand.json` gemerkt hat (Feature 015: `aktualisierung`)."""
    with _sperre:
        return dict(_lesen().get(name, {}))


def modul_zustand_setzen(name: str, **werte) -> dict:
    with _sperre:
        daten = _lesen()
        daten[name] = {**daten.get(name, {}), **werte}
        _schreiben(daten)
        return dict(daten[name])


def bestaetigt(kennung: str) -> bool:
    h = alle().get(kennung)
    if h is None:
        return False
    with _sperre:
        return _lesen()["hinweise"].get(kennung) == h.version


def start_bekannt() -> bool:
    """Wurde der Starthinweis je bestätigt, auch in einer älteren Version? Dann ist es keine frische Installation (017)."""
    with _sperre:
        return START.kennung in _lesen()["hinweise"]


def bestaetigen(kennung: str, version: int) -> None:
    """Hinweis bestätigen. `KeyError`: unbekannte Kennung; `ValueError`: der Text hat sich geändert (Version veraltet)."""
    h = alle().get(kennung)
    if h is None:
        raise KeyError(kennung)
    if version != h.version or isinstance(version, bool):
        raise ValueError(tx("Der Hinweis hat sich geändert. Lies ihn bitte noch einmal."))
    with _sperre:
        daten = _lesen()
        daten["hinweise"][kennung] = h.version
        _schreiben(daten)


def tour_erledigt() -> bool:
    with _sperre:
        return _lesen()["tour"]


def tour_gesehen() -> None:
    with _sperre:
        daten = _lesen()
        daten["tour"] = True
        _schreiben(daten)


def pruefen(ki: str | None) -> None:
    """Wirft `HinweisFehlt`, wenn vor einem Vorgang mit `ki` noch ein Hinweis zu bestätigen ist: zuerst der
    Starthinweis, dann der Hinweis der KI (falls es einen gibt)."""
    with _sperre:
        bestaetigt_stand = _lesen()["hinweise"]
    if bestaetigt_stand.get(START.kennung) != START.version:
        raise HinweisFehlt(START.kennung)
    kennung = ki_schluessel(ki) if ki else None
    if kennung and bestaetigt_stand.get(kennung) != KI[kennung].version:
        raise HinweisFehlt(kennung)


# ---------------------------------------------------------------- Antwort von GET /api/hinweise

def _als_dict(h: Hinweis, ist_bestaetigt: bool) -> dict:
    d = {"kennung": h.kennung, "version": h.version, "geprueft": h.geprueft, "titel": h.titel,
         "absaetze": [({"titel": t, "text": x} if t else {"text": x}) for t, x in h.absaetze],
         "bestaetigt": ist_bestaetigt}
    if h.link:
        d["link"] = {"text": h.link[0], "url": h.link[1]}
    return d


def stand() -> dict:
    with _sperre:
        zustand = _lesen()
    stand_ = zustand["hinweise"]

    def ok(h: Hinweis) -> bool:
        return stand_.get(h.kennung) == h.version

    start = _als_dict(START, ok(START))
    vorhanden = funktionen.vorhanden()
    for modul, text in _DATENSCHUTZ.items():
        if modul in vorhanden:
            start["absaetze"][0]["text"] = tx("{erster} {zweiter}", erster=start["absaetze"][0]["text"], zweiter=text)

    zuordnung = {n: k for n in ("claude_code", "gemini", "ollama") if (k := ki_schluessel(n))}
    for p in api_profile.alle():
        zuordnung[f"api:{p.kennung}"] = ki_schluessel(f"api:{p.kennung}")
    for p in cli_profile.alle():
        if (k := ki_schluessel(f"cli:{p.kennung}")):
            zuordnung[f"cli:{p.kennung}"] = k
    return {"start": start,
            "ki": {k: _als_dict(h, ok(h)) for k, h in KI.items()},
            "weitere": {k: _als_dict(h, ok(h)) for k, h in _weitere().items()},
            "zuordnung": zuordnung, "tour": zustand["tour"]}
