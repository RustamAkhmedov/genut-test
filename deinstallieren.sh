#!/usr/bin/env bash
# genUt – Deinstallation für macOS und Linux (Feature 011)
#
# Entfernt genut aus dem Ordner, in dem dieses Skript liegt: Programm, Python-Umgebung (.venv), Node-Pakete,
# Einstellungen, Schlüsseldatei (.env) und Startbefehle. Projekte bleiben auf Wunsch an Ort und Stelle und lassen
# sich vorher als Zip sichern. Claude, Ollama, uv/Python und Git bleiben immer; der Bericht am Ende sagt, wie man
# sie selbst entfernt. Läuft ohne Admin-Rechte und lädt nichts aus dem Internet.
#
# Sicherheitsregeln (specs/011-deinstallation/research.md R2–R4, R9):
# - Alles wird VOR der ersten Änderung geprüft: genut-Merkmale, Git-Arbeitsordner, Schul-Version, Projektordner.
# - Die Merkmale (pyproject.toml, genut/, setup.*) werden zuletzt gelöscht: ein abgebrochener Lauf lässt sich
#   wiederholen, ein kopiertes Skript außerhalb einer genut-Installation ändert nichts.
# - Außerhalb des genut-Ordners wird nur gelöscht, was nachweislich zu genut gehört.
# - Im genut-Ordner wird nur gelöscht, was in EIGENE steht. Alles andere hat jemand selbst hineingelegt: Es bleibt und
#   steht im Bericht. Ein Projektordner verliert nur Projekte und die Verwaltungsdateien von genut.
#
# Bash 3.2 (macOS): keine assoziativen Arrays, kein ${v,,}, kein mapfile; Variablen vor Nicht-ASCII-Zeichen
# immer als ${X}. Alles steht in Funktionen, die letzte Zeile startet main: Bash hat das Skript dann ganz gelesen,
# bevor es sich selbst löscht.
set -u

# ---------------------------------------------------------------- Sprache (017), gleich in setup.sh
# --sprache de|en, sonst GENUT_SPRACHE (die App gibt ihre mit), sonst die Sprache des Systems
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
zeile() { L "$1" "$2"; echo; }
datum() { if [ "$SPRACHE" = en ]; then LC_ALL=C date '+%d %b %Y'; else date +%d.%m.%Y; fi; }

hilfe() {
  if [ "$SPRACHE" = en ]; then
    cat <<'EOF'
genUt – uninstall for macOS and Linux

  ./deinstallieren.sh                       asks everything in the terminal
  ./deinstallieren.sh --hilfe               this help, changes nothing
  ./deinstallieren.sh --ja                  confirm uninstalling (without asking)
        --zip <folder> | --kein-zip         save the projects as a zip first (target folder) or not
        --zip-vorhanden <file>              the zip already exists (button in genUt), only for the report
        --projekte behalten|loeschen        keep the projects (default) or delete them
        --warte-auf <pid>                   only continue when this process has ended (30 s at most)
        --bericht <file>                    also write the report to this file
        --sprache de|en                     language of this script (otherwise as in the system)

Only genUt itself is removed: this folder with the program, Python environment, Node packages, settings and
key file (.env). Claude, Ollama, uv/Python and Git stay. Projects stay unless you say otherwise.
Without a terminal the script asks nothing: then it needs --ja and, if there are projects, --zip, --zip-vorhanden
or --kein-zip as well as --projekte.
EOF
    return 0
  fi
  cat <<'EOF'
genUt – Deinstallation für macOS und Linux

  ./deinstallieren.sh                       fragt alles im Terminal
  ./deinstallieren.sh --hilfe               diese Hilfe, ändert nichts
  ./deinstallieren.sh --ja                  Deinstallation bestätigen (ohne Rückfrage)
        --zip <ordner> | --kein-zip         Projekte vorher als Zip sichern (Ziel-Ordner) oder nicht
        --zip-vorhanden <datei>             Zip wurde schon angelegt (Knopf in genUt), nur für den Bericht
        --projekte behalten|loeschen        Projekte behalten (Standard) oder löschen
        --warte-auf <pid>                   erst weitermachen, wenn dieser Prozess beendet ist (max. 30 s)
        --bericht <datei>                   Bericht zusätzlich in diese Datei schreiben
        --sprache de|en                     Sprache dieses Skripts (sonst wie das System)

Entfernt wird nur genUt selbst: dieser Ordner mit Programm, Python-Umgebung, Node-Paketen, Einstellungen und
Schlüsseldatei (.env). Claude, Ollama, uv/Python und Git bleiben. Projekte bleiben, wenn du nichts anderes sagst.
Ohne Terminal fragt das Skript nichts: Dann braucht es --ja und, wenn es Projekte gibt, --zip, --zip-vorhanden
oder --kein-zip sowie --projekte.
EOF
}

# ---------------------------------------------------------------- Was genUt gehört
# Oberste Namen im genut-Ordner: ausgeliefert, vom Setup oder von der App angelegt. Dieselbe Liste steht in
# deinstallieren.ps1; tests/test_deinstallieren_sh.py vergleicht beide und meldet neue Dateien, die hier fehlen.
EIGENE="genut ui node docs installer tests versionen pyproject.toml package.json package-lock.json README.md LICENSE .gitattributes .gitignore installer-schutz.txt setup.sh setup.ps1 setup.bat deinstallieren.sh deinstallieren.ps1 deinstallieren.bat start.sh start.command start.bat config.toml config.toml.bak .env .venv .werkzeuge node_modules genut.egg-info __pycache__ .installation-laeuft"

eigen() {  # eigen <name>: gehört ein oberster Eintrag des genut-Ordners zu genUt?
  case "$1" in
    *[[:space:]]*) return 1 ;;
    .env.????????|.config.toml.????????) return 0 ;;   # Zwischendatei eines abgebrochenen Schreibvorgangs
  esac
  if belanglos "$1"; then return 0; fi
  case " $EIGENE " in *" $1 "*) return 0 ;; esac
  return 1
}

belanglos() {  # legt das System von selbst an
  case "$1" in .DS_Store|.localized|.directory|[Dd]esktop.ini|[Tt]humbs.db) return 0 ;; esac
  return 1
}

# ---------------------------------------------------------------- Zustand
WURZEL=""; WURZEL_ROH=""; SKRIPT=""
APP=""; DATEN=""; ORT=""   # Mac-Paket: genUt.app, Ordner für Projekte und Einstellungen; ORT = was der Bericht nennt
JA=0; ZIP_ZIEL=""; KEIN_ZIP=0; ZIP_VORHANDEN=""; PROJEKTE_WAHL=""; WARTE_AUF=""; BERICHT_DATEI=""
INTERAKTIV=0
PROJ=""; PROJ_INNEN=0; ANZAHL=0; BEHALTEN_INNEN=0
MANIFEST_OK=0; MANIFEST_HINWEIS=""; FREMD=""; AUSSEN=""
ENTFERNT=""; UEBRIG=""; GEBLIEBEN=""; INNEN_GEBLIEBEN=0; LIESMICH_FREMD=0; ZIP_PFAD=""; ZIP_FEHLER=""; PROJ_ERGEBNIS=""
GEAENDERT=0; BERICHT_FERTIG=0; ABGEBROCHEN=0
NL=$'\n'; TAB=$'\t'; CR=$'\r'

# ---------------------------------------------------------------- Ausgabe
farben() {
  if [ -t 1 ]; then B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; C=$'\033[36m'; N=$'\033[0m'
  else B=""; G=""; Y=""; R=""; C=""; N=""; fi
}
titel()  { printf '\n%s== %s ==%s\n' "$B" "$*" "$N"; }
info()   { printf '%s▸%s %s\n' "$C" "$N" "$*"; }
ok()     { printf '%s✓%s %s\n' "$G" "$N" "$*"; }
warn()   { printf '%s!%s %s\n' "$Y" "$N" "$*"; }
fehler() { printf '%s✗ %s%s\n' "$R" "$*" "$N" >&2; }

entfernt() { ENTFERNT="${ENTFERNT}- $*${NL}"; }
uebrig()   { UEBRIG="${UEBRIG}- $1 (${2})${NL}"; }
geblieben() {  # kein Fehler: jemand hat es selbst hineingelegt
  GEBLIEBEN="${GEBLIEBEN}- $1 ($(if [ "$1" = "$PROJ" ]; then L "enthält Dateien, die nicht zu genUt gehören, und bleibt" "contains files that do not belong to genUt and stays"
    else L "gehört nicht zu genUt und bleibt" "does not belong to genUt and stays"; fi))${NL}"
  if unter "$1" "$WURZEL"; then INNEN_GEBLIEBEN=1; fi
}

# ---------------------------------------------------------------- Schalter
wert() {  # wert <schalter> <wert>
  if [ $# -lt 2 ] || [ -z "${2:-}" ]; then fehler "$(L "$1 braucht einen Wert (Hilfe: ./deinstallieren.sh --hilfe)" "$1 needs a value (help: ./deinstallieren.sh --hilfe)")"; return 1; fi
}

sprache_pruefen() { case "$1" in de|en) ;; *) fehler "$(L "--sprache kennt de und en (nicht „${1}“)" "--sprache accepts de and en (not “${1}”)")"; return 1 ;; esac; }

schalter() {  # 0 = weiter, 10 = Hilfe gezeigt, 1 = Fehler
  while [ $# -gt 0 ]; do
    case "$1" in
      -h|--help|--hilfe) hilfe; return 10 ;;
      -y|--ja|--yes) JA=1; shift ;;
      --zip) wert "$@" || return 1; ZIP_ZIEL="$2"; shift 2 ;;
      --zip=*) ZIP_ZIEL="${1#*=}"; shift ;;
      --kein-zip) KEIN_ZIP=1; shift ;;
      --zip-vorhanden) wert "$@" || return 1; ZIP_VORHANDEN="$2"; shift 2 ;;
      --zip-vorhanden=*) ZIP_VORHANDEN="${1#*=}"; shift ;;
      --projekte) wert "$@" || return 1; PROJEKTE_WAHL="$2"; shift 2 ;;
      --projekte=*) PROJEKTE_WAHL="${1#*=}"; shift ;;
      --warte-auf) wert "$@" || return 1; WARTE_AUF="$2"; shift 2 ;;
      --warte-auf=*) WARTE_AUF="${1#*=}"; shift ;;
      --sprache) wert "$@" || return 1; sprache_pruefen "$2" || return 1; shift 2 ;;
      --sprache=*) sprache_pruefen "${1#*=}" || return 1; shift ;;
      --bericht) wert "$@" || return 1; BERICHT_DATEI="$2"; shift 2 ;;
      --bericht=*) BERICHT_DATEI="${1#*=}"; shift ;;
      *) fehler "$(L "Unbekannte Option: $1 (Hilfe: ./deinstallieren.sh --hilfe)" "Unknown option: $1 (help: ./deinstallieren.sh --hilfe)")"; return 1 ;;
    esac
  done
  case "$PROJEKTE_WAHL" in
    ""|behalten|loeschen) ;;
    löschen) PROJEKTE_WAHL=loeschen ;;
    *) fehler "$(L "--projekte kennt behalten und loeschen (nicht „${PROJEKTE_WAHL}“)" "--projekte accepts behalten (keep) and loeschen (delete), not “${PROJEKTE_WAHL}”")"; return 1 ;;
  esac
  case "$WARTE_AUF" in *[!0-9]*) fehler "$(L "--warte-auf braucht eine Prozessnummer (nicht „${WARTE_AUF}“)" "--warte-auf needs a process number (not “${WARTE_AUF}”)")"; return 1 ;; esac
  local n=0
  [ -n "$ZIP_ZIEL" ] && n=$((n + 1))
  [ "$KEIN_ZIP" = 1 ] && n=$((n + 1))
  [ -n "$ZIP_VORHANDEN" ] && n=$((n + 1))
  if [ "$n" -gt 1 ]; then fehler "$(L "--zip, --zip-vorhanden und --kein-zip schließen einander aus" "--zip, --zip-vorhanden and --kein-zip cannot be combined")"; return 1; fi
  return 0
}

zip_entschieden() { [ -n "$ZIP_ZIEL" ] || [ "$KEIN_ZIP" = 1 ] || [ -n "$ZIP_VORHANDEN" ]; }

# ---------------------------------------------------------------- Rückfragen (nur mit Terminal)
frage() {  # frage "Text" j|n → 0 = ja; j/n ist die Antwort bei Enter
  local a=""
  if [ "$2" = j ]; then read -r -p "$1 $(L "[J/n]" "[Y/n]") " a < /dev/tty || a=""
  else read -r -p "$1 $(L "[j/N]" "[y/N]") " a < /dev/tty || a=""; fi
  case "$a" in [jJyY]*) return 0 ;; [nN]*) return 1 ;; esac
  [ "$2" = j ]
}

eingabe() {  # eingabe "Text" → Antwort auf stdout
  local a=""
  read -r -p "$1 " a < /dev/tty || a=""
  printf '%s' "$a"
}

# ---------------------------------------------------------------- Pfade
echter_ordner() {  # echter_ordner <pfad> → physischer Pfad eines vorhandenen Ordners
  (cd "$1" 2>/dev/null && pwd -P)
}

unter() {  # unter <pfad> <ordner> → 0, wenn pfad gleich ordner ist oder darin liegt
  if [ "$2" = / ]; then return 0; fi
  case "$1/" in "$2"/*) return 0 ;; esac
  return 1
}

home_echt() { echter_ordner "$HOME" || printf '%s' "$HOME"; }

schreibtisch() {  # wie sicherung.schreibtisch() (research R7)
  local home k
  home="$(home_echt)"
  if [ "$(uname -s)" = Darwin ]; then
    if [ -d "$HOME/Desktop" ]; then printf '%s' "$HOME/Desktop"; else printf '%s' "$HOME"; fi
    return 0
  fi
  k=""
  if command -v xdg-user-dir >/dev/null 2>&1; then k="$(xdg-user-dir DESKTOP 2>/dev/null)"; fi
  if [ -n "$k" ] && [ -d "$k" ] && [ "$(echter_ordner "$k")" != "$home" ]; then printf '%s' "$k"; return 0; fi
  local dirs="${XDG_CONFIG_HOME:-$HOME/.config}/user-dirs.dirs"
  if [ -f "$dirs" ]; then
    k="$(sed -n 's/^XDG_DESKTOP_DIR="\(.*\)"[[:space:]]*$/\1/p' "$dirs" | head -n 1)"
    k="${k/\$HOME/$HOME}"
    if [ -n "$k" ] && [ -d "$k" ] && [ "$(echter_ordner "$k")" != "$home" ]; then printf '%s' "$k"; return 0; fi
  fi
  if [ -d "$HOME/Desktop" ]; then printf '%s' "$HOME/Desktop"; else printf '%s' "$HOME"; fi
}

# ---------------------------------------------------------------- Prüfungen (ändern nichts)
ist_genut() {
  [ -f "$WURZEL/pyproject.toml" ] \
    && grep -Eq '^[[:space:]]*name[[:space:]]*=[[:space:]]*"genut"[[:space:]]*$' "$WURZEL/pyproject.toml" 2>/dev/null \
    && [ -f "$WURZEL/genut/__main__.py" ] \
    && { [ -f "$WURZEL/setup.sh" ] || [ -f "$WURZEL/setup.ps1" ]; }
}

ist_rest() {
  [ -f "$WURZEL/LIESMICH.txt" ] && [ "$(head -n 1 "$WURZEL/LIESMICH.txt" | tr -d '\r')" = genut-deinstalliert ]
}

ist_git() {
  if [ -e "$WURZEL/.git" ] || [ -L "$WURZEL/.git" ]; then return 0; fi
  if command -v git >/dev/null 2>&1; then
    local antwort
    antwort="$(unset GIT_DIR GIT_WORK_TREE; git -C "$WURZEL" rev-parse --is-inside-work-tree 2>/dev/null)"
    [ "$antwort" = true ] && return 0
  fi
  return 1
}

ist_schule() {
  [ -f "$WURZEL/versionen/AKTIV" ] && [ "$(head -n 1 "$WURZEL/versionen/AKTIV" | tr -d '[:space:]')" = schule ]
}

projektordner() {  # setzt PROJ, PROJ_INNEN, ANZAHL; 1 = ungültig
  local p="${GENUT_PROJEKTE:-}" home d
  if [ -z "$p" ]; then p="$DATEN/projekte"; fi
  case "$p" in /*) ;; *) p="$WURZEL/$p" ;; esac
  if [ -d "$p" ]; then p="$(echter_ordner "$p")"; fi
  p="${p%/}"; [ -z "$p" ] && p=/
  PROJ="$p"
  home="$(home_echt)"
  if [ "$p" = / ] || [ "$p" = "$home" ] || [ "$p" = "${HOME%/}" ] || unter "$WURZEL" "$p"; then return 1; fi
  PROJ_INNEN=0
  if unter "$p" "$WURZEL"; then PROJ_INNEN=1; fi
  ANZAHL=0
  if [ -d "$p" ]; then
    for d in "$p"/*; do
      if [ -d "$d" ] && [ -f "$d/projekt.json" ]; then ANZAHL=$((ANZAHL + 1)); fi
    done
  fi
  return 0
}

manifest_lesen() {  # setzt MANIFEST_OK, MANIFEST_HINWEIS, FREMD (prog<TAB>angabe), AUSSEN (art<TAB>pfad)
  local datei="$WURZEL/.werkzeuge/installation.tsv" zeile fmt="" rest art eig
  [ -f "$datei" ] || return 0
  while IFS= read -r zeile || [ -n "$zeile" ]; do
    zeile="${zeile%"$CR"}"
    case "$zeile" in "format${TAB}"*) fmt="${zeile#"format${TAB}"}" ;; esac
  done < "$datei"
  if [ -n "$fmt" ] && [ "$fmt" != 1 ]; then
    MANIFEST_HINWEIS="$(L "Das Manifest (.werkzeuge/installation.tsv) hat ein unbekanntes Format (${fmt}); es wird nicht benutzt." "The manifest (.werkzeuge/installation.tsv) has an unknown format (${fmt}); it is not used.")"
    return 0
  fi
  MANIFEST_OK=1
  while IFS= read -r zeile || [ -n "$zeile" ]; do
    zeile="${zeile%"$CR"}"
    case "$zeile" in "eintrag${TAB}"*"${TAB}"*"${TAB}"*) ;; *) continue ;; esac
    rest="${zeile#"eintrag${TAB}"}"
    art="${rest%%"${TAB}"*}"; rest="${rest#*"${TAB}"}"
    eig="${rest%%"${TAB}"*}"; rest="${rest#*"${TAB}"}"
    [ -n "$art" ] && [ -n "$eig" ] && [ -n "$rest" ] || continue
    if [ "$art" = fremd ] && [ "$eig" = nie ]; then FREMD="${FREMD}${rest}${NL}"
    elif [ "$eig" = genut ]; then AUSSEN="${AUSSEN}${art}${TAB}${rest}${NL}"; fi
  done < "$datei"
}

fremd_angabe() {  # fremd_angabe <programm> → Angabe aus dem Manifest (leer = nicht vom Setup installiert)
  local zeile
  while IFS= read -r zeile; do
    case "$zeile" in "$1${TAB}"*) printf '%s' "${zeile#"$1${TAB}"}"; return 0 ;; esac
  done <<EOF
$FREMD
EOF
  return 1
}

# ---------------------------------------------------------------- Läuft genut? (research R4)
pid_lebt() {  # kein Zombie, gehört uns
  kill -0 "$1" 2>/dev/null || return 1
  local st
  st="$(ps -o stat= -p "$1" 2>/dev/null | tr -d ' ')"
  case "$st" in Z*) return 1 ;; esac
  return 0
}

ist_genut_prozess() {  # nur Prozesse, deren Befehlszeile genUt nennt (PID kann wiederverwendet sein)
  local args
  args="$(ps -o args= -p "$1" 2>/dev/null)"
  if [ -z "$args" ] && [ -r "/proc/$1/cmdline" ]; then args="$(tr '\0' ' ' < "/proc/$1/cmdline")"; fi
  case "$args" in *genut*) return 0 ;; esac
  return 1
}

laufender_server() {  # PID von genUt aus der PID-Datei, falls er läuft
  local datei="$WURZEL/.werkzeuge/server.pid" pid=""
  [ -f "$datei" ] || return 1
  pid="$(head -n 1 "$datei" | tr -d '\r' | cut -d ' ' -f 1)"
  case "$pid" in ""|*[!0-9]*) return 1 ;; esac
  if pid_lebt "$pid" && ist_genut_prozess "$pid"; then printf '%s' "$pid"; return 0; fi
  return 1
}

warten() {  # warten <pid> <zehntelsekunden> → 0, wenn beendet
  local i=0
  while pid_lebt "$1"; do
    if [ "$i" -ge "$2" ]; then return 1; fi
    sleep 0.1 2>/dev/null || sleep 1
    i=$((i + 1))
  done
  return 0
}

beenden() {  # beenden <pid>: TERM, nach 10 s KILL, höchstens 30 s
  kill "$1" 2>/dev/null
  warten "$1" 100 && return 0
  kill -9 "$1" 2>/dev/null
  warten "$1" 200
}

fenster_prozesse() {  # PIDs des Browsers, der mit dem Profil dieses genUt-Ordners läuft (App-Fenster, 013)
  local pid args
  ps -A -ww -o pid= -o args= 2>/dev/null | while read -r pid args; do
    case "$args" in
      *"--user-data-dir=$WURZEL/.werkzeuge/fenster/profil"*|*"--user-data-dir=$WURZEL_ROH/.werkzeuge/fenster/profil"*)
        printf '%s\n' "$pid" ;;
    esac
  done
}

fenster_schliessen() {  # Offen schriebe der Browser sein Profil wieder in den gelöschten Ordner
  local pids i=0
  [ -d "$WURZEL/.werkzeuge/fenster/profil" ] || return 0
  pids="$(fenster_prozesse)"
  [ -n "$pids" ] || return 0
  # Knopf im App-Fenster: Die letzte Seite („Den Bericht findest du …“) soll man noch lesen können
  if [ -n "$WARTE_AUF" ]; then
    while [ "$i" -lt 8 ] && [ -n "$(fenster_prozesse)" ]; do sleep 1; i=$((i + 1)); done
    pids="$(fenster_prozesse)"
    [ -n "$pids" ] || return 0
  fi
  info "$(L "Schließe das genUt-Fenster …" "Closing the genUt window …")"
  kill $pids 2>/dev/null
  i=0
  while [ "$i" -lt 25 ] && [ -n "$(fenster_prozesse)" ]; do sleep 0.2 2>/dev/null || sleep 1; i=$((i + 1)); done
  pids="$(fenster_prozesse)"
  if [ -n "$pids" ]; then kill -9 $pids 2>/dev/null; sleep 1; fi
  return 0
}

# ---------------------------------------------------------------- Zip (sicherung.py)
python_finden() {
  local k
  for k in "$WURZEL/.venv/bin/python" python3 python; do
    if [ -x "$k" ] || command -v "$k" >/dev/null 2>&1; then
      if "$k" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
        printf '%s' "$k"; return 0
      fi
    fi
  done
  return 1
}

zip_ziel_pruefen() {  # zip_ziel_pruefen <ordner> → 0 ok, sonst Grund in ZIP_FEHLER
  local z
  if [ ! -d "$1" ]; then ZIP_FEHLER="$(L "Den Ordner ${1} gibt es nicht." "The folder ${1} does not exist.")"; return 1; fi
  z="$(echter_ordner "$1")"
  if unter "$z" "$WURZEL"; then ZIP_FEHLER="$(L "Das Ziel liegt im genUt-Ordner und würde mit gelöscht." "The target is inside the genUt folder and would be deleted with it.")"; return 1; fi
  if [ -d "$PROJ" ] && unter "$z" "$PROJ"; then ZIP_FEHLER="$(L "Das Ziel liegt im Projektordner." "The target is inside the projects folder.")"; return 1; fi
  return 0
}

zip_anlegen() {  # zip_anlegen <ordner> → setzt ZIP_PFAD bzw. ZIP_FEHLER
  local py datei zeile n m name
  ZIP_FEHLER=""; ZIP_PFAD=""
  zip_ziel_pruefen "$1" || return 1
  datei="$WURZEL/genut/funktionen/deinstallation/sicherung.py"
  if [ ! -f "$datei" ]; then ZIP_FEHLER="$(L "sicherung.py fehlt im genUt-Ordner, ein Zip ist so nicht möglich." "sicherung.py is missing in the genUt folder, so a zip is not possible.")"; return 1; fi
  if ! py="$(python_finden)"; then ZIP_FEHLER="$(L "Kein Python 3.8 oder neuer gefunden, ein Zip ist so nicht möglich." "No Python 3.8 or later found, so a zip is not possible.")"; return 1; fi
  info "$(L "Sichere ${ANZAHL} Projekte nach ${1} …" "Saving ${ANZAHL} projects to ${1} …")"
  while IFS= read -r zeile || [ -n "$zeile" ]; do
    case "$zeile" in
      "fortschritt "*)
        zeile="${zeile#fortschritt }"; n="${zeile%% *}"; zeile="${zeile#* }"; m="${zeile%% *}"; name="${zeile#* }"
        info "$(L "Projekt ${n} von ${m}: ${name}" "Project ${n} of ${m}: ${name}")" ;;
      "hinweis "*) warn "${zeile#hinweis }" ;;
      "fertig "*) ZIP_PFAD="${zeile#fertig }" ;;
      *) [ -n "$zeile" ] && ZIP_FEHLER="${ZIP_FEHLER}${zeile} " ;;
    esac
  done < <("$py" -I -X utf8 "$datei" --quelle "$PROJ" --ziel "$1" 2>&1)
  if [ -n "$ZIP_PFAD" ] && [ -f "$ZIP_PFAD" ]; then ok "$(L "Zip angelegt und geprüft: ${ZIP_PFAD}" "Zip created and checked: ${ZIP_PFAD}")"; return 0; fi
  ZIP_PFAD=""
  [ -n "$ZIP_FEHLER" ] || ZIP_FEHLER="$(L "Das Zip wurde nicht angelegt." "The zip was not created.")"
  return 1
}

# ---------------------------------------------------------------- Löschen
weg() {  # weg <pfad>: löscht; Fehler landen in UEBRIG
  local p="$1" meldung
  [ -e "$p" ] || [ -L "$p" ] || return 0
  meldung="$(rm -rf -- "$p" 2>&1)"
  if { [ -e "$p" ] || [ -L "$p" ]; } && [ ! -L "$p" ]; then   # schreibgeschützte Ordner
    chmod -R u+w -- "$p" 2>/dev/null
    meldung="$(rm -rf -- "$p" 2>&1)"
  fi
  if [ -e "$p" ] || [ -L "$p" ]; then
    uebrig "$p" "$(L "ließ sich nicht löschen: $(printf '%s' "$meldung" | head -n 1)" "could not be deleted: $(printf '%s' "$meldung" | head -n 1)")"
    return 1
  fi
  return 0
}

geschuetzt() {  # Namen in der Wurzel, die erst zum Schluss gehen
  case "$1" in pyproject.toml|genut|setup.sh|setup.ps1|deinstallieren.sh|deinstallieren.ps1|deinstallieren.bat|LIESMICH.txt) return 0 ;; esac
  return 1
}

leeren() {  # leeren <ordner>: in der Wurzel nur EIGENE ohne die geschützten Namen, darunter alles; ein übriger Projektordner bleibt
  local ordner="$1" e name
  for e in "$ordner"/* "$ordner"/.[!.]* "$ordner"/..?*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    name="${e##*/}"
    if [ "$ordner" = "$WURZEL" ] && geschuetzt "$name"; then continue; fi
    if [ "$PROJ_INNEN" = 1 ] && [ -d "$PROJ" ] && [ ! -L "$e" ]; then
      if [ "$e" = "$PROJ" ]; then continue; fi
      if unter "$PROJ" "$e"; then
        if [ "$ordner" != "$WURZEL" ] || eigen "$name"; then leeren "$e"; fi
        continue
      fi
    fi
    if [ "$ordner" = "$WURZEL" ] && ! eigen "$name"; then geblieben "$e"; continue; fi
    weg "$e"
  done
}

projektreste_loeschen() {  # Verwaltungsdateien von genUt im Projektordner; der Ordner nur, wenn er dann leer ist
  local e name fehler=0 oben
  for e in "$PROJ"/* "$PROJ"/.[!.]*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    name="${e##*/}"
    case "$name" in
      gruppen.json|faecher.json|zustand.json|gruppen.json.kaputt|faecher.json.kaputt|zustand.json.kaputt) ;;
      .gruppen.json.????????|.faecher.json.????????|.zustand.json.????????) ;;
      .lernplaene|.geloescht|.lernraum) ;;
      *) belanglos "$name" || continue ;;
    esac
    weg "$e" || fehler=1
  done
  if rmdir "$PROJ" 2>/dev/null && [ "$PROJ_INNEN" = 1 ]; then   # leere Ordner dazwischen, z. B. daten/projekte
    oben="$(dirname "$PROJ")"
    while [ "$oben" != "$WURZEL" ] && unter "$oben" "$WURZEL" && rmdir "$oben" 2>/dev/null; do oben="$(dirname "$oben")"; done
  fi
  return "$fehler"
}

projekte_loeschen() {  # research R9: nur Projekte und genut-Dateien
  local d fehler=0
  [ -d "$PROJ" ] || return 0
  for d in "$PROJ"/*; do
    if [ -d "$d" ] && [ -f "$d/projekt.json" ]; then weg "$d" || fehler=1; fi
  done
  projektreste_loeschen || fehler=1
  if [ "$fehler" = 0 ]; then
    entfernt "$(L "${ANZAHL} Projekte in ${PROJ}" "${ANZAHL} projects in ${PROJ}")"
    PROJ_ERGEBNIS=geloescht
    if [ -d "$PROJ" ]; then geblieben "$PROJ"; fi
  else
    PROJ_ERGEBNIS=teilweise
  fi
}

desktop_wert() { printf '%s' "$1" | sed -e 's/\\\\/\\/g'; }   # Maskierung in .desktop zurück: \\ → \

desktop_zeigt_auf_wurzel() {  # .desktop-Datei: Path= oder das Programm in Exec= liegt im genUt-Ordner
  local zeile w
  while IFS= read -r zeile || [ -n "$zeile" ]; do
    zeile="${zeile%"$CR"}"
    case "$zeile" in
      Path=*) w="$(desktop_wert "${zeile#Path=}")" ;;
      Exec=\"*) w="${zeile#Exec=\"}"; w="${w%%\"*}" ;;
      Exec=*) w="${zeile#Exec=}"; w="${w%% *}" ;;
      *) continue ;;
    esac
    if unter "$w" "$WURZEL" || unter "$w" "$WURZEL_ROH"; then return 0; fi
  done < "$1" 2>/dev/null
  return 1
}

app_zeigt_auf_wurzel() {  # macOS-Bündel vom Setup: Contents/MacOS/genut enthält cd "<genUt-Ordner>"
  local w
  [ -f "$1/Contents/MacOS/genut" ] || return 1
  for w in "$WURZEL" "$WURZEL_ROH"; do
    w="$(printf '%s' "$w" | sed -e 's/[\\"`$]/\\&/g')"
    grep -qF "cd \"${w}\"" "$1/Contents/MacOS/genut" 2>/dev/null && return 0
  done
  return 1
}

startmenue_entfernen() {  # startmenue_entfernen <pfad> → 0 entfernt oder nicht löschbar (steht im Bericht), 1 = nicht von hier
  if [ -n "$APP" ] && [ "$(echter_ordner "$1")" = "$APP" ]; then return 0; fi   # die eigene App geht ganz zum Schluss
  case "$1" in
    *.desktop) { [ -f "$1" ] && desktop_zeigt_auf_wurzel "$1"; } || return 1 ;;
    *.app) { [ -d "$1" ] && [ ! -L "$1" ] && app_zeigt_auf_wurzel "$1"; } || return 1 ;;
    *) return 1 ;;
  esac
  weg "$1" || return 0
  entfernt "$(L "${1} (Eintrag „genUt“)" "${1} (entry “genUt”)")"
  case "$1" in *.desktop)
    if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$(dirname "$1")" >/dev/null 2>&1; fi ;;
  esac
  return 0
}

bekannte_eintraege_entfernen() {  # die festen Orte des Setups, auch ohne Manifest (013); Fremdes bleibt unerwähnt
  local p
  for p in "$HOME/.local/share/applications/genut-genut.desktop" "$HOME/.local/share/applications/genut-privat.desktop" \
           "$HOME/Applications/genUt.app" "$HOME/Applications/genUt privat.app"; do
    if [ -e "$p" ]; then startmenue_entfernen "$p"; fi
  done
  return 0
}

aussen_entfernen() {  # Manifest-Einträge `genut` außerhalb der Wurzel, nur nach Prüfung (FR-013)
  local zeile art p
  [ -n "$AUSSEN" ] || return 0
  while IFS= read -r zeile; do
    [ -n "$zeile" ] || continue
    art="${zeile%%"${TAB}"*}"; p="${zeile#*"${TAB}"}"
    case "$p" in /*) ;; *) continue ;; esac            # relativ = in der Wurzel
    if unter "$p" "$WURZEL" || unter "$p" "$WURZEL_ROH"; then continue; fi
    [ -e "$p" ] || [ -L "$p" ] || continue             # nicht (mehr) vorhanden: überspringen
    case "$art" in
      startmenue)
        startmenue_entfernen "$p" || uebrig "$p" "$(L "zeigt nicht auf diesen genUt-Ordner" "does not point to this genUt folder")" ;;
      *) uebrig "$p" "$(L "liegt außerhalb des genUt-Ordners, nicht sicher genUt-eigen" "is outside the genUt folder, not certain to belong to genUt")" ;;
    esac
  done <<EOF
$AUSSEN
EOF
}

liesmich_schreiben() {  # LIESMICH.txt: Kennzeile für einen späteren Lauf (Rest), Text je nach Fall
  local rel
  if [ "$LIESMICH_FREMD" = 1 ]; then return 0; fi
  if [ "$BEHALTEN_INNEN" = 1 ]; then
    rel="${PROJ#"$WURZEL"/}"
    {
      printf 'genut-deinstalliert\n'
      zeile "genUt wurde am $(datum) aus diesem Ordner entfernt." "genUt was removed from this folder on $(datum)."; echo
      zeile "Im Ordner „${rel}“ liegen deine Projekte, unverändert." "Your projects are in the folder “${rel}”, unchanged."; echo
      if [ "$rel" = projekte ]; then
        zeile "So nutzt du sie wieder: Installiere genUt in genau diesen Ordner, dann sind sie gleich wieder da." "To use them again: install genUt into exactly this folder and they are right back."
        zeile "In einem anderen Ordner: Kopiere den Inhalt von „${rel}“ in den Ordner „projekte“ dort." "In another folder: copy the contents of “${rel}” into the folder “projekte” there."
      else
        zeile "So nutzt du sie wieder: Installiere genUt neu und kopiere den Inhalt von „${rel}“" "To use them again: install genUt again and copy the contents of “${rel}”"
        zeile "in den Ordner „projekte“ der neuen Installation." "into the folder “projekte” of the new installation."
      fi
      if [ "$INNEN_GEBLIEBEN" = 1 ]; then
        zeile "So löschst du sie: Lösche den Ordner „${rel}“." "To delete them: delete the folder “${rel}”."; echo
        zeile "Die übrigen Dateien hier sind nicht von genUt, deshalb sind sie geblieben." "The other files here are not from genUt, that is why they stayed."
      else
        zeile "So löschst du sie: Lösche diesen ganzen Ordner." "To delete them: delete this whole folder."
      fi
    } > "$WURZEL/LIESMICH.txt" 2>/dev/null
  elif [ "$INNEN_GEBLIEBEN" = 1 ]; then
    {
      printf 'genut-deinstalliert\n'
      zeile "genUt wurde am $(datum) aus diesem Ordner entfernt." "genUt was removed from this folder on $(datum)."; echo
      zeile "Was hier noch liegt, ist nicht von genUt. Deshalb ist es geblieben." "What is still here is not from genUt. That is why it stayed."
    } > "$WURZEL/LIESMICH.txt" 2>/dev/null
  else
    {
      printf 'genut-deinstalliert\n'
      zeile "genUt wird gerade aus diesem Ordner entfernt. Ist diese Datei noch da, wurde die Deinstallation" "genUt is being removed from this folder. If this file is still here, uninstalling was"
      zeile "unterbrochen: Du kannst diesen Ordner löschen." "interrupted: you can delete this folder."
    } > "$WURZEL/LIESMICH.txt" 2>/dev/null
  fi
}

paket_entfernen() {  # macOS: Einstellungen außerhalb und die App selbst; die Projekte sind hier schon behandelt
  local n
  [ -n "$APP" ] || return 0
  if [ "$ANZAHL" = 0 ] && [ "$PROJEKTE_WAHL" != behalten ] && [ -d "$PROJ" ] && unter "$PROJ" "$DATEN"; then
    projektreste_loeschen   # Reste ohne Projekte
  fi
  for n in config.toml config.toml.bak .env; do
    if [ -e "$DATEN/$n" ] && weg "$DATEN/$n"; then entfernt "${DATEN}/${n}"; fi
  done
  if [ -d "$PROJ" ] && unter "$PROJ" "$DATEN" && [ "$PROJ_ERGEBNIS" != geloescht ]; then
    {
      printf 'genut-deinstalliert\n'
      zeile "genUt wurde am $(datum) entfernt." "genUt was removed on $(datum)."; echo
      zeile "Im Ordner „projekte“ liegen deine Projekte, unverändert." "Your projects are in the folder “projekte”, unchanged."
      zeile "So nutzt du sie wieder: Installiere genUt neu, dann sind sie gleich wieder da." "To use them again: install genUt again and they are right back."
      zeile "So löschst du sie: Lösche diesen ganzen Ordner." "To delete them: delete this whole folder."
    } > "$DATEN/LIESMICH.txt" 2>/dev/null
  else
    rmdir "$DATEN" 2>/dev/null
  fi
  if [ ! -d "$WURZEL" ] && weg "$APP"; then entfernt "$(L "${APP} (genUt mit Python-Umgebung, Node-Paketen und Startbefehlen)" "${APP} (genUt with the Python environment, Node packages and start commands)")"; fi
}

# ---------------------------------------------------------------- Bericht und Anleitung (research R12)
# Anleitungen der Anbieter, geprüft am 2026-12-22 (vor jedem Release erneut prüfen, TODO.md):
#   Claude Code: https://code.claude.com/docs/en/setup („Uninstall Claude Code“)
#   uv:          https://docs.astral.sh/uv/getting-started/installation/ („Uninstallation“)
#   Ollama:      https://docs.ollama.com/macos, https://docs.ollama.com/linux („Uninstall“), https://docs.ollama.com/windows
#   Git:         https://git-scm.com/ (unter macOS/Linux installiert das Setup Git nie)
herkunft() {  # herkunft <programm> → „vom genUt-Setup installiert (…)“ oder „falls vorhanden“
  local a
  if [ "$MANIFEST_OK" = 1 ] && a="$(fremd_angabe "$1")" && [ -n "$a" ]; then
    L "vom genUt-Setup installiert (${a})" "installed by the genUt setup (${a})"
  else
    L "falls vorhanden" "if present"
  fi
}

anleitung() {
  local os
  os="$(uname -s)"
  printf 'Claude Code – %s\n' "$(herkunft claude)"
  zeile "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."
  zeile "  Entfernen laut offizieller Anleitung (https://code.claude.com/docs/en/setup):" "  Remove it as described in the official instructions (https://code.claude.com/docs/en/setup):"
  printf '    rm -f ~/.local/bin/claude\n'
  printf '    rm -rf ~/.local/share/claude\n'
  zeile "  Anmeldung und Einstellungen liegen in ~/.claude und ~/.claude.json. Löschst du sie, sind auch die" "  Your sign-in and settings are in ~/.claude and ~/.claude.json. If you delete them, the settings of"
  zeile "  Einstellungen anderer Claude-Programme weg. Andere Installationswege (npm, Homebrew): siehe Anleitung." "  other Claude programs are gone too. Other ways of installing (npm, Homebrew): see the instructions."; echo

  zeile "uv und das darüber geladene Python – $(herkunft uv)" "uv and the Python downloaded through it – $(herkunft uv)"
  zeile "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."
  zeile "  Entfernen laut offizieller Anleitung (https://docs.astral.sh/uv/getting-started/installation/):" "  Remove it as described in the official instructions (https://docs.astral.sh/uv/getting-started/installation/):"
  printf '    uv cache clean\n'
  printf '    rm -r "$(uv python dir)"\n'
  printf '    rm -r "$(uv tool dir)"\n'
  printf '    rm ~/.local/bin/uv ~/.local/bin/uvx\n\n'

  zeile "Ollama und die geladenen Modelle – $(herkunft ollama)" "Ollama and the downloaded models – $(herkunft ollama)"
  zeile "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen. Modelle belegen oft mehrere GB." "  genUt did not remove it. Other programs may use it too. Models often take up several GB."
  if [ "$os" = Darwin ]; then
    if [ "$(fremd_angabe ollama 2>/dev/null)" = brew ]; then
      zeile "  Über Homebrew installiert:  brew uninstall ollama" "  Installed through Homebrew:  brew uninstall ollama"
    fi
    zeile "  Sonst: Ollama unter „Programme“ in den Papierkorb legen. Modelle löschen:  rm -rf ~/.ollama" "  Otherwise: move Ollama from “Applications” to the Bin. Delete the models:  rm -rf ~/.ollama"
    zeile "  Anleitung: https://docs.ollama.com/macos" "  Instructions: https://docs.ollama.com/macos"; echo
  else
    zeile "  Braucht Admin-Rechte. Alle Schritte stehen unter https://docs.ollama.com/linux (Abschnitt „Uninstall“)," "  Needs administrator rights. All steps are at https://docs.ollama.com/linux (section “Uninstall”),"
    zeile "  sie beginnen mit:  sudo systemctl stop ollama" "  they start with:  sudo systemctl stop ollama"; echo
  fi

  printf 'Git – %s\n' "$(herkunft git)"
  zeile "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."
  zeile "  Unter macOS und Linux installiert das genUt-Setup Git nie; es gehört meist zum System. Lass es am besten da." "  On macOS and Linux the genUt setup never installs Git; it is usually part of the system. It is best to keep it."
}

bericht_text() {
  local stand
  zeile "== Entfernt ==" "== Removed =="
  if [ -n "$ENTFERNT" ]; then printf '%s' "$ENTFERNT"; else zeile "- nichts" "- nothing"; fi

  echo; zeile "== Nicht entfernt ==" "== Not removed =="
  if [ -n "$UEBRIG$GEBLIEBEN" ]; then printf '%s' "$UEBRIG$GEBLIEBEN"; else zeile "- nichts, was zu genUt gehört" "- nothing that belongs to genUt"; fi
  if [ "$ABGEBROCHEN" = 1 ]; then
    zeile "- Die Deinstallation wurde abgebrochen. Starte deinstallieren.sh noch einmal, um den Rest zu entfernen." "- Uninstalling was cancelled. Start deinstallieren.sh again to remove the rest."
  fi
  if [ -n "$MANIFEST_HINWEIS" ]; then printf -- '- %s\n' "$MANIFEST_HINWEIS"; fi

  echo; zeile "== Deine Projekte ==" "== Your projects =="
  zeile "Projektordner: ${PROJ}" "Projects folder: ${PROJ}"
  case "$PROJ_ERGEBNIS" in
    behalten) zeile "Behalten: Die Projekte liegen unverändert dort." "Kept: the projects are still there, unchanged." ;;
    geloescht) zeile "Gelöscht." "Deleted." ;;
    teilweise) zeile "Teilweise gelöscht (siehe „Nicht entfernt“)." "Partly deleted (see “Not removed”)." ;;
    *) zeile "Keine Projekte." "No projects." ;;
  esac
  if [ -n "$ZIP_PFAD" ]; then printf 'Zip: %s\n' "$ZIP_PFAD"; else zeile "Kein Zip angelegt." "No zip created."; fi
  if [ "$PROJ_ERGEBNIS" = behalten ] || [ -n "$ZIP_PFAD" ]; then
    if [ -n "$APP" ] && [ "$PROJ_ERGEBNIS" = behalten ] && [ "$PROJ" = "$(echter_ordner "$DATEN")/projekte" ]; then
      zeile "Installierst du genUt wieder, sind deine Projekte gleich wieder da." "If you install genUt again, your projects are right back."
    fi
    if [ "$BEHALTEN_INNEN" = 1 ] && [ "${PROJ#"$WURZEL"/}" = projekte ]; then
      zeile "Installierst du genUt wieder in denselben Ordner, sind deine Projekte gleich wieder da." "If you install genUt into the same folder again, your projects are right back."
    fi
    zeile "So nutzt du sie woanders: Installiere genUt neu und kopiere die Projekte (aus dem Zip den Inhalt von" "To use them somewhere else: install genUt again and copy the projects (from the zip, the contents of"
    zeile "„genut-Projekte“) in den Ordner „projekte“ der neuen Installation." "“genut-Projekte”) into the folder “projekte” of the new installation."
  fi

  echo; zeile "== Programme, die genUt genutzt hat ==" "== Programs that genUt used =="
  anleitung

  echo; zeile "== Schlüssel und Browserdaten ==" "== Keys and browser data =="
  zeile "Widerrufe deine API-Schlüssel beim Anbieter, wenn du sie nicht mehr brauchst." "Revoke your API keys with the provider when you no longer need them."
  printf '  Gemini: https://aistudio.google.com/apikey\n'
  zeile "  Weitere KIs (API-Profile): auf der Seite des jeweiligen Anbieters." "  Other AIs (API profiles): on the website of the provider."
  if [ -e "$DATEN/.env" ]; then stand="$(L "liegt noch im genUt-Ordner" "is still in the genUt folder")"; else stand="$(L "ist gelöscht" "has been deleted")"; fi
  zeile "Die Schlüsseldatei .env ${stand}." "The key file .env ${stand}."
  zeile "Dein Übungsfortschritt liegt bei den Projekten. Lernseiten, die du als Datei geöffnet hast, merken ihn sich nur" "Your practice progress is stored with the projects. Study pages that you opened as a file only remember it"
  zeile "im Browser, bis du dort die Websitedaten löschst." "in the browser until you delete the site data there."
}

bericht_ausgeben() {
  [ "$BERICHT_FERTIG" = 1 ] && return 0
  BERICHT_FERTIG=1
  local text
  text="$(bericht_text)"
  printf '\n%s\n' "$text"
  if [ -n "$BERICHT_DATEI" ]; then
    # macOS fragt vor dem Schreibtisch um Erlaubnis; abgelehnt landet der Bericht im Benutzerordner
    local ziel
    for ziel in "$BERICHT_DATEI" "$HOME/$(basename "$BERICHT_DATEI")"; do
      if { printf '%s\n' "$text" > "$ziel"; } 2>/dev/null; then info "$(L "Bericht gespeichert: ${ziel}" "Report saved: ${ziel}")"; return 0; fi
      warn "$(L "Bericht ließ sich nicht speichern: ${ziel}" "The report could not be saved: ${ziel}")"
    done
  fi
}

am_ende() {  # trap EXIT: auch bei Abbruch entsteht ein Bericht, sobald etwas geändert wurde
  if [ "$GEAENDERT" = 1 ]; then bericht_ausgeben; fi
}

# ---------------------------------------------------------------- Ablauf
uebersicht() {
  titel "$(L "Übersicht" "Overview")"
  info "$(L "genUt-Ordner: ${ORT}" "genUt folder: ${ORT}")"
  info "$(L "Das wird entfernt: der genUt-Ordner mit Programm, Python-Umgebung (.venv), Node-Paketen, Einstellungen," "This will be removed: the genUt folder with the program, the Python environment (.venv), Node packages, settings,")"
  info "$(L "  Schlüsseldatei (.env) und Startbefehlen. Eigene Dateien, die du dazugelegt hast, bleiben." "  the key file (.env) and start commands. Files of your own that you put there stay.")"
  info "$(L "Das bleibt: Claude, Ollama, uv/Python und Git. Der Bericht am Ende sagt, wie du sie selbst entfernst." "This stays: Claude, Ollama, uv/Python and Git. The report at the end tells you how to remove them yourself.")"
  if [ "$ANZAHL" -gt 0 ]; then
    info "$(L "Projekte: ${ANZAHL} in ${PROJ} (bleiben, wenn du nichts anderes sagst)" "Projects: ${ANZAHL} in ${PROJ} (they stay unless you say otherwise)")"
  else
    info "$(L "Projekte: keine" "Projects: none")"
  fi
  if [ -n "$MANIFEST_HINWEIS" ]; then warn "$MANIFEST_HINWEIS"; fi
}

fragen() {  # Rückfragen 2–4 (contracts/skripte.md); 3 = abgebrochen
  local antwort
  if [ "$ANZAHL" -gt 0 ] && ! zip_entschieden; then
    if frage "$(L "Projekte vorher als Zip sichern?" "Save your projects as a zip first?")" j; then
      local vorschlag
      vorschlag="$(schreibtisch)"
      while :; do
        antwort="$(eingabe "$(L "Wohin? [${vorschlag}]" "Where to? [${vorschlag}]")")"
        [ -n "$antwort" ] || antwort="$vorschlag"
        case "$antwort" in "~") antwort="$HOME" ;; "~/"*) antwort="$HOME/${antwort#\~/}" ;; esac
        if zip_ziel_pruefen "$antwort"; then ZIP_ZIEL="$antwort"; break; fi
        warn "$ZIP_FEHLER"
      done
    else
      KEIN_ZIP=1
    fi
  fi
  if [ "$ANZAHL" -gt 0 ] && [ -z "$PROJEKTE_WAHL" ]; then
    PROJEKTE_WAHL=behalten
    if frage "$(L "Projekte löschen?" "Delete the projects?")" n; then
      antwort="$(eingabe "$(L "Wirklich alle ${ANZAHL} Projekte löschen? Tippe: löschen" "Really delete all ${ANZAHL} projects? Type: delete")")"
      if [ "$antwort" = "$(L löschen delete)" ] || [ "$antwort" = "$(L loeschen delete)" ]; then PROJEKTE_WAHL=loeschen
      else info "$(L "Die Projekte bleiben." "The projects stay.")"; fi
    fi
  fi
  if [ "$JA" = 0 ]; then
    if ! frage "$(L "genUt jetzt deinstallieren?" "Uninstall genUt now?")" n; then info "$(L "Abgebrochen, nichts wurde geändert." "Cancelled, nothing was changed.")"; return 3; fi
  fi
  return 0
}

genut_stoppen() {  # Schritt 5; 0 = weiter, sonst Exit-Code
  local pid
  if [ -n "$WARTE_AUF" ]; then
    info "$(L "Warte, bis genUt sich beendet hat …" "Waiting for genUt to close …")"
    if ! warten "$WARTE_AUF" 300; then
      pid="$(laufender_server)" || pid=""
      if [ "$pid" = "$WARTE_AUF" ]; then
        beenden "$pid" || { fehler "$(L "genUt (PID ${pid}) ließ sich nicht beenden. Es wurde nichts gelöscht." "genUt (PID ${pid}) could not be closed. Nothing was deleted.")"; return 1; }
      else
        fehler "$(L "Prozess ${WARTE_AUF} läuft noch. Es wurde nichts gelöscht." "Process ${WARTE_AUF} is still running. Nothing was deleted.")"; return 2
      fi
    fi
  fi
  pid="$(laufender_server)" || return 0
  if [ "$INTERAKTIV" = 1 ]; then
    if ! frage "$(L "genUt läuft gerade (PID ${pid}). Jetzt beenden?" "genUt is running (PID ${pid}). Close it now?")" j; then
      info "$(L "Abgebrochen, nichts wurde geändert." "Cancelled, nothing was changed.")"; return 3
    fi
  elif [ -z "$WARTE_AUF" ]; then
    fehler "$(L "genUt läuft gerade (PID ${pid}). Beende genUt zuerst. Es wurde nichts geändert." "genUt is running (PID ${pid}). Close genUt first. Nothing was changed.")"
    return 2
  fi
  info "$(L "Beende genUt (PID ${pid}) …" "Closing genUt (PID ${pid}) …")"
  beenden "$pid" || { fehler "$(L "genUt (PID ${pid}) ließ sich nicht beenden. Es wurde nichts gelöscht." "genUt (PID ${pid}) could not be closed. Nothing was deleted.")"; return 1; }
  ok "$(L "genUt ist beendet." "genUt has been closed.")"
  return 0
}

sichern() {  # Schritt 6; 0 = weiter, sonst Exit-Code (bis hier ist nichts gelöscht)
  [ -n "$ZIP_ZIEL" ] || return 0
  if [ "$ANZAHL" = 0 ]; then info "$(L "Keine Projekte, kein Zip nötig." "No projects, no zip needed.")"; return 0; fi
  local ziel="$ZIP_ZIEL" antwort
  while :; do
    if zip_anlegen "$ziel"; then return 0; fi
    if [ "$INTERAKTIV" = 0 ]; then fehler "$(L "Zip fehlgeschlagen: ${ZIP_FEHLER} Es wurde nichts gelöscht." "The zip failed: ${ZIP_FEHLER} Nothing was deleted.")"; return 1; fi
    antwort="$(eingabe "$(L "Zip fehlgeschlagen: ${ZIP_FEHLER} Anderes Ziel (z), ohne Zip weiter (w) oder abbrechen (A)?" "The zip failed: ${ZIP_FEHLER} Another target (t), continue without a zip (w) or cancel (C)?")")"
    case "$antwort" in
      z|Z|t|T) ziel="$(eingabe "$(L "Wohin?" "Where to?")")"
           case "$ziel" in "~") ziel="$HOME" ;; "~/"*) ziel="$HOME/${ziel#\~/}" ;; esac ;;
      w|W) ZIP_ZIEL=""; return 0 ;;
      *) info "$(L "Abgebrochen, nichts wurde gelöscht." "Cancelled, nothing was deleted.")"; return 3 ;;
    esac
  done
}

entfernen() {  # Schritt 7: Projekte (falls gewählt) → außen → Wurzel → Merkmale → eigene Skripte
  GEAENDERT=1
  titel "$(L "Entfernen" "Removing")"
  if [ "$PROJ_INNEN" = 1 ] && [ "$PROJEKTE_WAHL" = behalten ] && [ -d "$PROJ" ]; then BEHALTEN_INNEN=1; fi
  if [ -e "$WURZEL/LIESMICH.txt" ] && ! ist_rest; then LIESMICH_FREMD=1; geblieben "$WURZEL/LIESMICH.txt"; fi
  if [ "$PROJEKTE_WAHL" = loeschen ] && { [ "$PROJ_INNEN" = 0 ] || [ "$ANZAHL" -gt 0 ]; }; then
    info "$(L "Lösche die Projekte in ${PROJ} …" "Deleting the projects in ${PROJ} …")"; projekte_loeschen
  elif [ "$ANZAHL" -gt 0 ] || [ "$BEHALTEN_INNEN" = 1 ]; then
    PROJ_ERGEBNIS=behalten
  elif [ "$PROJ_INNEN" = 1 ] && [ -d "$PROJ" ]; then   # keine Projekte: Reste von genUt weg, Fremdes bleibt
    projektreste_loeschen
    if [ -d "$PROJ" ]; then geblieben "$PROJ"; fi
  fi
  aussen_entfernen
  bekannte_eintraege_entfernen
  info "$(L "Lösche den genUt-Ordner ${ORT} …" "Deleting the genUt folder ${ORT} …")"
  leeren "$WURZEL"
  liesmich_schreiben
  weg "$WURZEL/genut"; weg "$WURZEL/pyproject.toml"; weg "$WURZEL/setup.sh"; weg "$WURZEL/setup.ps1"
  weg "$WURZEL/deinstallieren.ps1"; weg "$WURZEL/deinstallieren.bat"
  if [ "$BEHALTEN_INNEN" = 1 ]; then
    if [ "$INNEN_GEBLIEBEN" = 1 ]; then entfernt "$(L "alles von genUt im Ordner ${WURZEL}; „${PROJ#"$WURZEL"/}“ und LIESMICH.txt bleiben" "everything from genUt in the folder ${WURZEL}; “${PROJ#"$WURZEL"/}” and LIESMICH.txt stay")"
    else entfernt "$(L "alles im genUt-Ordner ${WURZEL} außer „${PROJ#"$WURZEL"/}“ und LIESMICH.txt" "everything in the genUt folder ${WURZEL} except “${PROJ#"$WURZEL"/}” and LIESMICH.txt")"; fi
    if [ -f "$SKRIPT" ] && [ "$(dirname "$SKRIPT")" = "$WURZEL" ]; then rm -f -- "$SKRIPT"; fi
  elif [ "$INNEN_GEBLIEBEN" = 1 ]; then
    entfernt "$(L "alles von genUt im Ordner ${WURZEL}" "everything from genUt in the folder ${WURZEL}")"
    if [ -f "$SKRIPT" ] && [ "$(dirname "$SKRIPT")" = "$WURZEL" ]; then rm -f -- "$SKRIPT"; fi
  else
    weg "$WURZEL/LIESMICH.txt"
    if [ -f "$SKRIPT" ] && [ "$(dirname "$SKRIPT")" = "$WURZEL" ]; then rm -f -- "$SKRIPT"; fi
    if rmdir "$WURZEL" 2>/dev/null; then
      [ -n "$APP" ] || entfernt "$(L "${WURZEL} (genUt-Ordner mit Programm, Python-Umgebung, Node-Paketen, Einstellungen, Schlüsseldatei und Startbefehlen)" "${WURZEL} (genUt folder with the program, Python environment, Node packages, settings, key file and start commands)")"
    elif [ -d "$WURZEL" ]; then
      uebrig "$WURZEL" "$(L "Ordner ist nicht leer" "the folder is not empty")"
    fi
  fi
  paket_entfernen
}

main() {
  sprache_bestimmen "$@"
  farben
  local code
  schalter "$@"; code=$?
  if [ "$code" = 10 ]; then return 0; fi
  if [ "$code" != 0 ]; then return 1; fi

  SKRIPT="${BASH_SOURCE[0]}"
  WURZEL_ROH="$(cd "$(dirname "$SKRIPT")" && pwd)"
  WURZEL="$(echter_ordner "$WURZEL_ROH")"
  SKRIPT="$WURZEL/$(basename "$SKRIPT")"
  DATEN="$WURZEL"; ORT="$WURZEL"
  case "$WURZEL" in   # dieselbe Regel wie in setup.sh und config.app_paket()
    *?.app/Contents/Resources/genut)
      APP="${WURZEL%/Contents/Resources/genut}"; ORT="$APP"; DATEN="$HOME/Library/Application Support/genUt" ;;
  esac
  case "$(uname -s)" in Darwin|Linux) ;; *) fehler "$(L "Dieses Skript ist für macOS und Linux. Unter Windows: deinstallieren.bat" "This script is for macOS and Linux. On Windows: deinstallieren.bat")"; return 2 ;; esac
  printf '%s%s%s\n' "$B" "$(L "genUt – Deinstallation" "genUt – Uninstall")" "$N"

  # ---- Prüfungen, vor jeder Änderung (data-model „Zustände der Prüfung“)
  if [ "$WURZEL" = / ] || [ "$WURZEL" = "$(home_echt)" ] || unter "$(home_echt)" "$WURZEL"; then
    fehler "$(L "${WURZEL} ist keine genUt-Installation. Es wurde nichts geändert." "${WURZEL} is not a genUt installation. Nothing was changed.")"; return 2
  fi
  if ! ist_genut; then
    if ist_rest; then
      ok "$(L "genUt ist hier schon entfernt (siehe LIESMICH.txt). Es wurde nichts geändert." "genUt has already been removed here (see LIESMICH.txt). Nothing was changed.")"
      return 0
    fi
    fehler "$(L "${WURZEL} ist keine genUt-Installation (es fehlen pyproject.toml, genut/ oder setup.sh)." "${WURZEL} is not a genUt installation (pyproject.toml, genut/ or setup.sh is missing).")"
    fehler "$(L "Das Skript muss im genUt-Ordner liegen. Es wurde nichts geändert." "The script has to be in the genUt folder. Nothing was changed.")"
    return 2
  fi
  if ist_git; then
    fehler "$(L "${WURZEL} ist ein Git-Arbeitsordner. Die Deinstallation löscht hier nichts." "${WURZEL} is a Git working folder. The uninstaller deletes nothing here.")"
    fehler "$(L "Lösche den Ordner selbst, wenn du ihn nicht mehr brauchst." "Delete the folder yourself when you no longer need it.")"
    return 2
  fi
  if ist_schule; then
    info "$(L "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt." "The school version runs as a Docker image on a server operated by an administrator.")"
    info "$(L "Dieses Skript entfernt sie nicht. Anleitung: docs/schule/" "This script does not remove it. Instructions: docs/schule/")"
    return 0
  fi
  if ! projektordner; then
    fehler "$(L "Der Projektordner ${PROJ} ist ungültig (Benutzerordner, Laufwerk oder enthält genUt). Es wurde nichts geändert." "The projects folder ${PROJ} is not valid (home folder, drive or contains genUt). Nothing was changed.")"
    return 2
  fi
  manifest_lesen

  if [ -t 0 ] && [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then INTERAKTIV=1; fi
  if [ "$INTERAKTIV" = 0 ]; then
    if [ "$JA" = 0 ]; then fehler "$(L "Ohne Terminal braucht das Skript --ja (Hilfe: --hilfe). Es wurde nichts geändert." "Without a terminal the script needs --ja (help: --hilfe). Nothing was changed.")"; return 2; fi
    if [ "$ANZAHL" -gt 0 ] && { ! zip_entschieden || [ -z "$PROJEKTE_WAHL" ]; }; then
      fehler "$(L "Es gibt ${ANZAHL} Projekte: Ohne Terminal braucht das Skript --zip <ordner>, --zip-vorhanden <datei>" "There are ${ANZAHL} projects: without a terminal the script needs --zip <folder>, --zip-vorhanden <file>")"
      fehler "$(L "oder --kein-zip und --projekte behalten|loeschen. Es wurde nichts geändert." "or --kein-zip and --projekte behalten|loeschen. Nothing was changed.")"
      return 2
    fi
    if [ -n "$ZIP_ZIEL" ] && [ "$ANZAHL" -gt 0 ] && ! zip_ziel_pruefen "$ZIP_ZIEL"; then
      fehler "$(L "Zip-Ziel ungültig: ${ZIP_FEHLER} Es wurde nichts geändert." "The zip target is not valid: ${ZIP_FEHLER} Nothing was changed.")"; return 2
    fi
  fi
  if [ -n "$ZIP_VORHANDEN" ]; then ZIP_PFAD="$ZIP_VORHANDEN"; fi

  uebersicht
  fragen || return $?
  genut_stoppen || return $?
  sichern || return $?
  fenster_schliessen

  trap am_ende EXIT
  trap 'ABGEBROCHEN=1; exit 1' INT TERM HUP
  entfernen
  bericht_ausgeben
  case "$PWD/" in "$WURZEL"/*|"$WURZEL_ROH"/*)
    [ -d "$WURZEL" ] || info "$(L "Dein Terminal steht noch im gelöschten Ordner. Tippe:  cd ~" "Your terminal is still in the deleted folder. Type:  cd ~")" ;;
  esac
  if [ -n "$UEBRIG" ]; then warn "$(L "Fertig, aber nicht alles ließ sich entfernen (siehe „Nicht entfernt“)." "Done, but not everything could be removed (see “Not removed”).")"; return 1; fi
  ok "$(L "genUt ist entfernt." "genUt has been removed.")"
  if [ -n "$GEBLIEBEN" ]; then info "$(L "Was nicht zu genUt gehört, ist geblieben (siehe „Nicht entfernt“)." "What does not belong to genUt has stayed (see “Not removed”).")"; fi
  return 0
}

main "$@"; exit $?
