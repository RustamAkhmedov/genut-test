# Attrappe für die Tests des Installers: spricht das Setup-Protokoll v1 und installiert nichts (wie setup.sh daneben).
param([switch]$Gui)
Set-Location -LiteralPath $PSScriptRoot
$utf8 = New-Object System.Text.UTF8Encoding($false)
$aus = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $utf8); $aus.AutoFlush = $true
$ein = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
function P { $aus.Write(($args -join "`t") + "`n") }
function Ende([int]$code, [string]$text) { P "ENDE" $code $text; exit $code }
function Lies { $a = $ein.ReadLine(); if ($null -eq $a) { Ende 130 "Abgebrochen" }; return $a }
function Merken([string]$t) { [IO.File]::AppendAllText((Join-Path $PSScriptRoot "antworten.txt"), "$t`n") }
Remove-Item antworten.txt -ErrorAction SilentlyContinue
P "PROTO" 1
P "SCHRITT" "umgebung" "Umgebung prüfen"
P "SCHRITT" "python" "Python"
P "FRAGE" "py_holen" "j" "Python holen?"; Merken "py_holen=$(Lies)"
P "FORTSCHRITT" "-" "Python-Pakete werden installiert"
New-Item -ItemType Directory -Force .werkzeuge | Out-Null
if (Test-Path -LiteralPath .werkzeuge\mitgebracht\umgebung) {   # Komplett-Installer
    if (Test-Path -LiteralPath .venv) { Move-Item -LiteralPath .venv -Destination .werkzeuge\venv-vorher }
    Move-Item -LiteralPath .werkzeuge\mitgebracht\umgebung -Destination .venv
}
New-Item -ItemType Directory -Force .venv | Out-Null
$v = [regex]::Match([IO.File]::ReadAllText((Join-Path $PSScriptRoot "pyproject.toml")), 'version = "(.*)"').Groups[1].Value
[IO.File]::WriteAllText((Join-Path $PSScriptRoot ".werkzeuge\installation.tsv"), "format`t1`nversion`t$v`n")
if ($env:GENUT_MINI_FEHLER -and (Test-Path -LiteralPath $env:GENUT_MINI_FEHLER)) { P "LOG" "ERROR: kein Netz"; Ende 1 "pip install ist fehlgeschlagen." }
P "OK" "Pakete installiert"
P "SCHRITT" "verknuepfungen" "Verknüpfungen"
P "OK" "Eingerichtet: genUt im Startmenü und auf dem Desktop"
if (-not $env:GENUT_MINI_OHNE_FRAGE) {
    P "WARN" "genUt braucht Chrome oder Edge."
    P "FRAGE" "browser_laden" "n" "Download-Seite jetzt öffnen?"; Merken "browser=$(Lies)"
}
Remove-Item -LiteralPath .werkzeuge\mitgebracht, .werkzeuge\venv-vorher -Recurse -Force -ErrorAction SilentlyContinue
P "SCHRITT" "fertig" "Fertig"
P "FRAGE" "jetzt_starten" "j" "genUt jetzt starten?"; Merken "starten=$(Lies)"
Ende 0 "genUt ist eingerichtet"
