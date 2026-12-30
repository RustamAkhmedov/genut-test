#!/usr/bin/env bash
# genUt – Einrichtung für macOS und Linux
#
# Installiert nichts systemweit ohne Rückfrage. Python und Node.js landen bei Bedarf im genUt-Ordner
# (keine Admin-Rechte nötig), Fassung und Prüfsumme stehen in installer/downloads.txt und installer/pakete.txt. Die KI richtet man in genUt ein, danach
# fragt das Setup nicht. Nur auf ausdrücklichen Wunsch (--nur claude|gemini|lokal, --lokal-modell, --standard, GEMINI_API_KEY)
# richtet es eine ein und setzt die Standard-KI für neue Projekte.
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

# ---------------------------------------------------------------- Sprache (017)
# --sprache de|en, sonst GENUT_SPRACHE, sonst die Sprache des Systems. Nennt es keine (LANG=C), sind die Texte deutsch und
# die App fragt beim ersten Öffnen den Browser. `python -m genut` bekommt sie über GENUT_SPRACHE. Gleich in deinstallieren.sh.
SPRACHE=""; SPRACHE_BEKANNT=1
L() { if [ "$SPRACHE" = en ]; then printf '%s' "$2"; else printf '%s' "$1"; fi; }   # L "deutsch" "english"
sprache_bestimmen() {
  local a vor="" s=""
  case "${GENUT_SPRACHE:-}" in de|en) s="$GENUT_SPRACHE" ;; esac
  for a in "$@"; do
    case "$a" in --sprache=*) s="${a#*=}" ;; esac
    if [ "$vor" = --sprache ]; then s="$a"; fi
    vor="$a"
  done
  if [ -z "$s" ] && [ "$(uname -s)" = Darwin ]; then
    s="$(defaults read -g AppleLanguages 2>/dev/null | sed -n '2s/[^A-Za-z-]//gp')" || s=""
  fi
  if [ -z "$s" ]; then s="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"; fi
  case "$s" in
    de*) SPRACHE=de ;;
    ""|C|C.*|POSIX) SPRACHE=de; SPRACHE_BEKANNT=0 ;;
    *) SPRACHE=en ;;
  esac
  export GENUT_SPRACHE="$SPRACHE"
}
sprache_bestimmen "$@"

hilfe() {
  if [ "$SPRACHE" = en ]; then
    cat <<'EOF'
genUt – setup for macOS and Linux

  ./setup.sh                              set up genUt; you choose the AI in genUt afterwards
  ./setup.sh --nur claude|gemini|lokal    set up only this AI in the terminal (lokal = local)
  ./setup.sh --nur verknuepfung           only create the entry “genUt” in the app search or in Applications
  ./setup.sh --ohne-verknuepfung          do not create an entry in the system
  ./setup.sh --standard claude|gemini|lokal
                                          choose the default AI for new projects
  ./setup.sh --lokal-modell gemma3:4b     download a local model without asking
  ./setup.sh --ja                         answer questions about Python and Node.js with “yes”
                                          (installs Claude or Ollama only together with
                                          --nur claude, --nur lokal or --lokal-modell)
  ./setup.sh --sprache de|en              language of the setup and of a new genUt (otherwise as in the system)
  ./setup.sh --version claude             outdated, only a suggestion for the default AI
  ./setup.sh --gui                        for the graphical installer: line protocol instead of text, answers through stdin,
                                          no AI steps (you set up the AI in genUt)
  ./setup.sh --hilfe                      this help

Without a terminal (e.g. in tests) the setup asks nothing and only sets up what is given:
GEMINI_API_KEY=… as an environment variable, --lokal-modell, --standard.
EOF
    return 0
  fi
  cat <<'EOF'
genUt – Einrichtung für macOS und Linux

  ./setup.sh                              genUt einrichten; die KI wählst du danach in genUt
  ./setup.sh --nur claude|gemini|lokal    nur diese KI im Terminal einrichten
  ./setup.sh --nur verknuepfung           nur den Eintrag „genUt“ in der App-Suche bzw. in Programme anlegen
  ./setup.sh --ohne-verknuepfung          keinen Eintrag im System anlegen
  ./setup.sh --standard claude|gemini|lokal
                                          Standard-KI für neue Projekte vorgeben
  ./setup.sh --lokal-modell gemma3:4b     lokales Modell ohne Rückfrage laden
  ./setup.sh --ja                         Rückfragen zu Python und Node.js mit „ja“ beantworten
                                          (installiert Claude oder Ollama nur zusammen mit
                                          --nur claude, --nur lokal oder --lokal-modell)
  ./setup.sh --sprache de|en              Sprache des Setups und eines neuen genUt (sonst wie das System)
  ./setup.sh --version claude             alt, nur Vorschlag für die Standard-KI
  ./setup.sh --gui                        für den grafischen Installer: Zeilenprotokoll statt Text, Antworten über stdin,
                                          keine KI-Schritte (die KI richtet man in genUt ein)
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
schritt(){ zeitmarke "$1"; if [ "$GUI" = 1 ]; then proto SCHRITT "$1" "$2"; else titel "$2"; fi; }   # schritt <kennung> <Titel>
ZEIT_SCHRITT=""; ZEIT_BEGINN=0
zeitmarke() {   # Dauer je Schritt in Sekunden → .werkzeuge/setup-zeiten.txt, zum Vergleichen und für die Fehlersuche
  if [ -d "$WURZEL/.werkzeuge" ]; then
    if [ -n "$ZEIT_SCHRITT" ]; then printf '%s\t%s\n' "$ZEIT_SCHRITT" "$((SECONDS - ZEIT_BEGINN))"; fi >> "$WURZEL/.werkzeuge/setup-zeiten.txt" 2>/dev/null || true
  fi
  ZEIT_SCHRITT="$1"; ZEIT_BEGINN=$SECONDS
}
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
proto() {  # proto <EREIGNIS> <feld…>
  local aus="$1" f; shift
  for f in "$@"; do
    f="${f//$'\t'/ }"; f="${f//$'\n'/ }"; f="${f//$'\r'/ }"
    # Verweise auf das Terminal helfen im Fenster nicht
    f="${f/ oder .\/setup.sh --*/}"; f="${f/ or .\/setup.sh --*/}"
    aus="$aus"$'\t'"$f"
  done
  printf '%s\n' "$aus" >&4
}

protokoll_start() {
  exec 3<&0 4>&1 </dev/null
  B=""; G=""; Y=""; R=""; C=""; N=""
  trap protokoll_ende EXIT
  trap 'ENDE_TEXT="$(L "Abgebrochen" "Cancelled")"; exit 130' INT TERM HUP
  proto PROTO 1
}

protokoll_ende() {
  local code=$?
  trap - EXIT
  if [ "$code" != 0 ]; then venv_zurueck; fi
  if [ "$code" = 0 ]; then ENDE_TEXT="${ENDE_TEXT:-$(L "genUt ist eingerichtet" "genUt is set up")}"
  else ENDE_TEXT="${ENDE_TEXT:-$(L "Unerwarteter Fehler beim Einrichten (Code ${code})" "Unexpected error while setting up (code ${code})")}"; fi
  proto ENDE "$code" "$ENDE_TEXT"
  exit "$code"
}

# Beim Einsetzen des mitgebrachten Python wartet die alte Umgebung in .werkzeuge/venv-vorher (installer: tausch.go kennt den Ort auch)
venv_zurueck() {
  if [ -d "$WURZEL/.werkzeuge/venv-vorher" ]; then rm -rf "$WURZEL/.venv" && mv "$WURZEL/.werkzeuge/venv-vorher" "$WURZEL/.venv"; fi 2>/dev/null || true
}

ANTWORT=""
antwort_lesen() {  # nächste Zeile des Installers → ANTWORT; hat er stdin geschlossen, endet das Setup mit 130
  ANTWORT=""
  if ! IFS= read -r ANTWORT <&3; then ENDE_TEXT="$(L "Abgebrochen" "Cancelled")"; exit 130; fi
  ANTWORT="${ANTWORT%$'\r'}"
}

mitschreiben() {  # Ausgabe eines Programms: im Protokoll als LOG (ohne Farben, höchstens 300 Zeichen), sonst unverändert
  local z
  if [ "$GUI" = 0 ]; then cat; return 0; fi
  tr '\r' '\n' | while IFS= read -r z || [ -n "$z" ]; do
    z="$(printf '%s' "$z" | LC_ALL=C sed -e $'s/\033\\[[0-9;?]*[A-Za-z]//g' | LC_ALL=C tr -d '\000-\010\013-\037')"
    [ -n "$z" ] || continue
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
  if [ $# -lt 3 ]; then warn "$(L "Manifest: Eintrag unvollständig, übersprungen." "Manifest: incomplete entry, skipped.")"; return 0; fi
  neu="eintrag"
  for f in "$@"; do
    case "$f" in
      ""|*"$tab"*|*$'\n'*|*$'\r'*) warn "$(L "Manifest: Eintrag mit leerem Feld, Tab oder Zeilenumbruch übersprungen (${1} ${2})." "Manifest: skipped an entry with an empty field, tab or line break (${1} ${2}).")"; return 0 ;;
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
      warn "$(L "Manifest: unbekanntes Format (${fmt}), nichts geschrieben." "Manifest: unknown format (${fmt}), nothing written.")"
      return 0
    fi
  fi
  ver="$(sed -n 's/^version *= *"\([^"]*\)".*/\1/p' "$WURZEL/pyproject.toml" 2>/dev/null | head -n 1)" || ver=""
  if [ -z "$ver" ]; then ver="unbekannt"; fi
  if ! mkdir -p "$WURZEL/.werkzeuge" 2>/dev/null; then warn "$(L "Manifest: Ordner .werkzeuge nicht anlegbar." "Manifest: the folder .werkzeuge cannot be created.")"; return 0; fi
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
  warn "$(L "Manifest: .werkzeuge/installation.tsv ließ sich nicht schreiben." "Manifest: .werkzeuge/installation.tsv could not be written.")"
  return 0
}

# ---------------------------------------------------------------- Schalter
NUR=""; STANDARD=""; LOKAL_MODELL=""; ALT_VERSION=""; ALT_VORSCHLAG=""; JA=0; OHNE_VERKNUEPFUNG=0
wert() { [ $# -ge 2 ] && [ -n "$2" ] || abbruch "$(L "$1 braucht einen Wert (Hilfe: ./setup.sh --hilfe)" "$1 needs a value (help: ./setup.sh --hilfe)")"; }
sprache_pruefen() { case "$1" in de|en) ;; *) abbruch "$(L "--sprache kennt de und en (nicht „${1}“)" "--sprache accepts de and en (not “${1}”)")" ;; esac; }
while [ $# -gt 0 ]; do
  case "$1" in
    --nur) wert "$@"; NUR="$2"; shift 2 ;;
    --nur=*) NUR="${1#*=}"; shift ;;
    --standard) wert "$@"; STANDARD="$2"; shift 2 ;;
    --standard=*) STANDARD="${1#*=}"; shift ;;
    --lokal-modell) wert "$@"; LOKAL_MODELL="$2"; shift 2 ;;
    --lokal-modell=*) LOKAL_MODELL="${1#*=}"; shift ;;
    --sprache) wert "$@"; sprache_pruefen "$2"; shift 2 ;;
    --sprache=*) sprache_pruefen "${1#*=}"; shift ;;
    --version) wert "$@"; ALT_VERSION="$2"; shift 2 ;;
    --version=*) ALT_VERSION="${1#*=}"; shift ;;
    --ohne-verknuepfung) OHNE_VERKNUEPFUNG=1; shift ;;
    -y|--ja|--yes) JA=1; shift ;;
    --gui) if [ "$GUI" = 0 ]; then GUI=1; protokoll_start; fi; shift ;;
    -h|--help|--hilfe) hilfe; exit 0 ;;
    *) abbruch "$(L "Unbekannte Option: $1 (Hilfe: ./setup.sh --hilfe)" "Unknown option: $1 (help: ./setup.sh --hilfe)")" ;;
  esac
done

# claude | gemini | lokal (auch die internen Namen) → Name in config.toml
ki_name() { case "$1" in claude|claude_code) echo claude_code ;; gemini) echo gemini ;; lokal|ollama) echo ollama ;; *) echo "" ;; esac; }
ki_titel() { case "$1" in claude_code) echo Claude ;; gemini) echo Gemini ;; ollama) echo "$(L "Lokal" "Local")" ;; *) echo "$1" ;; esac; }

case "$NUR" in ""|claude|gemini|lokal|verknuepfung) ;; *) abbruch "$(L "--nur kennt claude, gemini, lokal und verknuepfung (nicht „${NUR}“)" "--nur accepts claude, gemini, lokal and verknuepfung (not “${NUR}”)")" ;; esac
if [ -n "$STANDARD" ]; then
  [ -n "$(ki_name "$STANDARD")" ] || abbruch "$(L "--standard kennt claude, gemini und lokal (nicht „${STANDARD}“)" "--standard accepts claude, gemini and lokal (not “${STANDARD}”)")"
  STANDARD="$(ki_name "$STANDARD")"
fi
case "$LOKAL_MODELL" in *[!A-Za-z0-9._:/-]*) abbruch "$(L "Ungültiger Modellname „${LOKAL_MODELL}“" "Invalid model name “${LOKAL_MODELL}”")" ;; esac
if [ "$GUI" = 1 ] && [ -n "$STANDARD$LOKAL_MODELL${NUR#verknuepfung}" ]; then abbruch "$(L "--gui richtet keine KI ein, das geht in genUt." "--gui does not set up an AI, you do that in genUt.")"; fi
if [ -n "$ALT_VERSION" ]; then
  if [ -z "$(ki_name "$ALT_VERSION")" ]; then
    warn "$(L "--version gibt es nicht mehr, es gibt nur noch ein genUt mit allen KIs. „${ALT_VERSION}“ wird ignoriert." "--version no longer exists, there is only one genUt with all AIs. “${ALT_VERSION}” is ignored.")"
  elif [ -n "$STANDARD" ]; then
    warn "$(L "--version ist veraltet und wird neben --standard ignoriert." "--version is outdated and ignored next to --standard.")"
  else
    ALT_VORSCHLAG="$(ki_name "$ALT_VERSION")"
    warn "$(L "--version ist veraltet: „${ALT_VERSION}“ gilt nur noch als Vorschlag für die Standard-KI." "--version is outdated: “${ALT_VERSION}” only counts as a suggestion for the default AI.")"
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
  if [ "$vorgabe" = j ]; then read -r -p "$1 $(L "[J/n]" "[Y/n]") " a < /dev/tty || a=""
  else read -r -p "$1 $(L "[j/N]" "[y/N]") " a < /dev/tty || a=""; fi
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
  if [ "$JA" = 1 ] && explizit "$2"; then info "$(L "$1 – ja (--ja)" "$1 – yes (--ja)")"; return 0; fi
  return 1
}

laden() {  # laden URL → stdout, auch bei Umleitungen nur über https
  if command -v curl >/dev/null 2>&1; then curl -fsSL --proto '=https' --proto-redir '=https' "$1"
  elif command -v wget >/dev/null 2>&1; then wget -qO- "$1"
  else abbruch "$(L "Weder curl noch wget gefunden – bitte eines davon installieren." "Found neither curl nor wget – please install one of them.")"; fi
}

browser_oeffnen() {
  if [ "$GUI" = 1 ]; then proto BROWSER "$1"; return 0; fi
  if [ "$OS" = Darwin ]; then open "$1" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 || true; fi
}

OS="$(uname -s)"
case "$OS" in Darwin) OSNAME="macOS" ;; Linux) OSNAME="Linux" ;; *) abbruch "$(L "Dieses Skript ist für macOS und Linux. Unter Windows: setup.bat" "This script is for macOS and Linux. On Windows: setup.bat")" ;; esac
case "$(uname -m)" in x86_64|amd64) ARCH="x64" ;; arm64|aarch64) ARCH="arm64" ;; *) ARCH="" ;; esac

# laden_geprueft NAME DATEI: die feste Fassung aus installer/downloads.txt. Ohne passende Prüfsumme bleibt keine Datei liegen.
FASSUNG=""; F_SUMME=""; F_URL=""
fassung() {  # fassung NAME → FASSUNG, F_SUMME, F_URL
  local system=linux n s
  if [ "$OS" = Darwin ]; then system=macos; fi
  while read -r n s FASSUNG F_SUMME F_URL; do
    if [ "$n $s" = "$1 $system-$ARCH" ]; then return 0; fi
  done < installer/downloads.txt
  FASSUNG=""; return 1
}
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum < "$1"
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 < "$1"
  else openssl dgst -sha256 -r < "$1"; fi | cut -d ' ' -f 1
}
laden_geprueft() {
  fassung "$1" || return 1
  rm -f "$2"
  if ! laden "$F_URL" > "$2"; then rm -f "$2"; warn "$(L "Download fehlgeschlagen." "Download failed.")"; return 1; fi
  if [ "$(sha256 "$2")" = "$F_SUMME" ]; then return 0; fi
  rm -f "$2"
  warn "$(L "Die heruntergeladene Datei ist beschädigt oder verändert (Prüfsumme stimmt nicht): $F_URL" "The downloaded file is damaged or has been changed (checksum does not match): $F_URL")"
  return 1
}
skript_ausfuehren() {  # skript_ausfuehren URL SHELL: Installer der Anbieter erst ganz laden, dann starten
  local skript code=0
  skript="$(mktemp)" || return 1
  if laden "$1" > "$skript"; then "$2" "$skript" </dev/null || code=$?; else code=1; fi
  rm -f "$skript"
  return "$code"
}

if [ "$GUI" = 1 ]; then proto SCHRITT umgebung "$(L "Umgebung prüfen" "Checking the system")"; else printf '%s%s%s\n' "$B" "$(L "genUt – Einrichtung (${OSNAME})" "genUt – setup (${OSNAME})")" "$N"; fi

# ---------------------------------------------------------------- Version (versionen/AKTIV)
AKTIV=""
if [ -f versionen/AKTIV ]; then AKTIV="$(head -n 1 versionen/AKTIV | tr -d '[:space:]')"; fi
if [ "$AKTIV" = schule ]; then
  info "$(L "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt." "The school version runs as a Docker image on a server operated by an administrator.")"
  info "$(L "Dieses Setup richtet sie nicht ein. Anleitung: docs/schule/" "This setup does not install it. Instructions: docs/schule/")"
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
  done > "$WURZEL/.werkzeuge/fenster/pfad.txt" || warn "$(L "pfad.txt ließ sich nicht schreiben." "pfad.txt could not be written.")"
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
  local start="start.sh"
  if [ "$OS" = Darwin ]; then start="start.command"; fi
  if [ "$INTERAKTIV" = 1 ] && frage "$(L "Es gibt schon einen Eintrag „$2“ ($1), der nicht von dieser Installation stammt. Bei „Nein“ bleibt er, wie er ist, und dieses genUt startest du mit ${start} in seinem Ordner. Ersetzen?" "There is already an entry “$2” ($1) that does not come from this installation. If you choose “No”, it stays as it is and you start this genUt with ${start} in its folder. Replace it?")" n verknuepfungen_ersetzen; then return 0; fi
  warn "$(L "Eintrag nicht angelegt: $1 gibt es schon und stammt nicht von dieser Installation." "Entry not created: $1 already exists and does not come from this installation.")"
  return 1
}

desktop_datei() {  # desktop_datei <anzeigename> <app-id> <symbol>
  local py
  py="$(desktop_exec "$PYBIN")"
  cat <<EOF
[Desktop Entry]
Type=Application
Name=$1
GenericName=$(L "Lernseiten-Generator" "Study page generator")
Comment=$(L "Aus Mitschriften werden Lernseiten" "Turns your notes into study pages")
Exec="$py" -m genut fenster
Path=$(desktop_text "$WURZEL")
Icon=$(desktop_text "$WURZEL")/ui/symbol/$3-256.png
Terminal=false
StartupNotify=true
StartupWMClass=$2
Categories=Education;
Keywords=$(L "genut;genUt;lernen;lernseite;" "genut;genUt;learn;study;notes;")
Actions=beenden;

[Desktop Action beenden]
Name=$(L "genUt beenden" "Quit genUt")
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
    warn "$(L "Eintrag nicht angelegt: ${ziel} ließ sich nicht schreiben." "Entry not created: ${ziel} could not be written.")"
    return 1
  fi
  manifest_eintrag startmenue genut "$ziel"
  if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$ordner" >/dev/null 2>&1 || true; fi
  EINTRAG_ORT="$(L "in der App-Suche" "in the app search")"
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
    warn "$(L "Eintrag nicht angelegt: ${APP} ließ sich nicht schreiben." "Entry not created: ${APP} could not be written.")"
    return 1
  fi
  touch "$APP" 2>/dev/null || true
  EINTRAG_ORT="$(L "in Programme" "in Applications") ($(printf '%s' "$(dirname "$APP")" | sed "s|^$HOME/|~/|"))"
}

eintrag_macos() {  # eintrag_macos <anzeigename> <app-id> <symbol>
  local ziel="$HOME/Applications/$1.app" neu="$HOME/Applications/.$2.neu"
  if [ -n "$APP" ]; then paket_macos "$@"; return; fi
  if [ -f "$ziel/Contents/Resources/genut/pyproject.toml" ]; then   # nie überschreiben: Darin steckt ein ganzes genUt
    warn "$(L "Eintrag nicht angelegt: ${ziel} ist schon ein vollständiges genUt." "Entry not created: ${ziel} is already a complete genUt.")"
    return 1
  fi
  eintrag_erlaubt "$ziel" "$1" || return 1
  if ! { rm -rf "$neu" && mkdir -p "$neu/Contents/MacOS" "$neu/Contents/Resources" \
      && info_plist "$1" "$2" > "$neu/Contents/Info.plist" \
      && mac_starter > "$neu/Contents/MacOS/genut" && chmod 755 "$neu/Contents/MacOS/genut" \
      && cp "$WURZEL/ui/symbol/$3.icns" "$neu/Contents/Resources/genut.icns" \
      && rm -rf "$ziel" && mv "$neu" "$ziel"; } 2>/dev/null; then
    rm -rf "$neu" 2>/dev/null || true
    warn "$(L "Eintrag nicht angelegt: ${ziel} ließ sich nicht schreiben." "Entry not created: ${ziel} could not be written.")"
    return 1
  fi
  touch "$ziel" 2>/dev/null || true   # der Finder liest das Symbol neu
  manifest_eintrag startmenue genut "$ziel"
  EINTRAG_ORT="$(L "in Programme (~/Applications)" "in Applications (~/Applications)")"
}

verknuepfungen() {
  local angaben="" name="" kennung="" symbol="" browser=""
  if [ "$OHNE_VERKNUEPFUNG" = 1 ] && [ -z "$APP" ]; then return 0; fi   # ohne Starter wäre die App kaputt
  if [ -n "$NUR" ] && [ "$NUR" != verknuepfung ]; then return 0; fi
  schritt verknuepfungen "$(L "Verknüpfungen" "Shortcuts")"
  if ist_git; then
    info "$(L "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung). Starten mit ./start.sh." "No entries in the system: this folder is a Git working folder (development). Start it with ./start.sh.")"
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
    warn "$(L "Keine Einträge im System: Das App-Fenster fehlt in dieser Version. Starten mit ./start.sh." "No entries in the system: the app window is missing in this version. Start it with ./start.sh.")"
    return 0
  fi
  pfad_datei_schreiben
  if [ -z "$browser" ]; then
    warn "$(L "genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung. Ohne sie öffnet sich genUt als Tab im normalen Browser." "genUt needs Chrome or Edge for its own window and for speech recognition in the oral exam. Without them genUt opens as a tab in your normal browser.")"
    if [ "$INTERAKTIV" = 1 ] && frage "$(L "Download-Seite jetzt öffnen?" "Open the download page now?")" "$(if [ "$GUI" = 1 ]; then echo n; else echo j; fi)" browser_laden; then
      browser_oeffnen https://www.google.com/chrome/
    fi
  fi
  if [ "$OS" = Darwin ]; then eintrag_macos "$name" "$kennung" "$symbol" || return 0
  else eintrag_linux "$name" "$kennung" "$symbol" || return 0; fi
  EINTRAG_DA=1
  EINTRAG_NAME="$name"
  ok "$(L "Eingerichtet: ${name} ${EINTRAG_ORT}" "Set up: ${name} ${EINTRAG_ORT}")"
}

abschluss() {   # wie man startet und entfernt, zeigt im Protokoll-Modus der Installer selbst
  if [ "$GUI" = 1 ]; then :
  elif [ "$EINTRAG_DA" = 1 ]; then
    echo "$(L "Starten:  ${EINTRAG_NAME} ${EINTRAG_ORT} – öffnet ein eigenes Fenster, Fenster zu = genUt beendet." "Start:    ${EINTRAG_NAME} ${EINTRAG_ORT} – opens its own window, closing the window quits genUt.")"
    echo "$(L "          ./start.sh für die Fehlersuche (mit sichtbarer Ausgabe)" "          ./start.sh for troubleshooting (with visible output)")"
  else
    echo "$(L "Starten:  ./start.sh   – dann öffnet sich genUt im Browser." "Start:    ./start.sh   – genUt then opens in your browser.")"
  fi
  if [ "$GUI" = 0 ]; then echo "$(L "Entfernen: ./deinstallieren.sh" "Remove:   ./deinstallieren.sh")"; fi
  if [ "$EINTRAG_DA" = 1 ] && [ "$INTERAKTIV" = 1 ] && frage "$(L "genUt jetzt starten?" "Start genUt now?")" j jetzt_starten; then
    # ohne GENUT_SPRACHE: Sie ginge dem Umschalter in den Einstellungen vor
    (unset GENUT_SPRACHE; nohup "$PYBIN" -m genut fenster </dev/null >/dev/null 2>&1 3<&- 4>&- &)
  fi
}

# --nur verknuepfung: nichts installieren, nur die Einträge
if [ "$NUR" = verknuepfung ]; then
  if ! "$PYBIN" -c 'import genut' >/dev/null 2>&1; then abbruch "$(L "genUt ist noch nicht eingerichtet. Zuerst: ./setup.sh" "genUt is not set up yet. First run: ./setup.sh")"; fi
  if [ -x .werkzeuge/node/bin/node ]; then NODE_BIN="$WURZEL/.werkzeuge/node/bin"
  elif command -v node >/dev/null 2>&1; then NODE_BIN="$(dirname "$(command -v node)")"; fi
  pfad_extra_bestimmen
  verknuepfungen
  if [ "$GUI" = 1 ]; then schritt fertig "$(L "Fertig" "Done")"; else echo; fi
  abschluss
  exit 0
fi

# ---------------------------------------------------------------- Python
schritt python "Python"
py_taugt() { "$1" -I genut/pakete_stand.py taugt >/dev/null 2>&1; }   # 3.11 oder neuer, und alle Pakete gibt es dafür fertig
venv_ok() { [ -x .venv/bin/python ] && py_taugt .venv/bin/python; }

EIGENES_UV="$WURZEL/.werkzeuge/uv/uv"
uv_finden() {
  if [ -x "$EIGENES_UV" ]; then echo "$EIGENES_UV"; return; fi
  if command -v uv >/dev/null 2>&1; then command -v uv; return; fi
  for k in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do [ -x "$k" ] && { echo "$k"; return; }; done
  return 1
}
uv_holen() {  # nach .werkzeuge/uv; auch das Python darüber bleibt im genUt-Ordner
  rm -rf .werkzeuge/uv; mkdir -p .werkzeuge/uv
  laden_geprueft uv .werkzeuge/uv/uv.tar.gz && tar -xzf .werkzeuge/uv/uv.tar.gz -C .werkzeuge/uv --strip-components 1 && rm -f .werkzeuge/uv/uv.tar.gz && [ -x "$EIGENES_UV" ]
}
uv_starten() {
  if [ "$UV" = "$EIGENES_UV" ]; then UV_PYTHON_INSTALL_DIR="$WURZEL/.werkzeuge/python" UV_NO_CACHE=1 "$UV" "$@"; else "$UV" "$@"; fi
}

mkdir -p .werkzeuge
: > .werkzeuge/setup-zeiten.txt
# Bei einem Update sind meist noch alle Pakete da (genut/pakete_stand.py): dann kein pip install
pakete_passen() { .venv/bin/python -m genut.pakete_stand pruefen >/dev/null 2>&1; }
pakete_merken() { .venv/bin/python -m genut.pakete_stand merken >/dev/null 2>&1 || true; }

# Der Komplett-Installer legt Python samt Paketen und Node.js nach .werkzeuge/mitgebracht (installer/laufzeit.py). Passt
# es zu diesem Rechner, wird es zur .venv; sonst gilt der Weg über pip. Die alte .venv bleibt bis zum Schluss liegen.
MIT=".werkzeuge/mitgebracht"
umgebung_einsetzen() {
  [ -x "$MIT/umgebung/bin/python" ] || return 1
  if ! "$MIT/umgebung/bin/python" -m genut.pakete_stand mitgebracht > .werkzeuge/mitgebracht.log 2>&1; then
    warn "$(L "Das mitgelieferte Python läuft hier nicht. Python und Pakete werden stattdessen geladen." "The included Python does not run here. Python and the packages will be downloaded instead.")"
    mitschreiben < .werkzeuge/mitgebracht.log
    return 1
  fi
  if [ -e .venv ]; then rm -rf .werkzeuge/venv-vorher; mv .venv .werkzeuge/venv-vorher || return 1; fi
  if mv "$MIT/umgebung" .venv && venv_ok; then pakete_merken; return 0; fi
  venv_zurueck
  return 1
}
if [ -d .werkzeuge/venv-vorher ]; then   # Rest eines abgeschossenen Laufs
  if venv_ok && pakete_passen; then rm -rf .werkzeuge/venv-vorher; else venv_zurueck; fi
fi

if venv_ok && pakete_passen; then
  ok "$(L "Python-Umgebung .venv ist schon da ($(.venv/bin/python --version))" "The Python environment .venv is already there ($(.venv/bin/python --version))")"
elif [ -d "$MIT/umgebung" ] && umgebung_einsetzen; then
  fortschritt - "$(L "Python wird vorbereitet" "Preparing Python")"
  .venv/bin/python -m compileall -q -j 0 .venv/lib genut >/dev/null 2>&1 || true   # sonst dauert der erste Start
  ok "$(L "Python eingerichtet ($(.venv/bin/python --version))" "Python set up ($(.venv/bin/python --version))")"
elif venv_ok; then
  ok "$(L "Python-Umgebung .venv ist schon da ($(.venv/bin/python --version))" "The Python environment .venv is already there ($(.venv/bin/python --version))")"
else
  rm -rf .venv
  PY=""
  for k in python3 python3.15 python3.14 python3.13 python3.12 python3.11; do
    if command -v "$k" >/dev/null 2>&1 && py_taugt "$k"; then PY="$(command -v "$k")"; break; fi
  done
  if [ -n "$PY" ] && "$PY" -m venv .venv >/dev/null 2>&1 && venv_ok; then
    ok "$(L "Python-Umgebung mit $("$PY" --version) angelegt" "Python environment created with $("$PY" --version)")"
  else
    rm -rf .venv
    if [ -n "$PY" ]; then warn "$(L "$PY kann keine Umgebung anlegen (unter Debian/Ubuntu fehlt oft python3-venv)." "$PY cannot create an environment (on Debian/Ubuntu python3-venv is often missing).")"
    else warn "$(L "Kein passendes Python gefunden (3.11 bis 3.15)." "No suitable Python found (3.11 to 3.15).")"; fi
    UV="$(uv_finden || true)"
    if [ -z "$UV" ]; then
      frage "$(L "Python in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 50 MB)?" "Download Python into the genUt folder (no administrator rights needed, about 50 MB)?")" j py_holen \
        || abbruch "$(L "Ohne Python geht es nicht. Installiere Python 3.11+ von https://www.python.org und starte das Setup neu." "It does not work without Python. Install Python 3.11+ from https://www.python.org and start the setup again.")"
      uv_holen || abbruch "$(L "Python ließ sich nicht herunterladen. Prüfe dein Internet und starte das Setup neu." "Python could not be downloaded. Check your internet and start the setup again.")"
      UV="$EIGENES_UV"
    fi
    info "$(L "Lade Python 3.12 und lege .venv an …" "Downloading Python 3.12 and creating .venv …")"
    fortschritt - "$(L "Python wird geladen" "Downloading Python")"
    uv_starten venv --python 3.12 .venv >/dev/null 2>&1 || abbruch "$(L "uv konnte keine Python-Umgebung anlegen." "uv could not create a Python environment.")"
    venv_ok || abbruch "$(L "Die Python-Umgebung funktioniert nicht." "The Python environment does not work.")"
    ok "$(L "Python-Umgebung mit $(.venv/bin/python --version) angelegt" "Python environment created with $(.venv/bin/python --version)")"
  fi
fi

if { [ -n "$NUR" ] && .venv/bin/python -c 'import genut' >/dev/null 2>&1; } || pakete_passen; then
  ok "$(L "Python-Pakete sind schon installiert" "Python packages are already installed")"
else
  if [ "$GUI" = 1 ]; then schritt pakete "$(L "Pakete installieren" "Installing packages")"; fi
  info "$(L "Installiere die Python-Pakete (beim ersten Mal ein paar Minuten) …" "Installing the Python packages (a few minutes the first time) …")"
  fortschritt - "$(L "Python-Pakete werden installiert (beim ersten Mal ein paar Minuten)" "Installing Python packages (a few minutes the first time)")"
  # Nur die festen Fassungen mit Prüfsumme. uv ist beim ersten Mal rund 40 % schneller als pip (017 R8), wird dafür aber nicht eigens geladen
  UV="$(uv_finden || true)"
  if [ -n "$UV" ] && uv_starten pip install --require-hashes --only-binary :all: --no-deps --compile-bytecode --python .venv/bin/python -r installer/pakete.txt > .werkzeuge/pip.log 2>&1; then :
  else
    if [ -n "$UV" ]; then
      tail -n 25 .werkzeuge/pip.log | mitschreiben
      .venv/bin/python -m pip --version >/dev/null 2>&1 || .venv/bin/python -m ensurepip >/dev/null 2>&1 || true
    fi
    .venv/bin/python -m pip install --disable-pip-version-check --require-hashes --only-binary :all: --no-deps -r installer/pakete.txt > .werkzeuge/pip.log 2>&1 \
      || { tail -n 25 .werkzeuge/pip.log | mitschreiben; abbruch "$(L "pip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge/pip.log)." "pip install failed (full log: .werkzeuge/pip.log).")"; }
  fi
  .venv/bin/python -m genut.pakete_stand eintragen || abbruch "$(L "genUt ließ sich nicht in die Python-Umgebung eintragen." "genUt could not be added to the Python environment.")"
  pakete_merken
  ok "$(L "Python-Pakete installiert" "Python packages installed")"
fi

# ---------------------------------------------------------------- Node.js
schritt node "Node.js"
NODE_OK='process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)'
if [ -x "$MIT/node/bin/node" ] && "$MIT/node/bin/node" -e "$NODE_OK" 2>/dev/null; then
  rm -rf .werkzeuge/node; mv "$MIT/node" .werkzeuge/node
fi
if [ -x .werkzeuge/node/bin/node ] && .werkzeuge/node/bin/node --version >/dev/null 2>&1; then
  NODE_BIN="$WURZEL/.werkzeuge/node/bin"
elif command -v node >/dev/null 2>&1 && node -e "$NODE_OK" 2>/dev/null; then
  NODE_BIN="$(dirname "$(command -v node)")"
else
  if command -v node >/dev/null 2>&1; then warn "$(L "Node.js $(node --version) ist zu alt (mindestens 20)." "Node.js $(node --version) is too old (at least 20 needed).")"; else warn "$(L "Node.js fehlt." "Node.js is missing.")"; fi
  [ -n "$ARCH" ] || abbruch "$(L "Unbekannte Prozessorarchitektur – bitte Node.js 20+ von https://nodejs.org installieren." "Unknown processor architecture – please install Node.js 20+ from https://nodejs.org.")"
  frage "$(L "Node.js in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 50 MB)?" "Download Node.js into the genUt folder (no administrator rights needed, about 50 MB)?")" j node_holen \
    || abbruch "$(L "Ohne Node.js geht es nicht. Installiere es von https://nodejs.org und starte das Setup neu." "It does not work without Node.js. Install it from https://nodejs.org and start the setup again.")"
  # zwei feste Fassungen: Startet die neue auf diesem System nicht (z. B. fehlende libatomic), kommt die ältere dran
  GELADEN=0
  for NODE_NAME in node node-alt; do
    fassung "$NODE_NAME" || continue
    info "$(L "Lade Node.js $FASSUNG …" "Downloading Node.js $FASSUNG …")"
    fortschritt - "$(L "Node.js wird geladen" "Downloading Node.js")"
    laden_geprueft "$NODE_NAME" .werkzeuge/node.tar.gz || continue
    GELADEN=1
    rm -rf .werkzeuge/node; mkdir -p .werkzeuge/node
    tar -xzf .werkzeuge/node.tar.gz -C .werkzeuge/node --strip-components 1 || true
    rm -f .werkzeuge/node.tar.gz
    if .werkzeuge/node/bin/node --version >/dev/null 2>&1; then NODE_BIN="$WURZEL/.werkzeuge/node/bin"; break; fi
    warn "$(L "Node.js $FASSUNG startet auf diesem System nicht." "Node.js $FASSUNG does not start on this system.")"
    rm -rf .werkzeuge/node
  done
  [ -n "$NODE_BIN" ] || [ "$GELADEN" = 1 ] || abbruch "$(L "Node.js ließ sich nicht herunterladen. Prüfe dein Internet und starte das Setup neu." "Node.js could not be downloaded. Check your internet and start the setup again.")"
  [ -n "$NODE_BIN" ] || abbruch "$(L "Keine Node.js-Version läuft hier. Bitte Node.js 20+ über die Paketverwaltung installieren (z. B. sudo apt install nodejs)." "No Node.js version runs here. Please install Node.js 20+ with your package manager (e.g. sudo apt install nodejs).")"
fi
ok "Node.js $("$NODE_BIN/node" --version)"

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
  if [ -z "$ZU" ]; then ZU=problem; UR="$(L "Prüfung fehlgeschlagen" "The check failed")"; AK=""; BE=""; fi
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
schritt config "$(L "Konfiguration" "Configuration")"
VORLAGE=genut
case "$AKTIV" in
  ""|genut) ;;
  claude|gemini|lokal) info "$(L "versionen/AKTIV nennt die alte Version „${AKTIV}“ – es gibt nur noch genUt mit allen KIs." "versionen/AKTIV names the old version “${AKTIV}” – there is only genUt with all AIs now.")" ;;
  *) if [ -f "versionen/$AKTIV.toml" ]; then VORLAGE="$AKTIV"; else warn "$(L "versionen/$AKTIV.toml fehlt – nehme versionen/genut.toml." "versionen/$AKTIV.toml is missing – using versionen/genut.toml.")"; fi ;;
esac
CONFIG_NEU=0
mkdir -p "$DATEN" || abbruch "$(L "Der Ordner $DATEN lässt sich nicht anlegen." "The folder $DATEN cannot be created.")"
if [ -n "$APP" ] && [ "$(head -n 1 "$DATEN/LIESMICH.txt" 2>/dev/null | tr -d '\r')" = genut-deinstalliert ]; then rm -f "$DATEN/LIESMICH.txt"; fi
if [ ! -f "$DATEN/config.toml" ]; then
  [ -f "versionen/$VORLAGE.toml" ] || abbruch "$(L "versionen/$VORLAGE.toml fehlt (ist das der genUt-Ordner?)" "versionen/$VORLAGE.toml is missing (is this the genUt folder?)")"
  cp "versionen/$VORLAGE.toml" "$DATEN/config.toml"
  CONFIG_NEU=1
  ok "$(L "config.toml angelegt (Vorlage: versionen/$VORLAGE.toml)" "config.toml created (template: versionen/$VORLAGE.toml)")"
elif [ "$KI_DA" = 1 ]; then
  # vorhandene Datei: nur fehlende KIs in [modell] auswahl ergänzen (vorher config.toml.bak), sonst nichts ändern
  if MELDUNG="$(ki auswahl-ergaenzen 2>&1)"; then
    case "$MELDUNG" in *ergänzt:*|"Added to the menu:"*) ok "$(L "$MELDUNG (Sicherung: config.toml.bak)" "$MELDUNG (backup: config.toml.bak)")" ;; *) ok "$(L "config.toml ist schon da ($MELDUNG)" "config.toml is already there ($MELDUNG)")" ;; esac
  else
    warn "$(L "config.toml ließ sich nicht ergänzen: $MELDUNG" "config.toml could not be extended: $MELDUNG")"
  fi
else
  ok "$(L "config.toml ist schon da" "config.toml is already there")"
fi
# Sprache der App: neu wie hier, eine ältere Installation bleibt deutsch. Unbekannt: die App fragt den Browser
"$PYBIN" -c 'import sys; from genut.config import sprache_vom_setup; sprache_vom_setup(sys.argv[1])' \
  "$(if [ "$SPRACHE_BEKANNT" = 1 ]; then echo "$SPRACHE"; fi)" >/dev/null 2>&1 || true

# ---------------------------------------------------------------- Claude
claude_pfad_eintragen() {  # liegt die CLI nicht im Suchpfad, kommt ihr voller Pfad in config.toml
  if [ -n "$BE" ] && ! command -v claude >/dev/null 2>&1; then
    if ki setzen claude_code.befehl "$BE" >/dev/null; then notiz "$(L "Voller Pfad in config.toml eingetragen: $BE" "Full path entered in config.toml: $BE")"; fi
  fi
}

claude_anmelden() {
  local cl="${BE:-claude}"
  if [ "$INTERAKTIV" = 0 ]; then
    warn "$(L "Melde dich einmal an (Claude-Abo Pro oder höher): im Terminal „${cl}“ starten, anmelden, mit /exit beenden." "Sign in once (Claude subscription Pro or higher): start “${cl}” in the terminal, sign in, quit with /exit.")"
    return 0
  fi
  info "$(L "Zum Anmelden startet Claude im Terminal: folge der Anmeldung (Browser), danach mit /exit beenden." "Claude starts in the terminal so you can sign in: follow the sign-in (browser), then quit with /exit.")"
  if frage "$(L "Claude jetzt zum Anmelden starten?" "Start Claude now to sign in?")"; then
    "$cl" < /dev/tty > /dev/tty 2>&1 || true
    ki_zustand claude_code
    if [ "$ZU" = bereit ]; then ok "$(L "Claude ist angemeldet und bereit" "Claude is signed in and ready")"; return 0; fi
  fi
  warn "$(L "Claude ist noch nicht angemeldet. Später: im Terminal „${cl}“ starten und anmelden." "Claude is not signed in yet. Later: start “${cl}” in the terminal and sign in.")"
}

schritt_claude() {
  schritt claude "Claude"
  kurz_zeigen claude_code
  ki_zustand claude_code
  case "$ZU" in
    bereit)
      ok "$(L "Claude gefunden und schon angemeldet${BE:+: $BE}" "Claude found and already signed in${BE:+: $BE}")"
      claude_pfad_eintragen ;;
    problem)
      claude_pfad_eintragen
      if [ "$AK" = anmelden ]; then
        warn "$(L "Claude ist installiert, aber nicht angemeldet." "Claude is installed but not signed in.")"
        claude_anmelden
      else
        warn "$(L "Claude: Problem (${UR:-unbekannt})." "Claude: problem (${UR:-unknown}).")"
      fi ;;
    *)
      if [ "$INTERAKTIV" = 1 ]; then info "$(L "Claude (ab 18) braucht ein Claude-Abo (Pro oder höher) und liefert die beste Qualität." "Claude (from 18) needs a Claude subscription (Pro or higher) and delivers the best quality.")"; fi
      if installieren_erlaubt "$(L "Claude einrichten (offizieller Installer von claude.ai, ohne Admin-Rechte)?" "Set up Claude (official installer from claude.ai, no administrator rights needed)?")" claude j claude_installieren; then
        info "$(L "Installiere Claude Code …" "Installing Claude Code …")"
        fortschritt - "$(L "Claude wird installiert" "Installing Claude")"
        if skript_ausfuehren https://claude.ai/install.sh bash 2>&1 | mitschreiben; then :; else warn "$(L "Die Installation meldet einen Fehler." "The installation reports an error.")"; fi
        ki_zustand claude_code
        if [ "$ZU" = nicht_eingerichtet ]; then
          warn "$(L "Claude Code wurde nicht gefunden. Anleitung: https://claude.com/claude-code" "Claude Code was not found. Instructions: https://claude.com/claude-code")"
          return 0
        fi
        ok "$(L "Claude Code installiert${BE:+: $BE}" "Claude Code installed${BE:+: $BE}")"
        manifest_eintrag fremd nie claude "${BE:-claude}"
        claude_pfad_eintragen
        if [ "$ZU" = bereit ]; then ok "$(L "Claude ist bereit" "Claude is ready")"; else claude_anmelden; fi
      else
        info "$(L "Claude übersprungen. Später: im Tool oben auf Claude klicken oder ./setup.sh --nur claude" "Claude skipped. Later: click Claude at the top of genUt or ./setup.sh --nur claude")"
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
  zeile "$(L "Gemini ist gratis mit einem Schlüssel von Google AI Studio:" "Gemini is free with a key from Google AI Studio:")"
  zeile "$(L "  1. https://aistudio.google.com/apikey öffnen und mit einem Google-Konto anmelden" "  1. Open https://aistudio.google.com/apikey and sign in with a Google account")"
  zeile "$(L "  2. „Create API key“ klicken und den Schlüssel kopieren" "  2. Click “Create API key” and copy the key")"
  if frage "$(L "Seite jetzt im Browser öffnen?" "Open the page in your browser now?")"; then browser_oeffnen https://aistudio.google.com/apikey; fi
  while [ "$versuch" -le 2 ]; do
    read -r -s -p "$(L "Schlüssel einfügen (wird nicht angezeigt, Enter = überspringen): " "Paste the key (it is not shown, Enter = skip): ")" key < /dev/tty || key=""; echo
    key="$(printf '%s' "$key" | tr -d '[:space:]')"
    if [ -z "$key" ]; then info "$(L "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder ./setup.sh --nur gemini" "Gemini skipped. Later: click Gemini at the top of genUt or ./setup.sh --nur gemini")"; return 0; fi
    rc=0; gemini_pruefen "$key" || rc=$?
    case "$rc" in
      0) unset GEMINI_API_KEY GOOGLE_API_KEY; return 0 ;;  # ab jetzt zählt .env
      3) if frage "$(L "Schlüssel trotzdem ungeprüft speichern?" "Save the key without checking it?")" n gemini_ungeprueft; then
           if gemini_ungeprueft_speichern "$key"; then ok "$(L "Schlüssel ungeprüft in .env gespeichert" "Key saved in .env without checking it")"; unset GEMINI_API_KEY GOOGLE_API_KEY; fi
         fi
         return 0 ;;
    esac
    versuch=$((versuch + 1))
    if [ "$versuch" -le 2 ]; then info "$(L "Prüfe den Schlüssel auf aistudio.google.com und füge ihn noch einmal ein." "Check the key on aistudio.google.com and paste it again.")"; fi
  done
  warn "$(L "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder ./setup.sh --nur gemini" "Gemini skipped. Later: click Gemini at the top of genUt or ./setup.sh --nur gemini")"
}

schritt_gemini() {
  schritt gemini "Gemini"
  kurz_zeigen gemini
  local rc
  if [ -n "${GEMINI_API_KEY:-}" ]; then
    info "$(L "Prüfe den Schlüssel aus GEMINI_API_KEY …" "Checking the key from GEMINI_API_KEY …")"
    rc=0; gemini_pruefen "$(printf '%s' "$GEMINI_API_KEY" | tr -d '[:space:]')" || rc=$?
    if [ "$rc" = 1 ] && [ "$INTERAKTIV" = 1 ]; then gemini_eingeben; fi
    return 0
  fi
  ki_zustand gemini
  if [ "$ZU" = bereit ]; then ok "$(L "Gemini ist bereit (Schlüssel in .env)" "Gemini is ready (key in .env)")"; return 0; fi
  if [ "$AK" != schluessel ]; then
    warn "$(L "Gemini: ${UR:-Problem}. Der gespeicherte Schlüssel bleibt; später nochmal prüfen." "Gemini: ${UR:-problem}. The saved key stays; check again later.")"
    return 0
  fi
  if [ "$ZU" = problem ]; then warn "Gemini: ${UR}."; fi
  if [ "$INTERAKTIV" = 1 ]; then
    gemini_eingeben
  else
    info "$(L "Gemini übersprungen (ohne Terminal nur mit GEMINI_API_KEY=…)." "Gemini skipped (without a terminal only with GEMINI_API_KEY=…).")"
  fi
}

# ---------------------------------------------------------------- Lokal (Ollama)
ollama_laeuft() { ollama list >/dev/null 2>&1; }
ollama_hat() { ollama list 2>/dev/null | awk 'NR > 1 {print $1}' | grep -qxF -e "$1" -e "$1:latest"; }
ollama_starten() {  # → 0, wenn Ollama läuft
  local i=0
  if ollama_laeuft; then return 0; fi
  info "$(L "Starte Ollama …" "Starting Ollama …")"
  (nohup ollama serve >/dev/null 2>&1 3<&- 4>&- &)
  while [ "$i" -lt 10 ] && ! ollama_laeuft; do sleep 1; i=$((i + 1)); done
  ollama_laeuft
}

ollama_installieren() {
  if [ "$OS" = Darwin ]; then
    if command -v brew >/dev/null 2>&1 && installieren_erlaubt "$(L "Ollama fehlt. Mit Homebrew installieren?" "Ollama is missing. Install it with Homebrew?")" lokal j ollama_installieren; then
      fortschritt - "$(L "Ollama wird installiert" "Installing Ollama")"
      brew install ollama 2>&1 | mitschreiben || warn "$(L "brew install ollama ist fehlgeschlagen." "brew install ollama failed.")"
    else
      warn "$(L "Ollama fehlt: die App von https://ollama.com/download installieren, einmal öffnen und ./setup.sh --nur lokal neu starten." "Ollama is missing: install the app from https://ollama.com/download, open it once and start ./setup.sh --nur lokal again.")"
      return 1
    fi
  else
    if installieren_erlaubt "$(L "Ollama fehlt. Installieren (offizieller Installer von ollama.com, fragt nach dem Admin-Passwort)?" "Ollama is missing. Install it (official installer from ollama.com, asks for the administrator password)?")" lokal; then
      if skript_ausfuehren https://ollama.com/install.sh sh; then :; else warn "$(L "Der Ollama-Installer meldet einen Fehler." "The Ollama installer reports an error.")"; fi
    else
      warn "$(L "Ollama fehlt: https://ollama.com/download (ohne Admin-Rechte: manuelle Installation laut https://docs.ollama.com/linux), danach ./setup.sh --nur lokal" "Ollama is missing: https://ollama.com/download (without administrator rights: manual installation, see https://docs.ollama.com/linux), then ./setup.sh --nur lokal")"
      return 1
    fi
  fi
  ollama_finden || { warn "$(L "Ollama wurde nach der Installation nicht gefunden." "Ollama was not found after the installation.")"; return 1; }
  ok "$(L "Ollama installiert" "Ollama installed")"
  if [ "$OS" = Darwin ]; then manifest_eintrag fremd nie ollama brew; else manifest_eintrag fremd nie ollama installer; fi
}

# Vorschläge als nummerierte Liste zeigen und eine Wahl lesen → MODELL, MODELL_PLATZ (1 = Platz knapp)
modell_waehlen() {
  local roh="" liste="" i name gb grund vor platz da vorwahl=1 w="" zeile keins
  roh="$(ki modelle --json 2>/dev/null)" || true
  liste="$(printf '%s' "$roh" | "$PYBIN" -c 'import json, sys
d = json.load(sys.stdin)
for i, v in enumerate(d["vorschlaege"], 1):
    gb = "{:g}".format(v["download_gb"]).replace(".", "." if sys.argv[1] == "en" else ",")
    werte = [str(i), v["name"], gb, v["begruendung"], "1" if v["vorgewaehlt"] else "",
             "1" if v["platz_warnung"] else "", "1" if v["vorhanden"] else ""]
    print("\037".join(werte))
print("keins_gut" if d.get("keins_gut") else "")' "$SPRACHE" 2>/dev/null)" || true
  if [ -z "$liste" ]; then warn "$(L "Die Modellvorschläge ließen sich nicht ermitteln." "The model suggestions could not be determined.")"; MODELL=""; return 0; fi
  keins="$(printf '%s\n' "$liste" | tail -n 1)"
  echo "$(L "Modelle, die Fotos verstehen (Urteil für diesen Computer):" "Models that understand photos (rating for this computer):")"
  while IFS="$US" read -r i name gb grund vor platz da; do
    if [ -z "$name" ]; then continue; fi
    zeile="  $i) $name ($gb GB) – $grund"
    if [ "$vor" = 1 ]; then zeile="$(L "$zeile [Vorwahl]" "$zeile [suggested]")"; vorwahl="$i"; fi
    if [ "$da" = 1 ]; then zeile="$(L "$zeile [schon geladen]" "$zeile [already downloaded]")"; elif [ "$platz" = 1 ]; then zeile="$(L "$zeile [Speicherplatz knapp]" "$zeile [not much space left]")"; fi
    echo "$zeile"
  done <<EOF
$liste
EOF
  if [ "$keins" = keins_gut ]; then
    warn "$(L "Kein Modell läuft auf diesem Computer gut. Empfehlung: Gemini (ab 18). Wählen kannst du trotzdem." "No model runs well on this computer. We recommend Gemini (from 18). You can still choose one.")"
  fi
  read -r -p "$(L "Modell wählen [1-3, Enter = $vorwahl, 0 = keins]: " "Choose a model [1-3, Enter = $vorwahl, 0 = none]: ")" w < /dev/tty || w=""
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
      if [ -z "$MODELL" ]; then warn "$(L "Keine gültige Nummer – kein Modell gewählt." "Not a valid number – no model selected.")"; fi ;;
    *[!A-Za-z0-9._:/-]*) warn "$(L "Ungültiger Modellname – kein Modell gewählt." "Invalid model name – no model selected.")" ;;
    *) MODELL="$w" ;;  # eigener Modellname
  esac
}

schritt_lokal() {  # nur auf Wunsch (--nur lokal, --lokal-modell): installiert und startet Ollama
  schritt lokal "$(L "Lokal (Ollama)" "Local (Ollama)")"
  local jetzt=""
  ki_zustand ollama
  # installiert, aber nicht gestartet: erst starten, vielleicht ist dann alles da
  if [ "$AK" = starten ] && ollama_finden && ollama_starten; then
    ki_zustand ollama
  fi
  jetzt="$("$PYBIN" -c 'from genut.config import laden; print((laden().get("ollama") or {}).get("modell") or "")' 2>/dev/null || true)"
  if [ "$ZU" = bereit ] && { [ -z "$LOKAL_MODELL" ] || [ "$LOKAL_MODELL" = "$jetzt" ]; }; then
    ok "$(L "Lokal ist bereit (Modell $jetzt)" "Local is ready (model $jetzt)")"
    return 0
  fi
  if ! ollama_finden; then ollama_installieren || return 0; fi
  if ! ollama_starten; then warn "$(L "Ollama startet nicht. Starte es selbst (ollama serve) und dann ./setup.sh --nur lokal" "Ollama does not start. Start it yourself (ollama serve) and then ./setup.sh --nur lokal")"; return 0; fi
  ok "$(L "Ollama läuft" "Ollama is running")"
  MODELL="$LOKAL_MODELL"; MODELL_PLATZ=""
  if [ -z "$MODELL" ]; then
    if [ "$INTERAKTIV" = 0 ]; then info "$(L "Kein Modell vorgegeben (--lokal-modell) – übersprungen." "No model given (--lokal-modell) – skipped.")"; return 0; fi
    modell_waehlen
    if [ -z "$MODELL" ]; then info "$(L "Kein Modell gewählt. Später: ./setup.sh --nur lokal" "No model selected. Later: ./setup.sh --nur lokal")"; return 0; fi
  fi
  if ollama_hat "$MODELL"; then
    ok "$(L "Modell $MODELL ist schon geladen" "Model $MODELL is already downloaded")"
  else
    if [ "$MODELL_PLATZ" = 1 ] && ! frage "$(L "Der freie Speicherplatz reicht vielleicht nicht. Trotzdem laden?" "There may not be enough free space. Download it anyway?")" n lokal_platz; then
      info "$(L "Nicht geladen. Später: ./setup.sh --nur lokal" "Not downloaded. Later: ./setup.sh --nur lokal")"
      return 0
    fi
    info "$(L "Lade $MODELL (das kann eine Weile dauern) …" "Downloading $MODELL (this can take a while) …")"
    if ! ollama pull "$MODELL"; then
      warn "$(L "Download von $MODELL fehlgeschlagen. Nochmal versuchen: ./setup.sh --nur lokal (setzt fort, wo möglich)" "Downloading $MODELL failed. Try again: ./setup.sh --nur lokal (continues where possible)")"
      return 0
    fi
    ok "$(L "Modell $MODELL geladen" "Model $MODELL downloaded")"
  fi
  if ki setzen ollama.modell "$MODELL" >/dev/null; then ok "$(L "Lokales Modell in config.toml: $MODELL" "Local model in config.toml: $MODELL")"; fi
}

# ---------------------------------------------------------------- Standard-KI
standard_setzen() {
  if [ "$1" != "$(std_aus_config)" ]; then ki setzen modell.standard "$1" >/dev/null || { warn "$(L "Standard-KI ließ sich nicht setzen." "The default AI could not be set.")"; return 0; }; fi
  ok "$(L "Standard-KI für neue Projekte: $(ki_titel "$1")" "Default AI for new projects: $(ki_titel "$1")")"
}

schritt_standard() {
  schritt standard "$(L "Standard-KI" "Default AI")"
  alle_zustaende
  local jetzt anzahl vorschlag="" i n w="" wahl="" vorwahl=1 teil
  jetzt="$(std_aus_config)"
  anzahl=0; for n in $BEREIT; do anzahl=$((anzahl + 1)); done
  if [ -n "$STANDARD" ]; then
    standard_setzen "$STANDARD"
    if ! ist_bereit "$STANDARD"; then warn "$(L "$(ki_titel "$STANDARD") ist noch nicht bereit." "$(ki_titel "$STANDARD") is not ready yet.")"; fi
  fi
  if [ "$anzahl" = 0 ]; then
    warn "$(L "Ohne KI kann genUt nichts erzeugen. Später: im Tool oben auf eine KI klicken oder ./setup.sh --nur gemini" "genUt cannot create anything without an AI. Later: click an AI at the top of genUt or ./setup.sh --nur gemini")"
  fi
  if [ -n "$STANDARD" ] || [ "$anzahl" = 0 ]; then return 0; fi
  # vorhandene config.toml: die bisherige Standard-KI bleibt, solange sie bereit ist (FR-017)
  if [ "$CONFIG_NEU" = 0 ] && ist_bereit "$jetzt"; then
    vorschlag="$jetzt"
    if [ -n "$NUR" ] || [ "$anzahl" = 1 ] || [ "$INTERAKTIV" = 0 ]; then ok "$(L "Standard-KI bleibt $(ki_titel "$jetzt")" "The default AI stays $(ki_titel "$jetzt")")"; return 0; fi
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
      if frage "$(L "Standard-KI auf $(ki_titel "$vorschlag") umstellen? (bisher: $(ki_titel "$jetzt"), nicht bereit)" "Change the default AI to $(ki_titel "$vorschlag")? (so far: $(ki_titel "$jetzt"), not ready)")" j standard_umstellen; then
        standard_setzen "$vorschlag"
      else
        warn "$(L "Standard-KI bleibt $(ki_titel "$jetzt") (nicht bereit). Umstellen: im Tool oben oder ./setup.sh --standard …" "The default AI stays $(ki_titel "$jetzt") (not ready). Change it at the top of genUt or ./setup.sh --standard …")"
      fi
      return 0
    fi
    if [ "$INTERAKTIV" = 0 ]; then
      warn "$(L "Standard-KI bleibt $(ki_titel "$jetzt") (nicht bereit). Umstellen: im Tool oben oder ./setup.sh --standard …" "The default AI stays $(ki_titel "$jetzt") (not ready). Change it at the top of genUt or ./setup.sh --standard …")"
      return 0
    fi
  fi
  # mehrere bereit, mit Terminal: Auswahl mit Vorwahl
  echo "$(L "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (im Tool jederzeit umschaltbar)" "Several AIs are ready. Which one should create new projects? (you can switch at any time in genUt)")"
  i=0
  for n in claude_code gemini ollama; do
    if ist_bereit "$n"; then
      i=$((i + 1))
      if [ "$n" = "$vorschlag" ]; then vorwahl="$i"; fi
      echo "  $i) $(ki_titel "$n")$(if [ "$n" = "$jetzt" ] && [ "$CONFIG_NEU" = 0 ]; then echo "$(L " (bisher)" " (so far)")"; fi)"
    fi
  done
  read -r -p "$(L "Auswahl [Enter = $vorwahl]: " "Choice [Enter = $vorwahl]: ")" w < /dev/tty || w=""
  w="${w:-$vorwahl}"
  i=0
  for n in claude_code gemini ollama; do
    if ist_bereit "$n"; then i=$((i + 1)); if [ "$i" = "$w" ]; then wahl="$n"; fi; fi
  done
  if [ -z "$wahl" ]; then warn "$(L "Keine gültige Nummer – nehme $(ki_titel "$vorschlag")." "Not a valid number – using $(ki_titel "$vorschlag").")"; wahl="$vorschlag"; fi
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
  echo
  if [ -n "$bereit" ]; then ok "$(L "bereit: ${bereit#, }" "ready: ${bereit#, }")"; else warn "$(L "bereit: keine" "ready: none")"; fi
  if [ -n "$fehlt" ]; then info "$(L "nicht eingerichtet: ${fehlt#, }" "not set up: ${fehlt#, }")"; fi
  if [ -n "$problem" ]; then warn "Problem: ${problem#, }"; fi
  if [ -n "$fehlt$problem" ]; then
    info "$(L "Fehlende KIs kannst du später im Tool einrichten: oben in der KI-Auswahl auf die KI klicken." "You can set up missing AIs later in genUt: click the AI in the AI menu at the top.")"
  fi
}

# ---------------------------------------------------------------- KI-Schritte
ZUSTAENDE=""; BEREIT=""; KI_GEWOLLT=0
if [ "$GUI" = 1 ]; then :   # der Installer installiert nur, die KI richtet man in genUt ein
elif [ "$KI_DA" = 1 ]; then
  # Nur auf ausdrücklichen Wunsch (Rustam, 2026-12-29). Sonst kommt die Frage nach der KI beim ersten Öffnen in genUt.
  # Vorher merken: Ein gespeicherter GEMINI_API_KEY wird danach gelöscht.
  if [ -n "$NUR$STANDARD$LOKAL_MODELL$ALT_VORSCHLAG${GEMINI_API_KEY:-}" ]; then KI_GEWOLLT=1; fi
  if [ "$NUR" = claude ]; then schritt_claude; fi
  if [ "$NUR" = gemini ] || { [ -z "$NUR" ] && [ -n "${GEMINI_API_KEY:-}" ]; }; then schritt_gemini; fi
  if [ "$NUR" = lokal ] || { [ -z "$NUR" ] && [ -n "$LOKAL_MODELL" ]; }; then schritt_lokal; fi
  if [ "$KI_GEWOLLT" = 1 ]; then schritt_standard; fi
else
  schritt standard "$(L "KI" "AI")"
  warn "$(L "Die KI-Einrichtung fehlt in dieser Version – Claude, Gemini und Lokal bitte selbst einrichten (siehe README)." "The AI setup is missing in this version – please set up Claude, Gemini and Local yourself (see README).")"
fi

# ---------------------------------------------------------------- Startbefehl
schritt start "$(L "Startbefehl" "Start command")"
pfad_extra_bestimmen
{
  echo '#!/usr/bin/env bash'
  echo '# genUt starten (angelegt von setup.sh). Beenden mit Strg+C.'
  echo 'cd "$(dirname "$0")"'
  if [ -n "$PFAD_EXTRA" ]; then
    # beim Setup gefundenes Node.js/Ollama (z. B. Homebrew) – per Doppelklick im Finder ist der PATH nicht immer derselbe
    echo "export PATH=\"$PFAD_EXTRA:\$PATH\""
  fi
  echo "echo \"$(L 'genUt öffnet sich im Browser. Lass dieses Fenster offen, beenden mit Strg+C.' 'genUt opens in your browser. Keep this window open, quit with Ctrl+C.')\""
  echo 'exec .venv/bin/python -m genut serve --oeffnen'
} > start.sh
chmod +x start.sh
if [ "$OS" = Darwin ]; then cp start.sh start.command && chmod +x start.command; fi
if [ "$OS" = Darwin ]; then ok "$(L "start.sh angelegt (und start.command zum Doppelklicken im Finder)" "start.sh created (and start.command to double-click in the Finder)")"
else ok "$(L "start.sh angelegt" "start.sh created")"; fi
manifest_eintrag ordner genut .
manifest_eintrag startbefehl genut start.sh
if [ "$OS" = Darwin ]; then manifest_eintrag startbefehl genut start.command; fi

verknuepfungen

# Ganz zum Schluss, denn bis hierher könnte der Installer noch zum alten Stand zurück. genUt braucht node_modules nicht mehr
# (node/paket/); gelöscht wird nur, was dieses Setup angelegt hat, und nie in einem Git-Arbeitsordner.
rm -rf "$MIT" .werkzeuge/mitgebracht.log
if [ -f node_modules/.genut-stand ] && [ ! -e .git ]; then rm -rf node_modules; fi
if [ "$GUI" = 1 ]; then schritt fertig "$(L "Fertig" "Done")"; else zeitmarke ""; fi
rm -rf .werkzeuge/venv-vorher
if [ "$GUI" = 0 ]; then
  if [ "$KI_GEWOLLT" = 1 ]; then zusammenfassung; fi
  printf '\n%s%s%s %s\n' "$G$B" "$(L "Fertig!" "Done!")" "$N" "$(L "genUt ist eingerichtet." "genUt is set up.")"
  if [ "$KI_DA" = 1 ] && [ "$KI_GEWOLLT" = 0 ]; then echo "$(L "Welche KI es benutzt, wählst du in genUt: beim ersten Öffnen oder oben in der KI-Auswahl." "You choose which AI it uses in genUt: when you first open it or in the AI menu at the top.")"; fi
fi
abschluss
