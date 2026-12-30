// Übungsfortschritt sichern. Eine Lernseite merkt sich Gelesenes, Gelöstes und Quizantworten im Speicher des Browsers
// (Schlüssel `genut:<slug>`). Der liegt im Profil des App-Fensters und ginge beim Entfernen von genUt verloren. Die App
// legt ihn deshalb zusätzlich beim Projekt ab (`fortschritt.json`) und holt ihn zurück, wenn der Browser keinen hat.
// In der Vorschau läuft die Lernseite ohne Zugriff auf die App und ihren Speicher (sie kann von jemand anderem stammen).
// Wie im Lernraum bekommt sie den Stand im Namen des Rahmens mit und meldet Änderungen als Nachricht.
const VOR = 'genut:', WARTEN_MS = 1500, STAND = 'genut-stand', HOECHSTENS = 500000;
const MODUS = 'genut-modus', MODUS_W = { auto: 'auto', light: 'hell', dark: 'dunkel' };   // Hell/Dunkel aller Lernseiten, wie in seite.js
const timer = new Map();
let api = null, vorschau = null;   // vorschau: { rahmen, slug, theme }

/** Steht noch nichts Erledigtes drin? Schon das bloße Öffnen einer Lernseite legt einen solchen Stand an. */
const leer = (d) => !['gelesen', 'geloest', 'gewusst', 'quiz'].some((k) => d[k] && Object.keys(d[k]).length);

function lesen(slug) {
  try { const d = JSON.parse(localStorage.getItem(VOR + slug)); return d && typeof d === 'object' ? d : null; } catch (e) { return null; }
}

function planen(slug) { clearTimeout(timer.get(slug)); timer.set(slug, setTimeout(() => sichern(slug), WARTEN_MS)); }

/** Lernseite eines Projekts mit dem gemerkten Stand laden. Liefert den neuen Rahmen: Ein Name gilt nur, wenn er vor dem
 *  Einsetzen feststeht, deshalb ersetzt jedes Laden den alten. */
export function vorschauLaden(alt, slug) {
  const rahmen = alt.cloneNode(false);
  const stand = lesen(slug) || {};
  try {
    const modus = localStorage.getItem(MODUS), theme = Object.keys(MODUS_W).find((k) => MODUS_W[k] === modus);
    if (theme) stand.theme = theme;
  } catch (e) { /* ohne Speicher: Farben wie im Gerät */ }
  vorschau = { rahmen, slug, theme: stand.theme || 'auto' };
  rahmen.name = `${STAND}:${JSON.stringify(stand)}`;
  rahmen.src = `/api/projekte/${encodeURIComponent(slug)}/seite?vorschau=1&t=${Date.now()}`;
  alt.replaceWith(rahmen);
  return rahmen;
}

function nachricht(e) {
  if (!vorschau?.rahmen.isConnected || e.source !== vorschau.rahmen.contentWindow || e.data?.art !== STAND) return;
  const { stand } = e.data;
  if (!stand || typeof stand !== 'object' || Array.isArray(stand)) return;
  try {
    const text = JSON.stringify(stand);
    if (text.length > HOECHSTENS) return;
    localStorage.setItem(VOR + vorschau.slug, text);
    if (Object.hasOwn(MODUS_W, stand.theme) && stand.theme !== vorschau.theme) localStorage.setItem(MODUS, MODUS_W[vorschau.theme = stand.theme]);
  } catch (err) { return; }
  planen(vorschau.slug);
}

async function sichern(slug) {
  timer.delete(slug);
  const daten = lesen(slug);
  if (!daten || leer(daten)) return;   // nie eine Sicherung mit nichts überschreiben
  try { await api('PUT', `/projekte/${encodeURIComponent(slug)}/fortschritt`, daten); } catch (e) { /* der Browser hat ihn noch; beim nächsten Mal */ }
}

/** Bei jedem Seitenwechsel: Projekte können im laufenden Betrieb dazukommen (aus einer Sicherung zurückkopiert). */
export async function fortschrittAbgleichen() {
  try {
    for (const [slug, gesichert] of Object.entries(await api('GET', '/fortschritt'))) {
      const hier = lesen(slug);
      if (!hier || leer(hier)) { if (gesichert && !leer(gesichert)) localStorage.setItem(VOR + slug, JSON.stringify(gesichert)); }
      else if (JSON.stringify(hier) !== JSON.stringify(gesichert)) sichern(slug);   // im Browser steht der neuere Stand
    }
  } catch (e) { /* ohne Speicher oder Antwort: wie bisher nur im Browser */ }
}

export function fortschrittStart(hooks) {
  api = hooks.api;
  window.addEventListener('message', nachricht);
  // kommt aus jedem anderen Dokument derselben Adresse: „Zum Üben öffnen“ im eigenen Fenster
  window.addEventListener('storage', (e) => {
    if (!e.key || !e.key.startsWith(VOR) || e.newValue === null) return;
    planen(e.key.slice(VOR.length));
  });
}
