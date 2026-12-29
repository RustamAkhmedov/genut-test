#!/usr/bin/env bash
# Attrappe für die Tests des Installers: spricht das Setup-Protokoll v1 und installiert nichts.
# Fragt immer einmal (das echte nur, wenn Chrome fehlt oder ein fremder Eintrag im Weg ist); GENUT_MINI_OHNE_FRAGE=1: nie.
# GENUT_MINI_FREMDER_EINTRAG=1: Ein fremder Eintrag ist im Weg und bleibt.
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
if [ -d .werkzeuge/mitgebracht/umgebung ]; then   # Komplett-Installer
  if [ -e .venv ]; then mv .venv .werkzeuge/venv-vorher; fi
  mv .werkzeuge/mitgebracht/umgebung .venv; mkdir -p .venv/bin
fi
printf '#!/bin/sh\necho "$PWD $*" > gestartet.txt\n' > .venv/bin/python; chmod +x .venv/bin/python
printf 'format\t1\nversion\t%s\n' "$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)" > .werkzeuge/installation.tsv
if [ -n "${GENUT_MINI_FEHLER:-}" ] && [ -e "$GENUT_MINI_FEHLER" ]; then p LOG "ERROR: kein Netz"; ende 1 "pip install ist fehlgeschlagen."; fi
for i in 25 50 75 100; do p FORTSCHRITT $i "Node-Pakete"; done
p OK "Pakete installiert"
p SCHRITT verknuepfungen "Verknüpfungen"
if [ -n "${GENUT_MINI_FREMDER_EINTRAG:-}" ]; then   # „Nein“: Der alte Eintrag bleibt
  p FRAGE verknuepfungen_ersetzen n "Es gibt schon einen Eintrag. Ersetzen?"; lies
  p WARN "Eintrag nicht angelegt: genut-genut.desktop gibt es schon und stammt nicht von dieser Installation."
else p OK "Eingerichtet: genUt in der App-Suche"; fi
if [ -z "${GENUT_MINI_OHNE_FRAGE:-}" ]; then
  p WARN "genUt braucht Chrome oder Edge."
  p FRAGE browser_laden n "Download-Seite jetzt öffnen?"; lies; echo "browser=$A" >> antworten.txt
  if [ "$A" = j ]; then p BROWSER https://www.google.com/chrome/; fi
fi
rm -rf .werkzeuge/mitgebracht .werkzeuge/venv-vorher
p SCHRITT fertig Fertig
p FRAGE jetzt_starten j "genUt jetzt starten?"; lies; echo "starten=$A" >> antworten.txt
ende 0 "genUt ist eingerichtet"
