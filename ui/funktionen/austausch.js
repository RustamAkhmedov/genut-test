// Projekt-Austausch (Feature 007). Wird von ui/app.js als Modul geladen: export async function start(hooks).
// Haken beim Herunterladen (US1), Import per Knopf oder Ziehen auf die Projektliste (US2), Herkunft (US3).
import { datum, t } from '../sprache.js?v=20';
let H = null;
const esc = (s) => H.esc(s);

/* ---------------- Export: Haken beim Herunterladen ---------------- */
function exportHaken(el, { p, link }) {
  const ohne = link.getAttribute('href');
  const mit = `/api/austausch/projekte/${encodeURIComponent(p.slug)}/download`;
  el.innerHTML = `<div class="at-export">
    <label class="at-haken"><input type="checkbox" checked autocomplete="off"><span>${t('Zum Importieren für Freunde (mit Projektdaten)')}</span></label>
    <p class="klein muted">${t('Freunde mit genUt können die Datei als Projekt importieren. Ohne Haken: nur die Lernseite.')}</p></div>`;
  const haken = el.querySelector('input');
  const setzen = () => link.setAttribute('href', haken.checked ? mit : ohne);
  haken.onchange = setzen;
  setzen();
}

/* ---------------- Import: Knopf und Ziehen ---------------- */
let importLaeuft = false; // gilt über Seitenwechsel: nie zwei Importe gleichzeitig

function knopfZustand(knopf) {
  knopf.disabled = importLaeuft;
  knopf.textContent = importLaeuft ? t('Importiere …') : t('Projekt importieren');
}
/** Auch die Liste kann während des Imports neu gezeichnet worden sein. */
const alleKnoepfe = () => document.querySelectorAll('.at-import-btn').forEach(knopfZustand);

async function importieren(dateien) {
  if (!dateien.length) return;
  if (importLaeuft) { H.toast(t('Es läuft schon ein Import. Bitte warten.'), true); return; }
  const datei = dateien[0];
  if (!/\.html?$/i.test(datei.name)) { H.toast(t('Nur .html-Dateien aus genUt lassen sich importieren'), true); return; }
  importLaeuft = true;
  alleKnoepfe();
  H.toast(dateien.length > 1 ? t('Nur die erste Datei wird importiert. Importiere …') : t('Importiere …'));
  try {
    const daten = new FormData();
    daten.append('datei', datei);
    const r = await H.api('POST', '/austausch/import', daten);
    let diagrammFehler = '';
    // Das Projekt gibt es jetzt schon: Ein Fehler beim Zeichnen darf das Öffnen nicht verhindern.
    try { await H.diagrammeZeichnen(r.slug, H.toast); } catch (e) { diagrammFehler = t('Diagramme nicht gezeichnet: {grund}', { grund: e.message }); }
    location.hash = `#/p/${encodeURIComponent(r.slug)}`;
    const offen = r.status?.fehler || 0;
    const ergebnis = [t('Importiert: {name}', { name: r.name }), offen ? (offen === 1 ? t('1 Element nicht bestätigt') : t('{anzahl} Elemente nicht bestätigt', { anzahl: offen })) : '']
      .filter(Boolean).join(' · ');
    const probleme = [r.warnung, diagrammFehler].filter(Boolean).join(' · ');
    H.toast(probleme ? `${ergebnis} · ${probleme}` : ergebnis, !!probleme);
  } catch (e) {
    H.toast(e.message, true);
  } finally {
    importLaeuft = false;
    alleKnoepfe();
  }
}

function listenAktionen(el, { liste }) {
  el.innerHTML = `<button type="button" class="btn at-import-btn"></button>
    <input type="file" class="at-datei" accept=".html,.htm,text/html" hidden>`;
  const knopf = el.querySelector('button'), eingabe = el.querySelector('input');
  knopfZustand(knopf);
  knopf.onclick = () => eingabe.click();
  eingabe.onchange = () => {
    const dateien = Array.from(eingabe.files);
    eingabe.value = ''; // dieselbe Datei darf noch einmal gewählt werden
    importieren(dateien);
  };

  // `liste` entsteht bei jedem Zeichnen neu, so melden sich die Handler nie doppelt an.
  const istDatei = (ev) => Array.from(ev.dataTransfer?.types || []).includes('Files');
  liste.addEventListener('dragover', (ev) => {
    if (!istDatei(ev)) return;
    ev.preventDefault(); // auch während eines Imports, sonst öffnet der Browser die Datei
    ev.dataTransfer.dropEffect = 'copy';
    liste.classList.add('at-ziel');
  });
  liste.addEventListener('dragleave', (ev) => {
    if (!liste.contains(ev.relatedTarget)) liste.classList.remove('at-ziel');
  });
  liste.addEventListener('drop', (ev) => {
    if (!istDatei(ev)) return;
    ev.preventDefault();
    liste.classList.remove('at-ziel');
    importieren(Array.from(ev.dataTransfer.files));
  });
}

/* ---------------- Herkunft ---------------- */
let herkunftAnfrage = null;

/** Eine Anfrage je Seitenaufbau: app.js füllt alle Karten in einem Zug, danach wird das Promise verworfen. */
function herkunftHolen() {
  if (!herkunftAnfrage) {
    herkunftAnfrage = H.api('GET', '/austausch/herkunft')
      .then((d) => d?.projekte || {})
      .catch((e) => { console.warn('Herkunft nicht geladen:', e.message); return {}; });
    queueMicrotask(() => { herkunftAnfrage = null; });
  }
  return herkunftAnfrage;
}
async function herkunftVon(slug) {
  const alle = await herkunftHolen();
  return Object.hasOwn(alle, slug) ? alle[slug] : null;
}
const datumText = (s) => datum(s, { day: '2-digit', month: '2-digit', year: 'numeric' });
const herkunftText = (h) => t('importiert am {datum} aus „{dateiname}“', { datum: datumText(h.importiert_am), dateiname: h.dateiname });

async function projektChip(el, p) {
  const h = await herkunftVon(p.slug);
  if (!h) return;
  const text = herkunftText(h);
  el.innerHTML = `<span class="chip" title="${esc(text[0].toUpperCase() + text.slice(1))}">${t('importiert')}</span>`;
}

async function fotosHinweis(el, p) {
  const h = await herkunftVon(p.slug);
  if (!h) return;
  el.innerHTML = `<div class="karte hinweis at-hinweis">${t('Die Original-Fotos liegen beim Absender ({herkunft}). Du kannst eigene Fotos ergänzen.', { herkunft: esc(herkunftText(h)) })}</div>`;
}

/* ---------------- Start ---------------- */
export async function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-austausch]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/austausch.css'; l.dataset.austausch = '1';
    document.head.appendChild(l);
  }
  H.bereich('export-herunterladen', exportHaken);
  H.bereich('projektliste-aktionen', listenAktionen);
  H.bereich('projekt-chips', projektChip);
  H.bereich('fotos-hinweis', fotosHinweis);
}
