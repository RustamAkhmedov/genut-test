> **Testversion.** Nur zum Ausprobieren, sie wird wieder gelöscht. Das echte genUt: https://github.com/RustamAkhmedov/genut

# genUt – aus Mitschriften werden Lernseiten

Du lädst Fotos von Heft-, Tafel- oder Buchseiten hoch, oder Dateien wie Word, PowerPoint und PDF. Eine KI schreibt alles ab, du kontrollierst den Text. Danach baut die KI daraus eine **interaktive Lernseite**: Erklärungen, Lösungswege, Probeaufgaben, Karteikarten, ein Quiz und einen Spickzettel. Rechnungen, SQL-Abfragen, Subnetze, Reaktionsgleichungen und Strukturformeln rechnet ein Programm nach, bevor sie auf der Seite landen.

Heraus kommt **eine einzige HTML-Datei**. Sie funktioniert offline am Handy und am Laptop, im hellen und im dunklen Modus, und lässt sich per WhatsApp, Mail oder USB-Stick weitergeben.

**[Website mit Download, Anleitungen und Beispielen](https://rustamakhmedov.github.io/genut-test/)**

**In English:** genUt turns photos of your notes (or Word, PowerPoint and PDF files) into an interactive study page with explanations, worked exercises, flashcards and a quiz. An AI transcribes the photos, you check the text, and a program recalculates the maths. The app, the installer and the study pages are available in English and German; switch under Settings → Appearance → Language. Download, tutorials and help: **[genUt in English](https://rustamakhmedov.github.io/genut-test/en/)**. The rest of this README is in German.

> Gebaut für Schüler österreichischer Schulen (HTL, HAK, HLW, HLT, BAfEP, AHS, Mittelschule) und für jedes Fach mit Mitschriften.

---

## Inhalt

1. [Die drei KIs](#die-drei-kis)
2. [Installation](#installation)
3. [Starten](#starten)
4. [So benutzt du genUt](#so-benutzt-du-genut)
5. [Die fertige Lernseite](#die-fertige-lernseite)
6. [Fächer und was sie Besonderes können](#fächer-und-was-sie-besonderes-können)
7. [Zwischen den KIs umschalten](#zwischen-den-kis-umschalten)
8. [Einstellungen, Farben und Hilfe](#einstellungen-farben-und-hilfe)
9. [Was das Programm nachprüft](#was-das-programm-nachprüft)
10. [genut entfernen](#genut-entfernen)
11. [Datenschutz](#datenschutz)
12. [Häufige Probleme](#häufige-probleme)
13. [Für Entwickler](#für-entwickler)
14. [Lizenz](#lizenz)

---

## Die drei KIs

genUt ist ein Programm mit allen drei KIs. Du wählst im Schalter oben, welche KI ein Projekt bearbeitet, und welche KI neue Projekte bekommen.

| | **Claude** | **Gemini** | **Lokal** |
|---|---|---|---|
| KI | Claude über die Claude-Code-CLI | Google Gemini (Flash-Modelle) | Ollama mit `gemma3:4b` auf deinem Computer |
| Kosten | braucht ein Claude-Abo (Pro oder höher), verbraucht dessen Nutzung | **gratis** mit API-Schlüssel von Google AI Studio | gratis |
| Qualität | am besten: am meisten Inhalt, strengste Formatprüfung | gut, etwas knapper | einfacher, für kurze Unterlagen |
| Tempo pro Lernseite | ca. 3–10 Minuten | ca. 2 Minuten | je nach Computer deutlich länger |
| Grenze | Nutzungslimit deines Abos | ca. 20 Anfragen pro Tag und Modell (siehe unten) | keine |
| Daten | gehen an Anthropic | gehen an Google | bleiben auf deinem Computer |

**Was bedeutet „20 Anfragen pro Tag“ bei Gemini?** Eine Lernseite aus Dateien (docx, pdf, pptx …) braucht meist **1 Anfrage**. Aus Fotos kommt **1 Anfrage pro Foto** fürs Abschreiben dazu. Liefert die KI weniger Quizfragen, Karteikarten oder Probeaufgaben als eingestellt, fordert genUt **einmal** gezielt nach (1 Anfrage mehr). genUt wechselt automatisch zum nächsten Gemini-Modell, wenn eines überlastet ist oder sein Tageslimit erreicht hat. Realistisch sind damit etwa **10–20 Lernseiten aus Dateien** oder **5–10 aus Foto-Sätzen** pro Tag möglich.

**Welche soll ich nehmen?** Wenn du 18 oder älter bist und Claude Pro hast, nimm **Claude** und schalte für Kleinigkeiten auf Gemini um. Ohne Abo nimm ab 18 **Gemini** (das Alter verlangen beide Anbieter): Das ist die empfohlene Gratis-KI. Bist du jünger, gehen **LM Studio**, **Codex** oder **Mistral Vibe** (siehe unten). **Lokal** ist für dich, wenn nichts deinen Computer verlassen soll.

> ℹ️ Ein kleines Modell auf dem Laptop ist langsamer und macht mehr Fehler als Claude oder Gemini. Rechne damit, dass Lernseiten knapper ausfallen und öfter nachgebessert werden müssen.

### Weitere Anbieter (API)

Wer schon einen **API-Schlüssel** hat, kann eine weitere KI dazunehmen: bei **OpenAI, xAI, OpenRouter, Mistral, Groq oder DeepSeek**, oder **LM Studio** lokal auf dem eigenen Computer (ohne Schlüssel und ohne Kosten). Auch ein eigener Anbieter mit OpenAI-kompatibler Schnittstelle geht (Adresse eintragen).

**Mistral:** Die kostenlose API gibt es nicht mehr, und laut Mistrals Verbraucher-Bedingungen (Stand 18.12.2026) sind die API und Mistral Studio „limited to business customers“, also für Unternehmen gedacht. Als Privatperson nutzt du Mistral über **Mistral Vibe** (siehe unten): Das Konto gibt es ab 13 Jahren, als Minderjährige/r mit Erlaubnis der Eltern. Nach den Bedingungen darf Mistral Eingaben zum Training verwenden (im Gratis-Modus von Studio und bei Vibe standardmäßig, du kannst im Konto widersprechen), also keine Namen oder Personendaten auf Fotos. genUt empfiehlt Mistral nicht und verspricht nichts Kostenloses. Das ist kein Rechtsrat, lies die Bedingungen selbst.

- **Das kostet je nach Anbieter Geld.** Du zahlst direkt beim Anbieter, meist wenige Cent pro Lernseite, bei vielen Fotos mehr. Ein **ChatGPT-Plus-Abo enthält keinen API-Zugang**, dafür brauchst du ein eigenes Konto mit Guthaben auf https://platform.openai.com.
- **Einrichten:** Im KI-Schalter oben auf **Weitere Anbieter** klicken, dann **+ Neue KI einrichten**. Der Dialog führt dich durch Anbieter, Schlüssel, Modell und einen kurzen Verbindungstest (drei kleine Anfragen: Text, Bild lesen, Antwort im nötigen Format). Nur ein Modell, das den Test besteht, wird gespeichert. Ein Modell ohne Bildverständnis kann deine Fotos nicht abschreiben und wird abgelehnt.
- **Dein Schlüssel bleibt auf diesem Computer** in der Datei `.env` und geht nur an die Adresse des Anbieters. Er steht nie in `config.toml`, in Projekten, Protokollen oder Exporten.
- **Mehrere API-Profile** sind möglich (z. B. zwei Modelle desselben Anbieters). Jedes Projekt merkt sich seines.
- **Verbrauch:** Nach jedem Vorgang zeigt genUt, wie viele Token verbraucht wurden (z. B. „Verbrauch: 20.000 Eingabe-Token, 9.800 Ausgabe-Token (2 Anfragen)“), sofern der Anbieter sie meldet.
- Deine Fotos und Texte gehen dabei an den jeweiligen Anbieter (außer bei LM Studio).

### Mit deinem Abo (Codex, Grok, Vibe)

Hast du ein **ChatGPT-, SuperGrok- oder Mistral-Abo** und dazu das passende Programm auf dem Computer, kann genUt es statt eines API-Schlüssels nutzen. Unterstützt sind **Codex** (ChatGPT), **Grok Build** (SuperGrok) und **Mistral Vibe**.

- **Das Programm installierst und meldest du selbst an.** genUt installiert nichts und liest deine Anmeldung nie. Im Dialog **Weitere Anbieter → Mit deinem Abo-Programm** siehst du, ob das Programm gefunden wurde und ob du angemeldet bist, und bekommst für dein System den offiziellen Installations- und Anmeldebefehl zum Kopieren. Das gehört bewusst nicht ins Setup und nicht in den Installer.
- **Einrichten:** Programm wählen, **Programm und Anmeldung** prüfen, dann **Verbindung testen** (ein Aufruf mit einem kleinen Bild). Nur wenn der Test besteht, wird die KI gespeichert.
- **Abgeschottet:** genUt startet das Programm nur in einem leeren Ordner mit Kopien deiner Fotos und erlaubt ihm nur das Lesen. Deine eigenen Einstellungen (Hooks, MCP-Server) und genUts Schlüssel bleiben draußen. Bei Codex fließt deine globale Datei `~/.codex/AGENTS.md` trotzdem ein, der Dialog weist darauf hin. Hat Vibe eine Datei `~/.vibe/hooks.toml`, läuft es nicht über genUt, solange die Datei so heißt.
- **Verbrauch:** Es zählen nur **Tokens aus deinem Abo-Kontingent**, nie Geld. Abo-Programme brauchen pro Anfrage viele Tokens für ihre eigenen Anweisungen und verbrauchen das Kontingent schneller als eine API. Ist das Limit erreicht, sagt genUt es mit dem Namen des Programms.
- **Bedingungen und Alter:** Der Dialog zeigt je Programm die Einstufung der Nutzungsbedingungen, das Mindestalter und den Hinweis zum Training, jeweils mit Link zur Quelle. Das ist kein Rechtsrat: lies die Bedingungen deines Anbieters selbst, besonders bei Mistral Vibe (dort ist die Einstufung „unklar“).
- Deine Fotos und Texte gehen dabei an den Anbieter des Abos. Fotografiere keine Namen oder Personendaten mit.
- Das gibt es nur in der Version **privat** und **genut**.

---

## Installation

**Am einfachsten geht es mit dem Installer:** Auf der [Download-Seite](https://rustamakhmedov.github.io/genut-test/download.html) die Datei für Windows, macOS oder Linux laden und öffnen. Er bringt alles mit (Python, Node.js, Pakete) und braucht zum Installieren weder Internet noch Admin-Rechte. Die **kleine Fassung** daneben lädt nach, was am Rechner fehlt; sie ist auch die richtige für Macs mit Intel-Prozessor. Welche KI genUt benutzt, wählst du beim ersten Öffnen.

Windows und macOS warnen beim ersten Öffnen, weil der Installer noch nicht signiert ist. Was dann zu tun ist, wie du die Prüfsumme vergleichst und Anleitungen mit Bildern für jede KI stehen auf der [Website](https://rustamakhmedov.github.io/genut-test/).

**Neue Version:** genUt fragt einmal am Tag bei GitHub nach und zeigt oben „Neue Version verfügbar“. Lade dann den neuen Installer und starte ihn: Projekte, Schlüssel und Einstellungen bleiben. Abschalten kannst du die Nachfrage unter **Einstellungen → Daten, Module und Info**.

Ohne Installer geht es mit dem Zip und dem **Setup-Skript**. Es lädt nach, was fehlt, und fragt vor jeder Installation nach. Admin-Rechte braucht es nicht. Nur Ollama (`--nur lokal`) fragt unter Linux nach dem Passwort.

### 1. genUt herunterladen

Unter [**Releases**](https://github.com/RustamAkhmedov/genut-test/releases/latest) das Zip `genut-v<Nummer>.zip` herunterladen und entpacken. Es enthält alle drei KIs.

Oder mit git:

```bash
git clone https://github.com/RustamAkhmedov/genut-test.git
```

### 2. Setup starten

**Windows:** Im entpackten Ordner **`setup.bat` doppelklicken**. Falls Windows warnt („Der Computer wurde durch Windows geschützt“), wähle „Weitere Informationen → Trotzdem ausführen“.

**macOS / Linux:** Terminal im Ordner öffnen und eingeben:

```bash
./setup.sh
```

(Unter macOS: Rechtsklick auf den Ordner → „Neues Terminal beim Ordner“. Falls `Permission denied` erscheint: `bash setup.sh`.)

### 3. Was das Setup macht

1. **Python 3.11 bis 3.15:** Ist es nicht vorhanden, lädt das Setup es nach Rückfrage mit [uv](https://docs.astral.sh/uv/) in den genUt-Ordner. Dann legt es eine eigene Python-Umgebung `.venv` an und installiert die Pakete in festen Fassungen mit Prüfsumme (`installer/pakete.txt`).
2. **Node.js 20+:** Fehlt es, lädt das Setup nach Rückfrage eine eigene Kopie in den Ordner `.werkzeuge/`. MathJax, Mermaid, sql.js und die PDF-Bausteine (PDFKit) liegen genUt schon bei.
3. **`config.toml`** anlegen (aus `versionen/genut.toml`).
4. **KI:** Danach fragt das Setup nicht. Welche KI genUt benutzt, wählst du beim ersten Öffnen in genUt oder später oben in der KI-Auswahl. Willst du eine KI lieber gleich im Terminal einrichten, geht das mit einem Schalter:
   - **Claude** (`--nur claude`)**:** Claude Code installieren (offizieller Installer), unter Windows bei Bedarf auch Git. Danach meldest du dich einmal mit deinem Claude-Konto an.
   - **Gemini** (`--nur gemini`)**:** Das Setup öffnet https://aistudio.google.com/apikey. Dort holst du dir gratis einen Schlüssel und fügst ihn ein. Er landet in der Datei `.env` und bleibt auf deinem Computer.
   - **Lokal** (`--nur lokal`)**:** Ollama installieren und ein Modell herunterladen. Das Setup schlägt dir drei Modelle vor und sagt dazu, wie gut sie auf deinem Rechner laufen.
5. **Startbefehl anlegen:** `start.bat` (Windows) bzw. `start.sh` (unter macOS zusätzlich `start.command` zum Doppelklicken). Er ist für die Fehlersuche gedacht.
6. **genUt eintragen**, damit du es wie jedes andere Programm startest: im Startmenü und auf dem Desktop (Windows), in „Programme“ deines Benutzerordners (macOS) bzw. in der App-Suche (Linux). Gibt es dort schon einen fremden Eintrag mit diesem Namen, fragt das Setup vorher. Mit `--ohne-verknuepfung` (Windows: `-OhneVerknuepfung`) lässt es die Einträge weg, mit `--nur verknuepfung` (Windows: `-Nur verknuepfung`) holst du sie nach. In einem Ordner, den du mit `git clone` geholt hast, legt es keine Einträge an.

Was das Setup angelegt oder selbst installiert hat, hält es in der Datei `.werkzeuge/installation.tsv` fest (eine schlichte Textdatei, nur Pfade). Daran erkennt das Entfernen später, was zu genUt gehört.

Das Setup kannst du jederzeit nochmal starten. Es erkennt, was schon da ist. Mit `./setup.sh --nur claude` (Windows: `setup.bat -Nur claude`) richtest du nur diese KI ein, `--nur gemini` und `--nur lokal` gehen genauso. Die Standard-KI legst du mit `--standard claude|gemini|lokal` fest (Windows: `-Standard`). Mit `--ja` (Windows: `-Ja`) beantwortet es die Rückfragen zu Python und Node.js mit „ja“. Claude und Ollama installiert es damit nur zusammen mit `--nur claude` bzw. `--nur lokal`. Alle Schalter zeigt `./setup.sh --hilfe`.

### Umstieg von v0.2.0

Wer noch die alte Gemini-Version (v0.2.0) nutzt, lädt das neue Zip und lässt das Setup laufen. Projekte, `.env` mit dem Gemini-Schlüssel und die Standard-KI bleiben dabei erhalten. Das Setup ergänzt die Liste der KIs und sichert die bisherige `config.toml` als `config.toml.bak`.

<details>
<summary><b>Ohne Setup-Skript (von Hand)</b></summary>

Voraussetzungen: Python 3.11+ und Node.js 20+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e .          # Windows: .venv\Scripts\pip install -e .
cp versionen/genut.toml config.toml   # Windows: copy
```

Dann die KI einrichten:

- **Claude:** [Claude Code](https://claude.com/claude-code) installieren, einmal `claude` starten und anmelden.
- **Gemini:** Datei `.env` mit der Zeile `GEMINI_API_KEY=dein-schlüssel` anlegen (Schlüssel gratis auf https://aistudio.google.com/apikey).
- **Lokal:** [Ollama](https://ollama.com/download) installieren und `ollama pull gemma3:4b` ausführen.
- **Weitere Anbieter (API):** am einfachsten über den KI-Schalter im Tool (siehe [oben](#weitere-anbieter-api)). Von Hand: den Schlüssel in die `.env` schreiben, zum Beispiel `GENUT_API_OPENAI_1_KEY=dein-schlüssel`, und in `config.toml` eine Tabelle anlegen:

  ```toml
  [api.openai-1]
  name = "OpenAI gpt-6-luna"
  vorlage = "openai"
  url = "https://api.openai.com/v1"
  modell = "gpt-6-luna"
  ```

  Der Name der `.env`-Zeile ist `GENUT_API_<KENNUNG>_KEY` (Großbuchstaben, `-` wird `_`). In den Projekten heißt die KI dann `api:openai-1`.

</details>

---

## Starten

Starte **genUt** wie jedes andere Programm:

- **Windows:** im Startmenü oder auf dem Desktop.
- **macOS:** in „Programme“ deines Benutzerordners (`~/Applications`) oder über Spotlight. Mit dem Installer ist genUt eine einzige App; Projekte und Einstellungen liegen in `~/Library/Application Support/genUt`.
- **Linux:** in der App-Suche.

Es öffnet sich ein eigenes Fenster. **Schließt du das Fenster, ist genUt beendet.** Läuft gerade noch etwas (zum Beispiel ein Transkript), fragt der Browser vorher nach. Unter Linux gibt es zusätzlich „genUt beenden“ (Rechtsklick auf das Symbol).

**Chrome oder Edge:** Das eigene Fenster und die Spracherkennung in der mündlichen Prüfung brauchen Google Chrome oder Microsoft Edge. genUt nutzt dafür ein eigenes Browser-Profil und ändert nichts an deinem. Hast du beide nicht, öffnet sich genUt als Tab in deinem normalen Browser. Es beendet sich dann von selbst, etwa 10 Minuten nachdem du den letzten Tab geschlossen hast und nichts mehr läuft.

**Für die Fehlersuche** startest du genUt mit sichtbarer Ausgabe: `start.bat` (Windows), `./start.sh` (Linux, macOS mit Zip) oder `bash ~/Applications/genUt.app/Contents/Resources/genut/start.sh` (Mac-App). genUt öffnet sich dann im Browser, und das Terminal muss offen bleiben. Beenden kannst du mit **Strg+C**.

genUt ist nur auf deinem eigenen Computer erreichbar, nicht im Netzwerk. Öffne es immer über das Symbol: Ein Lesezeichen auf die Adresse geht nicht, damit andere Konten am selben Computer nicht an deine Projekte kommen.

---

## So benutzt du genUt

Ein Projekt durchläuft fünf Schritte. Oben im Projekt siehst du, wo du gerade bist.

Auf der Projektübersicht kannst du eigene Gruppen anlegen und jedem Projekt eine davon zuordnen. Die Liste lässt sich nach Gruppe oder nach Fach gruppieren und nach Name, zuletzt gebaut oder Fach sortieren.

### 1. Projekt anlegen

Auf **Neues Projekt** klicken:

- **Name:** z. B. „Integralrechnung“ oder „SQL Joins“. Er wird zum Titel der Lernseite.
- **Fach:** bestimmt, welche Bausteine die KI verwenden darf und was nachgeprüft wird (siehe [Fächer](#fächer-und-was-sie-besonderes-können)).
- **Modell:** welche KI dieses Projekt bearbeitet.
- **Probeaufgaben je Thema** (0–5), **Karteikarten** (automatisch oder fixe Anzahl), **Quizfragen je Thema** (0–10), **Erklärstil** (knapp oder ausführlich).

Diese Einstellungen kannst du später im Projekt unter **Einstellungen** ändern.

### 2. Fotos und Dateien hochladen

Du kannst die Dateien ins Fenster ziehen oder auswählen. Fotos und Dateien lassen sich mischen.

| Art | Formate | Was passiert |
|---|---|---|
| Fotos | jpg, png, webp, heic (iPhone) | Die KI schreibt sie ab. Skizzen und Graphen werden ausgeschnitten und erkannt. |
| Dokumente | docx, pptx, pdf, md, txt, html | Der Text wird direkt gelesen, ohne KI. Eingebettete Bilder werden wie Fotos behandelt. |
| Gescannte PDFs | pdf ohne Text | Jede Seite wird wie ein Foto abgeschrieben. |
| Google Docs | im Browser „Speichern unter → Webseite, komplett“ (html) | Wird eingelesen, große Exporte als Seitenbilder. |

Tipps für Fotos: gerade von oben, gutes Licht, eine Seite pro Foto. Danach auf **Transkribieren** klicken.

### 3. Transkripte kontrollieren

Für jede Datei siehst du nebeneinander **Original | Text-Editor | Vorschau**:

- Lies den Text durch und korrigiere Lesefehler. `[?]` markiert Stellen, bei denen die KI unsicher war.
- Formeln stehen als TeX, z. B. `\( x^2 \)`. Die Vorschau zeigt sie gerendert.
- Bei Dateien mit Überschriften gibt es eine **Themenauswahl**. Hake ab, was **nicht** auf die Lernseite soll, z. B. Kapitel, die nicht zur Schularbeit kommen.
- Im Foto kannst du zoomen und verschieben. Erkannte Skizzen sind eingerahmt.
- Wenn alles passt, klickst du auf **Kontrolliert ✓**.

Je genauer das Transkript, desto besser die Lernseite. Die KI erfindet nichts dazu, was im Transkript falsch steht.

#### Nur das Markierte übernehmen

Hast du in deinem Heft oder Buch Stellen hervorgehoben, kannst du aus einem Foto **nur das Markierte** lernen:

- **Was zählt:** mit Textmarker übermalt, unterstrichen, eingekreist oder umrahmt, oder ein Zeichen am Rand (Strich, Klammer, Stern, Rufzeichen, Haken). Ein Zeichen neben einer Aufgabe markiert die ganze Aufgabe. Eine unterstrichene **Überschrift** zählt nicht als Markierung.
- **Beim Transkribieren** schreibt die KI markierte Stellen mit einem Kennzeichen ab. In der Vorschau sind sie farbig hinterlegt. Sind auf dem Foto Markierungen, erscheint im Schritt **Transkripte** ein Hinweis mit dem Schalter **Nur Markiertes verwenden**. Der Schalter ist zuerst aus: dann wird das ganze Foto verwendet, als gäbe es die Markierungen nicht. Du kannst ihn jederzeit umschalten, bis das Foto verarbeitet ist.
- **Zum Korrigieren:** Fehlt eine Markierung oder ist eine falsch, wähle im Textfeld den Text aus und klicke **Markieren**. Steht der Cursor in einer markierten Stelle, nimmt der Knopf die Markierung wieder weg.
- **Alle Fotos auf einmal:** Im Schritt **Generieren** schaltet ein Schalter „Nur Markiertes verwenden“ bei allen kontrollierten Fotos mit Markierungen gleichzeitig um.
- **Der Rest hilft nur der KI:** Das Nicht-Markierte nutzt sie, um das Markierte zu verstehen, macht daraus aber keine eigenen Themen, Aufgaben oder Karten. Willst du später etwas daraus doch haben, schreib es beim **Ergänzen …** dazu.
- **Themenauswahl:** Wählst du einen Abschnitt ab, der die einzige Markierung enthält, bleibt aus diesem Foto nichts übrig. genut sagt dir das vorher und lässt dich nicht ins Leere generieren.
- **Alte Fotos:** Transkripte, die schon vor dieser Funktion entstanden sind, haben keine Kennzeichen. Klicke dort **Neu transkribieren** oder markiere die Stellen selbst mit dem Knopf **Markieren**.

Wie gut die Markierungen erkannt werden, hängt von der KI und vom Foto ab (blasser Textmarker, Schatten). Kontrolliere sie deshalb kurz.

### 4. Generieren

Auf **Generieren** klicken. Die KI erstellt Themen, Erklärungen, Lösungswege, Probeaufgaben, Karteikarten und Quizfragen. Fehlt im Vergleich zu deinen Einstellungen etwas (z. B. nur 3 statt 5 Quizfragen bei einem Thema), fordert das Programm es einmal gezielt nach. Danach prüft das Programm alles nach (siehe [unten](#was-das-programm-nachprüft)). Fehler schickt es zur Korrektur an die KI zurück. Den Fortschritt siehst du live.

### 5. Vorschau und Feinschliff

Die fertige Lernseite erscheint direkt in der Vorschau. Links ist eine Liste aller Elemente:

- **Löschen:** Elemente, die du nicht brauchst.
- **Neu generieren mit Hinweis:** z. B. „ausführlicher“, „mit Zahlenbeispiel“ oder „auf Englisch“.
- **Ergänzen …:** fehlende Themen aus denselben Unterlagen nachgenerieren lassen.
- **JSON bearbeiten:** für Profis. Der Editor prüft deine Änderung, bevor er speichert.
- **Weitere Seiten nachreichen:** im Schritt **Fotos** hochladen, transkribieren, kontrollieren und wieder **Generieren**. Bestehende Inhalte bleiben dabei unverändert, nur das Neue kommt dazu.

Diagramme (UML, ER, Gantt …) werden beim ersten Öffnen der Vorschau gezeichnet und in die Seite eingebaut.

### 6. Herunterladen

Unter **Export → Herunterladen** bekommst du die fertige HTML-Datei. Mehr braucht es nicht: Datei aufs Handy schicken, öffnen, lernen.

### Projekte mit Freunden teilen

Im Schritt **Export** ist beim Herunterladen der Haken **„Zum Importieren für Freunde (mit Projektdaten)“** schon gesetzt. Dein Freund klickt in der Projektliste auf **Projekt importieren** oder zieht die Datei auf die Liste. Es entsteht immer ein neues Projekt, und die prüfbaren Inhalte werden auf seinem Rechner neu geprüft. Die Original-Fotos bleiben bei dir.

Die Datei funktioniert auch ohne genUt als normale Lernseite, du kannst sie also genauso verschicken wie jede andere Lernseite.

### Unterricht mit der Klasse (Lernraum)

Als Lehrperson machst du deinen Laptop für eine Stunde zum Lernraum. Stelle unter **Einstellungen → Unterricht** auf „Unterrichten“ (genUt fragt beim ersten Start danach) und klicke auf der Startseite auf **Unterricht starten**.

- **Beitreten:** Die Klasse kommt mit Link oder QR-Code herein, nur mit Browser und einem Namen. Du kannst den Raum absperren und Personen entfernen.
- **Freigeben:** Lernseiten und Dateien erscheinen live bei allen. Sichtbar ist nur, was du freigibst.
- **Live-Fragen:** Du wählst Quizfragen aus, alle antworten im eigenen Tempo. **Wo hakt die Klasse?** zeigt die schwierigsten Fragen zuerst, nur als Summen ohne Namen. Auf Klick schreibt deine KI dazu eine neue Erklärung und Übungen.
- **Chat:** für alle im Raum. Du kannst löschen, stummschalten und pausieren.
- **Verbinden:** Wer selbst genUt hat, fügt den Link unter **Verbinden** ein und übernimmt Lernseiten in die eigenen Projekte.

Die Verbindung läuft über einen kostenlosen Tunnel von Cloudflare, ohne Konto und ohne Garantie. Das Programm dafür (`cloudflared`, 20 bis 60 MB) lädt genUt beim ersten Unterricht. **Sperrt das Schulnetz den Tunnel** (er braucht Port 7844 nach außen), hilft der Hotspot deines Handys oder **Im selben WLAN starten**. Mit dem Beenden oder dem Schließen von genUt ist der Link tot.

### Formelsammlung als PDF

Öffne das Projekt, wechsle zum Schritt **Formelsammlung**, wähle die gewünschten Formeln aus und klicke auf **PDF erstellen**. Das PDF ist A4, hat zwei Spalten und ist schwarz-weiß; bei jeder Formel kannst du optional die Variablen und eine Erklärung mit ausdrucken lassen. Die dafür nötigen Node-Pakete werden beim Setup mitinstalliert.

---

## Die fertige Lernseite

| Bereich | Inhalt |
|---|---|
| **Start** | Überblick über alle Themen mit Lernfortschritt |
| **Lernen** | Ein Thema nach dem anderen mit Definitionen, Regeln, Formeln, Beispielen, Code, Diagrammen, interaktiven Graphen mit Schiebereglern und typischen Fehlern |
| **Aufgaben** | Aufgaben aus deinen Unterlagen und Probeaufgaben: Lösungsweg Schritt für Schritt aufdecken, Ergebnis vom Programm geprüft |
| **Karten** | Karteikarten zum Umdrehen, „gewusst / nochmal“ |
| **Quiz** | Multiple Choice und Wahr/Falsch mit Erklärung. Falsch beantwortete Fragen kommen am Ende nochmal. |
| **Spickzettel** | Das Wichtigste auf einer Seite, gut zum Ausdrucken |

Dein Fortschritt (gelesen, gewusst, Quiz) wird im Browser gespeichert und überlebt ein Neuladen. Die Seite lädt nichts aus dem Internet nach.

Blöcke mit **KI**-Abzeichen hat die KI ergänzt, alles andere stammt aus deinen Unterlagen. **✓ geprüft** heißt: vom Programm nachgerechnet.

---

## Lernplan

Der Lernplan verteilt die Themen eines Projekts auf die Lerntage bis zu deinem Prüfungstermin, an den Wochentagen, die du wählst. Das Programm rechnet die Verteilung ohne KI aus, und große Themen teilt es dabei an den Grenzen ihrer Einheiten. Erledigtes hakst du im Plan ab, und mit **Neu verteilen** legt das Programm die offenen Themen auf die restlichen Tage.

Den Lernplaner schaltest du in `config.toml` unter `[funktionen]` mit `lernplan = true` ein bzw. mit `lernplan = false` aus.

---

## Heute fällig

**Heute fällig** sammelt die Karteikarten und Vokabeln aus allen Projekten, die heute dran sind. Was du weißt, kommt nach 1, 3, 7, 14 und dann alle 30 Tage wieder, was du nicht weißt, schon morgen. Neue Karten kommen höchstens 20 am Tag dazu. Projekte, die du gerade nicht lernst, wählst du unten auf der Seite ab.

---

## Arbeitsblatt

Im Projekt, Schritt **Arbeitsblatt**: Aufgaben und Quizfragen auswählen, dann **Drucken**. Unter **Gruppen** stellst du ein, ob ein Blatt entsteht oder zwei verschieden gemischte (Gruppe A und B). Zu jedem gibt es ein Lösungsblatt, außer du schaltest **Lösungen mitdrucken** aus. Alles ohne KI. **Neu mischen** ändert die Reihenfolge, sonst bleibt sie gleich.

---

## Mündliche Prüfung

Im Projekt simuliert eine KI eine mündliche Prüfung: Du wählst die Themen per Checkliste, dann stellt dir die KI 3 bis 12 Hauptfragen (Standard 6) und darf pro Frage eine Nachfrage stellen. Am Ende gibt es eine Note von 1 bis 5 mit Begründung, eine Lückenliste mit Links zur Lernseite, und das Ergebnis bleibt im Projekt gespeichert.

Die Prüfung erscheint, sobald irgendeine KI eingerichtet ist (Claude, Gemini, Lokal, ein API-Profil oder ein Abo-Programm). Sie läuft mit der KI, die das Projekt gerade eingestellt hat; stärkere Modelle prüfen besser, ein kleines lokales Modell macht mehr Fehler.

Jeder Schritt der Prüfung ist ein Aufruf der KI: bei Claude und Abo-Programmen zählt er zu deinem Kontingent, bei Gemini zu den Gratis-Anfragen pro Tag und bei einem API-Schlüssel kostet er Geld. Eine Prüfung mit 6 Fragen braucht rund 8 Aufrufe, also setzt du sie gezielt ein.

Antworten kannst du tippen oder mit dem Mikrofon sprechen. Das Mikrofon gibt es nur in Browsern mit Spracherkennung (Chrome, Edge). Dabei schickt der Browser deine Stimme an seinen Hersteller: Chrome an Google, Edge an Microsoft. genUt selbst speichert keine Aufnahme. Vor dem ersten Gebrauch zeigt das Programm dir diesen Hinweis.

**Ein- und ausschalten:** In `config.toml` steht unter `[funktionen]` `pruefung = "auto"`. Mit `true` schaltest du die Prüfung fest ein, mit `false` fest aus.

---

## Fächer und was sie Besonderes können

| Fach | Besonderheiten |
|---|---|
| **Mathematik** | Rechenwege; Ergebnisse von SymPy nachgerechnet; Funktionsgraphen mit Schiebereglern für Parameter |
| **Physik** | wie Mathe, zusätzlich Prüfung von **Zahl und Einheit** (z. B. km/h → m/s) |
| **Chemie** | Reaktionsgleichungen (Atome und Ladungen geprüft); **Strukturformeln** als Valenzstrich- und Skelettformel gezeichnet, mit Summen- und Halbstrukturformel |
| **POS, WMC, DSAI** (Programmieren) | Code mit Zeilen-Erklärungen, Befehle zum Kopieren, Code-Quiz. Code wird *nicht* ausgeführt. |
| **DBI** (Datenbanken) | SQL-Abfragen werden echt ausgeführt (SQLite), das Ergebnis steht als Tabelle daneben; ER-Diagramme |
| **NSCS** (Netzwerke) | Subnetz-Berechnungen geprüft (IPv4 und IPv6); interaktiver Subnetzrechner auf der Seite |
| **Englisch** | Inhalte auf Englisch, Erklärungen auf Deutsch; Vokabeln werden automatisch zu Karteikarten; Lückentexte; Textsorten (z. B. Cover Letter) |
| **Deutsch** | Lückentexte für Grammatik und Rechtschreibung, Textsorten, Literatur (Werk, Epoche, Motive) |
| **Geographie, SYP** | Zeitleisten, Klimadiagramme, Tabellen; Gantt, Projektstrukturplan, UML als Diagramme |
| **Rechnungswesen, Betriebswirtschaft, Volkswirtschaft, Recht, Marketing** (Wirtschaft) | **Buchungssätze** (Soll an Haben) werden nachgerechnet: Die Summe im Soll muss der Summe im Haben gleichen. Kalkulationen als Tabelle mit hervorgehobenem Ergebnis; Gesetze wörtlich mit Paragraf |
| **Latein, Französisch, Spanisch, Italienisch, Russisch** | wie Englisch: Inhalte in der Zielsprache, Erklärungen auf Deutsch |
| **Geschichte, Philosophie, Psychologie, Pädagogik, Biologie, Musik, Bildnerische Erziehung, Ernährung, Tourismus u. a.** | Definitionen, Tabellen, Zeitleisten und Diagramme; genut kennt rund 40 Fächer |
| **Elektrotechnik, Elektronik, Mechanik, Baustatik** | Formeln mit Einheiten (Zahl und Einheit werden geprüft), Schaltpläne und Systeme als Skizzen |
| **Sonstiges** | für alles andere |

Jedes Fach hat auf der Lernseite eine eigene Akzentfarbe.

### Deine Schule und „Meine Fächer“

Beim ersten Start fragt genut kurz nach deiner **Schule** (HTL mit Fachrichtung, HAK, HLW, HLT, BAfEP, AHS-Unter- oder Oberstufe, Mittelschule oder „Andere Schule“) und schlägt die passenden Fächer vor. Du kannst jedes Fach an- oder abhaken oder den Dialog mit „Später“ überspringen. In „Neues Projekt“ erscheinen nur die Fächer, die du gewählt hast.

Später änderst du alles unter **Einstellungen → Meine Fächer**: Fächer entfernen und wieder anzeigen, die Vorauswahl der Schule zurückholen oder auf den Standard zurücksetzen. Ein Fach mit Projekten wird nur ausgeblendet, die Projekte bleiben unverändert sichtbar und bearbeitbar.

**Eigenes Fach:** Fehlt dein Fach, legst du dort ein eigenes an (Name, Kurzname und ein Profil, das bestimmt, welche Bausteine und Prüfungen es bekommt, zum Beispiel „Wirtschaft“ oder „Wissen“). Ein eigenes Fach kannst du nur löschen, solange es keine Projekte hat.

---

## Zwischen den KIs umschalten

Oben rechts im Tool ist der **KI-Schalter**, z. B. **Claude | Gemini**:

- **Auf der Projektübersicht** legt er fest, welche KI neue Projekte bekommen.
- **In einem Projekt** stellt er zusätzlich die KI dieses Projekts um.

Der Schalter zeigt immer alle drei KIs, dazu **Weitere Anbieter** mit einem Auswahlfeld für deine eingerichteten API-Profile und Abo-Programme (am Handy kurz „Weitere“; Abo-Programme stehen mit „(Abo)“ da, fehlt das Programm, steht „(Programm fehlt)“ dabei). Eingerichtete sind normal anklickbar. Nicht eingerichtete sind grau mit einem „+“, und darauf klickst du, um sie nachträglich einzurichten. Eine KI mit Problem (z. B. ungültiger Schlüssel, Ollama läuft nicht) ist gelb markiert und nennt die Ursache. Die Liste steht in `config.toml` unter `[modell] auswahl`. Damit Gemini funktioniert, braucht es den Schlüssel in der `.env`, damit Claude funktioniert, die angemeldete Claude-CLI. Eine Verbindung testen kannst du unter **Einstellungen → Verbindung testen**.

---

## Einstellungen, Farben und Hilfe

Oben rechts im Menü steht **Einstellungen**. Es gibt vier Bereiche:

- **KI:** Welche KIs bereit sind, ein Test pro KI, welche im KI-Schalter als Knopf erscheinen (anheften) und deine API- und Abo-Profile.
- **Aussehen:** Farbschema und Modus (hell, dunkel oder automatisch) der App, Schriftgröße und das Standard-Farbschema neuer Lernseiten.
- **Standards:** Die Werte, mit denen neue Projekte starten (Probeaufgaben, Karteikarten, Quizfragen, Erklärstil, Korrekturrunden, Farbschema der Lernseite). Bestehende Projekte änderst du in ihren eigenen Einstellungen.
- **Unterricht:** Ob du genUt zum Lernen oder zum Unterrichten benutzt, dazu die eigene Adresse für den Lernraum.
- **Daten, Module und Info:** Wo deine Projekte liegen, welche Zusatzmodule (Lernplan, Projekt-Austausch, mündliche Prüfung) eingeschaltet sind, wie früh genut bei langen Vorgängen nachfragt, Version und Pfad der Konfigurationsdatei.

**Jede Änderung gilt sofort** und wird gespeichert, ohne Neustart (nur der **Port** braucht einen Neustart von genut). Die Datei `config.toml` kannst du weiterhin von Hand bearbeiten; genut liest sie bei einer Änderung neu und behält bei einem Tippfehler den letzten gültigen Stand.

**Farben:** Es gibt sieben Farbschemata (Terrakotta, Ozean, Wald, Lavendel, Graphit, Hoher Kontrast und „Nach Fach“). Sie gelten für die App und für die Lernseiten. Jede Lernseite hat oben einen **Umschalter** für die Farben; deine Wahl merkt sich die Seite auf deinem Gerät, auch offline. Welches Schema eine Lernseite beim ersten Öffnen hat, stellst du pro Projekt ein oder für alle unter **Aussehen**. Schon gebaute Seiten ändern sich erst nach **Lernseiten neu bauen …** (ohne KI, dauert wenige Sekunden pro Projekt). Diagramme folgen dem Schema mit.

**Hilfe:** Wo ein **?** steht, erklärt ein kurzer Text das Feld oder den Knopf. Leere Ansichten sagen dir, was als Nächstes zu tun ist.

**Hinweise und Tour:** Beim ersten Start zeigt genut einen Hinweis zu Daten, Fehlern der KI und Haftung („Verstanden“), danach eine kurze **Tour** mit fünf Schritten (überspringbar). Vor dem ersten Auftrag mit einer neuen KI erscheint ein Hinweis zu dieser KI. Beides lässt sich unter Einstellungen → Daten, Module und Info wieder öffnen („Hinweise nochmal lesen“, „Tour starten“).

---

## Was das Programm nachprüft

Die KI liefert nur Daten. Die Seite selbst baut ein normales Programm nach festen Vorlagen. Bevor etwas auf der Seite landet, wird es geprüft:

- **Mathe:** SymPy rechnet Ergebnisse, Gleichungslösungen und Integrale nach. Graphen müssen im ganzen Bereich definiert sein, und jeder Schieberegler muss die Kurve wirklich verändern.
- **Physik:** Zahl *und* Einheit müssen stimmen.
- **Chemie:** Reaktionsgleichungen müssen ausgeglichen sein (Atome und Ladung). Summen- und Halbstrukturformel müssen zum gezeichneten Molekül passen.
- **SQL:** Jede Abfrage wird in einer Test-Datenbank ausgeführt.
- **Subnetze:** Netz- und Broadcastadresse, Hosts und Maske werden nachgerechnet.
- **Überall:** Formeln müssen fehlerfrei rendern, und Quizfragen müssen beantwortbar sein.

Was falsch ist, geht automatisch zur Korrektur zurück an die KI. Bleibt etwas falsch, steht auf der Seite deutlich **„⚠ Konnte nicht bestätigt werden – bitte selbst nachrechnen“**. Der Prüfer läuft in einem abgeschotteten Prozess mit Zeitlimit.

Trotzdem gilt: Die KI kann sich bei Erklärungen irren. Lies die Seite durch, bevor du für eine Schularbeit darauf vertraust.

---

## genut entfernen

Du kannst genUt jederzeit wieder entfernen. Es wird nur entfernt, was zu genUt gehört, auch die Einträge „genUt“ in Startmenü, App-Suche, „Programme“ und auf dem Desktop. **Claude, Ollama (samt Modellen), uv, Python und Git bleiben**, auch wenn das Setup sie installiert hat, denn andere Programme können sie ebenfalls nutzen. Am Ende steht ein Bericht mit den Orten und mit Anleitungen, wie du sie selbst entfernst.

- **Mit dem Knopf:** In genUt unter **Einstellungen → Daten, Module und Info → genut deinstallieren**. Ein Dialog fragt, ob du deine Projekte vorher als Zip sichern willst (Fortschritt sichtbar) und ob sie bleiben oder gelöscht werden. Danach beendet sich genUt, und der Bericht liegt auf deinem Schreibtisch (`genut-entfernt-<Datum>.txt`).
- **Mit dem Skript** (geht auch, wenn genUt nicht mehr startet): unter Windows `deinstallieren.bat` doppelklicken, unter macOS und Linux im genUt-Ordner `./deinstallieren.sh` eingeben (Mac-App: `bash ~/Applications/genUt.app/Contents/Resources/genut/deinstallieren.sh`). Das Skript fragt alles im Terminal. Ohne Terminal brauchst du die Schalter `--ja`, `--projekte behalten|loeschen` und `--zip <Ordner>` oder `--kein-zip` (`./deinstallieren.sh --hilfe`).

**Deine Projekte** bleiben standardmäßig an Ort und Stelle (im Ordner `projekte`, mit einer `LIESMICH.txt`). Wählst du das Zip, liegt es als `genut-Projekte-<Datum>.zip` auf dem Schreibtisch. **Wiederherstellen:** genUt neu installieren und den Zip-Inhalt (den Ordner `genut-Projekte`) in den Ordner `projekte` entpacken. Gelöscht wird erst, wenn das Zip geprüft ist.

**Git-Arbeitsordner:** Ist der genUt-Ordner ein Git-Arbeitsordner (du hast ihn mit `git clone` geholt und arbeitest daran), verweigern Knopf und Skript das Entfernen. Lösche den Ordner dann selbst und sichere vorher `projekte/`.

---

## Datenschutz

- genUt läuft **auf deinem Computer**. Projekte liegen im Ordner `projekte/`.
- Protokolle der KI-Aufrufe (für die Fehlersuche) bleiben 30 Tage im Projektordner und werden dann automatisch gelöscht.
- Bei **Claude** und **Gemini** werden deine Fotos und Texte zur Verarbeitung an Anthropic bzw. Google geschickt. Lade nichts hoch, was du dort nicht haben willst (z. B. Fotos mit Namen von Mitschülern).
- Bei **Weitere Anbieter (API)** gehen Fotos und Texte an den Anbieter, den du gewählt hast. Dein API-Schlüssel steht nur in der Datei `.env` auf deinem Computer.
- Bei **Weitere Anbieter mit Abo-Programm** (Codex, Grok, Vibe) gehen Fotos und Texte an den Anbieter des Abos. genUt speichert dafür nichts: die Anmeldung liegt beim Programm.
- Bei **Lokal** (und bei LM Studio) verlässt nichts deinen Computer.
- Einmal am Tag fragt genUt bei GitHub nach einer neuen Version (abschaltbar). Dabei wird nichts über dich mitgeschickt außer der Anfrage selbst.
- Im **Lernraum** stehen Namen, Chat und einzelne Antworten nur im Arbeitsspeicher und sind nach dem Unterricht weg. Gespeichert wird allein die Auswertung ohne Namen. Die Verbindung läuft über Cloudflare, das technisch mitlesen kann. Im selben WLAN geht es ohne Cloudflare, aber unverschlüsselt.
- Die fertige Lernseite enthält keine Tracker und lädt nichts nach.

---

## Häufige Probleme

| Problem | Lösung |
|---|---|
| `claude: command not found` | Claude Code installieren und einmal `claude` im Terminal starten und anmelden. |
| „Kein Gemini-Schlüssel“ | `.env` im genUt-Ordner anlegen mit `GEMINI_API_KEY=…` und den Server neu starten. |
| „Gemini ist gerade überlastet“ | Ein paar Minuten warten oder oben auf Claude umschalten. genUt probiert schon von selbst andere Gemini-Modelle. |
| „Tageslimit … erreicht“ | Das Gratis-Kontingent für heute ist aufgebraucht. Morgen geht es wieder, oder du nutzt bis dahin eine andere KI. |
| „Ollama nicht erreichbar“ | Ollama starten (`ollama serve`) und prüfen, ob das Modell da ist (`ollama list`). |
| Setup bricht ab | Die letzten Zeilen der Fehlermeldung lesen. Das ausführliche Protokoll steht in `.werkzeuge/pip.log`. |
| genUt startet nicht | Mit `start.bat` bzw. `./start.sh` starten, dann siehst du die Meldungen. Das Protokoll des Fensters steht in `.werkzeuge/fenster/server.log`. |
| Port 8765 belegt | In `config.toml` unter `[server]` einen anderen `port` eintragen. |
| „Dein Netz lässt den Tunnel vermutlich nicht durch“ | Das Netz sperrt den Weg für den Lernraum. Laptop mit dem Handy-Hotspot verbinden oder **Im selben WLAN starten**. |
| Diagramm zeigt nur Text | Projekt einmal im Tool unter **Vorschau** öffnen, dann wird es gezeichnet und gespeichert. |
| Transkript schlecht | Besseres Foto (Licht, gerade, scharf) oder Text im Editor korrigieren und **Neu transkribieren**. |

---

## Für Entwickler

```bash
.venv/bin/pip install -e '.[dev]'          # zusätzlich pytest, playwright, jsonschema
npm ci                                     # nur nötig, wenn du node/paket/ neu baust
.venv/bin/python -m pytest -q              # alle Tests (Browser-Tests brauchen Chrome/Chromium)
```

Befehle:

```bash
python -m genut serve                                   # Web-Oberfläche, der Link zum Öffnen steht im Terminal
python -m genut neu "Titel" foto1.jpg foto2.heic        # Projekt im Terminal anlegen
python -m genut run <slug>                              # ganze Pipeline ohne Kontrolle (zum Testen)
python -m genut render tests/fixtures/integral x.html   # Beispiel-Dokument ohne KI rendern
```

Aufbau:

| Ordner | Inhalt |
|---|---|
| `genut/pipeline.py` | Ablauf: Einlesen → Transkribieren → Anreichern → Prüfen → Korrigieren → Bauen |
| `genut/schema.py` | Datenmodell der Lernseite (Pydantic) und das JSON-Schema für die KI |
| `genut/faecher.py` | Fächer, Profile, erlaubte Bausteine und Prüfarten |
| `genut/pruefer/` | Nachprüfung (SymPy, Einheiten, Chemie, SQL, Subnetze) im abgeschotteten Arbeiterprozess |
| `genut/modelle/` | Anbindung der KIs: `claude_code.py`, `gemini.py`, `ollama.py` |
| `genut/render/` | Vorlagen, CSS/JS der Lernseite, Strukturformeln (RDKit) |
| `genut/prompts/` | Anweisungen an die KI |
| `node/` | MathJax-Vorberechnung (Formeln werden offline in SVG umgewandelt); `node/paket/` ist aus den npm-Paketen gebaut |
| `ui/` | Web-Oberfläche des Tools |
| `versionen/` | Vorlage für `config.toml` (`genut.toml`) |
| `setup.sh`, `setup.ps1`, `setup.bat` | Einrichtung für macOS/Linux und Windows |

---

## Lizenz

[MIT](LICENSE): Du darfst genUt frei benutzen, verändern und weitergeben, auch in veränderter Form, solange der Lizenzhinweis dabei bleibt. Es gibt keine Gewährleistung.

Die mitgelieferte Schrift DejaVu Sans (samt Mono) steht unter einer freien Lizenz (Bitstream-Vera-Lizenz): [`genut/render/assets/fonts/LICENSE-DejaVu.txt`](genut/render/assets/fonts/LICENSE-DejaVu.txt). Die Überschriften nutzen Source Serif 4 unter der SIL Open Font License: [`genut/render/assets/fonts/OFL-LICENSE.txt`](genut/render/assets/fonts/OFL-LICENSE.txt).

Die Tour nutzt [driver.js](https://driverjs.com) (MIT, Kamran Ahmed): Datei und Lizenztext liegen unverändert unter [`ui/vendor/driver/`](ui/vendor/driver/LICENSE). Das App-Fenster baut die Liste der Browser-Orte und die Startschalter nach [flaskwebgui](https://github.com/ClimenteA/flaskwebgui) (MIT) nach, ohne Code zu übernehmen. Die Farben der Schemata Ozean, Wald, Lavendel und Graphit stammen aus [Radix Colors](https://github.com/radix-ui/colors) (MIT, WorkOS); die Werte stehen in [`genut/farbschemata.py`](genut/farbschemata.py).
