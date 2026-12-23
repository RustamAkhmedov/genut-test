#!/usr/bin/env bash
# genUt – Einrichtung für macOS und Linux
#
# Installiert nichts systemweit ohne Rückfrage. Python und Node.js landen bei Bedarf im Projektordner
# bzw. im Benutzerordner (keine Admin-Rechte nötig). Danach fragt das Setup der Reihe nach Claude, Gemini
# und ein lokales Modell ab (jeweils überspringbar) und zum Schluss die Standard-KI für neue Projekte.
# Was sich in Python prüfen lässt (Zustand, Modellvorschläge, Schlüssel), fragt es über
# `python -m genut ki …` ab (specs/005b-ein-genut/contracts/cli.md).
set -euo pipefail
cd "$(dirname "$0")"
WURZEL="$PWD"
# macOS: Liegt das Programm in der App (genUt.app/Contents/Resources/genut), liegen Projekte, config.toml und .env
# außerhalb. Dieselbe Regel: config.app_paket(), deinstallieren.sh, installer/internal/installation/paket.go
APP=""; DATEN="$WURZEL"
case "$WURZEL" in
  *?.app/Contents/Resources/genut) APP="${WURZEL%/Contents/Resources/genut}"; DATEN="$HOME/Library/Application Support/genUt" ;;
esac
export PYTHONUTF8=1

hilfe() {
  cat <<'EOF'
genUt – Einrichtung für macOS und Linux

  ./setup.sh                              alles einrichten, fragt nach Claude, Gemini und Lokal
  ./setup.sh --nur claude|gemini|lokal    nur diesen Teil nachholen
  ./setup.sh --nur verknuepfung           nur den Eintrag „genUt“ in der App-Suche bzw. in Programme anlegen
  ./setup.sh --ohne-verknuepfung          keinen Eintrag im System anlegen
  ./setup.sh --standard claude|gemini|lokal
                                          Standard-KI für neue Projekte vorgeben
  ./setup.sh --lokal-modell gemma3:4b     lokales Modell ohne Rückfrage laden
  ./setup.sh --ja                         Rückfragen zu Python und Node.js mit „ja“ beantworten
                                          (installiert Claude oder Ollama nur zusammen mit
                                          --nur claude, --nur lokal oder --lokal-modell)
  ./setup.sh --version claude             alt, nur Vorschlag für die Standard-KI
  ./setup.sh --gui                        für den grafischen Installer: Zeilenprotokoll statt Text, Antworten über stdin
                                          (specs/015-website-installer/contracts/setup-protokoll.md)
  ./setup.sh --hilfe                      diese Hilfe

Ohne Terminal (z. B. in Tests) fragt das Setup nichts und richtet nur ein, was vorgegeben ist:
GEMINI_API_KEY=… als Umgebungsvariable, --lokal-modell, --standard.
EOF
}

# ---------------------------------------------------------------- Ausgabe
if [ -t 1 ]; then B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; C=$'\033[36m'; N=$'\033[0m'; else B=""; G=""; Y=""; R=""; C=""; N=""; fi
GUI=0            # 1 = Protokoll-Modus (--gui)
titel()  { printf '\n%s== %s ==%s\n' "$B" "$*" "$N"; }
schritt(){ if [ "$GUI" = 1 ]; then proto SCHRITT "$1" "$2"; else titel "$2"; fi; }   # schritt <kennung> <Titel>
info()   { if [ "$GUI" = 1 ]; then proto INFO "$*"; else printf '%s▸%s %s\n' "$C" "$N" "$*"; fi; }
ok()     { if [ "$GUI" = 1 ]; then proto OK "$*"; else printf '%s✓%s %s\n' "$G" "$N" "$*"; fi; }
warn()   { if [ "$GUI" = 1 ]; then proto WARN "$*"; else printf '%s!%s %s\n' "$Y" "$N" "$*"; fi; }
zeile()  { if [ "$GUI" = 1 ]; then proto INFO "$*"; else printf '%s\n' "$*"; fi; }   # Text ohne Zeichen davor
abbruch(){
  if [ "$GUI" = 1 ]; then ENDE_TEXT="$*"; else printf '%s✗ %s%s\n' "$R" "$*" "$N" >&2; fi
  exit 1
}

# ---------------------------------------------------------------- Protokoll für den Installer (015)
# Eine Zeile je Ereignis, Felder mit Tab getrennt (specs/015-website-installer/contracts/setup-protokoll.md). Antworten
# kommen über stdin. stdin liegt auf 3 und das Protokoll auf 4: Kein gestartetes Programm bekommt die Antworten zu
# lesen, und Meldungen aus $(…) kommen trotzdem an.
ENDE_TEXT=""
CLAUDE_PID=""    # laufende Anmeldung (claude auth login)
ANMELDE_ORDNER="$WURZEL/.werkzeuge/anmeldung"
anmeldung_aufraeumen() {
  if [ -n "$CLAUDE_PID" ]; then kill "$CLAUDE_PID" 2>/dev/null || true; CLAUDE_PID=""; fi
  { exec 5>&-; } 2>/dev/null || true
  if [ -d "${ANMELDE_ORDNER:-}" ]; then rm -rf "$ANMELDE_ORDNER"; fi
}
proto() {  # proto <EREIGNIS> <feld…>
  local aus="$1" f; shift
  for f in "$@"; do
    f="${f//$'\t'/ }"; f="${f//$'\n'/ }"; f="${f//$'\r'/ }"
    # Verweise auf das Terminal helfen im Fenster nicht
    f="${f/ oder .\/setup.sh --*/}"; f="${f/Später: .\/setup.sh --nur*/Später: in genUt einrichten.}"
    aus="$aus"$'\t'"$f"
  done
  printf '%s\n' "$aus" >&4
}

protokoll_start() {
  exec 3<&0 4>&1 </dev/null
  B=""; G=""; Y=""; R=""; C=""; N=""
  trap protokoll_ende EXIT
  trap 'ENDE_TEXT="Abgebrochen"; exit 130' INT TERM HUP
  proto PROTO 1
}

protokoll_ende() {
  local code=$?
  trap - EXIT
  anmeldung_aufraeumen
  if [ "$code" = 0 ]; then ENDE_TEXT="${ENDE_TEXT:-genUt ist eingerichtet}"
  else ENDE_TEXT="${ENDE_TEXT:-Unerwarteter Fehler beim Einrichten (Code ${code})}"; fi
  proto ENDE "$code" "$ENDE_TEXT"
  exit "$code"
}

ANTWORT=""
antwort_lesen() {  # nächste Zeile des Installers → ANTWORT; hat er stdin geschlossen, endet das Setup mit 130
  ANTWORT=""
  if ! IFS= read -r ANTWORT <&3; then ENDE_TEXT="Abgebrochen"; exit 130; fi
  ANTWORT="${ANTWORT%$'\r'}"
}

mitschreiben() {  # Ausgabe eines Programms: im Protokoll als LOG (ohne Farben, höchstens 300 Zeichen), sonst unverändert
  local z p
  if [ "$GUI" = 0 ]; then cat; return 0; fi
  tr '\r' '\n' | while IFS= read -r z || [ -n "$z" ]; do
    z="$(printf '%s' "$z" | LC_ALL=C sed -e $'s/\033\\[[0-9;?]*[A-Za-z]//g' | LC_ALL=C tr -d '\000-\010\013-\037')"
    [ -n "$z" ] || continue
    if [ "${1:-}" = prozent ]; then   # „pulling abc: 35%“ → FORTSCHRITT statt vieler LOG-Zeilen
      p="$(printf '%s' "$z" | sed -n 's/.*[^0-9]\([0-9]\{1,3\}\)%.*/\1/p')"
      if [ -n "$p" ] && [ "$p" -le 100 ]; then proto FORTSCHRITT "$p" "${2:-}"; continue; fi
    fi
    proto LOG "${z:0:300}"
  done
}

notiz()  { if [ "$GUI" = 1 ]; then proto LOG "$*"; else info "$*"; fi; }   # im Installer nur unter „Technische Details“
fortschritt() { if [ "$GUI" = 1 ]; then proto FORTSCHRITT "$1" "$2"; fi; }   # nur im Protokoll; „-“ = Dauer unbekannt

# ---------------------------------------------------------------- Manifest (011)
# manifest_eintrag <art> <eigentum> <feld…>: hält in .werkzeuge/installation.tsv fest, was das Setup angelegt oder
# installiert hat; deinstallieren.sh liest es (Format: specs/011-deinstallation/data-model.md, „Manifest“).
# Reines Bash. Gleiche Zeile nie doppelt, format/version/geaendert werden ersetzt, andere Zeilen bleiben, atomar
# über .neu + mv. Ein Fehler ist nur eine Warnung und bricht das Setup nie ab.
manifest_eintrag() {
  local datei="$WURZEL/.werkzeuge/installation.tsv" tab=$'\t' kopf zeile neu f ver fmt="" behalten="" haben=0
  kopf="# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern."
  if [ $# -lt 3 ]; then warn "Manifest: Eintrag unvollständig, übersprungen."; return 0; fi
  neu="eintrag"
  for f in "$@"; do
    case "$f" in
      ""|*"$tab"*|*$'\n'*|*$'\r'*) warn "Manifest: Eintrag mit leerem Feld, Tab oder Zeilenumbruch übersprungen (${1} ${2})."; return 0 ;;
    esac
    neu="${neu}${tab}${f}"
  done
  if [ -f "$datei" ]; then
    while IFS= read -r zeile || [ -n "$zeile" ]; do
      zeile="${zeile%$'\r'}"
      case "$zeile" in
        ""|"$kopf") ;;
        "format${tab}"*) fmt="${zeile#"format${tab}"}" ;;
        "version${tab}"*|"geaendert${tab}"*) ;;
        *)
          behalten="${behalten}${zeile}"$'\n'
          if [ "$zeile" = "$neu" ]; then haben=1; fi ;;
      esac
    done < "$datei"
    if [ -n "$fmt" ] && [ "$fmt" != 1 ]; then
      warn "Manifest: unbekanntes Format (${fmt}), nichts geschrieben."
      return 0
    fi
  fi
  ver="$(sed -n 's/^version *= *"\([^"]*\)".*/\1/p' "$WURZEL/pyproject.toml" 2>/dev/null | head -n 1)" || ver=""
  if [ -z "$ver" ]; then ver="unbekannt"; fi
  if ! mkdir -p "$WURZEL/.werkzeuge" 2>/dev/null; then warn "Manifest: Ordner .werkzeuge nicht anlegbar."; return 0; fi
  if {
    printf '%s\n' "$kopf"
    printf 'format\t1\n'
    printf 'version\t%s\n' "$ver"
    printf 'geaendert\t%s\n' "$(date +%Y-%m-%dT%H:%M:%S)"
    printf '%s' "$behalten"
    if [ "$haben" = 0 ]; then printf '%s\n' "$neu"; fi
  } 2>/dev/null > "${datei}.neu" && mv -f "${datei}.neu" "$datei" 2>/dev/null; then
    return 0
  fi
  rm -f "${datei}.neu" 2>/dev/null || true
  warn "Manifest: .werkzeuge/installation.tsv ließ sich nicht schreiben."
  return 0
}

# ---------------------------------------------------------------- Schalter
NUR=""; STANDARD=""; LOKAL_MODELL=""; ALT_VERSION=""; ALT_VORSCHLAG=""; JA=0; OHNE_VERKNUEPFUNG=0
wert() { [ $# -ge 2 ] && [ -n "$2" ] || abbruch "$1 braucht einen Wert (Hilfe: ./setup.sh --hilfe)"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --nur) wert "$@"; NUR="$2"; shift 2 ;;
    --nur=*) NUR="${1#*=}"; shift ;;
    --standard) wert "$@"; STANDARD="$2"; shift 2 ;;
    --standard=*) STANDARD="${1#*=}"; shift ;;
    --lokal-modell) wert "$@"; LOKAL_MODELL="$2"; shift 2 ;;
    --lokal-modell=*) LOKAL_MODELL="${1#*=}"; shift ;;
    --version) wert "$@"; ALT_VERSION="$2"; shift 2 ;;
    --version=*) ALT_VERSION="${1#*=}"; shift ;;
    --ohne-verknuepfung) OHNE_VERKNUEPFUNG=1; shift ;;
    -y|--ja|--yes) JA=1; shift ;;
    --gui) if [ "$GUI" = 0 ]; then GUI=1; protokoll_start; fi; shift ;;
    -h|--help|--hilfe) hilfe; exit 0 ;;
    *) abbruch "Unbekannte Option: $1 (Hilfe: ./setup.sh --hilfe)" ;;
  esac
done

# claude | gemini | lokal (auch die internen Namen) → Name in config.toml
ki_name() { case "$1" in claude|claude_code) echo claude_code ;; gemini) echo gemini ;; lokal|ollama) echo ollama ;; *) echo "" ;; esac; }
ki_titel() { case "$1" in claude_code) echo Claude ;; gemini) echo Gemini ;; ollama) echo "Lokal" ;; *) echo "$1" ;; esac; }

case "$NUR" in ""|claude|gemini|lokal|verknuepfung) ;; *) abbruch "--nur kennt claude, gemini, lokal und verknuepfung (nicht „${NUR}“)" ;; esac
if [ -n "$STANDARD" ]; then
  [ -n "$(ki_name "$STANDARD")" ] || abbruch "--standard kennt claude, gemini und lokal (nicht „${STANDARD}“)"
  STANDARD="$(ki_name "$STANDARD")"
fi
case "$LOKAL_MODELL" in *[!A-Za-z0-9._:/-]*) abbruch "Ungültiger Modellname „${LOKAL_MODELL}“" ;; esac
if [ -n "$ALT_VERSION" ]; then
  if [ -z "$(ki_name "$ALT_VERSION")" ]; then
    warn "--version gibt es nicht mehr, es gibt nur noch ein genUt mit allen KIs. „${ALT_VERSION}“ wird ignoriert."
  elif [ -n "$STANDARD" ]; then
    warn "--version ist veraltet und wird neben --standard ignoriert."
  else
    ALT_VORSCHLAG="$(ki_name "$ALT_VERSION")"
    warn "--version ist veraltet: „${ALT_VERSION}“ gilt nur noch als Vorschlag für die Standard-KI (alle KIs werden abgefragt)."
  fi
fi

# Interaktiv nur mit Terminal (stdin und /dev/tty); --ja beantwortet nur die Rückfragen zur Umgebung.
INTERAKTIV=0
if [ "$GUI" = 1 ]; then INTERAKTIV=1
elif [ "$JA" = 0 ] && [ -t 0 ] && [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then INTERAKTIV=1; fi

frage() {  # frage "Text" [j|n] [kennung] → 0 = ja; j/n ist die Antwort bei Enter, die Kennung gilt im Protokoll
  local vorgabe="${2:-j}" a=""
  if [ "$GUI" = 1 ]; then
    if [ "$JA" = 1 ]; then case "${3:-}" in py_holen|node_holen) return 0 ;; esac; fi
    proto FRAGE "${3:-frage}" "$vorgabe" "$1"
    antwort_lesen
    case "$ANTWORT" in [jJyY]*) return 0 ;; [nN]*) return 1 ;; esac
    [ "$vorgabe" = j ]
    return
  fi
  if [ "$JA" = 1 ]; then return 0; fi
  if [ "$INTERAKTIV" = 0 ]; then return 1; fi
  if [ "$vorgabe" = j ]; then read -r -p "$1 [J/n] " a < /dev/tty || a=""
  else read -r -p "$1 [j/N] " a < /dev/tty || a=""; fi
  case "$a" in [jJyY]*) return 0 ;; [nN]*) return 1 ;; esac
  [ "$vorgabe" = j ]
}

# Teil ausdrücklich verlangt (--nur …, für Lokal auch --lokal-modell)?
explizit() {
  if [ "$NUR" = "$1" ]; then return 0; fi
  if [ "$1" = lokal ] && [ -n "$LOKAL_MODELL" ]; then return 0; fi
  return 1
}

# Installation von Claude oder Ollama: interaktiv nach Rückfrage, ohne Terminal nur mit --ja und ausdrücklichem Teil
installieren_erlaubt() {  # installieren_erlaubt "Frage" teil [j|n] [kennung]
  if [ "$INTERAKTIV" = 1 ]; then frage "$1" "${3:-j}" "${4:-}"; return; fi
  if [ "$JA" = 1 ] && explizit "$2"; then info "$1 – ja (--ja)"; return 0; fi
  return 1
}

laden() {  # laden URL → stdout
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$1"
  elif command -v wget >/dev/null 2>&1; then wget -qO- "$1"
  else abbruch "Weder curl noch wget gefunden – bitte eines davon installieren."; fi
}

browser_oeffnen() {
  if [ "$GUI" = 1 ]; then proto BROWSER "$1"; return 0; fi
  if [ "$OS" = Darwin ]; then open "$1" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 || true; fi
}

OS="$(uname -s)"
case "$OS" in Darwin) OSNAME="macOS" ;; Linux) OSNAME="Linux" ;; *) abbruch "Dieses Skript ist für macOS und Linux. Unter Windows: setup.bat" ;; esac
case "$(uname -m)" in x86_64|amd64) ARCH="x64" ;; arm64|aarch64) ARCH="arm64" ;; *) ARCH="" ;; esac

if [ "$GUI" = 1 ]; then proto SCHRITT umgebung "Umgebung prüfen"; else printf '%sgenUt – Einrichtung (%s)%s\n' "$B" "$OSNAME" "$N"; fi

# ---------------------------------------------------------------- Version (versionen/AKTIV)
AKTIV=""
if [ -f versionen/AKTIV ]; then AKTIV="$(head -n 1 versionen/AKTIV | tr -d '[:space:]')"; fi
if [ "$AKTIV" = schule ]; then
  info "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt."
  info "Dieses Setup richtet sie nicht ein. Anleitung: docs/schule/"
  exit 0
fi

# ---------------------------------------------------------------- Umgebung für den Start (start.sh und App-Fenster)
PYBIN="$WURZEL/.venv/bin/python"
NODE_BIN=""
OLLAMA_DIR=""
ollama_finden() {  # → 0 und PATH ergänzt, wenn ollama da ist
  local k
  if command -v ollama >/dev/null 2>&1; then OLLAMA_DIR="$(dirname "$(command -v ollama)")"; return 0; fi
  for k in /opt/homebrew/bin/ollama /usr/local/bin/ollama /Applications/Ollama.app/Contents/Resources/ollama "$HOME/.local/bin/ollama"; do
    if [ -x "$k" ]; then OLLAMA_DIR="$(dirname "$k")"; PATH="$OLLAMA_DIR:$PATH"; export PATH; return 0; fi
  done
  return 1
}

PFAD_EXTRA=""
pfad_extra_bestimmen() {  # Ordner, die beim Start vor PATH gehören: Node.js des Systems, Ollama (nur mit lokalem Modell)
  PFAD_EXTRA=""
  if [ "$NODE_BIN" != "$WURZEL/.werkzeuge/node/bin" ]; then PFAD_EXTRA="$NODE_BIN"; fi
  if ollama_finden; then
    # nur wenn ein lokales Modell eingetragen ist (sonst braucht genUt Ollama nicht)
    if [ -n "$("$PYBIN" -c 'from genut.config import laden; print((laden().get("ollama") or {}).get("modell") or "")' 2>/dev/null || true)" ]; then
      case ":$PFAD_EXTRA:" in *":$OLLAMA_DIR:"*) ;; *) PFAD_EXTRA="${PFAD_EXTRA:+$PFAD_EXTRA:}$OLLAMA_DIR" ;; esac
    fi
  fi
}

# ---------------------------------------------------------------- Einträge im System (013, contracts/setup.md)
# Linux: Eintrag in der App-Suche, macOS: Programm in ~/Applications. Beide rufen nur `python -m genut fenster` auf.
# Fremde Einträge werden nur nach Rückfrage ersetzt; ohne Terminal und mit --ja nie.
EINTRAG_DA=0      # 1 = Eintrag angelegt oder erneuert
EINTRAG_NAME=""
EINTRAG_ORT=""    # „in der App-Suche“ bzw. „in Programme (~/Applications)“

ist_git() {  # wie in deinstallieren.sh: dort würde die Deinstallation verweigern
  if [ -e "$WURZEL/.git" ] || [ -L "$WURZEL/.git" ]; then return 0; fi
  if command -v git >/dev/null 2>&1; then
    [ "$(unset GIT_DIR GIT_WORK_TREE; git -C "$WURZEL" rev-parse --is-inside-work-tree 2>/dev/null)" = true ] && return 0
  fi
  return 1
}

# Maskierung mit sed: ${v//…} behandelt \ und & je nach Bash-Version verschieden
desktop_text() { printf '%s' "$1" | sed -e 's/\\/\\\\/g'; }   # Werte in .desktop: \ → \\
desktop_exec() {  # Argument in "…" bei Exec=: erst für die Anführungszeichen, dann als Text maskiert (Spezifikation)
  printf '%s' "$1" | sed -e 's/\\/\\\\\\\\/g' -e 's/["`$]/\\\\&/g' -e 's/%/%%/g'
}
sh_text() { printf '%s' "$1" | sed -e 's/[\\"`$]/\\&/g'; }      # in "…" eines Shell-Skripts
xml_text() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

pfad_datei_schreiben() {  # .werkzeuge/fenster/pfad.txt: ein Menüeintrag erbt den PATH des Terminals nicht
  local cl="${BE:-}" alle p liste=":"
  if [ -z "$cl" ]; then cl="$(command -v claude 2>/dev/null || true)"; fi
  if [ -z "$cl" ]; then
    cl="$("$PYBIN" -c 'from genut.config import laden; print((laden().get("claude_code") or {}).get("befehl") or "")' 2>/dev/null || true)"
  fi
  case "$cl" in /*) cl="$(dirname "$cl")" ;; *) cl="" ;; esac
  alle="$cl:$PFAD_EXTRA:$HOME/.local/bin:"
  mkdir -p "$WURZEL/.werkzeuge/fenster" || return 0
  while [ -n "$alle" ]; do
    p="${alle%%:*}"; alle="${alle#*:}"
    case "$liste" in *":$p:"*) continue ;; esac   # auch leere
    liste="$liste$p:"
    printf '%s\n' "$p"
  done > "$WURZEL/.werkzeuge/fenster/pfad.txt" || warn "pfad.txt ließ sich nicht schreiben."
}

eintrag_eigen() {  # eintrag_eigen <pfad>: im Manifest oder zeigt auf diesen genUt-Ordner
  if grep -qxF "$(printf 'eintrag\tstartmenue\tgenut\t%s' "$1")" "$WURZEL/.werkzeuge/installation.tsv" 2>/dev/null; then return 0; fi
  case "$1" in
    *.desktop) grep -qxF "Path=$(desktop_text "$WURZEL")" "$1" 2>/dev/null ;;
    *) grep -qF "cd \"$(sh_text "$WURZEL")\"" "$1/Contents/MacOS/genut" 2>/dev/null ;;
  esac
}

eintrag_erlaubt() {  # eintrag_erlaubt <pfad> <name>
  if [ ! -e "$1" ] && [ ! -L "$1" ]; then return 0; fi
  if eintrag_eigen "$1"; then return 0; fi
  if [ "$INTERAKTIV" = 1 ] && frage "Es gibt schon einen Eintrag „$2“ ($1), der nicht von dieser Installation stammt. Ersetzen?" n verknuepfungen_ersetzen; then return 0; fi
  warn "Eintrag nicht angelegt: $1 gibt es schon und stammt nicht von dieser Installation."
  return 1
}

desktop_datei() {  # desktop_datei <anzeigename> <app-id> <symbol>
  local py
  py="$(desktop_exec "$PYBIN")"
  cat <<EOF
[Desktop Entry]
Type=Application
Name=$1
GenericName=Lernseiten-Generator
Comment=Aus Mitschriften werden Lernseiten
Exec="$py" -m genut fenster
Path=$(desktop_text "$WURZEL")
Icon=$(desktop_text "$WURZEL")/ui/symbol/$3-256.png
Terminal=false
StartupNotify=true
StartupWMClass=$2
Categories=Education;
Keywords=genut;genUt;lernen;lernseite;
Actions=beenden;

[Desktop Action beenden]
Name=genUt beenden
Exec="$py" -m genut beenden
EOF
}

eintrag_linux() {  # eintrag_linux <anzeigename> <app-id> <symbol>
  local ordner="$HOME/.local/share/applications" ziel
  ziel="$ordner/$2.desktop"
  eintrag_erlaubt "$ziel" "$1" || return 1
  # Name mit Punkt am Anfang: unfertig taucht die Datei nirgends auf; mv ersetzt auch einen Symlink selbst, nie dessen Ziel
  if ! { mkdir -p "$ordner" && desktop_datei "$@" > "$ordner/.$2.neu" && mv -f "$ordner/.$2.neu" "$ziel"; } 2>/dev/null; then
    rm -f "$ordner/.$2.neu" 2>/dev/null || true
    warn "Eintrag nicht angelegt: ${ziel} ließ sich nicht schreiben."
    return 1
  fi
  manifest_eintrag startmenue genut "$ziel"
  if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$ordner" >/dev/null 2>&1 || true; fi
  EINTRAG_ORT="in der App-Suche"
}

info_plist() {  # info_plist <anzeigename> <app-id>
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$(xml_text "$1")</string>
  <key>CFBundleDisplayName</key><string>$(xml_text "$1")</string>
  <key>CFBundleIdentifier</key><string>at.genut.$(xml_text "$2")</string>
  <key>CFBundleExecutable</key><string>genut</string>
  <key>CFBundleIconFile</key><string>genut.icns</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>LSArchitecturePriority</key><array><string>arm64</string><string>x86_64</string></array>
</dict>
</plist>
EOF
}

mac_starter() {
  if [ -n "$APP" ]; then   # Pfad ab dem Starter: genUt.app darf auch verschoben werden
    printf '#!/bin/bash\n# genUt starten (angelegt von setup.sh), losgelöst wie unten beschrieben.\n'
    printf 'cd "$(dirname "$0")/../Resources/genut" || exit 1\n'
  else
    printf '#!/bin/bash\n# genUt starten (angelegt von setup.sh).\n'
    printf 'cd "%s" || exit 1\n' "$(sh_text "$WURZEL")"
  fi
  cat <<EOF
# Losgelöst: Bliebe dieser Prozess offen, hielte macOS genUt für noch geöffnet, und ein weiterer Klick würde nichts tun.
exec "./.venv/bin/python" -c 'import subprocess, sys
aus = subprocess.DEVNULL
subprocess.Popen([sys.executable, "-m", "genut", "fenster"], stdin=aus, stdout=aus, stderr=aus, start_new_session=True)'
EOF
}

paket_macos() {  # paket_macos <anzeigename> <app-id> <symbol>: Das Programm liegt schon in der App, es fehlt nur der Starter
  local c="$APP/Contents"
  if ! { mkdir -p "$c/MacOS" && cp "$WURZEL/ui/symbol/$3.icns" "$c/Resources/genut.icns" \
      && info_plist "$1" "$2" > "$c/Info.plist.neu" && mv -f "$c/Info.plist.neu" "$c/Info.plist" \
      && mac_starter > "$c/MacOS/genut.neu" && chmod 755 "$c/MacOS/genut.neu" && mv -f "$c/MacOS/genut.neu" "$c/MacOS/genut"; } 2>/dev/null; then
    warn "Eintrag nicht angelegt: ${APP} ließ sich nicht schreiben."
    return 1
  fi
  touch "$APP" 2>/dev/null || true
  EINTRAG_ORT="in Programme ($(printf '%s' "$(dirname "$APP")" | sed "s|^$HOME/|~/|"))"
}

eintrag_macos() {  # eintrag_macos <anzeigename> <app-id> <symbol>
  local ziel="$HOME/Applications/$1.app" neu="$HOME/Applications/.$2.neu"
  if [ -n "$APP" ]; then paket_macos "$@"; return; fi
  if [ -f "$ziel/Contents/Resources/genut/pyproject.toml" ]; then   # nie überschreiben: Darin steckt ein ganzes genUt
    warn "Eintrag nicht angelegt: ${ziel} ist schon ein vollständiges genUt."
    return 1
  fi
  eintrag_erlaubt "$ziel" "$1" || return 1
  if ! { rm -rf "$neu" && mkdir -p "$neu/Contents/MacOS" "$neu/Contents/Resources" \
      && info_plist "$1" "$2" > "$neu/Contents/Info.plist" \
      && mac_starter > "$neu/Contents/MacOS/genut" && chmod 755 "$neu/Contents/MacOS/genut" \
      && cp "$WURZEL/ui/symbol/$3.icns" "$neu/Contents/Resources/genut.icns" \
      && rm -rf "$ziel" && mv "$neu" "$ziel"; } 2>/dev/null; then
    rm -rf "$neu" 2>/dev/null || true
    warn "Eintrag nicht angelegt: ${ziel} ließ sich nicht schreiben."
    return 1
  fi
  touch "$ziel" 2>/dev/null || true   # der Finder liest das Symbol neu
  manifest_eintrag startmenue genut "$ziel"
  EINTRAG_ORT="in Programme (~/Applications)"
}

verknuepfungen() {
  local angaben="" name="" kennung="" symbol="" browser=""
  if [ "$OHNE_VERKNUEPFUNG" = 1 ] && [ -z "$APP" ]; then return 0; fi   # ohne Starter wäre die App kaputt
  if [ -n "$NUR" ] && [ "$NUR" != verknuepfung ]; then return 0; fi
  schritt verknuepfungen "Verknüpfungen"
  if ist_git; then
    info "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung). Starten mit ./start.sh."
    return 0
  fi
  angaben="$("$PYBIN" -c 'from genut.config import WURZEL
from genut.funktionen.fenster import browser, version
n = version.namen(version.aktive_version(WURZEL))
b = browser.finden()
print("\037".join([n["anzeigename"], n["app_id"], n["symbol"], b.art if b else ""]))' 2>/dev/null)" || angaben=""
  IFS=$'\037' read -r name kennung symbol browser <<EOF || true
$angaben
EOF
  if [ -z "$name" ] || [ -z "$kennung" ] || [ -z "$symbol" ]; then
    warn "Keine Einträge im System: Das App-Fenster fehlt in dieser Version. Starten mit ./start.sh."
    return 0
  fi
  pfad_datei_schreiben
  if [ -z "$browser" ]; then
    warn "genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung. Ohne sie öffnet sich genUt als Tab im normalen Browser."
    if [ "$INTERAKTIV" = 1 ] && frage "Download-Seite jetzt öffnen?" "$(if [ "$GUI" = 1 ]; then echo n; else echo j; fi)" browser_laden; then
      browser_oeffnen https://www.google.com/chrome/
    fi
  fi
  if [ "$OS" = Darwin ]; then eintrag_macos "$name" "$kennung" "$symbol" || return 0
  else eintrag_linux "$name" "$kennung" "$symbol" || return 0; fi
  EINTRAG_DA=1
  EINTRAG_NAME="$name"
  ok "Eingerichtet: ${name} ${EINTRAG_ORT}"
}

abschluss() {   # wie man startet und entfernt, zeigt im Protokoll-Modus der Installer selbst
  if [ "$GUI" = 1 ]; then :
  elif [ "$EINTRAG_DA" = 1 ]; then
    echo "Starten:  ${EINTRAG_NAME} ${EINTRAG_ORT} – öffnet ein eigenes Fenster, Fenster zu = genUt beendet."
    echo "          ./start.sh für die Fehlersuche (mit sichtbarer Ausgabe)"
  else
    echo "Starten:  ./start.sh   – dann öffnet sich genUt im Browser."
  fi
  if [ "$GUI" = 0 ]; then echo "Entfernen: ./deinstallieren.sh"; fi
  if [ "$EINTRAG_DA" = 1 ] && [ "$INTERAKTIV" = 1 ] && frage "genUt jetzt starten?" j jetzt_starten; then
    (nohup "$PYBIN" -m genut fenster </dev/null >/dev/null 2>&1 3<&- 4>&- &)
  fi
}

# --nur verknuepfung: nichts installieren, nur die Einträge
if [ "$NUR" = verknuepfung ]; then
  if ! "$PYBIN" -c 'import genut' >/dev/null 2>&1; then abbruch "genUt ist noch nicht eingerichtet. Zuerst: ./setup.sh"; fi
  if [ -x .werkzeuge/node/bin/node ]; then NODE_BIN="$WURZEL/.werkzeuge/node/bin"
  elif command -v node >/dev/null 2>&1; then NODE_BIN="$(dirname "$(command -v node)")"; fi
  pfad_extra_bestimmen
  verknuepfungen
  if [ "$GUI" = 1 ]; then schritt fertig "Fertig"; else echo; fi
  abschluss
  exit 0
fi

# ---------------------------------------------------------------- Python
schritt python "Python"
PY_OK='import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
venv_ok() { [ -x .venv/bin/python ] && .venv/bin/python -c "$PY_OK" 2>/dev/null; }

uv_finden() {
  if command -v uv >/dev/null 2>&1; then command -v uv; return; fi
  for k in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do [ -x "$k" ] && { echo "$k"; return; }; done
  return 1
}

if venv_ok; then
  ok "Python-Umgebung .venv ist schon da ($(.venv/bin/python --version))"
else
  rm -rf .venv
  PY=""
  for k in python3 python3.14 python3.13 python3.12 python3.11; do
    if command -v "$k" >/dev/null 2>&1 && "$k" -c "$PY_OK" 2>/dev/null; then PY="$(command -v "$k")"; break; fi
  done
  if [ -n "$PY" ] && "$PY" -m venv .venv >/dev/null 2>&1 && venv_ok; then
    ok "Python-Umgebung mit $("$PY" --version) angelegt"
  else
    rm -rf .venv
    if [ -n "$PY" ]; then warn "$PY kann keine Umgebung anlegen (unter Debian/Ubuntu fehlt oft python3-venv)."
    else warn "Kein Python 3.11 oder neuer gefunden."; fi
    UV="$(uv_finden || true)"
    if [ -z "$UV" ]; then
      frage "Python über „uv“ in deinen Benutzerordner installieren (ohne Admin-Rechte, ca. 50 MB)?" j py_holen \
        || abbruch "Ohne Python geht es nicht. Installiere Python 3.11+ von https://www.python.org und starte das Setup neu."
      if [ "$GUI" = 1 ]; then laden https://astral.sh/uv/install.sh | sh 2>&1 | mitschreiben
      else laden https://astral.sh/uv/install.sh | sh >/dev/null; fi
      UV="$(uv_finden)" || abbruch "uv konnte nicht installiert werden."
      manifest_eintrag fremd nie uv "$UV"
    fi
    info "Lade Python 3.12 und lege .venv an …"
    fortschritt - "Python wird geladen"
    "$UV" venv --python 3.12 .venv >/dev/null 2>&1 || abbruch "uv konnte keine Python-Umgebung anlegen."
    "$UV" pip install --python .venv/bin/python pip >/dev/null 2>&1 || true
    venv_ok || abbruch "Die Python-Umgebung funktioniert nicht."
    ok "Python-Umgebung mit $(.venv/bin/python --version) angelegt"
  fi
fi

mkdir -p .werkzeuge
# Bei einem Update sind meist noch alle Pakete da (genut/pakete_stand.py): dann kein pip install und kein npm ci
pakete_passen() { .venv/bin/python -m genut.pakete_stand pruefen "$1" >/dev/null 2>&1; }
pakete_merken() { .venv/bin/python -m genut.pakete_stand merken "$1" >/dev/null 2>&1 || true; }
if { [ -n "$NUR" ] && .venv/bin/python -c 'import genut' >/dev/null 2>&1; } || pakete_passen python; then
  ok "Python-Pakete sind schon installiert"
else
  if [ "$GUI" = 1 ]; then schritt pakete "Pakete installieren"; fi
  info "Installiere die Python-Pakete (beim ersten Mal ein paar Minuten) …"
  fortschritt - "Python-Pakete werden installiert (beim ersten Mal ein paar Minuten)"
  if .venv/bin/python -m pip --version >/dev/null 2>&1; then
    .venv/bin/python -m pip install --disable-pip-version-check -e . > .werkzeuge/pip.log 2>&1 \
      || { tail -n 25 .werkzeuge/pip.log | mitschreiben; abbruch "pip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge/pip.log)."; }
  else
    "$(uv_finden)" pip install --python .venv/bin/python -e . > .werkzeuge/pip.log 2>&1 \
      || { tail -n 25 .werkzeuge/pip.log | mitschreiben; abbruch "Paketinstallation ist fehlgeschlagen (Protokoll: .werkzeuge/pip.log)."; }
  fi
  pakete_merken python
  ok "Python-Pakete installiert"
fi

# ---------------------------------------------------------------- Node.js
schritt node "Node.js"
NODE_OK='process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)'
if [ -x .werkzeuge/node/bin/node ] && .werkzeuge/node/bin/node --version >/dev/null 2>&1; then
  NODE_BIN="$WURZEL/.werkzeuge/node/bin"
elif command -v node >/dev/null 2>&1 && node -e "$NODE_OK" 2>/dev/null && command -v npm >/dev/null 2>&1; then
  NODE_BIN="$(dirname "$(command -v node)")"
else
  if command -v node >/dev/null 2>&1; then warn "Node.js $(node --version) ist zu alt (mindestens 20)."; else warn "Node.js fehlt."; fi
  [ -n "$ARCH" ] || abbruch "Unbekannte Prozessorarchitektur – bitte Node.js 20+ von https://nodejs.org installieren."
  frage "Node.js (LTS) in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 50 MB)?" j node_holen \
    || abbruch "Ohne Node.js geht es nicht. Installiere es von https://nodejs.org und starte das Setup neu."
  # neueste LTS je Hauptversion (ab 20), neueste zuerst – falls eine auf diesem System nicht startet
  # (z. B. fehlende libatomic), wird die nächstältere probiert
  LTS="$(laden https://nodejs.org/dist/index.json | .venv/bin/python -c '
import json, sys
gesehen = {}
for r in json.load(sys.stdin):
    major = int(r["version"].lstrip("v").split(".")[0])
    if r["lts"] and major >= 20 and major not in gesehen:
        gesehen[major] = r["version"]
print(" ".join(gesehen[m] for m in sorted(gesehen, reverse=True)))')"
  [ "$OS" = Darwin ] && NOS=darwin || NOS=linux
  for NV in $LTS; do
    info "Lade Node.js $NV …"
    fortschritt - "Node.js wird geladen"
    rm -rf .werkzeuge/node ".werkzeuge/node-$NV-$NOS-$ARCH"
    laden "https://nodejs.org/dist/$NV/node-$NV-$NOS-$ARCH.tar.gz" | tar -xz -C .werkzeuge || continue
    mv ".werkzeuge/node-$NV-$NOS-$ARCH" .werkzeuge/node
    if .werkzeuge/node/bin/node --version >/dev/null 2>&1; then NODE_BIN="$WURZEL/.werkzeuge/node/bin"; break; fi
    warn "Node.js $NV startet auf diesem System nicht – probiere eine ältere Version."
    rm -rf .werkzeuge/node
  done
  [ -n "$NODE_BIN" ] || abbruch "Keine Node.js-Version läuft hier. Bitte Node.js 20+ über die Paketverwaltung installieren (z. B. sudo apt install nodejs npm)."
fi
ok "Node.js $("$NODE_BIN/node" --version)"
if { [ -n "$NUR" ] && [ -d node_modules ]; } || pakete_passen node; then
  ok "Node-Pakete sind schon installiert"
else
  info "Installiere die Node-Pakete (MathJax, Mermaid, sql.js, PDFKit) …"
  fortschritt - "Node-Pakete werden installiert"
  PATH="$NODE_BIN:$PATH" npm ci --no-audit --no-fund --loglevel=error > .werkzeuge/npm.log 2>&1 \
    || { tail -n 25 .werkzeuge/npm.log | mitschreiben; abbruch "npm ci ist fehlgeschlagen (Protokoll: .werkzeuge/npm.log)."; }
  pakete_merken node
  ok "Node-Pakete installiert"
fi

# ---------------------------------------------------------------- Hilfen für die KI-Schritte
ki() { "$PYBIN" -m genut ki "$@"; }
KI_DA=0
if "$PYBIN" -m genut ki --help >/dev/null 2>&1; then KI_DA=1; fi
US=$'\037'  # Trenner für Felder (auch leere Felder bleiben erhalten)

std_aus_config() { sed -n 's/^standard *= *"\([a-z_]*\)".*/\1/p' "$DATEN/config.toml" 2>/dev/null | head -n 1; }

# kurz_zeigen NAME: der eine Satz zu Alter, Kosten und Training (Quelle: genut/hinweise.py), ohne Fehler wenn es ihn nicht gibt
kurz_zeigen() {
  local t=""
  t="$(ki hinweis "$1" 2>/dev/null)" || t=""
  if [ -n "$t" ]; then info "$t"; fi
  return 0
}

# ki_zustand NAME → ZU (bereit|nicht_eingerichtet|problem), UR (Ursache), AK (Aktion), BE (voller Pfad, nur Claude)
ki_zustand() {
  local roh=""
  roh="$(ki zustand --json "$1" 2>/dev/null)" || true
  IFS="$US" read -r ZU UR AK BE <<EOF || true
$(printf '%s' "$roh" | "$PYBIN" -c 'import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    d = {}
print("\037".join(str(d.get(k) or "") for k in ("zustand", "ursache", "aktion", "befehl")))' 2>/dev/null)
EOF
  if [ -z "$ZU" ]; then ZU=problem; UR="Prüfung fehlgeschlagen"; AK=""; BE=""; fi
}

# alle_zustaende → ZUSTAENDE (Zeilen name␟zustand␟ursache in der Reihenfolge von auswahl), BEREIT (Namen)
alle_zustaende() {
  local roh="" n z u
  roh="$(ki zustand --json 2>/dev/null)" || true
  ZUSTAENDE="$(printf '%s' "$roh" | "$PYBIN" -c 'import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    d = {}
for z in d.get("zustaende") or []:
    print("\037".join(str(z.get(k) or "") for k in ("name", "zustand", "ursache")))' 2>/dev/null)" || true
  BEREIT=""
  while IFS="$US" read -r n z u; do
    if [ "$z" = bereit ]; then BEREIT="$BEREIT $n"; fi
  done <<EOF
$ZUSTAENDE
EOF
  BEREIT="${BEREIT# }"
}

ist_bereit() { case " $BEREIT " in *" $1 "*) return 0 ;; esac; return 1; }

# ---------------------------------------------------------------- config.toml
schritt config "Konfiguration"
VORLAGE=genut
case "$AKTIV" in
  ""|genut) ;;
  claude|gemini|lokal) info "versionen/AKTIV nennt die alte Version „${AKTIV}“ – es gibt nur noch genUt mit allen KIs." ;;
  *) if [ -f "versionen/$AKTIV.toml" ]; then VORLAGE="$AKTIV"; else warn "versionen/$AKTIV.toml fehlt – nehme versionen/genut.toml."; fi ;;
esac
CONFIG_NEU=0
mkdir -p "$DATEN" || abbruch "Der Ordner $DATEN lässt sich nicht anlegen."
if [ -n "$APP" ] && [ "$(head -n 1 "$DATEN/LIESMICH.txt" 2>/dev/null | tr -d '\r')" = genut-deinstalliert ]; then rm -f "$DATEN/LIESMICH.txt"; fi
if [ ! -f "$DATEN/config.toml" ]; then
  [ -f "versionen/$VORLAGE.toml" ] || abbruch "versionen/$VORLAGE.toml fehlt (ist das der genUt-Ordner?)"
  cp "versionen/$VORLAGE.toml" "$DATEN/config.toml"
  CONFIG_NEU=1
  ok "config.toml angelegt (Vorlage: versionen/$VORLAGE.toml)"
elif [ "$KI_DA" = 1 ]; then
  # vorhandene Datei: nur fehlende KIs in [modell] auswahl ergänzen (vorher config.toml.bak), sonst nichts ändern
  if MELDUNG="$(ki auswahl-ergaenzen 2>&1)"; then
    case "$MELDUNG" in *ergänzt:*) ok "$MELDUNG (Sicherung: config.toml.bak)" ;; *) ok "config.toml ist schon da ($MELDUNG)" ;; esac
  else
    warn "config.toml ließ sich nicht ergänzen: $MELDUNG"
  fi
else
  ok "config.toml ist schon da"
fi

# ---------------------------------------------------------------- Claude
claude_pfad_eintragen() {  # liegt die CLI nicht im Suchpfad, kommt ihr voller Pfad in config.toml
  if [ -n "$BE" ] && ! command -v claude >/dev/null 2>&1; then
    if ki setzen claude_code.befehl "$BE" >/dev/null; then notiz "Voller Pfad in config.toml eingetragen: $BE"; fi
  fi
}

# Anmeldung ohne Terminal (nur Protokoll): `claude auth login` öffnet den Browser selbst und wartet auf den Rückruf. Geht
# kein Browser auf, zeigt der Installer die zweite Adresse als Knopf; der Code von dort kommt als „code …“ zurück.
claude_anmelden_gui() {
  local cl="${BE:-claude}" frist=300 beginn=$SECONDS vor url="" abgebrochen=0 letzte=0
  if ! frage "Jetzt bei Claude anmelden? Es öffnet sich dein Browser." j claude_anmelden; then
    warn "Claude ist noch nicht angemeldet. Später: in genUt oben auf Claude klicken."
    return 0
  fi
  anmeldung_aufraeumen
  if ! { mkdir -p "$ANMELDE_ORDNER" && chmod 700 "$ANMELDE_ORDNER" && mkfifo "$ANMELDE_ORDNER/ein"; }; then
    warn "Die Anmeldung ließ sich nicht starten."; return 0
  fi
  exec 5<> "$ANMELDE_ORDNER/ein"   # bleibt offen: sonst sähe claude ein Ende der Eingabe
  "$cl" auth login --claudeai <&5 > "$ANMELDE_ORDNER/aus" 2>&1 3<&- 4>&- &
  CLAUDE_PID=$!
  beginn=$SECONDS
  proto WARTEN claude_anmelden "$frist" "Melde dich im Browser bei Claude an."
  while [ $((SECONDS - beginn)) -lt "$frist" ]; do
    if [ -z "$url" ]; then
      url="$(sed -n 's/.*\(https:\/\/[^[:space:]]*\).*/\1/p' "$ANMELDE_ORDNER/aus" 2>/dev/null | head -n 1)" || url=""
      if [ -n "$url" ]; then proto LINK "$url" "Kein Browser aufgegangen? Anmeldeseite öffnen"; fi
    fi
    vor=$SECONDS; ANTWORT=""
    if IFS= read -r -t 1 ANTWORT <&3; then
      ANTWORT="${ANTWORT%$'\r'}"
      case "$ANTWORT" in
        abbruch) abgebrochen=1; break ;;
        "code "*)
          ANTWORT="${ANTWORT#code }"
          case "$ANTWORT" in ""|*[!A-Za-z0-9._~#-]*) warn "Dieser Code ist ungültig." ;; *) printf '%s\n' "$ANTWORT" >&5 ;; esac ;;
      esac
    elif [ $((SECONDS - vor)) -lt 1 ]; then   # sofort zurück = Installer weg (Bash 3.2 meldet das Zeitlimit gleich)
      ENDE_TEXT="Abgebrochen"; exit 130
    fi
    if ! kill -0 "$CLAUDE_PID" 2>/dev/null; then CLAUDE_PID=""; break; fi
    if [ $((SECONDS - letzte)) -ge 10 ]; then
      letzte=$SECONDS
      ki_zustand claude_code
      if [ "$ZU" = bereit ]; then break; fi
    fi
  done
  proto WARTEN_ENDE claude_anmelden
  if [ "$abgebrochen" = 0 ]; then   # genau eine Schlussantwort; ein verspäteter Code zählt nicht
    while :; do antwort_lesen; case "$ANTWORT" in "code "*) ;; *) break ;; esac; done
  fi
  anmeldung_aufraeumen
  ki_zustand claude_code
  if [ "$ZU" = bereit ]; then ok "Claude ist angemeldet und bereit"
  else warn "Claude ist noch nicht angemeldet. Später: in genUt oben auf Claude klicken."; fi
}

claude_anmelden() {
  local cl="${BE:-claude}"
  if [ "$GUI" = 1 ]; then claude_anmelden_gui; return 0; fi
  if [ "$INTERAKTIV" = 0 ]; then
    warn "Melde dich einmal an (Claude-Abo Pro oder höher): im Terminal „${cl}“ starten, anmelden, mit /exit beenden."
    return 0
  fi
  info "Zum Anmelden startet Claude im Terminal: folge der Anmeldung (Browser), danach mit /exit beenden."
  if frage "Claude jetzt zum Anmelden starten?"; then
    "$cl" < /dev/tty > /dev/tty 2>&1 || true
    ki_zustand claude_code
    if [ "$ZU" = bereit ]; then ok "Claude ist angemeldet und bereit"; return 0; fi
  fi
  warn "Claude ist noch nicht angemeldet. Später: im Terminal „${cl}“ starten und anmelden."
}

schritt_claude() {
  schritt claude "Claude"
  kurz_zeigen claude_code
  ki_zustand claude_code
  case "$ZU" in
    bereit)
      ok "Claude gefunden und schon angemeldet${BE:+: $BE}"
      claude_pfad_eintragen ;;
    problem)
      claude_pfad_eintragen
      if [ "$AK" = anmelden ]; then
        warn "Claude ist installiert, aber nicht angemeldet."
        claude_anmelden
      else
        warn "Claude: Problem (${UR:-unbekannt})."
      fi ;;
    *)
      if [ "$INTERAKTIV" = 1 ]; then info "Claude (ab 18) braucht ein Claude-Abo (Pro oder höher) und liefert die beste Qualität."; fi
      if installieren_erlaubt "Claude einrichten (offizieller Installer von claude.ai, ohne Admin-Rechte)?" claude "$(if explizit claude; then echo j; else echo n; fi)" claude_installieren; then
        info "Installiere Claude Code …"
        fortschritt - "Claude wird installiert"
        if laden https://claude.ai/install.sh | bash 2>&1 | mitschreiben; then :; else warn "Die Installation meldet einen Fehler."; fi
        ki_zustand claude_code
        if [ "$ZU" = nicht_eingerichtet ]; then
          warn "Claude Code wurde nicht gefunden. Anleitung: https://claude.com/claude-code"
          return 0
        fi
        ok "Claude Code installiert${BE:+: $BE}"
        manifest_eintrag fremd nie claude "${BE:-claude}"
        claude_pfad_eintragen
        if [ "$ZU" = bereit ]; then ok "Claude ist bereit"; else claude_anmelden; fi
      else
        info "Claude übersprungen. Später: im Tool oben auf Claude klicken oder ./setup.sh --nur claude"
      fi ;;
  esac
}

# ---------------------------------------------------------------- Gemini
gemini_pruefen() {  # Schlüssel in $1 (nie als Argument an ein Programm) → 0 gespeichert, 1 abgelehnt, 3 keine Verbindung
  local rc=0 meldung=""
  meldung="$(printf '%s' "$1" | ki gemini-pruefen 2>&1)" || rc=$?
  if [ "$rc" = 0 ]; then ok "$meldung"; else warn "$meldung"; fi
  return "$rc"
}

gemini_ungeprueft_speichern() {
  printf '%s' "$1" | "$PYBIN" -c 'import sys
from genut.funktionen.ki_einrichtung import env
env.schluessel_speichern(sys.stdin.read().strip())'
}

gemini_eingeben() {  # fragt verdeckt nach dem Schlüssel; bei „abgelehnt“ einmal neu
  local key="" rc versuch=1
  zeile "Gemini ist gratis mit einem Schlüssel von Google AI Studio:"
  zeile "  1. https://aistudio.google.com/apikey öffnen und mit einem Google-Konto anmelden"
  zeile "  2. „Create API key“ klicken und den Schlüssel kopieren"
  if [ "$GUI" = 0 ] && frage "Seite jetzt im Browser öffnen?"; then browser_oeffnen https://aistudio.google.com/apikey; fi
  while [ "$versuch" -le 2 ]; do
    if [ "$GUI" = 1 ]; then
      proto LINK https://aistudio.google.com/apikey "Google AI Studio öffnen"
      proto EINGABE gemini_schluessel geheim "Gemini-Schlüssel einfügen (leer = überspringen)"
      antwort_lesen; key="$ANTWORT"; ANTWORT=""
    else
      read -r -s -p "Schlüssel einfügen (wird nicht angezeigt, Enter = überspringen): " key < /dev/tty || key=""; echo
    fi
    key="$(printf '%s' "$key" | tr -d '[:space:]')"
    if [ -z "$key" ]; then info "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder ./setup.sh --nur gemini"; return 0; fi
    rc=0; gemini_pruefen "$key" || rc=$?
    case "$rc" in
      0) unset GEMINI_API_KEY GOOGLE_API_KEY; return 0 ;;  # ab jetzt zählt .env
      3) if frage "Schlüssel trotzdem ungeprüft speichern?" n gemini_ungeprueft; then
           if gemini_ungeprueft_speichern "$key"; then ok "Schlüssel ungeprüft in .env gespeichert"; unset GEMINI_API_KEY GOOGLE_API_KEY; fi
         fi
         return 0 ;;
    esac
    versuch=$((versuch + 1))
    if [ "$versuch" -le 2 ]; then info "Prüfe den Schlüssel auf aistudio.google.com und füge ihn noch einmal ein."; fi
  done
  warn "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder ./setup.sh --nur gemini"
}

schritt_gemini() {
  schritt gemini "Gemini"
  kurz_zeigen gemini
  local rc
  if [ -n "${GEMINI_API_KEY:-}" ]; then
    info "Prüfe den Schlüssel aus GEMINI_API_KEY …"
    rc=0; gemini_pruefen "$(printf '%s' "$GEMINI_API_KEY" | tr -d '[:space:]')" || rc=$?
    if [ "$rc" = 1 ] && [ "$INTERAKTIV" = 1 ]; then gemini_eingeben; fi
    return 0
  fi
  ki_zustand gemini
  if [ "$ZU" = bereit ]; then ok "Gemini ist bereit (Schlüssel in .env)"; return 0; fi
  if [ "$AK" != schluessel ]; then
    warn "Gemini: ${UR:-Problem}. Der gespeicherte Schlüssel bleibt; später nochmal prüfen."
    return 0
  fi
  if [ "$ZU" = problem ]; then warn "Gemini: ${UR}."; fi
  if [ "$INTERAKTIV" = 1 ]; then
    gemini_eingeben
  else
    info "Gemini übersprungen (ohne Terminal nur mit GEMINI_API_KEY=…)."
  fi
}

# ---------------------------------------------------------------- Lokal (Ollama)
ollama_laeuft() { ollama list >/dev/null 2>&1; }
ollama_hat() { ollama list 2>/dev/null | awk 'NR > 1 {print $1}' | grep -qxF -e "$1" -e "$1:latest"; }
ollama_starten() {  # → 0, wenn Ollama läuft
  local i=0
  if ollama_laeuft; then return 0; fi
  info "Starte Ollama …"
  (nohup ollama serve >/dev/null 2>&1 3<&- 4>&- &)
  while [ "$i" -lt 10 ] && ! ollama_laeuft; do sleep 1; i=$((i + 1)); done
  ollama_laeuft
}

ollama_installieren() {
  if [ "$OS" = Darwin ]; then
    if command -v brew >/dev/null 2>&1 && installieren_erlaubt "Ollama fehlt. Mit Homebrew installieren?" lokal j ollama_installieren; then
      fortschritt - "Ollama wird installiert"
      brew install ollama 2>&1 | mitschreiben || warn "brew install ollama ist fehlgeschlagen."
    else
      warn "Ollama fehlt: die App von https://ollama.com/download installieren, einmal öffnen und ./setup.sh --nur lokal neu starten."
      return 1
    fi
  elif [ "$GUI" = 1 ]; then   # der Ollama-Installer verlangt unter Linux das Admin-Passwort: das fragt der Installer nie ab
    proto LINK https://ollama.com/download "Ollama-Seite öffnen"
    warn "Ollama fehlt. Installiere es von https://ollama.com/download und richte das lokale Modell danach in genUt ein."
    return 1
  else
    if installieren_erlaubt "Ollama fehlt. Installieren (offizieller Installer von ollama.com, fragt nach dem Admin-Passwort)?" lokal; then
      if laden https://ollama.com/install.sh | sh; then :; else warn "Der Ollama-Installer meldet einen Fehler."; fi
    else
      warn "Ollama fehlt: https://ollama.com/download (ohne Admin-Rechte: manuelle Installation laut https://docs.ollama.com/linux), danach ./setup.sh --nur lokal"
      return 1
    fi
  fi
  ollama_finden || { warn "Ollama wurde nach der Installation nicht gefunden."; return 1; }
  ok "Ollama installiert"
  if [ "$OS" = Darwin ]; then manifest_eintrag fremd nie ollama brew; else manifest_eintrag fremd nie ollama installer; fi
}

# Vorschläge als nummerierte Liste zeigen und eine Wahl lesen → MODELL, MODELL_PLATZ (1 = Platz knapp)
modell_waehlen() {
  local roh="" liste="" i name gb grund vor platz da vorwahl=1 w="" zeile keins
  roh="$(ki modelle --json 2>/dev/null)" || true
  liste="$(printf '%s' "$roh" | "$PYBIN" -c 'import json, sys
d = json.load(sys.stdin)
for i, v in enumerate(d["vorschlaege"], 1):
    gb = "{:g}".format(v["download_gb"]).replace(".", ",")
    werte = [str(i), v["name"], gb, v["begruendung"], "1" if v["vorgewaehlt"] else "",
             "1" if v["platz_warnung"] else "", "1" if v["vorhanden"] else ""]
    print("\037".join(werte))
print("keins_gut" if d.get("keins_gut") else "")' 2>/dev/null)" || true
  if [ -z "$liste" ]; then warn "Die Modellvorschläge ließen sich nicht ermitteln."; MODELL=""; return 0; fi
  keins="$(printf '%s\n' "$liste" | tail -n 1)"
  local optionen="" trenner=""
  if [ "$GUI" = 0 ]; then echo "Modelle, die Fotos verstehen (Urteil für diesen Computer):"; fi
  while IFS="$US" read -r i name gb grund vor platz da; do
    if [ -z "$name" ]; then continue; fi
    zeile="  $i) $name ($gb GB) – $grund"
    if [ "$vor" = 1 ]; then zeile="$zeile [Vorwahl]"; vorwahl="$i"; fi
    if [ "$da" = 1 ]; then zeile="$zeile [schon geladen]"; elif [ "$platz" = 1 ]; then zeile="$zeile [Speicherplatz knapp]"; fi
    if [ "$GUI" = 1 ]; then optionen="${optionen}${trenner}${i}=${zeile#*) }"; trenner="$US"; else echo "$zeile"; fi
  done <<EOF
$liste
EOF
  if [ "$keins" = keins_gut ]; then
    warn "Kein Modell läuft auf diesem Computer gut. Empfehlung: Gemini (ab 18). Wählen kannst du trotzdem."
  fi
  if [ "$GUI" = 1 ]; then
    proto WAHL lokal_modell "$vorwahl" "Welches Modell soll auf deinem Computer laufen?" "${optionen}${trenner}0=Keins, doch kein lokales Modell"
    antwort_lesen; w="$ANTWORT"
  else
    read -r -p "Modell wählen [1-3, Enter = $vorwahl, 0 = keins]: " w < /dev/tty || w=""
  fi
  w="${w:-$vorwahl}"
  MODELL=""; MODELL_PLATZ=""
  case "$w" in
    0) return 0 ;;
    [1-9])
      while IFS="$US" read -r i name gb grund vor platz da; do
        if [ "$i" = "$w" ] && [ -n "$name" ]; then MODELL="$name"; MODELL_PLATZ="$platz"; fi
      done <<EOF
$liste
EOF
      if [ -z "$MODELL" ]; then warn "Keine gültige Nummer – kein Modell gewählt."; fi ;;
    *[!A-Za-z0-9._:/-]*) warn "Ungültiger Modellname – kein Modell gewählt." ;;
    *) MODELL="$w" ;;  # eigener Modellname
  esac
}

schritt_lokal() {
  schritt lokal "Lokal (Ollama)"
  local jetzt=""
  ki_zustand ollama
  # installiert, aber nicht gestartet: erst starten, vielleicht ist dann alles da
  if [ "$AK" = starten ] && { [ "$INTERAKTIV" = 1 ] || explizit lokal; } && ollama_finden && ollama_starten; then
    ki_zustand ollama
  fi
  jetzt="$("$PYBIN" -c 'from genut.config import laden; print((laden().get("ollama") or {}).get("modell") or "")' 2>/dev/null || true)"
  if [ "$ZU" = bereit ] && { [ -z "$LOKAL_MODELL" ] || [ "$LOKAL_MODELL" = "$jetzt" ]; }; then
    ok "Lokal ist bereit (Modell $jetzt)"
    return 0
  fi
  if ! explizit lokal; then
    if [ "$INTERAKTIV" = 0 ]; then info "Lokal übersprungen (ohne Terminal nur mit --lokal-modell)."; return 0; fi
    info "Ein lokales Modell läuft auf deinem Computer, ohne Internet – langsamer und einfacher als Claude oder Gemini."
    if ! frage "Lokales Modell einrichten?" n lokal_einrichten; then
      info "Lokal übersprungen. Später: ./setup.sh --nur lokal"
      return 0
    fi
  fi
  if ! ollama_finden; then ollama_installieren || return 0; fi
  if ! ollama_starten; then warn "Ollama startet nicht. Starte es selbst (ollama serve) und dann ./setup.sh --nur lokal"; return 0; fi
  ok "Ollama läuft"
  MODELL="$LOKAL_MODELL"; MODELL_PLATZ=""
  if [ -z "$MODELL" ]; then
    if [ "$INTERAKTIV" = 0 ]; then info "Kein Modell vorgegeben (--lokal-modell) – übersprungen."; return 0; fi
    modell_waehlen
    if [ -z "$MODELL" ]; then info "Kein Modell gewählt. Später: ./setup.sh --nur lokal"; return 0; fi
  fi
  if ollama_hat "$MODELL"; then
    ok "Modell $MODELL ist schon geladen"
  else
    if [ "$MODELL_PLATZ" = 1 ] && ! frage "Der freie Speicherplatz reicht vielleicht nicht. Trotzdem laden?" n lokal_platz; then
      info "Nicht geladen. Später: ./setup.sh --nur lokal"
      return 0
    fi
    info "Lade $MODELL (das kann eine Weile dauern) …"
    if ! { if [ "$GUI" = 1 ]; then ollama pull "$MODELL" 2>&1 | mitschreiben prozent "Modell $MODELL wird geladen"; else ollama pull "$MODELL"; fi; }; then
      warn "Download von $MODELL fehlgeschlagen. Nochmal versuchen: ./setup.sh --nur lokal (setzt fort, wo möglich)"
      return 0
    fi
    ok "Modell $MODELL geladen"
  fi
  if ki setzen ollama.modell "$MODELL" >/dev/null; then ok "Lokales Modell in config.toml: $MODELL"; fi
}

# ---------------------------------------------------------------- Standard-KI
standard_setzen() {
  if [ "$1" != "$(std_aus_config)" ]; then ki setzen modell.standard "$1" >/dev/null || { warn "Standard-KI ließ sich nicht setzen."; return 0; }; fi
  ok "Standard-KI für neue Projekte: $(ki_titel "$1")"
}

schritt_standard() {
  schritt standard "Standard-KI"
  alle_zustaende
  local jetzt anzahl vorschlag="" i n w="" wahl="" vorwahl=1 teil
  jetzt="$(std_aus_config)"
  anzahl=0; for n in $BEREIT; do anzahl=$((anzahl + 1)); done
  if [ -n "$STANDARD" ]; then
    standard_setzen "$STANDARD"
    if ! ist_bereit "$STANDARD"; then warn "$(ki_titel "$STANDARD") ist noch nicht bereit."; fi
  fi
  if [ "$anzahl" = 0 ]; then
    warn "Ohne KI kann genUt nichts erzeugen. Später: im Tool oben auf eine KI klicken oder ./setup.sh --nur gemini"
  fi
  if [ -n "$STANDARD" ] || [ "$anzahl" = 0 ]; then return 0; fi
  # vorhandene config.toml: die bisherige Standard-KI bleibt, solange sie bereit ist (FR-017)
  if [ "$CONFIG_NEU" = 0 ] && ist_bereit "$jetzt"; then
    vorschlag="$jetzt"
    if [ -n "$NUR" ] || [ "$anzahl" = 1 ] || [ "$INTERAKTIV" = 0 ]; then ok "Standard-KI bleibt $(ki_titel "$jetzt")"; return 0; fi
  else
    vorschlag="$(ki standard-vorschlag --json 2>/dev/null | "$PYBIN" -c 'import json, sys
print(json.load(sys.stdin).get("standard") or "")' 2>/dev/null)" || true
    [ -n "$vorschlag" ] || vorschlag="${BEREIT%% *}"
    if [ -n "$ALT_VORSCHLAG" ] && ist_bereit "$ALT_VORSCHLAG"; then vorschlag="$ALT_VORSCHLAG"; fi
    if [ -n "$NUR" ]; then
      teil="$(ki_name "$NUR")"
      if ist_bereit "$teil"; then vorschlag="$teil"; fi
    fi
    if [ "$CONFIG_NEU" = 1 ] && { [ "$anzahl" = 1 ] || [ "$INTERAKTIV" = 0 ]; }; then standard_setzen "$vorschlag"; return 0; fi
    if [ "$CONFIG_NEU" = 0 ] && { [ "$anzahl" = 1 ] || [ -n "$NUR" ]; }; then
      if frage "Standard-KI auf $(ki_titel "$vorschlag") umstellen? (bisher: $(ki_titel "$jetzt"), nicht bereit)" j standard_umstellen; then
        standard_setzen "$vorschlag"
      else
        warn "Standard-KI bleibt $(ki_titel "$jetzt") (nicht bereit). Umstellen: im Tool oben oder ./setup.sh --standard …"
      fi
      return 0
    fi
    if [ "$INTERAKTIV" = 0 ]; then
      warn "Standard-KI bleibt $(ki_titel "$jetzt") (nicht bereit). Umstellen: im Tool oben oder ./setup.sh --standard …"
      return 0
    fi
  fi
  # mehrere bereit, mit Terminal: Auswahl mit Vorwahl
  local optionen="" trenner="" text=""
  if [ "$GUI" = 0 ]; then echo "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (im Tool jederzeit umschaltbar)"; fi
  i=0
  for n in claude_code gemini ollama; do
    if ist_bereit "$n"; then
      i=$((i + 1))
      if [ "$n" = "$vorschlag" ]; then vorwahl="$i"; fi
      text="$(ki_titel "$n")$(if [ "$n" = "$jetzt" ] && [ "$CONFIG_NEU" = 0 ]; then echo " (bisher)"; fi)"
      if [ "$GUI" = 1 ]; then optionen="${optionen}${trenner}${i}=${text}"; trenner="$US"; else echo "  $i) $text"; fi
    fi
  done
  if [ "$GUI" = 1 ]; then
    proto WAHL standard_ki "$vorwahl" "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (in genUt jederzeit umschaltbar)" "$optionen"
    antwort_lesen; w="$ANTWORT"
  else
    read -r -p "Auswahl [Enter = $vorwahl]: " w < /dev/tty || w=""
  fi
  w="${w:-$vorwahl}"
  i=0
  for n in claude_code gemini ollama; do
    if ist_bereit "$n"; then i=$((i + 1)); if [ "$i" = "$w" ]; then wahl="$n"; fi; fi
  done
  if [ -z "$wahl" ]; then warn "Keine gültige Nummer – nehme $(ki_titel "$vorschlag")."; wahl="$vorschlag"; fi
  standard_setzen "$wahl"
}

zusammenfassung() {
  local n z u bereit="" fehlt="" problem="" t
  while IFS="$US" read -r n z u; do
    if [ -z "$n" ]; then continue; fi
    t="$(ki_titel "$n")"
    case "$z" in
      bereit) bereit="$bereit, $t" ;;
      problem) problem="$problem, $t${u:+ – $u}" ;;
      *) fehlt="$fehlt, $t" ;;
    esac
  done <<EOF
$ZUSTAENDE
EOF
  if [ "$GUI" = 0 ]; then echo; fi
  if [ -n "$bereit" ]; then ok "bereit: ${bereit#, }"; else warn "bereit: keine"; fi
  if [ -n "$fehlt" ]; then info "nicht eingerichtet: ${fehlt#, }"; fi
  if [ -n "$problem" ]; then warn "Problem: ${problem#, }"; fi
  if [ -n "$fehlt$problem" ]; then
    info "Fehlende KIs kannst du später im Tool einrichten: oben im KI-Schalter auf die KI klicken."
  fi
}

# ---------------------------------------------------------------- KI-Schritte
ZUSTAENDE=""; BEREIT=""
if [ "$KI_DA" = 1 ]; then
  if [ "$GUI" = 1 ] && [ -z "$NUR" ]; then   # Liste und Reihenfolge aus `ki zustand` ([modell] auswahl), wie in der App
    alle_zustaende
    KI_LISTE="$(printf '%s\n' "$ZUSTAENDE" | cut -d "$US" -f 1)"
    for KI in ${KI_LISTE:-claude_code gemini ollama}; do
      case "$KI" in claude_code) schritt_claude ;; gemini) schritt_gemini ;; ollama) schritt_lokal ;; esac
    done
  else
    if [ -z "$NUR" ] || [ "$NUR" = claude ]; then schritt_claude; fi
    if [ -z "$NUR" ] || [ "$NUR" = gemini ]; then schritt_gemini; fi
    if [ -z "$NUR" ] || [ "$NUR" = lokal ]; then schritt_lokal; fi
  fi
  schritt_standard
else
  schritt standard "KI"
  warn "Die KI-Einrichtung fehlt in dieser Version – Claude, Gemini und Lokal bitte selbst einrichten (siehe README)."
fi

# ---------------------------------------------------------------- Startbefehl
schritt start "Startbefehl"
pfad_extra_bestimmen
{
  echo '#!/usr/bin/env bash'
  echo '# genUt starten (angelegt von setup.sh). Beenden mit Strg+C.'
  echo 'cd "$(dirname "$0")"'
  if [ -n "$PFAD_EXTRA" ]; then
    # beim Setup gefundenes Node.js/Ollama (z. B. Homebrew) – per Doppelklick im Finder ist der PATH nicht immer derselbe
    echo "export PATH=\"$PFAD_EXTRA:\$PATH\""
  fi
  echo 'PORT="$(.venv/bin/python -c '"'"'from genut.config import laden; print(laden()["server"]["port"])'"'"')"'
  echo 'URL="http://127.0.0.1:$PORT"'
  echo '( sleep 3; if [ "$(uname -s)" = Darwin ]; then open "$URL"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL"; fi ) >/dev/null 2>&1 &'
  echo 'echo "genUt läuft auf $URL – Fenster offen lassen, beenden mit Strg+C"'
  echo 'exec .venv/bin/python -m genut serve'
} > start.sh
chmod +x start.sh
if [ "$OS" = Darwin ]; then cp start.sh start.command && chmod +x start.command; fi
ok "start.sh angelegt$([ "$OS" = Darwin ] && echo ' (und start.command zum Doppelklicken im Finder)')"
manifest_eintrag ordner genut .
manifest_eintrag startbefehl genut start.sh
if [ "$OS" = Darwin ]; then manifest_eintrag startbefehl genut start.command; fi

verknuepfungen

if [ "$GUI" = 1 ]; then schritt fertig "Fertig"; fi
if [ "$KI_DA" = 1 ]; then zusammenfassung; fi
if [ "$GUI" = 0 ]; then printf '\n%sFertig!%s genUt ist eingerichtet.\n' "$G$B" "$N"; fi
abschluss
