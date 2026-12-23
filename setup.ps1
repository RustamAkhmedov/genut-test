# genUt – Einrichtung für Windows
#
#   setup.bat                                 (Doppelklick) alles einrichten, fragt nach Claude, Gemini und Lokal
#   setup.bat -Nur lokal                      Schalter reicht setup.bat weiter (auch --nur lokal wie bei setup.sh)
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Nur gemini
#
# Installiert nichts systemweit. Python und Node.js landen bei Bedarf im Benutzer- bzw. Projektordner (keine
# Admin-Rechte nötig). Danach fragt das Setup der Reihe nach Claude, Gemini und ein lokales Modell ab (jeweils
# überspringbar) und zum Schluss die Standard-KI für neue Projekte. Was sich in Python prüfen lässt (Zustand,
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

# ---------------------------------------------------------------- Ausgabe
function Titel([string]$t) { Write-Host ""; Write-Host "== $t ==" -ForegroundColor White }
function Schritt([string]$kennung, [string]$t) { if ($Gui) { Proto "SCHRITT" @($kennung, $t) } else { Titel $t } }
function Info([string]$t)  { if ($Gui) { Proto "INFO" @($t) } else { Write-Host "> $t" -ForegroundColor Cyan } }
function Ok([string]$t)    { if ($Gui) { Proto "OK" @($t) } else { Write-Host "OK $t" -ForegroundColor Green } }
function Warn([string]$t)  { if ($Gui) { Proto "WARN" @($t) } else { Write-Host "!  $t" -ForegroundColor Yellow } }
function Zeile([string]$t) { if ($Gui) { Proto "INFO" @($t) } else { Write-Host $t } }   # Text ohne Zeichen davor
function Notiz([string]$t) { if ($Gui) { Proto "LOG" @($t) } else { Info $t } }   # im Installer nur unter "Technische Details"
function Fortschritt([string]$wert, [string]$t) { if ($Gui) { Proto "FORTSCHRITT" @($wert, $t) } }   # "-" = Dauer unbekannt
function Beenden([int]$code) {
    if ($Gui) {
        AnmeldungAufraeumen
        $t = $script:EndeText
        if (-not $t) { if ($code -eq 0) { $t = "genUt ist eingerichtet" } else { $t = "Unerwarteter Fehler beim Einrichten (Code $code)" } }
        Proto "ENDE" @("$code", $t)
        exit $code
    }
    if ($Interaktiv) { Read-Host "Enter zum Schließen" | Out-Null }
    if ($AlteKonsole) { try { [Console]::OutputEncoding = $AlteKonsole } catch { } }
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
# Deshalb liest das Skript nur beim Warten im Hintergrund, startet dabei nur Programme mit eigenem stdin, und der
# Installer schließt jedes WARTEN mit genau einer Zeile ab.
$ProtoAus = $null; $ProtoEin = $null; $ProtoZeile = $null
$AnmeldeProzess = $null   # laufende Anmeldung (claude auth login)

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
        $f = $f -replace ' oder \.\\setup\.ps1 -.*$', '' -replace 'Später: \.\\setup\.ps1 -Nur.*$', 'Später: in genUt einrichten.'
        $aus += "`t" + $f
    }
    $script:ProtoAus.Write($aus + "`n")
}

function ProtoAnfordern { if ($null -eq $script:ProtoZeile) { $script:ProtoZeile = $script:ProtoEin.ReadLineAsync() } }
function AntwortLesen {   # nächste Zeile des Installers; hat er stdin geschlossen, endet das Setup mit 130
    ProtoAnfordern
    $a = $script:ProtoZeile.GetAwaiter().GetResult()
    $script:ProtoZeile = $null
    if ($null -eq $a) { $script:EndeText = "Abgebrochen"; Beenden 130 }
    return [string]$a
}

function LogZeile([string]$z, [string]$prozentText) {   # Ausgabe eines Programms ohne Farben, höchstens 300 Zeichen
    $z = ($z -replace '\x1b\[[0-9;?]*[A-Za-z]', '') -replace '[\x00-\x08\x0b-\x1f]', ''
    if (-not $z.Trim()) { return }
    if ($prozentText -and $z -match '(?:^|[^0-9])([0-9]{1,3})%' -and [int]$Matches[1] -le 100) { Fortschritt $Matches[1] $prozentText; return }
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

function AusfuehrenGui([string]$exe, [string]$argumente, [string]$prozentText) {   # -> Exit-Code; Ausgabe als LOG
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
                LogZeile $z $prozentText
                $offen[$n] = $leser[$n].ReadLineAsync()
            }
        }
        $p.WaitForExit()
        return [int]$p.ExitCode
    } catch {
        Warn "$exe ließ sich nicht starten: $_"
        return -1
    }
}

function AnmeldungAufraeumen {
    if ($script:AnmeldeProzess) {
        try { if (-not $script:AnmeldeProzess.HasExited) { $script:AnmeldeProzess.Kill() } } catch { }
        $script:AnmeldeProzess = $null
    }
}

# ---------------------------------------------------------------- Manifest (011)
# ManifestEintrag @(art, eigentum, feld ...): haelt in .werkzeuge\installation.tsv fest, was das Setup angelegt oder
# installiert hat; deinstallieren.ps1 liest es (Format: specs/011-deinstallation/data-model.md, Manifest). Gleiche
# Regeln wie manifest_eintrag in setup.sh: gleiche Zeile nie doppelt, format/version/geaendert werden ersetzt, andere
# Zeilen bleiben, atomar ueber .neu + Move-Item, UTF-8 ohne BOM und nur LF. Ein Fehler ist nur eine Warnung.
$ManifestKopf = '# genut-Installation – angelegt vom Setup, gelesen von deinstallieren.*. Format 1. Nicht von Hand ändern.'
function ManifestEintrag([string[]]$teile) {
    try {
        if ($teile.Count -lt 3) { Warn "Manifest: Eintrag unvollstaendig, uebersprungen."; return }
        foreach ($t in $teile) {
            if ([string]::IsNullOrEmpty($t) -or $t.Contains("`t") -or $t.Contains("`n") -or $t.Contains("`r")) {
                Warn "Manifest: Eintrag mit leerem Feld, Tab oder Zeilenumbruch uebersprungen ($($teile[0]) $($teile[1]))."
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
            if ($fmt -and $fmt -ne "1") { Warn "Manifest: unbekanntes Format ($fmt), nichts geschrieben."; return }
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
        Warn "Manifest: .werkzeuge\installation.tsv ließ sich nicht schreiben: $_"
    }
}

function Hilfe {
    Write-Output @'
genUt – Einrichtung für Windows

  setup.bat                                  alles einrichten, fragt nach Claude, Gemini und Lokal
  .\setup.ps1 -Nur claude|gemini|lokal       nur diesen Teil nachholen
  .\setup.ps1 -Nur verknuepfung              nur die Einträge genUt im Startmenü und auf dem Desktop anlegen
  .\setup.ps1 -OhneVerknuepfung              keine Einträge im Startmenü und auf dem Desktop
  .\setup.ps1 -Standard claude|gemini|lokal  Standard-KI für neue Projekte vorgeben
  .\setup.ps1 -LokalModell gemma3:4b         lokales Modell ohne Rückfrage laden
  .\setup.ps1 -Ja                            Rückfragen zu Python und Node.js mit "ja" beantworten
                                             (installiert Claude oder Ollama nur zusammen mit
                                             -Nur claude, -Nur lokal oder -LokalModell)
  .\setup.ps1 -Version claude                alt, nur Vorschlag für die Standard-KI
  .\setup.ps1 -Gui                           für den grafischen Installer: Zeilenprotokoll statt Text, Antworten über
                                             stdin (specs/015-website-installer/contracts/setup-protokoll.md)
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
    if (@("nur", "standard", "lokalmodell", "version") -contains $schalter) {
        if ($null -eq $wert) {
            if ($i + 1 -ge $Rest.Count -or ([string]$Rest[$i + 1]) -eq "") { Abbruch "$name braucht einen Wert (Hilfe: .\setup.ps1 -Hilfe)" }
            $i++
            $wert = [string]$Rest[$i]
        }
        if ($schalter -eq "nur") { $Nur = $wert.ToLowerInvariant() }
        elseif ($schalter -eq "standard") { $Standard = $wert.ToLowerInvariant() }
        elseif ($schalter -eq "lokalmodell") { $LokalModell = $wert }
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
        Abbruch "Unbekannte Option: $roh (Hilfe: .\setup.ps1 -Hilfe)"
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
        "ollama" { return "Lokal" }
    }
    return $n
}

if (@("", "claude", "gemini", "lokal", "verknuepfung") -notcontains $Nur) { Abbruch "-Nur kennt claude, gemini, lokal und verknuepfung (nicht '$Nur')" }
if ($Standard) {
    if (-not (KiName $Standard)) { Abbruch "-Standard kennt claude, gemini und lokal (nicht '$Standard')" }
    $Standard = KiName $Standard
}
if ($LokalModell -match '[^A-Za-z0-9._:/-]') { Abbruch "Ungültiger Modellname '$LokalModell'" }
if ($AltVersion) {
    if (-not (KiName $AltVersion)) {
        Warn "-Version gibt es nicht mehr, es gibt nur noch ein genUt mit allen KIs. '$AltVersion' wird ignoriert."
    } elseif ($Standard) {
        Warn "-Version ist veraltet und wird neben -Standard ignoriert."
    } else {
        $AltVorschlag = KiName $AltVersion
        Warn "-Version ist veraltet: '$AltVersion' gilt nur noch als Vorschlag für die Standard-KI (alle KIs werden abgefragt)."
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
    if ($vorgabe -eq "j") { $a = Read-Host "$text [J/n]" } else { $a = Read-Host "$text [j/N]" }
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
    if ($Ja -and (Explizit $teil)) { Info "$text - ja (-Ja)"; return $true }
    return $false
}

function Laden([string]$url, [string]$ziel) { Invoke-WebRequest -Uri $url -OutFile $ziel -UseBasicParsing -ErrorAction Stop }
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
function Ausfuehren([string]$exe, [string[]]$argumente, [string]$prozentText = "") {
    $teile = @($argumente | Where-Object { $null -ne $_ } | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } })
    if ($Gui) { return (AusfuehrenGui $exe ($teile -join " ") $prozentText) }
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
        Warn "$exe ließ sich nicht starten: $_"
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
        Warn "Der Installer ließ sich nicht laden ($url): $_"
        return $false
    }
    $code = Ausfuehren $PsExe @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $skript)
    Remove-Item -LiteralPath $skript -Force -ErrorAction SilentlyContinue
    PfadNeuLaden
    return ($code -eq 0)
}

if ($Gui) { Proto "SCHRITT" @("umgebung", "Umgebung prüfen") } else { Write-Host "genUt – Einrichtung (Windows)" -ForegroundColor White }

# ---------------------------------------------------------------- Version (versionen/AKTIV)
$Aktiv = ""
$aktivDatei = Join-Path $Wurzel "versionen\AKTIV"
if (Test-Path -LiteralPath $aktivDatei) {
    # UTF-8-sicher einlesen (BOM wird erkannt und entfernt), erste nicht leere Zeile
    $Aktiv = [string]([IO.File]::ReadAllLines($aktivDatei, $Utf8) | ForEach-Object { $_.Trim([char]0xFEFF).Trim() } | Where-Object { $_ } | Select-Object -First 1)
}
if ($Aktiv -eq "schule") {
    Info "Die Schul-Version läuft als Docker-Image auf einem Server, den ein Admin betreibt."
    Info "Dieses Setup richtet sie nicht ein. Anleitung: docs\schule\"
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
    } catch { Warn "Manifest: .werkzeuge\installation.tsv ließ sich nicht schreiben: $_" }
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
    } catch { Warn "pfad.txt ließ sich nicht schreiben: $_" }
}

function EintragAnlegen([string]$art, [string]$pfad, [string]$name, [string]$symbol) {   # -> $true, wenn er danach da ist
    if (Test-Path -LiteralPath $pfad) {
        $eigen = ImManifest $art $pfad
        if (-not $eigen) {   # Manifest verloren: zeigt er auf diesen Ordner, stammt er von hier
            $eigen = (LnkZiel $pfad).StartsWith($Wurzel.TrimEnd([char]92) + "\", [StringComparison]::OrdinalIgnoreCase)
        }
        if (-not $eigen -and -not ($Interaktiv -and (Frage "Es gibt schon einen Eintrag '$name' ($pfad), der nicht von dieser Installation stammt. Ersetzen?" "n" "verknuepfungen_ersetzen"))) {
            Warn "Eintrag nicht angelegt: $pfad gibt es schon und stammt nicht von dieser Installation."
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
        $lnk.Description = "Aus Mitschriften werden Lernseiten"
        $lnk.Save()
    } catch {
        Warn "Eintrag nicht angelegt: ${pfad}: $_"
        return $false
    }
    $ziel = LnkZiel $pfad
    if (-not $ziel -or -not (Test-Path -LiteralPath $ziel)) {   # WScript.Shell kann nur Zeichen der Windows-Codepage
        Remove-Item -LiteralPath $pfad -Force -ErrorAction SilentlyContinue
        Warn "Eintrag nicht angelegt: Der Ordnername enthält Zeichen, die Windows in Verknüpfungen nicht kann ($Wurzel)."
        return $false
    }
    return $true
}

function Verknuepfungen {
    if ($OhneVerknuepfung -or ($Nur -and $Nur -ne "verknuepfung")) { return }
    Schritt "verknuepfungen" "Verknüpfungen"
    if (IstGit) {
        Info "Keine Einträge im System: Dieser Ordner ist ein Git-Arbeitsordner (Entwicklung). Starten mit start.bat."
        return
    }
    $n = JsonLesen (& $VenvPy -c "import json; from genut.config import WURZEL; from genut.funktionen.fenster import browser, version; n = version.namen(version.aktive_version(WURZEL)); b = browser.finden(); print(json.dumps({'name': n['anzeigename'], 'symbol': n['symbol'], 'browser': b.art if b else ''}))" 2>$null)
    if (-not $n -or -not $n.name) {
        Warn "Keine Einträge im System: Das App-Fenster fehlt in dieser Version. Starten mit start.bat."
        return
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Wurzel ".venv\Scripts\pythonw.exe"))) {
        Warn "Keine Einträge im System: pythonw.exe fehlt in der Python-Umgebung. Starten mit start.bat."
        return
    }
    PfadDateiSchreiben
    if (-not $n.browser) {
        Warn "genUt braucht Chrome oder Edge: für ein eigenes Fenster und die Spracherkennung in der Prüfung. Ohne sie öffnet sich genUt als Tab im normalen Browser."
        $vorgabe = "j"; if ($Gui) { $vorgabe = "n" }
        if ($Interaktiv -and (Frage "Download-Seite jetzt öffnen?" $vorgabe "browser_laden")) { BrowserOeffnen "https://www.google.com/chrome/" }
    }
    $name = [string]$n.name
    $programme = [Environment]::GetFolderPath("Programs")
    if ($programme) {
        $pfad = Join-Path $programme "$name.lnk"
        if (EintragAnlegen "startmenue" $pfad $name $n.symbol) {
            ManifestEintrag @("startmenue", "genut", $pfad)
            $script:EintragOrte += "im Startmenü"
        }
    }
    $desktop = [Environment]::GetFolderPath("Desktop")
    if ($desktop) {
        $pfad = Join-Path $desktop "$name.lnk"
        if (EintragAnlegen "verknuepfung" $pfad $name $n.symbol) {
            ManifestEintrag @("verknuepfung", "genut", $pfad)
            $script:EintragOrte += "auf dem Desktop"
            # Verknüpfung früherer Setups auf start.bat: durch die neue ersetzt
            $alt = Join-Path $desktop "gen_Ut.lnk"
            if ((Test-Path -LiteralPath $alt) -and ((ImManifest "verknuepfung" $alt) -or (LnkZiel $alt) -eq (Join-Path $Wurzel "start.bat"))) {
                Remove-Item -LiteralPath $alt -Force -ErrorAction SilentlyContinue
                if (-not (Test-Path -LiteralPath $alt)) {
                    ManifestEntfernen "verknuepfung" $alt
                    Info "Die alte Verknüpfung gen_Ut auf dem Desktop ist durch $name ersetzt."
                }
            }
        }
    }
    if ($script:EintragOrte.Count -gt 0) {
        $script:EintragName = $name
        Ok "Eingerichtet: $name $($script:EintragOrte -join ' und ')"
    }
}

function Abschluss {   # wie man startet und entfernt, zeigt im Protokoll-Modus der Installer selbst
    if ($Gui) {
    } elseif ($EintragName) {
        Write-Host "Starten: $EintragName $($EintragOrte -join ' oder ') - öffnet ein eigenes Fenster, Fenster zu = genUt beendet."
        Write-Host "         start.bat für die Fehlersuche (mit sichtbarer Ausgabe)"
    } else {
        Write-Host "Starten: start.bat doppelklicken – dann öffnet sich genUt im Browser."
    }
    if (-not $Gui) { Write-Host "Entfernen: deinstallieren.bat doppelklicken" }
    if ($EintragName -and $Interaktiv -and (Frage "genUt jetzt starten?" "j" "jetzt_starten")) {
        try {
            Start-Process -FilePath (Join-Path $Wurzel ".venv\Scripts\pythonw.exe") -ArgumentList "-X utf8 -m genut fenster" -WorkingDirectory $Wurzel -ErrorAction Stop | Out-Null
        } catch { Warn "genUt ließ sich nicht starten: $_" }
    }
    Beenden 0
}

# -Nur verknuepfung: nichts installieren, nur die Einträge
if ($Nur -eq "verknuepfung") {
    $da = $false
    if (Test-Path -LiteralPath $VenvPy) { & $VenvPy -c "import genut" 2>$null | Out-Null; $da = ($LASTEXITCODE -eq 0) }
    if (-not $da) { Abbruch "genUt ist noch nicht eingerichtet. Zuerst: setup.bat" }
    if (Test-Path -LiteralPath $NodeExe) { $NodeDir = Split-Path $NodeExe }
    else { $sys = Befehl "node"; if ($sys) { $NodeDir = Split-Path $sys } }
    Verknuepfungen
    if ($Gui) { Schritt "fertig" "Fertig" } else { Write-Host "" }
    Abschluss
}

# ---------------------------------------------------------------- Python
Schritt "python" "Python"
New-Item -ItemType Directory -Force -Path ".werkzeuge" | Out-Null
$PyOk = "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
function VenvOk {
    if (-not (Test-Path -LiteralPath $VenvPy)) { return $false }
    & $VenvPy -c $PyOk 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function UvFinden {
    $u = Befehl "uv"; if ($u) { return $u }
    foreach ($k in @("$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.cargo\bin\uv.exe")) { if (Test-Path -LiteralPath $k) { return $k } }
    return $null
}

if (VenvOk) {
    Ok "Python-Umgebung .venv ist schon da ($(& $VenvPy --version))"
} else {
    if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
    # 1. Python-Launcher "py", 2. python.exe (nicht der Microsoft-Store-Platzhalter)
    $Py = $null
    foreach ($kandidat in @(@("py", "-3"), @("python"))) {
        $exe = Befehl $kandidat[0]
        if (-not $exe -or $exe -like "*WindowsApps*") { continue }
        $argumente = @(); if ($kandidat.Count -gt 1) { $argumente = $kandidat[1..($kandidat.Count - 1)] }
        & $exe @argumente -c $PyOk 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $Py = @($exe) + $argumente; break }
    }
    $angelegt = $false
    if ($Py) {
        $exe = $Py[0]; $argumente = @(); if ($Py.Count -gt 1) { $argumente = $Py[1..($Py.Count - 1)] }
        & $exe @argumente -m venv .venv 2>$null | Out-Null
        $angelegt = VenvOk
    }
    if ($angelegt) {
        Ok "Python-Umgebung mit $(& $VenvPy --version) angelegt"
    } else {
        if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv" }
        Warn "Kein passendes Python 3.11 oder neuer gefunden."
        $Uv = UvFinden
        if (-not $Uv) {
            if (-not (Frage "Python über 'uv' in deinen Benutzerordner installieren (ohne Admin-Rechte, ca. 50 MB)?" "j" "py_holen")) {
                Abbruch "Ohne Python geht es nicht. Installiere Python 3.11+ von https://www.python.org (Haken bei 'Add Python to PATH') und starte das Setup neu."
            }
            if (-not (InstallerAusfuehren "https://astral.sh/uv/install.ps1" "uv")) { Warn "Der uv-Installer meldet einen Fehler." }
            $Uv = UvFinden
            if (-not $Uv) { Abbruch "uv konnte nicht installiert werden." }
            ManifestEintrag @("fremd", "nie", "uv", $Uv)
        }
        Info "Lade Python 3.12 und lege .venv an …"
        Fortschritt "-" "Python wird geladen"
        & $Uv venv --python 3.12 .venv 2>&1 | Out-Null
        & $Uv pip install --python $VenvPy pip 2>&1 | Out-Null
        if (-not (VenvOk)) { Abbruch "Die Python-Umgebung funktioniert nicht." }
        Ok "Python-Umgebung mit $(& $VenvPy --version) angelegt"
    }
}

# Bei einem Update sind meist noch alle Pakete da (genut\pakete_stand.py): dann kein pip install und kein npm ci
function PaketePassen([string]$art) { & $VenvPy -m genut.pakete_stand pruefen $art 2>$null | Out-Null; return ($LASTEXITCODE -eq 0) }
function PaketeMerken([string]$art) { & $VenvPy -m genut.pakete_stand merken $art 2>$null | Out-Null }
$genutDa = $false
if ($Nur) { & $VenvPy -c "import genut" 2>$null | Out-Null; $genutDa = ($LASTEXITCODE -eq 0) }
if (-not $genutDa) { $genutDa = PaketePassen "python" }
if ($genutDa) {
    Ok "Python-Pakete sind schon installiert"
} else {
    if ($Gui) { Schritt "pakete" "Pakete installieren" }
    Info "Installiere die Python-Pakete (beim ersten Mal ein paar Minuten) …"
    Fortschritt "-" "Python-Pakete werden installiert (beim ersten Mal ein paar Minuten)"
    & $VenvPy -m pip install --disable-pip-version-check -e . *> ".werkzeuge\pip.log"
    if ($LASTEXITCODE -ne 0) {
        if ($Gui) { Get-Content ".werkzeuge\pip.log" -Tail 25 | ForEach-Object { LogZeile "$_" "" } } else { Get-Content ".werkzeuge\pip.log" -Tail 25 }
        Abbruch "pip install ist fehlgeschlagen (ganzes Protokoll: .werkzeuge\pip.log)."
    }
    PaketeMerken "python"
    Ok "Python-Pakete installiert"
}

# ---------------------------------------------------------------- Node.js
Schritt "node" "Node.js"
$NodeDir = $null
function NodeLaeuft([string]$exe) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { return $false }
    & $exe --version 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
if (NodeLaeuft $NodeExe) {
    $NodeDir = Split-Path $NodeExe
} else {
    $sys = Befehl "node"
    $sysOk = $false
    if ($sys -and (Befehl "npm")) {
        & $sys -e "process.exit(+process.versions.node.split('.')[0] >= 20 ? 0 : 1)" 2>$null | Out-Null
        $sysOk = ($LASTEXITCODE -eq 0)
    }
    if ($sysOk) {
        $NodeDir = Split-Path $sys
    } else {
        if ($sys) { Warn "Node.js $(& $sys --version) ist zu alt (mindestens 20)." } else { Warn "Node.js fehlt." }
        if (-not (Frage "Node.js (LTS) in den genUt-Ordner herunterladen (ohne Admin-Rechte, ca. 30 MB)?" "j" "node_holen")) {
            Abbruch "Ohne Node.js geht es nicht. Installiere es von https://nodejs.org und starte das Setup neu."
        }
        $arch = "x64"; if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { $arch = "arm64" }
        try { $index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json" -ErrorAction Stop } catch { Abbruch "Keine Verbindung zu nodejs.org: $_" }
        # neueste LTS je Hauptversion (ab 20), neueste zuerst
        $versionen = @(); $gesehen = @{}
        foreach ($r in $index) {
            $major = [int]($r.version.TrimStart("v").Split(".")[0])
            if ($r.lts -and $major -ge 20 -and -not $gesehen.ContainsKey($major)) { $gesehen[$major] = $true; $versionen += $r.version }
        }
        foreach ($nv in $versionen) {
            Info "Lade Node.js $nv …"
            Fortschritt "-" "Node.js wird geladen"
            $zip = ".werkzeuge\node.zip"
            try { Laden "https://nodejs.org/dist/$nv/node-$nv-win-$arch.zip" $zip } catch { Warn "Download fehlgeschlagen."; continue }
            if (Test-Path ".werkzeuge\node") { Remove-Item -Recurse -Force ".werkzeuge\node" }
            Expand-Archive -Path $zip -DestinationPath ".werkzeuge" -Force
            Remove-Item $zip
            Rename-Item ".werkzeuge\node-$nv-win-$arch" "node"
            if (NodeLaeuft $NodeExe) { $NodeDir = Split-Path $NodeExe; break }
            Warn "Node.js $nv startet hier nicht – probiere eine ältere Version."
        }
        if (-not $NodeDir) { Abbruch "Keine Node.js-Version läuft hier. Bitte Node.js 20+ von https://nodejs.org installieren." }
    }
}
Ok "Node.js $(& (Join-Path $NodeDir 'node.exe') --version)"
$env:Path = "$NodeDir;$env:Path"
if (($Nur -and (Test-Path -LiteralPath "node_modules")) -or (PaketePassen "node")) {
    Ok "Node-Pakete sind schon installiert"
} else {
    Info "Installiere die Node-Pakete (MathJax, Mermaid, sql.js, PDFKit) …"
    Fortschritt "-" "Node-Pakete werden installiert"
    & (Join-Path $NodeDir "npm.cmd") ci --no-audit --no-fund --loglevel=error *> ".werkzeuge\npm.log"
    if ($LASTEXITCODE -ne 0) {
        if ($Gui) { Get-Content ".werkzeuge\npm.log" -Tail 25 | ForEach-Object { LogZeile "$_" "" } } else { Get-Content ".werkzeuge\npm.log" -Tail 25 }
        Abbruch "npm ci ist fehlgeschlagen (Protokoll: .werkzeuge\npm.log)."
    }
    PaketeMerken "node"
    Ok "Node-Pakete installiert"
}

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
    if ($Gui) { $roh = "" | & $VenvPy -m genut ki zustand --json $name 2>$null }   # eigenes stdin (läuft auch beim Warten)
    else { $roh = & $VenvPy -m genut ki zustand --json $name 2>$null }
    $d = JsonLesen $roh
    $z = [pscustomobject]@{ Zustand = "problem"; Ursache = "Prüfung fehlgeschlagen"; Aktion = ""; Befehl = "" }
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
Schritt "config" "Konfiguration"
$Vorlage = "genut"
if ($Aktiv -eq "" -or $Aktiv -eq "genut") {
} elseif (@("claude", "gemini", "lokal") -contains $Aktiv) {
    Info "versionen\AKTIV nennt die alte Version '$Aktiv' – es gibt nur noch genUt mit allen KIs."
} elseif ($Aktiv -match '^[A-Za-z0-9_-]+$' -and (Test-Path -LiteralPath "versionen\$Aktiv.toml")) {
    $Vorlage = $Aktiv
} else {
    Warn "versionen\$Aktiv.toml fehlt – nehme versionen\genut.toml."
}
$ConfigNeu = $false
if (-not (Test-Path -LiteralPath "config.toml")) {
    if (-not (Test-Path -LiteralPath "versionen\$Vorlage.toml")) { Abbruch "versionen\$Vorlage.toml fehlt (ist das der genUt-Ordner?)" }
    Copy-Item -LiteralPath "versionen\$Vorlage.toml" -Destination "config.toml"
    $ConfigNeu = $true
    Ok "config.toml angelegt (Vorlage: versionen\$Vorlage.toml)"
} elseif ($KiDa) {
    # vorhandene Datei: nur fehlende KIs in [modell] auswahl ergänzen (vorher config.toml.bak), sonst nichts ändern
    $ausgabe = & $VenvPy -m genut ki auswahl-ergaenzen 2>&1
    $code = $LASTEXITCODE
    $meldung = Zeilen $ausgabe
    if ($code -eq 0) {
        if ($meldung -like "*nzt:*") { Ok "$meldung (Sicherung: config.toml.bak)" } else { Ok "config.toml ist schon da ($meldung)" }
    } else {
        Warn "config.toml ließ sich nicht ergänzen: $meldung"
    }
} else {
    Ok "config.toml ist schon da"
}

# ---------------------------------------------------------------- Claude
function ClaudePfadEintragen($z) {   # liegt die CLI nicht im Suchpfad, kommt ihr voller Pfad in config.toml
    if ($z.Befehl -and -not (Befehl "claude")) {
        if (KiSetzen "claude_code.befehl" $z.Befehl) { Notiz "Voller Pfad in config.toml eingetragen: $($z.Befehl)" }
    }
}

# Anmeldung ohne Konsole (nur Protokoll): claude auth login öffnet den Browser selbst und wartet auf den Rückruf. Geht kein
# Browser auf, zeigt der Installer die zweite Adresse als Knopf; der Code von dort kommt als "code ..." zurück.
function ClaudeAnmeldenGui($z) {
    if (-not (Frage "Jetzt bei Claude anmelden? Es öffnet sich dein Browser." "j" "claude_anmelden")) {
        Warn "Claude ist noch nicht angemeldet. Später: in genUt oben auf Claude klicken."
        return
    }
    $exe = $z.Befehl; if (-not $exe) { $exe = Befehl "claude" }
    try { $p = ProzessStarten $exe "auth login --claudeai" } catch { Warn "Die Anmeldung ließ sich nicht starten: $_"; return }
    $script:AnmeldeProzess = $p
    $leser = @($p.StandardOutput, $p.StandardError)
    $zeilen = @($leser[0].ReadLineAsync(), $leser[1].ReadLineAsync())
    $link = $false; $abgebrochen = $false
    $uhr = [System.Diagnostics.Stopwatch]::StartNew(); $geprueft = 0
    Proto "WARTEN" @("claude_anmelden", "300", "Melde dich im Browser bei Claude an.")
    while ($uhr.Elapsed.TotalSeconds -lt 300) {
        for ($n = 0; $n -lt 2; $n++) {
            while ($zeilen[$n] -and $zeilen[$n].IsCompleted) {
                $text = $null; try { $text = $zeilen[$n].Result } catch { }
                if ($null -eq $text) { $zeilen[$n] = $null; break }
                if (-not $link -and $text -match 'https://\S+') {
                    $link = $true
                    Proto "LINK" @($Matches[0], "Kein Browser aufgegangen? Anmeldeseite öffnen")
                }
                $zeilen[$n] = $leser[$n].ReadLineAsync()
            }
        }
        ProtoAnfordern
        if ($script:ProtoZeile.Wait(500)) {
            $a = AntwortLesen
            if ($a -eq "abbruch") { $abgebrochen = $true; break }
            if ($a -like "code *") {
                $code = $a.Substring(5)
                if ($code -match '^[A-Za-z0-9._~#-]+$') { try { $p.StandardInput.WriteLine($code); $p.StandardInput.Flush() } catch { } }
                else { Warn "Dieser Code ist ungültig." }
            }
        }
        if ($p.HasExited) { break }
        if ($uhr.Elapsed.TotalSeconds - $geprueft -ge 10) {
            $geprueft = $uhr.Elapsed.TotalSeconds
            if ((KiZustand "claude_code").Zustand -eq "bereit") { break }
        }
    }
    Proto "WARTEN_ENDE" @("claude_anmelden")
    if (-not $abgebrochen) { do { $a = AntwortLesen } while ($a -like "code *") }   # genau eine Schlussantwort
    AnmeldungAufraeumen
    if ((KiZustand "claude_code").Zustand -eq "bereit") { Ok "Claude ist angemeldet und bereit" }
    else { Warn "Claude ist noch nicht angemeldet. Später: in genUt oben auf Claude klicken." }
}

function ClaudeAnmelden($z) {
    if ($Gui) { ClaudeAnmeldenGui $z; return }
    $cl = $z.Befehl; if (-not $cl) { $cl = "claude" }
    if (-not $Interaktiv) {
        Warn "Melde dich einmal an (Claude-Abo Pro oder höher): in einem Terminal '$cl' starten, anmelden, mit /exit beenden."
        return
    }
    Info "Zum Anmelden startet Claude in diesem Fenster: folge der Anmeldung (Browser), danach mit /exit beenden."
    if (Frage "Claude jetzt zum Anmelden starten?") {
        $exe = $z.Befehl; if (-not $exe) { $exe = Befehl "claude" }
        if ($exe) { Ausfuehren $exe @() | Out-Null }
        $z2 = KiZustand "claude_code"
        if ($z2.Zustand -eq "bereit") { Ok "Claude ist angemeldet und bereit"; return }
    }
    Warn "Claude ist noch nicht angemeldet. Später: in einem Terminal '$cl' starten und anmelden."
}

function GitPruefen {   # Claude Code braucht unter Windows Git for Windows (Git Bash)
    if (Befehl "git") { return }
    Warn "Claude Code braucht unter Windows 'Git for Windows'."
    $winget = Befehl "winget"
    if ($winget -and (InstallierenErlaubt "Git for Windows mit winget installieren?" "claude" "j" "git_installieren")) {
        $code = Ausfuehren $winget @("install", "--id", "Git.Git", "-e", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements")
        if ($code -ne 0) { Warn "winget meldet einen Fehler (Code $code)." }
        PfadNeuLaden
        if ($code -eq 0) { ManifestEintrag @("fremd", "nie", "git", "winget:Git.Git") }
    } else {
        Warn "Bitte Git von https://git-scm.com/download/win installieren."
    }
}

function SchrittClaude {
    Schritt "claude" "Claude"
    KiKurz "claude_code"
    $z = KiZustand "claude_code"
    if ($z.Zustand -eq "bereit") {
        if ($z.Befehl) { Ok "Claude gefunden und schon angemeldet: $($z.Befehl)" } else { Ok "Claude gefunden und schon angemeldet" }
        ClaudePfadEintragen $z
        return
    }
    if ($z.Zustand -eq "problem") {
        ClaudePfadEintragen $z
        if ($z.Aktion -eq "anmelden") {
            Warn "Claude ist installiert, aber nicht angemeldet."
            ClaudeAnmelden $z
        } else {
            $u = $z.Ursache; if (-not $u) { $u = "unbekannt" }
            Warn "Claude: Problem ($u)."
        }
        return
    }
    if ($Interaktiv) { Info "Claude (ab 18) braucht ein Claude-Abo (Pro oder höher) und liefert die beste Qualität." }
    $vorgabe = "n"; if (Explizit "claude") { $vorgabe = "j" }
    if (-not (InstallierenErlaubt "Claude einrichten (offizieller Installer von claude.ai, ohne Admin-Rechte)?" "claude" $vorgabe "claude_installieren")) {
        Info "Claude übersprungen. Später: im Tool oben auf Claude klicken oder .\setup.ps1 -Nur claude"
        return
    }
    GitPruefen
    Info "Installiere Claude Code …"
    Fortschritt "-" "Claude wird installiert"
    if (-not (InstallerAusfuehren "https://claude.ai/install.ps1" "claude")) { Warn "Die Installation meldet einen Fehler." }
    $z = KiZustand "claude_code"
    if ($z.Zustand -eq "nicht_eingerichtet") {
        Warn "Claude Code wurde nicht gefunden. Anleitung: https://claude.com/claude-code"
        return
    }
    if ($z.Befehl) { Ok "Claude Code installiert: $($z.Befehl)" } else { Ok "Claude Code installiert" }
    $claudePfad = $z.Befehl; if (-not $claudePfad) { $claudePfad = "claude" }
    ManifestEintrag @("fremd", "nie", "claude", $claudePfad)
    ClaudePfadEintragen $z
    if ($z.Zustand -eq "bereit") { Ok "Claude ist bereit" } else { ClaudeAnmelden $z }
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
    if ($Gui) {
        Proto "LINK" @("https://aistudio.google.com/apikey", "Google AI Studio öffnen")
        Proto "EINGABE" @("gemini_schluessel", "geheim", "Gemini-Schlüssel einfügen (leer = überspringen)")
        return ((AntwortLesen) -replace '\s', '')
    }
    $s = Read-Host "Schlüssel einfügen (wird nicht angezeigt, Enter = überspringen)" -AsSecureString
    if (-not $s) { return "" }
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { return ([string][Runtime.InteropServices.Marshal]::PtrToStringBSTR($b)) -replace '\s', '' } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

function GeminiEingeben {   # fragt verdeckt nach dem Schlüssel; bei "abgelehnt" einmal neu
    Zeile "Gemini ist gratis mit einem Schlüssel von Google AI Studio:"
    Zeile "  1. https://aistudio.google.com/apikey öffnen und mit einem Google-Konto anmelden"
    Zeile "  2. 'Create API key' klicken und den Schlüssel kopieren"
    if (-not $Gui -and (Frage "Seite jetzt im Browser öffnen?")) { BrowserOeffnen "https://aistudio.google.com/apikey" }
    for ($versuch = 1; $versuch -le 2; $versuch++) {
        $key = SchluesselLesen
        if (-not $key) { Info "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder .\setup.ps1 -Nur gemini"; return }
        $code = GeminiPruefen $key
        if ($code -eq 0) { GeminiUmgebungLeeren; return }
        if ($code -eq 3) {
            if (Frage "Schlüssel trotzdem ungeprüft speichern?" "n" "gemini_ungeprueft") {
                if (GeminiUngeprueftSpeichern $key) { Ok "Schlüssel ungeprüft in .env gespeichert"; GeminiUmgebungLeeren }
                else { Warn "Schlüssel ließ sich nicht speichern." }
            }
            return
        }
        if ($versuch -lt 2) { Info "Prüfe den Schlüssel auf aistudio.google.com und füge ihn noch einmal ein." }
    }
    Warn "Gemini übersprungen. Später: im Tool oben auf Gemini klicken oder .\setup.ps1 -Nur gemini"
}

function SchrittGemini {
    Schritt "gemini" "Gemini"
    KiKurz "gemini"
    if ($env:GEMINI_API_KEY) {
        Info "Prüfe den Schlüssel aus GEMINI_API_KEY …"
        $code = GeminiPruefen ($env:GEMINI_API_KEY -replace '\s', '')
        if ($code -eq 1 -and $Interaktiv) { GeminiEingeben }
        return
    }
    $z = KiZustand "gemini"
    if ($z.Zustand -eq "bereit") { Ok "Gemini ist bereit (Schlüssel in .env)"; return }
    if ($z.Aktion -ne "schluessel") {
        $u = $z.Ursache; if (-not $u) { $u = "Problem" }
        Warn "Gemini: $u. Der gespeicherte Schlüssel bleibt; später nochmal prüfen."
        return
    }
    if ($z.Zustand -eq "problem") { Warn "Gemini: $($z.Ursache)." }
    if ($Interaktiv) {
        GeminiEingeben
    } else {
        Info "Gemini übersprungen (ohne Konsole nur mit GEMINI_API_KEY=...)."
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
    Info "Starte Ollama …"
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
    if (-not (InstallierenErlaubt "Ollama fehlt. Installieren (offizieller Installer von ollama.com, ohne Admin-Rechte, über 1 GB)?" "lokal" "j" "ollama_installieren")) {
        Warn "Ollama fehlt: von https://ollama.com/download installieren, danach .\setup.ps1 -Nur lokal"
        return $false
    }
    $temp = $env:TEMP; if (-not $temp) { $temp = Join-Path $Wurzel ".werkzeuge" }
    $setup = Join-Path $temp "OllamaSetup.exe"
    Info "Lade den Ollama-Installer (das kann eine Weile dauern) …"
    Fortschritt "-" "Ollama wird geladen (über 1 GB)"
    try { Laden "https://ollama.com/download/OllamaSetup.exe" $setup } catch { Warn "Download fehlgeschlagen: $_"; return $false }
    Info "Installiere Ollama …"
    $still = "/SILENT"; if (-not $Interaktiv) { $still = "/VERYSILENT" }
    $code = Ausfuehren $setup @($still, "/NORESTART", "/SUPPRESSMSGBOXES")
    Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue
    if ($code -ne 0) { Warn "Der Ollama-Installer meldet einen Fehler (Code $code)." }
    if (-not (OllamaFinden)) { Warn "Ollama wurde nach der Installation nicht gefunden."; return $false }
    Ok "Ollama installiert"
    ManifestEintrag @("fremd", "nie", "ollama", "installer")
    return $true
}

# Vorschläge als nummerierte Liste zeigen und eine Wahl lesen -> $script:Modell, $script:ModellPlatz
$Modell = ""; $ModellPlatz = $false
function ModellWaehlen {
    $script:Modell = ""; $script:ModellPlatz = $false
    $roh = & $VenvPy -m genut ki modelle --json 2>$null
    $d = JsonLesen $roh
    if (-not $d -or -not $d.vorschlaege) { Warn "Die Modellvorschläge ließen sich nicht ermitteln."; return }
    $liste = @($d.vorschlaege)
    $vorwahl = 1
    $optionen = @()
    if (-not $Gui) { Write-Host "Modelle, die Fotos verstehen (Urteil für diesen Computer):" }
    for ($n = 0; $n -lt $liste.Count; $n++) {
        $v = $liste[$n]
        $gb = ([double]$v.download_gb).ToString("g", [Globalization.CultureInfo]::InvariantCulture).Replace(".", ",")
        $zeile = "  $($n + 1)) $($v.name) ($gb GB) – $($v.begruendung)"
        if ($v.vorgewaehlt) { $zeile += " [Vorwahl]"; $vorwahl = $n + 1 }
        if ($v.vorhanden) { $zeile += " [schon geladen]" } elseif ($v.platz_warnung) { $zeile += " [Speicherplatz knapp]" }
        if ($Gui) { $optionen += "$($n + 1)=" + $zeile.Substring($zeile.IndexOf(")") + 2) } else { Write-Host $zeile }
    }
    if ($d.keins_gut) { Warn "Kein Modell läuft auf diesem Computer gut. Empfehlung: Gemini (ab 18). Wählen kannst du trotzdem." }
    if ($Gui) {
        $optionen += "0=Keins, doch kein lokales Modell"
        Proto "WAHL" @("lokal_modell", "$vorwahl", "Welches Modell soll auf deinem Computer laufen?", ($optionen -join [string][char]31))
        $w = AntwortLesen
    } else {
        $w = Read-Host "Modell wählen [1-$($liste.Count), Enter = $vorwahl, 0 = keins]"
    }
    $w = "$w".Trim()
    if (-not $w) { $w = "$vorwahl" }
    if ($w -eq "0") { return }
    if ($w -match '^[1-9]$') {
        $k = [int]$w
        if ($k -le $liste.Count) {
            $script:Modell = [string]$liste[$k - 1].name
            $script:ModellPlatz = [bool]$liste[$k - 1].platz_warnung
        } else {
            Warn "Keine gültige Nummer – kein Modell gewählt."
        }
        return
    }
    if ($w -match '[^A-Za-z0-9._:/-]') { Warn "Ungültiger Modellname – kein Modell gewählt."; return }
    $script:Modell = $w   # eigener Modellname
}

function SchrittLokal {
    Schritt "lokal" "Lokal (Ollama)"
    $z = KiZustand "ollama"
    # installiert, aber nicht gestartet: erst starten, vielleicht ist dann alles da
    if ($z.Aktion -eq "starten" -and ($Interaktiv -or (Explizit "lokal"))) {
        if ((OllamaFinden) -and (OllamaStarten)) { $z = KiZustand "ollama" }
    }
    $jetzt = KonfigModell
    if ($z.Zustand -eq "bereit" -and (-not $LokalModell -or $LokalModell -eq $jetzt)) {
        Ok "Lokal ist bereit (Modell $jetzt)"
        return
    }
    if (-not (Explizit "lokal")) {
        if (-not $Interaktiv) { Info "Lokal übersprungen (ohne Konsole nur mit -LokalModell)."; return }
        Info "Ein lokales Modell läuft auf deinem Computer, ohne Internet – langsamer und einfacher als Claude oder Gemini."
        if (-not (Frage "Lokales Modell einrichten?" "n" "lokal_einrichten")) {
            Info "Lokal übersprungen. Später: .\setup.ps1 -Nur lokal"
            return
        }
    }
    if (-not (OllamaFinden)) {
        if (-not (OllamaInstallieren)) { return }
    }
    if (-not (OllamaStarten)) {
        Warn "Ollama startet nicht. Starte die Ollama-App (oder 'ollama serve') und dann .\setup.ps1 -Nur lokal"
        return
    }
    Ok "Ollama läuft"
    $script:Modell = $LokalModell; $script:ModellPlatz = $false
    if (-not $script:Modell) {
        if (-not $Interaktiv) { Info "Kein Modell vorgegeben (-LokalModell) – übersprungen."; return }
        ModellWaehlen
        if (-not $script:Modell) { Info "Kein Modell gewählt. Später: .\setup.ps1 -Nur lokal"; return }
    }
    $m = $script:Modell
    if (OllamaHat $m) {
        Ok "Modell $m ist schon geladen"
    } else {
        if ($script:ModellPlatz -and -not (Frage "Der freie Speicherplatz reicht vielleicht nicht. Trotzdem laden?" "n" "lokal_platz")) {
            Info "Nicht geladen. Später: .\setup.ps1 -Nur lokal"
            return
        }
        Info "Lade $m (das kann eine Weile dauern) …"
        $code = Ausfuehren $script:Ollama @("pull", $m) "Modell $m wird geladen"
        if ($code -ne 0) {
            Warn "Download von $m fehlgeschlagen. Nochmal versuchen: .\setup.ps1 -Nur lokal (setzt fort, wo möglich)"
            return
        }
        Ok "Modell $m geladen"
    }
    if (KiSetzen "ollama.modell" $m) { Ok "Lokales Modell in config.toml: $m" }
}

# ---------------------------------------------------------------- Standard-KI
function StandardSetzen([string]$ki) {
    if ($ki -ne (StdAusConfig "config.toml")) {
        if (-not (KiSetzen "modell.standard" $ki)) { Warn "Standard-KI ließ sich nicht setzen."; return }
    }
    Ok "Standard-KI für neue Projekte: $(KiTitel $ki)"
}

function SchrittStandard {
    Schritt "standard" "Standard-KI"
    AlleZustaende
    $jetzt = StdAusConfig "config.toml"
    $anzahl = @($script:Bereit).Count
    if ($Standard) {
        StandardSetzen $Standard
        if (-not (IstBereit $Standard)) { Warn "$(KiTitel $Standard) ist noch nicht bereit." }
    }
    if ($anzahl -eq 0) {
        Warn "Ohne KI kann genUt nichts erzeugen. Später: im Tool oben auf eine KI klicken oder .\setup.ps1 -Nur gemini"
    }
    if ($Standard -or $anzahl -eq 0) { return }
    # vorhandene config.toml: die bisherige Standard-KI bleibt, solange sie bereit ist (FR-017)
    if (-not $ConfigNeu -and (IstBereit $jetzt)) {
        $vorschlag = $jetzt
        if ($Nur -or $anzahl -eq 1 -or -not $Interaktiv) { Ok "Standard-KI bleibt $(KiTitel $jetzt)"; return }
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
            if (Frage "Standard-KI auf $(KiTitel $vorschlag) umstellen? (bisher: $(KiTitel $jetzt), nicht bereit)" "j" "standard_umstellen") {
                StandardSetzen $vorschlag
            } else {
                Warn "Standard-KI bleibt $(KiTitel $jetzt) (nicht bereit). Umstellen: im Tool oben oder .\setup.ps1 -Standard ..."
            }
            return
        }
        if (-not $Interaktiv) {
            Warn "Standard-KI bleibt $(KiTitel $jetzt) (nicht bereit). Umstellen: im Tool oben oder .\setup.ps1 -Standard ..."
            return
        }
    }
    # mehrere bereit, mit Konsole: Auswahl mit Vorwahl
    $optionen = @()
    if (-not $Gui) { Write-Host "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (im Tool jederzeit umschaltbar)" }
    $reihe = @(); $vorwahl = 1
    foreach ($n in @("claude_code", "gemini", "ollama")) {
        if (IstBereit $n) {
            $reihe += $n
            if ($n -eq $vorschlag) { $vorwahl = $reihe.Count }
            $zusatz = ""; if ($n -eq $jetzt -and -not $ConfigNeu) { $zusatz = " (bisher)" }
            if ($Gui) { $optionen += "$($reihe.Count)=$(KiTitel $n)$zusatz" } else { Write-Host "  $($reihe.Count)) $(KiTitel $n)$zusatz" }
        }
    }
    if ($Gui) {
        Proto "WAHL" @("standard_ki", "$vorwahl", "Mehrere KIs sind bereit. Welche soll neue Projekte erzeugen? (in genUt jederzeit umschaltbar)", ($optionen -join [string][char]31))
        $w = AntwortLesen
    } else {
        $w = Read-Host "Auswahl [Enter = $vorwahl]"
    }
    $w = "$w".Trim()
    if (-not $w) { $w = "$vorwahl" }
    $wahl = ""
    if ($w -match '^\d+$') {
        $k = [int]$w
        if ($k -ge 1 -and $k -le $reihe.Count) { $wahl = $reihe[$k - 1] }
    }
    if (-not $wahl) { Warn "Keine gültige Nummer – nehme $(KiTitel $vorschlag)."; $wahl = $vorschlag }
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
    if (-not $Gui) { Write-Host "" }
    if ($bereit.Count -gt 0) { Ok "bereit: $($bereit -join ', ')" } else { Warn "bereit: keine" }
    if ($fehlt.Count -gt 0) { Info "nicht eingerichtet: $($fehlt -join ', ')" }
    if ($problem.Count -gt 0) { Warn "Problem: $($problem -join ', ')" }
    if ($fehlt.Count -gt 0 -or $problem.Count -gt 0) {
        Info "Fehlende KIs kannst du später im Tool einrichten: oben im KI-Schalter auf die KI klicken."
    }
}

# ---------------------------------------------------------------- KI-Schritte
if ($KiDa) {
    if ($Gui -and -not $Nur) {   # Liste und Reihenfolge aus "ki zustand" ([modell] auswahl), wie in der App
        AlleZustaende
        $kiListe = @($Zustaende | ForEach-Object { [string]$_.name } | Where-Object { $_ })
        if ($kiListe.Count -eq 0) { $kiListe = @("claude_code", "gemini", "ollama") }
        foreach ($ki in $kiListe) {
            if ($ki -eq "claude_code") { SchrittClaude } elseif ($ki -eq "gemini") { SchrittGemini } elseif ($ki -eq "ollama") { SchrittLokal }
        }
    } else {
        if (-not $Nur -or $Nur -eq "claude") { SchrittClaude }
        if (-not $Nur -or $Nur -eq "gemini") { SchrittGemini }
        if (-not $Nur -or $Nur -eq "lokal") { SchrittLokal }
    }
    SchrittStandard
} else {
    Schritt "standard" "KI"
    Warn "Die KI-Einrichtung fehlt in dieser Version – Claude, Gemini und Lokal bitte selbst einrichten (siehe README)."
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

Schritt "start" "Startbefehl"
$pfadExtra = @(PfadExtra)
$batPfade = @()
foreach ($p in $pfadExtra) {
    $b = BatPfad $p
    if ($b) { $batPfade += $b } else { Warn "Ordner mit Sonderzeichen nicht in start.bat aufgenommen: $p" }
}
$start = @(
    '@echo off',
    'rem genUt starten (angelegt von setup.ps1). Fenster offen lassen, beenden mit Strg+C.',
    'cd /d "%~dp0"',
    'set PYTHONUTF8=1'
)
if ($batPfade.Count -gt 0) { $start += 'set "PATH=' + ($batPfade -join ";") + ';%PATH%"' }
$start += @(
    'for /f %%p in (''.venv\Scripts\python.exe -c "from genut.config import laden; print(laden()[''server''][''port''])"'') do set PORT=%%p',
    'start "" /b cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:%PORT%"',
    'echo genUt laeuft auf http://127.0.0.1:%PORT% - Fenster offen lassen, beenden mit Strg+C',
    '.venv\Scripts\python.exe -m genut serve'
)
[IO.File]::WriteAllText((Join-Path $Wurzel "start.bat"), (($start -join "`r`n") + "`r`n"), $Utf8)
Ok "start.bat angelegt"
ManifestEintrag @("ordner", "genut", ".")
ManifestEintrag @("startbefehl", "genut", "start.bat")

Verknuepfungen

if ($Gui) { Schritt "fertig" "Fertig" }
if ($KiDa) { Zusammenfassung }
if (-not $Gui) {
    Write-Host ""
    Write-Host "Fertig! genUt ist eingerichtet." -ForegroundColor Green
}
Abschluss
