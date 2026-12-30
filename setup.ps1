# genUt – Einrichtung für Windows
#
#   setup.bat                                 (Doppelklick) genUt einrichten; die KI wählst du danach in genUt
#   setup.bat -Nur lokal                      Schalter reicht setup.bat weiter (auch --nur lokal wie bei setup.sh)
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Nur gemini
#
# Installiert nichts systemweit. Python und Node.js landen bei Bedarf im genUt-Ordner (keine
# Admin-Rechte nötig). Die KI richtet man in genUt ein, danach fragt das Setup nicht. Nur auf ausdrücklichen Wunsch
# (-Nur claude|gemini|lokal, -LokalModell, -Standard, GEMINI_API_KEY) richtet es eine ein und
# setzt die Standard-KI für neue Projekte. Was sich in Python prüfen lässt (Zustand,
# Modellvorschläge, Schlüssel), fragt es über `python -m genut ki …` ab (specs/005b-ein-genut/contracts/cli.md).
# Ablauf wie setup.sh. Läuft mit Windows PowerShell 5.1 und PowerShell 7.
#
# Bewusst ohne param()-Block: Die Schalter werden von Hand gelesen, damit auch die Schreibweise von setup.sh
# (--nur lokal, --nur=lokal) über setup.bat ankommt.
#
# Hinweise für Windows PowerShell 5.1: keine typografischen Anführungszeichen in Zeichenketten (PowerShell hält
# sie für normale), Programme mit Leerzeichen im Pfad über Ausfuehren, Ausgabe von Programmen in Funktionen
# mit Rückgabewert immer abfangen (sonst wird sie Teil des Rückgabewerts).

$ErrorActionPreference = "Continue"        # Fehler werden ausdrücklich geprüft (PS 5.1 bricht sonst bei stderr ab)
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest ist sonst sehr langsam
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
Set-Location -LiteralPath $PSScriptRoot
$Wurzel = (Get-Location).Path
$Utf8 = New-Object System.Text.UTF8Encoding($false)   # ohne BOM

# Python spricht UTF-8 (wie "set PYTHONUTF8=1" in start.bat), PowerShell schreibt und liest ebenso:
# $OutputEncoding gilt für Text, der über stdin an Programme geht (der Gemini-Schlüssel; PS 5.1 nimmt sonst ASCII),
# [Console]::OutputEncoding für das Lesen ihrer Ausgabe (sonst die OEM-Codepage, Umlaute würden verstümmelt).
$env:PYTHONUTF8 = "1"
$OutputEncoding = $Utf8
$AlteKonsole = $null
try { $AlteKonsole = [Console]::OutputEncoding; [Console]::OutputEncoding = $Utf8 } catch { $AlteKonsole = $null }

$Interaktiv = $false   # wird nach den Schaltern bestimmt
$Gui = $false          # Protokoll-Modus für den grafischen Installer (-Gui)
$EndeText = ""

# ---------------------------------------------------------------- Sprache (017)
# -Sprache de|en, sonst GENUT_SPRACHE, sonst die Sprache von Windows. `python -m genut` bekommt sie über GENUT_SPRACHE.
# Gleich in deinstallieren.ps1.
$AlteSprache = $env:GENUT_SPRACHE
function SpracheBestimmen([object[]]$schalter) {
    $s = ""
    if (@("de", "en") -contains $env:GENUT_SPRACHE) { $s = $env:GENUT_SPRACHE }
    for ($n = 0; $n -lt $schalter.Count; $n++) {
        if ([string]$schalter[$n] -match '^--?sprache(?:[=:](.*))?$') {
            if ($Matches[1]) { $s = $Matches[1] } elseif ($n + 1 -lt $schalter.Count) { $s = [string]$schalter[$n + 1] }
        }
    }
    if (-not $s) { $s = [Globalization.CultureInfo]::CurrentUICulture.Name }
    if ($s -like "de*") { return "de" }
    return "en"
}
$Sprache = SpracheBestimmen @($args)
$env:GENUT_SPRACHE = $Sprache
function L([string]$de, [string]$en) { if ($Sprache -eq "en") { return $en } else { return $de } }   # L "deutsch" "english"

# ---------------------------------------------------------------- Ausgabe
function Titel([string]$t) { Write-Host ""; Write-Host "== $t ==" -ForegroundColor White }
function Schritt([string]$kennung, [string]$t) { Zeitmarke $kennung; if ($Gui) { Proto "SCHRITT" @($kennung, $t) } else { Titel $t } }
function Info([string]$t)  { if ($Gui) { Proto "INFO" @($t) } else { Write-Host "> $t" -ForegroundColor Cyan } }
function Ok([string]$t)    { if ($Gui) { Proto "OK" @($t) } else { Write-Host "OK $t" -ForegroundColor Green } }
function Warn([string]$t)  { if ($Gui) { Proto "WARN" @($t) } else { Write-Host "!  $t" -ForegroundColor Yellow } }
function Zeile([string]$t) { if ($Gui) { Proto "INFO" @($t) } else { Write-Host $t } }   # Text ohne Zeichen davor
function Notiz([string]$t) { if ($Gui) { Proto "LOG" @($t) } else { Info $t } }   # im Installer nur unter "Technische Details"
function Fortschritt([string]$wert, [string]$t) { if ($Gui) { Proto "FORTSCHRITT" @($wert, $t) } }   # "-" = Dauer unbekannt
$ZeitSchritt = ""; $ZeitUhr = [System.Diagnostics.Stopwatch]::StartNew()
function Zeitmarke([string]$kennung) {   # Dauer je Schritt in Sekunden -> .werkzeuge\setup-zeiten.txt, zum Vergleichen
    $ordner = Join-Path $Wurzel ".werkzeuge"
    if ($script:ZeitSchritt -and (Test-Path -LiteralPath $ordner)) {
        try { [IO.File]::AppendAllText((Join-Path $ordner "setup-zeiten.txt"), "$($script:ZeitSchritt)`t$([int]$script:ZeitUhr.Elapsed.TotalSeconds)`n") } catch { }
    }
    $script:ZeitSchritt = $kennung; $script:ZeitUhr.Restart()
}
function Beenden([int]$code) {
    if ($code -ne 0) { VenvZurueck }
    if ($Gui) {
        $t = $script:EndeText
        if (-not $t) { if ($code -eq 0) { $t = (L "genUt ist eingerichtet" "genUt is set up") } else { $t = (L "Unerwarteter Fehler beim Einrichten (Code $code)" "Unexpected error while setting up (code $code)") } }
        Proto "ENDE" @("$code", $t)
        exit $code
    }
    if ($Interaktiv) { Read-Host (L "Enter zum Schließen" "Press Enter to close") | Out-Null }
    if ($AlteKonsole) { try { [Console]::OutputEncoding = $AlteKonsole } catch { } }
    $env:GENUT_SPRACHE = $AlteSprache
    exit $code
}
function Abbruch([string]$t) {
    if ($Gui) { $script:EndeText = $t; Beenden 1 }
    Write-Host "X  $t" -ForegroundColor Red
    Beenden 1
}

# ---------------------------------------------------------------- Protokoll für den Installer (015)
# Eine Zeile je Ereignis, Felder mit Tab getrennt, UTF-8, nur LF; Antworten kommen über stdin. Gleiche Kennungen und
# Reihenfolge wie setup.sh (specs/015-website-installer/contracts/setup-protokoll.md).
#
# Windows: Solange ein Lesevorgang auf stdin offen ist, bleibt jedes Programm beim Start hängen, das dieses stdin erbt.
# Deshalb liest das Skript nie im Hintergrund.
$ProtoAus = $null; $ProtoEin = $null

function ProtokollStart {
    $script:Gui = $true
    $script:ProtoAus = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $Utf8)
    $script:ProtoAus.AutoFlush = $true
    $script:ProtoEin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $Utf8)
    Proto "PROTO" @("1")
}

function Proto([string]$ereignis, [string[]]$felder) {
    $aus = $ereignis
    foreach ($f in $felder) {
        $f = "$f" -replace '[\t\r\n]', ' '
        # Verweise auf das Terminal helfen im Fenster nicht
        $f = $f -replace ' (oder|or) \.\\setup\.ps1 -.*$', ''
        $aus += "`t" + $f
    }
    $script:ProtoAus.Write($aus + "`n")
}

function AntwortLesen {   # nächste Zeile des Installers; hat er stdin geschlossen, endet das Setup mit 130
    $a = $script:ProtoEin.ReadLine()
    if ($null -eq $a) { $script:EndeText = (L "Abgebrochen" "Cancelled"); Beenden 130 }
    return [string]$a
}

function LogZeile([string]$z) {   # Ausgabe eines Programms ohne Farben, höchstens 300 Zeichen
    $z = ($z -replace '\x1b\[[0-9;?]*[A-Za-z]', '') -replace '[\x00-\x08\x0b-\x1f]', ''
    if (-not $z.Trim()) { return }
    if ($z.Length -gt 300) { $z = $z.Substring(0, 300) }
    Proto "LOG" @($z)
}

function ProzessStarten([string]$exe, [string]$argumente) {   # ohne Fenster, mit eigenem stdin, stdout und stderr
    $i = New-Object System.Diagnostics.ProcessStartInfo
    $i.FileName = $exe; $i.Arguments = $argumente; $i.WorkingDirectory = $Wurzel
    $i.UseShellExecute = $false; $i.CreateNoWindow = $true
    $i.RedirectStandardInput = $true; $i.RedirectStandardOutput = $true; $i.RedirectStandardError = $true
    $i.StandardOutputEncoding = $Utf8; $i.StandardErrorEncoding = $Utf8
    return [System.Diagnostics.Process]::Start($i)
}

function AusfuehrenGui([string]$exe, [string]$argumente) {   # -> Exit-Code; Ausgabe als LOG
    try {
        $p = ProzessStarten $exe $argumente
        $p.StandardInput.Close()
        $leser = @($p.StandardOutput, $p.StandardError)
        $offen = [System.Threading.Tasks.Task[]]@($leser[0].ReadLineAsync(), $leser[1].ReadLineAsync())
        $still = 0
        while ($offen.Count -gt 0) {
            $n = [System.Threading.Tasks.Task]::WaitAny($offen, 500)
            if ($n -lt 0) {   # ein Enkelprozess kann die Ausgabe offen halten, obwohl das Programm fertig ist
                if ($p.HasExited) { $still++; if ($still -ge 4) { break } }
                continue
            }
            $z = $offen[$n].Result
            if ($null -eq $z) {
                $rest = 1 - $n
                if ($offen.Count -eq 2) { $offen = [System.Threading.Tasks.Task[]]@($offen[$rest]); $leser = @($leser[$rest]) } else { break }
            } else {
                LogZeile $z
                $offen[$n] = $leser[$n].ReadLineAsync()
            }
        }
        $p.WaitForExit()
        return [int]$p.ExitCode
    } catch {
        Warn (L "$exe ließ sich nicht starten: $_" "$exe could not be started: $_")
        return -1
    }
}

# ---------------------------------------------------------------- Ordner und Umgebung (020)
function OrdnerWeg([string]$rel) {   # auch mit Pfaden über 260 Zeichen (node_modules)
    $voll = Join-Path $Wurzel $rel
    if (-not (Test-Path -LiteralPath $voll)) { return }
    $lang = "\\?\" + $voll; if ($voll.StartsWith("\\")) { $lang = "\\?\UNC\" + $voll.Substring(2) }
    try { [IO.Directory]::Delete($lang, $true) } catch { Remove-Item -LiteralPath $voll -Recurse -Force -ErrorAction SilentlyContinue }
}
function OrdnerNach([string]$von, [string]$nach) {   # -> $true; ein Virenscanner hält neue Dateien manchmal kurz fest
    for ($n = 0; $n -lt 20; $n++) {
        try { [IO.Directory]::Move((Join-Path $Wurzel $von), (Join-Path $Wurzel $nach)); return $true } catch { $script:OrdnerFehler = "$_"; Start-Sleep -Milliseconds 500 }
    }
    return $false
}
# Beim Einsetzen des mitgebrachten Python wartet die alte Umgebung in .werkzeuge\venv-vorher (installer: tausch.go kennt den Ort auch)
function VenvZurueck {
    if (-not (Test-Path -LiteralPath (Join-Path $Wurzel ".werkzeuge\venv-vorher"))) { return }
    OrdnerWeg ".venv"
    OrdnerNach ".werkzeuge\venv-vorher" ".venv" | Out-Null
}

# ---------------------------------------------------------------- Manifest (011)
# ManifestEintrag @(art, eigentum, feld ...): haelt in .werkzeuge\installation.tsv fest, was das Setup angelegt oder
# installiert hat; deinstallieren.ps1 liest es (Format: specs/011-deinstallation/data-model.md, Manifest). Gleiche
# Regeln wie manifest_eintrag in setup.sh: gleiche Zeile nie doppelt, format/version/geaendert werden ersetzt, andere
# Zeilen bleiben, atomar ueber .neu + Move-Item, UTF-8 ohne BOM und nur LF. Ein Fehler ist nur eine Warnung.
$ManifestKopf = '# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern.'
function ManifestEintrag([string[]]$teile) {
    try {
        if ($teile.Count -lt 3) { Warn (L "Manifest: Eintrag unvollstaendig, uebersprungen." "Manifest: incomplete entry, skipped."); return }
        foreach ($t in $teile) {
            if ([string]::IsNullOrEmpty($t) -or $t.Contains("`t") -or $t.Contains("`n") -or $t.Contains("`r")) {
                Warn (L "Manifest: Eintrag mit leerem Feld, Tab oder Zeilenumbruch uebersprungen ($($teile[0]) $($teile[1]))." "Manifest: skipped an entry with an empty field, tab or line break ($($teile[0]) $($teile[1])).")
                return
            }
        }
        $neu = "eintrag`t" + ($teile -join "`t")
        $datei = Join-Path (Join-Path $Wurzel ".werkzeuge") "installation.tsv"
        $behalten = New-Object System.Collections.Generic.List[string]
        $haben = $false
        $fmt = $null
        if (Test-Path -LiteralPath $datei) {
            foreach ($z in ([IO.File]::ReadAllText($datei, $Utf8) -split "`n")) {
                $z = $z.TrimEnd("`r")
                if ($z -eq "" -or $z -ceq $ManifestKopf) { continue }
                if ($z.StartsWith("format`t", [StringComparison]::Ordinal)) { $fmt = $z.Substring(7); continue }
                if ($z.StartsWith("version`t", [StringComparison]::Ordinal) -or $z.StartsWith("geaendert`t", [StringComparison]::Ordinal)) { continue }
                $behalten.Add($z)
                if ($z -ceq $neu) { $haben = $true }
            }
            if ($fmt -and $fmt -ne "1") { Warn (L "Manifest: unbekanntes Format ($fmt), nichts geschrieben." "Manifest: unknown format ($fmt), nothing written."); return }
        }
        $ver = "unbekannt"
        $pyproject = Join-Path $Wurzel "pyproject.toml"
        if (Test-Path -LiteralPath $pyproject) {
            $m = [regex]::Match([IO.File]::ReadAllText($pyproject, $Utf8), '(?m)^version\s*=\s*"([^"]*)"')
            if ($m.Success) { $ver = $m.Groups[1].Value }
        }
        $zeit = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
        $zeilen = New-Object System.Collections.Generic.List[string]
        $zeilen.Add($ManifestKopf); $zeilen.Add("format`t1"); $zeilen.Add("version`t$ver"); $zeilen.Add("geaendert`t$zeit")
        foreach ($z in $behalten) { $zeilen.Add($z) }
        if (-not $haben) { $zeilen.Add($neu) }
        New-Item -ItemType Directory -Force -Path (Split-Path $datei) | Out-Null
        [IO.File]::WriteAllText("$datei.neu", (($zeilen -join "`n") + "`n"), $Utf8)
        Move-Item -LiteralPath "$datei.neu" -Destination $datei -Force
    } catch {
        Warn (L "Manifest: .werkzeuge\installation.tsv ließ sich nicht schreiben: $_" "Manifest: .werkzeuge\installation.tsv could not be written: $_")
    }
}

function Hilfe {
    if ($Sprache -eq "en") {
        Write-Output @'
genUt – setup for Windows

  setup.bat                                  set up genUt; you choose the AI in genUt afterwards
  .\setup.ps1 -Nur claude|gemini|lokal       set up only this AI in the console (lokal = local)
  .\setup.ps1 -Nur verknuepfung              only create the entries genUt in the Start menu and on the desktop
  .\setup.ps1 -OhneVerknuepfung              no entries in the Start menu and on the desktop
  .\setup.ps1 -Standard claude|gemini|lokal  choose the default AI for new projects
  .\setup.ps1 -LokalModell gemma3:4b         download a local model without asking
  .\setup.ps1 -Ja                            answer questions about Python and Node.js with "yes"
                                             (installs Claude or Ollama only together with
                                             -Nur claude, -Nur lokal or -LokalModell)
  .\setup.ps1 -Sprache de|en                 language of the setup and of a new genUt (otherwise as in Windows)
  .\setup.ps1 -Version claude                outdated, only a suggestion for the default AI
  .\setup.ps1 -Gui                           for the graphical installer: line protocol instead of text, answers through
                                             stdin, no AI steps (you set up the AI in genUt)
  .\setup.ps1 -Hilfe                         this help

setup.bat passes the same switches on (setup.bat -Nur lokal, also --nur lokal as with setup.sh).
If Windows blocks .\setup.ps1 (execution policy), this always works:
  powershell -ExecutionPolicy Bypass -File setup.ps1 -Nur lokal

Without a console (e.g. in tests) the setup asks nothing and only sets up what is given:
GEMINI_API_KEY as an environment variable, -LokalModell, -Standard.
'@
        return
    }
    Write-Output @'
genUt – Einrichtung für Windows

  setup.bat                                  genUt einrichten; die KI wählst du danach in genUt
  .\setup.ps1 -Nur claude|gemini|lokal       nur diese KI in der Konsole einrichten
  .\setup.ps1 -Nur verknuepfung              nur die Einträge genUt im Startmenü und auf dem Desktop anlegen
  .\setup.ps1 -OhneVerknuepfung              keine Einträge im Startmenü und auf dem Desktop
  .\setup.ps1 -Standard claude|gemini|lokal  Standard-KI für neue Projekte vorgeben
  .\setup.ps1 -LokalModell gemma3:4b         lokales Modell ohne Rückfrage laden
  .\setup.ps1 -Ja                            Rückfragen zu Python und Node.js mit "ja" beantworten
                                             (installiert Claude oder Ollama nur zusammen mit
                                             -Nur claude, -Nur lokal oder -LokalModell)
  .\setup.ps1 -Sprache de|en                 Sprache des Setups und eines neuen genUt (sonst wie Windows)
  .\setup.ps1 -Version claude                alt, nur Vorschlag für die Standard-KI
  .\setup.ps1 -Gui                           für den grafischen Installer: Zeilenprotokoll statt Text, Antworten über
                                             stdin, keine KI-Schritte (die KI richtet man in genUt ein) (specs/015-website-installer/contracts/setup-protokoll.md)
  .\setup.ps1 -Hilfe                         diese Hilfe

setup.bat reicht dieselben Schalter weiter (setup.bat -Nur lokal, auch --nur lokal wie bei setup.sh).
Sperrt Windows .\setup.ps1 (Ausführungsrichtlinie), geht immer:
  powershell -ExecutionPolicy Bypass -File setup.ps1 -Nur lokal

Ohne Konsole (z. B. in Tests) fragt das Setup nichts und richtet nur ein, was vorgegeben ist:
GEMINI_API_KEY als Umgebungsvariable, -LokalModell, -Standard.
'@
}

# ---------------------------------------------------------------- Schalter
# -Nur lokal, --nur lokal, --nur=lokal, -Nur:lokal; Groß- und Kleinschreibung egal
$Nur = ""; $Standard = ""; $LokalModell = ""; $AltVersion = ""; $AltVorschlag = ""; $Ja = $false; $OhneVerknuepfung = $false
$Rest = @($args)
$i = 0
while ($i -lt $Rest.Count) {
    $roh = [string]$Rest[$i]
    $name = $roh; $wert = $null
    if ($roh -match '^(--?[A-Za-z][A-Za-z-]*)[=:](.*)$') {
        $name = $Matches[1]
        if ($Matches[2] -ne "") { $wert = $Matches[2] }
    }
    $schalter = ""
    if ($name.StartsWith("-")) { $schalter = ($name -replace "-", "").ToLowerInvariant() }
    if (@("nur", "standard", "lokalmodell", "version", "sprache") -contains $schalter) {
        if ($null -eq $wert) {
            if ($i + 1 -ge $Rest.Count -or ([string]$Rest[$i + 1]) -eq "") { Abbruch (L "$name braucht einen Wert (Hilfe: .\setup.ps1 -Hilfe)" "$name needs a value (help: .\setup.ps1 -Hilfe)") }
            $i++
            $wert = [string]$Rest[$i]
        }
        if ($schalter -eq "nur") { $Nur = $wert.ToLowerInvariant() }
        elseif ($schalter -eq "standard") { $Standard = $wert.ToLowerInvariant() }
        elseif ($schalter -eq "lokalmodell") { $LokalModell = $wert }
        elseif ($schalter -eq "sprache") {   # gilt schon, siehe SpracheBestimmen
            if (@("de", "en") -notcontains $wert) { Abbruch (L "-Sprache kennt de und en (nicht '$wert')" "-Sprache accepts de and en (not '$wert')") }
        }
        else { $AltVersion = $wert.ToLowerInvariant() }
    } elseif (@("ja", "yes", "y") -contains $schalter) {
        $Ja = $true
    } elseif ($schalter -eq "ohneverknuepfung") {
        $OhneVerknuepfung = $true
    } elseif ($schalter -eq "gui") {
        if (-not $Gui) { ProtokollStart }
    } elseif (@("hilfe", "help", "h") -contains $schalter -or $roh -eq "/?") {
        Hilfe
        Beenden 0
    } else {
        Abbruch (L "Unbekannte Option: $roh (Hilfe: .\setup.ps1 -Hilfe)" "Unknown option: $roh (help: .\setup.ps1 -Hilfe)")
    }
    $i++
}

# claude | gemini | lokal (auch die internen Namen) -> Name in config.toml
function KiName([string]$n) {
    switch ($n) {
        "claude" { return "claude_code" }
        "claude_code" { return "claude_code" }
        "gemini" { return "gemini" }
        "lokal" { return "ollama" }
        "ollama" { return "ollama" }
    }
    return ""
}
function KiTitel([string]$n) {
    switch ($n) {
        "claude_code" { return "Claude" }
        "gemini" { return "Gemini" }
        "ollama" { return (L "Lokal" "Local") }
    }
    return $n
}

if (@("", "claude", "gemini", "lokal", "verknuepfung") -notcontains $Nur) { Abbruch (L "-Nur kennt claude, gemini, lokal und verknuepfung (nicht '$Nur')" "-Nur accepts claude, gemini, lokal and verknuepfung (not '$Nur')") }
if ($Standard) {
    if (-not (KiName $Standard)) { Abbruch (L "-Standard kennt claude, gemini und lokal (nicht '$Standard')" "-Standard accepts claude, gemini and lokal (not '$Standard')") }
    $Standard = KiName $Standard
}
if ($LokalModell -match '[^A-Za-z0-9._:/-]') { Abbruch (L "Ungültiger Modellname '$LokalModell'" "Invalid model name '$LokalModell'") }
if ($Gui -and ($Standard -or $LokalModell -or ($Nur -and $Nur -ne "verknuepfung"))) { Abbruch (L "-Gui richtet keine KI ein, das geht in genUt." "-Gui does not set up an AI, you do that in genUt.") }
if ($AltVersion) {
    if (-not (KiName $AltVersion)) {
        Warn (L "-Version gibt es nicht mehr, es gibt nur noch ein genUt mit allen KIs. '$AltVersion' wird ignoriert." "-Version no longer exists, there is only one genUt with all AIs. '$AltVersion' is ignored.")
    } elseif ($Standard) {
        Warn (L "-Version ist veraltet und wird neben -Standard ignoriert." "-Version is outdated and ignored next to -Standard.")
    } else {
        $AltVorschlag = KiName $AltVersion
        Warn (L "-Version ist veraltet: '$AltVersion' gilt nur noch als Vorschlag für die Standard-KI." "-Version is outdated: '$AltVersion' only counts as a suggestion for the default AI.")
    }
}

# Interaktiv nur mit Konsole (stdin nicht umgeleitet, nicht -NonInteractive); -Ja beantwortet nur die Rückfragen
# zur Umgebung. In Tests: stdin umleiten (z. B. "" | powershell -File setup.ps1 …) oder -NonInteractive.
if ($Gui) {
    $Interaktiv = $true
} elseif (-not $Ja) {
    $umgeleitet = $true
    try { $umgeleitet = [Console]::IsInputRedirected } catch { $umgeleitet = $true }
    $nichtInteraktiv = @([Environment]::GetCommandLineArgs() | Where-Object { "$_" -match '^-noni' }).Count -gt 0
    if (-not $umgeleitet -and -not $nichtInteraktiv -and [Environment]::UserInteractive) { $Interaktiv = $true }
}

function Frage([string]$text, [string]$vorgabe = "j", [string]$kennung = "frage") {   # -> $true = ja; j/n ist die Antwort bei Enter
    if ($Gui) {
        if ($Ja -and @("py_holen", "node_holen") -contains $kennung) { return $true }
        Proto "FRAGE" @($kennung, $vorgabe, $text)
        $a = AntwortLesen
        if ($a -match '^[jJyY]') { return $true }
        if ($a -match '^[nN]') { return $false }
        return ($vorgabe -eq "j")
    }
    if ($Ja) { return $true }
    if (-not $Interaktiv) { return $false }
    if ($vorgabe -eq "j") { $a = Read-Host "$text $(L "[J/n]" "[Y/n]")" } else { $a = Read-Host "$text $(L "[j/N]" "[y/N]")" }
    if ("$a" -match '^[jJyY]') { return $true }
    if ("$a" -match '^[nN]') { return $false }
    return ($vorgabe -eq "j")
}

# Teil ausdrücklich verlangt (-Nur …, für Lokal auch -LokalModell)?
function Explizit([string]$teil) {
    if ($Nur -eq $teil) { return $true }
    if ($teil -eq "lokal" -and $LokalModell) { return $true }
    return $false
}

# Installation von Claude oder Ollama: interaktiv nach Rückfrage, ohne Konsole nur mit -Ja und ausdrücklichem Teil
function InstallierenErlaubt([string]$text, [string]$teil, [string]$vorgabe = "j", [string]$kennung = "frage") {
    if ($Interaktiv) { return (Frage $text $vorgabe $kennung) }
    if ($Ja -and (Explizit $teil)) { Info (L "$text - ja (-Ja)" "$text - yes (-Ja)"); return $true }
    return $false
}

function Laden([string]$url, [string]$ziel) { Invoke-WebRequest -Uri $url -OutFile $ziel -UseBasicParsing -ErrorAction Stop }
$Arch = "x64"; if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { $Arch = "arm64" }
function Fassung([string]$name) {   # -> Version, Prüfsumme und Adresse aus installer\downloads.txt
    foreach ($z in [IO.File]::ReadAllLines((Join-Path $Wurzel "installer\downloads.txt"))) {
        $t = @($z.Split(" "))
        if ($t[0] -eq $name -and $t[1] -eq "windows-$Arch") { return [pscustomobject]@{ Version = $t[2]; Summe = $t[3]; Url = $t[4] } }
    }
    return $null
}
function Pruefsumme([string]$datei) {
    $strom = [IO.File]::OpenRead($datei)
    try { $h = [Security.Cryptography.SHA256]::Create().ComputeHash($strom) } finally { $strom.Dispose() }
    return ([BitConverter]::ToString($h)).Replace("-", "").ToLowerInvariant()
}
function LadenGeprueft($f, [string]$ziel) {   # -> $true; ohne passende Prüfsumme bleibt keine Datei liegen
    try { Laden $f.Url $ziel } catch { Warn (L "Download fehlgeschlagen: $_" "Download failed: $_"); return $false }
    if ((Pruefsumme $ziel) -eq $f.Summe) { return $true }
    Remove-Item -LiteralPath $ziel -Force -ErrorAction SilentlyContinue
    Warn (L "Die heruntergeladene Datei ist beschädigt oder verändert (Prüfsumme stimmt nicht): $($f.Url)" "The downloaded file is damaged or has been changed (checksum does not match): $($f.Url)")
    return $false
}
function Befehl([string]$name) {
    $c = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return $c.Path }
    return $null
}
function PfadErgaenzen([string]$ordner) {   # Ordner vorne in den PATH dieser Sitzung
    if (-not $ordner) { return }
    $teile = @($env:Path -split ";" | Where-Object { $_ } | ForEach-Object { $_.TrimEnd([char]92) })
    if ($teile -notcontains $ordner.TrimEnd([char]92)) { $env:Path = "$ordner;$env:Path" }
}
function PfadNeuLaden {   # nach einem Installer: PATH aus der Registry dazunehmen (Ergänzungen dieser Sitzung bleiben)
    $env:Path = $env:Path + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function BrowserOeffnen([string]$url) { if ($Gui) { Proto "BROWSER" @($url); return }; try { Start-Process $url -ErrorAction Stop | Out-Null } catch { } }

# Programm im selben Fenster starten (Ein- und Ausgabe direkt an der Konsole, z. B. für Fortschrittsbalken und
# die Anmeldung bei Claude), warten, Exit-Code zurückgeben. Start-Process setzt die Argumente nur mit
# Leerzeichen zusammen, deshalb werden solche mit Leerzeichen hier in Anführungszeichen gesetzt.
function Ausfuehren([string]$exe, [string[]]$argumente) {
    $teile = @($argumente | Where-Object { $null -ne $_ } | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } })
    if ($Gui) { return (AusfuehrenGui $exe ($teile -join " ")) }
    try {
        if ($teile.Count -gt 0) {
            $p = Start-Process -FilePath $exe -ArgumentList ($teile -join " ") -NoNewWindow -PassThru -ErrorAction Stop
        } else {
            $p = Start-Process -FilePath $exe -NoNewWindow -PassThru -ErrorAction Stop
        }
        $null = $p.Handle   # sonst ist ExitCode unter PS 5.1 manchmal leer
        $p.WaitForExit()
        return [int]$p.ExitCode
    } catch {
        Warn (L "$exe ließ sich nicht starten: $_" "$exe could not be started: $_")
        return -1
    }
}

# Offizielle Installer (irm … | iex) in einer eigenen PowerShell: ein "exit" darin beendet nicht dieses Setup.
$PsExe = (Get-Process -Id $PID).Path
function InstallerAusfuehren([string]$url, [string]$name) {   # -> $true, wenn der Installer mit 0 endet
    $skript = Join-Path $Wurzel ".werkzeuge\$name-install.ps1"
    try {
        $inhalt = Invoke-RestMethod -Uri $url -ErrorAction Stop
        [IO.File]::WriteAllText($skript, ([string]$inhalt).TrimStart([char]0xFEFF), (New-Object System.Text.UTF8Encoding($true)))
    } catch {
        Warn (L "Der Installer ließ sich nicht laden ($url): $_" "The installer could not be downloaded ($url): $_")
        return $false
    }
    $code = Ausfuehren $PsExe @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $skript)
    Remove-Item -LiteralPath $skript -Force -ErrorAction SilentlyContinue
    PfadNeuLaden
    return ($code -eq 0)
}

if ($Gui) { Proto "SCHRITT" @("umgebung", (L "Umgebung prüfen" "Checking the system")) } else { Write-Host (L "genUt – Einrichtung (Windows)" "genUt – setup (Windows)") -ForegroundColor White }

# ---------------------------------------------------------------- Version (versionen/AKTIV)
$Aktiv = ""
$aktivDatei = Join-Path $Wurzel "versionen\AKTIV"
if (Test-Path -LiteralPath $aktivDatei) {
    # UTF-8-sicher einlesen (BOM wird erkannt und entfernt), erste nicht leere Zeile
    $Aktiv = [string]([IO.File]::ReadAllLines($aktivDatei, $Utf8) | ForEach-Object { $_.Trim([char]0xFEFF).Trim() } | Where-Object { $_ } | Select-Object -First 1)
}
if ($Aktiv -eq "schule") {
    Info (L "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt." "The school version runs as a Docker image on a server operated by an administrator.")
    Info (L "Dieses Setup richtet sie nicht ein. Anleitung: docs\schule\" "This setup does not install it. Instructions: docs\schule\")
    Beenden 0
}

# ---------------------------------------------------------------- Umgebung für den Start (start.bat und App-Fenster)
$VenvPy = Join-Path $Wurzel ".venv\Scripts\python.exe"
$NodeExe = Join-Path $Wurzel ".werkzeuge\node\node.exe"
$NodeDir = $null

function Zeilen($ausgabe) {   # Ausgabe eines Programms (auch stderr-Zeilen aus 2>&1) als ein Text
    return ((@($ausgabe) | ForEach-Object { "$_" }) -join " ").Trim()
}
function JsonLesen($ausgabe) {
    $text = (@($ausgabe) | ForEach-Object { "$_" }) -join "`n"
    if (-not $text.Trim()) { return $null }
    try { return ($text | ConvertFrom-Json -ErrorAction Stop) } catch { return $null }
}

function KonfigModell {   # [ollama] modell aus config.toml
    $m = & $VenvPy -c "from genut.config import laden; print((laden().get('ollama') or {}).get('modell') or '')" 2>$null
    return (Zeilen $m)
}

$Ollama = ""; $OllamaDir = ""
function OllamaFinden {   # -> $true und PATH ergänzt, wenn ollama da ist
    $o = Befehl "ollama"
    if (-not $o -and $env:LOCALAPPDATA) {
        $k = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
        if (Test-Path -LiteralPath $k) { $o = $k; PfadErgaenzen (Split-Path $k) }
    }
    if (-not $o) { return $false }
    $script:Ollama = $o
    $script:OllamaDir = Split-Path $o
    return $true
}

$OllamaNoetig = $false
function PfadExtra {   # Ordner, die beim Start vor PATH gehören: Node.js des Systems, Ollama (nur mit lokalem Modell)
    $ordner = @()
    if ($script:NodeDir -and $script:NodeDir -ne (Split-Path $script:NodeExe)) { $ordner += $script:NodeDir }
    # nur wenn ein lokales Modell eingetragen ist (sonst braucht genUt Ollama nicht)
    $script:OllamaNoetig = $false
    if ((OllamaFinden) -and (KonfigModell)) {
        $script:OllamaNoetig = $true
        if ($ordner -notcontains $script:OllamaDir) { $ordner += $script:OllamaDir }
    }
    return $ordner
}

# ---------------------------------------------------------------- Einträge im System (013, contracts/setup.md)
# Startmenü und Desktop: genUt.lnk ruft ohne Konsole "python -m genut fenster" auf. Fremde Einträge werden nur nach
# Rückfrage ersetzt, ohne Konsole und mit -Ja nie.
$EintragName = ""; $EintragOrte = @()

function IstGit {   # wie in deinstallieren.ps1: dort würde die Deinstallation verweigern
    if (Test-Path -LiteralPath (Join-Path $Wurzel ".git")) { return $true }
    $git = Befehl "git"
    if (-not $git) { return $false }
    $alt = $env:GIT_DIR; $altBaum = $env:GIT_WORK_TREE
    $env:GIT_DIR = $null; $env:GIT_WORK_TREE = $null
    $antwort = Zeilen (& $git -C $Wurzel rev-parse --is-inside-work-tree 2>$null)
    $env:GIT_DIR = $alt; $env:GIT_WORK_TREE = $altBaum
    return ($antwort -eq "true")
}

function ManifestZeilen {   # Zeilen des Manifests (Format 1), sonst nichts
    $datei = Join-Path $Wurzel ".werkzeuge\installation.tsv"
    if (-not (Test-Path -LiteralPath $datei)) { return @() }
    $z = @([IO.File]::ReadAllText($datei, $Utf8) -split "`n" | ForEach-Object { $_.TrimEnd("`r") } | Where-Object { $_ })
    if (@($z | Where-Object { $_.StartsWith("format`t") -and $_ -ne "format`t1" }).Count -gt 0) { return @() }
    return $z
}
function ImManifest([string]$art, [string]$pfad) { return (@(ManifestZeilen) -contains "eintrag`t$art`tgenut`t$pfad") }
function ManifestEntfernen([string]$art, [string]$pfad) {
    if (-not (ImManifest $art $pfad)) { return }
    $datei = Join-Path $Wurzel ".werkzeuge\installation.tsv"
    $rest = @(ManifestZeilen | Where-Object { $_ -ne "eintrag`t$art`tgenut`t$pfad" })
    try {
        [IO.File]::WriteAllText("$datei.neu", (($rest -join "`n") + "`n"), $Utf8)
        Move-Item -LiteralPath "$datei.neu" -Destination $datei -Force -ErrorAction Stop
    } catch { Warn (L "Manifest: .werkzeuge\installation.tsv ließ sich nicht schreiben: $_" "Manifest: .werkzeuge\installation.tsv could not be written: $_") }
}

function LnkZiel([string]$pfad) {   # Ziel einer Verknüpfung oder ""
    try { return [string](New-Object -ComObject WScript.Shell).CreateShortcut($pfad).TargetPath } catch { return "" }
}

function PfadDateiSchreiben {   # .werkzeuge\fenster\pfad.txt: ein Menüeintrag hat den PATH dieses Fensters nicht
    $cl = Befehl "claude"
    if (-not $cl) { $cl = Zeilen (& $VenvPy -c "from genut.config import laden; print((laden().get('claude_code') or {}).get('befehl') or '')" 2>$null) }
    $alle = @()
    if ($cl -and [IO.Path]::IsPathRooted($cl)) { $alle += (Split-Path $cl) }
    $alle += @(PfadExtra)
    $alle += (Join-Path $env:USERPROFILE ".local\bin")
    $ordner = @()
    foreach ($o in $alle) { if ($o -and $ordner -notcontains $o) { $ordner += $o } }
    try {
        New-Item -ItemType Directory -Force -Path (Join-Path $Wurzel ".werkzeuge\fenster") | Out-Null
        [IO.File]::WriteAllText((Join-Path $Wurzel ".werkzeuge\fenster\pfad.txt"), (($ordner -join "`n") + "`n"), $Utf8)
    } catch { Warn (L "pfad.txt ließ sich nicht schreiben: $_" "pfad.txt could not be written: $_") }
}

function EintragAnlegen([string]$art, [string]$pfad, [string]$name, [string]$symbol) {   # -> $true, wenn er danach da ist
    if (Test-Path -LiteralPath $pfad) {
        $eigen = ImManifest $art $pfad
        if (-not $eigen) {   # Manifest verloren: zeigt er auf diesen Ordner, stammt er von hier
            $eigen = (LnkZiel $pfad).StartsWith($Wurzel.TrimEnd([char]92) + "\", [StringComparison]::OrdinalIgnoreCase)
        }
        if (-not $eigen -and -not ($Interaktiv -and (Frage (L "Es gibt schon einen Eintrag '$name' ($pfad), der nicht von dieser Installation stammt. Bei 'Nein' bleibt er, wie er ist, und dieses genUt startest du mit start.bat in seinem Ordner. Ersetzen?" "There is already an entry '$name' ($pfad) that does not come from this installation. If you choose 'No', it stays as it is and you start this genUt with start.bat in its folder. Replace it?") "n" "verknuepfungen_ersetzen"))) {
            Warn (L "Eintrag nicht angelegt: $pfad gibt es schon und stammt nicht von dieser Installation." "Entry not created: $pfad already exists and does not come from this installation.")
            return $false
        }
    }
    $pyw = Join-Path $Wurzel ".venv\Scripts\pythonw.exe"
    try {
        Remove-Item -LiteralPath $pfad -Force -ErrorAction SilentlyContinue   # sonst blieben alte Angaben (Tastenkürzel …) drin
        New-Item -ItemType Directory -Force -Path (Split-Path $pfad) | Out-Null
        $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($pfad)
        $lnk.TargetPath = $pyw
        $lnk.Arguments = "-X utf8 -m genut fenster"
        $lnk.WorkingDirectory = $Wurzel
        $lnk.IconLocation = (Join-Path $Wurzel "ui\symbol\$symbol.ico") + ",0"
        $lnk.Description = (L "Aus Mitschriften werden Lernseiten" "Turns your notes into study pages")
        $lnk.Save()
    } catch {
        Warn (L "Eintrag nicht angelegt: ${pfad}: $_" "Entry not created: ${pfad}: $_")
        return $false
    }
    $ziel = LnkZiel $pfad
    if (-not $ziel -or -not (Test-Path -LiteralPath $ziel)) {   # WScript.Shell kann nur Zeichen der Windows-Codepage
        Remove-Item -LiteralPath $pfad -Force -ErrorAction SilentlyContinue
        Warn (L "Eintrag nicht angelegt: Der Ordnername enthält Zeichen, die Windows in Verknüpfungen nicht kann ($Wurzel)." "Entry not created: the folder name contains characters that Windows cannot use in shortcuts ($Wurzel).")
        return $false
    }
    return $true
}

function Verknuepfungen {
    if ($OhneVerknuepfung -or ($Nur -and $Nur -ne "verknuepfung")) { return }
    Schritt "verknuepfungen" (L "Verknüpfungen" "Shortcuts")
    if (IstGit) {
        Info (L "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung). Starten mit start.bat." "No entries in the system: this folder is a Git working folder (development). Start it with start.bat.")
        return
    }
    $n = JsonLesen (& $VenvPy -c "import json; from genut.config import WURZEL; from genut.funktionen.fenster import browser, version; n = version.namen(version.aktive_version(WURZEL)); b = browser.finden(); print(json.dumps({'name': n['anzeigename'], 'symbol': n['symbol'], 'browser': b.art if b else ''}))" 2>$null)
    if (-not $n -or -not $n.name) {
        Warn (L "Keine Einträge im System: Das App-Fenster fehlt in dieser Version. Starten mit start.bat." "No entries in the system: the app window is missing in this version. Start it with start.bat.")
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Wurzel ".venv\Scripts\pythonw.exe"))) {
        Warn (L "Keine Einträge im System: pythonw.exe fehlt in der Python-Umgebung. Starten mit start.bat." "No entries in the system: pythonw.exe is missing in the Python environment. Start it with start.bat.")
        return
    }
    PfadDateiSchreiben
    if (-not $n.browser) {
        Warn (L "genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung. Ohne sie öffnet sich genUt als Tab im normalen Browser." "genUt needs Chrome or Edge for its own window and for speech recognition in the oral exam. Without them genUt opens as a tab in your normal browser.")
        $vorgabe = "j"; if ($Gui) { $vorgabe = "n" }
        if ($Interaktiv -and (Frage (L "Download-Seite jetzt öffnen?" "Open the download page now?") $vorgabe "browser_laden")) { BrowserOeffnen "https://www.google.com/chrome/" }
    }
    $name = [string]$n.name
    $programme = [Environment]::GetFolderPath("Programs")
    if ($programme) {
        $pfad = Join-Path $programme "$name.lnk"
        if (EintragAnlegen "startmenue" $pfad $name $n.symbol) {
            ManifestEintrag @("startmenue", "genut", $pfad)
            $script:EintragOrte += (L "im Startmenü" "in the Start menu")
        }
    }
    $desktop = [Environment]::GetFolderPath("Desktop")
    if ($desktop) {
        $pfad = Join-Path $desktop "$name.lnk"
        if (EintragAnlegen "verknuepfung" $pfad $name $n.symbol) {
            ManifestEintrag @("verknuepfung", "genut", $pfad)
            $script:EintragOrte += (L "auf dem Desktop" "on the desktop")
            # Verknüpfung früherer Setups auf start.bat: durch die neue ersetzt
            $alt = Join-Path $desktop "gen_Ut.lnk"
            if ((Test-Path -LiteralPath $alt) -and ((ImManifest "verknuepfung" $alt) -or (LnkZiel $alt) -eq (Join-Path $Wurzel "start.bat"))) {
                Remove-Item -LiteralPath $alt -Force -ErrorAction SilentlyContinue
                if (-not (Test-Path -LiteralPath $alt)) {
                    ManifestEntfernen "verknuepfung" $alt
                    Info (L "Die alte Verknüpfung gen_Ut auf dem Desktop ist durch $name ersetzt." "The old shortcut gen_Ut on the desktop has been replaced by $name.")
                }
            }
        }
    }
    if ($script:EintragOrte.Count -gt 0) {
        $script:EintragName = $name
        Ok (L "Eingerichtet: $name $($script:EintragOrte -join ' und ')" "Set up: $name $($script:EintragOrte -join ' and ')")
    }
}

function Abschluss {   # wie man startet und entfernt, zeigt im Protokoll-Modus der Installer selbst
    if ($Gui) {
    } elseif ($EintragName) {
        Write-Host (L "Starten: $EintragName $($EintragOrte -join ' oder ') - öffnet ein eigenes Fenster, Fenster zu = genUt beendet." "Start: $EintragName $($EintragOrte -join ' or ') - opens its own window, closing the window quits genUt.")
        Write-Host (L "         start.bat für die Fehlersuche (mit sichtbarer Ausgabe)" "       start.bat for troubleshooting (with visible output)")
    } else {
        Write-Host (L "Starten: start.bat doppelklicken – dann öffnet sich genUt im Browser." "Start: double-click start.bat – genUt then opens in your browser.")
    }
    if (-not $Gui) { Write-Host (L "Entfernen: deinstallieren.bat doppelklicken" "Remove: double-click deinstallieren.bat") }
    if ($EintragName -and $Interaktiv -and (Frage (L "genUt jetzt starten?" "Start genUt now?") "j" "jetzt_starten")) {
        try {
            $env:GENUT_SPRACHE = $null   # ginge dem Umschalter in den Einstellungen vor
            Start-Process -FilePath (Join-Path $Wurzel ".venv\Scripts\pythonw.exe") -ArgumentList "-X utf8 -m genut fenster" -WorkingDirectory $Wurzel -ErrorAction Stop | Out-Null
        } catch { Warn (L "genUt ließ sich nicht starten: $_" "genUt could not be started: $_") }
    }
    Beenden 0
}

# -Nur verknuepfung: nichts installieren, nur die Einträge
if ($Nur -eq "verknuepfung") {
    $da = $false
    if (Test-Path -LiteralPath $VenvPy) { & $VenvPy -c "import genut" 2>$null | Out-Null; $da = ($LASTEXITCODE -eq 0) }
    if (-not $da) { Abbruch (L "genUt ist noch nicht eingerichtet. Zuerst: setup.bat" "genUt is not set up yet. First run: setup.bat") }
    if (Test-Path -LiteralPath $NodeExe) { $NodeDir = Split-Path $NodeExe }
    else { $sys = Befehl "node"; if ($sys) { $NodeDir = Split-Path $sys } }
    Verknuepfungen
    if ($Gui) { Schritt "fertig" (L "Fertig" "Done") } else { Write-Host "" }
    Abschluss
}

# ---------------------------------------------------------------- Python
Schritt "python" "Python"
New-Item -ItemType Directory -Force -Path ".werkzeuge" | Out-Null
function VenvOk {   # 3.11 oder neuer, und alle Pakete gibt es dafür fertig
    if (-not (Test-Path -LiteralPath $VenvPy)) { return $false }
    & $VenvPy -I genut\pakete_stand.py taugt 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
$EigenesUv = Join-Path $Wurzel ".werkzeuge\uv\uv.exe"
function UvFinden {
    if (Test-Path -LiteralPath $EigenesUv) { return $EigenesUv }
    $u = Befehl "uv"; if ($u) { return $u }
    foreach ($k in @("$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.cargo\bin\uv.exe")) { if (Test-Path -LiteralPath $k) { return $k } }
    return $null
}
function UvHolen {   # -> $true; nach .werkzeuge\uv, auch das Python darüber bleibt im genUt-Ordner
    $f = Fassung "uv"
    if (-not $f) { return $false }
    $zip = Join-Path $Wurzel ".werkzeuge\uv.zip"
    if (-not (LadenGeprueft $f $zip)) { return $false }
    OrdnerWeg ".werkzeuge\uv"
    try { Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $Wurzel ".werkzeuge\uv") -Force -ErrorAction Stop } catch { Warn "$_"; return $false }
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
    return (Test-Path -LiteralPath $EigenesUv)
}
function UvUmgebung([string]$uv) {   # nur für das eigene uv: Python und Zwischenspeicher nicht in den Benutzerordner
    if ($uv -eq $EigenesUv) { $env:UV_PYTHON_INSTALL_DIR = Join-Path $Wurzel ".werkzeuge\python"; $env:UV_NO_CACHE = "1" }
}

# Bei einem Update sind meist noch alle Pakete da (genut\pakete_stand.py): dann kein pip install
function PaketePassen { & $VenvPy -m genut.pakete_stand pruefen 2>$null | Out-Null; return ($LASTEXITCODE -eq 0) }
function PaketeMerken { & $VenvPy -m genut.pakete_stand merken 2>$null | Out-Null }

# Der Komplett-Installer legt Python samt Paketen und Node.js nach .werkzeuge\mitgebracht (installer/laufzeit.py). Passt
# es zu diesem Rechner, wird es zur .venv; sonst gilt der Weg über pip. Die alte .venv bleibt bis zum Schluss liegen.
$Mit = ".werkzeuge\mitgebracht"
function UmgebungEinsetzen {   # -> $true, wenn das mitgebrachte Python jetzt die .venv ist
    $py = Join-Path $Wurzel "$Mit\umgebung\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $py)) { return $false }
    $grund = & $py -m genut.pakete_stand mitgebracht 2>&1
    if ($LASTEXITCODE -ne 0) {
        Warn (L "Das mitgelieferte Python läuft hier nicht. Python und Pakete werden stattdessen geladen." "The included Python does not run here. Python and the packages will be downloaded instead.")
        if ($Gui) { @($grund) | Select-Object -Last 25 | ForEach-Object { LogZeile "$_" } } else { Info (Zeilen $grund) }
        return $false
    }
    if (Test-Path -LiteralPath ".venv") {
        OrdnerWeg ".werkzeuge\venv-vorher"
        if (-not (OrdnerNach ".venv" ".werkzeuge\venv-vorher")) { Notiz (L "Die alte Python-Umgebung ist in Benutzung: $OrdnerFehler" "The old Python environment is in use: $OrdnerFehler"); return $false }
    }
    if ((OrdnerNach "$Mit\umgebung" ".venv") -and (VenvOk)) { PaketeMerken; return $true }
    Notiz (L "Das mitgelieferte Python ließ sich nicht einsetzen: $OrdnerFehler" "The included Python could not be put in place: $OrdnerFehler")
    VenvZurueck
    return $false
}
[IO.File]::WriteAllText((Join-Path $Wurzel ".werkzeuge\setup-zeiten.txt"), "")
if (Test-Path -LiteralPath ".werkzeuge\venv-vorher") {   # Rest eines abgeschossenen Laufs
    if ((VenvOk) -and (PaketePassen)) { OrdnerWeg ".werkzeuge\venv-vorher" } else { VenvZurueck }
}

if ((VenvOk) -and (PaketePassen)) {
    Ok (L "Python-Umgebung .venv ist schon da ($(& $VenvPy --version))" "The Python environment .venv is already there ($(& $VenvPy --version))")
} elseif (UmgebungEinsetzen) {
    Fortschritt "-" (L "Python wird vorbereitet" "Preparing Python")
    & $VenvPy -m compileall -q -j 0 .venv\Lib genut 2>&1 | Out-Null   # sonst dauert der erste Start
    Ok (L "Python eingerichtet ($(& $VenvPy --version))" "Python set up ($(& $VenvPy --version))")
} elseif (VenvOk) {
    Ok (L "Python-Umgebung .venv ist schon da ($(& $VenvPy --version))" "The Python environment .venv is already there ($(& $VenvPy --version))")
} else {
    if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
    # 1. Python-Launcher "py", 2. python.exe (nicht der Microsoft-Store-Platzhalter)
    $Py = $null
    foreach ($kandidat in @(@("py", "-3"), @("python"))) {
        $exe = Befehl $kandidat[0]
        if (-not $exe -or $exe -like "*WindowsApps*") { continue }
        $argumente = @(); if ($kandidat.Count -gt 1) { $argumente = $kandidat[1..($kandidat.Count - 1)] }
        & $exe @argumente -I genut\pakete_stand.py taugt 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $Py = @($exe) + $argumente; break }
    }
    $angelegt = $false
    if ($Py) {
        $exe = $Py[0]; $argumente = @(); if ($Py.Count -gt 1) { $argumente = $Py[1..($Py.Count - 1)] }
        & $exe @argumente -m venv .venv 2>$null | Out-Null
        $angelegt = VenvOk
    }
    if ($angelegt) {
        Ok (L "Python-Umgebung mit $(& $VenvPy --version) angelegt" "Python environment created with $(& $VenvPy --version)")
    } else {
        if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
        Warn (L "Kein passendes Python gefunden (3.11 bis 3.15)." "No suitable Python found (3.11 to 3.15).")
        $Uv = UvFinden
        if (-not $Uv) {
            if (-not (Frage (L "Python in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 50 MB)?" "Download Python into the genUt folder (no administrator rights needed, about 50 MB)?") "j" "py_holen")) {
                Abbruch (L "Ohne Python geht es nicht. Installiere Python 3.11+ von https://www.python.org (Haken bei 'Add Python to PATH') und starte das Setup neu." "It does not work without Python. Install Python 3.11+ from https://www.python.org (tick 'Add Python to PATH') and start the setup again.")
            }
            if (-not (UvHolen)) { Abbruch (L "Python ließ sich nicht herunterladen. Prüfe dein Internet und starte das Setup neu." "Python could not be downloaded. Check your internet and start the setup again.") }
            $Uv = $EigenesUv
        }
        Info (L "Lade Python 3.12 und lege .venv an …" "Downloading Python 3.12 and creating .venv …")
        Fortschritt "-" (L "Python wird geladen" "Downloading Python")
        UvUmgebung $Uv
        & $Uv venv --python cpython-3.12-windows-x86_64-none .venv 2>&1 | Out-Null   # auch auf ARM: Dort fehlen fertige Pakete
        if (-not (VenvOk)) { Abbruch (L "Die Python-Umgebung funktioniert nicht." "The Python environment does not work.") }
        Ok (L "Python-Umgebung mit $(& $VenvPy --version) angelegt" "Python environment created with $(& $VenvPy --version)")
    }
}

$genutDa = $false
if ($Nur) { & $VenvPy -c "import genut" 2>$null | Out-Null; $genutDa = ($LASTEXITCODE -eq 0) }
if (-not $genutDa) { $genutDa = PaketePassen }
if ($genutDa) {
    Ok (L "Python-Pakete sind schon installiert" "Python packages are already installed")
} else {
    if ($Gui) { Schritt "pakete" (L "Pakete installieren" "Installing packages") }
    Info (L "Installiere die Python-Pakete (beim ersten Mal ein paar Minuten) …" "Installing the Python packages (a few minutes the first time) …")
    Fortschritt "-" (L "Python-Pakete werden installiert (beim ersten Mal ein paar Minuten)" "Installing Python packages (a few minutes the first time)")
    function PipProtokoll { Get-Content ".werkzeuge\pip.log" -Tail 25 | ForEach-Object { if ($Gui) { LogZeile "$_" } else { $_ } } }
    # Nur die festen Fassungen mit Prüfsumme. uv ist beim ersten Mal rund 40 % schneller als pip (017 R8), wird dafür aber nicht eigens geladen
    $Uv = UvFinden
    $mitUv = $false
    if ($Uv) {
        UvUmgebung $Uv
        & $Uv pip install --require-hashes --only-binary :all: --no-deps --compile-bytecode --python $VenvPy -r installer\pakete.txt *> ".werkzeuge\pip.log"
        $mitUv = ($LASTEXITCODE -eq 0)
        if (-not $mitUv) {
            PipProtokoll
            & $VenvPy -m pip --version 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0) { & $VenvPy -m ensurepip 2>&1 | Out-Null }
        }
    }
    if (-not $mitUv) {
        & $VenvPy -m pip install --disable-pip-version-check --require-hashes --only-binary :all: --no-deps -r installer\pakete.txt *> ".werkzeuge\pip.log"
        if ($LASTEXITCODE -ne 0) {
            PipProtokoll
            Abbruch (L "pip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge\pip.log)." "pip install failed (full log: .werkzeuge\pip.log).")
        }
    }
    & $VenvPy -m genut.pakete_stand eintragen
    if ($LASTEXITCODE -ne 0) { Abbruch (L "genUt ließ sich nicht in die Python-Umgebung eintragen." "genUt could not be added to the Python environment.") }
    PaketeMerken
    Ok (L "Python-Pakete installiert" "Python packages installed")
}

# ---------------------------------------------------------------- Node.js
Schritt "node" "Node.js"
$NodeDir = $null
function NodeLaeuft([string]$exe) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { return $false }
    & $exe --version 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
if (NodeLaeuft (Join-Path $Wurzel "$Mit\node\node.exe")) {
    OrdnerWeg ".werkzeuge\node"
    if (-not (OrdnerNach "$Mit\node" ".werkzeuge\node")) { Notiz (L "Das mitgelieferte Node.js ließ sich nicht einsetzen: $OrdnerFehler" "The included Node.js could not be put in place: $OrdnerFehler") }
}
if (NodeLaeuft $NodeExe) {
    $NodeDir = Split-Path $NodeExe
} else {
    $sys = Befehl "node"
    $sysOk = $false
    if ($sys) {
        & $sys -e "process.exit(+process.versions.node.split('.')[0] >= 20 ? 0 : 1)" 2>$null | Out-Null
        $sysOk = ($LASTEXITCODE -eq 0)
    }
    if ($sysOk) {
        $NodeDir = Split-Path $sys
    } else {
        if ($sys) { Warn (L "Node.js $(& $sys --version) ist zu alt (mindestens 20)." "Node.js $(& $sys --version) is too old (at least 20 needed).") } else { Warn (L "Node.js fehlt." "Node.js is missing.") }
        if (-not (Frage (L "Node.js in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 30 MB)?" "Download Node.js into the genUt folder (no administrator rights needed, about 30 MB)?") "j" "node_holen")) {
            Abbruch (L "Ohne Node.js geht es nicht. Installiere es von https://nodejs.org und starte das Setup neu." "It does not work without Node.js. Install it from https://nodejs.org and start the setup again.")
        }
        # zwei feste Fassungen: Startet die neue hier nicht, kommt die ältere dran
        $geladen = $false
        foreach ($name in @("node", "node-alt")) {
            $f = Fassung $name
            if (-not $f) { continue }
            Info (L "Lade Node.js $($f.Version) …" "Downloading Node.js $($f.Version) …")
            Fortschritt "-" (L "Node.js wird geladen" "Downloading Node.js")
            $zip = Join-Path $Wurzel ".werkzeuge\node.zip"
            if (-not (LadenGeprueft $f $zip)) { continue }
            $geladen = $true
            if (Test-Path ".werkzeuge\node") { Remove-Item -Recurse -Force ".werkzeuge\node" }
            Expand-Archive -LiteralPath $zip -DestinationPath ".werkzeuge" -Force
            Remove-Item -LiteralPath $zip
            Rename-Item ".werkzeuge\node-v$($f.Version)-win-$Arch" "node"
            if (NodeLaeuft $NodeExe) { $NodeDir = Split-Path $NodeExe; break }
            Warn (L "Node.js $($f.Version) startet hier nicht." "Node.js $($f.Version) does not start here.")
        }
        if (-not $NodeDir -and -not $geladen) { Abbruch (L "Node.js ließ sich nicht herunterladen. Prüfe dein Internet und starte das Setup neu." "Node.js could not be downloaded. Check your internet and start the setup again.") }
        if (-not $NodeDir) { Abbruch (L "Keine Node.js-Version läuft hier. Bitte Node.js 20+ von https://nodejs.org installieren." "No Node.js version runs here. Please install Node.js 20+ from https://nodejs.org.") }
    }
}
Ok "Node.js $(& (Join-Path $NodeDir 'node.exe') --version)"
$env:Path = "$NodeDir;$env:Path"

# ---------------------------------------------------------------- Hilfen für die KI-Schritte
$KiDa = $false
& $VenvPy -m genut ki --help 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { $KiDa = $true }


function StdAusConfig([string]$datei) {
    if (-not (Test-Path -LiteralPath $datei)) { return "" }
    $m = Select-String -LiteralPath $datei -Pattern '^standard\s*=\s*"([a-z_]+)"' -Encoding UTF8 | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value }
    return ""
}

# Zustand einer KI: Zustand (bereit|nicht_eingerichtet|problem), Ursache, Aktion, Befehl (voller Pfad, nur Claude)
function KiZustand([string]$name) {
    $roh = & $VenvPy -m genut ki zustand --json $name 2>$null
    $d = JsonLesen $roh
    $z = [pscustomobject]@{ Zustand = "problem"; Ursache = (L "Prüfung fehlgeschlagen" "The check failed"); Aktion = ""; Befehl = "" }
    if ($d -and $d.zustand) {
        $z.Zustand = [string]$d.zustand
        $z.Ursache = [string]$d.ursache
        $z.Aktion = [string]$d.aktion
        $z.Befehl = [string]$d.befehl
    }
    return $z
}

# Der eine Satz zu Alter, Kosten und Training einer KI (Quelle: genut/hinweise.py); fehlt er, bleibt es still.
function KiKurz([string]$name) {
    $roh = & $VenvPy -m genut ki hinweis --json $name 2>$null
    $d = JsonLesen $roh
    if ($d -and $d.kurz) { Info ([string]$d.kurz) }
}

# alle Zustände -> $script:Zustaende (name, zustand, ursache in der Reihenfolge von auswahl), $script:Bereit (Namen)
$Zustaende = @(); $Bereit = @()
function AlleZustaende {
    $roh = & $VenvPy -m genut ki zustand --json 2>$null
    $d = JsonLesen $roh
    $script:Zustaende = @()
    if ($d -and $d.zustaende) { $script:Zustaende = @($d.zustaende) }
    $script:Bereit = @($script:Zustaende | Where-Object { $_.zustand -eq "bereit" } | ForEach-Object { [string]$_.name })
}
function IstBereit([string]$n) { return ($n -and ($script:Bereit -contains $n)) }

function KiSetzen([string]$schluessel, [string]$wert) {   # -> $true bei Erfolg
    & $VenvPy -m genut ki setzen $schluessel $wert 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}


# ---------------------------------------------------------------- config.toml
Schritt "config" (L "Konfiguration" "Configuration")
$Vorlage = "genut"
if ($Aktiv -eq "" -or $Aktiv -eq "genut") {
} elseif (@("claude", "gemini", "lokal") -contains $Aktiv) {
    Info (L "versionen\AKTIV nennt die alte Version '$Aktiv' – es gibt nur noch genUt mit allen KIs." "versionen\AKTIV names the old version '$Aktiv' – there is only genUt with all AIs now.")
} elseif ($Aktiv -match '^[A-Za-z0-9_-]+$' -and (Test-Path -LiteralPath "versionen\$Aktiv.toml")) {
    $Vorlage = $Aktiv
} else {
    Warn (L "versionen\$Aktiv.toml fehlt – nehme versionen\genut.toml." "versionen\$Aktiv.toml is missing – using versionen\genut.toml.")
}
$ConfigNeu = $false
if (-not (Test-Path -LiteralPath "config.toml")) {
    if (-not (Test-Path -LiteralPath "versionen\$Vorlage.toml")) { Abbruch (L "versionen\$Vorlage.toml fehlt (ist das der genUt-Ordner?)" "versionen\$Vorlage.toml is missing (is this the genUt folder?)") }
    Copy-Item -LiteralPath "versionen\$Vorlage.toml" -Destination "config.toml"
    $ConfigNeu = $true
    Ok (L "config.toml angelegt (Vorlage: versionen\$Vorlage.toml)" "config.toml created (template: versionen\$Vorlage.toml)")
} elseif ($KiDa) {
    # vorhandene Datei: nur fehlende KIs in [modell] auswahl ergänzen (vorher config.toml.bak), sonst nichts ändern
    $ausgabe = & $VenvPy -m genut ki auswahl-ergaenzen 2>&1
    $code = $LASTEXITCODE
    $meldung = Zeilen $ausgabe
    if ($code -eq 0) {
        if ($meldung -like "*nzt:*" -or $meldung -like "Added to the menu:*") { Ok (L "$meldung (Sicherung: config.toml.bak)" "$meldung (backup: config.toml.bak)") } else { Ok (L "config.toml ist schon da ($meldung)" "config.toml is already there ($meldung)") }
    } else {
        Warn (L "config.toml ließ sich nicht ergänzen: $meldung" "config.toml could not be extended: $meldung")
    }
} else {
    Ok (L "config.toml ist schon da" "config.toml is already there")
}
# Sprache der App: neu wie hier, eine ältere Installation bleibt deutsch
& $VenvPy -c "import sys; from genut.config import sprache_vom_setup; sprache_vom_setup(sys.argv[1])" $Sprache 2>$null | Out-Null

# ---------------------------------------------------------------- Claude
function ClaudePfadEintragen($z) {   # liegt die CLI nicht im Suchpfad, kommt ihr voller Pfad in config.toml
    if ($z.Befehl -and -not (Befehl "claude")) {
        if (KiSetzen "claude_code.befehl" $z.Befehl) { Notiz (L "Voller Pfad in config.toml eingetragen: $($z.Befehl)" "Full path entered in config.toml: $($z.Befehl)") }
    }
}

function ClaudeAnmelden($z) {
    $cl = $z.Befehl; if (-not $cl) { $cl = "claude" }
    if (-not $Interaktiv) {
        Warn (L "Melde dich einmal an (Claude-Abo Pro oder höher): in einem Terminal '$cl' starten, anmelden, mit /exit beenden." "Sign in once (Claude subscription Pro or higher): start '$cl' in a terminal, sign in, quit with /exit.")
        return
    }
    Info (L "Zum Anmelden startet Claude in diesem Fenster: folge der Anmeldung (Browser), danach mit /exit beenden." "Claude starts in this window so you can sign in: follow the sign-in (browser), then quit with /exit.")
    if (Frage (L "Claude jetzt zum Anmelden starten?" "Start Claude now to sign in?")) {
        $exe = $z.Befehl; if (-not $exe) { $exe = Befehl "claude" }
        if ($exe) { Ausfuehren $exe @() | Out-Null }
        $z2 = KiZustand "claude_code"
        if ($z2.Zustand -eq "bereit") { Ok (L "Claude ist angemeldet und bereit" "Claude is signed in and ready"); return }
    }
    Warn (L "Claude ist noch nicht angemeldet. Später: in einem Terminal '$cl' starten und anmelden." "Claude is not signed in yet. Later: start '$cl' in a terminal and sign in.")
}

function GitPruefen {   # Claude Code braucht unter Windows Git for Windows (Git Bash)
    if (Befehl "git") { return }
    Warn (L "Claude Code braucht unter Windows 'Git for Windows'." "On Windows, Claude Code needs 'Git for Windows'.")
    $winget = Befehl "winget"
    if ($winget -and (InstallierenErlaubt (L "Git for Windows mit winget installieren?" "Install Git for Windows with winget?") "claude" "j" "git_installieren")) {
        $code = Ausfuehren $winget @("install", "--id", "Git.Git", "-e", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements")
        if ($code -ne 0) { Warn (L "winget meldet einen Fehler (Code $code)." "winget reports an error (code $code).") }
        PfadNeuLaden
        if ($code -eq 0) { ManifestEintrag @("fremd", "nie", "git", "winget:Git.Git") }
    } else {
        Warn (L "Bitte Git von https://git-scm.com/download/win installieren." "Please install Git from https://git-scm.com/download/win.")
    }
}

function SchrittClaude {
    Schritt "claude" "Claude"
    KiKurz "claude_code"
    $z = KiZustand "claude_code"
    if ($z.Zustand -eq "bereit") {
        if ($z.Befehl) { Ok (L "Claude gefunden und schon angemeldet: $($z.Befehl)" "Claude found and already signed in: $($z.Befehl)") } else { Ok (L "Claude gefunden und schon angemeldet" "Claude found and already signed in") }
        ClaudePfadEintragen $z
        return
    }
    if ($z.Zustand -eq "problem") {
        ClaudePfadEintragen $z
        if ($z.Aktion -eq "anmelden") {
            Warn (L "Claude ist installiert, aber nicht angemeldet." "Claude is installed but not signed in.")
            ClaudeAnmelden $z
        } else {
            $u = $z.Ursache; if (-not $u) { $u = (L "unbekannt" "unknown") }
            Warn (L "Claude: Problem ($u)." "Claude: problem ($u).")
        }
        return
    }
    if ($Interaktiv) { Info (L "Claude (ab 18) braucht ein Claude-Abo (Pro oder höher) und liefert die beste Qualität." "Claude (from 18) needs a Claude subscription (Pro or higher) and delivers the best quality.") }
    if (-not (InstallierenErlaubt (L "Claude einrichten (offizieller Installer von claude.ai, ohne Admin-Rechte)?" "Set up Claude (official installer from claude.ai, no administrator rights needed)?") "claude" "j" "claude_installieren")) {
        Info (L "Claude übersprungen. Später: im Tool oben auf Claude klicken oder .\setup.ps1 -Nur claude" "Claude skipped. Later: click Claude at the top of genUt or .\setup.ps1 -Nur claude")
        return
    }
    GitPruefen
    Info (L "Installiere Claude Code …" "Installing Claude Code …")
    Fortschritt "-" (L "Claude wird installiert" "Installing Claude")
    if (-not (InstallerAusfuehren "https://claude.ai/install.ps1" "claude")) { Warn (L "Die Installation meldet einen Fehler." "The installation reports an error.") }
    $z = KiZustand "claude_code"
    if ($z.Zustand -eq "nicht_eingerichtet") {
        Warn (L "Claude Code wurde nicht gefunden. Anleitung: https://claude.com/claude-code" "Claude Code was not found. Instructions: https://claude.com/claude-code")
        return
    }
    if ($z.Befehl) { Ok (L "Claude Code installiert: $($z.Befehl)" "Claude Code installed: $($z.Befehl)") } else { Ok (L "Claude Code installiert" "Claude Code installed") }
    $claudePfad = $z.Befehl; if (-not $claudePfad) { $claudePfad = "claude" }
    ManifestEintrag @("fremd", "nie", "claude", $claudePfad)
    ClaudePfadEintragen $z
    if ($z.Zustand -eq "bereit") { Ok (L "Claude ist bereit" "Claude is ready") } else { ClaudeAnmelden $z }
}

# ---------------------------------------------------------------- Gemini
# Der Schlüssel geht nur über stdin an Python (nie als Argument). $OutputEncoding ist UTF-8 ohne BOM;
# PowerShell hängt einen Zeilenumbruch an, Python entfernt ihn (und ein BOM, falls doch eines kommt).
function GeminiPruefen([string]$key) {   # -> 0 gespeichert, 1 abgelehnt, 3 keine Verbindung
    $ausgabe = $key | & $VenvPy -m genut ki gemini-pruefen 2>&1
    $code = $LASTEXITCODE
    $meldung = Zeilen $ausgabe
    if ($code -eq 0) { Ok $meldung } else { Warn $meldung }
    return [int]$code
}

function GeminiUngeprueftSpeichern([string]$key) {   # -> $true bei Erfolg
    $key | & $VenvPy -c "from genut.funktionen.ki_einrichtung import befehle, env; env.schluessel_speichern(befehle._stdin_lesen())" 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function GeminiUmgebungLeeren {   # ab jetzt zählt .env
    Remove-Item -Path "Env:GEMINI_API_KEY" -ErrorAction SilentlyContinue
    Remove-Item -Path "Env:GOOGLE_API_KEY" -ErrorAction SilentlyContinue
}

function SchluesselLesen {   # verdeckte Eingabe, Leerzeichen und Zeilenumbrüche fallen weg
    $s = Read-Host (L "Schlüssel einfügen (wird nicht angezeigt, Enter = überspringen)" "Paste the key (it is not shown, Enter = skip)") -AsSecureString
    if (-not $s) { return "" }
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { return ([string][Runtime.InteropServices.Marshal]::PtrToStringBSTR($b)) -replace '\s', '' } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

function GeminiEingeben {   # fragt verdeckt nach dem Schlüssel; bei "abgelehnt" einmal neu
    Zeile (L "Gemini ist gratis mit einem Schlüssel von Google AI Studio:" "Gemini is free with a key from Google AI Studio:")
    Zeile (L "  1. https://aistudio.google.com/apikey öffnen und mit einem Google-Konto anmelden" "  1. Open https://aistudio.google.com/apikey and sign in with a Google account")
    Zeile (L "  2. 'Create API key' klicken und den Schlüssel kopieren" "  2. Click 'Create API key' and copy the key")
    if ((Frage (L "Seite jetzt im Browser öffnen?" "Open the page in your browser now?"))) { BrowserOeffnen "https://aistudio.google.com/apikey" }
    for ($versuch = 1; $versuch -le 2; $versuch++) {
        $key = SchluesselLesen
        if (-not $key) { Info (L "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder .\setup.ps1 -Nur gemini" "Gemini skipped. Later: click Gemini at the top of genUt or .\setup.ps1 -Nur gemini"); return }
        $code = GeminiPruefen $key
        if ($code -eq 0) { GeminiUmgebungLeeren; return }
        if ($code -eq 3) {
            if (Frage (L "Schlüssel trotzdem ungeprüft speichern?" "Save the key without checking it?") "n" "gemini_ungeprueft") {
                if (GeminiUngeprueftSpeichern $key) { Ok (L "Schlüssel ungeprüft in .env gespeichert" "Key saved in .env without checking it"); GeminiUmgebungLeeren }
                else { Warn (L "Schlüssel ließ sich nicht speichern." "The key could not be saved.") }
            }
            return
        }
        if ($versuch -lt 2) { Info (L "Prüfe den Schlüssel auf aistudio.google.com und füge ihn noch einmal ein." "Check the key on aistudio.google.com and paste it again.") }
    }
    Warn (L "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder .\setup.ps1 -Nur gemini" "Gemini skipped. Later: click Gemini at the top of genUt or .\setup.ps1 -Nur gemini")
}

function SchrittGemini {
    Schritt "gemini" "Gemini"
    KiKurz "gemini"
    if ($env:GEMINI_API_KEY) {
        Info (L "Prüfe den Schlüssel aus GEMINI_API_KEY …" "Checking the key from GEMINI_API_KEY …")
        $code = GeminiPruefen ($env:GEMINI_API_KEY -replace '\s', '')
        if ($code -eq 1 -and $Interaktiv) { GeminiEingeben }
        return
    }
    $z = KiZustand "gemini"
    if ($z.Zustand -eq "bereit") { Ok (L "Gemini ist bereit (Schlüssel in .env)" "Gemini is ready (key in .env)"); return }
    if ($z.Aktion -ne "schluessel") {
        $u = $z.Ursache; if (-not $u) { $u = "Problem" }
        Warn (L "Gemini: $u. Der gespeicherte Schlüssel bleibt; später nochmal prüfen." "Gemini: $u. The saved key stays; check again later.")
        return
    }
    if ($z.Zustand -eq "problem") { Warn "Gemini: $($z.Ursache)." }
    if ($Interaktiv) {
        GeminiEingeben
    } else {
        Info (L "Gemini übersprungen (ohne Konsole nur mit GEMINI_API_KEY=...)." "Gemini skipped (without a console only with GEMINI_API_KEY=...).")
    }
}

# ---------------------------------------------------------------- Lokal (Ollama)
function OllamaLaeuft {
    & $script:Ollama list 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function OllamaHat([string]$m) {
    $namen = @(& $script:Ollama list 2>$null | Select-Object -Skip 1 | ForEach-Object { ("$_".Trim() -split '\s+')[0] })
    return (($namen -contains $m) -or ($namen -contains ($m + ":latest")))
}
function OllamaStarten {   # -> $true, wenn Ollama läuft
    if (OllamaLaeuft) { return $true }
    Info (L "Starte Ollama …" "Starting Ollama …")
    try { Start-Process -FilePath $script:Ollama -ArgumentList "serve" -WindowStyle Hidden -ErrorAction Stop | Out-Null } catch { return $false }
    for ($n = 0; $n -lt 10; $n++) {
        if (OllamaLaeuft) { return $true }
        Start-Sleep -Seconds 1
    }
    return (OllamaLaeuft)
}

# OllamaSetup.exe installiert laut https://docs.ollama.com/windows ohne Admin-Rechte nach
# %LOCALAPPDATA%\Programs\Ollama und trägt sich in den Benutzer-PATH ein; diese Sitzung bekommt den Ordner dazu.
function OllamaInstallieren {   # -> $true, wenn Ollama danach da ist
    if (-not (InstallierenErlaubt (L "Ollama fehlt. Installieren (offizieller Installer von ollama.com, ohne Admin-Rechte, über 1 GB)?" "Ollama is missing. Install it (official installer from ollama.com, no administrator rights needed, over 1 GB)?") "lokal" "j" "ollama_installieren")) {
        Warn (L "Ollama fehlt: von https://ollama.com/download installieren, danach .\setup.ps1 -Nur lokal" "Ollama is missing: install it from https://ollama.com/download, then .\setup.ps1 -Nur lokal")
        return $false
    }
    $temp = $env:TEMP; if (-not $temp) { $temp = Join-Path $Wurzel ".werkzeuge" }
    $setup = Join-Path $temp "OllamaSetup.exe"
    Info (L "Lade den Ollama-Installer (das kann eine Weile dauern) …" "Downloading the Ollama installer (this can take a while) …")
    Fortschritt "-" (L "Ollama wird geladen (über 1 GB)" "Downloading Ollama (over 1 GB)")
    try { Laden "https://ollama.com/download/OllamaSetup.exe" $setup } catch { Warn (L "Download fehlgeschlagen: $_" "Download failed: $_"); return $false }
    # Zu groß und zu oft neu für eine feste Prüfsumme: Windows prüft die Signatur, der Herausgeber muss Ollama sein
    $sig = Get-AuthenticodeSignature -LiteralPath $setup
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch 'O="?Ollama Inc\.') {
        Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue
        Warn (L "Der Ollama-Installer ist nicht gültig von Ollama signiert und wurde gelöscht ($($sig.Status))." "The Ollama installer does not have a valid signature from Ollama and was deleted ($($sig.Status)).")
        return $false
    }
    Info (L "Installiere Ollama …" "Installing Ollama …")
    $still = "/SILENT"; if (-not $Interaktiv) { $still = "/VERYSILENT" }
    $code = Ausfuehren $setup @($still, "/NORESTART", "/SUPPRESSMSGBOXES")
    Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue
    if ($code -ne 0) { Warn (L "Der Ollama-Installer meldet einen Fehler (Code $code)." "The Ollama installer reports an error (code $code).") }
    if (-not (OllamaFinden)) { Warn (L "Ollama wurde nach der Installation nicht gefunden." "Ollama was not found after the installation."); return $false }
    Ok (L "Ollama installiert" "Ollama installed")
    ManifestEintrag @("fremd", "nie", "ollama", "installer")
    return $true
}

# Vorschläge als nummerierte Liste zeigen und eine Wahl lesen -> $script:Modell, $script:ModellPlatz
$Modell = ""; $ModellPlatz = $false
function ModellWaehlen {
    $script:Modell = ""; $script:ModellPlatz = $false
    $roh = & $VenvPy -m genut ki modelle --json 2>$null
    $d = JsonLesen $roh
    if (-not $d -or -not $d.vorschlaege) { Warn (L "Die Modellvorschläge ließen sich nicht ermitteln." "The model suggestions could not be determined."); return }
    $liste = @($d.vorschlaege)
    $vorwahl = 1
    Write-Host (L "Modelle, die Fotos verstehen (Urteil für diesen Computer):" "Models that understand photos (rating for this computer):")
    for ($n = 0; $n -lt $liste.Count; $n++) {
        $v = $liste[$n]
        $gb = ([double]$v.download_gb).ToString("g", [Globalization.CultureInfo]::InvariantCulture)
        if ($Sprache -ne "en") { $gb = $gb.Replace(".", ",") }
        $zeile = "  $($n + 1)) $($v.name) ($gb GB) – $($v.begruendung)"
        if ($v.vorgewaehlt) { $zeile += (L " [Vorwahl]" " [suggested]"); $vorwahl = $n + 1 }
        if ($v.vorhanden) { $zeile += (L " [schon geladen]" " [already downloaded]") } elseif ($v.platz_warnung) { $zeile += (L " [Speicherplatz knapp]" " [not much space left]") }
        Write-Host $zeile
    }
    if ($d.keins_gut) { Warn (L "Kein Modell läuft auf diesem Computer gut. Empfehlung: Gemini (ab 18). Wählen kannst du trotzdem." "No model runs well on this computer. We recommend Gemini (from 18). You can still choose one.") }
    $w = Read-Host (L "Modell wählen [1-$($liste.Count), Enter = $vorwahl, 0 = keins]" "Choose a model [1-$($liste.Count), Enter = $vorwahl, 0 = none]")
    $w = "$w".Trim()
    if (-not $w) { $w = "$vorwahl" }
    if ($w -eq "0") { return }
    if ($w -match '^[1-9]$') {
        $k = [int]$w
        if ($k -le $liste.Count) {
            $script:Modell = [string]$liste[$k - 1].name
            $script:ModellPlatz = [bool]$liste[$k - 1].platz_warnung
        } else {
            Warn (L "Keine gültige Nummer – kein Modell gewählt." "Not a valid number – no model selected.")
        }
        return
    }
    if ($w -match '[^A-Za-z0-9._:/-]') { Warn (L "Ungültiger Modellname – kein Modell gewählt." "Invalid model name – no model selected."); return }
    $script:Modell = $w   # eigener Modellname
}

function SchrittLokal {   # nur auf Wunsch (-Nur lokal, -LokalModell): installiert und startet Ollama
    Schritt "lokal" (L "Lokal (Ollama)" "Local (Ollama)")
    $z = KiZustand "ollama"
    # installiert, aber nicht gestartet: erst starten, vielleicht ist dann alles da
    if ($z.Aktion -eq "starten") {
        if ((OllamaFinden) -and (OllamaStarten)) { $z = KiZustand "ollama" }
    }
    $jetzt = KonfigModell
    if ($z.Zustand -eq "bereit" -and (-not $LokalModell -or $LokalModell -eq $jetzt)) {
        Ok (L "Lokal ist bereit (Modell $jetzt)" "Local is ready (model $jetzt)")
        return
    }
    if (-not (OllamaFinden)) {
        if (-not (OllamaInstallieren)) { return }
    }
    if (-not (OllamaStarten)) {
        Warn (L "Ollama startet nicht. Starte die Ollama-App (oder 'ollama serve') und dann .\setup.ps1 -Nur lokal" "Ollama does not start. Start the Ollama app (or 'ollama serve') and then .\setup.ps1 -Nur lokal")
        return
    }
    Ok (L "Ollama läuft" "Ollama is running")
    $script:Modell = $LokalModell; $script:ModellPlatz = $false
    if (-not $script:Modell) {
        if (-not $Interaktiv) { Info (L "Kein Modell vorgegeben (-LokalModell) – übersprungen." "No model given (-LokalModell) – skipped."); return }
        ModellWaehlen
        if (-not $script:Modell) { Info (L "Kein Modell gewählt. Später: .\setup.ps1 -Nur lokal" "No model selected. Later: .\setup.ps1 -Nur lokal"); return }
    }
    $m = $script:Modell
    if (OllamaHat $m) {
        Ok (L "Modell $m ist schon geladen" "Model $m is already downloaded")
    } else {
        if ($script:ModellPlatz -and -not (Frage (L "Der freie Speicherplatz reicht vielleicht nicht. Trotzdem laden?" "There may not be enough free space. Download it anyway?") "n" "lokal_platz")) {
            Info (L "Nicht geladen. Später: .\setup.ps1 -Nur lokal" "Not downloaded. Later: .\setup.ps1 -Nur lokal")
            return
        }
        Info (L "Lade $m (das kann eine Weile dauern) …" "Downloading $m (this can take a while) …")
        $code = Ausfuehren $script:Ollama @("pull", $m)
        if ($code -ne 0) {
            Warn (L "Download von $m fehlgeschlagen. Nochmal versuchen: .\setup.ps1 -Nur lokal (setzt fort, wo möglich)" "Downloading $m failed. Try again: .\setup.ps1 -Nur lokal (continues where possible)")
            return
        }
        Ok (L "Modell $m geladen" "Model $m downloaded")
    }
    if (KiSetzen "ollama.modell" $m) { Ok (L "Lokales Modell in config.toml: $m" "Local model in config.toml: $m") }
}

# ---------------------------------------------------------------- Standard-KI
function StandardSetzen([string]$ki) {
    if ($ki -ne (StdAusConfig "config.toml")) {
        if (-not (KiSetzen "modell.standard" $ki)) { Warn (L "Standard-KI ließ sich nicht setzen." "The default AI could not be set."); return }
    }
    Ok (L "Standard-KI für neue Projekte: $(KiTitel $ki)" "Default AI for new projects: $(KiTitel $ki)")
}

function SchrittStandard {
    Schritt "standard" (L "Standard-KI" "Default AI")
    AlleZustaende
    $jetzt = StdAusConfig "config.toml"
    $anzahl = @($script:Bereit).Count
    if ($Standard) {
        StandardSetzen $Standard
        if (-not (IstBereit $Standard)) { Warn (L "$(KiTitel $Standard) ist noch nicht bereit." "$(KiTitel $Standard) is not ready yet.") }
    }
    if ($anzahl -eq 0) {
        Warn (L "Ohne KI kann genUt nichts erzeugen. Später: im Tool oben auf eine KI klicken oder .\setup.ps1 -Nur gemini" "genUt cannot create anything without an AI. Later: click an AI at the top of genUt or .\setup.ps1 -Nur gemini")
    }
    if ($Standard -or $anzahl -eq 0) { return }
    # vorhandene config.toml: die bisherige Standard-KI bleibt, solange sie bereit ist (FR-017)
    if (-not $ConfigNeu -and (IstBereit $jetzt)) {
        $vorschlag = $jetzt
        if ($Nur -or $anzahl -eq 1 -or -not $Interaktiv) { Ok (L "Standard-KI bleibt $(KiTitel $jetzt)" "The default AI stays $(KiTitel $jetzt)"); return }
    } else {
        $d = JsonLesen (& $VenvPy -m genut ki standard-vorschlag --json 2>$null)
        $vorschlag = ""; if ($d) { $vorschlag = [string]$d.standard }
        if (-not $vorschlag) { $vorschlag = [string]$script:Bereit[0] }
        if ($AltVorschlag -and (IstBereit $AltVorschlag)) { $vorschlag = $AltVorschlag }
        if ($Nur) {
            $teil = KiName $Nur
            if (IstBereit $teil) { $vorschlag = $teil }
        }
        if ($ConfigNeu -and ($anzahl -eq 1 -or -not $Interaktiv)) { StandardSetzen $vorschlag; return }
        if (-not $ConfigNeu -and ($anzahl -eq 1 -or $Nur)) {
            if (Frage (L "Standard-KI auf $(KiTitel $vorschlag) umstellen? (bisher: $(KiTitel $jetzt), nicht bereit)" "Change the default AI to $(KiTitel $vorschlag)? (so far: $(KiTitel $jetzt), not ready)") "j" "standard_umstellen") {
                StandardSetzen $vorschlag
            } else {
                Warn (L "Standard-KI bleibt $(KiTitel $jetzt) (nicht bereit). Umstellen: im Tool oben oder .\setup.ps1 -Standard ..." "The default AI stays $(KiTitel $jetzt) (not ready). Change it at the top of genUt or .\setup.ps1 -Standard ...")
            }
            return
        }
        if (-not $Interaktiv) {
            Warn (L "Standard-KI bleibt $(KiTitel $jetzt) (nicht bereit). Umstellen: im Tool oben oder .\setup.ps1 -Standard ..." "The default AI stays $(KiTitel $jetzt) (not ready). Change it at the top of genUt or .\setup.ps1 -Standard ...")
            return
        }
    }
    # mehrere bereit, mit Konsole: Auswahl mit Vorwahl
    Write-Host (L "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (im Tool jederzeit umschaltbar)" "Several AIs are ready. Which one should create new projects? (you can switch at any time in genUt)")
    $reihe = @(); $vorwahl = 1
    foreach ($n in @("claude_code", "gemini", "ollama")) {
        if (IstBereit $n) {
            $reihe += $n
            if ($n -eq $vorschlag) { $vorwahl = $reihe.Count }
            $zusatz = ""; if ($n -eq $jetzt -and -not $ConfigNeu) { $zusatz = (L " (bisher)" " (so far)") }
            Write-Host "  $($reihe.Count)) $(KiTitel $n)$zusatz"
        }
    }
    $w = Read-Host (L "Auswahl [Enter = $vorwahl]" "Choice [Enter = $vorwahl]")
    $w = "$w".Trim()
    if (-not $w) { $w = "$vorwahl" }
    $wahl = ""
    if ($w -match '^\d+$') {
        $k = [int]$w
        if ($k -ge 1 -and $k -le $reihe.Count) { $wahl = $reihe[$k - 1] }
    }
    if (-not $wahl) { Warn (L "Keine gültige Nummer – nehme $(KiTitel $vorschlag)." "Not a valid number – using $(KiTitel $vorschlag)."); $wahl = $vorschlag }
    StandardSetzen $wahl
}

function Zusammenfassung {
    $bereit = @(); $fehlt = @(); $problem = @()
    foreach ($z in $script:Zustaende) {
        $n = [string]$z.name
        if (-not $n) { continue }
        $t = KiTitel $n
        if ($z.zustand -eq "bereit") { $bereit += $t }
        elseif ($z.zustand -eq "problem") { if ($z.ursache) { $problem += "$t – $($z.ursache)" } else { $problem += $t } }
        else { $fehlt += $t }
    }
    Write-Host ""
    if ($bereit.Count -gt 0) { Ok (L "bereit: $($bereit -join ', ')" "ready: $($bereit -join ', ')") } else { Warn (L "bereit: keine" "ready: none") }
    if ($fehlt.Count -gt 0) { Info (L "nicht eingerichtet: $($fehlt -join ', ')" "not set up: $($fehlt -join ', ')") }
    if ($problem.Count -gt 0) { Warn (L "Problem: $($problem -join ', ')" "Problem: $($problem -join ', ')") }
    if ($fehlt.Count -gt 0 -or $problem.Count -gt 0) {
        Info (L "Fehlende KIs kannst du später im Tool einrichten: oben in der KI-Auswahl auf die KI klicken." "You can set up missing AIs later in genUt: click the AI in the AI menu at the top.")
    }
}

# ---------------------------------------------------------------- KI-Schritte
$KiGewollt = $false
if ($Gui) {   # der Installer installiert nur, die KI richtet man in genUt ein
} elseif ($KiDa) {
    # Nur auf ausdrücklichen Wunsch (Rustam, 2026-12-29). Sonst kommt die Frage nach der KI beim ersten Öffnen in genUt.
    # Vorher merken: Ein gespeicherter GEMINI_API_KEY wird danach gelöscht.
    $KiGewollt = [bool]($Nur -or $Standard -or $LokalModell -or $AltVorschlag -or $env:GEMINI_API_KEY)
    if ($Nur -eq "claude") { SchrittClaude }
    if ($Nur -eq "gemini" -or (-not $Nur -and $env:GEMINI_API_KEY)) { SchrittGemini }
    if ($Nur -eq "lokal" -or (-not $Nur -and $LokalModell)) { SchrittLokal }
    if ($KiGewollt) { SchrittStandard }
} else {
    Schritt "standard" (L "KI" "AI")
    Warn (L "Die KI-Einrichtung fehlt in dieser Version – Claude, Gemini und Lokal bitte selbst einrichten (siehe README)." "The AI setup is missing in this version – please set up Claude, Gemini and Local yourself (see README).")
}

# ---------------------------------------------------------------- Startbefehl
# Pfad für "set PATH=…" in start.bat: cmd liest die Datei in der OEM-Codepage, deshalb bekannte Ordner als
# %VARIABLE% und nur ASCII; sonst $null (dann findet start.bat das Programm über den PATH des Benutzers).
function BatPfad([string]$pfad) {
    $rest = $pfad; $vorne = ""
    foreach ($v in @("LOCALAPPDATA", "APPDATA", "USERPROFILE", "ProgramFiles")) {
        $wert = [Environment]::GetEnvironmentVariable($v)
        if ($wert -and $pfad.StartsWith($wert.TrimEnd([char]92) + "\", [StringComparison]::OrdinalIgnoreCase)) {
            $vorne = "%$v%"; $rest = $pfad.Substring($wert.TrimEnd([char]92).Length)
            break
        }
    }
    if ($rest -match '[^\x20-\x7E]' -or $rest.Contains('"')) { return $null }
    return $vorne + $rest.Replace("%", "%%")
}

Schritt "start" (L "Startbefehl" "Start command")
$pfadExtra = @(PfadExtra)
$batPfade = @()
foreach ($p in $pfadExtra) {
    $b = BatPfad $p
    if ($b) { $batPfade += $b } else { Warn (L "Ordner mit Sonderzeichen nicht in start.bat aufgenommen: $p" "Folder with special characters not included in start.bat: $p") }
}
$start = @(
    '@echo off',
    'rem genUt starten (angelegt von setup.ps1). Fenster offen lassen, beenden mit Strg+C.',
    'cd /d "%~dp0"',
    'set PYTHONUTF8=1'
)
if ($batPfade.Count -gt 0) { $start += 'set "PATH=' + ($batPfade -join ";") + ';%PATH%"' }
$start += @(
    ('echo ' + (L 'genUt oeffnet sich im Browser. Fenster offen lassen, beenden mit Strg+C' 'genUt opens in your browser. Keep this window open, quit with Ctrl+C')),
    '.venv\Scripts\python.exe -m genut serve --oeffnen'
)
[IO.File]::WriteAllText((Join-Path $Wurzel "start.bat"), (($start -join "`r`n") + "`r`n"), $Utf8)
Ok (L "start.bat angelegt" "start.bat created")
ManifestEintrag @("ordner", "genut", ".")
ManifestEintrag @("startbefehl", "genut", "start.bat")

Verknuepfungen

# Ganz zum Schluss, denn bis hierher könnte der Installer noch zum alten Stand zurück. genUt braucht node_modules nicht mehr
# (node\paket\); gelöscht wird nur, was dieses Setup angelegt hat, und nie in einem Git-Arbeitsordner.
OrdnerWeg $Mit
if ((Test-Path -LiteralPath "node_modules\.genut-stand") -and -not (Test-Path -LiteralPath ".git")) { OrdnerWeg "node_modules" }
if ($Gui) { Schritt "fertig" (L "Fertig" "Done") } else { Zeitmarke "" }
OrdnerWeg ".werkzeuge\venv-vorher"
if (-not $Gui) {
    if ($KiGewollt) { Zusammenfassung }
    Write-Host ""
    Write-Host (L "Fertig! genUt ist eingerichtet." "Done! genUt is set up.") -ForegroundColor Green
    if ($KiDa -and -not $KiGewollt) { Write-Host (L "Welche KI es benutzt, wählst du in genUt: beim ersten Öffnen oder oben in der KI-Auswahl." "You choose which AI it uses in genUt: when you first open it or in the AI menu at the top.") }
}
Abschluss
