// gen_Ut – Werkzeug-UI (Vanilla JS, kein Build).
import { vorgangZeigen, vorgangHelfer, alleStoppen, laufendeVorgaenge } from './vorgang.js?v=20';
import { HILFE, hilfeEinsetzen, hilfeErgaenzen, leer } from './hilfe.js?v=20';
import { ZEICHNUNG } from './zeichnungen.js?v=20';
import { einstellungenStart, seiteEinstellungen } from './einstellungen.js?v=20';
import { hinweiseStart, popupPruefen, hinweiseVorAuftrag, hinweisModul, mitHinweis } from './hinweise.js?v=20';
import { faecherStart, schuleBeimStart, fachAuswahlHtml, fachMerken } from './faecher.js?v=20';
import { fortschrittStart, fortschrittAbgleichen, vorschauLaden } from './fortschritt.js?v=20';
import { anzahl as markierungenZahl, umschalten as markierungUmschalten, blockZeilen, texStellen, ersetzeStellen, ueberschriften as ueberschriftenListe } from './markierung.js?v=20';
import { inSeiten, seitenWaehlen } from './seitenwahl.js?v=20';
import { datum, SPRACHE, t, zahl, zeit } from './sprache.js?v=20';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const app = $('#app');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ---------------- API ---------------- */
async function api(method, path, body, roh = false) {
  // Kein Abschnitt darf `.` oder `..` sein (auch als %2e): Der Browser löst sie vor dem Senden auf.
  if (/(^|[\/\\])(\.|%2e){1,2}([\/\\?#]|$)/i.test(path.split(/[?#]/)[0])) throw new Error(t('Ungültige Kennung'));
  const opt = { method, headers: { 'X-Genut': '1' } };  // Schreibschutz (genut/schutz.py)
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = roh ? body : JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
  const r = await fetch('/api' + path, opt);
  let daten = null;
  try { daten = await r.json(); } catch (e) { /* kein JSON */ }
  if (!r.ok) {
    const d = daten && daten.detail;
    const err = new Error(typeof d === 'string' ? d : (d && d.fehler ? d.fehler.join('\n') : `HTTP ${r.status}`));
    err.detail = d; err.status = r.status;
    if (daten && typeof daten.hinweis === 'string') err.hinweis = daten.hinweis;   // 409: ein Hinweis ist noch zu lesen (010)
    throw err;
  }
  return daten;
}

function toast(text, fehler = false) {
  const feld = $('#toast');
  feld.textContent = text; feld.className = fehler ? 'fehler' : ''; feld.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { feld.hidden = true; }, fehler ? 6000 : 2600);
}

/** Eigener Bestätigungsdialog (statt window.confirm). */
function frage(titel, html, ja = 'OK', gefahr = false, nein = t('Abbrechen')) {
  return new Promise((resolve) => {
    const d = $('#dlg'), f = $('#dlgForm');
    f.innerHTML = `<h2>${esc(titel)}</h2><div>${html}</div>
      <div class="reihe ende"><button class="btn" value="nein" formnovalidate>${esc(nein)}</button><button class="btn ${gefahr ? 'gefahr' : 'primary'}" value="ja">${esc(ja)}</button></div>`;
    d.onclose = () => resolve(d.returnValue === 'ja');
    // Enter in einem Textfeld bestätigt (letzter Knopf), statt den ersten Knopf „Abbrechen“ auszulösen
    f.onkeydown = (ev) => { if (ev.key === 'Enter' && ev.target.matches('input')) { ev.preventDefault(); f.querySelector('button[value="ja"]').click(); } };
    d.returnValue = ''; d.showModal();
  });
}

vorgangHelfer({ frage, toast });

// Fenster schließen oder neu laden, während ein Vorgang läuft: Standardfrage des Browsers (Feature 013). Mit dem
// App-Fenster endet genUt, der Vorgang wäre abgebrochen.
window.addEventListener('beforeunload', (e) => { if (laufendeVorgaenge() > 0) { e.preventDefault(); e.returnValue = ''; } });

/* ---------------- Mini-Markdown für die Transkript-Vorschau ---------------- */
function mdHtml(md, bildUrl) {
  const tex = [];
  let s = ersetzeStellen(md, texStellen(md), (m) => { tex.push(m); return `\u0001${tex.length - 1}\u0001`; });
  const zeilen = s.split('\n');
  const out = []; let liste = null, absatz = [];
  // Markierungen (Feature 012): <mark>…</mark> außerhalb von Inline-Code wird vor dem Escapen durch eigene Zeichen
  // ersetzt (\u0002 auf, \u0003 zu) und erst danach zu <mark class="markiert">. Alles andere bleibt escapter Text.
  const inline = (text) => esc(text.replace(/[\u0002\u0003]/g, '').split(/(`[^`]*`)/)
    .map((x, i) => (i % 2 ? x : x.replace(/<mark>/gi, '\u0002').replace(/<\/mark>/gi, '\u0003'))).join(''))
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/~~(.+?)~~/g, '<s>$1</s>').replace(/(^|\W)\*(.+?)\*/g, '$1<em>$2</em>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\u0002([^\u0002\u0003]*?)\u0003/g, (_, x) => (x.replace(/<[^>]*>/g, '').trim() ? `<mark class="markiert">${x}</mark>` : x))
    .replace(/[\u0002\u0003]/g, '')
    .replace(/\[\?unleserlich\?\]/g, `<mark class="unsicher">${t('unleserlich')}</mark>`).replace(/\[\?\]/g, '<mark class="unsicher">?</mark>');
  const bloecke = blockZeilen(s);
  const flush = () => { if (absatz.length) { out.push('<p>' + absatz.map(inline).join('<br>') + '</p>'); absatz = []; } if (liste) { out.push(`</${liste}>`); liste = null; } };
  const zellen = (z) => z.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  for (let i = 0; i < zeilen.length; i++) {
    const z = zeilen[i];
    let m;
    if (z.trim().startsWith('```')) {   // Code-Zaun: alles darin ist Text, auch <mark>
      flush();
      const code = [];
      for (i++; i < zeilen.length && !zeilen[i].trim().startsWith('```'); i++) code.push(zeilen[i]);
      out.push(`<pre class="code"><code>${esc(code.join('\n'))}</code></pre>`);
      continue;
    }
    const grenze = bloecke.get(i);
    if (grenze) {   // Zeile nur mit <mark> bzw. </mark>
      if (grenze === 'auf') { flush(); out.push('<div class="markiert-block">'); }
      else if (grenze === 'zu') { flush(); out.push('</div>'); }
      continue;
    }
    if (/^\s*\|/.test(z) && /^\|?\s*:?-{2,}/.test((zeilen[i + 1] || '').trimStart())) {
      flush();
      const kopf = zellen(z); i += 2;
      const rows = [];
      while (i < zeilen.length && /^\s*\|/.test(zeilen[i])) rows.push(zellen(zeilen[i++]));
      i--;
      out.push('<table><thead><tr>' + kopf.map(c => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>' +
        rows.map(r => '<tr>' + r.map(c => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
      continue;
    }
    if ((m = /^\[\[SKIZZE (.*)\]\]\s*$/.exec(z.trim()))) {
      flush();
      const foto = (/foto=(\S+)/.exec(m[1]) || [])[1], beschr = (/beschreibung="([^"]*)"/.exec(m[1]) || [])[1] || 'ohne Beschreibung';
      out.push(foto && bildUrl ? `<figure class="skizze skizze-bild"><img src="${esc(bildUrl(foto))}" alt="" loading="lazy"><figcaption>${esc(beschr)}</figcaption></figure>`
        : `<div class="skizze">${t('Skizze: {beschr}', { beschr: esc(beschr) })}</div>`);
      continue;
    }
    if ((m = /^(#{1,4})\s+(.*)$/.exec(z))) { flush(); out.push(`<h${m[1].length + 1}>${inline(m[2])}</h${m[1].length + 1}>`); continue; }
    if ((m = /^\s*([-*]|\d+[.)])\s+(.*)$/.exec(z))) {
      if (absatz.length) { out.push('<p>' + absatz.map(inline).join('<br>') + '</p>'); absatz = []; }
      const typ = /\d/.test(m[1]) ? 'ol' : 'ul';
      if (liste !== typ) { if (liste) out.push(`</${liste}>`); out.push(`<${typ}>`); liste = typ; }
      out.push(`<li>${inline(m[2])}</li>`); continue;
    }
    if (!z.trim()) { flush(); continue; }
    if (liste) { out.push(`</${liste}>`); liste = null; }
    absatz.push(z);
  }
  flush();
  return out.join('\n').replace(/\u0001(\d+)\u0001/g, (_, i) => esc(tex[+i]));
}
// Abschnitte (gleiche Regeln wie genut/einlesen.py: abschnitte_filtern)
function abschnitteFiltern(md, aus) {
  if (!aus.length) return md;
  const zeilen = md.split('\n'), weg = new Set(aus), behalten = zeilen.map(() => true);
  ueberschriftenListe(md).forEach(u => { if (weg.has(u.text)) for (let i = u.zeile; i < u.ende; i++) behalten[i] = false; });
  return zeilen.filter((_, i) => behalten[i]).join('\n');
}
// MathJax-Aufrufe nacheinander; Elemente, die inzwischen aus dem DOM entfernt wurden, überspringen
// (sonst misst MathJax in abgelösten Knoten und erzeugt SVGs mit NaN-Größen).
let mjKette = Promise.resolve();
function typeset(el) {
  if (!window.MathJax || !MathJax.typesetPromise) return mjKette;
  mjKette = mjKette.then(() => {
    if (!el.isConnected) return null;
    MathJax.typesetClear([el]);
    return MathJax.typesetPromise([el]);
  }).catch(() => { /* TeX-Fehler zeigt MathJax selbst an */ });
  return mjKette;
}

/* ---------------- Jobs (Fortschrittsanzeige in ui/vorgang.js) ---------------- */
/** Ein Modul hat den Auftrag vor dem Start abgelehnt (und selbst gemeldet, warum). */
class StillerAbbruch extends Error {}
/** Fehler als Meldung zeigen; ein stiller Abbruch bleibt ohne Meldung. */
const fehlerMelden = (e) => { if (!(e instanceof StillerAbbruch)) toast(e.message, true); };
/** Fragt die vorAuftrag-Hooks nacheinander; beim ersten `false` wird nicht gestartet. */
async function auftragErlaubt(slug, auftrag) {
  const modell = auftrag.modell || (await api('GET', `/projekte/${slug}`)).modell;
  // Zuerst die Hinweise (Starthinweis, Hinweis der KI), dann die Prüfungen der Module
  if (await hinweiseVorAuftrag({ art: auftrag.art, slug, modell }) === false) return false;
  if (await textmengeErlaubt(slug, auftrag, modell) === false) return false;
  for (const fn of VOR_AUFTRAG) {
    if (await fn({ art: auftrag.art, slug, modell }) === false) return false;
  }
  return true;
}
/** Sehr viel Text in einer Anfrage (Feature 021): warnen, weitermachen bleibt möglich. */
async function textmengeErlaubt(slug, auftrag, modell) {
  if (!['generieren', 'ergaenzen'].includes(auftrag.art)) return true;
  const m = await api('GET', `/projekte/${slug}/textmenge?art=${auftrag.art}&neu=${Boolean(auftrag.neu)}`);
  if (!m.zu_viel) return true;
  const rat = auftrag.art === 'ergaenzen' || auftrag.neu
    ? t('Dabei gehen alle Texte dieses Projekts noch einmal an die KI. Für ein weiteres Kapitel nimm im Schritt Fotos „Weitere Seiten“ und dann „Generieren“, das schickt nur das neue.')
    : t('Besser geht es kapitelweise: Lass im Schritt Fotos nur ein Kapitel übrig, erzeuge die Lernseite und hol das nächste über „Weitere Seiten“ dazu. Es kommt auf dieselbe Lernseite.');
  return frage(t('Das ist sehr viel Text'), `<p>${t('An die KI gehen rund {seiten} volle Seiten auf einmal. Mit {ki} empfiehlt genUt höchstens etwa {grenze}, sonst wird die Lernseite oberflächlich oder bricht ab.',
    { seiten: inSeiten(m.zeichen), ki: esc(kiName(modell)), grenze: inSeiten(m.grenze) })}</p><p>${rat}</p>`, t('Trotzdem weitermachen'));
}
async function jobStarten(slug, auftrag, ziel, optionen = {}) {
  if (!await auftragErlaubt(slug, auftrag)) throw new StillerAbbruch(t('Auftrag nicht gestartet'));
  const { job_id } = await mitHinweis(() => api('POST', `/projekte/${slug}/jobs`, auftrag), () => new StillerAbbruch(t('Hinweis nicht bestätigt')));
  return vorgangZeigen(ziel, job_id, optionen);
}
/** Meldungstext zum Ende eines Vorgangs (Fehler: Titel statt Rohtext). */
const endeText = (e) => (e.typ === 'abgebrochen' ? t('Abgebrochen') : (e.titel || e.text || t('Der Vorgang ist fehlgeschlagen.')));

/* ---------------- Fächer ---------------- */
let FAECHER = [];
/** Bei jedem Seitenwechsel neu: Wahl, eigene Fächer und Projekte (Import) können sich geändert haben (014). */
async function faecherLaden() {
  try { FAECHER = await api('GET', '/faecher'); } catch (e) {
    if (!FAECHER.length) FAECHER = [{ key: 'mathe', name: t('Mathematik'), kurz: 'AM', profil: 'mathe_nw', profil_name: t('Mathematik & Naturwissenschaften'), aktiv: true }];
  }
  return FAECHER;
}
/** Fach eines Projekts, auch abgewählt oder selbst angelegt; unbekannte Schlüssel (Import) gelten als „Allgemein“. */
const fachVon = (k) => FAECHER.find(f => f.key === k) || FAECHER.find(f => f.key === 'sonstiges') || { name: t('Allgemein'), profil: 'wissen' };
const fachName = (k) => fachVon(k).name;

/* ---------------- KI-Version (aus config.toml) ---------------- */
const MODELL_NAME = { claude_code: 'Claude', gemini: 'Gemini', ollama: t('Lokal (Ollama)') };
let KI = { standard: 'claude_code', auswahl: ['claude_code', 'gemini'], gemini_schluessel: false, pages: false, api_profile: [], cli_profile: [], anbieter: false };
const istApi = (ki) => typeof ki === 'string' && ki.startsWith('api:');
const istCli = (ki) => typeof ki === 'string' && ki.startsWith('cli:');
/** „Weitere Anbieter“: API-Profile (api:…) und Abo-Programme (cli:…). */
const istWeitere = (ki) => istApi(ki) || istCli(ki);
/** Ist die KI im Schalter angeheftet (`[modell] auswahl`)? Profile bekommen dann einen eigenen Knopf. */
const istAngeheftet = (status, ki) => (status.auswahl || []).includes(ki);
/** Alle Profile der „Weiteren Anbieter“ (erst API, dann Abo-Programme). */
const weitereProfile = (status) => [...(status.api_profile || []), ...(status.cli_profile || [])];
/** Anzeigename einer KI-Kennung; Profile mit ihrem Namen, Abo-Programme mit „(Abo)“ (von außen: nur als Text weiterverwenden). */
const kiName = (ki) => {
  if (istWeitere(ki)) {
    const p = weitereProfile(KI).find(x => x.ki === ki);
    return p ? p.name + (istCli(ki) ? ' ' + t('(Abo)') : '') : t('{ki} (nicht vorhanden)', { ki });
  }
  return MODELL_NAME[ki] || ki;
};
async function kiLaden() {
  try { KI = await api('GET', '/ki'); } catch (e) { /* Standardwerte */ }
  return KI;
}
const modellOptionen = (gewaehlt) => [...new Set([...KI.auswahl, ...weitereProfile(KI).filter(p => p.bereit).map(p => p.ki), gewaehlt])].filter(Boolean)
  .map(m => `<option value="${esc(m)}" ${m === gewaehlt ? 'selected' : ''}>${esc(kiName(m))}</option>`).join('');

/* ---------------- Module (entfernbare Funktionen, ui/funktionen/<name>.js) ---------------- */
const MODUL_ROUTEN = {};
const MODUL_SCHRITTE = [];
const KI_SCHALTER = [];
const VOR_AUFTRAG = [];
const BEREICHE = {};
let API_EINRICHTEN = null;
/** Ruft alle für `name` angemeldeten Funktionen mit (element, daten) auf. Fehler werden gemeldet, ohne abzubrechen. */
function bereichFuellen(name, element, daten) {
  return Promise.all((BEREICHE[name] || []).map(async (fn) => {
    try { await fn(element, daten); } catch (e) { console.error(e); toast(t('Modul: {grund}', { grund: e?.message || e }), true); }
  }));
}
function menueEintrag({ text, href }) {
  const a = document.createElement('a');
  a.href = href; a.textContent = text;
  $('header.kopf nav').appendChild(a);
}
const HOOKS = {
  api, esc, toast, frage,
  menue: menueEintrag,
  route: (name, fn) => { MODUL_ROUTEN[name] = fn; },
  // Projektschritt nach der Formelsammlung: sichtbar(p) -> bool, fn(p, ziel, extra) zeichnet den Inhalt.
  schritt: (name, titel, sichtbar, fn) => { MODUL_SCHRITTE.push({ name, titel, sichtbar, fn }); },
  zeigeVorschau: (slug, thema_id) => { location.hash = `#/p/${slug}/vorschau/${thema_id}`; },
  // Nach jedem Zeichnen des KI-Schalters: fn(knoepfe, status), knoepfe = {name: button}. Klick über button.onclick ersetzen.
  kiSchalter: (fn) => { KI_SCHALTER.push(fn); },
  // Vor jedem Auftrag: fn({art, slug, modell}) -> false bricht still ab (das Modul zeigt die Meldung selbst).
  vorAuftrag: (fn) => { VOR_AUFTRAG.push(fn); },
  bereich: (name, fn) => { (BEREICHE[name] = BEREICHE[name] || []).push(fn); },
  bereichFuellen,
  // Hinweise (Feature 010): vor einem KI-Auftrag eines Moduls; bei 409 mit `hinweis` den Hinweis zeigen und einmal neu versuchen.
  hinweiseVorAuftrag, hinweiseWiederholen: mitHinweis,
  // Eigener Hinweis eines Moduls (`hinweise.eintragen`): hinweisModul(kennung, textAbbrechen) -> Promise<bool> (Feature 013).
  hinweisModul,
  // Hilfe (Feature 010): eigene Hilfetexte eintragen; leere Ansicht (Titel, Text, optional ein Knopf) bauen.
  hilfe: hilfeErgaenzen,
  hilfeEinsetzen,   // für Module mit eigenem Dialog (außerhalb von #app und #dlg)
  leer,
  diagrammeZeichnen,
  // Fortschrittsanzeige eines Vorgangs (008) für Module: vorgang(ziel, jobId, {rueckfrage, zusammenfassung}) -> Promise.
  vorgang: vorgangZeigen,
  // Auftrag an die KI (Feature 016): Hinweise, Prüfungen der Module, Fortschritt und Abbrechen wie überall. Liefert das
  // Ende des Vorgangs, oder `null`, wenn er gar nicht gestartet ist (das ist dann schon gemeldet).
  auftrag: async (...a) => { try { return await jobStarten(...a); } catch (e) { if (e instanceof StillerAbbruch) return null; throw e; } },
  endeText,
  // Feature 011: Nach dem Start der Deinstallation beendet sich der Server. Beendet alle EventSources und Abfragen,
  // zeichnet nichts mehr neu und sperrt die Kopfzeile (kein Klick löst noch eine Anfrage aus).
  alleStoppen: () => { SERVER_WEG = true; alleStoppen(); document.querySelector('header.kopf').inert = true; },
  // Modul „anbieter“: fn() öffnet den Einrichten-Dialog („+ Neue KI einrichten“ bzw. „API“ ohne API-Profile).
  apiEinrichten: (fn) => { API_EINRICHTEN = fn; },
  // Nach einer Änderung an KI oder API-Profilen: Schalter (und im Projekt die Seite) neu zeichnen.
  kiGeaendert: async () => { await kiSchalterZeigen(); if (aktuellesProjekt() || location.hash.startsWith('#/einstellungen')) await route(); },
};
async function moduleLaden() {
  const ki = await kiLaden();
  for (const name of ki.module || []) {
    try {
      const m = await import(`/ui/funktionen/${name}.js`);
      await m.start(HOOKS);
    } catch (e) { toast(t('Modul „{name}“ konnte nicht geladen werden: {grund}', { name, grund: e.message }), true); }
  }
}
const MODULE_BEREIT = moduleLaden();

/* ---------------- Router ---------------- */
let SERVER_WEG = false;   // Deinstallation gestartet: kein Neuzeichnen, keine Anfragen mehr
async function route() {
  await MODULE_BEREIT;
  if (SERVER_WEG) return;
  const hinweis = $('[data-bereich="kopf-hinweis"]');
  hinweis.replaceChildren();
  bereichFuellen('kopf-hinweis', hinweis, { slug: aktuellesProjekt() });
  await Promise.all([faecherLaden(), fortschrittAbgleichen()]);   // erst zurückholen, dann kann sich eine Vorschau öffnen
  const teile = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  $$('header.kopf nav a').forEach(a => {   // aktuelle Seite im Menü; Projekte gehören zu „Projekte“
    const ort = a.getAttribute('href').replace(/^#\/?/, '').split('/')[0];
    if (ort === (teile[0] === 'p' ? '' : teile[0] || '')) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  if (teile[0] !== 'p') delete document.documentElement.dataset.profil;   // nur in Projekten gilt ein Fach-Akzent
  try {
    if (!teile.length) return await seiteProjekte();
    if (teile[0] === 'einstellungen') return await seiteEinstellungen(teile[1], app);
    if (teile[0] === 'p' && teile[1]) return await seiteProjekt(teile[1], teile[2], teile[3]);
    if (MODUL_ROUTEN[teile[0]]) return await MODUL_ROUTEN[teile[0]](teile.slice(1), app);
    location.hash = '#/';
  } catch (e) {
    app.innerHTML = `<div class="karte eng"><h2>${t('Fehler')}</h2><p>${esc(e.message)}</p><a href="#/">${t('Zur Übersicht')}</a></div>`;
  }
}
window.addEventListener('hashchange', route);

/* ---------------- Hilfe-Symbole (ui/hilfe.js): jeder Platzhalter `[data-hilfe]` wird zum „?“ ---------------- */
// Die Seiten und Dialoge bauen ihren Inhalt erst nach und nach auf: ein Beobachter erledigt das nach jeder Änderung.
let hilfeGeplant = false;
function hilfePlanen() {
  if (hilfeGeplant) return;
  hilfeGeplant = true;
  queueMicrotask(() => { hilfeGeplant = false; hilfeEinsetzen(app); hilfeEinsetzen($('#dlg')); });
}
new MutationObserver(hilfePlanen).observe(app, { childList: true, subtree: true });
new MutationObserver(hilfePlanen).observe($('#dlg'), { childList: true, subtree: true });
hilfeEinsetzen($('header.kopf'));   // der KI-Schalter steht schon in index.html

/** Leere Ansicht aus den Texten in `HILFE` (`leer.<name>.titel` und `leer.<name>`); `aktion` und `zweite` = { text, klick } oder null. */
const leereAnsicht = (name, aktion = null, zweite = null) => {
  const el = leer({ titel: HILFE[`leer.${name}.titel`], text: HILFE[`leer.${name}`], aktion, zweite });
  if (ZEICHNUNG[name]) el.insertAdjacentHTML('afterbegin', ZEICHNUNG[name]);
  return el;
};
const zuSchritt = (slug, schritt) => () => { location.hash = `#/p/${slug}/${schritt}`; };

/* ---------------- KI-Auswahl (Kopfzeile) ----------------
   Außerhalb eines Projekts: Standard für neue Projekte. In einem Projekt: zusätzlich die KI dieses Projekts. */
function aktuellesProjekt() {
  const teile = location.hash.replace(/^#\/?/, '').split('/');
  return teile[0] === 'p' && teile[1] ? teile[1] : null;
}

let apiOffen = false;   // „Weitere Anbieter“ angeklickt: Auswahlfeld zeigen
let letzteApi = null;   // zuletzt gewählte KI der weiteren Anbieter (API oder Abo-Programm)

/** Auswahlfeld der Profile (API und Abo-Programme); „+ Neue KI einrichten“ nur mit Modul, „⚠ Profil fehlt“ bei fehlendem Profil. */
function apiWahlBauen(status, wert) {
  const sel = document.createElement('select');
  sel.className = 'ki-api-wahl'; sel.setAttribute('aria-label', t('Weitere Anbieter'));
  const alle = weitereProfile(status);
  const profile = alle.filter(p => !istAngeheftet(status, p.ki));   // Angeheftete haben einen eigenen Knopf
  const fehlt = istWeitere(wert) && !alle.some(p => p.ki === wert && p.bereit);
  if (fehlt) {
    const o = document.createElement('option');
    o.value = '__fehlt__'; o.textContent = t('⚠ Profil fehlt'); o.disabled = true; o.selected = true;
    sel.appendChild(o);
    sel.title = t('Dieses Projekt nutzt ein Profil, das es hier nicht gibt. Wähle eine andere KI.');
  }
  for (const p of profile) {
    const o = document.createElement('option');
    const abo = istCli(p.ki);
    o.value = p.ki; o.textContent = p.name + (abo ? ' ' + t('(Abo)') : '') + (p.bereit ? '' : (abo ? ' ' + t('(Programm fehlt)') : ' ' + t('(kein Schlüssel)'))); o.disabled = !p.bereit;
    if (!fehlt && p.ki === wert) o.selected = true;
    sel.appendChild(o);
  }
  if (status.anbieter) {
    const o = document.createElement('option');
    o.value = '+neu'; o.textContent = t('+ Neue KI einrichten');
    sel.appendChild(o);
  }
  if (!fehlt && !profile.some(p => p.ki === wert)) sel.selectedIndex = -1;
  sel.onchange = () => {
    if (sel.value === '+neu') { apiEinrichten(); kiSchalterZeigen(); return; }   // Feld springt auf den vorigen Wert zurück
    kiWaehlen(sel.value);
  };
  return sel;
}

async function apiEinrichten() {
  await MODULE_BEREIT;
  if (API_EINRICHTEN) API_EINRICHTEN();
}

function apiKnopfKlick(status, wert) {
  const profile = weitereProfile(status).filter(p => !istAngeheftet(status, p.ki));
  if (!profile.length) { apiEinrichten(); return; }
  apiOffen = true;
  const bereit = profile.find(p => p.ki === letzteApi && p.bereit) || profile.find(p => p.bereit);
  if (bereit) kiWaehlen(bereit.ki); else kiSchalterZeigen();
}

/* Das Menü: ein Knopf mit Name und Zustand der gewählten KI, dahinter das Feld mit einem Knopf je KI. Die Module hängen
   Zustand und Einrichten an diese Knöpfe; der Menüknopf liest beides von dort ab. */
const kiMenueOffen = () => !$('.ki-feld').hidden;
function kiMenue(auf, fokusZurueck = false) {
  const knopf = $('.ki-wahl'), feld = $('.ki-feld');
  if (kiMenueOffen() !== auf) {
    feld.hidden = !auf; knopf.setAttribute('aria-expanded', String(auf));
    if (auf) (feld.querySelector('[data-ki].an') || feld.querySelector('[data-ki]'))?.focus();
  }
  if (!auf && fokusZurueck) knopf.focus();
}
function kiKnopfZeichnen() {
  const knopf = $('.ki-wahl'), an = $('.ki-feld [data-ki].an');
  const { name = '', bereit = null } = kiKnopfZeichnen.wahl || {};
  const zustand = an && an.dataset.ki !== 'api' && an.classList.contains('ki-problem') ? ['⚠', t('Problem'), 'problem']
    : bereit === false || (an && an.classList.contains('ki-fehlt')) ? ['⚠', t('nicht bereit'), 'fehlt']
      : bereit || (an && an.classList.contains('ki-bereit')) ? ['●', 'bereit', 'bereit'] : ['', '', ''];
  if (knopf.dataset.stand === name + zustand[1]) return;
  knopf.dataset.stand = name + zustand[1];
  $('.ki-wahl-name', knopf).textContent = name;
  const z = $('.ki-wahl-zustand', knopf);
  z.className = `ki-wahl-zustand ${zustand[2]}`; z.textContent = zustand[2] === 'bereit' ? zustand[0] : zustand.slice(0, 2).join(' ').trim();
  knopf.setAttribute('aria-label', zustand[1] ? t('KI: {name}, {zustand}', { name, zustand: zustand[1] }) : t('KI: {name}', { name }));
}
{
  const s = $('.ki-schalter'), feld = $('.ki-feld');
  const dialogOffen = () => Boolean(document.querySelector('dialog[open]'));   // Einrichten: Der Fokus kommt danach ins Menü zurück
  $('.ki-wahl').onclick = () => kiMenue(!kiMenueOffen());
  document.addEventListener('pointerdown', (ev) => { if (kiMenueOffen() && !s.contains(ev.target) && !dialogOffen()) kiMenue(false); });
  s.addEventListener('focusout', (ev) => { if (ev.relatedTarget && !s.contains(ev.relatedTarget) && !dialogOffen()) kiMenue(false); });
  s.addEventListener('keydown', (ev) => {
    if (!kiMenueOffen()) return;
    if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); kiMenue(false, true); return; }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(ev.key) || ev.target.tagName === 'SELECT') return;
    ev.preventDefault();   // die Pfeile wandern nur, gewählt wird mit der Eingabetaste: Manche Knöpfe öffnen einen Dialog
    const k = $$('[data-ki]', feld), i = k.indexOf(document.activeElement);
    k[{ ArrowDown: (i + 1) % k.length, ArrowUp: (i <= 0 ? k.length : i) - 1, Home: 0, End: k.length - 1 }[ev.key]].focus();
  });
  window.addEventListener('hashchange', () => { if (!dialogOffen()) kiMenue(false, feld.contains(document.activeElement)); });
  new MutationObserver(kiKnopfZeichnen).observe(feld, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
}

async function kiSchalterZeigen() {
  if (SERVER_WEG) return;
  let wert = null, status = null;
  try {
    status = await api('GET', '/ki');
    wert = status.standard;
    const slug = aktuellesProjekt();
    if (slug) wert = (await api('GET', `/projekte/${slug}`)).modell;
  } catch (e) { return; }
  kiSchalterZeigen.status = status; KI = status;
  const s = $('.ki-schalter');
  // Eigene Knöpfe: die eingebauten KIs und angeheftete Profile (die es noch gibt); sonst gilt „Weitere Anbieter“
  const profilDa = (k) => weitereProfile(status).some(p => p.ki === k);
  const direktWert = istWeitere(wert) && istAngeheftet(status, wert) && profilDa(wert);
  const direkt = [...new Set([...status.auswahl, wert])]
    .filter(k => k && (istWeitere(k) ? (istAngeheftet(status, k) && profilDa(k)) : true));
  const mitApi = Boolean(weitereProfile(status).some(p => !istAngeheftet(status, p.ki)) || status.anbieter);
  s.hidden = direkt.length + (mitApi ? 1 : 0) < 2;
  const fokus = s.contains(document.activeElement) ? (document.activeElement.dataset.ki || (document.activeElement.classList.contains('ki-api-wahl') ? 'api-wahl' : null)) : null;  // Neuzeichnen
  s.querySelectorAll('.ki-gruppe').forEach(g => g.remove());
  const feld = (art) => { const g = document.createElement('div'); g.className = `ki-gruppe ${art}`; $('.ki-feld').appendChild(g); return g; };
  const fest = feld('ki-fest');   // angepinnte KIs zusammen, „Weitere Anbieter“ darunter für sich
  const knoepfe = {};
  for (const m of direkt) {
    const b = document.createElement('button');
    b.type = 'button'; b.setAttribute('role', 'radio'); b.dataset.ki = m;
    if (istWeitere(m)) {
      const prof = weitereProfile(status).find(p => p.ki === m);
      b.textContent = prof.name; b.title = istCli(m) ? t('{name} (Abo-Programm)', { name: prof.name }) : prof.name;
      if (!prof.bereit) {
        b.classList.add('ki-fehlt'); b.title = t('{name}: nicht bereit', { name: b.title });
        const wort = document.createElement('span'); wort.className = 'ki-wort'; wort.textContent = t('nicht bereit'); b.append(wort);
      }
      b.onclick = () => (prof.bereit ? kiWaehlen(m, true) : toast(t('{name} ist nicht bereit. Prüfe es unter Einstellungen → KI.', { name: prof.name }), true));
    } else {
      b.textContent = (MODELL_NAME[m] || m).replace(/ \(.*\)$/, '');
      b.onclick = () => kiWaehlen(m, true);
    }
    fest.appendChild(b);
    knoepfe[m] = b;
  }
  if (istWeitere(wert) && !direktWert) { apiOffen = true; letzteApi = wert; }
  let wahl = null;
  if (mitApi) {
    const b = document.createElement('button');
    b.type = 'button'; b.setAttribute('role', 'radio'); b.dataset.ki = 'api';
    b.title = t('Weitere Anbieter: eigene KI mit API-Schlüssel oder mit deinem Abo-Programm (Codex, Grok, Vibe)');
    b.textContent = t('Weitere Anbieter');
    b.onclick = () => apiKnopfKlick(status, wert);
    const weitere = feld('ki-weitere');
    weitere.appendChild(b);
    knoepfe.api = b;
    if ((istWeitere(wert) && !direktWert) || apiOffen) {
      wahl = apiWahlBauen(status, wert); weitere.appendChild(wahl);
      if (istWeitere(wert) && !direktWert && profilDa(wert)) {   // dieses Profil als eigenen Knopf anheften
        const pin = document.createElement('button');
        pin.type = 'button'; pin.className = 'ki-anheften'; pin.textContent = `📌 ${t('Anheften')}`;
        pin.title = t('Diese KI als eigenen Eintrag in der KI-Auswahl zeigen');
        pin.onclick = async () => {
          try {
            await api('PATCH', '/einstellungen', { 'modell.auswahl': [...status.auswahl, wert] });
            apiOffen = false; await kiSchalterZeigen();
          } catch (e) { toast(e.message, true); }
        };
        weitere.appendChild(pin);
      }
    }
  }
  document.querySelectorAll('.ki-schalter [data-ki]').forEach(b => {
    const an = b.dataset.ki === 'api' ? (istWeitere(wert) && !direktWert) : b.dataset.ki === wert;
    b.classList.toggle('an', an); b.setAttribute('aria-checked', an ? 'true' : 'false');
  });
  if (fokus === 'api-wahl' && wahl) wahl.focus(); else if (fokus && knoepfe[fokus]) knoepfe[fokus].focus();
  const profil = istWeitere(wert) ? weitereProfile(status).find(p => p.ki === wert) : null;
  kiKnopfZeichnen.wahl = istWeitere(wert) ? { name: profil ? profil.name : t('Profil fehlt'), bereit: Boolean(profil && profil.bereit) }
    : { name: (MODELL_NAME[wert] || wert || '').replace(/ \(.*\)$/, '') };
  $('.ki-wahl').title = aktuellesProjekt() ? t('KI für dieses Projekt (und Standard für neue Projekte)') : t('KI für neue Projekte');
  for (const fn of KI_SCHALTER) {
    try { fn(knoepfe, status); } catch (e) { console.error(e); }
  }
  kiKnopfZeichnen();
}

async function kiWaehlen(ki, menueZu = false) {
  const slug = aktuellesProjekt();
  try {
    if (ki === 'gemini' && kiSchalterZeigen.status && !kiSchalterZeigen.status.gemini_schluessel) {
      toast(t('Kein Gemini-Schlüssel: GEMINI_API_KEY in die Datei .env im genUt-Ordner schreiben'), true);
    }
    await api('PUT', '/ki', { standard: ki });
    if (slug) await api('PATCH', `/projekte/${slug}`, { modell: ki });
    if (istWeitere(ki) && !istAngeheftet(KI, ki)) letzteApi = ki; else apiOffen = false;
    toast(slug ? t('KI: {name} (dieses Projekt + neue Projekte)', { name: kiName(ki) }) : t('KI: {name} (neue Projekte)', { name: kiName(ki) }));
    if (slug) await route();
    await kiSchalterZeigen();
    if (menueZu && kiMenueOffen()) kiMenue(false, true);
  } catch (e) { toast(e.message, true); }
}
window.addEventListener('hashchange', kiSchalterZeigen);
kiSchalterZeigen();
// Das erste Zeichnen kann vor dem Laden der Module liegen
MODULE_BEREIT.then(() => { if (KI_SCHALTER.length) kiSchalterZeigen(); });

/* ---------------- Projekte ---------------- */
const STATUS_NAME = { hochgeladen: t('hochgeladen'), transkribiert: t('transkribiert'), kontrolliert: t('kontrolliert'), verarbeitet: t('verarbeitet') };
const STATUS_CHIP = { hochgeladen: '', transkribiert: 'warn', kontrolliert: 'akz', verarbeitet: 'ok' };

const NEUE_GRUPPE = '__neu__';

function gruppenOptionen(gruppen, aktuell) {
  return `<option value="">${t('Ohne Gruppe')}</option>${gruppen.map(g => `<option value="${esc(g.id)}" ${g.id === aktuell ? 'selected' : ''}>${esc(g.name)}</option>`).join('')}<option value="${NEUE_GRUPPE}">${t('Neue Gruppe …')}</option>`;
}

/** Fragt den Namen einer neuen Gruppe ab und legt sie an; null bei Abbruch oder Fehler. */
async function gruppeAnlegenDialog() {
  const ok = await frage(t('Neue Gruppe'), `<label class="feld">${t('Name')}<input type="text" id="gruppeName" maxlength="60" required autofocus placeholder="${t('z. B. Schularbeit Jänner')}"></label>`, t('Anlegen'));
  const name = ($('#gruppeName') ? $('#gruppeName').value : '').trim();
  if (!ok || !name) return null;
  try { return await api('POST', '/gruppen', { name }); } catch (e) { toast(e.message, true); return null; }
}

const ANSICHT_KEY = 'genut.ansicht';
const ANSICHT_MODI = [['gruppen', t('Eigene Gruppen')], ['fach', t('Nach Fach')], ['keine', t('Keine')]];
const ANSICHT_SORT = [['gebaut', t('Zuletzt gebaut')], ['name', t('Name A–Z')], ['fach', t('Fach')]];

function ansichtLesen() {
  const std = { modus: 'gruppen', sortierung: 'gebaut', zu: [] };
  try {
    const a = JSON.parse(localStorage.getItem(ANSICHT_KEY));
    if (!a || typeof a !== 'object') return std;
    return {
      modus: ANSICHT_MODI.some(([k]) => k === a.modus) ? a.modus : std.modus,
      sortierung: ANSICHT_SORT.some(([k]) => k === a.sortierung) ? a.sortierung : std.sortierung,
      zu: Array.isArray(a.zu) ? a.zu.filter(x => typeof x === 'string') : []
    };
  } catch (e) { return std; }
}

function ansichtSpeichern(a) {
  try { localStorage.setItem(ANSICHT_KEY, JSON.stringify(a)); } catch (e) { /* ohne Speicher weiter */ }
}

/* Suche in der Projektliste: nur im Browser, bleibt beim Neuzeichnen und beim Zurückkommen stehen */
let projektSuche = '';
const suchform = (s) => s.toLowerCase().normalize('NFKD').replace(/\p{M}/gu, '').replace(/ß/g, 'ss');

/** Zeigt nur Karten, in deren Name, Fach oder Gruppe jedes Wort vorkommt. Zugeklappte Gruppen gehen dafür auf. */
function projekteFiltern() {
  const worte = suchform(projektSuche).split(/\s+/).filter(Boolean);
  let treffer = 0;
  $$('.projekte', app).forEach(liste => {
    const g = liste.closest('.gruppe'), gruppe = g ? $('.gruppe-name', g).textContent : '';
    let hier = 0;
    $$('.karte.projekt', liste).forEach(k => {
      const text = suchform(`${$('h3', k).textContent} ${$('.eyebrow', k).textContent} ${gruppe}`);
      k.hidden = !worte.every(w => text.includes(w));
      if (!k.hidden) hier += 1;
    });
    treffer += hier;
    if (!g) return;
    const zu = !worte.length && ansichtLesen().zu.includes(g.dataset.id);
    g.hidden = worte.length > 0 && !hier;
    g.classList.toggle('zu', zu);
    $('.gruppe-titel', g).setAttribute('aria-expanded', String(!zu));
    $('.gruppe-zaehler', g).textContent = hier;
  });
  const leer = $('#sucheLeer');
  leer.textContent = worte.length && !treffer ? t('Kein Projekt passt zu „{suche}“.', { suche: projektSuche.trim() }) : '';
}

const SO_GEHTS_KEY = 'genut.so-gehts';   // „zu“, sobald jemand den Kasten zuklappt
const soGehtsOffen = () => { try { return localStorage.getItem(SO_GEHTS_KEY) !== 'zu'; } catch (e) { return true; } };

/** „2 Fotos“, „1 Datei“ oder „1 Foto, 1 Datei“: hochgeladene Dokumente sind keine Fotos. */
function fotosText(fotos) {
  const dateien = fotos.filter(f => f.art === 'dokument').length, bilder = fotos.length - dateien;
  const teile = [];
  if (bilder || !dateien) teile.push(bilder === 1 ? t('1 Foto') : t('{anzahl} Fotos', { anzahl: bilder }));
  if (dateien) teile.push(dateien === 1 ? t('1 Datei') : t('{anzahl} Dateien', { anzahl: dateien }));
  return teile.join(', ');
}

/** Stand eines Projekts: wie viele der vier Schritte erledigt sind und was als Nächstes kommt. */
function projektStand(p) {
  const zahl = (...status) => p.fotos.filter(f => status.includes(f.status)).length;
  const neu = zahl('hochgeladen'), offen = zahl('transkribiert'), bereit = zahl('kontrolliert');
  if (!p.fotos.length && !p.zahlen) return { fertig: 0, text: t('Als Nächstes: Fotos hochladen') };
  if (neu) return { fertig: 1, text: neu === 1 ? t('Als Nächstes: 1 Foto ablesen lassen') : t('Als Nächstes: {anzahl} Fotos ablesen lassen', { anzahl: neu }) };
  if (offen) return { fertig: 2, text: offen === 1 ? t('Als Nächstes: 1 Text kontrollieren') : t('Als Nächstes: {anzahl} Texte kontrollieren', { anzahl: offen }) };
  if (bereit) return { fertig: 3, text: t('Als Nächstes: Lernseite generieren') };
  return p.zahlen ? { fertig: 4, text: t('Bereit zum Üben') } : { fertig: 3, text: t('Als Nächstes: Lernseite generieren') };
}

const datumKurz = (iso) => datum(iso);
/** Satz über die Fotos, die beim Generieren drankommen. */
function bereitText(anzahl, einfuegen) {
  const werte = { anzahl };
  if (einfuegen) {
    return anzahl === 1 ? t('<strong>1 kontrolliertes Foto</strong> wird verarbeitet und in die bestehende Seite eingefügt (Bestehendes bleibt unverändert).')
      : t('<strong>{anzahl} kontrollierte Fotos</strong> werden verarbeitet und in die bestehende Seite eingefügt (Bestehendes bleibt unverändert).', werte);
  }
  return anzahl === 1 ? t('<strong>1 kontrolliertes Foto</strong> wird verarbeitet.') : t('<strong>{anzahl} kontrollierte Fotos</strong> werden verarbeitet.', werte);
}

/** Hinweis über der Liste: Projekte, deren Dateien sich nicht lesen lassen. genUt ändert daran nichts. */
const beschaedigtHtml = (liste) => !liste.length ? '' : `<div class="hinweis-box block" data-beschaedigt style="overflow-wrap:anywhere">
  <strong>${liste.length === 1 ? t('Ein Projekt lässt sich nicht öffnen.') : t('{anzahl} Projekte lassen sich nicht öffnen.', { anzahl: liste.length })}</strong> ${t('Eine Datei darin ist beschädigt, gelöscht wurde nichts.')}
  <ul>${liste.map(b => `<li>${t('{slug}: {datei} in {ordner}', { slug: esc(b.slug), datei: esc(b.datei), ordner: esc(b.ordner) })}</li>`).join('')}</ul></div>`;

async function seiteProjekte() {
  const ansicht = ansichtLesen();
  const abfrage = `?modus=${encodeURIComponent(ansicht.modus)}&sortierung=${encodeURIComponent(ansicht.sortierung)}`;
  const [daten, gruppen] = await Promise.all([api('GET', '/projektliste' + abfrage), api('GET', '/gruppen')]);
  const abschnitte = daten.abschnitte || [];
  const karte = (p) => {
    const stand = projektStand(p);
    return `
      <a class="karte projekt" href="#/p/${esc(p.slug)}">
        <span class="eyebrow">${esc(fachName(p.fach))}</span>
        <h3>${esc(p.name)}</h3>
        <span class="projekt-inhalt">${p.zahlen ? `${zahlWort(p.zahlen.themen, t('1 Thema'), t('{anzahl} Themen', { anzahl: p.zahlen.themen }))} · ${zahlWort(p.zahlen.aufgaben, t('1 Aufgabe'), t('{anzahl} Aufgaben', { anzahl: p.zahlen.aufgaben }))} · ${zahlWort(p.zahlen.quiz || 0, t('1 Quizfrage'), t('{anzahl} Quizfragen', { anzahl: p.zahlen.quiz || 0 }))}` : fotosText(p.fotos)}</span>
        <div class="reihe projekt-chips">${p.beispiel ? `<span class="chip">${t('Beispiel')}</span>` : ''}${p.pages.veroeffentlicht ? `<span class="chip ok">${t('online')}</span>` : ''}${p.laeuft ? `<span class="chip akz">${t('läuft …')}</span>` : ''}<span data-bereich="projekt-chips" data-slug="${esc(p.slug)}"></span></div>
        <span class="projekt-stand" data-fertig="${stand.fertig}"><span class="striche" aria-hidden="true"><i></i><i></i><i></i><i></i></span><strong>${stand.text}</strong></span>
        <span class="projekt-fuss"><label class="gruppen-wahl">${t('Gruppe')}<select data-slug="${esc(p.slug)}" data-alt="${esc(p.gruppe || '')}">${gruppenOptionen(gruppen, p.gruppe || '')}</select></label>
          <span class="projekt-datum"${p.letzter_build ? ` title="${t('Zuletzt gebaut {datum}', { datum: zeit(p.letzter_build, {}) })}"` : ''}>${p.letzter_build ? t('Gebaut {datum}', { datum: datumKurz(p.letzter_build) }) : t('Noch nicht gebaut')}</span></span>
      </a>`;
  };
  const mitKopf = ansicht.modus === 'fach' || (ansicht.modus === 'gruppen' && gruppen.length > 0);
  const optionen = (liste, aktuell) => liste.map(([k, name]) => `<option value="${k}" ${k === aktuell ? 'selected' : ''}>${esc(name)}</option>`).join('');
  const abschnitt = (a) => {
    const projekte = `<div class="projekte">${a.projekte.map(karte).join('') || `<p class="gruppe-leer">${t('Keine Projekte in dieser Gruppe.')}</p>`}</div>`;
    if (!mitKopf) return projekte;
    const zu = ansicht.zu.includes(a.id);
    return `<section class="gruppe block${zu ? ' zu' : ''}" data-id="${esc(a.id)}">
      <div class="gruppe-kopf"><h2>
        <button type="button" class="gruppe-titel" aria-expanded="${zu ? 'false' : 'true'}"><span class="gruppe-pfeil" aria-hidden="true">▾</span><span class="gruppe-name">${esc(a.titel)}</span><span class="gruppe-zaehler">${a.anzahl}</span></button></h2>
        ${a.art === 'gruppe' ? `<div class="gruppe-aktionen"><button type="button" class="btn klein leise" data-umbenennen="${esc(a.id)}" data-name="${esc(a.titel)}">${t('Umbenennen')}</button><button type="button" class="btn klein leise gefahr" data-loeschen="${esc(a.id)}" data-name="${esc(a.titel)}">${t('Löschen')}</button></div>` : ''}</div>
      ${projekte}</section>`;
  };
  const keineProjekte = abschnitte.every(a => !a.projekte.length);
  const ganzLeer = keineProjekte && !(daten.beschaedigt || []).length;   // auch ein beschädigtes Projekt ist eines
  app.innerHTML = `<div class="uebersicht">
    <div class="kopfzeile"><h1>${t('Projekte')}</h1><div class="reihe ende"><span data-bereich="projektliste-aktionen"></span><button class="btn primary" id="neuBtn" data-tour="neu">${t('Neues Projekt')}</button></div></div>
    <details class="so-gehts block" data-tour="schritte" ${soGehtsOffen() ? 'open' : ''}><summary><h2>${t('So geht’s')}</h2></summary>
      <ol><li>${t('Lege ein Projekt an.')}</li><li>${t('Lade Fotos deiner Mitschrift hoch und lass sie von der KI ablesen.')}</li><li>${t('Kontrolliere den Text.')}</li><li>${t('Die KI baut daraus deine Lernseite.')}</li></ol>
      ${ganzLeer ? '' : `<p class="so-gehts-beispiel"><button class="btn klein" id="beispielBtn" type="button">${t('Beispiel ansehen')}</button></p>`}</details>
    <div class="kopfleiste block">
      ${keineProjekte ? '' : `<label class="feld projekt-suche">${t('Suchen')}<input type="search" id="projektSuche" value="${esc(projektSuche)}" placeholder="${t('Name, Fach oder Gruppe')}" autocomplete="off" spellcheck="false"></label>`}
      <label class="feld">${t('Gruppieren')}<select id="modusSel">${optionen(ANSICHT_MODI, ansicht.modus)}</select></label>
      <label class="feld">${t('Sortieren')}<select id="sortSel">${optionen(ANSICHT_SORT, ansicht.sortierung)}</select></label>
      <button class="btn btn-gruppe-neu" id="gruppeNeuBtn" type="button">${t('Neue Gruppe')}</button></div>
    ${beschaedigtHtml(daten.beschaedigt || [])}
    <p id="sucheLeer" role="status"></p>
    ${keineProjekte ? '<div data-leer="projekte"></div>' : ''}${keineProjekte && !mitKopf ? '' : abschnitte.map(abschnitt).join('')}
    </div>`;
  if (keineProjekte) $('[data-leer="projekte"]', app).replaceWith(leereAnsicht('projekte', { text: t('Neues Projekt'), klick: neuesProjekt },
    ganzLeer ? { text: t('Beispiel ansehen'), klick: beispielAnsehen } : null));
  $('#neuBtn').onclick = neuesProjekt;
  if (!ganzLeer) $('#beispielBtn').onclick = beispielAnsehen;   // auf der leeren Seite steht der Knopf schon in der Mitte
  $('.so-gehts', app).addEventListener('toggle', (ev) => { try { localStorage.setItem(SO_GEHTS_KEY, ev.target.open ? 'auf' : 'zu'); } catch (e) { /* ohne Speicher weiter */ } });
  if (!keineProjekte) {
    $('#projektSuche').oninput = (ev) => { projektSuche = ev.target.value; projekteFiltern(); };
    $('#projektSuche').onkeydown = (ev) => { if (ev.key === 'Escape') { ev.preventDefault(); ev.target.value = projektSuche = ''; projekteFiltern(); } };
    if (projektSuche.trim()) projekteFiltern();
  }
  $('#gruppeNeuBtn').onclick = async () => { if (await gruppeAnlegenDialog()) route(); };
  $('#modusSel').onchange = (ev) => { ansichtSpeichern({ ...ansichtLesen(), modus: ev.target.value }); route(); };
  $('#sortSel').onchange = (ev) => { ansichtSpeichern({ ...ansichtLesen(), sortierung: ev.target.value }); route(); };
  $$('.gruppe-titel').forEach(b => {
    b.onclick = () => {
      const g = b.closest('.gruppe'); const zu = g.classList.toggle('zu'); b.setAttribute('aria-expanded', String(!zu));
      const a = ansichtLesen(); const id = g.dataset.id;
      a.zu = a.zu.filter(x => x !== id); if (zu) a.zu.push(id);
      ansichtSpeichern(a);
    };
  });
  $$('[data-umbenennen]').forEach(b => {
    b.onclick = async () => {
      const ok = await frage(t('Gruppe umbenennen'), `<label class="feld">${t('Name')}<input type="text" id="gruppeNeuerName" maxlength="60" required autofocus value="${esc(b.dataset.name)}"></label>`, t('Umbenennen'));
      const name = ($('#gruppeNeuerName') ? $('#gruppeNeuerName').value : '').trim();
      if (!ok || !name || name === b.dataset.name) return;
      try { await api('PATCH', `/gruppen/${encodeURIComponent(b.dataset.umbenennen)}`, { name }); route(); } catch (e) { toast(e.message, true); }
    };
  });
  $$('[data-loeschen]').forEach(b => {
    b.onclick = async () => {
      if (!await frage(t('Gruppe löschen?'), `<p>${t('Die Gruppe „{name}“ wird gelöscht. Ihre Projekte bleiben erhalten und wandern nach „Ohne Gruppe“.', { name: esc(b.dataset.name) })}</p>`, t('Löschen'), true)) return;
      try {
        const r = await api('DELETE', `/gruppen/${encodeURIComponent(b.dataset.loeschen)}`);
        const a = ansichtLesen(); a.zu = a.zu.filter(x => x !== b.dataset.loeschen); ansichtSpeichern(a);
        toast(r.verschoben === 1 ? t('Gruppe gelöscht, 1 Projekt nach „Ohne Gruppe“ verschoben') : t('Gruppe gelöscht, {verschoben} Projekte nach „Ohne Gruppe“ verschoben', { verschoben: r.verschoben }));
        route();
      } catch (e) { toast(e.message, true); }
    };
  });
  $$('.gruppen-wahl').forEach(l => {
    l.addEventListener('click', (ev) => { ev.preventDefault(); ev.stopPropagation(); });
    const sel = $('select', l);
    sel.addEventListener('change', async (ev) => {
      ev.stopPropagation();
      let ziel = sel.value;
      try {
        if (ziel === NEUE_GRUPPE) {
          const g = await gruppeAnlegenDialog();
          if (!g) { sel.value = sel.dataset.alt; return; }
          ziel = g.id;
        }
        await api('PATCH', `/projekte/${sel.dataset.slug}`, { gruppe: ziel });
        route();
      } catch (e) { toast(e.message, true); sel.value = sel.dataset.alt; }
    });
  });
  // Bei jedem Zeichnen ein neues Element: Module hängen hier an (nicht an app, das über Seitenwechsel bleibt)
  const liste = app.firstElementChild;
  bereichFuellen('projektliste-aktionen', $('[data-bereich="projektliste-aktionen"]', liste), { liste });
  const jeSlug = new Map(abschnitte.flatMap(a => a.projekte).map(p => [p.slug, p]));
  $$('[data-bereich="projekt-chips"]', liste).forEach(el => bereichFuellen('projekt-chips', el, jeSlug.get(el.dataset.slug)));
}

/** Fertiges Beispielprojekt anlegen und seine Lernseite zeigen (017, US4): ohne KI, dauert ein paar Sekunden. */
async function beispielAnsehen(ev) {
  const knopf = ev.currentTarget;
  knopf.disabled = true; knopf.textContent = t('Beispiel wird gebaut …');
  try {
    const p = await api('POST', '/beispiel');
    location.hash = `#/p/${p.slug}/vorschau`;
  } catch (e) { toast(e.message, true); route(); }
}

const zahlWort = (n, eins, viele) => (n === 1 ? eins : viele);

/** Auswahl der Karteikarten: automatisch oder 1 bis 10 je Thema. */
const kartenOptionen = (gewaehlt) => `<option value="auto" ${gewaehlt === 'auto' ? 'selected' : ''}>${t('automatisch')}</option>${gewaehlt === 0 ? `<option value="0" selected>${t('keine Vorgabe')}</option>` : ''}`
  + Array.from({ length: 10 }, (_, i) => `<option value="${i + 1}" ${gewaehlt === i + 1 ? 'selected' : ''}>${t('{i} je Thema', { i: i + 1 })}</option>`).join('');

/** Sprachen heißen überall so, wie sie sich selbst nennen. */
const sprachOptionen = (gewaehlt) => [['de', 'Deutsch'], ['en', 'English']]
  .map(([k, name]) => `<option value="${k}" ${gewaehlt === k ? 'selected' : ''}>${name}</option>`).join('');

async function neuesProjekt() {
  const [{ standard }] = await Promise.all([kiLaden(), faecherLaden()]);
  // Vorausgefüllt mit den Standards aus den Einstellungen (Feature 010); ohne Antwort gelten die festen Werte.
  let st = {}, schemata = [], lernseiten = 'terrakotta';
  try {
    const e = await api('GET', '/einstellungen');
    for (const [k, v] of Object.entries(e.werte)) if (k.startsWith('standards.')) st[k.slice(10)] = v;
    schemata = e.schemata || []; lernseiten = e.werte['aussehen.lernseiten'] || lernseiten;
  } catch (err) { /* feste Werte */ }
  const wert = (k, fest) => (k in st ? st[k] : fest);
  const nameVon = (k) => (schemata.find(x => x.kennung === k) || { name: k }).name;
  const d = $('#dlg'), f = $('#dlgForm');
  f.innerHTML = `<h2>${t('Neues Projekt')}</h2>
    <div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Name')}<span data-hilfe="feld.name"></span></span><input type="text" name="name" required placeholder="${t('z. B. Integralrechnung')}" autofocus></label>
      <label class="feld"><span class="feld-kopf">${t('Fach')}<span data-hilfe="feld.fach"></span></span><select name="fach" required>${fachAuswahlHtml(FAECHER)}</select></label></div>
    <details class="mehr-optionen"><summary>${t('Mehr Optionen')}</summary>
    <fieldset class="block"><legend>${t('KI')}</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Modell')}<span data-hilfe="feld.modell"></span></span><select name="modell">
        ${modellOptionen(standard)}</select></label>
      <label class="feld"><span class="feld-kopf">${t('Max. Korrekturrunden')}<span data-hilfe="feld.korrekturrunden"></span></span><input type="number" name="runden" min="0" max="5" value="${wert('max_korrekturrunden', 3)}"></label></div></fieldset>
    <fieldset class="block"><legend>${t('Übungen je Thema')}</legend><div class="raster raster-3">
      <label class="feld"><span class="feld-kopf">${t('Probeaufgaben')}<span data-hilfe="feld.probeaufgaben"></span></span><input type="number" name="probe" min="0" max="5" value="${wert('probeaufgaben_pro_thema', 2)}"></label>
      <label class="feld"><span class="feld-kopf">${t('Quizfragen')}<span data-hilfe="feld.quiz"></span></span><input type="number" name="quiz" min="0" max="10" value="${wert('quiz_pro_thema', 5)}"></label>
      <label class="feld"><span class="feld-kopf">${t('Karteikarten')}<span data-hilfe="feld.karten"></span></span><select name="karten">${kartenOptionen(wert('karten', 'auto'))}</select></label></div></fieldset>
    <fieldset class="block"><legend>${t('Lernseite')}</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Erklärstil')}<span data-hilfe="feld.erklaerstil"></span></span><select name="stil"><option value="knapp" ${wert('erklaerstil', 'knapp') === 'knapp' ? 'selected' : ''}>${t('knapp')}</option><option value="ausfuehrlich" ${wert('erklaerstil', 'knapp') === 'ausfuehrlich' ? 'selected' : ''}>${t('ausführlich')}</option></select></label>
      ${schemata.length ? `<label class="feld"><span class="feld-kopf">${t('Farbschema der Lernseite')}<span data-hilfe="feld.farbschema"></span></span><select name="farbschema">
        <option value="standard" ${wert('farbschema', 'standard') === 'standard' ? 'selected' : ''}>${esc(t('Wie Standard ({name_von})', { name_von: nameVon(lernseiten) }))}</option>${schemata.map(x =>
          `<option value="${esc(x.kennung)}" ${wert('farbschema', 'standard') === x.kennung ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>` : ''}
      <label class="feld"><span class="feld-kopf">${t('Sprache der Lernseite')}<span data-hilfe="feld.sprache"></span></span><select name="sprache">${sprachOptionen(SPRACHE)}</select></label></div></fieldset></details>
    <div class="reihe ende"><button class="btn" value="nein" type="button">${t('Abbrechen')}</button><button class="btn primary" value="ja">${t('Anlegen')}</button></div>`;
  d.returnValue = '';
  nameVerlangen(f);
  const fach = f.elements.fach, fachPruefen = () => fach.setCustomValidity(fach.value ? '' : t('Wähle ein Fach.'));
  fach.addEventListener('change', fachPruefen); fachPruefen();
  $('button[value="nein"]', f).onclick = () => d.close('nein');   // kein Absenden: Die Eingabetaste nimmt den ersten Absende-Knopf
  const mehr = $('.mehr-optionen', f);
  mehr.addEventListener('invalid', () => { mehr.open = true; }, true);   // ein zugeklapptes Feld kann seine Meldung nicht zeigen
  d.onclose = async () => {
    if (d.returnValue !== 'ja') return;
    const fd = new FormData(f);
    try {
      const p = await api('POST', '/projekte', {
        name: fd.get('name'), fach: fd.get('fach'), modell: fd.get('modell'), ...(fd.get('sprache') ? { sprache: fd.get('sprache') } : {}),
        einstellungen: {
          probeaufgaben_pro_thema: +fd.get('probe'), karten: fd.get('karten') === 'auto' ? 'auto' : +fd.get('karten'),
          erklaerstil: fd.get('stil'), max_korrekturrunden: +fd.get('runden'), quiz_pro_thema: +fd.get('quiz'),
          ...(fd.get('farbschema') ? { farbschema: fd.get('farbschema') } : {})
        }
      });
      fachMerken(fd.get('fach'));
      location.hash = `#/p/${p.slug}/fotos`;
    } catch (e) { toast(e.message, true); }
  };
  d.showModal();
}

const NAME_MAX = 120;   // wie NAME_MAX in genut/projekt.py

/** Ein Name nur aus Leerzeichen gilt als leer: Das Formular bleibt offen und sagt es am Feld. */
function nameVerlangen(form) {
  const feld = form.elements.name;
  const alt = feld.value.trim();   // ein älteres Projekt darf seinen langen Namen behalten
  const pruefen = () => {
    const name = feld.value.trim();
    feld.setCustomValidity(!name ? t('Gib einen Namen ein.') : name.length > NAME_MAX && name !== alt ? t('Höchstens {name_max} Zeichen, das sind {anzahl}.', { name_max: NAME_MAX, anzahl: name.length }) : '');
  };
  feld.addEventListener('input', pruefen); pruefen();
}

/* ---------------- Projekt ---------------- */
const SCHRITTE = [['fotos', t('Fotos')], ['transkripte', t('Transkripte')], ['generieren', t('Generieren')], ['vorschau', t('Vorschau')],
  ['formelsammlung', t('Formelsammlung')], ['export', t('Export')]];

/** Kopf eines Schritts: links Titel und ein Satz, rechts die Knöpfe (der wichtigste ganz rechts). Texte sind fertiges HTML. */
const schrittKopf = (titel, satz, knoepfe = '') => `<div class="schritt-kopf"><div><h2><span class="marker">${titel}</span></h2>${satz ? `<p>${satz}</p>` : ''}</div>${knoepfe ? `<div class="reihe">${knoepfe}</div>` : ''}</div>`;

/** Welche Schritte erledigt sind (Haken in der Schrittleiste). */
function schrittFertig(p, k) {
  if (k === 'fotos') return p.fotos.length > 0 && p.fotos.every(f => f.status !== 'hochgeladen');
  if (k === 'transkripte') return p.fotos.length > 0 && p.fotos.every(f => f.status === 'kontrolliert' || f.status === 'verarbeitet');
  return k === 'generieren' && Boolean(p.hat_seite) && p.fotos.every(f => f.status === 'verarbeitet');
}

async function seiteProjekt(slug, tab, extra) {
  const p = await api('GET', `/projekte/${slug}`);
  // „Nach Fach“ (Aussehen): der Akzent folgt dem Profil des Fachs dieses Projekts
  document.documentElement.dataset.profil = fachVon(p.fach).profil;
  // Fertig gebaute Projekte öffnen direkt in der Vorschau (zum Üben), neue bei den Fotos.
  if (!tab) tab = p.hat_seite ? 'vorschau' : 'fotos';
  const schritteListe = [...SCHRITTE];
  const fe = schritteListe.findIndex(([k]) => k === 'formelsammlung') + 1;
  schritteListe.splice(fe, 0, ...MODUL_SCHRITTE.filter((m) => m.name === tab || m.sichtbar(p)).map((m) => [m.name, m.titel]));
  const sichtbar = schritteListe.filter(([k]) => k !== 'formelsammlung' || p.hat_seite || tab === k);
  const jetzt = sichtbar.findIndex(([k]) => k === tab);
  app.innerHTML = `
    <div class="kopfzeile projekt-kopf"><div><div class="eyebrow">${esc(fachName(p.fach))} · ${p.beispiel ? t('Beispiel') : esc(kiName(p.modell))}</div><h1>${esc(p.name)}</h1></div>
      <div class="reihe"><button class="btn klein leise" id="einstBtn">${t('Einstellungen')}</button><button class="btn klein leise gefahr" id="delBtn">${t('Löschen')}</button></div></div>
    <nav class="stepper" aria-label="${t('Schritte')}">${sichtbar.map(([k, l], i) => `<a href="#/p/${slug}/${k}" ${k === tab ? 'aria-current="step"' : ''} class="${i < jetzt ? 'davor' : ''}${schrittFertig(p, k) ? ' fertig' : ''}"><span class="n">${schrittFertig(p, k) && k !== tab ? `<span class="sr">${t('erledigt')}</span>✓` : i + 1}</span>${l}</a>`).join('')}</nav>
    <section id="inhalt"></section>`;
  const leiste = $('.stepper', app), aktiv = $('[aria-current]', leiste);   // am Handy: aktueller Schritt in die Mitte
  if (aktiv) leiste.scrollLeft = aktiv.offsetLeft - (leiste.clientWidth - aktiv.offsetWidth) / 2;
  $('#delBtn').onclick = async () => {
    if (await frage(t('Projekt löschen?'), `<p>${t('„{name}“ wird in den Papierkorb (<code>projekte/.geloescht/</code>) verschoben.', { name: esc(p.name) })}${(p.unterlagen || []).length ? ' ' + t('Die gespeicherten PDFs werden dabei endgültig gelöscht.') : ''}</p>`, t('Löschen'), true)) {
      try { await api('DELETE', `/projekte/${slug}`); location.hash = '#/'; } catch (e) { toast(e.message, true); }
    }
  };
  $('#einstBtn').onclick = () => projektEinstellungen(p);
  const ziel = $('#inhalt');
  const modul = MODUL_SCHRITTE.find((m) => m.name === tab);
  const fn = modul ? modul.fn : { fotos: tabFotos, transkripte: tabTranskripte, generieren: tabGenerieren, vorschau: tabVorschau, formelsammlung: tabFormelsammlung, export: tabExport }[tab] || tabFotos;
  await fn(p, ziel, extra);
}

async function projektEinstellungen(p) {
  let gruppen = [], schemata = [], lernseiten = 'terrakotta';
  try { gruppen = await api('GET', '/gruppen'); } catch (err) { toast(err.message, true); return; }
  try {
    const es = await api('GET', '/einstellungen');
    schemata = es.schemata || []; lernseiten = es.werte['aussehen.lernseiten'] || lernseiten;
  } catch (err) { /* ohne Auswahl: das Farbschema bleibt wie es ist */ }
  const nameVon = (k) => (schemata.find(x => x.kennung === k) || { name: k }).name;
  const d = $('#dlg'), f = $('#dlgForm'), e = p.einstellungen;
  const schemaAlt = e.farbschema || 'standard';
  f.innerHTML = `<h2>${t('Einstellungen')}</h2>
    <fieldset class="block"><legend>${t('Projekt')}</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Name')}<span data-hilfe="feld.name"></span></span><input type="text" name="name" required value="${esc(p.name)}"></label>
      <label class="feld"><span class="feld-kopf">${t('Gruppe')}<span data-hilfe="feld.gruppe"></span></span><select name="gruppe" id="gruppeSel">${gruppenOptionen(gruppen, p.gruppe || '')}</select></label>
      <label class="feld" id="gruppeNeuFeld" hidden>${t('Name der neuen Gruppe')}<input type="text" name="gruppe_neu" maxlength="60"></label></div></fieldset>
    <fieldset class="block"><legend>${t('KI')}</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Modell')}<span data-hilfe="feld.modell"></span></span><select name="modell">${modellOptionen(p.modell)}</select></label>
      <label class="feld"><span class="feld-kopf">${t('Max. Korrekturrunden')}<span data-hilfe="feld.korrekturrunden"></span></span><input type="number" name="runden" min="0" max="5" value="${e.max_korrekturrunden}"></label></div></fieldset>
    <fieldset class="block"><legend>${t('Übungen je Thema')}</legend><div class="raster raster-3">
      <label class="feld"><span class="feld-kopf">${t('Probeaufgaben')}<span data-hilfe="feld.probeaufgaben"></span></span><input type="number" name="probe" min="0" max="5" value="${e.probeaufgaben_pro_thema}"></label>
      <label class="feld"><span class="feld-kopf">${t('Quizfragen')}<span data-hilfe="feld.quiz"></span></span><input type="number" name="quiz" min="0" max="10" value="${e.quiz_pro_thema ?? 5}"></label>
      <label class="feld"><span class="feld-kopf">${t('Karteikarten')}<span data-hilfe="feld.karten"></span></span><select name="karten">${kartenOptionen(e.karten)}</select></label></div></fieldset>
    <fieldset class="block"><legend>${t('Lernseite')}</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">${t('Erklärstil')}<span data-hilfe="feld.erklaerstil"></span></span><select name="stil"><option value="knapp" ${e.erklaerstil === 'knapp' ? 'selected' : ''}>${t('knapp')}</option><option value="ausfuehrlich" ${e.erklaerstil === 'ausfuehrlich' ? 'selected' : ''}>${t('ausführlich')}</option></select></label>
      ${schemata.length ? `<label class="feld"><span class="feld-kopf">${t('Farbschema der Lernseite')}<span data-hilfe="feld.farbschema"></span></span><select name="farbschema">
      <option value="standard" ${schemaAlt === 'standard' ? 'selected' : ''}>${esc(t('Wie Standard ({name_von})', { name_von: nameVon(lernseiten) }))}</option>${schemata.map(x =>
        `<option value="${esc(x.kennung)}" ${schemaAlt === x.kennung ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>` : ''}
      <label class="feld"><span class="feld-kopf">${t('Sprache der Lernseite')}<span data-hilfe="feld.sprache"></span></span><select name="sprache">${sprachOptionen(p.sprache)}</select></label></div>
      <p class="muted klein">${t('Eine andere Sprache gilt für Knöpfe und Überschriften der Lernseite und für alles, was die KI ab jetzt schreibt. Vorhandene Texte bleiben, wie sie sind.')}</p></fieldset>
    <div class="reihe ende"><button class="btn" value="nein" formnovalidate>${t('Abbrechen')}</button><button class="btn primary" value="ja">${t('Speichern')}</button></div>`;
  d.returnValue = '';
  nameVerlangen(f);
  $('#gruppeSel').onchange = (ev) => { $('#gruppeNeuFeld').hidden = ev.target.value !== NEUE_GRUPPE; };
  d.onclose = async () => {
    if (d.returnValue !== 'ja') return;
    const fd = new FormData(f);
    const k = String(fd.get('karten')).trim();
    const schemaNeu = fd.get('farbschema') || schemaAlt;   // ohne Auswahlfeld bleibt es, sonst würde „standard“ daraus
    try {
      let gruppe = fd.get('gruppe');
      if (gruppe === NEUE_GRUPPE) {
        const name = String(fd.get('gruppe_neu') || '').trim();
        gruppe = name ? (await api('POST', '/gruppen', { name })).id : (p.gruppe || '');
      }
      await api('PATCH', `/projekte/${p.slug}`, { name: String(fd.get('name')).trim(), modell: fd.get('modell'), gruppe,
        ...(fd.get('sprache') ? { sprache: fd.get('sprache') } : {}), einstellungen: {
        probeaufgaben_pro_thema: +fd.get('probe'), karten: k === 'auto' ? 'auto' : +k, erklaerstil: fd.get('stil'), max_korrekturrunden: +fd.get('runden'),
        quiz_pro_thema: +fd.get('quiz'), farbschema: schemaNeu } });
      toast(t('Gespeichert'));
      // Neues Farbschema oder neue Sprache und schon eine Lernseite: ohne KI neu bauen (dauert wenige Sekunden)
      const neueSprache = fd.get('sprache') && fd.get('sprache') !== p.sprache;
      if ((schemaNeu !== schemaAlt || neueSprache) && p.hat_seite) {
        try { await api('POST', `/projekte/${p.slug}/neu_bauen`); toast(neueSprache ? t('Lernseite in der neuen Sprache gebaut') : t('Lernseite im neuen Farbschema gebaut')); }
        catch (err) { toast(t('Lernseite nicht neu gebaut: {grund}', { grund: err.message }), true); }
      }
      route();
    } catch (err) { toast(err.message, true); }
  };
  d.showModal();
}

/* ---------------- Tab: Fotos ---------------- */
/** Eine gespeicherte PDF (Feature 021): was schon übernommen ist und wie man an die übrigen Seiten kommt. */
function pdfZeile(u) {
  const stand = !u.dabei ? t('{anzahl} Seiten, noch keine gewählt', { anzahl: zahl(u.seiten) })
    : u.alle ? (u.seiten === 1 ? t('1 Seite, schon dabei') : t('Alle {anzahl} Seiten sind dabei', { anzahl: zahl(u.seiten) }))
      : t('{anzahl} Seiten, schon dabei: {dabei}', { anzahl: zahl(u.seiten), dabei: u.dabei });
  return `<li data-pdf="${esc(u.id)}"><div><strong>${esc(u.name)}</strong><span class="muted klein">${esc(stand)}</span></div><div class="reihe">
    ${u.aenderbar && u.seiten > 1 ? `<button class="btn klein leise" data-seiten="aendern" type="button">${t('Seiten ändern')}</button>` : ''}
    ${u.alle ? '' : `<button class="btn klein" data-seiten="mehr" type="button">${u.dabei ? t('Weitere Seiten') : t('Seiten wählen')}</button>`}
    <button class="btn klein leise gefahr" data-pdf-weg type="button" aria-label="${esc(t('PDF {name} löschen', { name: u.name }))}">✕</button></div></li>`;
}

async function tabFotos(p, ziel) {
  const pdfs = p.unterlagen || [];
  const neu = p.fotos.filter(f => f.status === 'hochgeladen').length;
  const dran = neu || !p.fotos.length;   // zuerst ablesen lassen, sonst weiter: der wichtigere Knopf steht rechts
  const weiter = `<a class="btn${dran ? '' : ' primary'}" href="#/p/${p.slug}/transkripte">${t('Weiter zu den Transkripten')}</a>`;
  const ablesen = `<span class="knopf-hilfe"><button class="btn${dran ? ' primary' : ''}" id="tkBtn" ${neu ? '' : 'disabled'}>${t('Transkribieren ({neu})', { neu })}</button><span data-hilfe="knopf.transkribieren" data-name="${t('Transkribieren')}"></span></span>`;
  ziel.innerHTML = `
    <div data-bereich="fotos-hinweis"></div>
    ${schrittKopf(t('Fotos'), p.fotos.length ? (neu ? t('{anzahl} hochgeladen, {neu} noch nicht abgelesen. Die Reihenfolge änderst du per Ziehen.', { anzahl: p.fotos.length, neu }) : t('{anzahl} hochgeladen, alle abgelesen. Die Reihenfolge änderst du per Ziehen.', { anzahl: p.fotos.length })) : t('Lade deine Mitschrift hoch. Danach liest die KI sie ab.'),
      dran ? weiter + ablesen : ablesen + weiter)}
    <div class="abstand" id="vg" hidden></div>
    ${p.fotos.length || pdfs.length ? '' : '<div data-leer="fotos"></div>'}
    <label class="drop${p.fotos.length ? ' schmal' : ''}" id="drop" tabindex="0">
      <input type="file" id="datei" multiple accept=".jpg,.jpeg,.png,.webp,.heic,.heif,image/*,.pdf,.docx,.pptx,.html,.htm,.md,.markdown,.txt" hidden>
      <span>${t('<strong>Fotos oder Dateien hierher ziehen</strong> oder klicken zum Auswählen')}</span><span class="klein">${t('Fotos: JPG, PNG, WebP, HEIC · Dateien: PDF, Word (.docx), PowerPoint (.pptx), gespeicherte Webseiten (.html), Markdown, Text')}</span>
    </label>
    ${pdfs.length ? `<section class="block pdfs"><h3 class="block-kopf"><span>${t('Deine PDFs')} <span data-hilfe="feld.pdfs" data-name="${t('Deine PDFs')}"></span></span></h3><ul>${pdfs.map(pdfZeile).join('')}</ul></section>` : ''}
    <div class="fotos" id="fotos">${p.fotos.map(f => `
      <div class="foto" draggable="true" data-datei="${esc(f.datei)}">
        ${f.art === 'dokument' ? `<div class="dok-kachel" title="${esc(f.original)}"><span class="dok-typ">${esc(f.datei.split('.').pop().toUpperCase())}</span><span class="dok-name">${esc(f.original)}</span></div>`
          : `<img src="/api/projekte/${p.slug}/fotos/${esc(f.datei)}" alt="${esc(f.original)}" loading="lazy" title="${esc(f.original)}">`}
        <div class="fu"><span class="chip ${STATUS_CHIP[f.status]}">${STATUS_NAME[f.status] || esc(f.status)}</span><span class="muted klein" title="${esc(f.original)}">${esc(f.datei)}</span>
          ${f.status !== 'verarbeitet' ? `<button class="btn klein leise gefahr" data-del="${esc(f.datei)}" aria-label="${t('Löschen')}">✕</button>` : ''}</div>
      </div>`).join('')}</div>
    ${p.fotos.filter(f => f.hinweise && f.hinweise.length && f.status !== 'verarbeitet').map(f => `<div class="hinweis-box"><strong>${esc(f.original)}:</strong> ${f.hinweise.map(esc).join(' ')}</div>`).join('')}`;
  bereichFuellen('fotos-hinweis', $('[data-bereich="fotos-hinweis"]', ziel), p);
  const drop = $('#drop'), input = $('#datei');
  const leerFotos = $('[data-leer="fotos"]', ziel);
  if (leerFotos) leerFotos.replaceWith(leereAnsicht('fotos', { text: t('Fotos auswählen'), klick: () => input.click() }));
  let liest = false;
  const hoch = async (files) => {
    if (!files.length || liest) return;
    liest = true;
    const fd = new FormData();
    for (const f of files) fd.append('dateien', f);
    $('.leer', ziel)?.remove();   // sonst stünde weiter „Noch keine Fotos“ da
    drop.classList.add('liest');
    drop.innerHTML = `<div role="status"><strong>${files.length === 1 ? t('„{name}“ wird eingelesen …', { name: esc(files[0].name) }) : t('{anzahl} Dateien werden eingelesen …', { anzahl: files.length })}</strong></div>
      <div class="vg-balken unbestimmt" role="progressbar" aria-label="${t('Einlesen')}"><span></span></div>
      <span class="klein">${t('Bei einer langen PDF dauert das etwas länger.')}</span>`;
    try {
      const r = await api('POST', `/projekte/${p.slug}/fotos`, fd);
      let dok = r.neu.filter(f => f.art === 'dokument').length, foto = r.neu.length - dok;
      for (const id of r.auswahl) {   // lange PDFs: erst fragen, welche Seiten
        const a = await seitenWaehlen({ api, esc, kiName }, p.slug, id);
        if (a) for (const f of a.neu) if (f.art === 'dokument') dok++; else foto++;
      }
      if (dok || foto) toast([dok ? dok === 1 ? t('1 Datei eingelesen') : t('{anzahl} Dateien eingelesen', { anzahl: dok }) : '', foto ? foto === 1 ? t('1 Foto zum Ablesen') : t('{anzahl} Fotos zum Ablesen', { anzahl: foto }) : ''].filter(Boolean).join(' · '));
    }
    catch (e) { toast(e.message, true); }
    route();
  };
  input.onchange = () => hoch(Array.from(input.files));
  drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
  drop.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); drop.classList.add('ueber'); } });
  drop.addEventListener('dragleave', () => drop.classList.remove('ueber'));
  drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('ueber'); hoch(Array.from(e.dataTransfer.files)); });

  $$('[data-del]').forEach(b => b.onclick = async (e) => {
    e.preventDefault();
    const pdf = pdfs.find(u => u.eintraege.length === 1 && u.eintraege[0] === b.dataset.del);   // der letzte Eintrag nimmt die PDF mit
    if (!await frage(t('Löschen?'), `<p>${t('{datei} und das Transkript werden gelöscht.', { datei: esc(b.dataset.del) })}</p>${pdf ? `<p>${t('Auch die gespeicherte PDF „{name}“ wird gelöscht. Willst du nur andere Seiten, nimm „Seiten ändern“.', { name: esc(pdf.name) })}</p>` : ''}`, t('Löschen'), true)) return;
    try { await api('DELETE', `/projekte/${p.slug}/fotos/${b.dataset.del}`); route(); } catch (err) { toast(err.message, true); }
  });

  $$('[data-seiten]').forEach(b => b.onclick = async () => {
    try {
      if (await seitenWaehlen({ api, esc, kiName }, p.slug, b.closest('[data-pdf]').dataset.pdf, b.dataset.seiten === 'aendern')) { toast(t('Seiten übernommen')); route(); }
    } catch (err) { toast(err.message, true); }
  });
  $$('[data-pdf-weg]').forEach(b => b.onclick = async () => {
    const u = pdfs.find(x => x.id === b.closest('[data-pdf]').dataset.pdf);
    if (!await frage(t('PDF löschen?'), `<p>${t('„{name}“ wird aus dem Projekt gelöscht, weitere Seiten kannst du dann nicht mehr holen. Schon übernommene Texte bleiben.', { name: esc(u.name) })}</p>`, t('Löschen'), true)) return;
    try { await api('DELETE', `/projekte/${p.slug}/unterlagen/${u.id}`); route(); } catch (err) { toast(err.message, true); }
  });

  // Umsortieren per Drag & Drop
  let gezogen = null;
  $$('.foto').forEach(el => {
    el.addEventListener('dragstart', (e) => { gezogen = el; el.classList.add('zieh'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', el.dataset.datei); });
    el.addEventListener('dragend', () => el.classList.remove('zieh'));
    el.addEventListener('dragover', (e) => { if (gezogen) { e.preventDefault(); const r = el.getBoundingClientRect(); el.parentNode.insertBefore(gezogen, e.clientX < r.left + r.width / 2 ? el : el.nextSibling); } });
    el.addEventListener('drop', async (e) => {
      if (!gezogen) return;
      e.preventDefault(); e.stopPropagation(); gezogen = null;
      try { await api('PATCH', `/projekte/${p.slug}/fotos`, { reihenfolge: $$('.foto').map(x => x.dataset.datei) }); toast(t('Reihenfolge gespeichert')); }
      catch (err) { toast(err.message, true); route(); }
    });
  });

  const starte = async (auftrag) => {
    const vorher = $('#vg').hidden;
    $('#tkBtn').disabled = true;
    let e;
    try { e = await jobStarten(p.slug, auftrag, $('#vg'), { zusammenfassung: () => t('Fotos gelesen') }); }
    catch (err) {   // abgelehnt (stiller Abbruch, 409 …): Knopf wieder frei, keine Fortschrittsanzeige
      $('#tkBtn').disabled = false; $('#vg').hidden = vorher;
      if (!(err instanceof StillerAbbruch)) throw err;
      return;
    }
    toast(e.typ === 'fertig' ? t('Transkription fertig') : endeText(e), e.typ === 'fehler');
    if (e.typ === 'fertig') setTimeout(() => { location.hash = `#/p/${p.slug}/transkripte`; }, 800);
    else $('#tkBtn').disabled = false;
  };
  $('#tkBtn').onclick = () => starte({ art: 'transkribieren' }).catch(e => toast(e.message, true));
  if (p.laeuft) { $('#tkBtn').disabled = true; vorgangZeigen($('#vg'), p.laeuft, { zusammenfassung: () => t('Fotos gelesen') }).then(() => route()); }
}

/* ---------------- Tab: Transkripte ---------------- */
async function tabTranskripte(p, ziel, auswahl) {
  const fotos = p.fotos.filter(f => f.status !== 'hochgeladen');
  if (!fotos.length) {
    ziel.replaceChildren(leereAnsicht('transkripte', { text: t('Zu den Fotos'), klick: zuSchritt(p.slug, 'fotos') }));
    return;
  }
  const offen = fotos.filter(f => f.status !== 'verarbeitet');
  const akt = fotos.find(f => f.datei === auswahl) || offen[0] || fotos[0];
  const alleKontrolliert = offen.length > 0 && offen.every(f => f.status === 'kontrolliert');
  ziel.innerHTML = `
    ${schrittKopf(t('Transkripte'), t('Vergleiche den Text mit deinem Foto und bessere Fehler aus.'),
      `<a class="btn${alleKontrolliert ? ' primary' : ''}" href="#/p/${p.slug}/generieren" ${alleKontrolliert ? '' : 'aria-disabled="true"'}>${t('Weiter zum Generieren')}</a>`)}
    <div class="tk-liste">${fotos.map(f => `<a class="tk-blatt" data-datei="${esc(f.datei)}" href="#/p/${p.slug}/transkripte/${esc(f.datei)}" ${f === akt ? 'aria-current="true"' : ''}>${esc(f.datei)} <span class="chip ${STATUS_CHIP[f.status]}">${f.status === 'kontrolliert' ? '✓' : f.status === 'verarbeitet' ? t('fertig') : t('offen')}</span>${f.markiert_wirksam === 'nur_markiert' ? ` <span class="chip akz chip-markiert">${t('✎ nur Markiertes')}</span>` : ''}</a>`).join('')}</div>
    <div class="tk">
      <div class="tk-links block"><h3 class="block-kopf">${akt.art === 'dokument' ? t('Datei') : t('Dein Foto')}</h3>${akt.art === 'dokument'
        ? `<div class="dok-info"><strong>${esc(akt.original)}</strong><p class="muted klein">${t('Ohne KI eingelesen. Bitte kurz prüfen und Themen abwählen, die nicht auf die Lernseite sollen.')}</p><div id="tkHinweise"></div></div>`
        : `<div class="viewer" id="viewer"><div class="flaeche" id="flaeche"><img id="bild" src="/api/projekte/${p.slug}/fotos/${esc(akt.datei)}" alt="${t('Foto {datei}', { datei: esc(akt.datei) })}"></div><span class="viewer-hilfe">${t('Mausrad: Zoom · Ziehen: Verschieben · Doppelklick: zurücksetzen')}</span></div>`}
        <details class="themen-wahl" id="themenWahl" ${akt.art === 'dokument' ? 'open' : ''}><summary>${t('Themenauswahl')} <span class="muted klein" id="themenZahl"></span></summary>
          <div class="reihe klein"><button class="btn klein" id="alleThemen" type="button">${t('Alle')}</button><button class="btn klein" id="keineThemen" type="button">${t('Keine')}</button></div>
          <div id="themenListe" class="themen-liste"></div></details>
        <div id="dokBilder" class="dok-bilder"></div>
      </div>
      <div class="block"><div class="block-kopf"><h3>${t('Gelesener Text')}</h3>${akt.art === 'foto' && akt.status !== 'verarbeitet' ? `<div class="reihe klein tk-werkzeug"><button class="btn klein" id="markieren" type="button">${t('Markieren')}</button><span data-hilfe="knopf.markieren" data-name="${t('Markieren')}"></span></div>` : ''}</div><textarea id="md" spellcheck="false" aria-label="${t('Transkript')}"></textarea></div>
      <div class="block"><h3 class="block-kopf">${t('So sieht er aus')}</h3><div id="markiertBox"></div><div class="vorschau" id="vs"></div></div>
    </div>
    <div class="reihe abstand tk-aktionen block">
      ${akt.status === 'verarbeitet' ? `<button class="btn" id="speichern">${t('Speichern')}</button><span class="muted">${t('Dieser Text ist schon in der Lernseite. Änderungen wirken erst, wenn du sie im Schritt „Generieren“ ganz neu erzeugst.')}</span>` : `
      <button class="btn" id="speichern">${t('Speichern')}</button>
      <button class="btn" id="neuTk">${akt.art === 'dokument' ? t('Neu einlesen') : t('Neu transkribieren')}</button>
      <button class="btn primary" id="ok">${akt.status === 'kontrolliert' ? t('Kontrolliert ✓ (speichern)') : t('Kontrolliert ✓')}</button>`}
      <span class="muted klein" id="status"></span>
    </div>
    <div class="abstand" id="vg" hidden></div>`;

  const info = await api('GET', `/projekte/${p.slug}/transkripte/${akt.datei}`);
  const ta = $('#md'), vs = $('#vs');
  ta.value = info.md;
  let geaendert = false;
  let aus = new Set(info.ausgeschlossen || []);
  const bildUrl = (d) => `/api/projekte/${p.slug}/fotos/${encodeURIComponent(d)}`;
  if ($('#tkHinweise')) $('#tkHinweise').innerHTML = (info.hinweise || []).map(h => `<div class="hinweis-box">${esc(h)}</div>`).join('');
  if (info.bilder && info.bilder.length) $('#dokBilder').innerHTML = `<div class="eyebrow">${t('{anzahl} Bild(er) aus der Datei', { anzahl: info.bilder.length })}</div><div class="dok-bild-raster">` +
    info.bilder.map(b => `<img src="${bildUrl(b)}" alt="${esc(b)}" title="${esc(b)}" loading="lazy">`).join('') + '</div>';
  // Themenauswahl: abgewählte Abschnitte gehen nicht an die KI (der Text bleibt erhalten)
  const themenZeichnen = () => {
    const us = ueberschriftenListe(ta.value);
    $('#themenZahl').textContent = us.length ? t('{gewaehlt} von {anzahl} gewählt', { gewaehlt: us.length - [...aus].filter(a => us.some(u => u.text === a)).length, anzahl: us.length }) : t('(keine Überschriften)');
    $('#themenWahl').hidden = !us.length;
    // Unterthemen eines abgewählten Themas fallen mit weg → ausgegraut anzeigen
    const durchEltern = us.map(u => us.some(v => aus.has(v.text) && v.zeile < u.zeile && u.zeile < v.ende && v.ebene < u.ebene));
    $('#themenListe').innerHTML = us.map((u, i) => `<label class="thema-zeile${durchEltern[i] ? ' gesperrt' : ''}" style="padding-left:${(u.ebene - Math.min(...us.map(x => x.ebene))) * 16 + 4}px"${durchEltern[i] ? ` title="${t('Fällt mit dem übergeordneten Thema weg')}"` : ''}>
      <input type="checkbox" data-thema="${i}" ${aus.has(u.text) || durchEltern[i] ? '' : 'checked'} ${akt.status === 'verarbeitet' || durchEltern[i] ? 'disabled' : ''}>
      <span>${esc(u.text)}</span><span class="muted klein">${u.zeichen > 999 ? Math.round(u.zeichen / 100) / 10 + 'k' : u.zeichen} Z.</span></label>`).join('');
    $$('#themenListe input').forEach(cb => cb.onchange = () => {
      const u = us[+cb.dataset.thema];
      if (cb.checked) aus.delete(u.text); else aus.add(u.text);
      geaendert = true; $('#status').textContent = t('ungespeichert'); themenZeichnen(); vorschau();
    });
  };
  const alleSetzen = (an) => { aus = an ? new Set() : new Set(ueberschriftenListe(ta.value).map(u => u.text)); geaendert = true; themenZeichnen(); vorschau(); };
  $('#alleThemen').onclick = () => alleSetzen(true);
  $('#keineThemen').onclick = () => alleSetzen(false);
  // Zoombares Foto mit bbox-Overlay (nur bei Fotos)
  const viewer = $('#viewer') || document.createElement('div'), flaeche = $('#flaeche') || document.createElement('div'), bild = $('#bild') || new Image();
  let z = 1, x = 0, y = 0, start = null;
  const anwenden = () => { flaeche.style.transform = `translate(${x}px,${y}px) scale(${z})`; };
  const einpassen = () => { const s = viewer.clientWidth / (bild.naturalWidth || 1); z = Math.min(1, s); x = 0; y = 0; anwenden(); };
  bild.onload = () => { bild.width = bild.naturalWidth; einpassen(); boxen(); };
  if (bild.complete && bild.naturalWidth) bild.onload();   // Foto war schneller als der Text: dann kommt kein `load` mehr
  viewer.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = viewer.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const nz = Math.min(6, Math.max(0.1, z * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
    x = mx - (mx - x) * nz / z; y = my - (my - y) * nz / z; z = nz; anwenden();
  }, { passive: false });
  const zeiger = new Map(); let pinch = null;
  viewer.addEventListener('pointerdown', (e) => { viewer.setPointerCapture(e.pointerId); zeiger.set(e.pointerId, e); start = { px: e.clientX, py: e.clientY, x, y }; });
  viewer.addEventListener('pointermove', (e) => {
    if (!zeiger.has(e.pointerId)) return;
    zeiger.set(e.pointerId, e);
    if (zeiger.size === 2) {
      const [a, b] = Array.from(zeiger.values());
      const d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
      if (pinch) { z = Math.min(6, Math.max(0.1, pinch.z * d / pinch.d)); anwenden(); } else pinch = { d, z };
      return;
    }
    if (start) { x = start.x + e.clientX - start.px; y = start.y + e.clientY - start.py; anwenden(); }
  });
  const ende = (e) => { zeiger.delete(e.pointerId); if (zeiger.size < 2) pinch = null; if (!zeiger.size) start = null; };
  viewer.addEventListener('pointerup', ende); viewer.addEventListener('pointercancel', ende);
  viewer.addEventListener('dblclick', einpassen);
  function boxen() {
    $$('.bbox', flaeche).forEach(b => b.remove());
    const W = bild.naturalWidth, H = bild.naturalHeight;
    for (const m of ta.value.matchAll(/\[\[SKIZZE ([^\]]*)\]\]/g)) {
      const bb = /bbox=([\d.]+),([\d.]+),([\d.]+),([\d.]+)/.exec(m[1]);
      if (!bb) continue;
      const art = (/art=(\w+)/.exec(m[1]) || [])[1] || 'skizze';
      const d = document.createElement('div'); d.className = 'bbox';
      Object.assign(d.style, { left: bb[1] * W + 'px', top: bb[2] * H + 'px', width: bb[3] * W + 'px', height: bb[4] * H + 'px' });
      d.innerHTML = `<span>${esc(art)}</span>`; flaeche.append(d);
    }
  }
  // „Nur Markiertes“ (Feature 012): Hinweis mit Schalter, sichtbar genau dann, wenn das Transkript Markierungen hat
  let nurMarkiert = !!info.nur_markiert;
  const markiertZeichnen = () => {
    const kasten = $('#markiertBox');
    if (!kasten || akt.art !== 'foto') return;
    const n = markierungenZahl(ta.value);
    let box = $('#markiertHinweis');
    const wirksam = nurMarkiert && n > 0 && markierungenZahl(abschnitteFiltern(ta.value, [...aus])) > 0;
    const chip = $(`.tk-liste a[data-datei="${CSS.escape(akt.datei)}"]`);
    if (chip) {
      const c = $('.chip-markiert', chip);
      if (wirksam && !c) chip.insertAdjacentHTML('beforeend', ` <span class="chip akz chip-markiert">${t('✎ nur Markiertes')}</span>`);
      else if (!wirksam && c) c.remove();
    }
    if (!n) { if (box) box.remove(); return; }
    const fertig = akt.status === 'verarbeitet';
    if (!box) {
      box = document.createElement('div');
      box.className = 'hinweis-box markiert-hinweis'; box.id = 'markiertHinweis';
      box.innerHTML = `<p class="markiert-frage"></p>
        <label class="schalter"><input type="checkbox" id="nurMarkiert"> ${t('Nur Markiertes verwenden')}</label><span data-hilfe="feld.nur_markiert" data-name="${t('Nur Markiertes verwenden')}"></span>
        <p class="markiert-nichts klein" id="markiertNichts" hidden>${t('Alle Markierungen sind abgewählt – aus diesem Foto entsteht nichts.')}</p>`;
      kasten.append(box);
      $('#nurMarkiert').onchange = async (ev) => {
        const cb = ev.target, an = cb.checked;
        try {
          const r = await api('POST', `/projekte/${p.slug}/nur_markiert`, { dateien: [akt.datei], an });
          nurMarkiert = an; akt.nur_markiert = an;
          const neu = r.fotos.find(f => f.datei === akt.datei); if (neu) Object.assign(akt, neu);
          markiertZeichnen();
        } catch (e) { cb.checked = nurMarkiert; toast(e.message, true); }
      };
    }
    $('.markiert-frage', box).innerHTML = fertig ? t('Dieses Foto ist schon verarbeitet.')
      : `${t('Auf diesem Foto ist etwas markiert (')}<span id="markiertZahl">${n}</span>${t(') – nur das Markierte verwenden?')}`;
    const cb = $('#nurMarkiert'); cb.checked = nurMarkiert; cb.disabled = fertig;
    $('#markiertNichts').hidden = !(nurMarkiert && markierungenZahl(abschnitteFiltern(ta.value, [...aus])) === 0);
  };
  let wecker = null;
  const vorschau = () => {
    const n = [...aus].filter(a => ueberschriftenListe(ta.value).some(u => u.text === a)).length;
    vs.innerHTML = (n ? `<p class="hinweis-box klein">${t('{anzahl} Abschnitt(e) abgewählt – sie gehen nicht an die KI.', { anzahl: n })}</p>` : '') + mdHtml(abschnitteFiltern(ta.value, [...aus]), bildUrl);
    typeset(vs); boxen(); markiertZeichnen();
  };
  ta.addEventListener('input', () => { geaendert = true; $('#status').textContent = t('ungespeichert'); markiertZeichnen(); clearTimeout(wecker); wecker = setTimeout(() => { vorschau(); themenZeichnen(); }, 300); });
  if ($('#markieren')) $('#markieren').onclick = () => {
    const r = markierungUmschalten(ta.value, ta.selectionStart, ta.selectionEnd);
    if (!r) { toast(t('Wähle zuerst den Text aus, der markiert werden soll.')); return; }
    ta.value = r.text; ta.focus(); ta.setSelectionRange(r.anfang, r.ende);
    ta.dispatchEvent(new Event('input'));   // Vorschau, Themenauswahl und Hinweis ziehen nach wie beim Tippen
  };
  themenZeichnen();
  if (window.MathJax && MathJax.startup && MathJax.startup.promise) MathJax.startup.promise.then(vorschau); else window.addEventListener('load', vorschau);
  vorschau();

  const speichern = async (kontrolliert) => {
    try {
      const gueltig = new Set(ueberschriftenListe(ta.value).map(u => u.text));
      await api('PUT', `/projekte/${p.slug}/transkripte/${akt.datei}`, { md: ta.value, kontrolliert, ausgeschlossen: [...aus].filter(a => gueltig.has(a)) });
      geaendert = false; toast(kontrolliert ? t('Als kontrolliert markiert') : t('Gespeichert'));
      if (kontrolliert) {
        const naechstes = offen.find(f => f.datei !== akt.datei && f.status !== 'kontrolliert');
        location.hash = naechstes ? `#/p/${p.slug}/transkripte/${naechstes.datei}` : `#/p/${p.slug}/transkripte/${akt.datei}`;
        if (!naechstes) route();
      } else $('#status').textContent = t('gespeichert');
    } catch (e) { toast(e.message, true); }
  };
  $('#speichern').onclick = () => speichern(akt.status === 'kontrolliert');
  if (akt.status === 'verarbeitet') { window.onbeforeunload = () => (geaendert ? true : undefined); return; }
  $('#ok').onclick = () => speichern(true);
  $('#neuTk').onclick = async () => {
    if (geaendert && !await frage(akt.art === 'dokument' ? t('Neu einlesen?') : t('Neu transkribieren?'), `<p>${t('Deine ungespeicherten Änderungen gehen verloren.')}</p>`, 'Ja', true)) return;
    $('#neuTk').disabled = true;
    if (akt.art === 'dokument') {
      try { await api('POST', `/projekte/${p.slug}/dokumente/${akt.datei}/neu_einlesen`); toast(t('Neu eingelesen')); geaendert = false; route(); }
      catch (err) { toast(err.message, true); $('#neuTk').disabled = false; }
      return;
    }
    try {
      const e = await jobStarten(p.slug, { art: 'transkribieren', dateien: [akt.datei] }, $('#vg'), { zusammenfassung: () => t('Foto gelesen') });
      toast(e.typ === 'fertig' ? t('Neu transkribiert') : endeText(e), e.typ === 'fehler'); route();
    } catch (err) { fehlerMelden(err); $('#neuTk').disabled = false; }
  };
  window.onbeforeunload = () => (geaendert ? true : undefined);
}

/* ---------------- Tab: Generieren ---------------- */
/** Wie lange das dauert. Gemessen ist nur Claude, sonst steht da kein Wert. */
const genDauer = (modell) => (modell === 'claude_code' ? t('Das dauert mit Claude meist 2–6 Minuten.')
  : modell === 'ollama' ? t('Auf deinem Computer kann das lange dauern. Du siehst dabei, was gerade passiert.')
    : t('Mit {ki_name} dauert das meist einige Minuten, bei Überlastung auch länger.', { ki_name: esc(kiName(modell)) }));

async function tabGenerieren(p, ziel) {
  const bereit = p.fotos.filter(f => f.status === 'kontrolliert');
  const offen = p.fotos.filter(f => f.status === 'transkribiert' || f.status === 'hochgeladen');
  const neuMoeglich = p.zahlen && p.fotos.some(f => f.status === 'verarbeitet');
  const e = p.einstellungen;
  // „Nur Markiertes“ (012): Fotos, aus denen nichts übrig bleibt, und ob damit gar nichts zu generieren ist
  const nichts = bereit.filter(f => f.markiert_wirksam === 'nichts');
  const nurNichts = bereit.length > 0 && nichts.length === bereit.length;
  const markierte = bereit.filter(f => f.markiert);   // Fotos mit Markierungen: für den Sammelschalter
  const markiertAn = markierte.filter(f => f.nur_markiert).length;
  const sammelKasten = markierte.length ? `<div class="markiert-alle">
        <label class="schalter"><input type="checkbox" id="nurMarkiertAlle" ${p.laeuft ? 'disabled' : ''}>
          <span>${markierte.length === 1 ? t('1 Foto hat Markierungen – bei ihm nur Markiertes verwenden') : t('{anzahl} Fotos haben Markierungen – bei allen nur Markiertes verwenden', { anzahl: markierte.length })}</span></label>
        <span class="muted klein" id="nurMarkiertStand">${markiertAn > 0 && markiertAn < markierte.length ? t('(bei {markiert_an} von {anzahl} an)', { markiert_an: markiertAn, anzahl: markierte.length }) : ''}</span>
        <span data-hilfe="feld.nur_markiert_alle" data-name="${t('Nur Markiertes bei allen')}"></span>
      </div>` : '';
  ziel.innerHTML = `
    ${schrittKopf(t('Lernseite generieren'), `${bereit.length ? bereitText(bereit.length, Boolean(p.zahlen)) : p.zahlen ? t('Alle kontrollierten Texte sind schon in der Lernseite. Fehlt etwas, nimm „Ergänzen“ in der Vorschau oder lade neue Fotos hoch.') : t('Keine kontrollierten Fotos bereit.')}
      ${offen.length ? offen.length === 1 ? t('Ein Foto ist noch nicht kontrolliert und wird übersprungen.') : t('{anzahl} Fotos sind noch nicht kontrolliert und werden übersprungen.', { anzahl: offen.length }) : ''}`,
      `<span class="knopf-hilfe"><button class="btn" id="bauen" ${p.zahlen && !p.laeuft ? '' : 'disabled'} title="${t('Alles neu prüfen und bauen, ohne KI')}">${t('Nur neu prüfen &amp; bauen')}</button><span data-hilfe="knopf.pruefen_bauen" data-name="${t('Nur neu prüfen und bauen')}"></span></span>
       ${neuMoeglich ? `<span class="knopf-hilfe"><button class="btn" id="genNeu" ${p.laeuft ? 'disabled' : ''}>${t('Ganz neu erzeugen …')}</button><span data-hilfe="knopf.neu_erzeugen" data-name="${t('Ganz neu erzeugen')}"></span></span>` : ''}
       <span class="knopf-hilfe"><button class="btn primary" id="gen" ${bereit.length && !nurNichts && !p.laeuft ? '' : 'disabled'}>${t('Generieren')}</button><span data-hilfe="knopf.generieren" data-name="${t('Generieren')}"></span></span>`)}
    <div class="abstand" id="vg" hidden></div>
    ${bereit.length || p.zahlen ? '' : '<div data-leer="generieren"></div>'}
      ${sammelKasten}
      ${nichts.map(f => `<div class="hinweis-box markiert-hinweis markiert-leer">${t('Bei {original} ist „Nur Markiertes“ an, aber alle Markierungen sind abgewählt – daraus entsteht nichts.', { original: esc(f.original) })}</div>`).join('')}
      ${nurNichts ? `<div class="hinweis-box markiert-hinweis markiert-leer">${t('Deshalb kannst du nicht generieren. Schalte „Nur Markiertes“ im Schritt Transkripte aus oder wähle die Abschnitte mit den Markierungen wieder an.')}</div>` : ''}
    <section class="gen-werte block" aria-label="${t('So wird die Lernseite')}"><div class="gen-werte-kopf"><h3>${t('So wird die Lernseite')}</h3><button class="btn klein leise" id="genAendern" type="button">${t('Ändern')}</button></div>
      <div class="gen-werte-teile"><div><h4>${t('Übungen je Thema')}</h4><dl><div><dt>${t('Probeaufgaben')}</dt><dd>${e.probeaufgaben_pro_thema}</dd></div><div><dt>${t('Quizfragen')}</dt><dd>${e.quiz_pro_thema ?? 5}</dd></div><div><dt>${t('Karteikarten')}</dt><dd>${e.karten === 'auto' ? t('automatisch') : esc(e.karten)}</dd></div></dl></div>
        <div><h4>${t('Text und Prüfung')}</h4><dl><div><dt>${t('Erklärstil')}</dt><dd>${e.erklaerstil === 'ausfuehrlich' ? t('ausführlich') : t('knapp')}</dd></div><div><dt>${t('Korrekturrunden')}</dt><dd>${t('bis zu {anzahl}', { anzahl: e.max_korrekturrunden })}</dd></div></dl></div></div>
      <p class="muted klein">${genDauer(p.modell)}</p></section>`;
  $('#genAendern').onclick = () => projektEinstellungen(p);
  const leerGen = $('[data-leer="generieren"]', ziel);
  if (leerGen) leerGen.replaceWith(leereAnsicht('generieren', { text: t('Zu den Transkripten'), klick: zuSchritt(p.slug, 'transkripte') }));
  const zusammenfassung = (erg) => {
    const s = (erg && erg.status) || {};
    return `<p>${erg && erg.neu !== undefined ? `${t('<strong>{anzahl}</strong> Elemente neu', { anzahl: esc(erg.neu) })} · ` : ''}
      ${belegtChips(erg)}
      <span class="chip warn">${t('{anzahl} ungeprüft', { anzahl: esc(s.nicht_pruefbar || 0) })}</span> <span class="chip err">${t('{anzahl} mit ⚠', { anzahl: esc(s.fehler || 0) })}</span>
      ${erg && erg.runden ? ` · ${t('{anzahl} Korrekturrunde(n)', { anzahl: esc(erg.runden) })}` : ''}</p>
      <a class="btn primary" href="#/p/${esc(p.slug)}/vorschau">${t('Zur Vorschau')}</a>`;
  };
  const fertig = (ev) => {
    if (ev.typ !== 'fertig') { toast(endeText(ev), ev.typ !== 'abgebrochen'); $('#bauen').disabled = !p.zahlen; $('#gen').disabled = !bereit.length || nurNichts; if (neuKnopf) neuKnopf.disabled = false; }
    else $('#gen').disabled = true;
  };
  const neuKnopf = $('#genNeu');
  const los = async (art, neu = false) => {
    const vorher = [$('#gen').disabled, $('#bauen').disabled, $('#vg').hidden];
    $('#gen').disabled = $('#bauen').disabled = true; if (neuKnopf) neuKnopf.disabled = true;
    try { fertig(await jobStarten(p.slug, neu ? { art, neu } : { art }, $('#vg'), { zusammenfassung, rueckfrage: art === 'generieren' })); }
    catch (err) {
      [$('#gen').disabled, $('#bauen').disabled, $('#vg').hidden] = vorher; if (neuKnopf) neuKnopf.disabled = false;   // abgelehnt: alles wie vorher
      fehlerMelden(err);
    }
  };
  const sammel = $('#nurMarkiertAlle');
  if (sammel) {
    sammel.checked = markiertAn === markierte.length;
    sammel.indeterminate = markiertAn > 0 && markiertAn < markierte.length;
    sammel.onchange = async () => {
      const an = sammel.checked;
      try {
        const r = await api('POST', `/projekte/${p.slug}/nur_markiert`, { dateien: markierte.map(f => f.datei), an });
        tabGenerieren(r, ziel);   // mit der Antwort neu zeichnen
      } catch (e) { sammel.checked = !an; toast(e.message, true); }
    };
  }
  $('#gen').onclick = () => los('generieren');
  if (neuKnopf) neuKnopf.onclick = async () => {
    if (await frage(t('Lernseite ganz neu erzeugen?'), `<p>${t('Die KI baut die Seite aus allen kontrollierten Texten von vorn. Das kostet so viel wie beim ersten Mal.')}</p>
      <p>${t('Eigene Änderungen an der Seite und dein Übungsfortschritt gehen dabei verloren. Klappt es nicht, bleibt die jetzige Seite.')}</p>`, t('Neu erzeugen'), true)) los('generieren', true);
  };
  $('#bauen').onclick = () => los('pruefen_bauen');
  if (p.laeuft) vorgangZeigen($('#vg'), p.laeuft, { zusammenfassung, rueckfrage: true }).then(fertig);
}

/* ---------------- Diagramme: Mermaid in der Vorschau zeichnen ---------------- */
// Mermaid braucht einen echten Browser. Die Tool-Vorschau zeichnet daher alle Diagramme ohne SVG
// (hell + dunkel), schickt sie an den Server und lässt die Seite neu bauen. Die Lernseite selbst
// enthält danach nur fertige SVGs.
let mermaidLaden = null;
function mermaidHolen() {
  if (!mermaidLaden) mermaidLaden = new Promise((ok, fehler) => {
    const s = document.createElement('script'); s.src = '/mermaid.js';
    s.onload = () => ok(window.mermaid); s.onerror = () => fehler(new Error('mermaid.js nicht gefunden (npm install?)'));
    document.head.appendChild(s);
  });
  return mermaidLaden;
}
const MERMAID_THEMES = {
  hell: { darkMode: false, background: 'transparent', fontFamily: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', fontSize: '15px',
    primaryColor: '#efe6d6', primaryBorderColor: '#a8482a', primaryTextColor: '#2b231d', secondaryColor: '#f6e3d9', tertiaryColor: '#fffcf6',
    lineColor: '#7d6f61', textColor: '#2b231d', noteBkgColor: '#f7ecd2', noteTextColor: '#2b231d', actorBkg: '#efe6d6', actorBorder: '#a8482a',
    signalColor: '#3a3029', labelBoxBkgColor: '#efe6d6', sectionBkgColor: '#efe6d6', altSectionBkgColor: '#fffcf6', taskBkgColor: '#a8482a',
    taskTextColor: '#fffaf4', taskBorderColor: '#8a3a22', gridColor: '#e0d4bf', doneTaskBkgColor: '#7d6f61', critBkgColor: '#b0393a',
    edgeLabelBackground: '#fffcf6', attributeBackgroundColorOdd: '#fffcf6', attributeBackgroundColorEven: '#f5efe4', clusterBkg: '#f5efe4', clusterBorder: '#e0d4bf' },
  dunkel: { darkMode: true, background: 'transparent', fontFamily: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', fontSize: '15px',
    primaryColor: '#2e2823', primaryBorderColor: '#e38b66', primaryTextColor: '#f1e8dc', secondaryColor: '#3b2820', tertiaryColor: '#241f1b',
    lineColor: '#a99a89', textColor: '#f1e8dc', noteBkgColor: '#3a2e15', noteTextColor: '#f1e8dc', actorBkg: '#2e2823', actorBorder: '#e38b66',
    signalColor: '#e3d8ca', labelBoxBkgColor: '#2e2823', sectionBkgColor: '#2e2823', altSectionBkgColor: '#241f1b', taskBkgColor: '#e38b66',
    taskTextColor: '#1b1714', taskBorderColor: '#e38b66', gridColor: '#3d352e', doneTaskBkgColor: '#a99a89', critBkgColor: '#ee8787',
    edgeLabelBackground: '#241f1b', attributeBackgroundColorOdd: '#241f1b', attributeBackgroundColorEven: '#2e2823', clusterBkg: '#2e2823', clusterBorder: '#3d352e' },
};
async function diagrammeZeichnen(slug, status) {
  let offen = [];
  try { offen = await api('GET', `/projekte/${slug}/diagramme/offen`); } catch (e) { return 0; }
  if (!offen.length) return 0;
  if (status) status(t('Zeichne {anzahl} Diagramm(e) …', { anzahl: offen.length }));
  let mm;
  try { mm = await mermaidHolen(); } catch (e) { toast(e.message, true); return 0; }
  let n = 0;
  for (const d of offen) {
    const svgs = {};
    try {
      for (const art of ['hell', 'dunkel']) {
        mm.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'base', themeVariables: MERMAID_THEMES[art],
          htmlLabels: false, flowchart: { htmlLabels: false },
          gantt: { useWidth: 720, todayMarker: 'off', axisFormat: '%d.%m.', fontSize: 13, sectionFontSize: 13, barHeight: 24, barGap: 6 } });
        const { svg } = await mm.render(`dg-${d.hash}-${art}`, d.quelle);
        // Als XML schreiben: Der Server liest das SVG streng ein (genut/svg_sicher.py)
        svgs[art] = new XMLSerializer().serializeToString(new DOMParser().parseFromString(svg, 'text/html').querySelector('svg'));
      }
      await api('PUT', `/projekte/${slug}/diagramme/${d.hash}`, svgs);
    } catch (e) {
      await api('PUT', `/projekte/${slug}/diagramme/${d.hash}`, { fehler: String(e.message || e).slice(0, 500) }).catch(() => {});
    }
    document.querySelectorAll(`[id^="dg-${d.hash}"], [id^="ddg-${d.hash}"]`).forEach(el => el.remove());  // Mermaid-Reste
    n++;
  }
  await api('POST', `/projekte/${slug}/neu_bauen`);
  return n;
}

/** Zusammenfassung nach dem Prüfen. Vorgänge aus älteren Versionen kennen `belegt` nicht. */
function belegtChips(erg) {
  const s = (erg && erg.status) || {}, b = erg && erg.belegt;
  const chip = (n, text, art = '') => `<span class="chip${art}">${esc(n)} ${text}</span>`;
  if (!b) return `${chip(s.ok || 0, t('geprüft ✓'), ' ok')} ${chip(s.ungeprueft || 0, t('ohne Prüfbedarf'))}`;
  const rest = (s.ungeprueft || 0) + (s.ok || 0) - b.gerechnet - b.graph - b.sql;
  return [chip(b.gerechnet, t('geprüft ✓'), ' ok'), b.graph && chip(b.graph, t('Graph geprüft')), b.sql && chip(b.sql, t('SQL ausgeführt')),
    chip(rest, t('ohne Prüfbedarf'))].filter(Boolean).join(' ');
}

/* ---------------- Tab: Vorschau ---------------- */
// Dieselbe Regel wie `nachweis` in genut/render/nachweis.py: Was belegt ein Element, dessen Prüfung „ok“ ist?
function nachweis(el) {
  if (!el.pruefung || el.pruefung.status !== 'ok') return '';
  if (el.ergebnis && 'schritte' in el) return el.ergebnis.check ? 'gerechnet' : '';
  if ('frage_md' in el) return el.check ? 'gerechnet' : '';
  if (['reaktion', 'buchungssatz', 'struktur'].includes(el.typ)) return 'gerechnet';
  if (['formel', 'graph'].includes(el.typ) && el.graph) return 'graph';
  return el.typ === 'sql' ? 'sql' : '';
}
const NACHWEIS_ICON = { gerechnet: `<span title="${t('geprüft')}" style="color:var(--ok)">✓</span>`,
  graph: `<span class="muted" title="${t('Graph geprüft, die Formel selbst nicht')}">${t('Graph')}</span>`,
  sql: `<span class="muted" title="${t('Die Abfrage läuft ohne Fehler')}">${t('SQL')}</span>`, '': '' };
const ST_ICON = { fehler: `<span title="${t('Fehler')}" style="color:var(--err)">⚠</span>`,
  nicht_pruefbar: `<span title="${t('ungeprüft')}" style="color:var(--warn)">⚠</span>`, ungeprueft: '' };

/** Art eines Elements im Baum der Vorschau; auf Deutsch ist es die Kennung selbst. */
const ART_NAME = {
  text: t('text', {}, 'art'), definition: t('definition', {}, 'art'), regel: t('regel', {}, 'art'),
  formel: t('formel', {}, 'art'), graph: t('graph', {}, 'art'), tabelle: t('tabelle', {}, 'art'),
  bild: t('bild', {}, 'art'), hinweis: t('hinweis', {}, 'art'), code: t('code', {}, 'art'), befehl: t('befehl', {}, 'art'),
  vokabel: t('vokabel', {}, 'art'), reaktion: t('reaktion', {}, 'art'), struktur: t('struktur', {}, 'art'),
  sql: t('sql', {}, 'art'), subnetzrechner: t('subnetzrechner', {}, 'art'), lueckentext: t('lueckentext', {}, 'art'),
  textsorte: t('textsorte', {}, 'art'), werk: t('werk', {}, 'art'), zeitleiste: t('zeitleiste', {}, 'art'),
  klimadiagramm: t('klimadiagramm', {}, 'art'), diagramm: t('diagramm', {}, 'art'),
  buchungssatz: t('buchungssatz', {}, 'art'), kalkulation: t('kalkulation', {}, 'art'), aufgabe: t('aufgabe', {}, 'art'),
  probe: t('probe', {}, 'art'), karte: t('karte', {}, 'art'), quiz: t('quiz', {}, 'art'), 'w/f': t('w/f', {}, 'art'),
};
/** Markdown-Text ohne die Zeichen für fett, kursiv und Code. Formeln bleiben, wie sie sind: Dort ist * ein Malzeichen. */
function ohneAuszeichnung(md) {
  const formeln = [];
  return ersetzeStellen(String(md), texStellen(String(md), 0), (f) => `\u0001${formeln.push(f) - 1}\u0001`)
    .replace(/`([^`]+)`/g, '$1').replace(/^[^]*\S\*\*/, (x) => x.replace(/\*\*(?=\S)([^]*?\S)\*\*/g, '$1'))   // nur bis zum letzten Ende: sonst quadratisch
    .replace(/(^|[^\w*])\*(?=[^\s*])([^*]*[^\s*])\*(?![\w*])/g, '$1$2')
    .replace(/\u0001(\d+)\u0001/g, (_, i) => formeln[i]);
}
function kurztext(el) {
  const md = (feld) => (el[feld] ? ohneAuszeichnung(el[feld]) : '');
  const text = md('titel') || md('begriff') || md('md') || el.tex || md('vorne_md') || md('frage_md') || el.alt || el.wort || el.befehl || el.name || el.ort ||
    el.gleichung || md('aufgabe_md') || md('anweisung_md') || md('text') || el.mermaid || el.start || (el.kopf || []).join(' | ') || '';
  return String(text).replace(/\\[()[\]]/g, '').replace(/\s+/g, ' ').slice(0, 90);
}

async function tabVorschau(p, ziel, extra) {
  if (!p.hat_seite) { ziel.replaceChildren(leereAnsicht('vorschau', { text: t('Zum Generieren'), klick: zuSchritt(p.slug, 'generieren') })); return; }
  const doc = await api('GET', `/projekte/${p.slug}/inhalt`);
  ziel.innerHTML = `${schrittKopf(t('Vorschau'), t('So sieht deine Lernseite aus. Einzelne Elemente kannst du ändern oder neu schreiben lassen.'),
    `<span class="knopf-hilfe"><button class="btn" id="ergBtn" type="button" title="${t('Fehlende Themen oder Inhalte nachgenerieren lassen')}">${t('Ergänzen …')}</button><span data-hilfe="knopf.ergaenzen" data-name="${t('Ergänzen')}"></span></span><a class="btn primary" href="/api/projekte/${p.slug}/seite" target="_blank" rel="noopener" title="${t('Zum Üben im ganzen Fenster öffnen')}">${t('Zum Üben öffnen ↗')}</a>`)}
  <div class="vs">
    <iframe id="ifr" sandbox="allow-scripts allow-downloads allow-modals allow-popups" title="${t('Vorschau der Lernseite')}"></iframe>
    <div class="seitenleiste block">
      <div class="tabs"><button aria-pressed="true" data-t="baum">${t('Elemente')}</button><button aria-pressed="false" data-t="json">${t('JSON')}</button><span data-hilfe="knopf.element_neu" data-name="${t('Neu generieren (Element neu schreiben)')}"></span></div>
      <div class="baum" id="baum"></div>
      <div id="jsonBox" hidden style="display:flex;flex-direction:column;gap:8px;flex:1;min-height:0">
        <textarea class="json-ed" id="json" spellcheck="false" aria-label="${t('inhalt.json')}"></textarea>
        <ul class="fehlerliste" id="jsonFehler"></ul>
        <div class="reihe"><button class="btn primary" id="jsonSpeichern">${t('Speichern, prüfen &amp; bauen')}</button><span class="muted klein">${t('Geänderte Elemente bekommen ein 🔒.')}</span></div>
      </div>
      <div id="vg" hidden></div>
    </div></div>`;
  let ifr = vorschauLaden($('#ifr'), p.slug);
  $('#ergBtn').onclick = () => {
    const d = $('#dlg'), f = $('#dlgForm');
    f.innerHTML = `<h2>${t('Ergänzen')}</h2><p class="muted">${t('Was fehlt auf der Seite? Die KI liefert nur Neues aus deinen Unterlagen – Bestehendes bleibt unverändert.')}</p>
      <label class="feld">${t('Was fehlt?')}<textarea name="hinweis" rows="3" required placeholder="${t('z. B. „Das Thema Normalformen fehlt“ oder „mehr Übungsaufgaben zu JOINs“')}"></textarea></label>
      <div class="reihe ende"><button class="btn" value="nein" formnovalidate>${t('Abbrechen')}</button><button class="btn primary" value="ja">${t('Ergänzen')}</button></div>`;
    d.returnValue = '';
    d.onclose = async () => {
      if (d.returnValue !== 'ja') return;
      const hinweis = String(new FormData(f).get('hinweis') || '').trim();
      if (!hinweis) return;
      $('#ergBtn').disabled = true;
      try {
        const e = await jobStarten(p.slug, { art: 'ergaenzen', hinweis }, $('#vg'), { zusammenfassung: () => t('Ergänzungen fertig'), rueckfrage: true });
        toast(e.typ === 'fertig' ? t('Ergänzt') : endeText(e), e.typ === 'fehler');
        if (e.typ === 'fertig') route();
      } catch (err) { fehlerMelden(err); }
      $('#ergBtn').disabled = false;
    };
    d.showModal();
  };
  diagrammeZeichnen(p.slug, (text) => toast(text)).then(n => {
    if (n) { toast(t('{anzahl} Diagramm(e) gezeichnet', { anzahl: n })); ifr = vorschauLaden(ifr, p.slug); }
  });
  const zeige = (id) => { try { ifr.contentWindow.postMessage({ genutZeige: id }, '*'); } catch (e) { /* ignorieren */ } };
  if (extra) ifr.addEventListener('load', () => zeige(extra), { once: true });
  const knoten = (el, typ) => `
    <div class="knoten" data-id="${esc(el.id)}">
      <div class="zeile"><span class="typ">${ART_NAME[typ] || esc(typ)}</span><span class="txt">${esc(kurztext(el))}</span>
        ${el.quelle === 'ki' ? `<span class="chip">${t('KI')}</span>` : ''}${el.gesperrt ? `<span title="${t('Geprüft oder von dir geändert')}">🔒</span>` : ''}<span class="st">${NACHWEIS_ICON[nachweis(el)] || ST_ICON[el.pruefung && el.pruefung.status] || ''}</span></div>
      <div class="aktionen">
        ${el.pruefung && el.pruefung.meldungen.length ? `<div class="meld">${el.pruefung.meldungen.map(esc).join('<br>')}</div>` : ''}
        <input type="text" placeholder="${t('Hinweis, z. B. „einfacher erklären“')}" aria-label="${t('Hinweis für die KI')}">
        <button class="btn klein" data-neu>${t('Neu generieren')}</button><button class="btn klein gefahr" data-loesch>${t('Löschen')}</button>
      </div>
    </div>`;
  const themen = doc.themen.map(th => `
    <div class="knoten thema-kn" data-id="${esc(th.id)}"><div class="zeile"><span class="typ">${t('thema')}</span><span class="txt">${esc(th.titel)}</span></div>
      <div class="aktionen"><button class="btn klein gefahr" data-loesch>${t('Thema samt Aufgaben, Karten &amp; Quiz löschen')}</button></div></div>
    ${th.bloecke.map(b => knoten(b, b.typ)).join('')}`).join('');
  $('#baum').innerHTML = `<h4>${t('Themen')}</h4>${themen || '<p class="leer">–</p>'}
    <h4>${t('Aufgaben')}</h4>${doc.aufgaben.map(a => knoten(a, a.art === 'probe' ? 'probe' : 'aufgabe')).join('') || '<p class="leer">–</p>'}
    <h4>${t('Karten')}</h4>${doc.karten.map(k => knoten(k, 'karte')).join('') || '<p class="leer">–</p>'}
    <h4>${t('Quiz')}</h4>${(doc.quiz || []).map(q => knoten(q, q.art === 'mc' ? 'quiz' : 'w/f')).join('') || '<p class="leer">–</p>'}`;
  $$('#baum .knoten').forEach(k => {
    $('.zeile', k).onclick = () => { $$('#baum .knoten.offen').forEach(o => { if (o !== k) o.classList.remove('offen'); }); k.classList.toggle('offen'); zeige(k.dataset.id); };
    const del = $('[data-loesch]', k);
    if (del) del.onclick = async () => {
      if (!await frage(t('Element löschen?'), `<p>${esc(kurztext({ titel: $('.txt', k).textContent }))}</p>`, t('Löschen'), true)) return;
      try { await api('DELETE', `/projekte/${p.slug}/elemente/${encodeURIComponent(k.dataset.id)}`); toast(t('Gelöscht')); route(); } catch (e) { toast(e.message, true); }
    };
    const neu = $('[data-neu]', k);
    if (neu) neu.onclick = async () => {
      neu.disabled = true;
      try {
        const e = await jobStarten(p.slug, { art: 'block_neu', id: k.dataset.id, hinweis: $('input', k).value }, $('#vg'), { zusammenfassung: () => t('Element neu erzeugt'), rueckfrage: true });
        toast(e.typ === 'fertig' ? t('Neu generiert') : endeText(e), e.typ === 'fehler'); if (e.typ === 'fertig') route(); else neu.disabled = false;
      } catch (err) { fehlerMelden(err); neu.disabled = false; }
    };
  });
  // JSON-Editor
  $('#json').value = JSON.stringify(doc, null, 2);
  $$('.tabs button').forEach(b => b.onclick = () => {
    $$('.tabs button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    $('#baum').hidden = b.dataset.t !== 'baum'; $('#jsonBox').hidden = b.dataset.t !== 'json';
  });
  $('#jsonSpeichern').onclick = async () => {
    $('#jsonFehler').innerHTML = '';
    try {
      const r = await api('PUT', `/projekte/${p.slug}/inhalt`, $('#json').value, true);
      toast(t('Gespeichert · {anzahl} Element(e) geändert', { anzahl: r.geaendert.length })); route();
    } catch (e) {
      const liste = (e.detail && e.detail.fehler) || [e.message];
      $('#jsonFehler').innerHTML = liste.map(f => `<li>${esc(f)}</li>`).join('');
    }
  };
}

/* ---------------- Tab: Export ---------------- */
async function tabFormelsammlung(p, ziel) {
  if (!p.hat_seite) { ziel.replaceChildren(leereAnsicht('vorschau', { text: t('Zum Generieren'), klick: zuSchritt(p.slug, 'generieren') })); return; }
  const d = await api('GET', `/projekte/${p.slug}/formeln`);
  const alle = d.themen.flatMap(th => th.formeln);
  if (!alle.length) { ziel.replaceChildren(leereAnsicht('formelsammlung')); return; }
  // Zustand: je Formel Werte (bleiben auch bei abgewählten Einträgen erhalten) und Wahl
  const werte = new Map(), gewaehlt = new Set();
  const hatVar = (f) => (f.variablen || []).length > 0;
  const hatErkl = (f) => f.hat_erklaerung ?? !!f.erklaerung_md;
  // Standard laut Datenmodell: Variablen an, Erklärung aus
  alle.forEach(f => werte.set(f.id, { variablen: true, erklaerung: false }));
  (d.auswahl || []).forEach(a => {
    if (!werte.has(a.block_id)) return;
    werte.set(a.block_id, { variablen: !!a.variablen, erklaerung: !!a.erklaerung });
    gewaehlt.add(a.block_id);
  });
  ziel.innerHTML = `
    <div class="fs-kopf"><div class="fs-zaehler" id="fsZaehler" aria-live="polite"></div>
      <div class="fs-leiste"><button class="btn" type="button" id="fsAlle">${t('Alle')}</button><button class="btn" type="button" id="fsKeine">${t('Keine')}</button><button class="btn" type="button" id="fsSpick">${t('Nur Spickzettel')}</button><button class="btn" type="button" id="fsAlleVar"></button><button class="btn" type="button" id="fsAlleErkl"></button><button class="btn primary" type="button" id="fsPdf">${t('PDF erstellen')}</button><span data-hilfe="knopf.formelsammlung" data-name="${t('PDF erstellen')}"></span></div></div>
    <div class="fortschritt fs-fortschritt" id="fsBar" hidden><span></span></div>
    <div id="fsErgebnis"></div>
    ${d.themen.filter(th => th.formeln.length).map(th => `<h3 class="fs-thema">${esc(th.titel)}</h3><ul class="fs-liste">${th.formeln.map(f => `
      <li class="fs-zeile" data-id="${esc(f.id)}"><label class="fs-wahl"><input type="checkbox"> <span>${esc(f.titel)}</span></label>
        ${f.pruefung === 'fehler' ? `<span class="fs-pruefung">${t('⚠ nicht bestätigt')}</span>` : f.pruefung === 'nicht_pruefbar' ? `<span class="fs-pruefung">${t('⚠ ungeprüft')}</span>` : ''}
        <div class="fs-vorschau">\\[${esc(f.tex)}\\]</div>
        <div class="fs-schalter"><label><input type="checkbox" data-w="variablen"${hatVar(f) ? '' : ' disabled'}> ${t('Variablen')}</label><label><input type="checkbox" data-w="erklaerung"${hatErkl(f) ? '' : ' disabled'}> ${t('Erklärung')}</label></div></li>`).join('')}</ul>`).join('')}`;
  const zeilen = [...ziel.querySelectorAll('.fs-zeile')];
  const zeige = () => {
    zeilen.forEach(z => {
      const an = gewaehlt.has(z.dataset.id), w = werte.get(z.dataset.id);
      z.classList.toggle('gewaehlt', an); z.querySelector('.fs-wahl input').checked = an;
      z.querySelectorAll('[data-w]').forEach(i => { i.checked = !i.disabled && w[i.dataset.w]; });
    });
    const wahlbar = (art) => alle.filter(f => (art === 'variablen' ? hatVar(f) : hatErkl(f)));
    const knopf = (id, art, an, aus) => {
      const l = wahlbar(art), b = $(id);
      b.disabled = !l.length;
      b.textContent = l.length && l.every(f => werte.get(f.id)[art]) ? aus : an;
    };
    knopf('#fsAlleVar', 'variablen', t('Alle Variablen an'), t('Alle Variablen aus'));
    knopf('#fsAlleErkl', 'erklaerung', t('Alle Erklärungen an'), t('Alle Erklärungen aus'));
    $('#fsZaehler').textContent = t('{size} von {anzahl} Formeln gewählt', { size: gewaehlt.size, anzahl: alle.length });
  };
  // Speichern: entprellt nach jeder Änderung, sofort beim Verlassen des Schritts/der Seite und beim Erstellen
  const eintraegeJetzt = () => alle.filter(f => gewaehlt.has(f.id)).map(f => {
    const w = werte.get(f.id);
    return { block_id: f.id, variablen: w.variablen && hatVar(f), erklaerung: w.erklaerung && hatErkl(f) };
  });
  let schmutzig = false, timer = null, kette = Promise.resolve();
  const speichern = () => {
    clearTimeout(timer); timer = null;
    if (!schmutzig) return kette;
    schmutzig = false;
    const eintraege = eintraegeJetzt();
    kette = kette.then(() => api('PUT', `/projekte/${p.slug}/formelauswahl`, { eintraege }))
      .catch(err => { schmutzig = true; toast(t('Auswahl nicht gespeichert: {grund}', { grund: err.message }), true); });
    return kette;
  };
  const geaendert = () => { schmutzig = true; clearTimeout(timer); timer = setTimeout(speichern, 600); zeige(); };
  const verlassen = () => { if (schmutzig) fetch(`/api/projekte/${p.slug}/formelauswahl`, { method: 'PUT', headers: { 'X-Genut': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ eintraege: eintraegeJetzt() }), keepalive: true }).catch(() => {}); };
  const wechsel = () => {
    window.removeEventListener('hashchange', wechsel); window.removeEventListener('pagehide', verlassen);
    speichern();
  };
  window.addEventListener('hashchange', wechsel); window.addEventListener('pagehide', verlassen);
  zeilen.forEach(z => {
    z.querySelector('.fs-wahl input').onchange = (ev) => { ev.target.checked ? gewaehlt.add(z.dataset.id) : gewaehlt.delete(z.dataset.id); geaendert(); };
    z.querySelectorAll('[data-w]').forEach(i => i.onchange = () => { werte.get(z.dataset.id)[i.dataset.w] = i.checked; geaendert(); });
  });
  $('#fsAlle').onclick = () => { alle.forEach(f => gewaehlt.add(f.id)); geaendert(); };
  $('#fsKeine').onclick = () => { gewaehlt.clear(); geaendert(); };
  $('#fsSpick').onclick = () => { gewaehlt.clear(); alle.filter(f => f.spick).forEach(f => gewaehlt.add(f.id)); geaendert(); };
  const alleSchalten = (art, l) => { const an = !l.every(f => werte.get(f.id)[art]); l.forEach(f => { werte.get(f.id)[art] = an; }); geaendert(); };
  $('#fsAlleVar').onclick = () => alleSchalten('variablen', alle.filter(hatVar));
  $('#fsAlleErkl').onclick = () => alleSchalten('erklaerung', alle.filter(hatErkl));
  const ergebnis = (r, slug) => {
    const warn = (r.warnungen || []).length ? `<ul class="fs-warnung">${r.warnungen.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : '';
    $('#fsErgebnis').innerHTML = `<div class="fs-ergebnis"><div>${r.zeit ? t('Erstellt am {zeit}: {formeln} Formeln, {seiten} Seiten', { zeit: esc(r.zeit), formeln: esc(r.formeln), seiten: esc(r.seiten) })
      : t('Erstellt: {formeln} Formeln, {seiten} Seiten', { formeln: esc(r.formeln), seiten: esc(r.seiten) })}</div>
      <a class="btn primary" href="/api/projekte/${esc(slug)}/formelsammlung.pdf" download>${t('Herunterladen')}</a>${warn}</div>`;
  };
  if (d.pdf && d.pdf.vorhanden) ergebnis(d.pdf, p.slug);
  $('#fsPdf').onclick = async () => {
    const btn = $('#fsPdf'), bar = $('#fsBar');
    const eintraege = eintraegeJetzt(); schmutzig = false; clearTimeout(timer);
    btn.disabled = true; btn.textContent = t('Erstelle …');
    bar.hidden = false; bar.firstElementChild.style.width = '10%';
    requestAnimationFrame(() => { bar.firstElementChild.style.width = '80%'; });
    try {
      const r = await api('POST', `/projekte/${p.slug}/formelsammlung`, { eintraege });
      bar.firstElementChild.style.width = '100%';
      ergebnis(r, p.slug);
      toast(t('PDF erstellt'));
    } catch (err) { schmutzig = true; toast(err.message, true); }
    bar.hidden = true; bar.firstElementChild.style.width = '0';
    btn.disabled = false; btn.textContent = t('PDF erstellen');
  };
  zeige();
  typeset(ziel);
}

async function tabExport(p, ziel) {
  const info = (await kiLaden()).pages ? await api('GET', `/projekte/${p.slug}/pages`) : null;
  ziel.innerHTML = `${schrittKopf(t('Herunterladen'), t('Eine einzige HTML-Datei, funktioniert offline – per WhatsApp, Mail oder USB-Stick teilbar.'),
    p.hat_seite ? `<span class="knopf-hilfe"><a class="btn primary" id="dlLink" href="/api/projekte/${p.slug}/download">${t('Herunterladen')}</a><span data-hilfe="knopf.export" data-name="${t('Herunterladen')}"></span></span>` : '')}
    <div class="raster">
    ${p.hat_seite ? `<div class="export-datei block"><span class="dok-typ">${t('HTML')}</span><div><strong>${esc(p.dateiname)}</strong><div data-bereich="export-herunterladen"></div></div></div>` : '<div data-leer="export"></div>'}
    ${info ? `<div class="karte"><h2>${t('Auf GitHub Pages veröffentlichen')}</h2>
      ${info.ok ? `<p>${t('Ziel: <code>{repo}</code>', { repo: esc(info.repo) })} → <a href="${esc(info.url)}" target="_blank" rel="noopener">${esc(info.url)}</a></p>
        ${info.status.veroeffentlicht ? `<p><span class="chip ok">${t('online')}</span> ${t('zuletzt {datum}', { datum: zeit(info.status.zuletzt, {}) })}</p>` : ''}
        <button class="btn primary" id="pub" ${p.hat_seite ? '' : 'disabled'}>${t('Veröffentlichen …')}</button>`
      : `<p class="muted">${esc(info.fehler)}</p><p class="klein">${t('Einrichtung: öffentliches Repo <code>lernseiten</code> anlegen, lokal klonen, GitHub Pages auf Branch <code>main</code> / Ordner <code>/</code> aktivieren und <code>repo_pfad</code> sowie <code>basis_url</code> in <code>config.toml</code> eintragen. Danach Server neu starten.')}</p>`}
      <div id="pubErg"></div></div>` : ''}</div>`;
  if (p.hat_seite) bereichFuellen('export-herunterladen', $('[data-bereich="export-herunterladen"]', ziel), { p, link: $('#dlLink', ziel) });
  const leerExport = $('[data-leer="export"]', ziel);
  if (leerExport) leerExport.replaceWith(leereAnsicht('export', { text: t('Zum Generieren'), klick: zuSchritt(p.slug, 'generieren') }));
  const pub = $('#pub');
  if (pub) pub.onclick = async () => {
    const ok = await frage(t('Wirklich veröffentlichen?'), `<p>${t('Die Seite wird öffentlich unter<br>{adresse} erreichbar sein.', { adresse: `<a href="${esc(info.url)}">${esc(info.url)}</a>` })}</p>
      <p>${t('Geänderte Dateien im Repo <code>{repo}</code>:', { repo: esc(info.repo) })}</p><ul>${info.dateien.map(d => `<li><code>${esc(d)}</code></li>`).join('')}</ul>
      <p class="muted klein">${t('Es wird committet und gepusht (ohne --force).')}</p>`, t('Ja, veröffentlichen'));
    if (!ok) return;
    pub.disabled = true;
    try { const r = await api('POST', `/projekte/${p.slug}/pages`, { bestaetigt: true }); $('#pubErg').innerHTML = `<p><span class="chip ok">${t('veröffentlicht')}</span> <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></p>`; }
    catch (e) { toast(e.message, true); pub.disabled = false; }
  };
}

/* ---------------- Einstellungen (ui/einstellungen.js) ---------------- */
einstellungenStart({ api, esc, toast, frage, bereichFuellen, kiSchalterZeigen });
faecherStart({ api, esc, toast, frage });
// Erster Start (sobald die Module geladen sind): Starthinweis → „Deine Schule“ (014) → Tour
// Fragen der Module nur beim allerersten Start (Feature 016: „Lernst oder unterrichtest du?“), dann „Deine Schule“
hinweiseStart({ api, toast, nachStart: async (erstes) => { if (erstes) await bereichFuellen('erster-start', document.body); await schuleBeimStart(); if (erstes) await bereichFuellen('erste-ki', document.body); } });
MODULE_BEREIT.then(popupPruefen);

fortschrittStart({ api });
route();
