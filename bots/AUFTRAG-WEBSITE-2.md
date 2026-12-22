# Auftrag für den Bot „genUt Website-Test“, Runde 2

Danke für Runde 1. Deine Funde sind bearbeitet. Prüfe jetzt, ob sie wirklich behoben sind und ob etwas Neues dazugekommen ist.

Adresse: https://rustamakhmedov.github.io/genut-test/ (lade jede Seite einmal ganz neu, damit du nicht die alte Fassung siehst)

## Regeln

- Installiere genUt nicht und starte keinen Installer. Das macht ein anderer Bot auf demselben Computer.
- Melde dich nirgends an, gib keine Daten ein, kaufe nichts, akzeptiere keine Bedingungen.
- Poste nichts öffentlich und lege keine GitHub-Issues an. Der Bericht kommt nur in diesen Chat.
- Der rote Streifen „Testversion“ und der Zusatz „-test“ in den Adressen sind Absicht.

## Bildschirmfotos

Speichere jedes Bildschirmfoto **selbst** als Datei, nicht nur im Chat:

1. Lege auf dem Schreibtisch deines Computers den Ordner `genut-website-runde-2` an (gibt es keinen Schreibtisch: im persönlichen Ordner).
2. Benenne die Bilder nach der Nummer im Bericht, zum Beispiel `03-langer-name.png`. Leg auch den Bericht als `bericht.md` dazu.
3. Packe den Ordner am Ende als `genut-website-runde-2.zip` und schick **nur diese eine Zip-Datei** in den Chat. Der Nutzer soll kein Bild einzeln herunterladen müssen.
4. Prüfe vor dem Schicken, dass das Zip sich öffnen lässt und alle Bilder enthält. Nenne im Chat den Ort des Ordners.

## Teil 1: Deine Funde aus Runde 1

1. **Lernseiten bei 768 Pixel:** Öffne alle Beispiele bei 700, 768 und 899 Pixel Breite, hell und dunkel. Scrollt noch etwas seitlich?
2. **Codex:** Startseite und „Mit deinem Abo“: Sagen beide dasselbe darüber, ob ein Gratis-Konto reicht?
3. **Ollama:** Passen die Angaben zum Speicherplatz auf der Download-Seite und in der Anleitung „Lokal“ zusammen?
4. **Mistral:** Widersprechen sich „Andere Anbieter“, „Mit deinem Abo“ und der Datenschutz noch, ob die API gratis ist?
5. **Fächer:** Zähle die Fächer auf der Startseite nach. Stimmt die Zahl?
6. **Hilfe:** Steht irgendwo noch „Klappt es nicht?“ doppelt? Suche nach „schluessel“, „Schlüssel“, „loeschen“ und „groesse“: Kommen dieselben Treffer wie mit Umlaut?
7. **Hell und dunkel:** Funktioniert der Knopf auf jeder Seite? Sagt er einem Screenreader, ob die dunkle Ansicht an ist?
8. **SQL-Beispiel:** Ist das ER-Diagramm jetzt als Zeichnung zu sehen, hell und dunkel? Ist die Karteikarte zu HAVING verständlich?

## Teil 2: Noch einmal durchgehen

9. Alle internen Links und die drei Downloads: Version **0.4.1**, Name, Größe und Prüfsumme (SHA-256) wie auf der Download-Seite? Nur herunterladen, nicht öffnen.
10. Jede Lernseite: Quiz (Fragenzähler, Wiederholung falscher Antworten) und Karteikarten bis zum Abschluss.
11. Größen 390, 768, 1280 und 1920 Pixel: Überlappt, fehlt oder scrollt etwas? Bewegt sich beim Scrollen etwas ruckelig?
12. Lies die Seiten „Download“ und „Hilfe“ als jemand, der genUt entfernt hat und seine Projekte wieder nutzen will. Findest du die Antwort?

## Bericht

Zuerst eine Tabelle über die Punkte 1–8: **behoben / nicht behoben / nicht geprüft**, mit einem Satz dazu. Danach neue Funde, das
Schlimmste zuerst: Titel, Schwere (falsch / stört / Kleinigkeit), Adresse und Stelle, erwartet und ist (falsche Texte wörtlich), Name des
Bildschirmfotos. Zum Schluss ein Satz: Würdest du die Seite so veröffentlichen?
Erfinde nichts. Was du nicht prüfen konntest, schreibst du mit Grund dazu.
