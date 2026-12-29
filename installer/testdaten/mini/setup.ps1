# Attrappe für die Tests des Installers: spricht das Setup-Protokoll v1 und installiert nichts (wie setup.sh daneben).
param([switch]$Gui)
Set-Location -LiteralPath $PSScriptRoot
$utf8 = New-Object System.Text.UTF8Encoding($false)
$aus = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $utf8); $aus.AutoFlush = $true
$ein = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
function P { $aus.Write(($args -join "`t") + "`n") }
function Ende([int]$code, [string]$text) { P "ENDE" $code $text; exit $code }
function L([string]$de, [string]$en) { if ($env:GENUT_SPRACHE -eq "en") { return $en } else { return $de } }   # Sprache wie das echte (017)
function Lies { $a = $ein.ReadLine(); if ($null -eq $a) { Ende 130 (L "Abgebrochen" "Cancelled") }; return $a }
function Merken([string]$t) { [IO.File]::AppendAllText((Join-Path $PSScriptRoot "antworten.txt"), "$t`n") }
Remove-Item antworten.txt -ErrorAction SilentlyContinue
P "PROTO" 1
P "SCHRITT" "umgebung" (L "Umgebung prüfen" "Checking the system")
P "SCHRITT" "python" "Python"
P "FRAGE" "py_holen" "j" (L "Python holen?" "Get Python?"); Merken "py_holen=$(Lies)"
P "FORTSCHRITT" "-" (L "Python-Pakete werden installiert" "Installing Python packages")
New-Item -ItemType Directory -Force .werkzeuge | Out-Null
if (Test-Path -LiteralPath .werkzeuge\mitgebracht\umgebung) {   # Komplett-Installer
    if (Test-Path -LiteralPath .venv) { Move-Item -LiteralPath .venv -Destination .werkzeuge\venv-vorher }
    Move-Item -LiteralPath .werkzeuge\mitgebracht\umgebung -Destination .venv
}
New-Item -ItemType Directory -Force .venv | Out-Null
$v = [regex]::Match([IO.File]::ReadAllText((Join-Path $PSScriptRoot "pyproject.toml")), 'version = "(.*)"').Groups[1].Value
[IO.File]::WriteAllText((Join-Path $PSScriptRoot ".werkzeuge\installation.tsv"), "format`t1`nversion`t$v`n")
if ($env:GENUT_MINI_FEHLER -and (Test-Path -LiteralPath $env:GENUT_MINI_FEHLER)) { P "LOG" "ERROR: kein Netz"; Ende 1 (L "pip install ist fehlgeschlagen." "pip install failed.") }
P "OK" (L "Pakete installiert" "Packages installed")
P "SCHRITT" "verknuepfungen" (L "Verknüpfungen" "Shortcuts")
P "OK" (L "Eingerichtet: genUt im Startmenü und auf dem Desktop" "Set up: genUt in the Start menu and on the desktop")
if (-not $env:GENUT_MINI_OHNE_FRAGE) {
    P "WARN" (L "genUt braucht Chrome oder Edge." "genUt needs Chrome or Edge.")
    P "FRAGE" "browser_laden" "n" (L "Download-Seite jetzt öffnen?" "Open the download page now?"); Merken "browser=$(Lies)"
}
Remove-Item -LiteralPath .werkzeuge\mitgebracht, .werkzeuge\venv-vorher -Recurse -Force -ErrorAction SilentlyContinue
P "SCHRITT" "fertig" (L "Fertig" "Done")
P "FRAGE" "jetzt_starten" "j" (L "genUt jetzt starten?" "Start genUt now?"); Merken "starten=$(Lies)"
Ende 0 (L "genUt ist eingerichtet" "genUt is set up")
