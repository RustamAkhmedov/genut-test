# genUt-Installer

Es gibt ihn in zwei Fassungen aus demselben Code:

- **Komplett** (`genUt-Installer-komplett-…`, Build-Tag `komplett`): bringt genUt, Python, Node.js und alle Pakete mit und braucht kein Internet.
  Für Windows x64, Macs mit Apple-Chip und Linux x64.
- **Klein** (`genUt-Installer-…`): lädt das neueste genUt-Release von GitHub, prüft die Prüfsumme und lädt nach, was am Rechner fehlt.

Er legt genUt in einen Ordner und richtet es ein. Welche KI genUt benutzt, fragt erst genUt selbst. Die Oberfläche ist
ein Fenster von Edge oder Chrome (sonst ein Browser-Tab), das nur mit dem Installer auf deinem Rechner spricht. Er braucht keine Admin-Rechte und
sendet keine Daten außer den Anfragen an GitHub (nur die kleine Fassung).

Eine vorhandene Installation wird erkannt und aktualisiert. Projekte, Schlüssel (`.env`) und `config.toml` bleiben. Klappt etwas nicht, kommt
der alte Stand zurück. Das Einrichten selbst macht `setup.sh` bzw. `setup.ps1` aus dem Release (`--gui`).

## Bauen und testen

Go ab 1.22 und Python 3.12, keine weiteren Pakete:

```bash
cd installer && go vet ./... && go test ./... && cd ..
python installer/bauen.py linux --version 0.5.0 --aus _out/installer      # oder windows; macos nur auf einem Mac
python installer/laufzeit.py linux --programm <genut-vX.zip> --aus paket.zip   # Paket für die Komplett-Fassung, auf jedem System
python installer/bauen.py linux --version X.Y.Z --aus _out/installer --komplett paket.zip
python installer/testdaten/probe.py _out/installer/genUt-Installer-linux-x64.tar.gz
python -m pytest -q tests/test_ui_installer.py                            # Oberfläche im Browser
```

`bauen.py windows` lädt [goversioninfo](https://github.com/josephspurrier/goversioninfo) (MIT). Es schreibt Symbol und Dateiinfos in die `.exe`,
sein Code ist nicht enthalten.

## Ausprobieren ohne echtes Release

```bash
python installer/testdaten/server.py --port 8099 &
cd installer && GENUT_INSTALLER_TEST=1 go run . --quelle http://127.0.0.1:8099 --ziel /tmp/genut-probe
```

Das Mini-Release in `testdaten/mini/` spricht dasselbe Protokoll wie das echte Setup, installiert aber nichts. Es stellt immer eine Frage, damit das Fenster dafür geprüft bleibt.

## Aufbau

| Ordner | Inhalt |
|---|---|
| `internal/release`, `herunterladen`, `entpacken` | Release finden, laden, Prüfsumme, sicheres Entpacken |
| `internal/installation` | Zielordner beurteilen, austauschen mit Rückweg |
| `internal/mitgebracht` | das eingebettete Paket der Komplett-Fassung |
| `internal/texte` | Übersetzung, der deutsche Satz ist der Schlüssel (auch für `ui/`) |
| `internal/setup` | `setup.sh`/`setup.ps1` starten und das Protokoll sprechen |
| `internal/ablauf`, `server`, `fenster` | Zustand, Schnittstelle zur Oberfläche, Browserfenster |
| `ui/` | Oberfläche (reines HTML, CSS, JavaScript; Aussehen in `DESIGN.md`) |
| `laufzeit.py`, `laufzeit.toml`, `pakete.txt`, `lizenzen/` | Python, Node.js und Pakete der Komplett-Fassung: Versionen, Prüfsummen, Lizenzen |
| `pakete.txt`, `downloads.txt` | Was `setup.sh` und `setup.ps1` laden: Python-Pakete, uv und Node.js in fester Fassung mit Prüfsumme |
| `paket/` | Vorlagen für `.app`, `.exe` und `.desktop` |

Die Programme sind nicht signiert. Windows und macOS warnen deshalb beim ersten Start.
