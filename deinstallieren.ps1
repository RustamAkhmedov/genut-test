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
# deinstallieren.bat kopiert dieses Skript nach %TEMP% und startet die Kopie mit -Wurzel: Windows kann einen
# Ordner nicht löschen, in dem ein laufendes Skript oder das aktuelle Verzeichnis eines Prozesses liegt.
#
# Sicherheitsregeln (research.md R2–R4, R6, R9): alles wird VOR der ersten Änderung geprüft (genut-Merkmale,
# Git-Arbeitsordner, Schul-Version, Projektordner); die Merkmale (pyproject.toml, genut\, setup.*) gehen zuletzt;
# außerhalb des genut-Ordners wird nur gelöscht, was nachweislich auf ihn zeigt.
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

function Konsole {   # Doppelklick oder Konsole: dann wartet das Skript am Ende auf eine Taste
    try { return ((-not [Console]::IsInputRedirected) -and [Environment]::UserInteractive) } catch { return $false }
}

function Beenden([int]$code) {
    if ($script:Geaendert) { BerichtAusgeben }
    if (-not $script:OhnePause -and (Konsole)) {
        Write-Host ""
        Write-Host "Taste drücken, um das Fenster zu schließen ..."
        try { $null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown") } catch { }
    }
    if ($AlteKonsole) { try { [Console]::OutputEncoding = $AlteKonsole } catch { } }
    # eigene Kopie in %TEMP% (von deinstallieren.bat oder dem Knopf) löschen; PowerShell hat sie ganz gelesen
    try {
        if ($PSCommandPath -and $env:TEMP -and (Unter $PSCommandPath ([IO.Path]::GetFullPath($env:TEMP)))) {
            Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
        }
    } catch { }
    exit $code
}

function Hilfe {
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
    if (@("wurzel", "zip", "zipvorhanden", "projekte", "warteauf", "bericht") -contains $schalter) {
        if ($null -eq $wert) {
            if ($i + 1 -ge $Rest.Count -or ([string]$Rest[$i + 1]) -eq "") {
                Fehler "$name braucht einen Wert (Hilfe: deinstallieren.bat -Hilfe)"; Beenden 1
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
        Fehler "Unbekannte Option: $roh (Hilfe: deinstallieren.bat -Hilfe)"
        Beenden 1
    }
    $i++
}
if ($ProjekteWahl -eq "löschen") { $ProjekteWahl = "loeschen" }
if (@("", "behalten", "loeschen") -notcontains $ProjekteWahl) { Fehler "-Projekte kennt behalten und loeschen (nicht '$ProjekteWahl')"; Beenden 1 }
if ($WarteAuf -and $WarteAuf -notmatch '^[0-9]+$') { Fehler "-WarteAuf braucht eine Prozessnummer (nicht '$WarteAuf')"; Beenden 1 }
$n = 0
if ($ZipZiel) { $n++ }
if ($KeinZip) { $n++ }
if ($ZipVorhanden) { $n++ }
if ($n -gt 1) { Fehler "-Zip, -ZipVorhanden und -KeinZip schließen einander aus"; Beenden 1 }
function ZipEntschieden { return ([bool]$script:ZipZiel -or $script:KeinZip -or [bool]$script:ZipVorhanden) }

# Interaktiv nur mit Konsole (stdin nicht umgeleitet, nicht -NonInteractive)
$umgeleitet = $true
try { $umgeleitet = [Console]::IsInputRedirected } catch { $umgeleitet = $true }
$nichtInteraktiv = @([Environment]::GetCommandLineArgs() | Where-Object { "$_" -match '^-noni' }).Count -gt 0
if (-not $umgeleitet -and -not $nichtInteraktiv -and [Environment]::UserInteractive) { $Interaktiv = $true }

function Frage([string]$text, [string]$vorgabe) {   # $true = ja; j/n ist die Antwort bei Enter
    if ($vorgabe -eq "j") { $a = Read-Host "$text [J/n]" } else { $a = Read-Host "$text [j/N]" }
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
        $script:ManifestHinweis = "Das Manifest (.werkzeuge\installation.tsv) hat ein unbekanntes Format ($fmt); es wird nicht benutzt."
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
    Info "Schließe das genUt-Fenster ..."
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
    if (-not $ziel -or -not (Test-Path -LiteralPath $ziel -PathType Container)) { $script:ZipFehler = "Den Ordner $ziel gibt es nicht."; return $false }
    if (Unter $ziel $script:Wurzel) { $script:ZipFehler = "Das Ziel liegt im genUt-Ordner und würde mit gelöscht."; return $false }
    if ((Test-Path -LiteralPath $script:Proj) -and (Unter $ziel $script:Proj)) { $script:ZipFehler = "Das Ziel liegt im Projektordner."; return $false }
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
        if ($e.Attributes -band [IO.FileAttributes]::ReparsePoint) { Warn "Verknüpfung übersprungen: $r"; continue }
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
        if ($frei -le $summe + 50MB) { $script:ZipFehler = "Für das Zip ist nicht genug Platz."; return $false }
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
                Info ("Projekt " + ([array]::IndexOf($projekte, $oben) + 1) + " von " + $projekte.Count + ": " + $oben)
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
            if ($ist.Count -ne $soll.Count) { throw "$($ist.Count) statt $($soll.Count) Dateien im Zip" }
            foreach ($e in $soll) { if ($ist["genut-Projekte/" + $e[1]] -ne $e[2]) { throw "Größe weicht ab: $($e[1])" } }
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
    Info "Sichere $($script:Anzahl) Projekte nach $ziel ..."
    $sicherung = Join-Path $script:Wurzel "genut\funktionen\deinstallation\sicherung.py"
    if (-not (Test-Path -LiteralPath $sicherung -PathType Leaf) -or -not (PythonFinden)) {
        Info "Kein Python gefunden, das Zip entsteht mit Windows-Bordmitteln."
        $ok = ZipDotnet $ziel
        if ($ok) { Ok "Zip angelegt und geprüft: $($script:ZipPfad)" }
        return $ok
    }
    $exe = $script:PyExe
    $vorab = @($script:PyVorab)
    $fehlertext = ""
    & $exe @vorab -I -X utf8 $sicherung --quelle $script:Proj --ziel $ziel 2>&1 | ForEach-Object {
        $z = "$_"
        if ($z -match '^fortschritt (\d+) (\d+) (.*)$') { Info "Projekt $($Matches[1]) von $($Matches[2]): $($Matches[3])" }
        elseif ($z -match '^hinweis (.*)$') { Warn $Matches[1] }
        elseif ($z -match '^fertig (.*)$') { $script:ZipPfad = $Matches[1].Trim() }
        elseif ($z.Trim()) { $fehlertext = "$fehlertext$z " }
    }
    if ($script:ZipPfad -and (Test-Path -LiteralPath $script:ZipPfad -PathType Leaf)) { Ok "Zip angelegt und geprüft: $($script:ZipPfad)"; return $true }
    $script:ZipPfad = ""
    $script:ZipFehler = if ($fehlertext) { $fehlertext.Trim() } else { "Das Zip wurde nicht angelegt." }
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
        if (-not $meldung) { $meldung = "in Benutzung oder keine Rechte" }
        Notiz-Uebrig $p "ließ sich nicht löschen: $meldung"
        return $false
    }
    return $true
}

function Geschuetzt([string]$name) {   # Namen in der Wurzel, die erst zum Schluss gehen
    return (@("pyproject.toml", "genut", "setup.sh", "setup.ps1", "deinstallieren.sh", "deinstallieren.ps1",
              "deinstallieren.bat", "LIESMICH.txt") -contains $name)
}

function Leeren([string]$ordner) {   # alles darin außer den geschützten Namen (nur in der Wurzel) und dem behaltenen Projektordner
    foreach ($e in @(Get-ChildItem -LiteralPath $ordner -Force -ErrorAction SilentlyContinue)) {
        if ((Voll $ordner) -eq $script:Wurzel -and (Geschuetzt $e.Name)) { continue }
        $punkt = [bool]($e.Attributes -band [IO.FileAttributes]::ReparsePoint)
        if ($script:BehaltenInnen -and -not $punkt) {
            if ((Voll $e.FullName) -eq $script:Proj) { continue }
            if (Unter $script:Proj $e.FullName) { Leeren $e.FullName; continue }
        }
        $null = Weg $e.FullName
    }
}

function ProjekteLoeschen {   # research R9: nur Projekte und genut-Dateien, der Ordner nur, wenn er dann leer ist
    if (-not (Test-Path -LiteralPath $script:Proj -PathType Container)) { return }
    $fehler = $false
    foreach ($d in @(Get-ChildItem -LiteralPath $script:Proj -Directory -ErrorAction SilentlyContinue)) {
        if (Test-Path -LiteralPath (Join-Path $d.FullName "projekt.json") -PathType Leaf) { if (-not (Weg $d.FullName)) { $fehler = $true } }
    }
    foreach ($n in @("gruppen.json", ".lernplaene", ".geloescht", "zustand.json")) {
        if (-not (Weg (Join-Path $script:Proj $n))) { $fehler = $true }
    }
    if (@(Get-ChildItem -LiteralPath $script:Proj -Force -ErrorAction SilentlyContinue).Count -eq 0) {
        Remove-Item -LiteralPath $script:Proj -Force -ErrorAction SilentlyContinue
    }
    if ($fehler) { $script:ProjErgebnis = "teilweise" }
    else { Notiz-Entfernt "$($script:Anzahl) Projekte in $($script:Proj)"; $script:ProjErgebnis = "geloescht" }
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
                if (Weg $p) { Notiz-Entfernt "$p (Verknüpfung)" }
            } elseif ($art -ne "bekannt") {
                Notiz-Uebrig $p "zeigt nicht auf diesen genUt-Ordner"
            }
        } else {
            Notiz-Uebrig $p "liegt außerhalb des genUt-Ordners, nicht sicher genUt-eigen"
        }
    }
}

function LiesmichSchreiben {   # Kennzeile für einen späteren Lauf (Rest), Text je nach Fall
    $datei = Join-Path $script:Wurzel "LIESMICH.txt"
    try {
        if ($script:BehaltenInnen) {
            $rel = $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92)
            if ($rel -eq "projekte") {
                $wieder = @("So nutzt du sie wieder: Installiere genUt in genau diesen Ordner, dann sind sie gleich wieder da.",
                            "In einem anderen Ordner: Kopiere den Inhalt von '$rel' in den Ordner 'projekte' dort.")
            } else {
                $wieder = @("So nutzt du sie wieder: Installiere genUt neu und kopiere den Inhalt von '$rel'",
                            "in den Ordner 'projekte' der neuen Installation.")
            }
            TextSchreiben $datei (@(
                "genut-deinstalliert",
                ("genUt wurde am " + (Get-Date).ToString("dd.MM.yyyy") + " aus diesem Ordner entfernt."),
                "",
                "Im Ordner '$rel' liegen deine Projekte, unverändert.",
                "") + $wieder + @("So löschst du sie: Lösche diesen ganzen Ordner."))
        } else {
            TextSchreiben $datei @(
                "genut-deinstalliert",
                "genUt wird gerade aus diesem Ordner entfernt. Ist diese Datei noch da, wurde die Deinstallation",
                "unterbrochen: Du kannst diesen Ordner löschen.")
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
        if ($a) { return "vom genUt-Setup installiert ($a)" }
        return "vom genUt-Setup installiert"
    }
    return "falls vorhanden"
}

function Anleitung {
    $z = New-Object System.Collections.Generic.List[string]
    $z.Add("Claude Code – " + (Herkunft "claude"))
    $z.Add("  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen.")
    $z.Add("  Entfernen laut offizieller Anleitung (https://code.claude.com/docs/en/setup), in PowerShell:")
    $z.Add('    Remove-Item -Path "$env:USERPROFILE\.local\bin\claude.exe" -Force')
    $z.Add('    Remove-Item -Path "$env:USERPROFILE\.local\share\claude" -Recurse -Force')
    $z.Add("  Anmeldung und Einstellungen liegen in %USERPROFILE%\.claude und %USERPROFILE%\.claude.json. Löschst du")
    $z.Add("  sie, sind auch die Einstellungen anderer Claude-Programme weg. Andere Installationswege (npm, winget): siehe Anleitung.")
    $z.Add("")
    $z.Add("uv und das darüber geladene Python – " + (Herkunft "uv"))
    $z.Add("  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen.")
    $z.Add("  Entfernen laut offizieller Anleitung (https://docs.astral.sh/uv/getting-started/installation/), in PowerShell:")
    $z.Add('    uv cache clean')
    $z.Add('    rm -r "$(uv python dir)"')
    $z.Add('    rm -r "$(uv tool dir)"')
    $z.Add('    rm $HOME\.local\bin\uv.exe')
    $z.Add('    rm $HOME\.local\bin\uvx.exe')
    $z.Add('    rm $HOME\.local\bin\uvw.exe')
    $z.Add("")
    $z.Add("Ollama und die geladenen Modelle – " + (Herkunft "ollama"))
    $z.Add("  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen. Modelle belegen oft mehrere GB.")
    $z.Add("  Entfernen: Einstellungen > Apps > Installierte Apps > Ollama > Deinstallieren.")
    $z.Add("  Modelle löschen: den Ordner %HOMEPATH%\.ollama. Anleitung: https://docs.ollama.com/windows")
    $z.Add("")
    $z.Add("Git – " + (Herkunft "git"))
    $z.Add("  genUt hat es nicht entfernt. Andere Programme können es ebenfalls nutzen.")
    $z.Add("  Entfernen: Einstellungen > Apps > Installierte Apps > Git > Deinstallieren, oder in PowerShell:")
    $z.Add("    winget uninstall --id Git.Git -e")
    return ,$z
}

function BerichtText {
    $z = New-Object System.Collections.Generic.List[string]
    $z.Add("== Entfernt ==")
    if ($script:Entfernt.Count) { foreach ($e in $script:Entfernt) { $z.Add($e) } } else { $z.Add("- nichts") }
    $z.Add("")
    $z.Add("== Nicht entfernt ==")
    if ($script:Uebrig.Count) { foreach ($e in $script:Uebrig) { $z.Add($e) } } else { $z.Add("- nichts, was zu genUt gehört") }
    if ($script:ManifestHinweis) { $z.Add("- " + $script:ManifestHinweis) }
    $z.Add("")
    $z.Add("== Deine Projekte ==")
    $z.Add("Projektordner: " + $script:Proj)
    switch ($script:ProjErgebnis) {
        "behalten" { $z.Add("Behalten: Die Projekte liegen unverändert dort.") }
        "geloescht" { $z.Add("Gelöscht.") }
        "teilweise" { $z.Add("Teilweise gelöscht (siehe 'Nicht entfernt').") }
        default { $z.Add("Keine Projekte.") }
    }
    if ($script:ZipPfad) { $z.Add("Zip: " + $script:ZipPfad) } else { $z.Add("Kein Zip angelegt.") }
    if ($script:ProjErgebnis -eq "behalten" -or $script:ZipPfad) {
        if ($script:BehaltenInnen -and $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92) -eq "projekte") {
            $z.Add("Installierst du genUt wieder in denselben Ordner, sind deine Projekte gleich wieder da.")
        }
        $z.Add("So nutzt du sie woanders: Installiere genUt neu und kopiere die Projekte (aus dem Zip den Inhalt von")
        $z.Add("'genut-Projekte') in den Ordner 'projekte' der neuen Installation.")
    }
    $z.Add("")
    $z.Add("== Programme, die genUt genutzt hat ==")
    foreach ($e in (Anleitung)) { $z.Add($e) }
    $z.Add("")
    $z.Add("== Schlüssel und Browserdaten ==")
    $z.Add("Widerrufe deine API-Schlüssel beim Anbieter, wenn du sie nicht mehr brauchst.")
    $z.Add("  Gemini: https://aistudio.google.com/apikey")
    $z.Add("  Weitere KIs (API-Profile): auf der Seite des jeweiligen Anbieters.")
    if (Existiert (Join-Path $script:Wurzel ".env")) { $z.Add("Die Schlüsseldatei .env liegt noch im genUt-Ordner.") }
    else { $z.Add("Die Schlüsseldatei .env ist gelöscht.") }
    $z.Add("Dein Übungsfortschritt liegt bei den Projekten. Lernseiten, die du als Datei geöffnet hast, merken ihn sich nur")
    $z.Add("im Browser, bis du dort die Websitedaten löschst.")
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
            try { TextSchreiben $ziel ([string[]]$text); Info "Bericht gespeichert: $ziel"; return }
            catch { Warn "Bericht ließ sich nicht speichern: $ziel" }
        }
    }
}

# ---------------------------------------------------------------- Ablauf
function Uebersicht {
    Titel "Übersicht"
    Info "genUt-Ordner: $($script:Wurzel)"
    Info "Das wird entfernt: der genUt-Ordner mit Programm, Python-Umgebung (.venv), Node-Paketen, Einstellungen,"
    Info "  Schlüsseldatei (.env) und Startbefehlen, dazu die Einträge genUt im Startmenü und auf dem Desktop."
    Info "Das bleibt: Claude, Ollama, uv/Python und Git. Der Bericht am Ende sagt, wie du sie selbst entfernst."
    if ($script:Anzahl -gt 0) { Info "Projekte: $($script:Anzahl) in $($script:Proj) (bleiben, wenn du nichts anderes sagst)" }
    else { Info "Projekte: keine" }
    if ($script:ManifestHinweis) { Warn $script:ManifestHinweis }
}

function Fragen {   # Rückfragen 2–4; $false = abgebrochen
    if ($script:Anzahl -gt 0 -and -not (ZipEntschieden)) {
        if (Frage "Projekte vorher als Zip sichern?" "j") {
            $vorschlag = Schreibtisch
            while ($true) {
                $a = Read-Host "Wohin? [$vorschlag]"
                if (-not $a) { $a = $vorschlag }
                if (ZipZielPruefen $a) { $script:ZipZiel = $a; break }
                Warn $script:ZipFehler
            }
        } else { $script:KeinZip = $true }
    }
    if ($script:Anzahl -gt 0 -and -not $script:ProjekteWahl) {
        $script:ProjekteWahl = "behalten"
        if (Frage "Projekte löschen?" "n") {
            $a = Read-Host "Wirklich alle $($script:Anzahl) Projekte löschen? Tippe: löschen (oder loeschen)"
            if ("$a".Trim() -eq "löschen" -or "$a".Trim() -eq "loeschen") { $script:ProjekteWahl = "loeschen" }
            else { Info "Die Projekte bleiben." }
        }
    }
    if (-not $script:Ja) {
        if (-not (Frage "genUt jetzt deinstallieren?" "n")) { Info "Abgebrochen, nichts wurde geändert."; return $false }
    }
    return $true
}

function GenutStoppen {   # 0 = weiter, sonst Exit-Code
    if ($script:WarteAuf) {
        Info "Warte, bis genUt sich beendet hat ..."
        if (-not (Warten $script:WarteAuf 30000)) {
            $id = LaufenderServer
            if ($id -eq $script:WarteAuf) {
                if (-not (ProzessBeenden $id)) { Fehler "genUt (PID $id) ließ sich nicht beenden. Es wurde nichts gelöscht."; return 1 }
            } else { Fehler "Prozess $($script:WarteAuf) läuft noch. Es wurde nichts gelöscht."; return 2 }
        }
    }
    $id = LaufenderServer
    if (-not $id) { return 0 }
    if ($script:Interaktiv) {
        if (-not (Frage "genUt läuft gerade (PID $id). Jetzt beenden?" "j")) { Info "Abgebrochen, nichts wurde geändert."; return 3 }
    } elseif (-not $script:WarteAuf) {
        Fehler "genUt läuft gerade (PID $id). Beende genUt zuerst. Es wurde nichts geändert."
        return 2
    }
    Info "Beende genUt (PID $id) ..."
    if (-not (ProzessBeenden $id)) { Fehler "genUt (PID $id) ließ sich nicht beenden. Es wurde nichts gelöscht."; return 1 }
    Ok "genUt ist beendet."
    return 0
}

function Sichern {   # 0 = weiter, sonst Exit-Code (bis hier ist nichts gelöscht)
    if (-not $script:ZipZiel) { return 0 }
    if ($script:Anzahl -eq 0) { Info "Keine Projekte, kein Zip nötig."; return 0 }
    $ziel = $script:ZipZiel
    while ($true) {
        if (ZipAnlegen $ziel) { return 0 }
        if (-not $script:Interaktiv) { Fehler "Zip fehlgeschlagen: $($script:ZipFehler) Es wurde nichts gelöscht."; return 1 }
        $a = Read-Host "Zip fehlgeschlagen: $($script:ZipFehler) Anderes Ziel (z), ohne Zip weiter (w) oder abbrechen (A)?"
        if ($a -eq "z") { $ziel = Read-Host "Wohin?" }
        elseif ($a -eq "w") { $script:ZipZiel = ""; return 0 }
        else { Info "Abgebrochen, nichts wurde gelöscht."; return 3 }
    }
}

function Entfernen {   # Projekte (falls gewählt) -> außen -> Wurzel -> Merkmale -> eigene Skripte
    $script:Geaendert = $true
    Titel "Entfernen"
    # Windows löscht keinen Ordner, der das aktuelle Verzeichnis eines Prozesses ist
    try { Set-Location -LiteralPath $env:USERPROFILE; [Environment]::CurrentDirectory = $env:USERPROFILE } catch { }
    if ($script:ProjInnen -and $script:ProjekteWahl -eq "behalten" -and (Test-Path -LiteralPath $script:Proj -PathType Container)) { $script:BehaltenInnen = $true }
    if ($script:ProjekteWahl -eq "loeschen" -and -not $script:ProjInnen) {
        Info "Lösche die Projekte in $($script:Proj) ..."
        ProjekteLoeschen
    } elseif ($script:ProjekteWahl -eq "loeschen" -and $script:Anzahl -gt 0) {
        $script:ProjErgebnis = "geloescht"
    } elseif ($script:Anzahl -gt 0 -or $script:BehaltenInnen) {
        $script:ProjErgebnis = "behalten"
    }
    AussenEntfernen
    Info "Lösche den genUt-Ordner $($script:Wurzel) ..."
    Leeren $script:Wurzel
    LiesmichSchreiben
    foreach ($n in @("genut", "pyproject.toml", "setup.sh", "setup.ps1", "deinstallieren.sh", "deinstallieren.bat")) {
        $null = Weg (Join-Path $script:Wurzel $n)
    }
    $eigene = Join-Path $script:Wurzel "deinstallieren.ps1"
    if ($script:BehaltenInnen) {
        $null = Weg $eigene
        $rel = $script:Proj.Substring($script:Wurzel.Length).TrimStart([char]92)
        Notiz-Entfernt "alles im genUt-Ordner $($script:Wurzel) außer '$rel' und LIESMICH.txt"
    } else {
        $null = Weg (Join-Path $script:Wurzel "LIESMICH.txt")
        $null = Weg $eigene
        try { [IO.Directory]::Delete($script:Wurzel, $false) } catch { }
        if (Existiert $script:Wurzel) { Notiz-Uebrig $script:Wurzel "Ordner ist nicht leer oder in Benutzung" }
        else { Notiz-Entfernt "$($script:Wurzel) (genUt-Ordner mit Programm, Python-Umgebung, Node-Paketen, Einstellungen, Schlüsseldatei und Startbefehlen)" }
    }
}

# ---------------------------------------------------------------- Start
Write-Host "genUt – Deinstallation" -ForegroundColor White
try {
    if ($WurzelAngabe) { $Wurzel = Voll $WurzelAngabe } else { $Wurzel = Voll $PSScriptRoot }
} catch { Fehler "Ungültiger Ordner: $WurzelAngabe"; Beenden 2 }

# ---- Prüfungen, vor jeder Änderung (data-model „Zustände der Prüfung“)
$profilVoll = ""
if ($env:USERPROFILE) { $profilVoll = Voll $env:USERPROFILE }
if ($Wurzel -eq [IO.Path]::GetPathRoot($Wurzel) -or ($profilVoll -and (Unter $profilVoll $Wurzel))) {
    Fehler "$Wurzel ist keine genUt-Installation. Es wurde nichts geändert."; Beenden 2
}
if (-not (IstGenut)) {
    if (IstRest) { Ok "genUt ist hier schon entfernt (siehe LIESMICH.txt). Es wurde nichts geändert."; Beenden 0 }
    Fehler "$Wurzel ist keine genUt-Installation (es fehlen pyproject.toml, genut\ oder setup.ps1)."
    Fehler "Das Skript muss im genUt-Ordner liegen (oder -Wurzel nennen). Es wurde nichts geändert."
    Beenden 2
}
if (IstGit) {
    Fehler "$Wurzel ist ein Git-Arbeitsordner. Die Deinstallation löscht hier nichts."
    Fehler "Lösche den Ordner selbst, wenn du ihn nicht mehr brauchst."
    Beenden 2
}
if (IstSchule) {
    Info "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt."
    Info "Dieses Skript entfernt sie nicht. Anleitung: docs/schule/"
    Beenden 0
}
if (-not (Projektordner)) {
    Fehler "Der Projektordner $Proj ist ungültig (Benutzerordner, Laufwerk oder enthält genUt). Es wurde nichts geändert."
    Beenden 2
}
ManifestLesen

if (-not $Interaktiv) {
    if (-not $Ja) { Fehler "Ohne Konsole braucht das Skript -Ja (Hilfe: -Hilfe). Es wurde nichts geändert."; Beenden 2 }
    if ($Anzahl -gt 0 -and (-not (ZipEntschieden) -or -not $ProjekteWahl)) {
        Fehler "Es gibt $Anzahl Projekte: Ohne Konsole braucht das Skript -Zip <ordner>, -ZipVorhanden <datei>"
        Fehler "oder -KeinZip und -Projekte behalten|loeschen. Es wurde nichts geändert."
        Beenden 2
    }
    if ($ZipZiel -and $Anzahl -gt 0 -and -not (ZipZielPruefen $ZipZiel)) {
        Fehler "Zip-Ziel ungültig: $ZipFehler Es wurde nichts geändert."; Beenden 2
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
    Notiz-Uebrig $Wurzel "Abbruch: $_"
}
BerichtAusgeben
if ($Uebrig.Count -gt 0) { Warn "Fertig, aber nicht alles ließ sich entfernen (siehe 'Nicht entfernt')."; Beenden 1 }
Ok "genUt ist entfernt."
Beenden 0
