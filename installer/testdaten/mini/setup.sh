#!/usr/bin/env bash
# Attrappe für die Tests des Installers: spricht das Setup-Protokoll v1 und installiert nichts.
# Fragt mehr als das echte Setup (dort kommt nur Claude dran), damit Eingabe und Auswahl im Fenster geprüft bleiben.
# GENUT_MINI_NUR_CLAUDE=1: wie das echte Setup, für die Bilder der Website.
# GENUT_MINI_FEHLER=<datei>: Solange es die Datei gibt, scheitert das Einrichten.
cd "$(dirname "$0")" || exit 1
p() { local IFS=$'\t'; printf '%s\n' "$*"; }
ende() { p ENDE "$1" "$2"; exit "$1"; }
lies() { IFS= read -r A || ende 130 Abgebrochen; }
p PROTO 1
p SCHRITT umgebung "Umgebung prüfen"
p SCHRITT python Python
p FRAGE py_holen j "Python holen?"; lies; echo "py_holen=$A" > antworten.txt
p INFO "Installiere die Python-Pakete …"
p FORTSCHRITT - "Python-Pakete werden installiert"
mkdir -p .venv/bin .werkzeuge
printf '#!/bin/sh\necho "$PWD $*" > gestartet.txt\n' > .venv/bin/python; chmod +x .venv/bin/python
printf 'format\t1\nversion\t%s\n' "$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)" > .werkzeuge/installation.tsv
if [ -n "${GENUT_MINI_FEHLER:-}" ] && [ -e "$GENUT_MINI_FEHLER" ]; then p LOG "ERROR: kein Netz"; ende 1 "pip install ist fehlgeschlagen."; fi
for i in 25 50 75 100; do p FORTSCHRITT $i "Node-Pakete"; done
p OK "Pakete installiert"
p SCHRITT claude Claude
p INFO "Claude (Abo): Fotos und Texte gehen an Anthropic, Mindestalter 18."
p FRAGE claude_installieren j "Claude einrichten (offizieller Installer von claude.ai, ohne Admin-Rechte)?"; lies; echo "claude=$A" >> antworten.txt
if [ "$A" = j ]; then
  p WARTEN claude_anmelden 300 "Melde dich im Browser bei Claude an."
  p LINK "https://claude.ai/oauth/authorize?mini" "Kein Browser aufgegangen? Anmeldeseite öffnen"
  lies
  case "$A" in
    code*) p WARTEN_ENDE claude_anmelden; lies; p OK "Claude ist angemeldet und bereit" ;;
    *) p WARTEN_ENDE claude_anmelden; p WARN "Claude ist noch nicht angemeldet." ;;
  esac
fi
bereit=Claude; fehlt="Gemini, Lokal"
if [ -z "${GENUT_MINI_NUR_CLAUDE:-}" ]; then
bereit=Gemini; fehlt=Lokal
p SCHRITT gemini Gemini
p INFO "Gemini: Fotos und Texte gehen an Google; Mindestalter laut Google 18."
p INFO "  1. https://aistudio.google.com/apikey öffnen und mit einem Google-Konto anmelden"
p INFO "  2. „Create API key“ klicken und den Schlüssel kopieren"
p LINK https://aistudio.google.com/apikey "Google AI Studio öffnen"
p EINGABE gemini_schluessel geheim "Gemini-Schlüssel einfügen (leer = überspringen)"; lies
if [ -n "$A" ]; then echo "GEMINI_API_KEY=$A" > .env; p LOG "ein Programm verplappert sich: $A"; p OK "Schlüssel funktioniert und ist in .env gespeichert"; fi
p SCHRITT standard "Standard-KI"
p WAHL standard_ki 1 "Welche KI soll neue Projekte erzeugen?" "1=Claude"$'\x1f'"2=Gemini"; lies; echo "standard=$A" >> antworten.txt
fi
p SCHRITT verknuepfungen "Verknüpfungen"
p OK "Eingerichtet: genUt in der App-Suche"
p SCHRITT fertig Fertig
p OK "bereit: $bereit"
p INFO "nicht eingerichtet: $fehlt"
p FRAGE jetzt_starten j "genUt jetzt starten?"; lies; echo "starten=$A" >> antworten.txt
ende 0 "genUt ist eingerichtet"
