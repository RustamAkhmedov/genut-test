// gen_Ut – Hilfe-Symbole („?“) und leere Ansichten (Feature 010, contracts/ui.md, research R9).
// Alle Hilfetexte der App stehen hier an einer Stelle. Texte: höchstens 3 Sätze, 300 Zeichen, du-Form, ohne Fachwörter.
// Module ergänzen eigene Texte über `hilfeErgaenzen` (Präfix = Modulname, z. B. `lernplan.…`).
import { t } from './sprache.js?v=20';

export const HILFE = {
  // ---- Einstellungsseite (Kennung = `einst.<abschnitt.schluessel>` aus dem Register in genut/einstellungen.py)
  'einst.modell.standard': t('Diese KI nutzt genUt für neue Projekte. Pro Projekt kannst du sie oben in der KI-Auswahl ändern.'),
  'einst.modell.auswahl': t('Diese KIs stehen oben in der KI-Auswahl. Mindestens eine bleibt immer sichtbar.'),
  'einst.aussehen.schema': t('Die Farben der App. Sie gelten sofort und ändern nicht, wie deine fertigen Lernseiten aussehen.'),
  'einst.aussehen.modus': t('Hell, dunkel oder so, wie es dein Gerät eingestellt hat.'),
  'einst.aussehen.schrift': t('Macht die Schrift in der App größer. Das hilft auf kleinen Bildschirmen oder wenn du schlecht liest.'),
  'einst.aussehen.lernseiten': t('Mit diesen Farben starten neue Lernseiten, solange ein Projekt kein eigenes Farbschema hat. Auf der Seite selbst kannst du immer umschalten.'),
  'einst.standards.quiz_pro_thema': t('So viele Quizfragen schreibt die KI zu jedem Thema. 0 heißt: keine Quizfragen. Gilt nur für neue Projekte.'),
  'einst.standards.karten': t('So viele Karteikarten legt die KI je Thema an. Bei „automatisch“ entscheidet sie nach dem Umfang des Themas. Gilt nur für neue Projekte.'),
  'einst.standards.probeaufgaben_pro_thema': t('So viele Probeaufgaben mit Lösungsweg entstehen zu jedem Thema. Gilt nur für neue Projekte.'),
  'einst.standards.erklaerstil': t('Knapp hält die Erklärungen kurz, ausführlich erklärt Schritt für Schritt. Gilt nur für neue Projekte.'),
  'einst.standards.max_korrekturrunden': t('Findet genUt einen Fehler, darf die KI ihn so oft verbessern. Mehr Runden dauern länger. Gilt nur für neue Projekte.'),
  'einst.standards.farbschema': t('Mit diesen Farben startet die Lernseite neuer Projekte. „Wie unter Aussehen“ übernimmt die Farben, die du dort für Lernseiten gewählt hast.'),
  'einst.app.sprache': t('In dieser Sprache zeigt genUt Knöpfe und Texte. Deine Projekte behalten ihre eigene Sprache.'),
  'einst.app.rolle': t('Beim Unterrichten steht auf der Startseite „Unterricht starten“, beim Lernen „Verbinden“ für den Unterricht deiner Lehrperson. Die Karte „Eigene Adresse“ gibt es nur beim Unterrichten.'),
  'einst.funktionen.lernplan': t('Der Lernplan hilft dir, vor einer Schularbeit Tage und Themen einzuteilen. Ausgeschaltet verschwindet er aus dem Menü.'),
  'einst.funktionen.wiederholung': t('„Heute fällig“ sammelt die Karteikarten aller Projekte, die heute dran sind. Ausgeschaltet verschwindet die Seite aus dem Menü, dein Lernstand bleibt.'),
  'einst.funktionen.arbeitsblatt': t('Damit druckst du aus Aufgaben und Quizfragen ein Arbeitsblatt mit Lösungen, für eine Gruppe oder verschieden gemischt für zwei. Ausgeschaltet verschwindet der Schritt aus den Projekten.'),
  'einst.funktionen.austausch': t('Damit teilst du Projekte mit anderen und holst ihre Projekte zu dir. Ausgeschaltet verschwindet der Menüpunkt.'),
  'einst.funktionen.pruefung': t('Bei der mündlichen Prüfung stellt dir die KI Fragen zu deinem Thema. „Automatisch“ schaltet sie ein, sobald eine KI bereit ist.'),
  'einst.vorgaenge.geduld': t('Dauert etwas länger als üblich, fragt genUt, ob du weiter warten willst. Hier bestimmst du, wie früh diese Frage kommt.'),
  'einst.aktualisierung.pruefen': t('genUt fragt einmal am Tag bei GitHub nach, ob es eine neue Version gibt, und zeigt dir dann den Weg zur Download-Seite. Von selbst installiert wird nichts.'),
  'einst.server.port': t('Die Nummer in der Adresse, unter der genUt im Browser läuft. Ändere sie nur, wenn ein anderes Programm sie schon benutzt. Sie gilt erst nach einem Neustart. Öffne genUt immer über das Symbol, ein Lesezeichen auf die Adresse geht nicht.'),
  'einst.pages.aktiv': t('Veröffentlicht fertige Lernseiten auf GitHub Pages. Gibt es nur in der privaten Version.'),
  'einst.pages.repo_pfad': t('Der Ordner auf deinem Rechner, in dem das GitHub-Repository für die Seiten liegt.'),
  'einst.pages.basis_url': t('Die Internetadresse, unter der die veröffentlichten Seiten erreichbar sind. Sie beginnt mit https://.'),

  // ---- Felder der Dialoge „Neues Projekt“ und „Projekt-Einstellungen“
  'feld.name': t('Der Name des Projekts, zum Beispiel das Thema oder das Kapitel. Du kannst ihn später ändern, die Lernseite heißt dann auch so.'),
  'feld.fach': t('Das Fach bestimmt, welche Bausteine und Prüfungen die KI nutzt, zum Beispiel Rechnungen in Mathematik.'),
  'feld.modell': t('Diese KI liest die Fotos und schreibt die Lernseite. Du kannst sie pro Projekt wechseln.'),
  'feld.gruppe': t('Mit Gruppen ordnest du deine Projekte, zum Beispiel nach Schuljahr oder Schularbeit.'),
  'feld.probeaufgaben': t('So viele Probeaufgaben mit Lösungsweg entstehen zu jedem Thema.'),
  'feld.karten': t('So viele Karteikarten legt die KI je Thema an. Bei „automatisch“ entscheidet sie nach dem Umfang des Themas.'),
  'feld.quiz': t('So viele Quizfragen schreibt die KI zu jedem Thema. 0 heißt: keine Quizfragen.'),
  'feld.erklaerstil': t('Knapp hält die Erklärungen kurz, ausführlich erklärt Schritt für Schritt.'),
  'feld.sprache': t('In dieser Sprache schreibt die KI die Lernseite, auch wenn deine Fotos in einer anderen Sprache sind. In Sprachfächern bleiben Vokabeln und Beispiele in der Zielsprache.'),
  'feld.korrekturrunden': t('Findet genUt einen Fehler, darf die KI ihn so oft verbessern. Mehr Runden dauern länger.'),
  'feld.farbschema': t('Mit diesen Farben startet die Lernseite dieses Projekts. Auf der Seite selbst kannst du immer umschalten. „Wie Standard“ folgt deiner Einstellung.'),

  'feld.seiten': t('Schreib Seiten wie beim Drucken, zum Beispiel 1–20, 45. Hakst du oben Kapitel an, füllt sich das Feld von selbst.'),
  'feld.pdfs': t('genUt behält deine PDFs in diesem Projekt, damit du später weitere Seiten holen kannst. Sie kommen nie in eine Lernseite, einen Export oder den Unterricht. Mit ✕ löschst du nur die PDF.'),

  // ---- Knöpfe
  'knopf.transkribieren': t('Die KI liest deine Fotos ab und schreibt den Text auf. Danach kontrollierst du ihn.'),
  'knopf.generieren': t('Die KI baut aus deinen kontrollierten Transkripten die Lernseite mit Erklärungen, Aufgaben und Quiz. Das kann einige Minuten dauern.'),
  'knopf.neu_erzeugen': t('Baut die ganze Lernseite noch einmal von vorn, zum Beispiel wenn du einen Text verbessert hast. Dafür fragt genUt die KI neu.'),
  'knopf.pruefen_bauen': t('genUt prüft noch einmal alles, was es selbst nachrechnen kann, und baut die Seite neu. Die KI wird dabei nicht gefragt.'),
  'knopf.ergaenzen': t('Beschreibe, was fehlt oder was neue Fotos enthalten. Die KI ergänzt nur und ändert nichts Bestehendes.'),
  'knopf.element_neu': t('Die KI schreibt genau dieses Element neu. Du kannst einen Hinweis mitgeben, was besser werden soll.'),
  'knopf.markieren': t('Wähle Text im Transkript aus und drück ‚Markieren‘, um ihn als markiert zu kennzeichnen. Steht der Cursor in einer markierten Stelle, entfernt der Knopf die Markierung. Du kannst auch selbst <mark> und </mark> tippen.'),
  'feld.nur_markiert': t('Ist das an, wird aus diesem Foto nur das Markierte zur Lernseite. Der Rest hilft der KI nur beim Verstehen. Fehlt eine Markierung, wähl den Text aus und drück ‚Markieren‘.'),
  'feld.nur_markiert_alle': t('Schaltet ‚Nur Markiertes verwenden‘ bei allen kontrollierten Fotos mit Markierungen ein oder aus. Einzelne Fotos änderst du im Schritt Transkripte.'),
  'knopf.formelsammlung': t('Macht aus allen Formeln deiner Lernseite ein PDF zum Ausdrucken.'),
  'knopf.export': t('Speichert deine Lernseite als eine einzige Datei, die du verschicken und ohne Internet öffnen kannst.'),
  'ki.schalter': t('Hier wählst du, welche KI deine Fotos liest und die Lernseite schreibt. Du siehst, welche bereit sind.'),

  // ---- Leere Ansichten (Titel und Text)
  'leer.projekte.titel': t('Noch keine Projekte'),
  'leer.projekte': t('Lege ein Projekt an, lade Fotos deiner Mitschrift hoch, und genUt macht daraus eine Lernseite.'),
  'leer.fotos.titel': t('Noch keine Fotos'),
  'leer.fotos': t('Lade Fotos (JPG, PNG, HEIC) oder Dateien (PDF, Word, Text) hoch. Danach liest die KI sie ab.'),
  'leer.transkripte.titel': t('Noch keine Transkripte'),
  'leer.transkripte': t('Lies zuerst die Fotos ein (Schritt Fotos, dann Transkribieren).'),
  'leer.generieren.titel': t('Noch nichts zum Generieren'),
  'leer.generieren': t('Kontrolliere mindestens ein Transkript und setze es auf „kontrolliert“.'),
  'leer.vorschau.titel': t('Noch keine Lernseite'),
  'leer.vorschau': t('Noch keine Lernseite. Starte im Schritt Generieren.'),
  'leer.export.titel': t('Noch keine Lernseite'),
  'leer.export': t('Noch keine Lernseite. Starte im Schritt Generieren.'),
  'leer.formelsammlung.titel': t('Noch keine Formeln'),
  'leer.formelsammlung': t('In dieser Lernseite gibt es noch keine Formeln.'),
};

/** Module ergänzen ihre Texte (`texte = {'lernplan.feld.datum': '…'}`). Bestehende Kennungen werden nicht überschrieben. */
export function hilfeErgaenzen(texte) {
  for (const [kennung, text] of Object.entries(texte || {})) {
    if (typeof text !== 'string') continue;
    if (kennung in HILFE) { console.error(`Hilfe: Kennung ${kennung} gibt es schon`); continue; }
    HILFE[kennung] = text;
  }
}

let zaehler = 0;

/** Name des Feldes für die Bildschirmleser-Beschriftung: der eigene Text des nächsten `label` (ohne Unterelemente). */
function feldName(marker) {
  if (marker.dataset.name) return marker.dataset.name;
  const label = marker.closest('.feld-kopf') || marker.closest('label');
  if (label) {
    const text = Array.from(label.childNodes).filter(n => n.nodeType === 3).map(n => n.textContent).join(' ').trim();
    if (text) return text;
  }
  return 'diese Stelle';
}

/** Ein Hilfe-Symbol: Knopf „?“ plus Textfeld (Toggletip). Unbekannte Kennung: Fehler in der Konsole, kein Knopf. */
export function hilfeKnopf(kennung, feldname = '') {
  if (!(kennung in HILFE)) { console.error(`Hilfe: unbekannte Kennung ${kennung}`); return null; }
  const id = `h-${++zaehler}`;
  const huelle = document.createElement('span');
  huelle.className = 'hilfe';
  huelle.dataset.hilfe = kennung;
  const knopf = document.createElement('button');
  knopf.type = 'button'; knopf.className = 'hilfe-q'; knopf.textContent = '?';
  knopf.setAttribute('aria-expanded', 'false'); knopf.setAttribute('aria-controls', id);
  knopf.setAttribute('aria-label', feldname ? t('Hilfe: {feld}', { feld: feldname }) : t('Hilfe: diese Stelle'));
  const text = document.createElement('span');
  text.id = id; text.className = 'hilfe-text'; text.setAttribute('role', 'status'); text.hidden = true;
  knopf.addEventListener('click', (ev) => {
    ev.preventDefault(); ev.stopPropagation();   // im Label: kein Klick auf das Feld
    const offen = knopf.getAttribute('aria-expanded') === 'true';
    hilfeSchliessen();
    if (!offen) {
      text.textContent = HILFE[kennung];        // erst beim Öffnen setzen, damit Bildschirmleser den Text ansagen
      text.hidden = false; knopf.setAttribute('aria-expanded', 'true');
    }
  });
  huelle.append(knopf, text);
  return huelle;
}

/** Ersetzt jeden leeren Platzhalter `<span data-hilfe="kennung"></span>` unterhalb von `wurzel` durch das Symbol. */
export function hilfeEinsetzen(wurzel = document) {
  for (const marker of wurzel.querySelectorAll('[data-hilfe]')) {
    if (marker.querySelector('.hilfe-q') || marker.classList.contains('hilfe')) continue;
    const symbol = hilfeKnopf(marker.dataset.hilfe, feldName(marker));
    if (symbol) marker.replaceWith(symbol);
    else marker.removeAttribute('data-hilfe');   // sonst würde jeder Durchlauf den Fehler wiederholen
  }
}

/** Alle offenen Hilfetexte schließen (Text leeren, damit der nächste Aufruf wieder angesagt wird). */
export function hilfeSchliessen() {
  for (const knopf of document.querySelectorAll('.hilfe-q[aria-expanded="true"]')) {
    knopf.setAttribute('aria-expanded', 'false');
    const text = document.getElementById(knopf.getAttribute('aria-controls'));
    if (text) { text.hidden = true; text.textContent = ''; }
  }
}

document.addEventListener('click', (ev) => {
  if (!ev.target.closest || !ev.target.closest('.hilfe')) hilfeSchliessen();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key !== 'Escape') return;
  const offen = document.querySelector('.hilfe-q[aria-expanded="true"]');
  if (!offen) return;
  hilfeSchliessen(); offen.focus();
  ev.preventDefault(); ev.stopPropagation();   // schließt nur die Hilfe, nicht auch einen Dialog darunter
}, true);

/** Einheitliche leere Ansicht: Titel, Text und optional ein oder zwei Knöpfe. Alle Texte als `textContent`. */
export function leer({ titel, text, aktion = null, zweite = null }) {
  const el = document.createElement('div');
  el.className = 'leer';
  const h = document.createElement('h2'); h.textContent = titel;
  const p = document.createElement('p'); p.textContent = text;
  el.append(h, p);
  const knopf = (a, klasse) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = klasse; b.textContent = a.text;
    b.addEventListener('click', a.klick);
    return b;
  };
  if (zweite) {
    const reihe = document.createElement('div');
    reihe.className = 'reihe'; reihe.append(knopf(aktion, 'btn primary'), knopf(zweite, 'btn'));
    el.append(reihe);
  } else if (aktion) el.append(knopf(aktion, 'btn primary'));
  return el;
}
