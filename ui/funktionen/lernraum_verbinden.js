// „Verbinden“ (Feature 016, research R10): der Lernraum einer anderen Person in einem abgeschotteten Rahmen unter #/verbinden.
// Was von dort kommt, ist fremd: Angenommen wird nur „übernehmen“, geprüft nach Fenster, Ursprung und eigenem Klick.
import { T } from './lernraum_texte.js';

let H, el, knopf;
let link = '';               // steht nach „Trennen“ noch im Feld
let adresse = null;          // geprüfte Adresse für den Rahmen; der Tab merkt sie sich, auch über ein Neuladen
let rahmen = null;
let meldung = null;
let uebernimmt = false;

const MERKE = 'genut.lernraum';
function merken(neu) {
  adresse = neu;
  try { if (neu) sessionStorage.setItem(MERKE, neu); else sessionStorage.removeItem(MERKE); } catch (e) { /* gesperrt */ }
}

export function verbindenStart(helfer) {
  ({ H, el, knopf } = helfer);
  try { adresse = sessionStorage.getItem(MERKE); } catch (e) { /* gesperrt */ }
  link = adresse || '';
  H.route('verbinden', (_teile, app) => { app.replaceChildren(adresse ? raumSeite() : formular()); });
  window.addEventListener('message', nachricht);
}

function formular() {
  const s = el('div', 'lr-seite lr-verbinden'), kopf = el('div', 'schritt-kopf'), links = el('div');
  links.append(el('h1', null, T.verbindenTitel), el('p', null, T.verbindenText));
  kopf.append(links);
  const f = el('form', 'block'), l = el('label', 'feld'), e = el('input'), los = el('button', 'btn primary', T.verbinden);
  const fehler = el('p', 'lr-verbinden-fehler');
  fehler.setAttribute('role', 'alert');
  e.type = 'text'; e.inputMode = 'url'; e.name = 'link'; e.autocomplete = 'off'; e.spellcheck = false; e.placeholder = 'https://…'; e.value = link;
  l.append(el('span', null, T.linkEingeben), e);
  los.type = 'submit';
  f.noValidate = true;
  f.append(l, los, fehler);
  f.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (los.disabled) return;
    fehler.textContent = '';
    los.disabled = true; los.textContent = T.verbindet;
    try {
      const neu = (await H.api('POST', '/lernraum/verbinden/pruefen', { link: e.value })).adresse;
      link = neu; merken(neu);
      if (f.isConnected) f.closest('.lr-seite').replaceWith(raumSeite());
    } catch (x) {
      fehler.textContent = T.fehler[x.message] || x.message;
      los.disabled = false; los.textContent = T.verbinden;
      e.focus();
    }
  });
  const selbst = el('p', 'klein muted', `${T.selbstUnterrichten} `), a = el('a', null, T.menue);
  a.href = '#/unterricht';
  selbst.append(a);
  s.append(kopf, f, selbst);
  return s;
}

function raumSeite() {
  const s = el('div', 'lr-seite lr-im-raum'), kopf = el('div', 'lr-raum-kopf');
  meldung = el('div', 'lr-raum-meldung');
  meldung.setAttribute('role', 'status');
  kopf.append(el('h1', null, T.unterricht), el('span', 'klein muted', new URL(adresse).host), knopf(T.trennen, () => {
    merken(null); rahmen = null;
    s.replaceWith(formular());
  }));
  rahmen = el('iframe');
  // Der Raum hat einen anderen Ursprung als genUt, `allow-same-origin` gibt ihm nur seinen eigenen Speicher
  rahmen.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-downloads allow-modals allow-popups');
  rahmen.referrerPolicy = 'origin';   // daran erkennt der Raum, dass er in genUt läuft
  rahmen.title = T.unterricht;
  rahmen.src = adresse;
  s.append(kopf, meldung, rahmen);
  return s;
}

async function nachricht(ev) {
  if (!rahmen?.isConnected || !adresse || ev.source !== rahmen.contentWindow || ev.origin !== new URL(adresse).origin) return;
  const d = ev.data;
  if (d?.art !== 'genut-uebernehmen' || typeof d.id !== 'string' || typeof d.abruf !== 'string') return;
  // Der Raum ist fremd: Ein Klick irgendwo darin reicht nicht, um ein Projekt anzulegen. Gefragt wird in genUt selbst
  if (uebernimmt || document.querySelector('dialog[open]') || navigator.userActivation?.isActive === false) return;
  uebernimmt = true;
  const hier = meldung;
  if (!await H.frage(T.uebernehmenFrage, `<p>${H.esc(T.uebernehmenText(new URL(adresse).host))}</p>`, T.uebernehmen)) { uebernimmt = false; return; }
  hier.className = 'lr-raum-meldung hinweis-box';
  hier.textContent = T.uebernimmt;
  try {
    const p = await H.api('POST', '/lernraum/verbinden/uebernehmen', { link, id: d.id, abruf: d.abruf });
    const a = el('a', 'btn klein', T.zumProjekt);
    a.href = `#/p/${encodeURIComponent(p.slug)}`;
    hier.replaceChildren(el('span', null, T.uebernommen(p.name)), a);
    if (p.warnung) hier.append(el('p', 'klein', p.warnung));
  } catch (x) {
    hier.classList.add('fehler');
    hier.textContent = T.fehler[x.message] || x.message;
  } finally { uebernimmt = false; }
}
