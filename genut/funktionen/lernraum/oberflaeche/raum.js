// Raumseite für Schüler (specs/016-lernraum/contracts/raum.md). Fragt regelmäßig ab (R6), hält nichts außer dem Browser.
// Fremdes (Namen, Titel) kommt nur über textContent in die Seite. Einzige Ausnahme: die Fragen, die der Laptop aus
// Markdown und TeX fertig rendert (genut/funktionen/lernraum/fragen.py, HTML darin ist schon Text).
import { LOKAL, SPRACHE, T } from './texte.js';

const TAKT = 2000, TAKT_VERBORGEN = 10000, TAKT_HOECHSTENS = 15000, VERMUTLICH_ENDE = 60000, STAND_HOECHSTENS = 200000,
  GEMERKT = 12 * 3600 * 1000,
  NACHRICHTEN = 300, ZEICHEN = 500;
const $ = (id) => document.getElementById(id);
const BASIS = location.pathname;                              // /r/<geheimnis>/
const RAUM = 'genut-raum:' + BASIS.split('/')[2];             // je Raum eigene Einträge

/** Ursprung des eigenen genUt, wenn der Raum dort im Rahmen läuft („Verbinden“, R10), sonst `null`. */
const GENUT = parent !== window ? /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?(?=\/|$)/.exec(document.referrer)?.[0] ?? null : null;

/* ---------------- Speicher: sessionStorage gilt, localStorage bringt nach dem Schließen des Tabs zurück ---------------- */
const speicher = [() => sessionStorage, () => localStorage];
function lies(k) {
  for (const s of speicher) { try { const w = s().getItem(k); if (w !== null) return w; } catch (e) { /* gesperrt */ } }
  return null;
}
function schreib(k, w) { for (const s of speicher) { try { s().setItem(k, w); } catch (e) { /* gesperrt oder voll */ } } }
function vergiss(vorne) {
  for (const s of speicher) {
    try { Object.keys(s()).filter((k) => k.startsWith(vorne)).forEach((k) => s().removeItem(k)); } catch (e) { /* gesperrt */ }
  }
}
function geraet(neu = false) {
  let g = neu ? null : lies('genut-geraet');
  if (!g) {
    g = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
    schreib('genut-geraet', g);
  }
  return g;
}
let kennung = geraet();

/* ---------------- Zustand ---------------- */
let ich = null;             // {id, name, sitzung, abruf, blick}
let nr = 0;                 // Nummer der letzten Abfrage
let freigaben = [];
const gesehen = {};         // Freigabe → Stand, den es beim Betreten oder Öffnen gab
let ersteListe = true;
let offen = null;           // {id, nr} der gezeigten Lernseite
let ende = null;            // abgesperrt | entfernt | beendet
let paket = null;           // laufende oder zuletzt geschlossene Live-Fragen
let antworten = {};         // eigene: Frage → {option, richtig, erklaerung_html}
let stelle = 0;             // gezeigte Frage, paket.fragen.length = Ergebnis
let frageGezeigt = '';      // was gerade gezeichnet ist: nicht bei jeder Abfrage neu
let chatAn = true, stumm = false, ungelesen = 0, chatImBild = false;
let wecker = null, fragt = false, fehlschlaege = 0, wegSeit = 0;

/** Schulgeräte gehen durch viele Hände: Was ein Raum hier hinterlassen hat, gilt einen Tag lang, danach ist es weg. */
function aufraeumen() {
  for (const s of speicher) {
    try {
      for (const k of Object.keys(s()).filter((x) => /^genut-raum:[^:]+$/.test(x))) {
        let bis = 0;
        try { bis = JSON.parse(s().getItem(k)).bis; } catch (e) { /* unlesbar: weg damit */ }
        if (!(bis > Date.now())) vergiss(k);
      }
    } catch (e) { /* gesperrt */ }
  }
}
function merken(person) { ich = person; hier = true; schreib(RAUM, JSON.stringify({ ...ich, bis: Date.now() + GEMERKT })); }
let hier = false;           // dieser Tab war schon im Raum, sonst fragt die Seite nach („Bist du …?“)
aufraeumen();
try { hier = sessionStorage.getItem(RAUM) !== null; } catch (e) { /* gesperrt */ }
try { ich = JSON.parse(lies(RAUM)); } catch (e) { ich = null; }

document.documentElement.lang = SPRACHE;
document.querySelectorAll('[data-t]').forEach((e) => { e.textContent = T[e.dataset.t]; });

function zeigen(name) {
  for (const n of ['laden', 'beitritt', 'wieder', 'raum', 'schluss']) $(n).hidden = n !== name;
}
function leiste(text, art = '') {
  $('leiste').hidden = !text;
  if ($('leiste').textContent !== (text || '')) $('leiste').textContent = text || '';
  $('leiste').className = 'leiste ' + art;
}

/* ---------------- Anfragen ---------------- */
async function anfrage(pfad, koerper) {
  const ab = new AbortController(), frist = setTimeout(() => ab.abort(), 10000);
  const opt = { signal: ab.signal, headers: ich ? { 'X-Raum-Sitzung': ich.sitzung } : {}, credentials: 'omit', cache: 'no-store' };
  if (koerper) { opt.method = 'POST'; opt.body = JSON.stringify(koerper); opt.headers['Content-Type'] = 'application/json'; }
  try {
    const r = await fetch(BASIS + pfad, opt);
    const istJson = (r.headers.get('content-type') || '').startsWith('application/json');
    return { status: r.status, daten: istJson ? await r.json() : null };
  } finally { clearTimeout(frist); }
}

/* ---------------- Beitreten ---------------- */
/** Ohne Sitzung: Formular, oder gleich „geschlossen“, solange der Raum abgesperrt ist. */
async function eingang() {
  let a = null;
  try { a = await anfrage('da'); } catch (e) { /* gleich noch einmal */ }
  if (ich || ende === 'entfernt') return;
  if (a?.status === 200 && a.daten) {
    leiste('');
    if (a.daten.offen) {
      ende = null;
      if ($('beitritt').hidden) { zeigen('beitritt'); if (parent === window) $('name').focus(); }
      return;
    }
    schluss('abgesperrt');
  } else leiste(T.unterbrochen, 'warn');
  setTimeout(eingang, 4000);
}

/** Unerwartetes mit Status und Kennung: Nur so lässt sich später sagen, ob Raum, Tunnel oder Browser schuld war. */
function fehlertext(status, daten) {
  const text = T.fehler[daten?.fehler];
  return typeof text === 'string' ? text : T.fehler.sonst([status, daten?.fehler].filter(Boolean).join(' '));
}
function meldung(text) { $('meldung').textContent = text || ''; $('meldung').hidden = !text; }

$('formular').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const knopf = ev.target.querySelector('button'), name = $('name').value;
  if (knopf.disabled) return;
  meldung('');
  if (!name.trim()) { meldung(T.fehler.name); $('name').focus(); return; }
  knopf.disabled = true; knopf.textContent = T.beitrittLaeuft;
  try {
    const { status, daten } = await anfrage('beitreten', { name, geraet: kennung });
    if (status === 200 && daten?.sitzung) {
      merken(daten); nr = 0;
      await abfragen();
    } else if (daten?.fehler === 'entfernt') schluss('entfernt');
    else if (daten?.fehler === 'abgesperrt') { schluss('abgesperrt'); setTimeout(eingang, 4000); }
    else meldung(fehlertext(status, daten));
  } catch (e) { meldung(T.fehler.netz); }
  knopf.disabled = false; knopf.textContent = T.beitreten;
});

/* ---------------- Name ändern: noch einmal „beitreten“ mit demselben Gerät, der Server erkennt die Person ---------------- */
function nameMeldung(text) { $('nameMeldung').textContent = text || ''; $('nameMeldung').hidden = !text; }
$('nameKnopf').addEventListener('click', () => {
  nameMeldung('');
  $('nameNeu').value = ich.name;
  $('nameDialog').showModal();
  $('nameNeu').select();
});
$('nameAbbrechen').addEventListener('click', () => $('nameDialog').close());
$('nameForm').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const knopf = ev.target.querySelector('[type=submit]'), name = $('nameNeu').value;
  if (knopf.disabled || !ich) return;
  nameMeldung('');
  if (!name.trim()) { nameMeldung(T.fehler.name); $('nameNeu').focus(); return; }
  knopf.disabled = true;
  try {
    const { status, daten } = await anfrage('beitreten', { name, geraet: kennung });
    if (status === 200 && daten?.sitzung && ich) {
      merken(daten);
      $('ich').textContent = ich.name;
      $('nameDialog').close();
      abfragen();
    } else if (daten?.fehler === 'entfernt') schluss('entfernt');
    else nameMeldung(fehlertext(status, daten));
  } catch (e) { nameMeldung(T.fehler.netz); }
  knopf.disabled = false;
});

/* ---------------- Gemeinsam benutzte Geräte: wer war das? ---------------- */
/** Vergisst die Person auf diesem Gerät. Mit neuer Kennung, sonst hielte der Raum die nächste für dieselbe. */
function abmelden() { clearTimeout(wecker); vergiss(RAUM); ich = null; kennung = geraet(true); }

$('verlassen').addEventListener('click', () => { abmelden(); schluss('verlassen'); });

/** Neuer Tab, aber das Gerät kennt schon jemanden. Erst fragen, ob die Sitzung noch gilt: Wer entfernt wurde, bekommt hier
 *  keine neue Kennung. */
async function wiederkommen() {
  let a = null;
  try { a = await anfrage('stand?seit=0'); } catch (e) { /* gleich noch einmal */ }
  if (a?.status === 403 || a?.daten?.beendet) { hier = true; abfragen(); return; }
  if (a?.status !== 200) { leiste(T.unterbrochen, 'warn'); setTimeout(wiederkommen, 4000); return; }
  leiste('');
  $('wiederTitel').textContent = T.wieder(ich.name);
  $('wiederWeiter').textContent = T.wiederWeiter(ich.name);
  zeigen('wieder');
}
$('wiederWeiter').addEventListener('click', () => { merken(ich); abfragen(); });
$('wiederAndere').addEventListener('click', () => { abmelden(); eingang(); });

/* ---------------- Abfragen ---------------- */
function planen(ms) { clearTimeout(wecker); wecker = setTimeout(abfragen, ms); }

async function abfragen() {
  if (fragt || !ich || !hier || ende) return;
  fragt = true; clearTimeout(wecker);
  let a = null;
  try { a = await anfrage(`stand?seit=${nr}`); } catch (e) { /* keine Verbindung */ }
  fragt = false;
  if (a?.status === 403) { vergiss(RAUM); ich = null; schluss('entfernt'); return; }
  if (a?.status !== 200 || !a.daten) { unterbrochen(); return; }
  fehlschlaege = 0; wegSeit = 0; leiste('');
  if (a.daten.beendet) { vergiss(RAUM); schluss('beendet'); return; }
  anwenden(a.daten);
  planen(document.hidden ? TAKT_VERBORGEN : TAKT);
}

/** Kurze Aussetzer bleiben unsichtbar. Nach 60 s ist der Unterricht vermutlich vorbei, gefragt wird trotzdem weiter:
 *  Wacht der Laptop auf, geht derselbe Link wieder (R13). */
function unterbrochen() {
  fehlschlaege += 1;
  wegSeit = wegSeit || Date.now();
  if (Date.now() - wegSeit > VERMUTLICH_ENDE) leiste(T.vermutlichBeendet, 'err');
  else if (fehlschlaege > 1) leiste(T.unterbrochen, 'warn');
  planen(Math.min(TAKT_HOECHSTENS, TAKT * 1.5 ** (fehlschlaege - 1)));
}

document.addEventListener('visibilitychange', () => { if (!document.hidden) abfragen(); });
window.addEventListener('online', () => abfragen());

function anwenden(d) {
  nr = d.nr;
  if (d.ich) { ich.name = d.ich.name; stumm = d.ich.stumm; $('ich').textContent = d.ich.name; $('nameKnopf').hidden = false; }
  if (d.raum) chatAn = d.raum.chat_an;
  if (d.raum || d.ich) chatSperre();
  if (d.freigaben) { freigaben = d.freigaben; listeZeichnen(); blattPruefen(); }
  if (d.paket || d.antworten) fragenAnwenden(d);
  if ($('raum').hidden) { zeigen('raum'); chatZahl(); }
  if (d.chat) chatAnwenden(d.chat);   // erst sichtbar, sonst lässt sich nicht nach unten rollen
}

function schluss(art) {
  ende = art;
  clearTimeout(wecker);
  const [titel, text] = T.schluss[art];
  $('schlussTitel').textContent = titel; $('schlussText').textContent = text;
  if (art !== 'beendet') blattZu();
  else if (offen) leiste(T.beendetLeiste, 'warn');   // die offene Lernseite darf fertig gelesen werden
  $('ich').textContent = '';
  $('nameKnopf').hidden = true;
  $('nameDialog').close();
  $('zuChat').hidden = true;
  zeigen('schluss');
}

const el = (tag, klasse, text) => {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
};

/* ---------------- Live-Fragen ----------------
   Jeder im eigenen Tempo. Lösung und Erklärung kommen erst mit der Auskunft auf die eigene Antwort (FR-019). */
const offeneFragen = () => (paket ? paket.fragen.filter((f) => !antworten[f.id]).length : 0);
/** Vom Laptop gerendertes HTML; Links öffnen neu, sonst wäre der Raum weg. */
function gerendert(tag, klasse, html) {
  const e = el(tag, klasse);
  e.innerHTML = html;
  e.querySelectorAll('a').forEach((a) => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  return e;
}

function fragenAnwenden(d) {
  const neu = d.paket && d.paket.id !== paket?.id;
  if (d.paket) paket = d.paket.fragen ? d.paket : { ...paket, ...d.paket };
  if (neu) antworten = {};
  if (d.antworten && d.antworten.paket === paket?.id) antworten = d.antworten.fragen;
  if (neu) {
    $('zeichen').innerHTML = paket.zeichen;
    const erste = paket.fragen.findIndex((f) => !antworten[f.id]);
    stelle = erste < 0 ? paket.fragen.length : erste;
  }
  frageZeichnen();
}

function gehe(n) {
  stelle = n;
  frageZeichnen();
  $('fragenTitel').focus({ preventScroll: true });
  $('fragen').scrollIntoView({ block: 'start' });
}

function frageZeichnen() {
  if (!paket) return;
  const n = paket.fragen.length, zu = paket.zustand !== 'offen', offeneZahl = offeneFragen();
  $('fragen').hidden = false;
  $('zuFragen').hidden = zu || !offeneZahl;
  const f = paket.fragen[stelle], a = f && antworten[f.id];
  const jetzt = [paket.id, stelle, zu, !!a, f ? '' : offeneZahl].join();
  if (jetzt === frageGezeigt) return;
  frageGezeigt = jetzt;
  $('fragenStand').textContent = [f ? T.frageVon(stelle + 1, n) : '', zu ? T.fragenZu : ''].filter(Boolean).join(' · ');
  $('frage').replaceChildren(f ? frageKarte(f, a, zu) : ergebnisKarte(n, offeneZahl, zu));
}

function schritt(text, klick, klasse = '') {
  const b = el('button', `btn ${klasse}`.trim(), text);
  b.type = 'button';
  b.addEventListener('click', klick);
  return b;
}

function frageKarte(f, a, zu) {
  const k = el('div', 'karte frage'), n = paket.fragen.length;
  k.append(gerendert('p', 'klein leise', f.thema_html), gerendert('div', 'frage-text prose', f.frage_html));
  const liste = el('div', `optionen${f.art === 'mc' ? '' : ' wf'}`);
  liste.setAttribute('role', 'group');
  const melden = el('p', 'meldung');
  melden.setAttribute('role', 'alert');
  const texte = f.art === 'mc' ? f.optionen_html : [T.wahr, T.falsch];
  const knoepfe = texte.map((t, i) => {
    const b = el('button', 'option');
    b.type = 'button';
    if (f.art === 'mc') b.append(el('span', 'buchstabe', String.fromCharCode(65 + i)), gerendert('div', 'prose', t));
    else b.append(el('span', null, t));
    if (a) {
      const merke = [i === a.richtig && T.richtigeAntwort, i === a.option && T.deineAntwort].filter(Boolean);
      if (i === a.richtig) b.classList.add('richtig'); else if (i === a.option) b.classList.add('falsch');
      if (merke.length) b.append(el('span', 'merke', merke.join(', ')));
    }
    b.disabled = !!a || zu;
    b.addEventListener('click', () => antworte(f, i, knoepfe, melden));
    return b;
  });
  liste.append(...knoepfe);
  k.append(liste, melden);
  if (a) {
    const ok = a.option === a.richtig, box = el('div', `auskunft ${ok ? 'ok' : 'nok'}`);
    box.setAttribute('role', 'status');
    box.append(el('strong', null, ok ? T.warRichtig : T.warFalsch), gerendert('div', 'prose', a.erklaerung_html));
    k.append(box);
  }
  const reihe = el('div', 'reihe schritte');
  if (stelle > 0) reihe.append(schritt(T.zurueckFrage, () => gehe(stelle - 1)));
  const letzte = stelle === n - 1;
  reihe.append(schritt(letzte ? T.ergebnisZeigen : (a || zu ? T.weiter : T.ueberspringen), () => gehe(stelle + 1), a ? 'primary' : ''));
  k.append(reihe);
  return k;
}

function ergebnisKarte(n, offeneZahl, zu) {
  const k = el('div', 'karte frage'), alle = Object.values(antworten);
  k.append(el('h2', null, T.ergebnis(alle.filter((a) => a.option === a.richtig).length, n)));
  if (offeneZahl) k.append(el('p', null, T.ergebnisOffen(offeneZahl)));
  k.append(el('p', 'klein leise', T.ergebnisAnonym));
  const reihe = el('div', 'reihe schritte');
  reihe.append(schritt(T.nochmalAnsehen, () => gehe(0)));
  if (offeneZahl && !zu) reihe.append(schritt(T.offeneFragen, () => gehe(paket.fragen.findIndex((f) => !antworten[f.id])), 'primary'));
  k.append(reihe);
  return k;
}

async function antworte(f, option, knoepfe, melden) {
  if (knoepfe[0].disabled) return;
  const pid = paket.id;
  knoepfe.forEach((b) => { b.disabled = true; });
  knoepfe[option].classList.add('gewaehlt');
  melden.textContent = '';
  let a = null;
  try { a = await anfrage('antwort', { paket: pid, frage: f.id, option }); } catch (e) { /* unten */ }
  if (paket.id !== pid) return;
  if (a?.status === 200 && a.daten) {
    antworten = { ...antworten, [f.id]: a.daten };
    frageZeichnen();
    $('frage').querySelector('.schritte .btn.primary')?.focus({ preventScroll: true });
    return;
  }
  knoepfe[option].classList.remove('gewaehlt');
  if (a?.status === 409) { melden.textContent = T.fragenZu; abfragen(); return; }
  knoepfe.forEach((b) => { b.disabled = false; });
  melden.textContent = T.fehler.antwort;
}
$('zuFragen').addEventListener('click', () => { blattZu(); $('fragen').scrollIntoView({ block: 'start' }); $('fragenTitel').focus({ preventScroll: true }); });

/* ---------------- Chat ----------------
   Alles Fremde nur als Text. Ob eine Nachricht von der Lehrperson ist, sagt nur `von`, nie der Name (FR-023). */
const uhrzeit = (s) => new Date(s * 1000).toLocaleTimeString(LOKAL, { hour: '2-digit', minute: '2-digit' });

function nachricht(n) {
  const li = el('li', n.von === 'lehrperson' ? 'von-lehrperson' : n.von === ich.id ? 'von-mir' : '');
  const kopf = el('p', 'chat-kopf');
  if (n.von === 'lehrperson') kopf.append(el('strong', 'chip', T.lehrperson));
  else kopf.append(el('strong', null, n.name), ...(n.von === ich.id ? [el('span', 'klein', T.du)] : []));
  kopf.append(el('time', null, uhrzeit(n.zeit)));
  li.dataset.id = n.id; li.dataset.von = n.von;
  li.append(kopf, el('p', 'chat-text', n.text));
  return li;
}

function chatAnwenden(c) {
  const liste = $('nachrichten'), unten = liste.scrollHeight - liste.scrollTop - liste.clientHeight < 60;
  if (c.voll) liste.replaceChildren();
  const weg = new Set(c.weg), da = new Set();
  for (const li of [...liste.children]) { if (weg.has(li.dataset.id)) li.remove(); else da.add(li.dataset.id); }
  for (const li of liste.children) if (Object.hasOwn(c.namen, li.dataset.von)) li.querySelector('strong').textContent = c.namen[li.dataset.von];
  const neu = c.neu.filter((n) => !da.has(n.id));
  liste.append(...neu.map(nachricht));
  while (liste.children.length > NACHRICHTEN) liste.firstChild.remove();
  liste.hidden = !liste.children.length;
  $('chatLeer').hidden = !liste.hidden;
  if (unten || c.voll || neu.some((n) => n.von === ich.id)) liste.scrollTop = liste.scrollHeight;
  if (!c.voll) ungelesen += neu.filter((n) => n.von !== ich.id).length;
  chatZahl();
}

/** Gelesen ist, was im Bild war: nicht hinter der Lernseite und nicht in einem anderen Tab. */
function chatZahl() {
  if (chatImBild && !offen && !document.hidden) ungelesen = 0;
  for (const id of ['zuChat', 'zuChatBlatt']) {
    if ($(id).textContent !== T.zuChat(ungelesen)) $(id).textContent = T.zuChat(ungelesen);
    $(id).classList.toggle('neues', ungelesen > 0);
  }
  $('zuChat').hidden = !!ende || $('raum').hidden;
  $('zuChatBlatt').hidden = !ungelesen;
}
new IntersectionObserver((e) => { chatImBild = e[e.length - 1].isIntersecting; chatZahl(); }).observe($('nachrichten'));
document.addEventListener('visibilitychange', chatZahl);

function chatSperre() {
  const grund = stumm ? T.chatStumm : chatAn ? '' : T.chatPausiert;
  $('chatText').disabled = $('chatForm').querySelector('button').disabled = !!grund;
  $('chatMeldung').className = 'meldung leise';
  $('chatMeldung').textContent = grund;
}

function zumChat() {
  blattZu();
  $('chat').scrollIntoView({ block: 'start' });
  $('nachrichten').scrollTop = $('nachrichten').scrollHeight;
  ($('chatText').disabled ? $('chatTitel') : $('chatText')).focus({ preventScroll: true });
}
$('zuChat').addEventListener('click', zumChat);
$('zuChatBlatt').addEventListener('click', zumChat);

$('chatText').placeholder = T.chatFeld;
function chatHoehe() {
  const f = $('chatText');
  f.style.height = 'auto';
  f.style.height = `${f.scrollHeight + 2}px`;
}
$('chatText').addEventListener('input', () => {
  chatHoehe();
  const n = $('chatText').value.length;
  $('chatMeldung').className = 'meldung leise';
  $('chatMeldung').textContent = n > ZEICHEN - 100 ? T.zeichen(n, ZEICHEN) : '';
});
$('chatText').addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); $('chatForm').requestSubmit(); }
});
$('chatForm').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const feld = $('chatText'), knopf = ev.target.querySelector('button'), text = feld.value;
  if (knopf.disabled || !text.trim()) return;
  knopf.disabled = true;
  $('chatMeldung').textContent = '';
  let a = null, fehler = '';
  try { a = await anfrage('chat', { text }); } catch (e) { fehler = T.fehler.netz; }
  knopf.disabled = false;
  if (a?.status === 204) {
    if (feld.value === text) feld.value = '';
    chatHoehe();
  } else if (a) fehler = fehlertext(a.status, a.daten);
  if (a?.status === 403) { stumm = a.daten?.fehler === 'stumm'; chatAn = a.daten?.fehler !== 'pausiert'; chatSperre(); } else if (fehler) {
    $('chatMeldung').className = 'meldung';
    $('chatMeldung').textContent = fehler;
  }
  abfragen();
});

/* ---------------- Material ---------------- */
const adresse = (art, id) => `${BASIS}${art}/${encodeURIComponent(id)}?a=${encodeURIComponent(ich.abruf)}`;

function listeZeichnen() {
  if (ersteListe) freigaben.forEach((f) => { gesehen[f.id] = f.nr; });
  ersteListe = false;
  $('materialLeer').hidden = freigaben.length > 0;
  $('freigaben').replaceChildren(...[...freigaben].sort((a, b) => b.nr - a.nr).map((f) => {
    const li = el('li', 'karte'), seite = f.art === 'lernseite';
    const kopf = el('div', 'karte-text');
    const titel = el('h2', null, f.titel);
    if (gesehen[f.id] !== f.nr) titel.append(' ', el('span', 'chip', f.id in gesehen ? T.aktualisiert : T.neu));
    kopf.append(titel, el('p', 'klein leise', seite ? T.lernseite : `${f.titel.split('.').pop().toUpperCase()}, ${T.groesse(f.groesse)}`));
    const knoepfe = el('div', 'reihe');
    if (seite) {
      const auf = el('a', 'btn primary', T.oeffnen);
      auf.href = '#seite/' + encodeURIComponent(f.id);
      knoepfe.append(auf);
    }
    const laden = el('a', 'btn' + (seite ? '' : ' primary'), T.herunterladen);
    laden.href = adresse('laden', f.id);
    laden.setAttribute('download', '');
    laden.setAttribute('aria-label', `${T.herunterladen}: ${f.titel}`);
    laden.addEventListener('click', () => { if (!seite) gesehen[f.id] = f.nr; });
    knoepfe.append(laden);
    if (seite && GENUT) {
      const b = el('button', 'btn', T.uebernehmen);
      b.type = 'button';
      b.setAttribute('aria-label', `${T.uebernehmen}: ${f.titel}`);
      b.addEventListener('click', () => parent.postMessage({ art: 'genut-uebernehmen', id: f.id, abruf: ich.abruf }, GENUT));
      knoepfe.append(b);
    }
    li.append(kopf, knoepfe);
    return li;
  }));
}

/* ---------------- Lernseite im Rahmen ----------------
   Ohne `allow-same-origin`: Die Seite kommt nicht an Speicher oder Sitzung (R5). Ihren Lernfortschritt bekommt sie über
   den Namen des Rahmens und meldet Änderungen per postMessage. Er bleibt in diesem Browser. */
const standSchluessel = (id) => `${RAUM}:stand:${id}`;

function blattAuf(f) {
  offen = { id: f.id, nr: f.nr };
  gesehen[f.id] = f.nr;
  const r = el('iframe');
  r.setAttribute('sandbox', 'allow-scripts allow-downloads allow-modals allow-popups');
  r.title = f.titel;
  r.name = 'genut-stand:' + (lies(standSchluessel(f.id)) || '{}');
  r.src = `/l/${encodeURIComponent(ich.blick)}/${encodeURIComponent(f.id)}`;   // eigene Adresse, ohne Geheimnis und Abruf
  const laedt = el('p', 'leise blatt-laedt', T.seiteLaedt);
  r.addEventListener('load', () => laedt.remove());
  $('rahmen').replaceChildren(laedt, r);
  $('blattTitel').textContent = f.titel;
  $('neuerStand').hidden = true;
  $('blatt').hidden = false; $('inhalt').inert = true;
  document.documentElement.classList.add('blatt-offen');
  $('zurueck').focus();
  chatZahl();
}

function blattZu() {
  if (!offen) return;
  offen = null;
  $('rahmen').replaceChildren();
  $('blatt').hidden = true; $('inhalt').inert = false;
  document.documentElement.classList.remove('blatt-offen');
  if (location.hash) location.hash = '';
  chatZahl();
  if (ende === 'beendet') leiste('');
  else if (!ende) listeZeichnen();
}

/** Zurückgenommen: schließen. Neuer Stand: anbieten, nicht mitten im Lesen wechseln. */
function blattPruefen() {
  if (!offen) { ort(); return; }
  const f = freigaben.find((x) => x.id === offen.id);
  if (!f) { blattZu(); leiste(T.zurueckgenommen, 'warn'); setTimeout(() => { if (!fehlschlaege && !ende) leiste(''); }, 15000); return; }
  $('neuerStand').hidden = f.nr === offen.nr;
}

/** Die Adresse hinter `#` sagt, was offen ist: So schließt auch die Zurück-Geste die Lernseite. */
function ort() {
  const treffer = /^#seite\/(.+)$/.exec(location.hash);
  if (!treffer) { blattZu(); return; }
  let id = null;
  try { id = decodeURIComponent(treffer[1]); } catch (e) { /* kaputter Anhang am Link: wie eine Lernseite, die es nicht gibt */ }
  const f = freigaben.find((x) => x.id === id && x.art === 'lernseite');
  if (f && offen?.id !== f.id) blattAuf(f);
}
window.addEventListener('hashchange', ort);
$('zurueck').addEventListener('click', blattZu);
$('neuerStand').addEventListener('click', () => { const f = freigaben.find((x) => x.id === offen?.id); if (f) blattAuf(f); });

window.addEventListener('message', (ev) => {
  const rahmen = $('rahmen').querySelector('iframe');
  if (!offen || !rahmen || ev.source !== rahmen.contentWindow || ev.data?.art !== 'genut-stand') return;
  let text;
  try { text = JSON.stringify(ev.data.stand); } catch (e) { return; }
  if (typeof text !== 'string' || !text.startsWith('{') || text.length > STAND_HOECHSTENS) return;
  if (ende !== 'beendet') schreib(standSchluessel(offen.id), text);
});

/* ---------------- Start ---------------- */
if (ich?.sitzung && ich?.abruf && ich?.blick) { if (hier) abfragen(); else wiederkommen(); } else { ich = null; eingang(); }
