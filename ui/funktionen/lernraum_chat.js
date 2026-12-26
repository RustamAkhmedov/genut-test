// Klassenchat auf der Seite der Lehrperson (Feature 016): schreiben, löschen, pausieren. Stummschalten steht bei den Teilnehmern.
// Nachrichten und Namen sind fremd: nur textContent. Von der Lehrperson ist nur, was der Server so kennzeichnet (FR-023).
import { T } from './lernraum_texte.js';

const NACHRICHTEN = 300, ZEICHEN = 500;
let H, el, knopf, raum;       // raum: { auffrischen() } aus lernraum.js
let nachrichten = [];
let ungelesen = 0;            // seit die Seite des Unterrichts zuletzt offen war

export function chatStart(helfer) { ({ H, el, knopf, raum } = helfer); }
export const chatUngelesen = () => ungelesen;

/** Abschnitt `chat` aus der Abfrage übernehmen; `null` = kein Raum mehr. `offen`: Der Chat ist gerade zu sehen. */
export function chatAnwenden(c, offen) {
  if (!c || c.voll) { nachrichten = []; ungelesen = 0; }
  if (!c) return;
  const da = new Set(nachrichten.map((n) => n.id)), weg = new Set(c.weg);
  const neu = c.neu.filter((n) => !da.has(n.id));
  nachrichten = [...nachrichten.filter((n) => !weg.has(n.id)), ...neu].slice(-NACHRICHTEN);
  for (const n of nachrichten) if (Object.hasOwn(c.namen, n.von)) n.name = c.namen[n.von];
  if (!c.voll) ungelesen += neu.filter((n) => n.von !== 'lehrperson').length;
  if (offen) ungelesen = 0;
}

export function chatBlock() {
  const b = el('section', 'block lr-chat'), kopf = el('div', 'lr-chat-kopf'), liste = el('ol', 'lr-nachrichten');
  kopf.append(el('h2', null, T.chat), knopf('', async (k) => {
    await H.api('POST', '/lernraum/chat/pause', { an: k.dataset.an === '1' });
    await raum.auffrischen();
  }, 'klein lr-pause'));
  liste.setAttribute('role', 'log'); liste.setAttribute('aria-label', T.chat); liste.tabIndex = 0;

  const form = el('form', 'lr-chat-form'), feld = el('input');
  feld.type = 'text'; feld.maxLength = ZEICHEN; feld.autocomplete = 'off';
  feld.placeholder = T.chatFeld; feld.setAttribute('aria-label', T.chatFeld);
  const los = el('button', 'btn primary', T.senden);
  form.append(feld, los);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const text = feld.value;
    if (los.disabled || !text.trim()) return;
    los.disabled = true;
    try {
      await H.api('POST', '/lernraum/chat', { text });
      if (feld.value === text) feld.value = '';
      await raum.auffrischen();
    } catch (e) { H.toast(T.fehler[e.message] || e.message, true); }
    los.disabled = false;
  });
  b.append(kopf, el('p', 'muted lr-chat-leer', T.chatLeer), liste, form);
  return b;
}

/** Absender eintragen, auch nachträglich: Er kann seinen Namen ändern. */
function benennen(li, n) {
  const wer = n.von === 'lehrperson' ? T.du : n.name, stark = li.querySelector('strong');
  if (stark.textContent === wer) return;
  stark.textContent = wer;
  li.querySelector('button').setAttribute('aria-label', T.nachrichtLoeschenVon(wer));
}

function zeile(n) {
  const li = el('li'), kopf = el('p', 'lr-nachricht-kopf'), lehrperson = n.von === 'lehrperson';
  li.dataset.id = n.id;
  if (lehrperson) li.className = 'von-lehrperson';
  kopf.append(el('strong', lehrperson ? 'chip' : null, ''),
    el('time', null, new Date(n.zeit * 1000).toLocaleTimeString('de-AT', { hour: '2-digit', minute: '2-digit' })));
  const weg = knopf(T.nachrichtLoeschen, async () => { await H.api('DELETE', `/lernraum/chat/${n.id}`); await raum.auffrischen(); }, 'klein leise gefahr');
  const text = el('div', 'lr-name');
  text.append(kopf, el('p', 'lr-nachricht', n.text));
  li.append(text, weg);
  benennen(li, n);
  return li;
}

/** Nur Neues anhängen und Gelöschtes entfernen: Fokus und Rollstand bleiben. */
export function chatFuellen(ziel, chatAn) {
  const liste = ziel.querySelector('.lr-nachrichten'), pause = ziel.querySelector('.lr-pause');
  pause.textContent = chatAn ? T.chatPausieren : T.chatOeffnen;
  pause.dataset.an = chatAn ? '1' : '';
  ziel.querySelector('.lr-chat').classList.toggle('pausiert', !chatAn);
  const unten = liste.scrollHeight - liste.scrollTop - liste.clientHeight < 60;
  const soll = new Set(nachrichten.map((n) => n.id));
  [...liste.children].forEach((li) => { if (!soll.has(li.dataset.id)) li.remove(); });
  const nach = new Map(nachrichten.map((n) => [n.id, n]));
  for (const li of liste.children) benennen(li, nach.get(li.dataset.id));
  const da = new Set([...liste.children].map((li) => li.dataset.id)), neu = nachrichten.filter((n) => !da.has(n.id));
  liste.append(...neu.map(zeile));
  liste.hidden = !nachrichten.length;
  ziel.querySelector('.lr-chat-leer').hidden = !!nachrichten.length;
  if (unten || neu.some((n) => n.von === 'lehrperson')) liste.scrollTop = liste.scrollHeight;
}
