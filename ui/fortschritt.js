// Übungsfortschritt sichern. Eine Lernseite merkt sich Gelesenes, Gelöstes und Quizantworten im Speicher des Browsers
// (Schlüssel `genut:<slug>`). Der liegt im Profil des App-Fensters und ginge beim Entfernen von genUt verloren. Die App
// legt ihn deshalb zusätzlich beim Projekt ab (`fortschritt.json`) und holt ihn zurück, wenn der Browser keinen hat.
const VOR = 'genut:', WARTEN_MS = 1500;
const timer = new Map();
let api = null;

/** Steht noch nichts Erledigtes drin? Schon das bloße Öffnen einer Lernseite legt einen solchen Stand an. */
const leer = (d) => !['gelesen', 'geloest', 'gewusst', 'quiz'].some((k) => d[k] && Object.keys(d[k]).length);

function lesen(slug) {
  try { const d = JSON.parse(localStorage.getItem(VOR + slug)); return d && typeof d === 'object' ? d : null; } catch (e) { return null; }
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
  // kommt aus jedem anderen Dokument derselben Adresse: Vorschau im Rahmen und „Zum Üben öffnen“ im eigenen Fenster
  window.addEventListener('storage', (e) => {
    if (!e.key || !e.key.startsWith(VOR) || e.newValue === null) return;
    const slug = e.key.slice(VOR.length);
    clearTimeout(timer.get(slug)); timer.set(slug, setTimeout(() => sichern(slug), WARTEN_MS));
  });
}
