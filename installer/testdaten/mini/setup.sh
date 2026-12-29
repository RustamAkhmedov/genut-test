#!/usr/bin/env bash
# Attrappe für die Tests des Installers: spricht das Setup-Protokoll v1 und installiert nichts.
# Fragt immer einmal (das echte nur, wenn Chrome fehlt oder ein fremder Eintrag im Weg ist); GENUT_MINI_OHNE_FRAGE=1: nie.
# GENUT_MINI_FREMDER_EINTRAG=1: Ein fremder Eintrag ist im Weg und bleibt.
# GENUT_MINI_FEHLER=<datei>: Solange es die Datei gibt, scheitert das Einrichten.
cd "$(dirname "$0")" || exit 1
p() { local IFS=$'\t'; printf '%s\n' "$*"; }
ende() { p ENDE "$1" "$2"; exit "$1"; }
L() { if [ "${GENUT_SPRACHE:-}" = en ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }   # Sprache wie das echte (017)
lies() { IFS= read -r A || ende 130 "$(L Abgebrochen Cancelled)"; }
p PROTO 1
p SCHRITT umgebung "$(L "Umgebung prüfen" "Checking the system")"
p SCHRITT python Python
p FRAGE py_holen j "$(L "Python holen?" "Get Python?")"; lies; echo "py_holen=$A" > antworten.txt
p INFO "$(L "Installiere die Python-Pakete …" "Installing the Python packages …")"
p FORTSCHRITT - "$(L "Python-Pakete werden installiert" "Installing Python packages")"
mkdir -p .venv/bin .werkzeuge
if [ -d .werkzeuge/mitgebracht/umgebung ]; then   # Komplett-Installer
  if [ -e .venv ]; then mv .venv .werkzeuge/venv-vorher; fi
  mv .werkzeuge/mitgebracht/umgebung .venv; mkdir -p .venv/bin
fi
printf '#!/bin/sh\necho "$PWD $*" > gestartet.txt\n' > .venv/bin/python; chmod +x .venv/bin/python
printf 'format\t1\nversion\t%s\n' "$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)" > .werkzeuge/installation.tsv
if [ -n "${GENUT_MINI_FEHLER:-}" ] && [ -e "$GENUT_MINI_FEHLER" ]; then p LOG "ERROR: kein Netz"; ende 1 "$(L "pip install ist fehlgeschlagen." "pip install failed.")"; fi
for i in 25 50 75 100; do p FORTSCHRITT $i "$(L "Node-Pakete" "Node packages")"; done
p OK "$(L "Pakete installiert" "Packages installed")"
p SCHRITT verknuepfungen "$(L "Verknüpfungen" "Shortcuts")"
if [ -n "${GENUT_MINI_FREMDER_EINTRAG:-}" ]; then   # „Nein“: Der alte Eintrag bleibt
  p FRAGE verknuepfungen_ersetzen n "$(L "Es gibt schon einen Eintrag. Ersetzen?" "There is already an entry. Replace it?")"; lies
  p WARN "$(L "Eintrag nicht angelegt: genut-genut.desktop gibt es schon und stammt nicht von dieser Installation." "Entry not created: genut-genut.desktop already exists and does not come from this installation.")"
else p OK "$(L "Eingerichtet: genUt in der App-Suche" "Set up: genUt in the app search")"; fi
if [ -z "${GENUT_MINI_OHNE_FRAGE:-}" ]; then
  p WARN "$(L "genUt braucht Chrome oder Edge." "genUt needs Chrome or Edge.")"
  p FRAGE browser_laden n "$(L "Download-Seite jetzt öffnen?" "Open the download page now?")"; lies; echo "browser=$A" >> antworten.txt
  if [ "$A" = j ]; then p BROWSER https://www.google.com/chrome/; fi
fi
rm -rf .werkzeuge/mitgebracht .werkzeuge/venv-vorher
p SCHRITT fertig "$(L Fertig Done)"
p FRAGE jetzt_starten j "$(L "genUt jetzt starten?" "Start genUt now?")"; lies; echo "starten=$A" >> antworten.txt
ende 0 "$(L "genUt ist eingerichtet" "genUt is set up")"
