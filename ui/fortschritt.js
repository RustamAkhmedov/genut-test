// Übungsfortschritt sichern. Eine Lernseite merkt sich Gelesenes, Gelöstes und Quizantworten im Speicher des Browsers
// (Schlüssel `genut:<slug>`). Der liegt im Profil des App-Fensters und ginge beim Entfernen von genUt verloren. Die App
// legt ihn deshalb zusätzlich beim Projekt ab (`fortschritt.json`) und holt ihn zurück, wenn der Browser keinen hat.
const VOR = 'genut:', WARTEN_MS = 1500;
const timer = new Map();
let api = null;

async function sichern(slug) {
  timer.delete(slug);
  try {
    const daten = JSON.parse(localStorage.getItem(VOR + slug));
    if (daten && typeof daten === 'object') await api('PUT', `/projekte/${encodeURIComponent(slug)}/fortschritt`, daten);
  } catch (e) { /* der Browser hat ihn noch; beim nächsten Mal */ }
}

export async function fortschrittStart(hooks) {
  api = hooks.api;
  // kommt aus jedem anderen Dokument derselben Adresse: Vorschau im Rahmen und „Zum Üben öffnen“ im eigenen Fenster
  window.addEventListener('storage', (e) => {
    if (!e.key || !e.key.startsWith(VOR) || e.newValue === null) return;
    const slug = e.key.slice(VOR.length);
    clearTimeout(timer.get(slug)); timer.set(slug, setTimeout(() => sichern(slug), WARTEN_MS));
  });
  try {
    const gesichert = await api('GET', '/fortschritt');
    for (const [slug, daten] of Object.entries(gesichert)) {
      const hier = localStorage.getItem(VOR + slug);
      if (hier === null) { if (daten) localStorage.setItem(VOR + slug, JSON.stringify(daten)); }
      else if (hier !== JSON.stringify(daten)) sichern(slug);   // im Browser steht der neuere Stand
    }
  } catch (e) { /* ohne Speicher oder Antwort: wie bisher nur im Browser */ }
}
