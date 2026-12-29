// genUt – Sprache der Oberfläche (Feature 017, specs/017-englisch/contracts/sprache.md).
// Der deutsche Text ist der Schlüssel; `/texte.js` liefert die Sprache und auf Englisch alle Übersetzungen.
// Regeln: nie Satzteile zusammenkleben, nie nach einem übersetzten Text verzweigen, Nutzertexte nie durch `t`.
// `t` maskiert nichts: Wer HTML baut, gibt Werte mit `esc` hinein.
import { SPRACHE, TEXTE } from '/texte.js';

export { SPRACHE };
const ENGLISCH = SPRACHE === 'en';
/** Für Datum und Uhrzeit. */
export const LOKAL = ENGLISCH ? 'en-GB' : 'de-AT';
/** Seite der Website in der Sprache der App; Pfade und Anker heißen in beiden gleich. */
export const website = (pfad) => `https://rustamakhmedov.github.io/genut-test/${ENGLISCH ? 'en/' : ''}${pfad}`;
const PLATZHALTER = /\{([a-z_][a-z0-9_]*)\}/gi;
const namen = (s) => [...new Set([...s.matchAll(PLATZHALTER)].map((m) => m[1]))].sort().join();

/** Text in der Sprache der App: `t('Projekt {name} fehlt', { name })`. Ohne Übersetzung bleibt er deutsch. */
export function t(text, werte = {}, kontext = '') {
  let satz = text;
  if (SPRACHE === 'xx' && text) satz = `⟦${text}⟧`;   // Probe-Sprache der Tests
  else if (ENGLISCH) {
    const neu = (kontext && TEXTE[`${text}\u241f${kontext}`]) || TEXTE[text];
    if (neu && namen(neu) === namen(text)) satz = neu;
  }
  return satz.replace(PLATZHALTER, (ganz, name) => (Object.hasOwn(werte, name) ? String(werte[name]) : ganz));
}

/** Teilt einen Satz an seinen Platzhaltern und setzt dort DOM-Knoten ein: `mitKnoten(t('Bericht in {ordner}.'), { ordner: knoten })`. */
export const mitKnoten = (satz, knoten) => satz.split(/(\{[a-z_][a-z0-9_]*\})/i)
  .map((s) => (Object.hasOwn(knoten, s.slice(1, -1)) && s.startsWith('{') ? knoten[s.slice(1, -1)] : s)).filter((s) => s !== '');

const alsDatum = (d) => (typeof d === 'string' && /^\d{4}-\d\d-\d\d$/.test(d) ? new Date(`${d}T12:00`) : new Date(d));
/** Datum, z. B. 29.12.2026 bzw. 29/12/2026; `optionen` wie bei `toLocaleDateString`. */
export const datum = (d, optionen) => alsDatum(d).toLocaleDateString(LOKAL, optionen);
/** Uhrzeit (Stunde und Minute); mit `optionen` wie `toLocaleString`, z. B. Datum mit Uhrzeit. */
export const zeit = (d, optionen) => (optionen ? alsDatum(d).toLocaleString(LOKAL, optionen)
  : alsDatum(d).toLocaleTimeString(LOKAL, { hour: '2-digit', minute: '2-digit' }));
/** Zahl mit Tausendertrennung: 1.234,5 bzw. 1,234.5. */
export const zahl = (n, optionen) => Number(n).toLocaleString(ENGLISCH ? 'en-GB' : 'de-DE', optionen);
/** Vergleich zweier Texte für `sort`. */
export const vergleiche = (a, b) => String(a).localeCompare(String(b), ENGLISCH ? 'en' : 'de');
/** Kopie von `liste`, nach dem Textfeld `feld` sortiert. */
export const sortiert = (liste, feld) => [...liste].sort((a, b) => vergleiche(a[feld], b[feld]));
