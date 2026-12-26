// gen_Ut – Hilfe-Symbole („?“) und leere Ansichten (Feature 010, contracts/ui.md, research R9).
// Alle Hilfetexte der App stehen hier an einer Stelle. Texte: höchstens 3 Sätze, 300 Zeichen, du-Form, ohne Fachwörter.
// Module ergänzen eigene Texte über `hilfeErgaenzen` (Präfix = Modulname, z. B. `lernplan.…`).

export const HILFE = {
  // ---- Einstellungsseite (Kennung = `einst.<abschnitt.schluessel>` aus dem Register in genut/einstellungen.py)
  'einst.modell.standard': 'Diese KI nutzt genUt für neue Projekte. Pro Projekt kannst du sie oben im KI-Schalter ändern.',
  'einst.modell.auswahl': 'Diese KIs erscheinen oben im Schalter als Knöpfe. Mindestens eine bleibt immer sichtbar.',
  'einst.aussehen.schema': 'Die Farben der App. Sie gelten sofort und ändern nicht, wie deine fertigen Lernseiten aussehen.',
  'einst.aussehen.modus': 'Hell, dunkel oder so, wie es dein Gerät eingestellt hat.',
  'einst.aussehen.schrift': 'Macht die Schrift in der App größer. Das hilft auf kleinen Bildschirmen oder wenn du schlecht liest.',
  'einst.aussehen.lernseiten': 'Mit diesen Farben starten neue Lernseiten, solange ein Projekt kein eigenes Farbschema hat. Auf der Seite selbst kannst du immer umschalten.',
  'einst.standards.quiz_pro_thema': 'So viele Quizfragen schreibt die KI zu jedem Thema. 0 heißt: keine Quizfragen. Gilt nur für neue Projekte.',
  'einst.standards.karten': 'So viele Karteikarten legt die KI je Thema an. Bei „automatisch“ entscheidet sie nach dem Umfang des Themas. Gilt nur für neue Projekte.',
  'einst.standards.probeaufgaben_pro_thema': 'So viele Probeaufgaben mit Lösungsweg entstehen zu jedem Thema. Gilt nur für neue Projekte.',
  'einst.standards.erklaerstil': 'Knapp hält die Erklärungen kurz, ausführlich erklärt Schritt für Schritt. Gilt nur für neue Projekte.',
  'einst.standards.max_korrekturrunden': 'Findet genUt einen Fehler, darf die KI ihn so oft verbessern. Mehr Runden dauern länger. Gilt nur für neue Projekte.',
  'einst.standards.farbschema': 'Mit diesen Farben startet die Lernseite neuer Projekte. „Wie Standard“ folgt der Einstellung unter Aussehen.',
  'einst.app.rolle': 'Beim Unterrichten steht auf der Startseite „Unterricht starten“, beim Lernen „Verbinden“ für den Unterricht deiner Lehrperson. Sonst ändert sich nichts.',
  'einst.funktionen.lernplan': 'Der Lernplan hilft dir, vor einer Schularbeit Tage und Themen einzuteilen. Ausgeschaltet verschwindet er aus dem Menü.',
  'einst.funktionen.austausch': 'Damit teilst du Projekte mit anderen und holst ihre Projekte zu dir. Ausgeschaltet verschwindet der Menüpunkt.',
  'einst.funktionen.pruefung': 'Bei der mündlichen Prüfung stellt dir die KI Fragen zu deinem Thema. „Automatisch“ schaltet sie ein, sobald eine KI bereit ist.',
  'einst.vorgaenge.geduld': 'Dauert etwas länger als üblich, fragt genUt, ob du weiter warten willst. Hier bestimmst du, wie früh diese Frage kommt.',
  'einst.aktualisierung.pruefen': 'genUt fragt einmal am Tag bei GitHub nach, ob es eine neue Version gibt, und zeigt dir dann den Weg zur Download-Seite. Von selbst installiert wird nichts.',
  'einst.server.port': 'Die Nummer in der Adresse, unter der genUt im Browser läuft. Ändere sie nur, wenn ein anderes Programm sie schon benutzt. Sie gilt erst nach einem Neustart.',
  'einst.pages.aktiv': 'Veröffentlicht fertige Lernseiten auf GitHub Pages. Gibt es nur in der privaten Version.',
  'einst.pages.repo_pfad': 'Der Ordner auf deinem Rechner, in dem das GitHub-Repository für die Seiten liegt.',
  'einst.pages.basis_url': 'Die Internetadresse, unter der die veröffentlichten Seiten erreichbar sind. Sie beginnt mit https://.',

  // ---- Felder der Dialoge „Neues Projekt“ und „Projekt-Einstellungen“
  'feld.name': 'Der Name des Projekts, zum Beispiel das Thema oder das Kapitel. Du kannst ihn später ändern, die Lernseite heißt dann auch so.',
  'feld.fach': 'Das Fach bestimmt, welche Bausteine und Prüfungen die KI nutzt, zum Beispiel Rechnungen in Mathematik.',
  'feld.modell': 'Diese KI liest die Fotos und schreibt die Lernseite. Du kannst sie pro Projekt wechseln.',
  'feld.gruppe': 'Mit Gruppen ordnest du deine Projekte, zum Beispiel nach Schuljahr oder Schularbeit.',
  'feld.probeaufgaben': 'So viele Probeaufgaben mit Lösungsweg entstehen zu jedem Thema.',
  'feld.karten': 'So viele Karteikarten legt die KI je Thema an. Bei „automatisch“ entscheidet sie nach dem Umfang des Themas.',
  'feld.quiz': 'So viele Quizfragen schreibt die KI zu jedem Thema. 0 heißt: keine Quizfragen.',
  'feld.erklaerstil': 'Knapp hält die Erklärungen kurz, ausführlich erklärt Schritt für Schritt.',
  'feld.korrekturrunden': 'Findet genUt einen Fehler, darf die KI ihn so oft verbessern. Mehr Runden dauern länger.',
  'feld.farbschema': 'Mit diesen Farben startet die Lernseite dieses Projekts. Auf der Seite selbst kannst du immer umschalten. „Wie Standard“ folgt deiner Einstellung.',

  // ---- Knöpfe
  'knopf.transkribieren': 'Die KI liest deine Fotos ab und schreibt den Text auf. Danach kontrollierst du ihn.',
  'knopf.generieren': 'Die KI baut aus deinen kontrollierten Transkripten die Lernseite mit Erklärungen, Aufgaben und Quiz. Das kann einige Minuten dauern.',
  'knopf.neu_erzeugen': 'Baut die ganze Lernseite noch einmal von vorn, zum Beispiel wenn du einen Text verbessert hast. Dafür fragt genUt die KI neu.',
  'knopf.pruefen_bauen': 'genUt rechnet Aufgaben und Formeln noch einmal nach, lässt Fehler von der KI verbessern und baut die Seite neu.',
  'knopf.ergaenzen': 'Beschreibe, was fehlt oder was neue Fotos enthalten. Die KI ergänzt nur und ändert nichts Bestehendes.',
  'knopf.element_neu': 'Die KI schreibt genau dieses Element neu. Du kannst einen Hinweis mitgeben, was besser werden soll.',
  'knopf.markieren': 'Wähle Text im Transkript aus und drück ‚Markieren‘, um ihn als markiert zu kennzeichnen. Steht der Cursor in einer markierten Stelle, entfernt der Knopf die Markierung. Du kannst auch selbst <mark> und </mark> tippen.',
  'feld.nur_markiert': 'Ist das an, wird aus diesem Foto nur das Markierte zur Lernseite. Der Rest hilft der KI nur beim Verstehen. Fehlt eine Markierung, wähl den Text aus und drück ‚Markieren‘.',
  'feld.nur_markiert_alle': 'Schaltet ‚Nur Markiertes verwenden‘ bei allen kontrollierten Fotos mit Markierungen ein oder aus. Einzelne Fotos änderst du im Schritt Transkripte.',
  'knopf.formelsammlung': 'Macht aus allen Formeln deiner Lernseite ein PDF zum Ausdrucken.',
  'knopf.export': 'Speichert deine Lernseite als eine einzige Datei, die du verschicken und ohne Internet öffnen kannst.',
  'ki.schalter': 'Hier wählst du, welche KI deine Fotos liest und die Lernseite schreibt. Du siehst, welche bereit sind.',

  // ---- Leere Ansichten (Titel und Text)
  'leer.projekte.titel': 'Noch keine Projekte',
  'leer.projekte': 'Lege ein Projekt an, lade Fotos deiner Mitschrift hoch, und genUt macht daraus eine Lernseite.',
  'leer.fotos.titel': 'Noch keine Fotos',
  'leer.fotos': 'Lade Fotos (JPG, PNG, HEIC) oder Dateien (PDF, Word, Text) hoch. Danach liest die KI sie ab.',
  'leer.transkripte.titel': 'Noch keine Transkripte',
  'leer.transkripte': 'Lies zuerst die Fotos ein (Schritt Fotos, dann Transkribieren).',
  'leer.generieren.titel': 'Noch nichts zum Generieren',
  'leer.generieren': 'Kontrolliere mindestens ein Transkript und setze es auf „kontrolliert“.',
  'leer.vorschau.titel': 'Noch keine Lernseite',
  'leer.vorschau': 'Noch keine Lernseite. Starte im Schritt Generieren.',
  'leer.export.titel': 'Noch keine Lernseite',
  'leer.export': 'Noch keine Lernseite. Starte im Schritt Generieren.',
  'leer.formelsammlung.titel': 'Noch keine Formeln',
  'leer.formelsammlung': 'In dieser Lernseite gibt es noch keine Formeln.',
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
  knopf.setAttribute('aria-label', `Hilfe: ${feldname || 'diese Stelle'}`);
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

/** Einheitliche leere Ansicht: Titel, Text und optional ein Knopf. Alle Texte als `textContent`. */
export function leer({ titel, text, aktion = null }) {
  const el = document.createElement('div');
  el.className = 'leer';
  const h = document.createElement('h2'); h.textContent = titel;
  const p = document.createElement('p'); p.textContent = text;
  el.append(h, p);
  if (aktion) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'btn primary'; b.textContent = aktion.text;
    b.addEventListener('click', aktion.klick);
    el.append(b);
  }
  return el;
}
