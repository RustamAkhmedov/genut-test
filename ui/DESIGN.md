# Design der App

Thema: aus Mitschriften werden Lernseiten. Zielgruppe: Schüler. Hauptaufgabe: den nächsten Schritt sofort sehen.
Referenz: die eigene Website (Linien statt Schatten, große Serifenschrift, Festbreite für Bedienung), aber ruhiger:
keine Schlaufen im Hintergrund, kein Karopapier, kein Auftritt beim Scrollen, und **runde Formen statt eckiger** (Rustam, 2026-12-22). Die Lernseiten behalten ihr eigenes Aussehen („warm & ruhig“, `seite.css`). **Die Farben der Website gelten hier nicht**, die App behält ihre Farbschemata.
Hingucker (genau einer): die Schrittleiste, eine durchgehende Linie, die sich bis zum aktuellen Schritt mit der Akzentfarbe füllt.
Textton: du, kurz, konkret. „Kontrolliere den Text.“ „Als Nächstes: Fotos hochladen“

## Tokens

- Farben: nur aus `genut/farbschemata.py` (`/schemata.css`). `--leise` = `--muted` mit etwas `--ink`, für kleine Schrift (Kontrast über 4,5)
  `--feld` = `--rand-feld` mit etwas `--muted`, für Ränder von Feldern und Knöpfen
- Schrift: Überschriften Source Serif 4, 600 (liegt den Lernseiten schon bei, Route `/schrift.woff2`), Text Systemschrift, Bedienung `--mono`
- Größen: h1 `clamp(1.9rem, 1.4rem + 1.9vw, 2.75rem)`, h2 1.35rem, h3 1.15rem, Text .9375rem, Bedienung .875rem, kleine Knöpfe .8125rem, Vermerke .75rem
- Radius: Knöpfe und Chips ganz rund (99 px), Karten `--r` 12 px, Dialoge 14 px, Bilder 10 px, Felder 8 px, Felder für Zusammengehöriges (`.block`) 16 px
- Linien: 1 px `--border`, betont 1 px `--ink`. Keine Schatten (Ausnahme: Hinweisfenster der Tour)
- Abstände: 4er-Raster; Seitenrand `clamp(1rem, 3vw, 2.5rem)`, Inhaltsbreite 80rem, Kopfzeile und Inhalt beginnen auf derselben Linie
- Bewegung: 160 ms auf Farbe und Linie, die Schrittleiste 300 ms; mit `prefers-reduced-motion` keine

## Aufbau

- Zusammengehöriges liegt in einem gemeinsamen Feld (`.block`, Fläche `--flaeche`), Karten und Eingaben darin heller. Höchstens zwei Ebenen
- Kopfzeile: ein Knopf für die KI-Auswahl (Name und Zustand, dahinter ein Feld mit allen KIs) und das Menü mit der aktuellen Seite. Ab 900 px immer einzeilig
- Textmarker (`--marker`) nur am Titel des aktuellen Schritts, Handzeichnungen (`ui/zeichnungen.js`) nur auf leeren Ansichten: runder Strich, zwei Stärken, Akzent sparsam, ohne Text
- Jeder Schritt beginnt gleich: links Titel und ein Satz, rechts die Knöpfe; der wichtigste steht immer ganz rechts
- Projektkarte: Fach, Name, was drin ist, vier Striche für den Stand, darunter der nächste Schritt
