# Design des Installers

Thema: genUt einrichten. Zielgruppe: Schüler ohne Technikwissen. Hauptaufgabe: ein Klick, dann verstehen, was gerade passiert.
Referenz: die App selbst (`ui/DESIGN.md`, Schema Terrakotta hell/dunkel), damit sich Installer und genUt wie ein Programm anfühlen.
Hingucker (genau einer): das Blatt aus dem genUt-Symbol. Es füllt sich Zeile für Zeile mit dem Fortschritt, der Stern erscheint am Ende.
Textton: du, kurz, konkret. „Deine Projekte, Schlüssel und Einstellungen bleiben, wie sie sind.“ „Prüfe dein Internet und versuche es nochmal.“

## Tokens (oben in `ui/installer.css`)

- Farben: `--bg --surface --surface-2 --ink --text --muted --border --accent --on-accent --ok --warn --err`, Werte wie `genut/farbschemata.py` (Terrakotta)
- Schrift: Überschriften Source Serif 4, 600 (`ui/schrift.woff2`, dieselbe Datei wie in den Lernseiten), Text Systemschrift, Knöpfe Festbreite; Stufen 2.5 / 1.35 / 1 / .875 rem
- Abstände: 4er-Raster (8, 12, 16, 24, 32, 48), Inhaltsbreite 34 rem
- Radius wie in der App: Knöpfe ganz rund, Dialog und Auswahl 12 px, Felder 8 px; keine Schatten, Linien und Flächen trennen
- Bewegung: nur das Blatt und der Balken (400 ms); mit `prefers-reduced-motion` springen beide
