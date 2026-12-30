# genUt – Deinstallation für Windows (Feature 011)
#
#   deinstallieren.bat                        (Doppelklick) fragt alles, wartet am Ende auf eine Taste
#   deinstallieren.bat -Hilfe
#   powershell -ExecutionPolicy Bypass -File deinstallieren.ps1 -Wurzel <ordner> -Ja -Zip <ordner> | -KeinZip |
#       -ZipVorhanden <datei> -Projekte behalten|loeschen -WarteAuf <pid> -Bericht <datei> -OhnePause
#
# Entfernt genut aus dem genut-Ordner: Programm, Python-Umgebung (.venv), Node-Pakete, Einstellungen,
# Schlüsseldatei (.env), Startbefehle und die Einträge genUt im Startmenü und auf dem Desktop (früher gen_Ut.lnk),
# wenn sie auf diesen Ordner zeigen.
# Projekte bleiben auf Wunsch an Ort und Stelle und lassen sich vorher als Zip sichern. Claude, Ollama, uv/Python
# und Git bleiben immer; der Bericht am Ende sagt, wie man sie selbst entfernt. Ohne Admin-Rechte, ohne Internet.
# Gleiche Regeln und Texte wie deinstallieren.sh (specs/011-deinstallation/contracts/skripte.md).
#
# deinstallieren.bat kopiert dieses Skript in einen neuen Ordner in %TEMP% und startet die Kopie mit -Wurzel: Windows kann einen
# Ordner nicht löschen, in dem ein laufendes Skript oder das aktuelle Verzeichnis eines Prozesses liegt.
#
# Sicherheitsregeln (research.md R2–R4, R6, R9): alles wird VOR der ersten Änderung geprüft (genut-Merkmale,
# Git-Arbeitsordner, Schul-Version, Projektordner); die Merkmale (pyproject.toml, genut\, setup.*) gehen zuletzt;
# außerhalb des genut-Ordners wird nur gelöscht, was nachweislich auf ihn zeigt. Im genut-Ordner wird nur gelöscht, was in
# $Eigene steht; alles andere hat jemand selbst hineingelegt, es bleibt und steht im Bericht.
#
# Bewusst ohne param()-Block: Die Schalter werden von Hand gelesen, damit auch die Schreibweise von
# deinstallieren.sh (--kein-zip, --projekte=loeschen) über deinstallieren.bat ankommt.
# Windows PowerShell 5.1: keine typografischen Anführungszeichen in Zeichenketten (PowerShell hält sie für
# normale), Variablen vor einem Doppelpunkt als ${x} bzw. $($x), Ausgaben in Funktionen mit Rückgabewert abfangen.

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$Utf8Bom = New-Object System.Text.UTF8Encoding($true)
$env:PYTHONUTF8 = "1"
$OutputEncoding = $Utf8
$AlteKonsole = $null
try { $AlteKonsole = [Console]::OutputEncoding; [Console]::OutputEncoding = $Utf8 } catch { $AlteKonsole = $null }

# ---------------------------------------------------------------- Sprache (017), gleich in setup.ps1
# -Sprache de|en, sonst GENUT_SPRACHE (die App gibt ihre mit), sonst die Sprache von Windows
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

# ---------------------------------------------------------------- Zustand
$Wurzel = ""; $Ja = $false; $ZipZiel = ""; $KeinZip = $false; $ZipVorhanden = ""; $ProjekteWahl = ""
$WarteAuf = ""; $BerichtDatei = ""; $OhnePause = $false; $WurzelAngabe = ""
$Interaktiv = $false
$Proj = ""; $ProjInnen = $false; $Anzahl = 0; $BehaltenInnen = $false
$ManifestOk = $false; $ManifestHinweis = ""
$Fremd = @{}                                              # programm -> angabe
$Aussen = New-Object System.Collections.Generic.List[object]   # @(art, pfad)
$Entfernt = New-Object System.Collections.Generic.List[string]
$Uebrig = New-Object System.Collections.Generic.List[string]
$Geblieben = New-Object System.Collections.Generic.List[string]   # nicht von genUt
$InnenGeblieben = $false; $LiesmichFremd = $false
$ZipPfad = ""; $ZipFehler = ""; $ProjErgebnis = ""; $PyExe = ""; $PyVorab = @()
$Geaendert = $false; $BerichtFertig = $false

# ---------------------------------------------------------------- Ausgabe
function Titel([string]$t) { Write-Host ""; Write-Host "== $t ==" -ForegroundColor White }
function Info([string]$t)  { Write-Host "> $t" -ForegroundColor Cyan }
function Ok([string]$t)    { Write-Host "OK $t" -ForegroundColor Green }
function Warn([string]$t)  { Write-Host "!  $t" -ForegroundColor Yellow }
function Fehler([string]$t) { Write-Host "X  $t" -ForegroundColor Red }
function Notiz-Entfernt([string]$t) { $script:Entfernt.Add("- $t") }
function Notiz-Uebrig([string]$p, [string]$grund) { $script:Uebrig.Add("- $p ($grund)") }
function Notiz-Geblieben([string]$p) {   # kein Fehler: jemand hat es selbst hineingelegt
    if ($p -eq $script:Proj) { $grund = (L "enthält Dateien, die nicht zu genUt gehören, und bleibt" "contains files that do not belong to genUt and stays") }
    else { $grund = (L "gehört nicht zu genUt und bleibt" "does not belong to genUt and stays") }
    $script:Geblieben.Add("- $p ($grund)")
    if (Unter $p $script:Wurzel) { $script:InnenGeblieben = $true }
}

function Konsole {   # Doppelklick oder Konsole: dann wartet das Skript am Ende auf eine Taste
    try { return ((-not [Console]::IsInputRedirected) -and [Environment]::UserInteractive) } catch { return $false }
}

function Beenden([int]$code) {
    if ($script:Geaendert) { BerichtAusgeben }
    if (-not $script:OhnePause -and (Konsole)) {
        Write-Host ""
        Write-Host (L "Taste drücken, um das Fenster zu schließen ..." "Press any key to close the window ...")
        try { $null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown") } catch { }
    }
    $env:GENUT_SPRACHE = $AlteSprache
    if ($AlteKonsole) { try { [Console]::OutputEncoding = $AlteKonsole } catch { } }
    # eigene Kopie in %TEMP% (von deinstallieren.bat oder dem Knopf) löschen; PowerShell hat sie ganz gelesen
    try {
        if ($PSCommandPath -and $env:TEMP -and (Unter $PSCommandPath ([IO.Path]::GetFullPath($env:TEMP)))) {
            Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
            $ordner = Split-Path -Parent $PSCommandPath
            if ((Split-Path -Leaf $ordner) -like "genut-deinstallieren-*") { [IO.Directory]::Delete($ordner, $false) }   # nur leer
        }
    } catch { }
    exit $code
}

function Hilfe {
    if ($Sprache -eq "en") {
        Write-Output @'
genUt – uninstall for Windows

  deinstallieren.bat                        asks everything, waits for a key at the end
  deinstallieren.bat -Hilfe                 this help, changes nothing
  deinstallieren.bat -Ja                    confirm uninstalling (without asking)
        -Zip <folder> | -KeinZip            save the projects as a zip first (target folder) or not
        -ZipVorhanden <file>                the zip already exists (button in genUt), only for the report
        -Projekte behalten|loeschen         keep the projects (default) or delete them
        -WarteAuf <pid>                     only continue when this process has ended (30 s at most)
        -Bericht <file>                     also write the report to this file
        -OhnePause                          do not wait for a key at the end
        -Sprache de|en                      language of this script (otherwise as in Windows)
        -Wurzel <folder>                    genUt folder (needed if this script is not in it)

The spelling of deinstallieren.sh works too: --ja --kein-zip --projekte behalten.
Only genUt itself is removed: the genUt folder with the program, Python environment, Node packages, settings and
key file (.env), and the entries genUt in the Start menu and on the desktop if they point to this folder.
Claude, Ollama, uv/Python and Git stay. Projects stay unless you say otherwise.
Without a console the script asks nothing: then it needs -Ja and, if there are projects, -Zip, -ZipVorhanden or
-KeinZip as well as -Projekte.
'@
        return
    }
    Write-Output @'
genUt – Deinstallation für Windows

  deinstallieren.bat                        fragt alles, wartet am Ende auf eine Taste
  deinstallieren.bat -Hilfe                 diese Hilfe, ändert nichts
  deinstallieren.bat -Ja                    Deinstallation bestätigen (ohne Rückfrage)
        -Zip <ordner> | -KeinZip            Projekte vorher als Zip sichern (Ziel-Ordner) oder nicht
        -ZipVorhanden <datei>               Zip wurde schon angelegt (Knopf in genUt), nur für den Bericht
        -Projekte behalten|loeschen         Projekte behalten (Standard) oder löschen
        -WarteAuf <pid>                     erst weitermachen, wenn dieser Prozess beendet ist (max. 30 s)
        -Bericht <datei>                    Bericht zusätzlich in diese Datei schreiben
        -OhnePause                          am Ende nicht auf eine Taste warten
        -Sprache de|en                      Sprache dieses Skripts (sonst wie Windows)
        -Wurzel <ordner>                    genUt-Ordner (nötig, wenn dieses Skript nicht darin liegt)

Auch die Schreibweise von deinstallieren.sh geht: --ja --kein-zip --projekte behalten.
Entfernt wird nur genUt selbst: der genUt-Ordner mit Programm, Python-Umgebung, Node-Paketen, Einstellungen und
Schlüsseldatei (.env) sowie die Einträge genUt im Startmenü und auf dem Desktop, wenn sie auf diesen Ordner
zeigen. Claude, Ollama, uv/Python und Git bleiben. Projekte bleiben, wenn du nichts anderes sagst.
Ohne Konsole fragt das Skript nichts: Dann braucht es -Ja und, wenn es Projekte gibt, -Zip, -ZipVorhanden oder
-KeinZip sowie -Projekte.
'@
}

# ---------------------------------------------------------------- Pfade
function Voll([string]$p) {   # vollständiger Pfad ohne abschließenden Backslash (außer Laufwerkswurzel)
    $v = [IO.Path]::GetFullPath($p)
    if ($v.Length -gt 3) { $v = $v.TrimEnd([char]92) }
    return $v
}

function Unter([string]$pfad, [string]$ordner) {   # $true, wenn pfad gleich ordner ist oder darin liegt (ohne Groß/Klein)
    if (-not $pfad -or -not $ordner) { return $false }
    $p = (Voll $pfad).ToLowerInvariant()
    $o = (Voll $ordner).ToLowerInvariant()
    if ($p -eq $o) { return $true }
    if (-not $o.EndsWith([string][char]92)) { $o = $o + [char]92 }
    return $p.StartsWith($o)
}

function Existiert([string]$p) { return (Test-Path -LiteralPath $p) }

function Lang([string]$p) {   # \\?\-Präfix für Pfade über 260 Zeichen (node_modules)
    if ($p.StartsWith("\\?\")) { return $p }
    if ($p.StartsWith("\\")) { return "\\?\UNC\" + $p.Substring(2) }
    return "\\?\" + $p
}

function Schreibtisch {
    try { $d = [Environment]::GetFolderPath("Desktop"); if ($d -and (Test-Path -LiteralPath $d)) { return $d } } catch { }
    $d = Join-Path $env:USERPROFILE "Desktop"
    if (Test-Path -LiteralPath $d) { return $d }
    return $env:USERPROFILE
}

function TextSchreiben([string]$pfad, [string[]]$zeilen) {   # UTF-8 mit BOM und CRLF (Editor zeigt es sicher richtig)
    [IO.File]::WriteAllText($pfad, (($zeilen -join "`r`n") + "`r`n"), $Utf8Bom)
}

# ---------------------------------------------------------------- Schalter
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
    if (@("wurzel", "zip", "zipvorhanden", "projekte", "warteauf", "bericht", "sprache") -contains $schalter) {
        if ($null -eq $wert) {
            if ($i + 1 -ge $Rest.Count -or ([string]$Rest[$i + 1]) -eq "") {
                Fehler (L "$name braucht einen Wert (Hilfe: deinstallieren.bat -Hilfe)" "$name needs a value (help: deinstallieren.bat -Hilfe)"); Beenden 1
            }
            $i++
            $wert = [string]$Rest[$i]
        }
        switch ($schalter) {
            "wurzel" { $WurzelAngabe = $wert }
            "zip" { $ZipZiel = $wert }
            "zipvorhanden" { $ZipVorhanden = $wert }
            "projekte" { $ProjekteWahl = $wert.ToLowerInvariant() }
            "warteauf" { $WarteAuf = $wert }
            "bericht" { $BerichtDatei = $wert }
            "sprache" { if (@("de", "en") -notcontains $wert) { Fehler (L "-Sprache kennt de und en (nicht '$wert')" "-Sprache accepts de and en (not '$wert')"); Beenden 1 } }
        }
    } elseif (@("ja", "yes", "y") -contains $schalter) {
        $Ja = $true
    } elseif ($schalter -eq "keinzip") {
        $KeinZip = $true
    } elseif ($schalter -eq "ohnepause") {
        $OhnePause = $true
    } elseif (@("hilfe", "help", "h") -contains $schalter -or $roh -eq "/?") {
        Hilfe
        Beenden 0
    } else {
        Fehler (L "Unbekannte Option: $roh (Hilfe: deinstallieren.bat -Hilfe)" "Unknown option: $roh (help: deinstallieren.bat -Hilfe)")
        Beenden 1
    }
    $i++
}
if ($ProjekteWahl -eq "löschen") { $ProjekteWahl = "loeschen" }
if (@("", "behalten", "loeschen") -notcontains $ProjekteWahl) { Fehler (L "-Projekte kennt behalten und loeschen (nicht '$ProjekteWahl')" "-Projekte accepts behalten (keep) and loeschen (delete), not '$ProjekteWahl'"); Beenden 1 }
if ($WarteAuf -and $WarteAuf -notmatch '^[0-9]+$') { Fehler (L "-WarteAuf braucht eine Prozessnummer (nicht '$WarteAuf')" "-WarteAuf needs a process number (not '$WarteAuf')"); Beenden 1 }
$n = 0
if ($ZipZiel) { $n++ }
if ($KeinZip) { $n++ }
if ($ZipVorhanden) { $n++ }
if ($n -gt 1) { Fehler (L "-Zip, -ZipVorhanden und -KeinZip schließen einander aus" "-Zip, -ZipVorhanden and -KeinZip cannot be combined"); Beenden 1 }
function ZipEntschieden { return ([bool]$script:ZipZiel -or $script:KeinZip -or [bool]$script:ZipVorhanden) }

# Interaktiv nur mit Konsole (stdin nicht umgeleitet, nicht -NonInteractive)
$umgeleitet = $true
try { $umgeleitet = [Console]::IsInputRedirected } catch { $umgeleitet = $true }
$nichtInteraktiv = @([Environment]::GetCommandLineArgs() | Where-Object { "$_" -match '^-noni' }).Count -gt 0
if (-not $umgeleitet -and -not $nichtInteraktiv -and [Environment]::UserInteractive) { $Interaktiv = $true }

function Frage([string]$text, [string]$vorgabe) {   # $true = ja; j/n ist die Antwort bei Enter
    if ($vorgabe -eq "j") { $a = Read-Host "$text $(L "[J/n]" "[Y/n]")" } else { $a = Read-Host "$text $(L "[j/N]" "[y/N]")" }
    if ("$a" -match '^[jJyY]') { return $true }
    if ("$a" -match '^[nN]') { return $false }
    return ($vorgabe -eq "j")
}

# ---------------------------------------------------------------- Prüfungen (ändern nichts)
function IstGenut {
    $py = Join-Path $script:Wurzel "pyproject.toml"
    if (-not (Test-Path -LiteralPath $py -PathType Leaf)) { return $false }
    $treffer = @([IO.File]::ReadAllLines($py) | Where-Object { $_ -match '^\s*name\s*=\s*"genut"\s*$' }).Count -gt 0
    if (-not $treffer) { return $false }
    if (-not (Test-Path -LiteralPath (Join-Path $script:Wurzel "genut\__main__.py") -PathType Leaf)) { return $false }
    return ((Test-Path -LiteralPath (Join-Path $script:Wurzel "setup.sh") -PathType Leaf) -or
            (Test-Path -LiteralPath (Join-Path $script:Wurzel "setup.ps1") -PathType Leaf))
}

function IstRest {
    $l = Join-Path $script:Wurzel "LIESMICH.txt"
    if (-not (Test-Path -LiteralPath $l -PathType Leaf)) { return $false }
    $erste = @([IO.File]::ReadAllLines($l))
    return ($erste.Count -gt 0 -and $erste[0].Trim([char]0xFEFF, ' ') -eq "genut-deinstalliert")
}

function IstGit {
    if (Test-Path -LiteralPath (Join-Path $script:Wurzel ".git")) { return $true }
    $git = Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($git) {
        $alt = $env:GIT_DIR; $altBaum = $env:GIT_WORK_TREE
        $env:GIT_DIR = $null; $env:GIT_WORK_TREE = $null
        $antwort = ""
        try { $antwort = (& $git.Path -C $script:Wurzel rev-parse --is-inside-work-tree 2>$null | Out-String).Trim() } catch { }
        $env:GIT_DIR = $alt; $env:GIT_WORK_TREE = $altBaum
        if ($antwort -eq "true") { return $true }
    }
    return $false
}

function IstSchule {
    $a = Join-Path $script:Wurzel "versionen\AKTIV"
    if (-not (Test-Path -LiteralPath $a -PathType Leaf)) { return $false }
    $z = @([IO.File]::ReadAllLines($a))
    return ($z.Count -gt 0 -and $z[0].Trim() -eq "schule")
}

function Projektordner {   # setzt Proj, ProjInnen, Anzahl; $false = ungültig
    $p = $env:GENUT_PROJEKTE
    if (-not $p) { $p = Join-Path $script:Wurzel "projekte" }
    if (-not [IO.Path]::IsPathRooted($p)) { $p = Join-Path $script:Wurzel $p }
    $p = Voll $p
    $script:Proj = $p
    $profil = ""
    if ($env:USERPROFILE) { $profil = Voll $env:USERPROFILE }
    if ($p -eq [IO.Path]::GetPathRoot($p) -or ($profil -and $p -eq $profil) -or (Unter $script:Wurzel $p)) { return $false }
    $script:ProjInnen = (Unter $p $script:Wurzel)
    $script:Anzahl = 0
    if (Test-Path -LiteralPath $p -PathType Container) {
        foreach ($d in @(Get-ChildItem -LiteralPath $p -Directory -ErrorAction SilentlyContinue)) {
            if (Test-Path -LiteralPath (Join-Path $d.FullName "projekt.json") -PathType Leaf) { $script:Anzahl++ }
        }
    }
    return $true
}

function ManifestLesen {
    $datei = Join-Path $script:Wurzel ".werkzeuge\installation.tsv"
    if (-not (Test-Path -LiteralPath $datei -PathType Leaf)) { return }
    $zeilen = @([IO.File]::ReadAllLines($datei, $Utf8))
    $fmt = ""
    foreach ($z in $zeilen) { if ($z -match "^format`t(.*)$") { $fmt = $Matches[1].Trim() } }
    if ($fmt -and $fmt -ne "1") {
        $script:ManifestHinweis = (L "Das Manifest (.werkzeuge\installation.tsv) hat ein unbekanntes Format ($fmt); es wird nicht benutzt." "The manifest (.werkzeuge\installation.tsv) has an unknown format ($fmt); it is not used.")
        return
    }
    $script:ManifestOk = $true
    foreach ($z in $zeilen) {
        $t = $z.TrimEnd([char]13).Split([char]9)
        if ($t.Count -lt 4 -or $t[0] -ne "eintrag" -or -not $t[1] -or -not $t[2] -or -not $t[3]) { continue }
        if ($t[1] -eq "fremd" -and $t[2] -eq "nie") {
            $angabe = ""
            if ($t.Count -ge 5) { $angabe = ($t[4..($t.Count - 1)] -join "`t") }
            if (-not $script:Fremd.ContainsKey($t[3])) { $script:Fremd[$t[3]] = $angabe }
        } elseif ($t[2] -eq "genut") {
            $script:Aussen.Add(@($t[1], ($t[3..($t.Count - 1)] -join "`t")))
        }
    }
}

# ---------------------------------------------------------------- Läuft genut? (research R4)
function ProzessLebt([string]$id) {
    if (-not $id) { return $false }
    $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
    return ($null -ne $p -and -not $p.HasExited)
}

function IstGenutProzess([string]$id) {   # PID kann wiederverwendet sein: nur Prozesse, die genUt nennen
    $zeile = ""
    try { $zeile = [string](Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction Stop).CommandLine } catch { }
    if (-not $zeile) { try { $zeile = [string](Get-WmiObject Win32_Process -Filter "ProcessId = $id" -ErrorAction Stop).CommandLine } catch { } }
    if ($zeile -match 'genut') { return $true }
    try {
        $pfad = (Get-Process -Id ([int]$id) -ErrorAction Stop).Path
        if ($pfad -and (Unter $pfad $script:Wurzel)) { return $true }
    } catch { }
    return $false
}

function LaufenderServer {   # PID von genUt aus der PID-Datei, falls er läuft, sonst ""
    $datei = Join-Path $script:Wurzel ".werkzeuge\server.pid"
    if (-not (Test-Path -LiteralPath $datei -PathType Leaf)) { return "" }
    $z = @([IO.File]::ReadAllLines($datei))
    if ($z.Count -eq 0) { return "" }
    $id = ($z[0].Trim() -split '\s+')[0]
    if ($id -notmatch '^[0-9]+$') { return "" }
    if ((ProzessLebt $id) -and (IstGenutProzess $id)) { return $id }
    return ""
}

function Warten([string]$id, [int]$ms) {   # $true, wenn beendet
    $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
    if ($null -eq $p) { return $true }
    try { return $p.WaitForExit($ms) } catch { return (-not (ProzessLebt $id)) }
}

function ProzessBeenden([string]$id) {
    try { Stop-Process -Id ([int]$id) -Force -ErrorAction Stop } catch { }
    return (Warten $id 30000)
}

function FensterProzesse {   # Browser, der mit dem Profil dieses genUt-Ordners läuft (App-Fenster, 013)
    $profil = (Join-Path $script:Wurzel ".werkzeuge\fenster\profil").ToLowerInvariant()
    $alle = @()
    try { $alle = @(Get-CimInstance Win32_Process -Filter "Name = 'chrome.exe' OR Name = 'msedge.exe'" -ErrorAction Stop) } catch { }
    return @($alle | Where-Object { $_.CommandLine -and ([string]$_.CommandLine).ToLowerInvariant().Contains($profil) } | ForEach-Object { [int]$_.ProcessId })
}

function FensterSchliessen {   # Offen hielte der Browser sein Profil fest, Windows könnte den genUt-Ordner nicht löschen
    if (-not (Existiert (Join-Path $script:Wurzel ".werkzeuge\fenster\profil"))) { return }
    # Knopf im App-Fenster: Die letzte Seite (Den Bericht findest du ...) soll man noch lesen können
    if ($script:WarteAuf) {
        for ($i = 0; $i -lt 8 -and @(FensterProzesse).Count -gt 0; $i++) { Start-Sleep -Seconds 1 }
    }
    if (@(FensterProzesse).Count -eq 0) { return }
    Info (L "Schließe das genUt-Fenster ..." "Closing the genUt window ...")
    foreach ($id in @(FensterProzesse)) {   # erst wie ein Klick auf X, nur das Hauptfenster hat eines
        try { $null = (Get-Process -Id $id -ErrorAction Stop).CloseMainWindow() } catch { }
    }
    for ($i = 0; $i -lt 10 -and @(FensterProzesse).Count -gt 0; $i++) { Start-Sleep -Milliseconds 500 }
    foreach ($id in @(FensterProzesse)) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 10 -and @(FensterProzesse).Count -gt 0; $i++) { Start-Sleep -Milliseconds 500 }
}

# ---------------------------------------------------------------- Zip
function ZipName([string]$ziel) {   # wie sicherung.zip_name
    $jetzt = Get-Date
    $kandidat = Join-Path $ziel ("genut-Projekte-" + $jetzt.ToString("yyyy-MM-dd") + ".zip")
    if (-not (Existiert $kandidat) -and -not (Existiert ($kandidat + ".teil"))) { return $kandidat }
    $stamm = "genut-Projekte-" + $jetzt.ToString("yyyy-MM-dd-HHmmss")
    $kandidat = Join-Path $ziel ($stamm + ".zip")
    $n = 2
    while ((Existiert $kandidat) -or (Existiert ($kandidat + ".teil"))) {
        $kandidat = Join-Path $ziel ($stamm + " ($n).zip")
        $n++
    }
    return $kandidat
}

function ZipZielPruefen([string]$ziel) {
    if (-not $ziel -or -not (Test-Path -LiteralPath $ziel -PathType Container)) { $script:ZipFehler = (L "Den Ordner $ziel gibt es nicht." "The folder $ziel does not exist."); return $false }
    if (Unter $ziel $script:Wurzel) { $script:ZipFehler = (L "Das Ziel liegt im genUt-Ordner und würde mit gelöscht." "The target is inside the genUt folder and would be deleted with it."); return $false }
    if ((Test-Path -LiteralPath $script:Proj) -and (Unter $ziel $script:Proj)) { $script:ZipFehler = (L "Das Ziel liegt im Projektordner." "The target is inside the projects folder."); return $false }
    return $true
}

function PythonFinden {   # setzt PyExe und PyVorab; $false, wenn kein Python 3.8+ da ist
    $kandidaten = @(((Join-Path $script:Wurzel ".venv\Scripts\python.exe") + "|"), "py|-3", "python|")
    foreach ($k in $kandidaten) {
        $teile = $k.Split([char]124)
        $exe = $teile[0]
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
            $c = Get-Command $exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $c) { continue }
            $exe = $c.Path
        }
        $vorab = @()
        if ($teile[1]) { $vorab = @($teile[1]) }
        try {
            & $exe @vorab -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { $script:PyExe = $exe; $script:PyVorab = $vorab; return $true }
        } catch { }
    }
    return $false
}

function DateienSammeln([IO.DirectoryInfo]$ordner, [string]$rel, $liste) {   # ohne .geloescht\ und ohne Verknüpfungen
    foreach ($e in @($ordner.GetFileSystemInfos())) {
        if ($rel -eq "" -and $e.Name -eq ".geloescht") { continue }
        $r = if ($rel) { "$rel/$($e.Name)" } else { $e.Name }
        if ($e.Attributes -band [IO.FileAttributes]::ReparsePoint) { Warn (L "Verknüpfung übersprungen: $r" "Link skipped: $r"); continue }
        if ($e -is [IO.DirectoryInfo]) {
            $vorher = $liste.Count
            DateienSammeln $e $r $liste
            if ($liste.Count -eq $vorher -and @($e.GetFileSystemInfos()).Count -eq 0) { $liste.Add(@($e.FullName, "$r/", [long]-1)) }
        } else {
            $liste.Add(@($e.FullName, $r, [long]$e.Length))
        }
    }
}

function ZipDotnet([string]$ziel) {   # Rückfall ohne Python: .NET ZipArchive (Zip64, keine 2-GB-Grenze)
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $liste = New-Object System.Collections.Generic.List[object]
    DateienSammeln (New-Object IO.DirectoryInfo($script:Proj)) "" $liste
    $summe = [long]0
    foreach ($e in $liste) { if ($e[2] -gt 0) { $summe += $e[2] } }
    try {
        $frei = (New-Object IO.DriveInfo([IO.Path]::GetPathRoot((Voll $ziel)))).AvailableFreeSpace
        if ($frei -le $summe + 50MB) { $script:ZipFehler = (L "Für das Zip ist nicht genug Platz." "There is not enough space for the zip."); return $false }
    } catch { }
    $endgueltig = ZipName $ziel
    $teil = $endgueltig + ".teil"
    $projekte = @($liste | ForEach-Object { ($_[1] -split '/')[0] } | Sort-Object -Unique |
        Where-Object { Test-Path -LiteralPath (Join-Path $script:Proj "$_\projekt.json") -PathType Leaf })
    $fs = $null; $zip = $null
    try {
        $fs = [IO.File]::Open($teil, [IO.FileMode]::CreateNew)
        $zip = New-Object IO.Compression.ZipArchive($fs, [IO.Compression.ZipArchiveMode]::Create)
        $gemeldet = @{}
        foreach ($e in $liste) {
            $oben = ($e[1] -split '/')[0]
            if ($projekte -contains $oben -and -not $gemeldet.ContainsKey($oben)) {
                $gemeldet[$oben] = $true
                Info ((L "Projekt " "Project ") + ([array]::IndexOf($projekte, $oben) + 1) + (L " von " " of ") + $projekte.Count + ": " + $oben)
            }
            if ($e[2] -lt 0) { $null = $zip.CreateEntry("genut-Projekte/" + $e[1]); continue }
            $null = [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $e[0], "genut-Projekte/" + $e[1], [IO.Compression.CompressionLevel]::Optimal)
        }
        $zip.Dispose(); $zip = $null
        $fs.Dispose(); $fs = $null
        $pruef = [IO.Compression.ZipFile]::OpenRead($teil)
        try {
            $ist = @{}
            foreach ($x in $pruef.Entries) { if (-not $x.FullName.EndsWith("/")) { $ist[$x.FullName] = $x.Length } }
            $soll = @($liste | Where-Object { $_[2] -ge 0 })
            if ($ist.Count -ne $soll.Count) { throw (L "$($ist.Count) statt $($soll.Count) Dateien im Zip" "$($ist.Count) instead of $($soll.Count) files in the zip") }
            foreach ($e in $soll) { if ($ist["genut-Projekte/" + $e[1]] -ne $e[2]) { throw (L "Größe weicht ab: $($e[1])" "The size differs: $($e[1])") } }
        } finally { $pruef.Dispose() }
        Move-Item -LiteralPath $teil -Destination $endgueltig -ErrorAction Stop
        $script:ZipPfad = $endgueltig
        return $true
    } catch {
        $script:ZipFehler = "$_"
        if ($zip) { try { $zip.Dispose() } catch { } }
        if ($fs) { try { $fs.Dispose() } catch { } }
        Remove-Item -LiteralPath $teil -Force -ErrorAction SilentlyContinue
        return $false
    }
}

function ZipAnlegen([string]$ziel) {   # setzt ZipPfad bzw. ZipFehler
    $script:ZipFehler = ""; $script:ZipPfad = ""
    if (-not (ZipZielPruefen $ziel)) { return $false }
    Info (L "Sichere $($script:Anzahl) Projekte nach $ziel ..." "Saving $($script:Anzahl) projects to $ziel ...")
    $sicherung = Join-Path $script:Wurzel "genut\funktionen\deinstallation\sicherung.py"
    if (-not (Test-Path -LiteralPath $sicherung -PathType Leaf) -or -not (PythonFinden)) {
        Info (L "Kein Python gefunden, das Zip entsteht mit Windows-Bordmitteln." "No Python found, the zip is created with built-in Windows tools.")
        $ok = ZipDotnet $ziel
        if ($ok) { Ok (L "Zip angelegt und geprüft: $($script:ZipPfad)" "Zip created and checked: $($script:ZipPfad)") }
        return $ok
    }
    $exe = $script:PyExe
    $vorab = @($script:PyVorab)
    $fehlertext = ""
    & $exe @vorab -I -X utf8 $sicherung --quelle $script:Proj --ziel $ziel 2>&1 | ForEach-Object {
        $z = "$_"
        if ($z -match '^fortschritt (\d+) (\d+) (.*)$') { Info (L "Projekt $($Matches[1]) von $($Matches[2]): $($Matches[3])" "Project $($Matches[1]) of $($Matches[2]): $($Matches[3])") }
        elseif ($z -match '^hinweis (.*)$') { Warn $Matches[1] }
        elseif ($z -match '^fertig (.*)$') { $script:ZipPfad = $Matches[1].Trim() }
        elseif ($z.Trim()) { $fehlertext = "$fehlertext$z " }
    }
    if ($script:ZipPfad -and (Test-Path -LiteralPath $script:ZipPfad -PathType Leaf)) { Ok (L "Zip angelegt und geprüft: $($script:ZipPfad)" "Zip created and checked: $($script:ZipPfad)"); return $true }
    $script:ZipPfad = ""
    $script:ZipFehler = if ($fehlertext) { $fehlertext.Trim() } else { (L "Das Zip wurde nicht angelegt." "The zip was not created.") }
    return $false
}

# ---------------------------------------------------------------- Löschen (research R6)
function Weg([string]$p) {   # löscht Datei oder Ordner (lange Pfade, schreibgeschützt); Fehler landen in Uebrig
    if (-not (Existiert $p)) { return $true }
    $meldung = ""
    try {
        $item = Get-Item -LiteralPath $p -Force -ErrorAction Stop
        $punkt = [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
        if ($item.PSIsContainer -and $punkt) {
            [IO.Directory]::Delete($item.FullName, $false)   # Verknüpfung/Junction: nur den Verweis
        } elseif ($item.PSIsContainer) {
            try { [IO.Directory]::Delete((Lang $item.FullName), $true) }
            catch {
                & cmd.exe /c "attrib -r -s -h `"$(Lang $item.FullName)\*`" /s /d" 2>&1 | Out-Null
                try { [IO.Directory]::Delete((Lang $item.FullName), $true) }
                catch { & cmd.exe /c "rd /s /q `"$(Lang $item.FullName)`"" 2>&1 | Out-Null }
            }
        } else {
            $item.Attributes = [IO.FileAttributes]::Normal
            [IO.File]::Delete((Lang $item.FullName))
        }
    } catch { $meldung = "$_" }
    if (Existiert $p) {
        if (-not $meldung) { $meldung = (L "in Benutzung oder keine Rechte" "in use or no permission") }
        Notiz-Uebrig $p (L "ließ sich nicht löschen: $meldung" "could not be deleted: $meldung")
        return $false
    }
    return $true
}

function Geschuetzt([string]$name) {   # Namen in der Wurzel, die erst zum Schluss gehen
    return (@("pyproject.toml", "genut", "setup.sh", "setup.ps1", "deinstallieren.sh", "deinstallieren.ps1",
              "deinstallieren.bat", "LIESMICH.txt") -contains $name)
}

# Oberste Namen im genut-Ordner: ausgeliefert, vom Setup oder von der App angelegt. Gleiche Liste wie EIGENE in
# deinstallieren.sh; tests/test_deinstallieren_sh.py vergleicht beide und meldet neue Dateien, die hier fehlen.
$Eigene = @("genut", "ui", "node", "docs", "installer", "tests", "versionen", "pyproject.toml", "package.json",
            "package-lock.json", "README.md", "LICENSE", ".gitattributes", ".gitignore", "installer-schutz.txt",
            "setup.sh", "setup.ps1", "setup.bat", "deinstallieren.sh", "deinstallieren.ps1", "deinstallieren.bat",
            "start.sh", "start.command", "start.bat", "config.toml", "config.toml.bak", ".env", ".venv",
            ".werkzeuge", "node_modules", "genut.egg-info", "__pycache__", ".installation-laeuft")

function Belanglos([string]$name) {   # legt das System von selbst an
    return (@(".DS_Store", ".localized", ".directory", "desktop.ini", "Thumbs.db") -contains $name)
}

function Eigen([string]$name) {   # gehört ein oberster Eintrag des genut-Ordners zu genUt?
    return (($script:Eigene -ccontains $name) -or (Belanglos $name) -or
            ($name -match '^\.(env|config\.toml)\.[a-z0-9_]{8}$'))   # Zwischendatei eines abgebrochenen Schreibvorgangs
}

function Leeren([string]$ordner) {   # in der Wurzel nur $Eigene ohne die geschützten Namen, darunter alles; ein übriger Projektordner bleibt
    $oben = ((Voll $ordner) -eq $script:Wurzel)
    $projDa = ($script:ProjInnen -and (Test-Path -LiteralPath $script:Proj -PathType Container))
    foreach ($e in @(Get-ChildItem -LiteralPath $ordner -Force -ErrorAction SilentlyContinue)) {
        if ($oben -and (Geschuetzt $e.Name)) { continue }
        $punkt = [bool]($e.Attributes -band [IO.FileAttributes]::ReparsePoint)
        if ($projDa -and -not $punkt) {
            if ((Voll $e.FullName) -eq $script:Proj) { continue }
            if (Unter $script:Proj $e.FullName) {
                if (-not $oben -or (Eigen $e.Name)) { Leeren $e.FullName }
                continue
            }
        }
        if ($oben -and -not (Eigen $e.Name)) { Notiz-Geblieben $e.FullName; continue }
        $null = Weg $e.FullName
    }
}

function OrdnerWegWennLeer([string]$p) {   # $true, wenn er leer war und weg ist
    try { [IO.Directory]::Delete($p, $false); return $true } catch { return $false }
}

function ProjektresteLoeschen {   # Verwaltungsdateien von genUt im Projektordner; der Ordner nur, wenn er dann leer ist
    $gut = $true
    foreach ($e in @(Get-ChildItem -LiteralPath $script:Proj -Force -ErrorAction SilentlyContinue)) {
        $eigen = ((@(".lernplaene", ".geloescht", ".lernraum") -contains $e.Name) -or (Belanglos $e.Name) -or
                  ($e.Name -match '^(gruppen|faecher|zustand)\.json(\.kaputt)?$') -or
                  ($e.Name -match '^\.(gruppen|faecher|zustand)\.json\.[a-z0-9_]{8}$'))
        if ($eigen -and -not (Weg $e.FullName)) { $gut = $false }
    }
    if ((OrdnerWegWennLeer $script:Proj) -and $script:ProjInnen) {   # leere Ordner dazwischen, z. B. daten\projekte
        $oben = Split-Path -Parent $script:Proj
        while ($oben -and $oben -ne $script:Wurzel -and (Unter $oben $script:Wurzel) -and (OrdnerWegWennLeer $oben)) { $oben = Split-Path -Parent $oben }
    }
    return $gut
}

function ProjekteLoeschen {   # research R9: nur Projekte und genut-Dateien
    if (-not (Test-Path -LiteralPath $script:Proj -PathType Container)) { return }
    $fehler = $false
    foreach ($d in @(Get-ChildItem -LiteralPath $script:Proj -Directory -ErrorAction SilentlyContinue)) {
        if (Test-Path -LiteralPath (Join-Path $d.FullName "projekt.json") -PathType Leaf) { if (-not (Weg $d.FullName)) { $fehler = $true } }
    }
    if (-not (ProjektresteLoeschen)) { $fehler = $true }
    if ($fehler) { $script:ProjErgebnis = "teilweise"; return }
    Notiz-Entfernt (L "$($script:Anzahl) Projekte in $($script:Proj)" "$($script:Anzahl) projects in $($script:Proj)")
    $script:ProjErgebnis = "geloescht"
    if (Existiert $script:Proj) { Notiz-Geblieben $script:Proj }
}

function LnkZiel([string]$lnk) {   # Ziel einer Verknüpfung oder ""
    try {
        $sh = New-Object -ComObject WScript.Shell
        return [string]$sh.CreateShortcut($lnk).TargetPath
    } catch { return "" }
}

function AussenEntfernen {   # Verknüpfungen und Manifest-Einträge außerhalb der Wurzel, nur nach Prüfung (FR-013)
    $eigene = @("start.bat", ".venv\Scripts\pythonw.exe") | ForEach-Object { (Voll (Join-Path $script:Wurzel $_)).ToLowerInvariant() }
    $kandidaten = New-Object System.Collections.Generic.List[object]
    foreach ($a in $script:Aussen) { $kandidaten.Add($a) }
    foreach ($ort in @("Desktop", "Programs")) {   # die festen Orte des Setups, auch ohne Manifest
        foreach ($name in @("gen_Ut.lnk", "genUt.lnk", "genUt privat.lnk")) {
            try { $kandidaten.Add(@("bekannt", (Join-Path ([Environment]::GetFolderPath($ort)) $name))) } catch { }
        }
    }
    $erledigt = @{}
    foreach ($k in $kandidaten) {
        $art = $k[0]; $p = $k[1]
        if (-not [IO.Path]::IsPathRooted($p)) { continue }        # relativ = in der Wurzel
        $p = Voll $p
        if (Unter $p $script:Wurzel) { continue }
        if ($erledigt.ContainsKey($p.ToLowerInvariant())) { continue }
        $erledigt[$p.ToLowerInvariant()] = $true
        if (-not (Existiert $p)) { continue }                      # nicht (mehr) vorhanden: überspringen
        if ($art -eq "verknuepfung" -or $art -eq "bekannt" -or $art -eq "startmenue") {
            $ziel = ""
            if ($p.ToLowerInvariant().EndsWith(".lnk")) { $ziel = LnkZiel $p }
            $passt = $false
            if ($ziel) {
                $zv = (Voll $ziel).ToLowerInvariant()
                if ($art -eq "startmenue") { $passt = (Unter $zv $script:Wurzel) } else { $passt = ($eigene -contains $zv) }
            }
            if ($passt) {
                if (Weg $p) { Notiz-Entfernt (L "$p (Verknüpfung)" "$p (shortcut)") }
            } elseif ($art -ne "bekannt") {
                Notiz-Uebrig $p (L "zeigt nicht auf diesen genUt-Ordner" "does not point to this genUt folder")
            }
        } else {
            Notiz-Uebrig $p (L "liegt außerhalb des genUt-Ordners, nicht sicher genUt-eigen" "is outside the genUt folder, not certain to belong to genUt")
        }
    }
}

function LiesmichSchreiben {   # Kennzeile für einen späteren Lauf (Rest), Text je nach Fall
    $datei = Join-Path $script:Wurzel "LIESMICH.txt"
    if ($script:LiesmichFremd) { return }
    try {
        if ($script:BehaltenInnen) {
            $rel = $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92)
            if ($rel -eq "projekte") {
                $wieder = @((L "So nutzt du sie wieder: Installiere genUt in genau diesen Ordner, dann sind sie gleich wieder da." "To use them again: install genUt into exactly this folder and they are right back."),
                            (L "In einem anderen Ordner: Kopiere den Inhalt von '$rel' in den Ordner 'projekte' dort." "In another folder: copy the contents of '$rel' into the folder 'projekte' there."))
            } else {
                $wieder = @((L "So nutzt du sie wieder: Installiere genUt neu und kopiere den Inhalt von '$rel'" "To use them again: install genUt again and copy the contents of '$rel'"),
                            (L "in den Ordner 'projekte' der neuen Installation." "into the folder 'projekte' of the new installation."))
            }
            if ($script:InnenGeblieben) {
                $weg = @((L "So löschst du sie: Lösche den Ordner '$rel'." "To delete them: delete the folder '$rel'."), "",
                         (L "Die übrigen Dateien hier sind nicht von genUt, deshalb sind sie geblieben." "The other files here are not from genUt, that is why they stayed."))
            } else { $weg = @((L "So löschst du sie: Lösche diesen ganzen Ordner." "To delete them: delete this whole folder.")) }
            TextSchreiben $datei (@(
                "genut-deinstalliert",
                (L "genUt wurde am $((Get-Date).ToString("dd.MM.yyyy")) aus diesem Ordner entfernt." "genUt was removed from this folder on $((Get-Date).ToString("dd MMM yyyy", [Globalization.CultureInfo]::InvariantCulture))."),
                "",
                (L "Im Ordner '$rel' liegen deine Projekte, unverändert." "Your projects are in the folder '$rel', unchanged."),
                "") + $wieder + $weg)
        } elseif ($script:InnenGeblieben) {
            TextSchreiben $datei @(
                "genut-deinstalliert",
                (L "genUt wurde am $((Get-Date).ToString("dd.MM.yyyy")) aus diesem Ordner entfernt." "genUt was removed from this folder on $((Get-Date).ToString("dd MMM yyyy", [Globalization.CultureInfo]::InvariantCulture))."),
                "",
                (L "Was hier noch liegt, ist nicht von genUt. Deshalb ist es geblieben." "What is still here is not from genUt. That is why it stayed."))
        } else {
            TextSchreiben $datei @(
                "genut-deinstalliert",
                (L "genUt wird gerade aus diesem Ordner entfernt. Ist diese Datei noch da, wurde die Deinstallation" "genUt is being removed from this folder. If this file is still here, uninstalling was"),
                (L "unterbrochen: Du kannst diesen Ordner löschen." "interrupted: you can delete this folder."))
        }
    } catch { }
}

# ---------------------------------------------------------------- Bericht und Anleitung (research R12)
# Anleitungen der Anbieter, geprüft am 2026-12-22 (vor jedem Release erneut prüfen, TODO.md):
#   Claude Code: https://code.claude.com/docs/en/setup („Uninstall Claude Code“)
#   uv:          https://docs.astral.sh/uv/getting-started/installation/ („Uninstallation“)
#   Ollama:      https://docs.ollama.com/macos, https://docs.ollama.com/linux („Uninstall“), https://docs.ollama.com/windows
#   Git:         https://git-scm.com/ (unter macOS/Linux installiert das Setup Git nie)
function Herkunft([string]$programm) {
    if ($script:ManifestOk -and $script:Fremd.ContainsKey($programm)) {
        $a = $script:Fremd[$programm]
        if ($a) { return (L "vom genUt-Setup installiert ($a)" "installed by the genUt setup ($a)") }
        return (L "vom genUt-Setup installiert" "installed by the genUt setup")
    }
    return (L "falls vorhanden" "if present")
}

function Anleitung {
    $z = New-Object System.Collections.Generic.List[string]
    $z.Add("Claude Code – " + (Herkunft "claude"))
    $z.Add((L "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."))
    $z.Add((L "  Entfernen laut offizieller Anleitung (https://code.claude.com/docs/en/setup), in PowerShell:" "  Remove it as described in the official instructions (https://code.claude.com/docs/en/setup), in PowerShell:"))
    $z.Add('    Remove-Item -Path "$env:USERPROFILE\.local\bin\claude.exe" -Force')
    $z.Add('    Remove-Item -Path "$env:USERPROFILE\.local\share\claude" -Recurse -Force')
    $z.Add((L "  Anmeldung und Einstellungen liegen in %USERPROFILE%\.claude und %USERPROFILE%\.claude.json. Löschst du" "  Your sign-in and settings are in %USERPROFILE%\.claude and %USERPROFILE%\.claude.json. If you delete them,"))
    $z.Add((L "  sie, sind auch die Einstellungen anderer Claude-Programme weg. Andere Installationswege (npm, winget): siehe Anleitung." "  the settings of other Claude programs are gone too. Other ways of installing (npm, winget): see the instructions."))
    $z.Add("")
    $z.Add((L "uv und das darüber geladene Python – " "uv and the Python downloaded through it – ") + (Herkunft "uv"))
    $z.Add((L "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."))
    $z.Add((L "  Entfernen laut offizieller Anleitung (https://docs.astral.sh/uv/getting-started/installation/), in PowerShell:" "  Remove it as described in the official instructions (https://docs.astral.sh/uv/getting-started/installation/), in PowerShell:"))
    $z.Add('    uv cache clean')
    $z.Add('    rm -r "$(uv python dir)"')
    $z.Add('    rm -r "$(uv tool dir)"')
    $z.Add('    rm $HOME\.local\bin\uv.exe')
    $z.Add('    rm $HOME\.local\bin\uvx.exe')
    $z.Add('    rm $HOME\.local\bin\uvw.exe')
    $z.Add("")
    $z.Add((L "Ollama und die geladenen Modelle – " "Ollama and the downloaded models – ") + (Herkunft "ollama"))
    $z.Add((L "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen. Modelle belegen oft mehrere GB." "  genUt did not remove it. Other programs may use it too. Models often take up several GB."))
    $z.Add((L "  Entfernen: Einstellungen > Apps > Installierte Apps > Ollama > Deinstallieren." "  Remove it: Settings > Apps > Installed apps > Ollama > Uninstall."))
    $z.Add((L "  Modelle löschen: den Ordner %HOMEPATH%\.ollama. Anleitung: https://docs.ollama.com/windows" "  Delete the models: the folder %HOMEPATH%\.ollama. Instructions: https://docs.ollama.com/windows"))
    $z.Add("")
    $z.Add("Git – " + (Herkunft "git"))
    $z.Add((L "  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen." "  genUt did not remove it. Other programs may use it too."))
    $z.Add((L "  Entfernen: Einstellungen > Apps > Installierte Apps > Git > Deinstallieren, oder in PowerShell:" "  Remove it: Settings > Apps > Installed apps > Git > Uninstall, or in PowerShell:"))
    $z.Add("    winget uninstall --id Git.Git -e")
    return ,$z
}

function BerichtText {
    $z = New-Object System.Collections.Generic.List[string]
    $z.Add((L "== Entfernt ==" "== Removed =="))
    if ($script:Entfernt.Count) { foreach ($e in $script:Entfernt) { $z.Add($e) } } else { $z.Add((L "- nichts" "- nothing")) }
    $z.Add("")
    $z.Add((L "== Nicht entfernt ==" "== Not removed =="))
    foreach ($e in $script:Uebrig) { $z.Add($e) }
    foreach ($e in $script:Geblieben) { $z.Add($e) }
    if ($script:Uebrig.Count + $script:Geblieben.Count -eq 0) { $z.Add((L "- nichts, was zu genUt gehört" "- nothing that belongs to genUt")) }
    if ($script:ManifestHinweis) { $z.Add("- " + $script:ManifestHinweis) }
    $z.Add("")
    $z.Add((L "== Deine Projekte ==" "== Your projects =="))
    $z.Add((L "Projektordner: " "Projects folder: ") + $script:Proj)
    switch ($script:ProjErgebnis) {
        "behalten" { $z.Add((L "Behalten: Die Projekte liegen unverändert dort." "Kept: the projects are still there, unchanged.")) }
        "geloescht" { $z.Add((L "Gelöscht." "Deleted.")) }
        "teilweise" { $z.Add((L "Teilweise gelöscht (siehe 'Nicht entfernt')." "Partly deleted (see 'Not removed').")) }
        default { $z.Add((L "Keine Projekte." "No projects.")) }
    }
    if ($script:ZipPfad) { $z.Add("Zip: " + $script:ZipPfad) } else { $z.Add((L "Kein Zip angelegt." "No zip created.")) }
    if ($script:ProjErgebnis -eq "behalten" -or $script:ZipPfad) {
        if ($script:BehaltenInnen -and $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92) -eq "projekte") {
            $z.Add((L "Installierst du genUt wieder in denselben Ordner, sind deine Projekte gleich wieder da." "If you install genUt into the same folder again, your projects are right back."))
        }
        $z.Add((L "So nutzt du sie woanders: Installiere genUt neu und kopiere die Projekte (aus dem Zip den Inhalt von" "To use them somewhere else: install genUt again and copy the projects (from the zip, the contents of"))
        $z.Add((L "'genut-Projekte') in den Ordner 'projekte' der neuen Installation." "'genut-Projekte') into the folder 'projekte' of the new installation."))
    }
    $z.Add("")
    $z.Add((L "== Programme, die genUt genutzt hat ==" "== Programs that genUt used =="))
    foreach ($e in (Anleitung)) { $z.Add($e) }
    $z.Add("")
    $z.Add((L "== Schlüssel und Browserdaten ==" "== Keys and browser data =="))
    $z.Add((L "Widerrufe deine API-Schlüssel beim Anbieter, wenn du sie nicht mehr brauchst." "Revoke your API keys with the provider when you no longer need them."))
    $z.Add("  Gemini: https://aistudio.google.com/apikey")
    $z.Add((L "  Weitere KIs (API-Profile): auf der Seite des jeweiligen Anbieters." "  Other AIs (API profiles): on the website of the provider."))
    if (Existiert (Join-Path $script:Wurzel ".env")) { $z.Add((L "Die Schlüsseldatei .env liegt noch im genUt-Ordner." "The key file .env is still in the genUt folder.")) }
    else { $z.Add((L "Die Schlüsseldatei .env ist gelöscht." "The key file .env has been deleted.")) }
    $z.Add((L "Dein Übungsfortschritt liegt bei den Projekten. Lernseiten, die du als Datei geöffnet hast, merken ihn sich nur" "Your practice progress is stored with the projects. Study pages that you opened as a file only remember it"))
    $z.Add((L "im Browser, bis du dort die Websitedaten löschst." "in the browser until you delete the site data there."))
    return ,$z
}

function BerichtAusgeben {
    if ($script:BerichtFertig) { return }
    $script:BerichtFertig = $true
    $text = BerichtText
    Write-Host ""
    foreach ($zeile in $text) { Write-Host $zeile }
    if ($script:BerichtDatei) {
        # Ist der Schreibtisch gesperrt (überwachter Ordnerzugriff), landet der Bericht im Benutzerordner
        foreach ($ziel in @($script:BerichtDatei, (Join-Path $env:USERPROFILE (Split-Path -Leaf $script:BerichtDatei)))) {
            try { TextSchreiben $ziel ([string[]]$text); Info (L "Bericht gespeichert: $ziel" "Report saved: $ziel"); return }
            catch { Warn (L "Bericht ließ sich nicht speichern: $ziel" "The report could not be saved: $ziel") }
        }
    }
}

# ---------------------------------------------------------------- Ablauf
function Uebersicht {
    Titel (L "Übersicht" "Overview")
    Info (L "genUt-Ordner: $($script:Wurzel)" "genUt folder: $($script:Wurzel)")
    Info (L "Das wird entfernt: der genUt-Ordner mit Programm, Python-Umgebung (.venv), Node-Paketen, Einstellungen," "This will be removed: the genUt folder with the program, the Python environment (.venv), Node packages, settings,")
    Info (L "  Schlüsseldatei (.env) und Startbefehlen, dazu die Einträge genUt im Startmenü und auf dem Desktop." "  the key file (.env) and start commands, and the entries genUt in the Start menu and on the desktop.")
    Info (L "  Eigene Dateien, die du dazugelegt hast, bleiben." "  Files of your own that you put there stay.")
    Info (L "Das bleibt: Claude, Ollama, uv/Python und Git. Der Bericht am Ende sagt, wie du sie selbst entfernst." "This stays: Claude, Ollama, uv/Python and Git. The report at the end tells you how to remove them yourself.")
    if ($script:Anzahl -gt 0) { Info (L "Projekte: $($script:Anzahl) in $($script:Proj) (bleiben, wenn du nichts anderes sagst)" "Projects: $($script:Anzahl) in $($script:Proj) (they stay unless you say otherwise)") }
    else { Info (L "Projekte: keine" "Projects: none") }
    if ($script:ManifestHinweis) { Warn $script:ManifestHinweis }
}

function Fragen {   # Rückfragen 2–4; $false = abgebrochen
    if ($script:Anzahl -gt 0 -and -not (ZipEntschieden)) {
        if (Frage (L "Projekte vorher als Zip sichern?" "Save your projects as a zip first?") "j") {
            $vorschlag = Schreibtisch
            while ($true) {
                $a = Read-Host (L "Wohin? [$vorschlag]" "Where to? [$vorschlag]")
                if (-not $a) { $a = $vorschlag }
                if (ZipZielPruefen $a) { $script:ZipZiel = $a; break }
                Warn $script:ZipFehler
            }
        } else { $script:KeinZip = $true }
    }
    if ($script:Anzahl -gt 0 -and -not $script:ProjekteWahl) {
        $script:ProjekteWahl = "behalten"
        if (Frage (L "Projekte löschen?" "Delete the projects?") "n") {
            $a = Read-Host (L "Wirklich alle $($script:Anzahl) Projekte löschen? Tippe: löschen (oder loeschen)" "Really delete all $($script:Anzahl) projects? Type: delete")
            if (@((L "löschen" "delete"), (L "loeschen" "delete")) -contains "$a".Trim()) { $script:ProjekteWahl = "loeschen" }
            else { Info (L "Die Projekte bleiben." "The projects stay.") }
        }
    }
    if (-not $script:Ja) {
        if (-not (Frage (L "genUt jetzt deinstallieren?" "Uninstall genUt now?") "n")) { Info (L "Abgebrochen, nichts wurde geändert." "Cancelled, nothing was changed."); return $false }
    }
    return $true
}

function GenutStoppen {   # 0 = weiter, sonst Exit-Code
    if ($script:WarteAuf) {
        Info (L "Warte, bis genUt sich beendet hat ..." "Waiting for genUt to close ...")
        if (-not (Warten $script:WarteAuf 30000)) {
            $id = LaufenderServer
            if ($id -eq $script:WarteAuf) {
                if (-not (ProzessBeenden $id)) { Fehler (L "genUt (PID $id) ließ sich nicht beenden. Es wurde nichts gelöscht." "genUt (PID $id) could not be closed. Nothing was deleted."); return 1 }
            } else { Fehler (L "Prozess $($script:WarteAuf) läuft noch. Es wurde nichts gelöscht." "Process $($script:WarteAuf) is still running. Nothing was deleted."); return 2 }
        }
    }
    $id = LaufenderServer
    if (-not $id) { return 0 }
    if ($script:Interaktiv) {
        if (-not (Frage (L "genUt läuft gerade (PID $id). Jetzt beenden?" "genUt is running (PID $id). Close it now?") "j")) { Info (L "Abgebrochen, nichts wurde geändert." "Cancelled, nothing was changed."); return 3 }
    } elseif (-not $script:WarteAuf) {
        Fehler (L "genUt läuft gerade (PID $id). Beende genUt zuerst. Es wurde nichts geändert." "genUt is running (PID $id). Close genUt first. Nothing was changed.")
        return 2
    }
    Info (L "Beende genUt (PID $id) ..." "Closing genUt (PID $id) ...")
    if (-not (ProzessBeenden $id)) { Fehler (L "genUt (PID $id) ließ sich nicht beenden. Es wurde nichts gelöscht." "genUt (PID $id) could not be closed. Nothing was deleted."); return 1 }
    Ok (L "genUt ist beendet." "genUt has been closed.")
    return 0
}

function Sichern {   # 0 = weiter, sonst Exit-Code (bis hier ist nichts gelöscht)
    if (-not $script:ZipZiel) { return 0 }
    if ($script:Anzahl -eq 0) { Info (L "Keine Projekte, kein Zip nötig." "No projects, no zip needed."); return 0 }
    $ziel = $script:ZipZiel
    while ($true) {
        if (ZipAnlegen $ziel) { return 0 }
        if (-not $script:Interaktiv) { Fehler (L "Zip fehlgeschlagen: $($script:ZipFehler) Es wurde nichts gelöscht." "The zip failed: $($script:ZipFehler) Nothing was deleted."); return 1 }
        $a = Read-Host (L "Zip fehlgeschlagen: $($script:ZipFehler) Anderes Ziel (z), ohne Zip weiter (w) oder abbrechen (A)?" "The zip failed: $($script:ZipFehler) Another target (t), continue without a zip (w) or cancel (C)?")
        if ($a -eq "z" -or $a -eq "t") { $ziel = Read-Host (L "Wohin?" "Where to?") }
        elseif ($a -eq "w") { $script:ZipZiel = ""; return 0 }
        else { Info (L "Abgebrochen, nichts wurde gelöscht." "Cancelled, nothing was deleted."); return 3 }
    }
}

function Entfernen {   # Projekte (falls gewählt) -> außen -> Wurzel -> Merkmale -> eigene Skripte
    $script:Geaendert = $true
    Titel (L "Entfernen" "Removing")
    # Windows löscht keinen Ordner, der das aktuelle Verzeichnis eines Prozesses ist
    try { Set-Location -LiteralPath $env:USERPROFILE; [Environment]::CurrentDirectory = $env:USERPROFILE } catch { }
    if ($script:ProjInnen -and $script:ProjekteWahl -eq "behalten" -and (Test-Path -LiteralPath $script:Proj -PathType Container)) { $script:BehaltenInnen = $true }
    if ((Existiert (Join-Path $script:Wurzel "LIESMICH.txt")) -and -not (IstRest)) { $script:LiesmichFremd = $true; Notiz-Geblieben (Join-Path $script:Wurzel "LIESMICH.txt") }
    if ($script:ProjekteWahl -eq "loeschen" -and (-not $script:ProjInnen -or $script:Anzahl -gt 0)) {
        Info (L "Lösche die Projekte in $($script:Proj) ..." "Deleting the projects in $($script:Proj) ...")
        ProjekteLoeschen
    } elseif ($script:Anzahl -gt 0 -or $script:BehaltenInnen) {
        $script:ProjErgebnis = "behalten"
    } elseif ($script:ProjInnen -and (Test-Path -LiteralPath $script:Proj -PathType Container)) {   # keine Projekte: Reste von genUt weg, Fremdes bleibt
        $null = ProjektresteLoeschen
        if (Existiert $script:Proj) { Notiz-Geblieben $script:Proj }
    }
    AussenEntfernen
    Info (L "Lösche den genUt-Ordner $($script:Wurzel) ..." "Deleting the genUt folder $($script:Wurzel) ...")
    Leeren $script:Wurzel
    LiesmichSchreiben
    foreach ($n in @("genut", "pyproject.toml", "setup.sh", "setup.ps1", "deinstallieren.sh", "deinstallieren.bat")) {
        $null = Weg (Join-Path $script:Wurzel $n)
    }
    $skript = Join-Path $script:Wurzel "deinstallieren.ps1"
    if ($script:BehaltenInnen) {
        $null = Weg $skript
        $rel = $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92)
        if ($script:InnenGeblieben) { Notiz-Entfernt (L "alles von genUt im Ordner $($script:Wurzel); '$rel' und LIESMICH.txt bleiben" "everything from genUt in the folder $($script:Wurzel); '$rel' and LIESMICH.txt stay") }
        else { Notiz-Entfernt (L "alles im genUt-Ordner $($script:Wurzel) außer '$rel' und LIESMICH.txt" "everything in the genUt folder $($script:Wurzel) except '$rel' and LIESMICH.txt") }
    } elseif ($script:InnenGeblieben) {
        $null = Weg $skript
        Notiz-Entfernt (L "alles von genUt im Ordner $($script:Wurzel)" "everything from genUt in the folder $($script:Wurzel)")
    } else {
        $null = Weg (Join-Path $script:Wurzel "LIESMICH.txt")
        $null = Weg $skript
        try { [IO.Directory]::Delete($script:Wurzel, $false) } catch { }
        if (Existiert $script:Wurzel) { Notiz-Uebrig $script:Wurzel (L "Ordner ist nicht leer oder in Benutzung" "the folder is not empty or in use") }
        else { Notiz-Entfernt (L "$($script:Wurzel) (genUt-Ordner mit Programm, Python-Umgebung, Node-Paketen, Einstellungen, Schlüsseldatei und Startbefehlen)" "$($script:Wurzel) (genUt folder with the program, Python environment, Node packages, settings, key file and start commands)") }
    }
}

# ---------------------------------------------------------------- Start
Write-Host (L "genUt – Deinstallation" "genUt – Uninstall") -ForegroundColor White
try {
    if ($WurzelAngabe) { $Wurzel = Voll $WurzelAngabe } else { $Wurzel = Voll $PSScriptRoot }
} catch { Fehler (L "Ungültiger Ordner: $WurzelAngabe" "Invalid folder: $WurzelAngabe"); Beenden 2 }

# ---- Prüfungen, vor jeder Änderung (data-model „Zustände der Prüfung“)
$profilVoll = ""
if ($env:USERPROFILE) { $profilVoll = Voll $env:USERPROFILE }
if ($Wurzel -eq [IO.Path]::GetPathRoot($Wurzel) -or ($profilVoll -and (Unter $profilVoll $Wurzel))) {
    Fehler (L "$Wurzel ist keine genUt-Installation. Es wurde nichts geändert." "$Wurzel is not a genUt installation. Nothing was changed."); Beenden 2
}
if (-not (IstGenut)) {
    if (IstRest) { Ok (L "genUt ist hier schon entfernt (siehe LIESMICH.txt). Es wurde nichts geändert." "genUt has already been removed here (see LIESMICH.txt). Nothing was changed."); Beenden 0 }
    Fehler (L "$Wurzel ist keine genUt-Installation (es fehlen pyproject.toml, genut\ oder setup.ps1)." "$Wurzel is not a genUt installation (pyproject.toml, genut\ or setup.ps1 is missing).")
    Fehler (L "Das Skript muss im genUt-Ordner liegen (oder -Wurzel nennen). Es wurde nichts geändert." "The script has to be in the genUt folder (or pass -Wurzel). Nothing was changed.")
    Beenden 2
}
if (IstGit) {
    Fehler (L "$Wurzel ist ein Git-Arbeitsordner. Die Deinstallation löscht hier nichts." "$Wurzel is a Git working folder. The uninstaller deletes nothing here.")
    Fehler (L "Lösche den Ordner selbst, wenn du ihn nicht mehr brauchst." "Delete the folder yourself when you no longer need it.")
    Beenden 2
}
if (IstSchule) {
    Info (L "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt." "The school version runs as a Docker image on a server operated by an administrator.")
    Info (L "Dieses Skript entfernt sie nicht. Anleitung: docs/schule/" "This script does not remove it. Instructions: docs/schule/")
    Beenden 0
}
if (-not (Projektordner)) {
    Fehler (L "Der Projektordner $Proj ist ungültig (Benutzerordner, Laufwerk oder enthält genUt). Es wurde nichts geändert." "The projects folder $Proj is not valid (home folder, drive or contains genUt). Nothing was changed.")
    Beenden 2
}
ManifestLesen

if (-not $Interaktiv) {
    if (-not $Ja) { Fehler (L "Ohne Konsole braucht das Skript -Ja (Hilfe: -Hilfe). Es wurde nichts geändert." "Without a console the script needs -Ja (help: -Hilfe). Nothing was changed."); Beenden 2 }
    if ($Anzahl -gt 0 -and (-not (ZipEntschieden) -or -not $ProjekteWahl)) {
        Fehler (L "Es gibt $Anzahl Projekte: Ohne Konsole braucht das Skript -Zip <ordner>, -ZipVorhanden <datei>" "There are $Anzahl projects: without a console the script needs -Zip <folder>, -ZipVorhanden <file>")
        Fehler (L "oder -KeinZip und -Projekte behalten|loeschen. Es wurde nichts geändert." "or -KeinZip and -Projekte behalten|loeschen. Nothing was changed.")
        Beenden 2
    }
    if ($ZipZiel -and $Anzahl -gt 0 -and -not (ZipZielPruefen $ZipZiel)) {
        Fehler (L "Zip-Ziel ungültig: $ZipFehler Es wurde nichts geändert." "The zip target is not valid: $ZipFehler Nothing was changed."); Beenden 2
    }
}
if ($ZipVorhanden) { $ZipPfad = $ZipVorhanden }

Uebersicht
if (-not (Fragen)) { Beenden 3 }
$code = GenutStoppen
if ($code -ne 0) { Beenden $code }
$code = Sichern
if ($code -ne 0) { Beenden $code }
FensterSchliessen

try {
    Entfernen
} catch {
    Notiz-Uebrig $Wurzel (L "Abbruch: $_" "Stopped: $_")
}
BerichtAusgeben
if ($Uebrig.Count -gt 0) { Warn (L "Fertig, aber nicht alles ließ sich entfernen (siehe 'Nicht entfernt')." "Done, but not everything could be removed (see 'Not removed')."); Beenden 1 }
Ok (L "genUt ist entfernt." "genUt has been removed.")
if ($Geblieben.Count -gt 0) { Info (L "Was nicht zu genUt gehört, ist geblieben (siehe 'Nicht entfernt')." "What does not belong to genUt has stayed (see 'Not removed').") }
Beenden 0
