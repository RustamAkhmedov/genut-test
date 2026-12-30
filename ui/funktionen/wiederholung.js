// „Heute fällig“ (Feature 017, US5). Wird von ui/app.js als Modul geladen: export function start(hooks).
// Karten kommen fertig gerendert vom Server (genut/funktionen/wiederholung/routen.py, HTML darin ist schon Text),
// alles andere geht über textContent.
import { datum, t } from '../sprache.js?v=19';

let H = null;
let runde = null;   // laufende Runde: { ziel, karten, geschafft, gesamt, offen, sendet, projekte }

function el(tag, klasse, text) {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
}
function gerendert(klasse, html) {
  const e = el('div', klasse);
  e.innerHTML = html;
  e.querySelectorAll('a').forEach((a) => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  return e;
}
/** Zeichenvorrat der Formeln: Die Karten verweisen nur darauf. Ohne die ID, die auch das MathJax der App benutzt. */
function vorrat(html) {
  const z = gerendert(null, html);
  z.hidden = true;
  z.querySelectorAll('#MJX-SVG-global-cache').forEach((e) => e.removeAttribute('id'));   // je Lauf im Server einer
  return z;
}
const zuProjekten = () => ({ text: t('Zu den Projekten'), klick: () => { location.hash = '#/'; } });

/* ---------------- Seite ---------------- */
async function seite(ziel, nochmal = []) {
  const d = await H.api('GET', '/wiederholung/heute');
  const aktiv = new Set(d.projekte.filter((p) => p.aktiv).map((p) => p.slug));
  const karten = [...d.karten, ...nochmal.filter((k) => aktiv.has(k.projekt))];
  const kopf = el('div', 'kopfzeile'), titel = el('div');
  titel.append(el('h1', null, t('Heute fällig')), el('p', 'muted', t('Karteikarten und Vokabeln aus deinen Projekten. Was du weißt, kommt immer seltener, was du nicht weißt, morgen wieder.')));
  kopf.append(titel);
  // Karten vom vorigen Laden (`nochmal`) brauchen den alten Vorrat weiter
  const alte = nochmal.length ? [...ziel.querySelectorAll('.wh-vorrat')] : [];
  const neu = vorrat(d.zeichen); neu.classList.add('wh-vorrat');
  const buehne = el('section', 'wh-buehne');
  const ohne = d.ohne.length ? [el('p', 'hinweis-box', t('Von diesen Projekten fehlen die Karten, eine Formel darin lässt sich nicht umwandeln: {namen}', { namen: d.ohne.join(', ') }))] : [];
  ziel.replaceChildren(...alte, neu, kopf, ...ohne, buehne);
  runde = { ziel, karten, geschafft: 0, gesamt: karten.length, offen: false, sendet: false, buehne };
  if (d.projekte.length) ziel.append(projektWahl(d.projekte));
  if (karten.length) karteZeigen(false); else fertigZeigen(d);
}

function fertigZeigen(d) {
  const ohne = !d.projekte.length, abgewaehlt = !ohne && d.projekte.every((p) => !p.aktiv);
  const [titel, text] = ohne ? [t('Noch keine Karten'), t('Karteikarten entstehen mit jeder Lernseite. Danach findest du sie hier.')]
    : abgewaehlt ? [t('Alle Projekte abgewählt'), t('Wähle unten mindestens ein Projekt aus.')]
      : [t('Für heute fertig'), d.naechster ? t('Die nächsten Karten kommen am {datum}.', { datum: datum(d.naechster, { weekday: 'long', day: 'numeric', month: 'long' }) }) : ''];
  runde.buehne.replaceChildren(H.leer({ titel, text, aktion: zuProjekten() }));
}

function projektWahl(projekte) {
  const aussen = el('details', 'wh-projekte'), liste = el('div', 'wh-projektliste');
  aussen.append(el('summary', null, t('Projekte auswählen ({aktiv} von {alle})', { aktiv: projekte.filter((p) => p.aktiv).length, alle: projekte.length })), liste);
  for (const p of projekte) {
    const zeile = el('label', 'wh-projekt'), haken = el('input');
    haken.type = 'checkbox'; haken.checked = p.aktiv; haken.autocomplete = 'off';
    haken.onchange = async () => {
      haken.disabled = true;
      try {
        await H.api('PUT', `/wiederholung/${encodeURIComponent(p.slug)}/aktiv`, { aktiv: haken.checked });
        const { ziel, karten } = runde;
        await seite(ziel, karten.filter((k) => k.nochmal));
        const wieder = ziel.querySelector('.wh-projekte');
        wieder.open = true;
        wieder.querySelectorAll('input')[projekte.indexOf(p)]?.focus();
      } catch (e) { haken.disabled = false; haken.checked = p.aktiv; H.toast(e.message, true); }
    };
    zeile.append(haken, el('span', 'wh-name', p.name),
      el('span', 'klein muted', p.karten === 1 ? t('1 Karte') : t('{anzahl} Karten', { anzahl: p.karten })));
    liste.append(zeile);
  }
  return aussen;
}

/* ---------------- Karte ---------------- */
function karteZeigen(fokus = true) {
  const k = runde.karten[0];
  runde.offen = false;
  const stand = el('div', 'wh-stand'), balken = el('div', 'wh-balken'), fuell = el('span');
  stand.append(el('span', null, t('{geschafft} von {gesamt} geschafft', { geschafft: runde.geschafft, gesamt: runde.gesamt })), balken);
  balken.setAttribute('aria-hidden', 'true');
  fuell.style.width = `${(100 * runde.geschafft) / runde.gesamt}%`;
  balken.append(fuell);

  const karte = el('article', 'block wh-karte'), kopf = el('div', 'wh-karte-kopf');
  karte.tabIndex = -1;
  kopf.append(el('span', 'wh-name', k.projekt_name));
  if (k.nochmal) kopf.append(el('span', 'chip', t('noch einmal'))); else if (k.neu) kopf.append(el('span', 'chip', t('neu')));
  karte.append(kopf, gerendert('wh-prosa wh-vorne', k.vorne));

  const knoepfe = el('div', 'wh-knoepfe'), umdrehen = el('button', 'btn primary', t('Umdrehen'));
  umdrehen.type = 'button'; umdrehen.onclick = umdrehenKlick;
  knoepfe.append(umdrehen);
  runde.buehne.replaceChildren(stand, karte, knoepfe, el('p', 'klein muted wh-tasten', t('Tastatur: Leertaste dreht um, 1 = nicht gewusst, 2 = gewusst.')));
  if (fokus) karte.focus({ preventScroll: true });
}

function umdrehenKlick() {
  if (runde.offen) return;
  runde.offen = true;
  const hinten = gerendert('wh-prosa wh-hinten', runde.karten[0].hinten);
  hinten.tabIndex = -1;
  runde.buehne.querySelector('.wh-karte').append(hinten);
  const knopf = (klasse, text, gewusst) => {
    const b = el('button', klasse, text);
    b.type = 'button'; b.onclick = () => antworten(gewusst);
    return b;
  };
  runde.buehne.querySelector('.wh-knoepfe').replaceChildren(knopf('btn', t('Nicht gewusst'), false), knopf('btn primary', t('Gewusst'), true));
  hinten.focus({ preventScroll: true });
}

async function antworten(gewusst) {
  const r = runde, k = r.karten[0];
  if (r.sendet || !r.offen) return;
  r.sendet = true;
  r.buehne.querySelectorAll('.wh-knoepfe button').forEach((b) => { b.disabled = true; });
  let weg = false;
  try {
    await H.api('POST', `/wiederholung/${encodeURIComponent(k.projekt)}/${encodeURIComponent(k.id)}`, { gewusst });
  } catch (e) {
    H.toast(e.message, true);
    weg = e.status === 404;   // inzwischen gelöscht: überspringen
    if (!weg) {
      r.sendet = false;
      r.buehne.querySelectorAll('.wh-knoepfe button').forEach((b) => { b.disabled = false; });
      return;
    }
  }
  r.sendet = false;
  if (r !== runde || !r.ziel.contains(r.buehne)) return;   // Seite inzwischen verlassen
  r.karten.shift();
  if (weg) r.gesamt -= 1;
  else if (gewusst) r.geschafft += 1;
  else r.karten.push({ ...k, nochmal: true });
  if (r.karten.length) karteZeigen();
  else try { await seite(r.ziel); } catch (e) { H.toast(e.message, true); }
}

/* ---------------- Tastatur ---------------- */
function taste(ev) {
  if (!runde?.karten.length || !runde.buehne.isConnected || ev.repeat || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (document.querySelector('dialog[open]') || ev.target.closest?.('input,select,textarea,[contenteditable]')) return;
  const aufKnopf = ev.target.closest?.('button,a,summary');   // dort haben Leertaste und Eingabe schon eine Bedeutung
  if (!runde.offen && (ev.key === ' ' || ev.key === 'Enter') && !aufKnopf) { ev.preventDefault(); umdrehenKlick(); }
  else if (runde.offen && (ev.key === '1' || ev.key === '2')) { ev.preventDefault(); antworten(ev.key === '2'); }
}

/* ---------------- Startseite ---------------- */
async function startseite(ort) {
  try {
    const { faellig, neu } = await H.api('GET', '/wiederholung/zahl');
    const summe = faellig + neu;
    ort.querySelector('.wh-start')?.remove();
    if (!summe) return;
    const a = el('a', 'btn wh-start', t('Heute fällig'));
    a.href = '#/wiederholung';
    a.append(el('span', 'wh-zahl', summe));
    a.setAttribute('aria-label', summe === 1 ? t('Heute fällig: 1 Karte') : t('Heute fällig: {anzahl} Karten', { anzahl: summe }));
    ort.append(a);
  } catch { /* nur ein Hinweis: ohne Zahl geht es über das Menü */ }
}

export function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-wiederholung]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/wiederholung.css'; l.dataset.wiederholung = '1';
    document.head.appendChild(l);
  }
  H.menue({ text: t('Heute fällig'), href: '#/wiederholung' });
  H.route('wiederholung', (_, ziel) => seite(ziel));
  H.bereich('projektliste-aktionen', startseite);
  document.addEventListener('keydown', taste);
  // Ein zweites Fenster oder der nächste Tag: Kommt das Fenster wieder nach vorne, stimmt die Zahl
  window.addEventListener('focus', () => { const a = document.querySelector('.wh-start'); if (a) startseite(a.parentElement); });
}
