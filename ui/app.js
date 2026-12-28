// gen_Ut – Werkzeug-UI (Vanilla JS, kein Build).
import { vorgangZeigen, vorgangHelfer, alleStoppen, laufendeVorgaenge } from './vorgang.js?v=17';
import { HILFE, hilfeEinsetzen, hilfeErgaenzen, leer } from './hilfe.js?v=17';
import { einstellungenStart, seiteEinstellungen } from './einstellungen.js?v=17';
import { hinweiseStart, popupPruefen, hinweiseVorAuftrag, hinweisModul, mitHinweis } from './hinweise.js?v=17';
import { faecherStart, schuleBeimStart, fachAuswahlHtml, fachMerken } from './faecher.js?v=17';
import { fortschrittStart, fortschrittAbgleichen } from './fortschritt.js?v=17';
import { anzahl as markierungenZahl, ohneKennzeichenZeile, umschalten as markierungUmschalten, blockZeilen } from './markierung.js?v=17';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const app = $('#app');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ---------------- API ---------------- */
async function api(method, path, body, roh = false) {
  const opt = { method, headers: { 'X-Genut': '1' } };  // Schreibschutz (genut/schutz.py)
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) { opt.body = roh ? body : JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
  const r = await fetch('/api' + path, opt);
  let daten = null;
  try { daten = await r.json(); } catch (e) { /* kein JSON */ }
  if (!r.ok) {
    const d = daten && daten.detail;
    const err = new Error(typeof d === 'string' ? d : (d && d.fehler ? d.fehler.join('\n') : `HTTP ${r.status}`));
    err.detail = d;
    if (daten && typeof daten.hinweis === 'string') err.hinweis = daten.hinweis;   // 409: ein Hinweis ist noch zu lesen (010)
    throw err;
  }
  return daten;
}

function toast(text, fehler = false) {
  const t = $('#toast');
  t.textContent = text; t.className = fehler ? 'fehler' : ''; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, fehler ? 6000 : 2600);
}

/** Eigener Bestätigungsdialog (statt window.confirm). */
function frage(titel, html, ja = 'OK', gefahr = false, nein = 'Abbrechen') {
  return new Promise((resolve) => {
    const d = $('#dlg'), f = $('#dlgForm');
    f.innerHTML = `<h2>${esc(titel)}</h2><div>${html}</div>
      <div class="reihe ende"><button class="btn" value="nein">${esc(nein)}</button><button class="btn ${gefahr ? 'gefahr' : 'primary'}" value="ja">${esc(ja)}</button></div>`;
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
  let s = md.replace(/\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)/g, (m) => { tex.push(m); return `\u0001${tex.length - 1}\u0001`; });
  const zeilen = s.split('\n');
  const out = []; let liste = null, absatz = [];
  // Markierungen (Feature 012): <mark>…</mark> außerhalb von Inline-Code wird vor dem Escapen durch eigene Zeichen
  // ersetzt (\u0002 auf, \u0003 zu) und erst danach zu <mark class="markiert">. Alles andere bleibt escapter Text.
  const inline = (t) => esc(t.replace(/[\u0002\u0003]/g, '').split(/(`[^`]*`)/)
    .map((x, i) => (i % 2 ? x : x.replace(/<mark>/gi, '\u0002').replace(/<\/mark>/gi, '\u0003'))).join(''))
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/~~(.+?)~~/g, '<s>$1</s>').replace(/(^|\W)\*(.+?)\*/g, '$1<em>$2</em>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\u0002([^\u0002\u0003]*?)\u0003/g, (_, x) => (x.replace(/<[^>]*>/g, '').trim() ? `<mark class="markiert">${x}</mark>` : x))
    .replace(/[\u0002\u0003]/g, '')
    .replace(/\[\?unleserlich\?\]/g, '<mark class="unsicher">unleserlich</mark>').replace(/\[\?\]/g, '<mark class="unsicher">?</mark>');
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
    if (/^\s*\|/.test(z) && /^\s*\|?\s*:?-{2,}/.test(zeilen[i + 1] || '')) {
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
        : `<div class="skizze">Skizze: ${esc(beschr)}</div>`);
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
// Überschriften und Abschnitte (gleiche Regeln wie genut/einlesen.py: ueberschriften/abschnitte_filtern)
function ueberschriftenListe(md) {
  const zeilen = md.split('\n'), out = []; let code = false;
  zeilen.forEach((z, i) => {
    if (z.trim().startsWith('```')) { code = !code; return; }
    const m = !code && /^(#{1,6})\s+(.+?)\s*#*\s*$/.exec(z);
    if (m) out.push({ zeile: i, ebene: m[1].length, text: ohneKennzeichenZeile(m[2]) });   // ohne <mark> (012, R6)
  });
  out.forEach((u, k) => {
    const n = out.slice(k + 1).find(x => x.ebene <= u.ebene);
    u.ende = n ? n.zeile : zeilen.length;
    u.zeichen = zeilen.slice(u.zeile + 1, u.ende).join('').length;
  });
  return out;
}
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
  for (const fn of VOR_AUFTRAG) {
    if (await fn({ art: auftrag.art, slug, modell }) === false) return false;
  }
  return true;
}
async function jobStarten(slug, auftrag, ziel, optionen = {}) {
  if (!await auftragErlaubt(slug, auftrag)) throw new StillerAbbruch('Auftrag nicht gestartet');
  const { job_id } = await mitHinweis(() => api('POST', `/projekte/${slug}/jobs`, auftrag), () => new StillerAbbruch('Hinweis nicht bestätigt'));
  return vorgangZeigen(ziel, job_id, optionen);
}
/** Meldungstext zum Ende eines Vorgangs (Fehler: Titel statt Rohtext). */
const endeText = (e) => (e.typ === 'abgebrochen' ? 'Abgebrochen' : (e.titel || e.text || 'Der Vorgang ist fehlgeschlagen.'));

/* ---------------- Fächer ---------------- */
let FAECHER = [];
/** Bei jedem Seitenwechsel neu: Wahl, eigene Fächer und Projekte (Import) können sich geändert haben (014). */
async function faecherLaden() {
  try { FAECHER = await api('GET', '/faecher'); } catch (e) {
    if (!FAECHER.length) FAECHER = [{ key: 'mathe', name: 'Mathematik', kurz: 'AM', profil: 'mathe_nw', profil_name: 'Mathematik & Naturwissenschaften', aktiv: true }];
  }
  return FAECHER;
}
/** Fach eines Projekts, auch abgewählt oder selbst angelegt; unbekannte Schlüssel (Import) gelten als „Allgemein“. */
const fachVon = (k) => FAECHER.find(f => f.key === k) || FAECHER.find(f => f.key === 'sonstiges') || { name: 'Allgemein', profil: 'wissen' };
const fachName = (k) => fachVon(k).name;

/* ---------------- KI-Version (aus config.toml) ---------------- */
const MODELL_NAME = { claude_code: 'Claude', gemini: 'Gemini', ollama: 'Lokal (Ollama)' };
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
    return p ? p.name + (istCli(ki) ? ' (Abo)' : '') : `${ki} (nicht vorhanden)`;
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
    try { await fn(element, daten); } catch (e) { console.error(e); toast(`Modul: ${e?.message || e}`, true); }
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
    } catch (e) { toast(`Modul „${name}“ konnte nicht geladen werden: ${e.message}`, true); }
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
    app.innerHTML = `<div class="karte eng"><h2>Fehler</h2><p>${esc(e.message)}</p><a href="#/">Zur Übersicht</a></div>`;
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

/** Leere Ansicht aus den Texten in `HILFE` (`leer.<name>.titel` und `leer.<name>`); `aktion` = { text, klick } oder null. */
const leereAnsicht = (name, aktion = null) => leer({ titel: HILFE[`leer.${name}.titel`], text: HILFE[`leer.${name}`], aktion });
const zuSchritt = (slug, schritt) => () => { location.hash = `#/p/${slug}/${schritt}`; };

/* ---------------- KI-Schalter (Kopfzeile) ----------------
   Außerhalb eines Projekts: Standard für neue Projekte. In einem Projekt: zusätzlich die KI dieses Projekts. */
function aktuellesProjekt() {
  const t = location.hash.replace(/^#\/?/, '').split('/');
  return t[0] === 'p' && t[1] ? t[1] : null;
}

let apiOffen = false;   // „Weitere Anbieter“ angeklickt: Auswahlfeld zeigen
let letzteApi = null;   // zuletzt gewählte KI der weiteren Anbieter (API oder Abo-Programm)

/** Auswahlfeld der Profile (API und Abo-Programme); „+ Neue KI einrichten“ nur mit Modul, „⚠ Profil fehlt“ bei fehlendem Profil. */
function apiWahlBauen(status, wert) {
  const sel = document.createElement('select');
  sel.className = 'ki-api-wahl'; sel.setAttribute('aria-label', 'Weitere Anbieter');
  const alle = weitereProfile(status);
  const profile = alle.filter(p => !istAngeheftet(status, p.ki));   // Angeheftete haben einen eigenen Knopf
  const fehlt = istWeitere(wert) && !alle.some(p => p.ki === wert && p.bereit);
  if (fehlt) {
    const o = document.createElement('option');
    o.value = '__fehlt__'; o.textContent = '⚠ Profil fehlt'; o.disabled = true; o.selected = true;
    sel.appendChild(o);
    sel.title = 'Dieses Projekt nutzt ein Profil, das es hier nicht gibt. Wähle eine andere KI.';
  }
  for (const p of profile) {
    const o = document.createElement('option');
    const abo = istCli(p.ki);
    o.value = p.ki; o.textContent = p.name + (abo ? ' (Abo)' : '') + (p.bereit ? '' : (abo ? ' (Programm fehlt)' : ' (kein Schlüssel)')); o.disabled = !p.bereit;
    if (!fehlt && p.ki === wert) o.selected = true;
    sel.appendChild(o);
  }
  if (status.anbieter) {
    const o = document.createElement('option');
    o.value = '+neu'; o.textContent = '+ Neue KI einrichten';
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
  const feld = (art) => { const g = document.createElement('div'); g.className = `ki-gruppe ${art}`; s.appendChild(g); return g; };
  const fest = feld('ki-fest');   // angepinnte KIs zusammen, „Weitere Anbieter“ daneben für sich
  const knoepfe = {};
  for (const m of direkt) {
    const b = document.createElement('button');
    b.type = 'button'; b.setAttribute('role', 'radio'); b.dataset.ki = m;
    if (istWeitere(m)) {
      const prof = weitereProfile(status).find(p => p.ki === m);
      b.textContent = prof.name; b.title = istCli(m) ? `${prof.name} (Abo-Programm)` : prof.name;
      if (!prof.bereit) { b.classList.add('ki-fehlt'); b.title += ': nicht bereit'; }
      b.onclick = () => (prof.bereit ? kiWaehlen(m) : toast(`${prof.name} ist nicht bereit. Prüfe es unter Einstellungen → KI.`, true));
    } else {
      b.textContent = (MODELL_NAME[m] || m).replace(/ \(.*\)$/, '');
      b.onclick = () => kiWaehlen(m);
    }
    fest.appendChild(b);
    knoepfe[m] = b;
  }
  if (istWeitere(wert) && !direktWert) { apiOffen = true; letzteApi = wert; }
  let wahl = null;
  if (mitApi) {
    const b = document.createElement('button');
    b.type = 'button'; b.setAttribute('role', 'radio'); b.dataset.ki = 'api';
    b.title = 'Weitere Anbieter: eigene KI mit API-Schlüssel oder mit deinem Abo-Programm (Codex, Grok, Vibe)';
    const lang = document.createElement('span'); lang.className = 'ki-lang'; lang.textContent = 'Weitere Anbieter';
    const kurz = document.createElement('span'); kurz.className = 'ki-kurz'; kurz.textContent = 'Weitere';
    b.append(lang, kurz);
    b.onclick = () => apiKnopfKlick(status, wert);
    const weitere = feld('ki-weitere');
    weitere.appendChild(b);
    knoepfe.api = b;
    if ((istWeitere(wert) && !direktWert) || apiOffen) {
      wahl = apiWahlBauen(status, wert); weitere.appendChild(wahl);
      if (istWeitere(wert) && !direktWert && profilDa(wert)) {   // dieses Profil als eigenen Knopf anheften
        const pin = document.createElement('button');
        pin.type = 'button'; pin.className = 'ki-anheften'; pin.textContent = '📌 Anheften';
        pin.title = 'Diese KI als eigenen Knopf im Schalter zeigen';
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
  s.title = aktuellesProjekt() ? 'KI für dieses Projekt (und Standard für neue Projekte)' : 'KI für neue Projekte';
  for (const fn of KI_SCHALTER) {
    try { fn(knoepfe, status); } catch (e) { console.error(e); }
  }
}

async function kiWaehlen(ki) {
  const slug = aktuellesProjekt();
  try {
    if (ki === 'gemini' && kiSchalterZeigen.status && !kiSchalterZeigen.status.gemini_schluessel) {
      toast('Kein Gemini-Schlüssel: GEMINI_API_KEY in die Datei .env im genUt-Ordner schreiben', true);
    }
    await api('PUT', '/ki', { standard: ki });
    if (slug) await api('PATCH', `/projekte/${slug}`, { modell: ki });
    if (istWeitere(ki) && !istAngeheftet(KI, ki)) letzteApi = ki; else apiOffen = false;
    toast(`KI: ${kiName(ki)}${slug ? ' (dieses Projekt + neue Projekte)' : ' (neue Projekte)'}`);
    if (slug) await route();
    await kiSchalterZeigen();
  } catch (e) { toast(e.message, true); }
}
window.addEventListener('hashchange', kiSchalterZeigen);
kiSchalterZeigen();
// Das erste Zeichnen kann vor dem Laden der Module liegen
MODULE_BEREIT.then(() => { if (KI_SCHALTER.length) kiSchalterZeigen(); });

/* ---------------- Projekte ---------------- */
const STATUS_CHIP = { hochgeladen: '', transkribiert: 'warn', kontrolliert: 'akz', verarbeitet: 'ok' };

const NEUE_GRUPPE = '__neu__';

function gruppenOptionen(gruppen, aktuell) {
  return `<option value="">Ohne Gruppe</option>${gruppen.map(g => `<option value="${esc(g.id)}" ${g.id === aktuell ? 'selected' : ''}>${esc(g.name)}</option>`).join('')}<option value="${NEUE_GRUPPE}">Neue Gruppe …</option>`;
}

/** Fragt den Namen einer neuen Gruppe ab und legt sie an; null bei Abbruch oder Fehler. */
async function gruppeAnlegenDialog() {
  const ok = await frage('Neue Gruppe', '<label class="feld">Name<input type="text" id="gruppeName" maxlength="60" required autofocus placeholder="z. B. Schularbeit Jänner"></label>', 'Anlegen');
  const name = ($('#gruppeName') ? $('#gruppeName').value : '').trim();
  if (!ok || !name) return null;
  try { return await api('POST', '/gruppen', { name }); } catch (e) { toast(e.message, true); return null; }
}

const ANSICHT_KEY = 'genut.ansicht';
const ANSICHT_MODI = [['gruppen', 'Eigene Gruppen'], ['fach', 'Nach Fach'], ['keine', 'Keine']];
const ANSICHT_SORT = [['gebaut', 'Zuletzt gebaut'], ['name', 'Name A–Z'], ['fach', 'Fach']];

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

const SO_GEHTS_KEY = 'genut.so-gehts';   // „zu“, sobald jemand den Kasten zuklappt
const soGehtsOffen = () => { try { return localStorage.getItem(SO_GEHTS_KEY) !== 'zu'; } catch (e) { return true; } };

/** „2 Fotos“, „1 Datei“ oder „1 Foto, 1 Datei“: hochgeladene Dokumente sind keine Fotos. */
function fotosText(fotos) {
  const dateien = fotos.filter(f => f.art === 'dokument').length, bilder = fotos.length - dateien;
  const teile = [];
  if (bilder || !dateien) teile.push(bilder === 1 ? '1 Foto' : `${bilder} Fotos`);
  if (dateien) teile.push(dateien === 1 ? '1 Datei' : `${dateien} Dateien`);
  return teile.join(', ');
}

/** Stand eines Projekts: wie viele der vier Schritte erledigt sind und was als Nächstes kommt. */
function projektStand(p) {
  const zahl = (...status) => p.fotos.filter(f => status.includes(f.status)).length;
  const neu = zahl('hochgeladen'), offen = zahl('transkribiert'), bereit = zahl('kontrolliert');
  if (!p.fotos.length && !p.zahlen) return { fertig: 0, text: 'Als Nächstes: Fotos hochladen' };
  if (neu) return { fertig: 1, text: `Als Nächstes: ${neu === 1 ? '1 Foto' : `${neu} Fotos`} ablesen lassen` };
  if (offen) return { fertig: 2, text: `Als Nächstes: ${offen === 1 ? '1 Text' : `${offen} Texte`} kontrollieren` };
  if (bereit) return { fertig: 3, text: 'Als Nächstes: Lernseite generieren' };
  return p.zahlen ? { fertig: 4, text: 'Bereit zum Üben' } : { fertig: 3, text: 'Als Nächstes: Lernseite generieren' };
}

const datumKurz = (iso) => new Date(iso).toLocaleDateString('de-AT');

/** Hinweis über der Liste: Projekte, deren Dateien sich nicht lesen lassen. genUt ändert daran nichts. */
const beschaedigtHtml = (liste) => !liste.length ? '' : `<div class="hinweis-box block" data-beschaedigt style="overflow-wrap:anywhere">
  <strong>${liste.length === 1 ? 'Ein Projekt lässt sich nicht öffnen.' : `${liste.length} Projekte lassen sich nicht öffnen.`}</strong> Eine Datei darin ist beschädigt, gelöscht wurde nichts.
  <ul>${liste.map(b => `<li>${esc(b.slug)}: ${esc(b.datei)} in ${esc(b.ordner)}</li>`).join('')}</ul></div>`;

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
        <span class="projekt-inhalt">${p.zahlen ? `${zahlWort(p.zahlen.themen, 'Thema', 'Themen')} · ${zahlWort(p.zahlen.aufgaben, 'Aufgabe', 'Aufgaben')} · ${zahlWort(p.zahlen.quiz || 0, 'Quizfrage', 'Quizfragen')}` : fotosText(p.fotos)}</span>
        <div class="reihe projekt-chips">${p.pages.veroeffentlicht ? '<span class="chip ok">online</span>' : ''}${p.laeuft ? '<span class="chip akz">läuft …</span>' : ''}<span data-bereich="projekt-chips" data-slug="${esc(p.slug)}"></span></div>
        <span class="projekt-stand" data-fertig="${stand.fertig}"><span class="striche" aria-hidden="true"><i></i><i></i><i></i><i></i></span><strong>${stand.text}</strong></span>
        <span class="projekt-fuss"><label class="gruppen-wahl">Gruppe<select data-slug="${esc(p.slug)}" data-alt="${esc(p.gruppe || '')}">${gruppenOptionen(gruppen, p.gruppe || '')}</select></label>
          <span class="projekt-datum"${p.letzter_build ? ` title="Zuletzt gebaut ${new Date(p.letzter_build).toLocaleString('de-AT')}"` : ''}>${p.letzter_build ? 'Gebaut ' + datumKurz(p.letzter_build) : 'Noch nicht gebaut'}</span></span>
      </a>`;
  };
  const mitKopf = ansicht.modus === 'fach' || (ansicht.modus === 'gruppen' && gruppen.length > 0);
  const optionen = (liste, aktuell) => liste.map(([k, t]) => `<option value="${k}" ${k === aktuell ? 'selected' : ''}>${esc(t)}</option>`).join('');
  const abschnitt = (a) => {
    const projekte = `<div class="projekte">${a.projekte.map(karte).join('') || '<p class="gruppe-leer">Keine Projekte in dieser Gruppe.</p>'}</div>`;
    if (!mitKopf) return projekte;
    const zu = ansicht.zu.includes(a.id);
    return `<section class="gruppe block${zu ? ' zu' : ''}" data-id="${esc(a.id)}">
      <div class="gruppe-kopf"><h2>
        <button type="button" class="gruppe-titel" aria-expanded="${zu ? 'false' : 'true'}"><span class="gruppe-pfeil" aria-hidden="true">▾</span><span class="gruppe-name">${esc(a.titel)}</span><span class="gruppe-zaehler">${a.anzahl}</span></button></h2>
        ${a.art === 'gruppe' ? `<div class="gruppe-aktionen"><button type="button" class="btn klein leise" data-umbenennen="${esc(a.id)}" data-name="${esc(a.titel)}">Umbenennen</button><button type="button" class="btn klein leise gefahr" data-loeschen="${esc(a.id)}" data-name="${esc(a.titel)}">Löschen</button></div>` : ''}</div>
      ${projekte}</section>`;
  };
  const keineProjekte = abschnitte.every(a => !a.projekte.length) && !mitKopf;
  app.innerHTML = `<div class="uebersicht">
    <div class="kopfzeile"><h1>Projekte</h1><div class="reihe ende"><span data-bereich="projektliste-aktionen"></span><button class="btn primary" id="neuBtn" data-tour="neu">Neues Projekt</button></div></div>
    <details class="so-gehts block" data-tour="schritte" ${soGehtsOffen() ? 'open' : ''}><summary><h2>So geht’s</h2></summary>
      <ol><li>Lege ein Projekt an.</li><li>Lade Fotos deiner Mitschrift hoch und lass sie von der KI ablesen.</li><li>Kontrolliere den Text.</li><li>Die KI baut daraus deine Lernseite.</li></ol></details>
    <div class="kopfleiste block">
      <label class="feld">Gruppieren<select id="modusSel">${optionen(ANSICHT_MODI, ansicht.modus)}</select></label>
      <label class="feld">Sortieren<select id="sortSel">${optionen(ANSICHT_SORT, ansicht.sortierung)}</select></label>
      <button class="btn btn-gruppe-neu" id="gruppeNeuBtn" type="button">Neue Gruppe</button></div>
    ${beschaedigtHtml(daten.beschaedigt || [])}
    ${keineProjekte ? '<div data-leer="projekte"></div>' : abschnitte.map(abschnitt).join('')}
    </div>`;
  if (keineProjekte) $('[data-leer="projekte"]', app).replaceWith(leereAnsicht('projekte', { text: 'Neues Projekt', klick: neuesProjekt }));
  $('#neuBtn').onclick = neuesProjekt;
  $('.so-gehts', app).addEventListener('toggle', (ev) => { try { localStorage.setItem(SO_GEHTS_KEY, ev.target.open ? 'auf' : 'zu'); } catch (e) { /* ohne Speicher weiter */ } });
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
      const ok = await frage('Gruppe umbenennen', `<label class="feld">Name<input type="text" id="gruppeNeuerName" maxlength="60" required autofocus value="${esc(b.dataset.name)}"></label>`, 'Umbenennen');
      const name = ($('#gruppeNeuerName') ? $('#gruppeNeuerName').value : '').trim();
      if (!ok || !name || name === b.dataset.name) return;
      try { await api('PATCH', `/gruppen/${encodeURIComponent(b.dataset.umbenennen)}`, { name }); route(); } catch (e) { toast(e.message, true); }
    };
  });
  $$('[data-loeschen]').forEach(b => {
    b.onclick = async () => {
      if (!await frage('Gruppe löschen?', `<p>Die Gruppe „${esc(b.dataset.name)}“ wird gelöscht. Ihre Projekte bleiben erhalten und wandern nach „Ohne Gruppe“.</p>`, 'Löschen', true)) return;
      try {
        const r = await api('DELETE', `/gruppen/${encodeURIComponent(b.dataset.loeschen)}`);
        const a = ansichtLesen(); a.zu = a.zu.filter(x => x !== b.dataset.loeschen); ansichtSpeichern(a);
        toast(r.verschoben === 1 ? 'Gruppe gelöscht, 1 Projekt nach „Ohne Gruppe“ verschoben' : `Gruppe gelöscht, ${r.verschoben} Projekte nach „Ohne Gruppe“ verschoben`);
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

const zahlWort = (n, eins, viele) => `${n} ${n === 1 ? eins : viele}`;

/** Auswahl der Karteikarten: automatisch oder 1 bis 10 je Thema. */
const kartenOptionen = (gewaehlt) => `<option value="auto" ${gewaehlt === 'auto' ? 'selected' : ''}>automatisch</option>${gewaehlt === 0 ? '<option value="0" selected>keine Vorgabe</option>' : ''}`
  + Array.from({ length: 10 }, (_, i) => `<option value="${i + 1}" ${gewaehlt === i + 1 ? 'selected' : ''}>${i + 1} je Thema</option>`).join('');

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
  f.innerHTML = `<h2>Neues Projekt</h2>
    <fieldset class="block"><legend>Projekt</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Name<span data-hilfe="feld.name"></span></span><input type="text" name="name" required placeholder="z. B. Integralrechnung" autofocus></label>
      <label class="feld"><span class="feld-kopf">Fach<span data-hilfe="feld.fach"></span></span><select name="fach">${fachAuswahlHtml(FAECHER)}</select></label></div></fieldset>
    <fieldset class="block"><legend>KI</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Modell<span data-hilfe="feld.modell"></span></span><select name="modell">
        ${modellOptionen(standard)}</select></label>
      <label class="feld"><span class="feld-kopf">Max. Korrekturrunden<span data-hilfe="feld.korrekturrunden"></span></span><input type="number" name="runden" min="0" max="5" value="${wert('max_korrekturrunden', 3)}"></label></div></fieldset>
    <fieldset class="block"><legend>Übungen je Thema</legend><div class="raster raster-3">
      <label class="feld"><span class="feld-kopf">Probeaufgaben<span data-hilfe="feld.probeaufgaben"></span></span><input type="number" name="probe" min="0" max="5" value="${wert('probeaufgaben_pro_thema', 2)}"></label>
      <label class="feld"><span class="feld-kopf">Quizfragen<span data-hilfe="feld.quiz"></span></span><input type="number" name="quiz" min="0" max="10" value="${wert('quiz_pro_thema', 5)}"></label>
      <label class="feld"><span class="feld-kopf">Karteikarten<span data-hilfe="feld.karten"></span></span><select name="karten">${kartenOptionen(wert('karten', 'auto'))}</select></label></div></fieldset>
    <fieldset class="block"><legend>Lernseite</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Erklärstil<span data-hilfe="feld.erklaerstil"></span></span><select name="stil"><option value="knapp" ${wert('erklaerstil', 'knapp') === 'knapp' ? 'selected' : ''}>knapp</option><option value="ausfuehrlich" ${wert('erklaerstil', 'knapp') === 'ausfuehrlich' ? 'selected' : ''}>ausführlich</option></select></label>
      ${schemata.length ? `<label class="feld"><span class="feld-kopf">Farbschema der Lernseite<span data-hilfe="feld.farbschema"></span></span><select name="farbschema">
        <option value="standard" ${wert('farbschema', 'standard') === 'standard' ? 'selected' : ''}>${esc(`Wie Standard (${nameVon(lernseiten)})`)}</option>${schemata.map(x =>
          `<option value="${esc(x.kennung)}" ${wert('farbschema', 'standard') === x.kennung ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>` : ''}</div></fieldset>
    <div class="reihe ende"><button class="btn" value="nein" formnovalidate>Abbrechen</button><button class="btn primary" value="ja">Anlegen</button></div>`;
  d.returnValue = '';
  nameVerlangen(f);
  d.onclose = async () => {
    if (d.returnValue !== 'ja') return;
    const fd = new FormData(f);
    try {
      const p = await api('POST', '/projekte', {
        name: fd.get('name'), fach: fd.get('fach'), modell: fd.get('modell'),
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
    feld.setCustomValidity(!name ? 'Gib einen Namen ein.' : name.length > NAME_MAX && name !== alt ? `Höchstens ${NAME_MAX} Zeichen, das sind ${name.length}.` : '');
  };
  feld.addEventListener('input', pruefen); pruefen();
}

/* ---------------- Projekt ---------------- */
const SCHRITTE = [['fotos', 'Fotos'], ['transkripte', 'Transkripte'], ['generieren', 'Generieren'], ['vorschau', 'Vorschau'], ['formelsammlung', 'Formelsammlung'], ['export', 'Export']];

/** Kopf eines Schritts: links Titel und ein Satz, rechts die Knöpfe (der wichtigste ganz rechts). Texte sind fertiges HTML. */
const schrittKopf = (titel, satz, knoepfe = '') => `<div class="schritt-kopf"><div><h2>${titel}</h2>${satz ? `<p>${satz}</p>` : ''}</div>${knoepfe ? `<div class="reihe">${knoepfe}</div>` : ''}</div>`;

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
    <div class="kopfzeile projekt-kopf"><div><div class="eyebrow">${esc(fachName(p.fach))} · ${esc(kiName(p.modell))}</div><h1>${esc(p.name)}</h1></div>
      <div class="reihe"><button class="btn klein leise" id="einstBtn">Einstellungen</button><button class="btn klein leise gefahr" id="delBtn">Löschen</button></div></div>
    <nav class="stepper" aria-label="Schritte">${sichtbar.map(([k, l], i) => `<a href="#/p/${slug}/${k}" ${k === tab ? 'aria-current="step"' : ''} class="${i < jetzt ? 'davor' : ''}${schrittFertig(p, k) ? ' fertig' : ''}"><span class="n">${schrittFertig(p, k) && k !== tab ? '<span class="sr">erledigt</span>✓' : i + 1}</span>${l}</a>`).join('')}</nav>
    <section id="inhalt"></section>`;
  const leiste = $('.stepper', app), aktiv = $('[aria-current]', leiste);   // am Handy: aktueller Schritt in die Mitte
  if (aktiv) leiste.scrollLeft = aktiv.offsetLeft - (leiste.clientWidth - aktiv.offsetWidth) / 2;
  $('#delBtn').onclick = async () => {
    if (await frage('Projekt löschen?', `<p>„${esc(p.name)}“ wird in den Papierkorb (<code>projekte/.geloescht/</code>) verschoben.</p>`, 'Löschen', true)) {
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
  f.innerHTML = `<h2>Einstellungen</h2>
    <fieldset class="block"><legend>Projekt</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Name<span data-hilfe="feld.name"></span></span><input type="text" name="name" required value="${esc(p.name)}"></label>
      <label class="feld"><span class="feld-kopf">Gruppe<span data-hilfe="feld.gruppe"></span></span><select name="gruppe" id="gruppeSel">${gruppenOptionen(gruppen, p.gruppe || '')}</select></label>
      <label class="feld" id="gruppeNeuFeld" hidden>Name der neuen Gruppe<input type="text" name="gruppe_neu" maxlength="60"></label></div></fieldset>
    <fieldset class="block"><legend>KI</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Modell<span data-hilfe="feld.modell"></span></span><select name="modell">${modellOptionen(p.modell)}</select></label>
      <label class="feld"><span class="feld-kopf">Max. Korrekturrunden<span data-hilfe="feld.korrekturrunden"></span></span><input type="number" name="runden" min="0" max="5" value="${e.max_korrekturrunden}"></label></div></fieldset>
    <fieldset class="block"><legend>Übungen je Thema</legend><div class="raster raster-3">
      <label class="feld"><span class="feld-kopf">Probeaufgaben<span data-hilfe="feld.probeaufgaben"></span></span><input type="number" name="probe" min="0" max="5" value="${e.probeaufgaben_pro_thema}"></label>
      <label class="feld"><span class="feld-kopf">Quizfragen<span data-hilfe="feld.quiz"></span></span><input type="number" name="quiz" min="0" max="10" value="${e.quiz_pro_thema ?? 5}"></label>
      <label class="feld"><span class="feld-kopf">Karteikarten<span data-hilfe="feld.karten"></span></span><select name="karten">${kartenOptionen(e.karten)}</select></label></div></fieldset>
    <fieldset class="block"><legend>Lernseite</legend><div class="raster raster-2">
      <label class="feld"><span class="feld-kopf">Erklärstil<span data-hilfe="feld.erklaerstil"></span></span><select name="stil"><option value="knapp" ${e.erklaerstil === 'knapp' ? 'selected' : ''}>knapp</option><option value="ausfuehrlich" ${e.erklaerstil === 'ausfuehrlich' ? 'selected' : ''}>ausführlich</option></select></label>
      ${schemata.length ? `<label class="feld"><span class="feld-kopf">Farbschema der Lernseite<span data-hilfe="feld.farbschema"></span></span><select name="farbschema">
      <option value="standard" ${schemaAlt === 'standard' ? 'selected' : ''}>${esc(`Wie Standard (${nameVon(lernseiten)})`)}</option>${schemata.map(x =>
        `<option value="${esc(x.kennung)}" ${schemaAlt === x.kennung ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></label>` : ''}</div></fieldset>
    <div class="reihe ende"><button class="btn" value="nein" formnovalidate>Abbrechen</button><button class="btn primary" value="ja">Speichern</button></div>`;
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
      await api('PATCH', `/projekte/${p.slug}`, { name: String(fd.get('name')).trim(), modell: fd.get('modell'), gruppe, einstellungen: {
        probeaufgaben_pro_thema: +fd.get('probe'), karten: k === 'auto' ? 'auto' : +k, erklaerstil: fd.get('stil'), max_korrekturrunden: +fd.get('runden'),
        quiz_pro_thema: +fd.get('quiz'), farbschema: schemaNeu } });
      toast('Gespeichert');
      // Neues Farbschema und schon eine Lernseite: ohne KI neu bauen (dauert wenige Sekunden)
      if (schemaNeu !== schemaAlt && p.hat_seite) {
        try { await api('POST', `/projekte/${p.slug}/neu_bauen`); toast('Lernseite im neuen Farbschema gebaut'); }
        catch (err) { toast(`Lernseite nicht neu gebaut: ${err.message}`, true); }
      }
      route();
    } catch (err) { toast(err.message, true); }
  };
  d.showModal();
}

/* ---------------- Tab: Fotos ---------------- */
async function tabFotos(p, ziel) {
  const neu = p.fotos.filter(f => f.status === 'hochgeladen').length;
  const dran = neu || !p.fotos.length;   // zuerst ablesen lassen, sonst weiter: der wichtigere Knopf steht rechts
  const weiter = `<a class="btn${dran ? '' : ' primary'}" href="#/p/${p.slug}/transkripte">Weiter zu den Transkripten</a>`;
  const ablesen = `<span class="knopf-hilfe"><button class="btn${dran ? ' primary' : ''}" id="tkBtn" ${neu ? '' : 'disabled'}>Transkribieren (${neu})</button><span data-hilfe="knopf.transkribieren" data-name="Transkribieren"></span></span>`;
  ziel.innerHTML = `
    <div data-bereich="fotos-hinweis"></div>
    ${schrittKopf('Fotos', p.fotos.length ? `${p.fotos.length} hochgeladen${neu ? `, ${neu} noch nicht abgelesen` : ', alle abgelesen'}. Die Reihenfolge änderst du per Ziehen.` : 'Lade deine Mitschrift hoch. Danach liest die KI sie ab.',
      dran ? weiter + ablesen : ablesen + weiter)}
    <div class="abstand" id="vg" hidden></div>
    ${p.fotos.length ? '' : '<div data-leer="fotos"></div>'}
    <label class="drop${p.fotos.length ? ' schmal' : ''}" id="drop" tabindex="0">
      <input type="file" id="datei" multiple accept=".jpg,.jpeg,.png,.webp,.heic,.heif,image/*,.pdf,.docx,.pptx,.html,.htm,.md,.markdown,.txt" hidden>
      <span><strong>Fotos oder Dateien hierher ziehen</strong> oder klicken zum Auswählen</span><span class="klein">Fotos: JPG, PNG, WebP, HEIC · Dateien: PDF, Word (.docx), PowerPoint (.pptx), gespeicherte Webseiten (.html), Markdown, Text</span>
    </label>
    <div class="fotos" id="fotos">${p.fotos.map(f => `
      <div class="foto" draggable="true" data-datei="${esc(f.datei)}">
        ${f.art === 'dokument' ? `<div class="dok-kachel" title="${esc(f.original)}"><span class="dok-typ">${esc(f.datei.split('.').pop().toUpperCase())}</span><span class="dok-name">${esc(f.original)}</span></div>`
          : `<img src="/api/projekte/${p.slug}/fotos/${esc(f.datei)}" alt="${esc(f.original)}" loading="lazy" title="${esc(f.original)}">`}
        <div class="fu"><span class="chip ${STATUS_CHIP[f.status]}">${esc(f.status)}</span><span class="muted klein" title="${esc(f.original)}">${esc(f.datei)}</span>
          ${f.status !== 'verarbeitet' ? `<button class="btn klein leise gefahr" data-del="${esc(f.datei)}" aria-label="Löschen">✕</button>` : ''}</div>
      </div>`).join('')}</div>
    ${p.fotos.filter(f => f.hinweise && f.hinweise.length && f.status !== 'verarbeitet').map(f => `<div class="hinweis-box"><strong>${esc(f.original)}:</strong> ${f.hinweise.map(esc).join(' ')}</div>`).join('')}`;
  bereichFuellen('fotos-hinweis', $('[data-bereich="fotos-hinweis"]', ziel), p);
  const drop = $('#drop'), input = $('#datei');
  const leerFotos = $('[data-leer="fotos"]', ziel);
  if (leerFotos) leerFotos.replaceWith(leereAnsicht('fotos', { text: 'Fotos auswählen', klick: () => input.click() }));
  const hoch = async (files) => {
    if (!files.length) return;
    const fd = new FormData();
    for (const f of files) fd.append('dateien', f);
    drop.innerHTML = '<strong>Lade hoch …</strong>';
    try {
      const r = await api('POST', `/projekte/${p.slug}/fotos`, fd);
      const dok = r.neu.filter(f => f.art === 'dokument').length, foto = r.neu.length - dok;
      toast([dok ? `${dok} ${dok === 1 ? 'Datei' : 'Dateien'} eingelesen` : '', foto ? `${foto} ${foto === 1 ? 'Foto' : 'Fotos'} zum Ablesen` : ''].filter(Boolean).join(' · '));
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
    if (!await frage('Löschen?', `<p>${esc(b.dataset.del)} und das Transkript werden gelöscht.</p>`, 'Löschen', true)) return;
    try { await api('DELETE', `/projekte/${p.slug}/fotos/${b.dataset.del}`); route(); } catch (err) { toast(err.message, true); }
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
      try { await api('PATCH', `/projekte/${p.slug}/fotos`, { reihenfolge: $$('.foto').map(x => x.dataset.datei) }); toast('Reihenfolge gespeichert'); }
      catch (err) { toast(err.message, true); route(); }
    });
  });

  const starte = async (auftrag) => {
    const vorher = $('#vg').hidden;
    $('#tkBtn').disabled = true;
    let e;
    try { e = await jobStarten(p.slug, auftrag, $('#vg'), { zusammenfassung: () => 'Fotos gelesen' }); }
    catch (err) {   // abgelehnt (stiller Abbruch, 409 …): Knopf wieder frei, keine Fortschrittsanzeige
      $('#tkBtn').disabled = false; $('#vg').hidden = vorher;
      if (!(err instanceof StillerAbbruch)) throw err;
      return;
    }
    toast(e.typ === 'fertig' ? 'Transkription fertig' : endeText(e), e.typ === 'fehler');
    if (e.typ === 'fertig') setTimeout(() => { location.hash = `#/p/${p.slug}/transkripte`; }, 800);
    else $('#tkBtn').disabled = false;
  };
  $('#tkBtn').onclick = () => starte({ art: 'transkribieren' }).catch(e => toast(e.message, true));
  if (p.laeuft) { $('#tkBtn').disabled = true; vorgangZeigen($('#vg'), p.laeuft, { zusammenfassung: () => 'Fotos gelesen' }).then(() => route()); }
}

/* ---------------- Tab: Transkripte ---------------- */
async function tabTranskripte(p, ziel, auswahl) {
  const fotos = p.fotos.filter(f => f.status !== 'hochgeladen');
  if (!fotos.length) {
    ziel.replaceChildren(leereAnsicht('transkripte', { text: 'Zu den Fotos', klick: zuSchritt(p.slug, 'fotos') }));
    return;
  }
  const offen = fotos.filter(f => f.status !== 'verarbeitet');
  const akt = fotos.find(f => f.datei === auswahl) || offen[0] || fotos[0];
  const alleKontrolliert = offen.length > 0 && offen.every(f => f.status === 'kontrolliert');
  ziel.innerHTML = `
    ${schrittKopf('Transkripte', 'Vergleiche den Text mit deinem Foto und bessere Fehler aus.',
      `<a class="btn${alleKontrolliert ? ' primary' : ''}" href="#/p/${p.slug}/generieren" ${alleKontrolliert ? '' : 'aria-disabled="true"'}>Weiter zum Generieren</a>`)}
    <div class="tk-liste">${fotos.map(f => `<a class="tk-blatt" data-datei="${esc(f.datei)}" href="#/p/${p.slug}/transkripte/${esc(f.datei)}" ${f === akt ? 'aria-current="true"' : ''}>${esc(f.datei)} <span class="chip ${STATUS_CHIP[f.status]}">${f.status === 'kontrolliert' ? '✓' : f.status === 'verarbeitet' ? 'fertig' : 'offen'}</span>${f.markiert_wirksam === 'nur_markiert' ? ' <span class="chip akz chip-markiert">✎ nur Markiertes</span>' : ''}</a>`).join('')}</div>
    <div class="tk">
      <div class="tk-links block"><h3 class="block-kopf">${akt.art === 'dokument' ? 'Datei' : 'Dein Foto'}</h3>${akt.art === 'dokument'
        ? `<div class="dok-info"><strong>${esc(akt.original)}</strong><p class="muted klein">Ohne KI eingelesen. Bitte kurz prüfen und Themen abwählen, die nicht auf die Lernseite sollen.</p><div id="tkHinweise"></div></div>`
        : `<div class="viewer" id="viewer"><div class="flaeche" id="flaeche"><img id="bild" src="/api/projekte/${p.slug}/fotos/${esc(akt.datei)}" alt="Foto ${esc(akt.datei)}"></div><span class="viewer-hilfe">Mausrad: Zoom · Ziehen: Verschieben · Doppelklick: zurücksetzen</span></div>`}
        <details class="themen-wahl" id="themenWahl" ${akt.art === 'dokument' ? 'open' : ''}><summary>Themenauswahl <span class="muted klein" id="themenZahl"></span></summary>
          <div class="reihe klein"><button class="btn klein" id="alleThemen" type="button">Alle</button><button class="btn klein" id="keineThemen" type="button">Keine</button></div>
          <div id="themenListe" class="themen-liste"></div></details>
        <div id="dokBilder" class="dok-bilder"></div>
      </div>
      <div class="block"><div class="block-kopf"><h3>Gelesener Text</h3>${akt.art === 'foto' && akt.status !== 'verarbeitet' ? `<div class="reihe klein tk-werkzeug"><button class="btn klein" id="markieren" type="button">Markieren</button><span data-hilfe="knopf.markieren" data-name="Markieren"></span></div>` : ''}</div><textarea id="md" spellcheck="false" aria-label="Transkript"></textarea></div>
      <div class="block"><h3 class="block-kopf">So sieht er aus</h3><div id="markiertBox"></div><div class="vorschau" id="vs"></div></div>
    </div>
    <div class="reihe abstand tk-aktionen block">
      ${akt.status === 'verarbeitet' ? '<button class="btn" id="speichern">Speichern</button><span class="muted">Dieser Text ist schon in der Lernseite. Änderungen wirken erst, wenn du sie im Schritt „Generieren“ ganz neu erzeugst.</span>' : `
      <button class="btn" id="speichern">Speichern</button>
      <button class="btn" id="neuTk">${akt.art === 'dokument' ? 'Neu einlesen' : 'Neu transkribieren'}</button>
      <button class="btn primary" id="ok">${akt.status === 'kontrolliert' ? 'Kontrolliert ✓ (speichern)' : 'Kontrolliert ✓'}</button>`}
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
  if (info.bilder && info.bilder.length) $('#dokBilder').innerHTML = `<div class="eyebrow">${info.bilder.length} Bild(er) aus der Datei</div><div class="dok-bild-raster">` +
    info.bilder.map(b => `<img src="${bildUrl(b)}" alt="${esc(b)}" title="${esc(b)}" loading="lazy">`).join('') + '</div>';
  // Themenauswahl: abgewählte Abschnitte gehen nicht an die KI (der Text bleibt erhalten)
  const themenZeichnen = () => {
    const us = ueberschriftenListe(ta.value);
    $('#themenZahl').textContent = us.length ? `${us.length - [...aus].filter(a => us.some(u => u.text === a)).length} von ${us.length} gewählt` : '(keine Überschriften)';
    $('#themenWahl').hidden = !us.length;
    // Unterthemen eines abgewählten Themas fallen mit weg → ausgegraut anzeigen
    const durchEltern = us.map(u => us.some(v => aus.has(v.text) && v.zeile < u.zeile && u.zeile < v.ende && v.ebene < u.ebene));
    $('#themenListe').innerHTML = us.map((u, i) => `<label class="thema-zeile${durchEltern[i] ? ' gesperrt' : ''}" style="padding-left:${(u.ebene - Math.min(...us.map(x => x.ebene))) * 16 + 4}px"${durchEltern[i] ? ' title="Fällt mit dem übergeordneten Thema weg"' : ''}>
      <input type="checkbox" data-thema="${i}" ${aus.has(u.text) || durchEltern[i] ? '' : 'checked'} ${akt.status === 'verarbeitet' || durchEltern[i] ? 'disabled' : ''}>
      <span>${esc(u.text)}</span><span class="muted klein">${u.zeichen > 999 ? Math.round(u.zeichen / 100) / 10 + 'k' : u.zeichen} Z.</span></label>`).join('');
    $$('#themenListe input').forEach(cb => cb.onchange = () => {
      const u = us[+cb.dataset.thema];
      if (cb.checked) aus.delete(u.text); else aus.add(u.text);
      geaendert = true; $('#status').textContent = 'ungespeichert'; themenZeichnen(); vorschau();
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
      if (wirksam && !c) chip.insertAdjacentHTML('beforeend', ' <span class="chip akz chip-markiert">✎ nur Markiertes</span>');
      else if (!wirksam && c) c.remove();
    }
    if (!n) { if (box) box.remove(); return; }
    const fertig = akt.status === 'verarbeitet';
    if (!box) {
      box = document.createElement('div');
      box.className = 'hinweis-box markiert-hinweis'; box.id = 'markiertHinweis';
      box.innerHTML = `<p class="markiert-frage"></p>
        <label class="schalter"><input type="checkbox" id="nurMarkiert"> Nur Markiertes verwenden</label><span data-hilfe="feld.nur_markiert" data-name="Nur Markiertes verwenden"></span>
        <p class="markiert-nichts klein" id="markiertNichts" hidden>Alle Markierungen sind abgewählt – aus diesem Foto entsteht nichts.</p>`;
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
    $('.markiert-frage', box).innerHTML = fertig ? 'Dieses Foto ist schon verarbeitet.'
      : `Auf diesem Foto ist etwas markiert (<span id="markiertZahl">${n}</span>) – nur das Markierte verwenden?`;
    const cb = $('#nurMarkiert'); cb.checked = nurMarkiert; cb.disabled = fertig;
    $('#markiertNichts').hidden = !(nurMarkiert && markierungenZahl(abschnitteFiltern(ta.value, [...aus])) === 0);
  };
  let t = null;
  const vorschau = () => {
    const n = [...aus].filter(a => ueberschriftenListe(ta.value).some(u => u.text === a)).length;
    vs.innerHTML = (n ? `<p class="hinweis-box klein">${n} Abschnitt(e) abgewählt – sie gehen nicht an die KI.</p>` : '') + mdHtml(abschnitteFiltern(ta.value, [...aus]), bildUrl);
    typeset(vs); boxen(); markiertZeichnen();
  };
  ta.addEventListener('input', () => { geaendert = true; $('#status').textContent = 'ungespeichert'; markiertZeichnen(); clearTimeout(t); t = setTimeout(() => { vorschau(); themenZeichnen(); }, 300); });
  if ($('#markieren')) $('#markieren').onclick = () => {
    const r = markierungUmschalten(ta.value, ta.selectionStart, ta.selectionEnd);
    if (!r) { toast('Wähle zuerst den Text aus, der markiert werden soll.'); return; }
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
      geaendert = false; toast(kontrolliert ? 'Als kontrolliert markiert' : 'Gespeichert');
      if (kontrolliert) {
        const naechstes = offen.find(f => f.datei !== akt.datei && f.status !== 'kontrolliert');
        location.hash = naechstes ? `#/p/${p.slug}/transkripte/${naechstes.datei}` : `#/p/${p.slug}/transkripte/${akt.datei}`;
        if (!naechstes) route();
      } else $('#status').textContent = 'gespeichert';
    } catch (e) { toast(e.message, true); }
  };
  $('#speichern').onclick = () => speichern(akt.status === 'kontrolliert');
  if (akt.status === 'verarbeitet') { window.onbeforeunload = () => (geaendert ? true : undefined); return; }
  $('#ok').onclick = () => speichern(true);
  $('#neuTk').onclick = async () => {
    if (geaendert && !await frage(akt.art === 'dokument' ? 'Neu einlesen?' : 'Neu transkribieren?', '<p>Deine ungespeicherten Änderungen gehen verloren.</p>', 'Ja', true)) return;
    $('#neuTk').disabled = true;
    if (akt.art === 'dokument') {
      try { await api('POST', `/projekte/${p.slug}/dokumente/${akt.datei}/neu_einlesen`); toast('Neu eingelesen'); geaendert = false; route(); }
      catch (err) { toast(err.message, true); $('#neuTk').disabled = false; }
      return;
    }
    try {
      const e = await jobStarten(p.slug, { art: 'transkribieren', dateien: [akt.datei] }, $('#vg'), { zusammenfassung: () => 'Foto gelesen' });
      toast(e.typ === 'fertig' ? 'Neu transkribiert' : endeText(e), e.typ === 'fehler'); route();
    } catch (err) { fehlerMelden(err); $('#neuTk').disabled = false; }
  };
  window.onbeforeunload = () => (geaendert ? true : undefined);
}

/* ---------------- Tab: Generieren ---------------- */
/** Wie lange das dauert. Gemessen ist nur Claude, sonst steht da kein Wert. */
const genDauer = (modell) => (modell === 'claude_code' ? 'Das dauert mit Claude meist 2–6 Minuten.'
  : modell === 'ollama' ? 'Auf deinem Computer kann das lange dauern. Du siehst dabei, was gerade passiert.'
    : `Mit ${esc(kiName(modell))} dauert das meist einige Minuten, bei Überlastung auch länger.`);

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
          <span>${markierte.length === 1 ? '1 Foto hat Markierungen' : `${markierte.length} Fotos haben Markierungen`} – bei ${markierte.length === 1 ? 'ihm' : 'allen'} nur Markiertes verwenden</span></label>
        <span class="muted klein" id="nurMarkiertStand">${markiertAn > 0 && markiertAn < markierte.length ? `(bei ${markiertAn} von ${markierte.length} an)` : ''}</span>
        <span data-hilfe="feld.nur_markiert_alle" data-name="Nur Markiertes bei allen"></span>
      </div>` : '';
  ziel.innerHTML = `
    ${schrittKopf('Lernseite generieren', `${bereit.length ? `<strong>${bereit.length} kontrollierte${bereit.length === 1 ? 's Foto' : ' Fotos'}</strong> werden verarbeitet${p.zahlen ? ' und in die bestehende Seite eingefügt (Bestehendes bleibt unverändert)' : ''}.` : p.zahlen ? 'Alle kontrollierten Texte sind schon in der Lernseite. Fehlt etwas, nimm „Ergänzen“ in der Vorschau oder lade neue Fotos hoch.' : 'Keine kontrollierten Fotos bereit.'}
      ${offen.length ? offen.length === 1 ? 'Ein Foto ist noch nicht kontrolliert und wird übersprungen.' : `${offen.length} Fotos sind noch nicht kontrolliert und werden übersprungen.` : ''}`,
      `<span class="knopf-hilfe"><button class="btn" id="bauen" ${p.zahlen && !p.laeuft ? '' : 'disabled'} title="Alles neu prüfen und bauen, ohne KI">Nur neu prüfen &amp; bauen</button><span data-hilfe="knopf.pruefen_bauen" data-name="Nur neu prüfen und bauen"></span></span>
       ${neuMoeglich ? `<span class="knopf-hilfe"><button class="btn" id="genNeu" ${p.laeuft ? 'disabled' : ''}>Ganz neu erzeugen …</button><span data-hilfe="knopf.neu_erzeugen" data-name="Ganz neu erzeugen"></span></span>` : ''}
       <span class="knopf-hilfe"><button class="btn primary" id="gen" ${bereit.length && !nurNichts && !p.laeuft ? '' : 'disabled'}>Generieren</button><span data-hilfe="knopf.generieren" data-name="Generieren"></span></span>`)}
    <div class="abstand" id="vg" hidden></div>
    ${bereit.length || p.zahlen ? '' : '<div data-leer="generieren"></div>'}
      ${sammelKasten}
      ${nichts.map(f => `<div class="hinweis-box markiert-hinweis markiert-leer">Bei ${esc(f.original)} ist „Nur Markiertes“ an, aber alle Markierungen sind abgewählt – daraus entsteht nichts.</div>`).join('')}
      ${nurNichts ? '<div class="hinweis-box markiert-hinweis markiert-leer">Deshalb kannst du nicht generieren. Schalte „Nur Markiertes“ im Schritt Transkripte aus oder wähle die Abschnitte mit den Markierungen wieder an.</div>' : ''}
    <section class="gen-werte block" aria-label="So wird die Lernseite"><div class="gen-werte-kopf"><h3>So wird die Lernseite</h3><button class="btn klein leise" id="genAendern" type="button">Ändern</button></div>
      <div class="gen-werte-teile"><div><h4>Übungen je Thema</h4><dl><div><dt>Probeaufgaben</dt><dd>${e.probeaufgaben_pro_thema}</dd></div><div><dt>Quizfragen</dt><dd>${e.quiz_pro_thema ?? 5}</dd></div><div><dt>Karteikarten</dt><dd>${e.karten === 'auto' ? 'automatisch' : esc(e.karten)}</dd></div></dl></div>
        <div><h4>Text und Prüfung</h4><dl><div><dt>Erklärstil</dt><dd>${e.erklaerstil === 'ausfuehrlich' ? 'ausführlich' : 'knapp'}</dd></div><div><dt>Korrekturrunden</dt><dd>bis zu ${e.max_korrekturrunden}</dd></div></dl></div></div>
      <p class="muted klein">${genDauer(p.modell)}</p></section>`;
  $('#genAendern').onclick = () => projektEinstellungen(p);
  const leerGen = $('[data-leer="generieren"]', ziel);
  if (leerGen) leerGen.replaceWith(leereAnsicht('generieren', { text: 'Zu den Transkripten', klick: zuSchritt(p.slug, 'transkripte') }));
  const zusammenfassung = (erg) => {
    const s = (erg && erg.status) || {};
    return `<p>${erg && erg.neu !== undefined ? `<strong>${esc(erg.neu)}</strong> Elemente neu · ` : ''}
      <span class="chip ok">${esc(s.ok || 0)} geprüft ✓</span> <span class="chip">${esc(s.ungeprueft || 0)} ohne Prüfbedarf</span>
      <span class="chip warn">${esc(s.nicht_pruefbar || 0)} ungeprüft</span> <span class="chip err">${esc(s.fehler || 0)} mit ⚠</span>
      ${erg && erg.runden ? ` · ${esc(erg.runden)} Korrekturrunde(n)` : ''}</p>
      <a class="btn primary" href="#/p/${esc(p.slug)}/vorschau">Zur Vorschau</a>`;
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
    if (await frage('Lernseite ganz neu erzeugen?', `<p>Die KI baut die Seite aus allen kontrollierten Texten von vorn. Das kostet so viel wie beim ersten Mal.</p>
      <p>Eigene Änderungen an der Seite und dein Übungsfortschritt gehen dabei verloren. Klappt es nicht, bleibt die jetzige Seite.</p>`, 'Neu erzeugen', true)) los('generieren', true);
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
  if (status) status(`Zeichne ${offen.length} Diagramm(e) …`);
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
        svgs[art] = svg;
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

/* ---------------- Tab: Vorschau ---------------- */
const ST_ICON = { ok: '<span title="geprüft" style="color:var(--ok)">✓</span>', fehler: '<span title="Fehler" style="color:var(--err)">⚠</span>',
  nicht_pruefbar: '<span title="ungeprüft" style="color:var(--warn)">⚠</span>', ungeprueft: '' };

function kurztext(el) {
  const t = el.titel || el.begriff || el.md || el.tex || el.vorne_md || el.frage_md || el.alt || el.wort || el.befehl || el.name || el.ort ||
    el.gleichung || el.aufgabe_md || el.anweisung_md || el.text || el.mermaid || el.start || (el.kopf || []).join(' | ') || '';
  return String(t).replace(/\\[()[\]]/g, '').replace(/\s+/g, ' ').slice(0, 90);
}

async function tabVorschau(p, ziel, extra) {
  if (!p.hat_seite) { ziel.replaceChildren(leereAnsicht('vorschau', { text: 'Zum Generieren', klick: zuSchritt(p.slug, 'generieren') })); return; }
  const doc = await api('GET', `/projekte/${p.slug}/inhalt`);
  ziel.innerHTML = `${schrittKopf('Vorschau', 'So sieht deine Lernseite aus. Einzelne Elemente kannst du ändern oder neu schreiben lassen.',
    `<span class="knopf-hilfe"><button class="btn" id="ergBtn" type="button" title="Fehlende Themen oder Inhalte nachgenerieren lassen">Ergänzen …</button><span data-hilfe="knopf.ergaenzen" data-name="Ergänzen"></span></span><a class="btn primary" href="/api/projekte/${p.slug}/seite" target="_blank" rel="noopener" title="Zum Üben im ganzen Fenster öffnen">Zum Üben öffnen ↗</a>`)}
  <div class="vs">
    <iframe id="ifr" src="/api/projekte/${p.slug}/seite?vorschau=1&t=${Date.now()}" title="Vorschau der Lernseite"></iframe>
    <div class="seitenleiste block">
      <div class="tabs"><button aria-pressed="true" data-t="baum">Elemente</button><button aria-pressed="false" data-t="json">JSON</button><span data-hilfe="knopf.element_neu" data-name="Neu generieren (Element neu schreiben)"></span></div>
      <div class="baum" id="baum"></div>
      <div id="jsonBox" hidden style="display:flex;flex-direction:column;gap:8px;flex:1;min-height:0">
        <textarea class="json-ed" id="json" spellcheck="false" aria-label="inhalt.json"></textarea>
        <ul class="fehlerliste" id="jsonFehler"></ul>
        <div class="reihe"><button class="btn primary" id="jsonSpeichern">Speichern, prüfen &amp; bauen</button><span class="muted klein">Geänderte Elemente bekommen ein 🔒.</span></div>
      </div>
      <div id="vg" hidden></div>
    </div></div>`;
  const ifr = $('#ifr');
  $('#ergBtn').onclick = () => {
    const d = $('#dlg'), f = $('#dlgForm');
    f.innerHTML = `<h2>Ergänzen</h2><p class="muted">Was fehlt auf der Seite? Die KI liefert nur Neues aus deinen Unterlagen – Bestehendes bleibt unverändert.</p>
      <label class="feld">Was fehlt?<textarea name="hinweis" rows="3" required placeholder="z. B. „Das Thema Normalformen fehlt“ oder „mehr Übungsaufgaben zu JOINs“"></textarea></label>
      <div class="reihe ende"><button class="btn" value="nein" formnovalidate>Abbrechen</button><button class="btn primary" value="ja">Ergänzen</button></div>`;
    d.returnValue = '';
    d.onclose = async () => {
      if (d.returnValue !== 'ja') return;
      const hinweis = String(new FormData(f).get('hinweis') || '').trim();
      if (!hinweis) return;
      $('#ergBtn').disabled = true;
      try {
        const e = await jobStarten(p.slug, { art: 'ergaenzen', hinweis }, $('#vg'), { zusammenfassung: () => 'Ergänzungen fertig', rueckfrage: true });
        toast(e.typ === 'fertig' ? 'Ergänzt' : endeText(e), e.typ === 'fehler');
        if (e.typ === 'fertig') route();
      } catch (err) { fehlerMelden(err); }
      $('#ergBtn').disabled = false;
    };
    d.showModal();
  };
  diagrammeZeichnen(p.slug, (t) => toast(t)).then(n => {
    if (n) { toast(`${n} Diagramm(e) gezeichnet`); ifr.src = `/api/projekte/${p.slug}/seite?vorschau=1&t=${Date.now()}`; }
  });
  const zeige = (id) => { try { ifr.contentWindow.postMessage({ genutZeige: id }, '*'); } catch (e) { /* ignorieren */ } };
  if (extra) ifr.addEventListener('load', () => zeige(extra), { once: true });
  const knoten = (el, typ) => `
    <div class="knoten" data-id="${esc(el.id)}">
      <div class="zeile"><span class="typ">${esc(typ)}</span><span class="txt">${esc(kurztext(el))}</span>
        ${el.quelle === 'ki' ? '<span class="chip">KI</span>' : ''}${el.gesperrt ? '<span title="Geprüft oder von dir geändert">🔒</span>' : ''}<span class="st">${ST_ICON[el.pruefung && el.pruefung.status] || ''}</span></div>
      <div class="aktionen">
        ${el.pruefung && el.pruefung.meldungen.length ? `<div class="meld">${el.pruefung.meldungen.map(esc).join('<br>')}</div>` : ''}
        <input type="text" placeholder="Hinweis, z. B. „einfacher erklären“" aria-label="Hinweis für die KI">
        <button class="btn klein" data-neu>Neu generieren</button><button class="btn klein gefahr" data-loesch>Löschen</button>
      </div>
    </div>`;
  const themen = doc.themen.map(t => `
    <div class="knoten thema-kn" data-id="${esc(t.id)}"><div class="zeile"><span class="typ">thema</span><span class="txt">${esc(t.titel)}</span></div>
      <div class="aktionen"><button class="btn klein gefahr" data-loesch>Thema samt Aufgaben, Karten &amp; Quiz löschen</button></div></div>
    ${t.bloecke.map(b => knoten(b, b.typ)).join('')}`).join('');
  $('#baum').innerHTML = `<h4>Themen</h4>${themen || '<p class="leer">–</p>'}
    <h4>Aufgaben</h4>${doc.aufgaben.map(a => knoten(a, a.art === 'probe' ? 'probe' : 'aufgabe')).join('') || '<p class="leer">–</p>'}
    <h4>Karten</h4>${doc.karten.map(k => knoten(k, 'karte')).join('') || '<p class="leer">–</p>'}
    <h4>Quiz</h4>${(doc.quiz || []).map(q => knoten(q, q.art === 'mc' ? 'quiz' : 'w/f')).join('') || '<p class="leer">–</p>'}`;
  $$('#baum .knoten').forEach(k => {
    $('.zeile', k).onclick = () => { $$('#baum .knoten.offen').forEach(o => { if (o !== k) o.classList.remove('offen'); }); k.classList.toggle('offen'); zeige(k.dataset.id); };
    const del = $('[data-loesch]', k);
    if (del) del.onclick = async () => {
      if (!await frage('Element löschen?', `<p>${esc(kurztext({ titel: $('.txt', k).textContent }))}</p>`, 'Löschen', true)) return;
      try { await api('DELETE', `/projekte/${p.slug}/elemente/${k.dataset.id}`); toast('Gelöscht'); route(); } catch (e) { toast(e.message, true); }
    };
    const neu = $('[data-neu]', k);
    if (neu) neu.onclick = async () => {
      neu.disabled = true;
      try {
        const e = await jobStarten(p.slug, { art: 'block_neu', id: k.dataset.id, hinweis: $('input', k).value }, $('#vg'), { zusammenfassung: () => 'Element neu erzeugt', rueckfrage: true });
        toast(e.typ === 'fertig' ? 'Neu generiert' : endeText(e), e.typ === 'fehler'); if (e.typ === 'fertig') route(); else neu.disabled = false;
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
      toast(`Gespeichert · ${r.geaendert.length} Element(e) geändert`); route();
    } catch (e) {
      const liste = (e.detail && e.detail.fehler) || [e.message];
      $('#jsonFehler').innerHTML = liste.map(f => `<li>${esc(f)}</li>`).join('');
    }
  };
}

/* ---------------- Tab: Export ---------------- */
async function tabFormelsammlung(p, ziel) {
  if (!p.hat_seite) { ziel.replaceChildren(leereAnsicht('vorschau', { text: 'Zum Generieren', klick: zuSchritt(p.slug, 'generieren') })); return; }
  const d = await api('GET', `/projekte/${p.slug}/formeln`);
  const alle = d.themen.flatMap(t => t.formeln);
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
      <div class="fs-leiste"><button class="btn" type="button" id="fsAlle">Alle</button><button class="btn" type="button" id="fsKeine">Keine</button><button class="btn" type="button" id="fsSpick">Nur Spickzettel</button><button class="btn" type="button" id="fsAlleVar"></button><button class="btn" type="button" id="fsAlleErkl"></button><button class="btn primary" type="button" id="fsPdf">PDF erstellen</button><span data-hilfe="knopf.formelsammlung" data-name="PDF erstellen"></span></div></div>
    <div class="fortschritt fs-fortschritt" id="fsBar" hidden><span></span></div>
    <div id="fsErgebnis"></div>
    ${d.themen.filter(t => t.formeln.length).map(t => `<h3 class="fs-thema">${esc(t.titel)}</h3><ul class="fs-liste">${t.formeln.map(f => `
      <li class="fs-zeile" data-id="${esc(f.id)}"><label class="fs-wahl"><input type="checkbox"> <span>${esc(f.titel)}</span></label>
        ${f.pruefung === 'fehler' ? '<span class="fs-pruefung">⚠ nicht bestätigt</span>' : f.pruefung === 'nicht_pruefbar' ? '<span class="fs-pruefung">⚠ ungeprüft</span>' : ''}
        <div class="fs-vorschau">\\[${esc(f.tex)}\\]</div>
        <div class="fs-schalter"><label><input type="checkbox" data-w="variablen"${hatVar(f) ? '' : ' disabled'}> Variablen</label><label><input type="checkbox" data-w="erklaerung"${hatErkl(f) ? '' : ' disabled'}> Erklärung</label></div></li>`).join('')}</ul>`).join('')}`;
  const zeilen = [...ziel.querySelectorAll('.fs-zeile')];
  const zeige = () => {
    zeilen.forEach(z => {
      const an = gewaehlt.has(z.dataset.id), w = werte.get(z.dataset.id);
      z.classList.toggle('gewaehlt', an); z.querySelector('.fs-wahl input').checked = an;
      z.querySelectorAll('[data-w]').forEach(i => { i.checked = !i.disabled && w[i.dataset.w]; });
    });
    const wahlbar = (art) => alle.filter(f => (art === 'variablen' ? hatVar(f) : hatErkl(f)));
    const knopf = (id, art, wort) => {
      const l = wahlbar(art), b = $(id);
      b.disabled = !l.length;
      b.textContent = `Alle ${wort} ${l.length && l.every(f => werte.get(f.id)[art]) ? 'aus' : 'an'}`;
    };
    knopf('#fsAlleVar', 'variablen', 'Variablen'); knopf('#fsAlleErkl', 'erklaerung', 'Erklärungen');
    $('#fsZaehler').textContent = `${gewaehlt.size} von ${alle.length} Formeln gewählt`;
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
      .catch(err => { schmutzig = true; toast(`Auswahl nicht gespeichert: ${err.message}`, true); });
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
    $('#fsErgebnis').innerHTML = `<div class="fs-ergebnis"><div>Erstellt${r.zeit ? ` am ${esc(r.zeit)}` : ''}: ${esc(r.formeln)} Formeln, ${esc(r.seiten)} Seiten</div>
      <a class="btn primary" href="/api/projekte/${esc(slug)}/formelsammlung.pdf" download>Herunterladen</a>${warn}</div>`;
  };
  if (d.pdf && d.pdf.vorhanden) ergebnis(d.pdf, p.slug);
  $('#fsPdf').onclick = async () => {
    const btn = $('#fsPdf'), bar = $('#fsBar');
    const eintraege = eintraegeJetzt(); schmutzig = false; clearTimeout(timer);
    btn.disabled = true; btn.textContent = 'Erstelle …';
    bar.hidden = false; bar.firstElementChild.style.width = '10%';
    requestAnimationFrame(() => { bar.firstElementChild.style.width = '80%'; });
    try {
      const r = await api('POST', `/projekte/${p.slug}/formelsammlung`, { eintraege });
      bar.firstElementChild.style.width = '100%';
      ergebnis(r, p.slug);
      toast('PDF erstellt');
    } catch (err) { schmutzig = true; toast(err.message, true); }
    bar.hidden = true; bar.firstElementChild.style.width = '0';
    btn.disabled = false; btn.textContent = 'PDF erstellen';
  };
  zeige();
  typeset(ziel);
}

async function tabExport(p, ziel) {
  const info = (await kiLaden()).pages ? await api('GET', `/projekte/${p.slug}/pages`) : null;
  ziel.innerHTML = `${schrittKopf('Herunterladen', 'Eine einzige HTML-Datei, funktioniert offline – per WhatsApp, Mail oder USB-Stick teilbar.',
    p.hat_seite ? `<span class="knopf-hilfe"><a class="btn primary" id="dlLink" href="/api/projekte/${p.slug}/download">Herunterladen</a><span data-hilfe="knopf.export" data-name="Herunterladen"></span></span>` : '')}
    <div class="raster">
    ${p.hat_seite ? `<div class="export-datei block"><span class="dok-typ">HTML</span><div><strong>${esc(p.dateiname)}</strong><div data-bereich="export-herunterladen"></div></div></div>` : '<div data-leer="export"></div>'}
    ${info ? `<div class="karte"><h2>Auf GitHub Pages veröffentlichen</h2>
      ${info.ok ? `<p>Ziel: <code>${esc(info.repo)}</code> → <a href="${esc(info.url)}" target="_blank" rel="noopener">${esc(info.url)}</a></p>
        ${info.status.veroeffentlicht ? `<p><span class="chip ok">online</span> zuletzt ${new Date(info.status.zuletzt).toLocaleString('de-AT')}</p>` : ''}
        <button class="btn primary" id="pub" ${p.hat_seite ? '' : 'disabled'}>Veröffentlichen …</button>`
      : `<p class="muted">${esc(info.fehler)}</p><p class="klein">Einrichtung: öffentliches Repo <code>lernseiten</code> anlegen, lokal klonen, GitHub Pages auf Branch <code>main</code> / Ordner <code>/</code> aktivieren und <code>repo_pfad</code> sowie <code>basis_url</code> in <code>config.toml</code> eintragen. Danach Server neu starten.</p>`}
      <div id="pubErg"></div></div>` : ''}</div>`;
  if (p.hat_seite) bereichFuellen('export-herunterladen', $('[data-bereich="export-herunterladen"]', ziel), { p, link: $('#dlLink', ziel) });
  const leerExport = $('[data-leer="export"]', ziel);
  if (leerExport) leerExport.replaceWith(leereAnsicht('export', { text: 'Zum Generieren', klick: zuSchritt(p.slug, 'generieren') }));
  const pub = $('#pub');
  if (pub) pub.onclick = async () => {
    const ok = await frage('Wirklich veröffentlichen?', `<p>Die Seite wird öffentlich unter<br><a href="${esc(info.url)}">${esc(info.url)}</a> erreichbar sein.</p>
      <p>Geänderte Dateien im Repo <code>${esc(info.repo)}</code>:</p><ul>${info.dateien.map(d => `<li><code>${esc(d)}</code></li>`).join('')}</ul>
      <p class="muted klein">Es wird committet und gepusht (ohne --force).</p>`, 'Ja, veröffentlichen');
    if (!ok) return;
    pub.disabled = true;
    try { const r = await api('POST', `/projekte/${p.slug}/pages`, { bestaetigt: true }); $('#pubErg').innerHTML = `<p><span class="chip ok">veröffentlicht</span> <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.url)}</a></p>`; }
    catch (e) { toast(e.message, true); pub.disabled = false; }
  };
}

/* ---------------- Einstellungen (ui/einstellungen.js) ---------------- */
einstellungenStart({ api, esc, toast, frage, bereichFuellen, kiSchalterZeigen });
faecherStart({ api, esc, toast, frage });
// Erster Start (sobald die Module geladen sind): Starthinweis → „Deine Schule“ (014) → Tour
// Fragen der Module nur beim allerersten Start (Feature 016: „Lernst oder unterrichtest du?“), dann „Deine Schule“
hinweiseStart({ api, toast, nachStart: async (erstes) => { if (erstes) await bereichFuellen('erster-start', document.body); await schuleBeimStart(); } });
MODULE_BEREIT.then(popupPruefen);

fortschrittStart({ api });
route();
