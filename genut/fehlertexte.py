"""Verständliche Fehlertexte: übersetzt Ausnahmen in Titel und Tipp in Klartext."""
from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from .modelle import api_profile, cli_profile
from .modelle.anbieter_vorlagen import vorlage as _vorlage
from .modelle.base import ModellFehler

ANZEIGENAMEN = {"claude_code": "Claude", "gemini": "Gemini", "ollama": "Lokal (Ollama)"}

# Art -> (Titel, Tipp); {ki} wird durch den KI-Anzeigenamen ersetzt.
TEXTE: dict[str, tuple[str, str]] = {
    "tageslimit": ("Das Tageslimit von {ki} ist erreicht.",
                   "Morgen geht es wieder, oder du wechselst oben auf eine andere KI."),
    "zu_viele_anfragen": ("{ki} bekommt gerade zu viele Anfragen.",
                          "Warte kurz und versuch es in ein, zwei Minuten nochmal."),
    "keine_verbindung": ("Es gibt keine Verbindung zu {ki}.",
                         "Prüfe deine Internetverbindung und versuch es danach nochmal."),
    "nicht_angemeldet": ("{ki} ist nicht angemeldet.",
                         "Öffne ein Terminal, gib `claude` ein und melde dich an. Danach nochmal versuchen."),
    "schluessel_fehlt": ("Für {ki} fehlt der Schlüssel.",
                         "Trag deinen Schlüssel in den Einstellungen ein und versuch es nochmal."),
    "schluessel_ungueltig": ("{ki} nimmt den Schlüssel nicht an.",
                             "Prüfe in den Einstellungen, ob der Schlüssel vollständig und richtig kopiert ist."),
    "guthaben": ("Das Guthaben bei {ki} ist aufgebraucht.",
                 "Lade dein Guthaben auf oder wechsle oben auf eine andere KI."),
    "ueberlastet": ("{ki} ist gerade überlastet.",
                    "Das liegt nicht an dir. Warte ein paar Minuten und versuch es nochmal."),
    "modell_fehlt": ("{ki} kennt das eingestellte Modell nicht.",
                     "Wähle in den Einstellungen ein anderes Modell aus."),
    "programm_fehlt": ("Das Programm für {ki} wurde nicht gefunden.",
                       "Installiere es zuerst oder wechsle oben auf eine andere KI."),
    "zeit": ("{ki} hat zu lange gebraucht.",
             "Versuch es nochmal, am besten mit weniger Fotos oder Themen auf einmal."),
    "abgeschnitten": ("Die Antwort von {ki} war zu lang und wurde abgeschnitten.",
                      "Erzeuge weniger Themen auf einmal und versuch es nochmal."),
    "antwort_ungueltig": ("{ki} hat keine brauchbare Antwort geliefert.",
                          "Versuch es einfach nochmal. Hilft das nicht, probier eine andere KI."),
    "lokal_aus": ("Die lokale KI ist nicht erreichbar.",
                  "Starte Ollama und versuch es danach nochmal."),
    "profil_fehlt": ("Das API-Profil dieses Projekts gibt es nicht mehr.",
                     "Wähle oben in der KI-Auswahl eine andere KI."),
    "eingabe": ("", ""),
    "neustart": ("Das Programm wurde zwischendurch beendet.",
                 "Starte den Vorgang einfach nochmal. Bereits Gespeichertes bleibt erhalten."),
    "unbekannt": ("Etwas ist schiefgegangen.", "Die technischen Details verraten mehr."),
}

# Rückfall ohne `art`: (Muster in Kleinbuchstaben, Art), von oben nach unten geprüft.
MUSTER: list[tuple[str, str]] = [
    ("keine gültige antwort nach 2 versuchen", "antwort_ungueltig"),
    ("not logged in", "nicht_angemeldet"),
    ("please run /login", "nicht_angemeldet"),
    ("invalid api key", "nicht_angemeldet"),
    ("failed to authenticate", "nicht_angemeldet"),
    ("credit balance is too low", "guthaben"),
    ("overloaded_error", "ueberlastet"),
    ("überlastet", "ueberlastet"),
    ("usage limit", "tageslimit"),
    ("hit your limit", "tageslimit"),
    ("limit reached", "tageslimit"),
    ("tageslimit", "tageslimit"),
    ("rate_limit_error", "zu_viele_anfragen"),
    ("abgeschnitten", "abgeschnitten"),
    ("cli nicht gefunden", "programm_fehlt"),
    ("nicht erreichbar", "keine_verbindung"),
    ("nicht geantwortet", "zeit"),
]


@dataclass
class VerstaendlicherFehler:
    art: str
    titel: str
    tipp: str
    original: str


class VorgangFehler(Exception):
    """Fehler eines Vorgangs ohne KI (z. B. die Sicherung vor dem Deinstallieren, 011): Art, Titel und Tipp stehen
    schon fest und werden unverändert angezeigt."""

    def __init__(self, art: str, titel: str, tipp: str, original: str = ""):
        super().__init__(original or titel)
        self.art, self.titel, self.tipp, self.original = art, titel, tipp, original or titel


def ki_name(ki: str) -> str:
    """Anzeigename: bei `api:<kennung>`/`cli:<kennung>` der Name des Profils, bei `openai_kompatibel` „Schul-KI“."""
    if cli_profile.kennung_von(ki):
        return cli_profile.anzeige(ki)
    if api_profile.kennung_von(ki) or ki == "openai_kompatibel":
        return api_profile.anzeige(ki)
    return ANZEIGENAMEN.get(ki, ki)


def _anbieter_name(name: str) -> str:
    """Nur für lokale Vorlagen: „LM Studio (lokal)“ → „LM Studio“."""
    return name.split(" (")[0]


def _api_tipp(art: str, ki: str) -> tuple[str, str] | None:
    """Titel und Tipp, die für ein API-Profil mehr sagen als der allgemeine Text (Anbieter, Schlüsselseite)."""
    profil = api_profile.holen(ki)
    if profil is None:
        return None
    vorlage = _vorlage(profil.vorlage)
    if art == "lokal_aus" or (art == "keine_verbindung" and vorlage.lokal):
        return (f"{profil.name} ist nicht erreichbar.",
                f"Starte {_anbieter_name(vorlage.name)} und lade ein Modell. Versuch es danach nochmal.")
    if not vorlage.schluessel_seite:
        return None
    if art == "guthaben":
        return (f"Das Guthaben bei {profil.name} ist aufgebraucht.",
                f"Lade bei {vorlage.name} Guthaben auf: {vorlage.schluessel_seite} "
                "Oder wechsle oben auf eine andere KI.")
    if art == "schluessel_ungueltig":
        return (f"{profil.name} nimmt den Schlüssel nicht an.",
                f"Prüfe den Schlüssel bei {vorlage.name}: {vorlage.schluessel_seite}")
    return None


def _cli_tipp(art: str, ki: str) -> tuple[str, str] | None:
    """Titel und Tipp, die für ein CLI-Profil (Abo-Programm) mehr sagen als der allgemeine Text: Anmelde- bzw.
    Installationsbefehl aus der Vorlage. Ohne das Profil (gelöscht) bleiben die allgemeinen Texte."""
    if art == "profil_fehlt":
        return ("Das Profil dieses Projekts gibt es nicht mehr.", TEXTE["profil_fehlt"][1])
    profil = cli_profile.holen(ki)
    if profil is None:
        return None
    vorlage = cli_profile.vorlage_von(profil)
    if art == "nicht_angemeldet":
        return (f"{profil.name} ist nicht angemeldet.",
                f"Öffne ein Terminal, gib `{vorlage.anmelden}` ein und melde dich an. Danach nochmal versuchen.")
    if art == "programm_fehlt":
        befehl = vorlage.installieren.get(cli_profile.aktuelles_system())
        if befehl is None:
            return (f"Das Programm für {profil.name} wurde nicht gefunden.",
                    f"Für dein System gibt es {vorlage.name} nicht. Wechsle oben auf eine andere KI.")
        return (f"Das Programm für {profil.name} wurde nicht gefunden.",
                f"Installiere es im Terminal mit `{befehl}` oder wechsle oben auf eine andere KI.")
    if art == "tageslimit":
        return (f"Das Limit deines Abos bei {profil.name} ist erreicht.",
                "Warte, bis das Programm wieder Anfragen annimmt (meist steht die Zeit in seiner Meldung), "
                "oder wechsle oben auf eine andere KI.")
    return None


def _bauen(art: str, ki: str, original: str) -> VerstaendlicherFehler:
    if art not in TEXTE:
        art = "unbekannt"
    titel, tipp = TEXTE[art]
    name = ki_name(ki)
    titel, tipp = titel.replace("{ki}", name), tipp.replace("{ki}", name)
    if api_profile.kennung_von(ki) and (besser := _api_tipp(art, ki)):
        titel, tipp = besser
    if cli_profile.kennung_von(ki) and (besser := _cli_tipp(art, ki)):
        titel, tipp = besser
    return VerstaendlicherFehler(art, titel, tipp, original)


def _nach_muster(text: str) -> str:
    klein = text.lower()
    for muster, art in MUSTER:
        if muster in klein:
            return art
    return "unbekannt"


_GEHEIM = re.compile(r"\S+@\S+|\b(?:sk|pk)-\S+|\bAIza\S+|\beyJ\S+|\b(?=[\w-]*\d)[\w-]{24,}")


def ohne_geheimes(text: str, laenge: int = 300) -> str:
    """Meldung eines Programms zum Anzeigen: E-Mail-Adressen, Schlüssel und lange Kennungen werden zu •••."""
    return _GEHEIM.sub("•••", " ".join(text.split()))[:laenge]


def einordnen(exc: BaseException, ki: str) -> VerstaendlicherFehler:
    if isinstance(exc, VorgangFehler):
        return VerstaendlicherFehler(exc.art, exc.titel, exc.tipp, exc.original)
    original = str(exc)
    if isinstance(exc, ModellFehler):
        art = exc.art or _nach_muster(original)
        if art == "eingabe":   # Text vom Programm selbst (z. B. „Dieses Modell nimmt keine Bilder an“), nie vom Anbieter
            return VerstaendlicherFehler("eingabe", original, "Wähle oben in der KI-Auswahl ein anderes Modell.",
                                         original)
        return _bauen(art, ki, original)
    if isinstance(exc, ValueError):
        return VerstaendlicherFehler("eingabe", original, "", original)
    if isinstance(exc, FileNotFoundError):
        return _bauen("programm_fehlt", ki, original)
    if isinstance(exc, httpx.TimeoutException):
        return _bauen("zeit", ki, original)
    if isinstance(exc, httpx.ConnectError):
        return _bauen("keine_verbindung", ki, original)
    return _bauen("unbekannt", ki, original)
