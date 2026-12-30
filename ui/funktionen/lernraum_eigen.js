// Eigene Adresse für den Unterricht (Feature 019, Beta): Karte unter Einstellungen → Daten, Module und Info,
// nur für Unterrichtende (Rolle) oder wenn schon etwas eingetragen ist: Sonst ließe es sich nicht mehr entfernen.
// Der Schlüssel geht nur hinein: Der Server sagt bloß, ob einer gespeichert ist.
import { website } from '../sprache.js?v=20';
import { T } from './lernraum_texte.js';

const E = T.eigen;
const SEITE = website('tutorials/eigene-adresse.html');
let H, el, knopf;
let stand = null;
let offen = false;           // das Formular ist aufgeklappt

export function eigenStart(helfer) {
  ({ H, el, knopf } = helfer);
  H.bereich('einstellungen-daten', async (ziel) => {
    const [{ rolle }] = await Promise.all([H.api('GET', '/lernraum/rolle'), eigenLaden()]);
    if (!stand || !ziel.isConnected) return;
    offen = false;
    const karte = el('section', 'karte einst-karte lr-eigen');
    karte.setAttribute('aria-labelledby', 'lr-eigen-t');
    const zeigen = (wer) => {
      if (wer === 'unterrichten' || stand?.adresse || stand?.schluessel) { if (!karte.isConnected) ziel.prepend(karte); }   // „genUt entfernen“ bleibt ganz unten
      else karte.remove();
    };
    zeigen(rolle);
    const wahl = document.getElementById('einst-app.rolle');   // steht auf derselben Seite
    wahl?.addEventListener('change', () => zeigen(wahl.value));
    zeichnen(karte);
    if (stand.test?.zustand === 'laeuft') await testVerfolgen(karte);
  });
}
/** Vor dem Zeichnen der Unterrichtsseite. Ohne Antwort startet alles wie ohne eigene Adresse. */
export async function eigenLaden() { try { stand = await H.api('GET', '/lernraum/eigen'); } catch (e) { stand = null; } }
export const eigenAdresse = () => (stand?.eingerichtet ? stand.adresse : null);

function zeichnen(karte, meldung = null, art = '') {
  const kopf = el('h2', null, E.titel);
  kopf.id = 'lr-eigen-t';
  kopf.append(' ', el('span', 'chip warn', E.beta));
  const hinweis = el('p', 'klein', `${E.ungetestet} `), a = el('a', null, E.anleitung);
  a.href = SEITE; a.target = '_blank'; a.rel = 'noopener';
  hinweis.append(a);
  const status = el('p', `lr-eigen-status ${art}`.trim(), meldung || '');
  status.setAttribute('role', 'status');
  karte.replaceChildren(kopf, el('p', null, E.text), hinweis, offen ? formular(karte) : uebersicht(karte), status);
}

function uebersicht(karte) {
  const b = el('div'), r = el('div', 'reihe');
  const auf = () => { offen = true; zeichnen(karte); karte.querySelector('input').focus(); };
  if (!stand.adresse && !stand.schluessel) {
    r.append(knopf(E.einrichten, auf));
  } else {
    b.append(el('p', 'lr-eigen-adresse', stand.eingerichtet ? E.aktuell(`https://${stand.adresse}`) : E.unvollstaendig));
    if (stand.eingerichtet) r.append(knopf(E.testen, () => testen(karte), 'primary'));
    r.append(knopf(E.aendern, auf), knopf(E.entfernen, () => entfernen(karte), 'gefahr'));
  }
  b.append(r);
  return b;
}

function formular(karte) {
  const f = el('form', 'lr-eigen-form');
  f.noValidate = true;
  const feld = (name, titel, hilfe, werte) => {
    const l = el('label', 'feld'), e = Object.assign(el('input'), { name, autocomplete: 'off', spellcheck: false, ...werte });
    const h = el('span', 'klein muted', hilfe);
    h.id = `lr-eigen-${name}-h`; e.setAttribute('aria-describedby', h.id);
    l.append(el('span', null, titel), e, h);
    f.append(l);
    return [e, h];
  };
  const [adresse] = feld('adresse', E.adresse, E.adresseHilfe, { type: 'text', inputMode: 'url', placeholder: 'unterricht.meine-domain.at', value: stand.adresse });
  const [geheim] = feld('schluessel', E.schluessel, stand.schluessel ? E.schluesselDa : E.schluesselHilfe, { type: 'password', placeholder: 'eyJ…' });
  const [port, portHilfe] = feld('port', E.port, E.portHilfe(stand.port), { type: 'text', inputMode: 'numeric', value: stand.port });
  port.addEventListener('input', () => { portHilfe.textContent = E.portHilfe(port.value.trim()); });
  const los = el('button', 'btn primary', E.speichern), r = el('div', 'reihe');
  los.type = 'submit';
  r.append(knopf(E.abbrechen, () => { offen = false; zeichnen(karte); }), los);
  f.append(r);
  f.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (los.disabled) return;
    los.disabled = true;
    try {
      if (!await H.hinweisModul('lernraum_eigen')) return;
      const d = { adresse: adresse.value, port: /^\d{1,5}$/.test(port.value.trim()) ? Number(port.value) : 0 };
      if (geheim.value.trim()) d.schluessel = geheim.value;
      stand = await H.api('PUT', '/lernraum/eigen', d);
      offen = false;
      zeichnen(karte, E.gespeichert);
    } catch (e) {
      melden(karte, T.fehler[e.message] || e.message, 'fehler');
      ({ adresse_form: adresse, schluessel_form: geheim, port_form: port })[e.message]?.focus();
    } finally { los.disabled = false; }
  });
  return f;
}

function melden(karte, text, art = '') {
  const s = karte.querySelector('.lr-eigen-status');
  s.className = `lr-eigen-status ${art}`.trim();
  if (s.textContent !== text) s.textContent = text;
}

async function entfernen(karte) {
  if (!await H.frage(E.entfernenFrage, `<p>${H.esc(E.entfernenText)}</p>`, E.entfernen, true)) return;
  stand = await H.api('DELETE', '/lernraum/eigen');
  zeichnen(karte, E.entfernt);
}

const warten = (ms) => new Promise((r) => { setTimeout(r, ms); });

async function testen(karte) {
  if (!await H.hinweisModul('lernraum')) return;
  let p = (await H.api('GET', '/lernraum/stand')).programm;
  if (p?.zustand !== 'bereit') {
    await H.api('POST', '/lernraum/programm');
    do {
      melden(karte, E.laedt(p?.prozent || 0));
      await warten(700);
      if (!karte.isConnected) return;
      p = (await H.api('GET', '/lernraum/stand')).programm;
    } while (p.zustand === 'laedt');
    if (p.zustand !== 'bereit') { melden(karte, T.fehler[p.fehler] || T.fehler.netz, 'fehler'); return; }
  }
  try { await H.api('POST', '/lernraum/eigen/testen'); } catch (e) { melden(karte, T.fehler[e.message] || e.message, 'fehler'); return; }
  await testVerfolgen(karte);
}

async function testVerfolgen(karte) {
  melden(karte, E.laeuft);
  while (karte.isConnected) {
    await eigenLaden();
    const t = stand?.test;
    if (t?.zustand === 'gut') { melden(karte, E.gut, 'gut'); return; }
    if (t?.zustand === 'fehler') { melden(karte, T.fehler[t.fehler] || T.fehler.netz, 'fehler'); return; }
    if (stand && !t) { melden(karte, ''); return; }   // abgebrochen
    await warten(700);
  }
}
