// gen_Ut – Einstellungsseite (Feature 010, contracts/ui.md „Einstellungsseite“).
// Die Felder entstehen aus dem Register des Servers (genut/einstellungen.py, `GET /api/einstellungen`); jede Änderung
// wird sofort per `PATCH` gespeichert. Sonderteile (KI verwalten, Standards, Aussehen, Daten) hängen sich an die
// Platzhalter `[data-bereich="einstellungen-…"]` bzw. kommen in späteren Aufgaben dazu.

import { leer } from './hilfe.js?v=17';
import { bereichFaecher } from './faecher.js?v=17';

let H = null;   // Helfer aus app.js: { api, esc, toast, frage, bereichFuellen, kiSchalterZeigen, hilfeEinsetzen }

export function einstellungenStart(helfer) { H = helfer; }

const BEREICHE = [
  ['ki', 'KI'],
  ['faecher', 'Meine Fächer'],
  ['aussehen', 'Aussehen'],
  ['standards', 'Standards'],
  ['daten', 'Daten, Module und Info'],
];

const KI_NAMEN = { claude_code: 'Claude', gemini: 'Gemini', ollama: 'Lokal' };

/** Beschriftungen der Auswahlwerte (Schlüssel: `<id>` → {wert: Text}); alles andere zeigt den Wert selbst. */
const WERT_TEXT = {
  'aussehen.modus': { auto: 'Automatisch', hell: 'Hell', dunkel: 'Dunkel' },
  'aussehen.schrift': { normal: 'Normal', gross: 'Groß', sehr_gross: 'Sehr groß' },
  'standards.erklaerstil': { knapp: 'Knapp', ausfuehrlich: 'Ausführlich' },
  'app.rolle': { lernen: 'Lernen', unterrichten: 'Unterrichten' },
  'vorgaenge.geduld': { normal: 'Normal', doppelt: 'Doppelt so lang', nie: 'Nie fragen' },
  'funktionen.pruefung': { true: 'An', false: 'Aus', auto: 'Automatisch' },
};

let stand = null;        // letzte Antwort von GET /api/einstellungen
let kiNamenKarte = {};   // KI-Kennung → Anzeigename (eingebaute + Profile)

const SCHEMA_IDS = ['aussehen.schema', 'aussehen.lernseiten', 'standards.farbschema'];

function schemaName(kennung) {
  if (kennung === 'standard') return `Wie Standard (${schemaName(stand.werte['aussehen.lernseiten'])})`;
  return (stand.schemata.find(s => s.kennung === kennung) || { name: kennung }).name;
}

function wertText(eintrag, wert) {
  if (SCHEMA_IDS.includes(eintrag.id)) return schemaName(wert);
  if (eintrag.id === 'modell.standard') return kiNamenKarte[wert] || wert;
  const karte = WERT_TEXT[eintrag.id];
  return karte && String(wert) in karte ? karte[String(wert)] : String(wert);
}

async function kiNamenLaden() {
  kiNamenKarte = { ...KI_NAMEN };
  try {
    const ki = await H.api('GET', '/ki');
    for (const p of [...(ki.api_profile || []), ...(ki.cli_profile || [])]) kiNamenKarte[p.ki] = p.name;
  } catch (e) { /* ohne Profilnamen: die Kennung wird gezeigt */ }
}

/* ---------------- Speichern ---------------- */

function statusZeigen(id, text, fehler = false) {
  const el = document.querySelector(`.einst-status[data-einst="${CSS.escape(id)}"]`);
  if (!el) return;
  el.textContent = text;
  el.classList.toggle('fehler', fehler);
  if (fehler) el.setAttribute('role', 'alert'); else el.setAttribute('role', 'status');
  clearTimeout(el._t);
  if (!fehler && text) el._t = setTimeout(() => { el.textContent = ''; }, 2500);
}

function feldSetzen(feld, wert) {
  if (feld.dataset.radio) { radioWaehlen(feld, wert); return eintragVon(feld.dataset.einst); }
  const e = eintragVon(feld.dataset.einst);
  if (feld.type === 'checkbox' && !feld.dataset.liste) feld.checked = !!wert;
  else if (feld.dataset.gruppe) {
    feld.querySelectorAll('input[type=checkbox]').forEach(c => { c.checked = (wert || []).includes(c.value); });
    gruppeSperren(feld);
  } else feld.value = String(wert);
  return e;
}

const eintragVon = (id) => stand.register.find(r => r.id === id);

async function speichern(id, wert, feld) {
  statusZeigen(id, 'speichert …');
  if (id.startsWith('aussehen.')) aussehenAnwenden(id, wert);   // sofort sichtbar, dann speichern
  try {
    stand = await H.api('PATCH', '/einstellungen', { [id]: wert });
    statusZeigen(id, '✓ Gespeichert');
    if (id === 'aussehen.lernseiten') document.getElementById('neuBauenBtn')?.classList.add('primary');   // jetzt neu bauen?
    if (id.startsWith('funktionen.')) {   // die Oberfläche lädt ihre Module nur beim Start
      H.toast('Die Oberfläche wird neu geladen');
      setTimeout(() => location.reload(), 800);
    }
    if (id.startsWith('modell.')) await H.kiSchalterZeigen();
    neustartHinweise();
  } catch (e) {
    statusZeigen(id, e.message, true);
    if (id.startsWith('aussehen.')) aussehenAnwenden(id, stand.werte[id]);
    if (feld) feldSetzen(feld, stand.werte[id]);   // Rücksprung auf den gespeicherten Wert
  }
}

/** Bei den Listen-Feldern (Kästchen) bleibt mindestens eines gesetzt: das letzte ist gesperrt. */
function gruppeSperren(gruppe) {
  const an = [...gruppe.querySelectorAll('input[type=checkbox]:checked')];
  gruppe.querySelectorAll('input[type=checkbox]').forEach(c => { c.disabled = stand.lesefehler ? true : (an.length === 1 && c.checked); });
}

/* ---------------- Felder ---------------- */

function optionen(eintrag) {
  if (eintrag.id === 'modell.standard') return stand.ki_wahl.map(k => [k, kiNamenKarte[k] || k]);
  if (eintrag.typ === 'wahl_oder_int') {
    return [['auto', 'automatisch'], ...Array.from({ length: eintrag.max - eintrag.min + 1 }, (_, i) => [String(eintrag.min + i), String(eintrag.min + i)])];
  }
  return (eintrag.werte || []).map(w => [String(w), wertText(eintrag, w)]);
}

function feldBauen(eintrag) {
  const id = eintrag.id, wert = stand.werte[id];
  const gesperrt = !!stand.lesefehler;
  const attr = `data-einst="${H.esc(id)}" id="einst-${H.esc(id)}"${gesperrt ? ' disabled' : ''}`;
  let steuer;
  if (eintrag.typ === 'bool') {
    steuer = `<input type="checkbox" role="switch" ${attr} ${wert ? 'checked' : ''}>`;
  } else if (eintrag.typ === 'int') {
    steuer = `<input type="number" inputmode="numeric" step="1" min="${eintrag.min}" max="${eintrag.max}" ${attr} value="${H.esc(wert)}">`;
  } else if (eintrag.typ === 'text') {
    steuer = `<input type="text" maxlength="${eintrag.max_laenge || 500}" ${attr} value="${H.esc(wert)}">`;
  } else if (eintrag.typ === 'liste') {
    steuer = `<div class="einst-gruppe" data-einst="${H.esc(id)}" data-gruppe="1" role="group" aria-label="${H.esc(eintrag.name)}">${
      (eintrag.werte || []).map(w => `<label class="einst-haken"><input type="checkbox" value="${H.esc(w)}" ${(wert || []).includes(w) ? 'checked' : ''}> ${H.esc(kiNamenKarte[w] || w)}</label>`).join('')}</div>`;
  } else {   // wahl, wahl_oder_int
    steuer = `<select ${attr}>${optionen(eintrag).map(([w, t]) => `<option value="${H.esc(w)}" ${String(wert) === w ? 'selected' : ''}>${H.esc(t)}</option>`).join('')}</select>`;
  }
  const schalter = eintrag.typ === 'bool';
  return `<div class="einst-zeile${schalter ? ' schalter' : ''}">
    <label class="feld" ${eintrag.typ === 'liste' ? '' : `for="einst-${H.esc(id)}"`}><span class="feld-kopf">${H.esc(eintrag.name)}<span data-hilfe="${H.esc(eintrag.hilfe)}" data-name="${H.esc(eintrag.name)}"></span></span>${schalter ? '' : steuer}</label>${schalter ? steuer : ''}
    ${eintrag.ungueltig ? '<p class="einst-warnung klein">In der Konfigurationsdatei steht ein ungültiger Wert. genUt nutzt solange den Standard.</p>' : ''}
    ${id === 'modell.standard' ? '<p class="muted klein einst-hinweis">Nur eingerichtete KIs sind wählbar.</p>' : ''}
    ${eintrag.neustart ? `<p class="muted klein einst-neustart" data-neustart="${H.esc(id)}">Wirkt erst nach einem Neustart von genUt.</p>` : ''}
    <span class="einst-status klein" data-einst="${H.esc(id)}" role="status"></span></div>`;
}

function neustartHinweise() {
  document.querySelectorAll('[data-neustart]').forEach(el => {
    const id = el.dataset.neustart;
    const aktiv = stand.server_port_aktiv;
    el.textContent = 'Wirkt erst nach einem Neustart von genUt.'
      + (id === 'server.port' && aktiv !== stand.werte[id] ? ` genUt läuft gerade auf Port ${aktiv}.` : '');
  });
}

function feldVerdrahten(wurzel) {
  wurzel.querySelectorAll('[data-einst]:not(.einst-status):not([data-gruppe]):not([data-radio])').forEach(feld => {
    const id = feld.dataset.einst, e = eintragVon(id);
    const lesen = () => {
      if (e.typ === 'bool') return feld.checked;
      if (e.typ === 'int') return feld.value === '' ? NaN : Number(feld.value);
      if (e.typ === 'wahl_oder_int') return feld.value === 'auto' ? 'auto' : Number(feld.value);
      if (e.id === 'funktionen.pruefung') return feld.value === 'auto' ? 'auto' : feld.value === 'true';
      return feld.value;
    };
    if (e.typ === 'int') {   // Zahlen: nach 600 ms Pause, sofort beim Verlassen des Feldes
      feld.addEventListener('input', () => { clearTimeout(feld._t); feld._t = setTimeout(() => speichern(id, lesen(), feld), 600); });
      feld.addEventListener('change', () => { clearTimeout(feld._t); speichern(id, lesen(), feld); });
    } else {
      feld.addEventListener('change', () => speichern(id, lesen(), feld));
    }
  });
  wurzel.querySelectorAll('[data-gruppe]').forEach(gruppe => {
    gruppeSperren(gruppe);
    gruppe.addEventListener('change', () => {
      const an = [...gruppe.querySelectorAll('input:checked')].map(c => c.value);
      speichern(gruppe.dataset.einst, an, gruppe);
    });
  });
}

/* ---------------- Aussehen ---------------- */

/** Setzt Farbschema, Modus und Schriftgröße am `<html>` (der Server liefert dieselben Attribute beim Laden). */
function aussehenAnwenden(id, wert) {
  const html = document.documentElement;
  if (id === 'aussehen.schema') html.dataset.schema = wert;
  else if (id === 'aussehen.schrift') html.dataset.schrift = wert;
  else if (id === 'aussehen.modus') {
    if (wert === 'hell') html.dataset.theme = 'light';
    else if (wert === 'dunkel') html.dataset.theme = 'dark';
    else delete html.dataset.theme;
    kachelnFaerben(wert);
  }
}

/** Die Farbflächen der Kacheln zeigen die Farben des gewählten Modus (hell oder dunkel). */
function kachelnFaerben(modus) {
  const dunkel = dunkelJetzt(modus);
  document.querySelectorAll('.schema-kachel').forEach(k => {
    const s = stand.schemata.find(x => x.kennung === k.dataset.wert);
    if (!s) return;
    const farben = (dunkel ? s.vorschau.dunkel : s.vorschau.hell).filter(c => FARBE.test(c));
    k.querySelectorAll('.schema-flaechen i').forEach((i, n) => { if (farben[n]) i.style.background = farben[n]; });
  });
}

const FARBE = /^#[0-9a-fA-F]{3,8}$/;
const dunkelJetzt = (modus = stand.werte['aussehen.modus']) => {
  return modus === 'dunkel' || (modus !== 'hell' && matchMedia('(prefers-color-scheme: dark)').matches);
};

/** Radiogruppe (Knöpfe mit `role="radio"`, Pfeiltasten wählen). Mit `kacheln` zeigt jeder Eintrag drei Farbflächen. */
function radioGruppe(id, optionen, { kacheln = false } = {}) {
  const wert = stand.werte[id], gesperrt = !!stand.lesefehler;
  const dunkel = dunkelJetzt();
  const inhalt = optionen.map(o => {
    const vorschau = kacheln && o.vorschau ? (dunkel ? o.vorschau.dunkel : o.vorschau.hell) : null;
    const flaechen = vorschau ? `<span class="schema-flaechen" aria-hidden="true">${vorschau.filter(c => FARBE.test(c)).map(c => `<i style="background:${c}"></i>`).join('')}</span>` : '';
    const an = String(o.wert) === String(wert);
    return `<button type="button" role="radio" class="${kacheln ? 'schema-kachel' : 'wahl-knopf'}" aria-checked="${an}" tabindex="${an ? 0 : -1}"
      data-wert="${H.esc(o.wert)}" ${kacheln ? `data-schema="${H.esc(o.wert)}"` : ''} ${gesperrt ? 'disabled' : ''}>${flaechen}<span>${H.esc(o.text)}</span></button>`;
  }).join('');
  return `<div class="${kacheln ? 'schema-wahl' : 'wahl-gruppe'}" role="radiogroup" aria-label="${H.esc(eintragVon(id).name)}" data-einst="${H.esc(id)}" data-radio="1">${inhalt}</div>`;
}

function radioWaehlen(gruppe, wert) {
  for (const k of gruppe.querySelectorAll('[role="radio"]')) {
    const an = k.dataset.wert === String(wert);
    k.setAttribute('aria-checked', String(an)); k.tabIndex = an ? 0 : -1;
  }
}

function radioVerdrahten(wurzel) {
  wurzel.querySelectorAll('[data-radio]').forEach(gruppe => {
    const id = gruppe.dataset.einst;
    const waehlen = (knopf, fokus = true) => {
      if (knopf.getAttribute('aria-checked') === 'true') return;
      radioWaehlen(gruppe, knopf.dataset.wert);
      if (fokus) knopf.focus();
      speichern(id, knopf.dataset.wert, gruppe);
    };
    gruppe.addEventListener('click', (ev) => { const k = ev.target.closest('[role="radio"]'); if (k && !k.disabled) waehlen(k, false); });
    gruppe.addEventListener('keydown', (ev) => {
      const schritt = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
      if (!schritt) return;
      const knoepfe = [...gruppe.querySelectorAll('[role="radio"]:not(:disabled)')];
      const i = knoepfe.indexOf(document.activeElement);
      if (i < 0) return;
      ev.preventDefault();
      waehlen(knoepfe[(i + schritt + knoepfe.length) % knoepfe.length]);
    });
  });
}

function aussehenBauen() {
  const schemata = stand.schemata.map(s => ({ wert: s.kennung, text: s.name, vorschau: s.vorschau }));
  const block = (id, titel, steuer, hinweis = '') => `<section class="karte einst-karte einst-aussehen" aria-label="${H.esc(titel)}">
    <h2 class="einst-titel"><span class="feld-kopf">${H.esc(titel)}<span data-hilfe="${H.esc(eintragVon(id).hilfe)}" data-name="${H.esc(titel)}"></span></span></h2>
    ${hinweis ? `<p class="muted klein">${H.esc(hinweis)}</p>` : ''}${steuer}
    <span class="einst-status klein" data-einst="${H.esc(id)}" role="status"></span></section>`;
  return block('aussehen.schema', 'Farbschema der App', radioGruppe('aussehen.schema', schemata, { kacheln: true }))
    + block('aussehen.modus', 'Modus', radioGruppe('aussehen.modus', [{ wert: 'hell', text: 'Hell' }, { wert: 'dunkel', text: 'Dunkel' }, { wert: 'auto', text: 'Automatisch' }]))
    + block('aussehen.schrift', 'Schriftgröße', radioGruppe('aussehen.schrift', [{ wert: 'normal', text: 'Normal' }, { wert: 'gross', text: 'Groß' }, { wert: 'sehr_gross', text: 'Sehr groß' }]))
    + block('aussehen.lernseiten', 'Standard für Lernseiten', radioGruppe('aussehen.lernseiten', schemata, { kacheln: true })
      + `<div class="reihe"><button type="button" class="btn" id="neuBauenBtn">Lernseiten neu bauen …</button></div>`,
      'Mit diesen Farben starten Lernseiten, die kein eigenes Farbschema haben. Schon gebaute Seiten ändern sich erst, wenn du sie neu baust.')
    + '<div data-bereich="einstellungen-aussehen"></div>';
}

/* ---------------- Lernseiten neu bauen ---------------- */

/** Dialog `#neuBauenDlg`: Projekte, deren Lernseite dem Standard folgt, ohne KI neu bauen (nacheinander). */
async function neuBauenOeffnen() {
  let dlg = document.getElementById('neuBauenDlg');
  if (!dlg) {
    dlg = document.createElement('dialog'); dlg.id = 'neuBauenDlg'; dlg.className = 'hinweis';
    dlg.setAttribute('aria-labelledby', 'neuBauenTitel');
    document.body.appendChild(dlg);
  }
  const box = document.createElement('div'); box.className = 'hinweis-fenster';
  const text = document.createElement('div'); text.className = 'hinweis-text'; text.tabIndex = 0;
  const titel = document.createElement('h2'); titel.id = 'neuBauenTitel'; titel.textContent = 'Lernseiten neu bauen';
  const inhalt = document.createElement('div');
  const aktionen = document.createElement('div'); aktionen.className = 'reihe ende hinweis-aktionen';
  const zu = document.createElement('button'); zu.type = 'button'; zu.className = 'btn'; zu.textContent = 'Schließen';
  zu.dataset.aktion = 'schliessen'; zu.onclick = () => dlg.close();
  const los = document.createElement('button'); los.type = 'button'; los.className = 'btn primary'; los.textContent = 'Neu bauen';
  los.dataset.aktion = 'neu-bauen';
  aktionen.append(zu, los);
  text.append(titel, inhalt);
  box.append(text, aktionen);
  dlg.replaceChildren(box);
  if (!dlg.open) dlg.showModal();

  let projekte = [];
  try { projekte = await H.api('GET', '/projekte'); } catch (e) { H.toast(e.message, true); dlg.close(); return; }
  const passend = projekte.filter(p => p.hat_seite && (p.einstellungen || {}).farbschema === 'standard');
  if (!passend.length) {
    los.hidden = true;
    inhalt.append(leer({ titel: 'Keine Lernseite folgt dem Standard', text: 'Keine Lernseite folgt dem Standard.' }));
    return;
  }
  const liste = document.createElement('ul'); liste.className = 'neubauen-liste';
  const zeilen = passend.map(p => {
    const li = document.createElement('li');
    const label = document.createElement('label'); label.className = 'reihe';
    const box_ = document.createElement('input'); box_.type = 'checkbox'; box_.value = p.slug;
    box_.checked = !p.laeuft; box_.disabled = !!p.laeuft;
    const name = document.createElement('span'); name.textContent = p.name;
    label.append(box_, name);
    const erg = document.createElement('span'); erg.className = 'neubauen-ergebnis klein'; erg.setAttribute('role', 'status');
    if (p.laeuft) erg.textContent = 'läuft gerade';
    li.append(label, erg); liste.append(li);
    return { p, box: box_, erg };
  });
  const fortschritt = document.createElement('p'); fortschritt.className = 'muted klein'; fortschritt.setAttribute('role', 'status');
  inhalt.append(liste, fortschritt);
  los.onclick = async () => {
    const wahl = zeilen.filter(z => z.box.checked && !z.box.disabled);
    if (!wahl.length) return;
    los.disabled = true; zeilen.forEach(z => { z.box.disabled = true; });
    let n = 0;
    for (const z of wahl) {
      fortschritt.textContent = `${n + 1} von ${wahl.length} …`;
      try { await H.api('POST', `/projekte/${encodeURIComponent(z.p.slug)}/neu_bauen`); z.erg.textContent = '✓'; }
      catch (e) { z.erg.textContent = e.message; z.erg.classList.add('fehler'); }
      n++;
    }
    fortschritt.textContent = `${wahl.length} von ${wahl.length} erledigt.`;
    document.getElementById('neuBauenBtn')?.classList.remove('primary');
  };
}

/* ---------------- KI verwalten ---------------- */

const angeheftet = () => stand.werte['modell.auswahl'] || [];

/** KI im Schalter anheften oder lösen (`[modell] auswahl`); neu Angeheftetes kommt hinten dazu. */
async function anheften(ki, an) {
  const jetzt = angeheftet().filter(k => k !== ki);
  stand = await H.api('PATCH', '/einstellungen', { 'modell.auswahl': an ? [...jetzt, ki] : jetzt });
  await H.kiSchalterZeigen();
}

/** Die ganze Seite neu zeichnen (nach einer Änderung); der Fokus bleibt auf dem Element mit `data-pin`/`data-aktion`. */
async function neuZeichnen(fokus) {
  const seite = document.querySelector('.einst-nav [aria-current="page"]')?.dataset.bereich || 'ki';
  const oben = window.scrollY;
  await seiteEinstellungen(seite, document.getElementById('app'));
  window.scrollTo(0, oben);
  if (fokus) document.querySelector(fokus)?.focus();
}

function kartenBauen() {
  const gesperrt = !!stand.lesefehler;
  const nurEine = angeheftet().length === 1;
  return `<div class="einst-ki-karten">${Object.entries(KI_NAMEN).map(([name, anzeige]) => {
    const an = angeheftet().includes(name);
    return `<section class="karte einst-ki" data-ki-karte="${H.esc(name)}" aria-label="${H.esc(anzeige)}">
      <div class="einst-ki-kopf"><h3>${H.esc(anzeige)}</h3><span class="chip einst-ki-zustand" data-zustand="${H.esc(name)}"></span></div>
      <div class="reihe einst-ki-knoepfe"><button type="button" class="btn klein" data-aktion="testen" data-ki="${H.esc(name)}">Testen</button>
        <span class="einst-ki-test klein" data-test="${H.esc(name)}" role="status"></span></div>
      <label class="einst-haken"><input type="checkbox" role="switch" data-pin="${H.esc(name)}" ${an ? 'checked' : ''}
        ${gesperrt || (nurEine && an) ? 'disabled' : ''}> Im KI-Schalter zeigen</label></section>`;
  }).join('')}</div>`;
}

const ZUSTAND_WORT = { bereit: '✓ bereit', nicht_eingerichtet: 'nicht eingerichtet', problem: '⚠ Problem' };

async function kartenVerdrahten(wurzel) {
  wurzel.querySelectorAll('[data-pin]').forEach(haken => haken.addEventListener('change', async () => {
    try { await anheften(haken.dataset.pin, haken.checked); await neuZeichnen(`[data-pin="${CSS.escape(haken.dataset.pin)}"]`); }
    catch (e) { haken.checked = !haken.checked; H.toast(e.message, true); }
  }));
  wurzel.querySelectorAll('[data-aktion="testen"]').forEach(knopf => knopf.addEventListener('click', async () => {
    const name = knopf.dataset.ki, ziel = wurzel.querySelector(`[data-test="${CSS.escape(name)}"]`);
    knopf.disabled = true; ziel.textContent = 'Prüfe …'; ziel.classList.remove('fehler');
    try {
      const r = await H.api('POST', `/modelle/${encodeURIComponent(name)}/test`);
      ziel.textContent = r.ok ? '✓ antwortet' : r.fehler;
      ziel.classList.toggle('fehler', !r.ok);
    } catch (e) { ziel.textContent = e.message; ziel.classList.add('fehler'); }
    knopf.disabled = false;
  }));
  // Zustände kommen vom Modul „ki_einrichtung“ (langsam: erst nach dem Zeichnen füllen)
  const stellen = [...wurzel.querySelectorAll('[data-zustand]')];
  stellen.forEach(s => { s.textContent = 'wird geprüft …'; });
  try {
    const { zustaende } = await H.api('GET', '/ki/zustaende?alle=1');
    for (const s of stellen) {
      const z = zustaende.find(x => x.name === s.dataset.zustand);
      if (!z) { s.remove(); continue; }
      s.textContent = ZUSTAND_WORT[z.zustand] || z.zustand;
      s.classList.toggle('ok', z.zustand === 'bereit');
      if (z.zustand !== 'bereit' && z.ursache) s.title = z.ursache;
      const karte = s.closest('[data-ki-karte]');
      if (z.zustand !== 'bereit' && z.ursache && karte && !karte.querySelector('.einst-ki-ursache')) {
        const p = document.createElement('p'); p.className = 'muted klein einst-ki-ursache'; p.textContent = z.ursache;
        karte.querySelector('.einst-ki-knoepfe').after(p);
      }
    }
  } catch (e) { stellen.forEach(s => s.remove()); }
}

/* ---------------- Daten, Module und Info ---------------- */

const AUSGABE_NAME = { privat: 'privat', genut: 'öffentlich (genUt)', schule: 'Schule' };

function datenBlock() {
  const d = stand.daten, i = stand.info;
  const n = d.anzahl;
  return `<section class="karte einst-karte einst-daten" aria-labelledby="einst-ordner-t">
    <h2 id="einst-ordner-t">Projektordner</h2>
    <p class="einst-ordner"><code data-ordner>${H.esc(d.projekte_ordner)}</code></p>
    <p class="muted klein">${n === 1 ? '1 Projekt' : `${n} Projekte`} in diesem Ordner.</p>
    <div class="reihe">
      <button type="button" class="btn" data-aktion="kopieren">Kopieren</button>
      ${d.ordner_oeffnen ? '<button type="button" class="btn" data-aktion="ordner-oeffnen">Ordner öffnen</button>' : ''}
      <span class="einst-status klein" data-einst="daten.ordner" role="status"></span>
    </div></section>
    <section class="karte einst-karte einst-info" aria-labelledby="einst-info-t">
    <h2 id="einst-info-t">Info</h2>
    <dl class="einst-dl">
      <dt>Version</dt><dd data-info="version">${H.esc(i.version)}</dd>
      <dt>Ausgabe</dt><dd data-info="ausgabe">${H.esc(AUSGABE_NAME[i.ausgabe] || i.ausgabe)}</dd>
      <dt>Konfigurationsdatei</dt><dd data-info="config"><code>${H.esc(i.config_pfad)}</code></dd>
    </dl>
    <div class="reihe">
      <button type="button" class="btn" data-aktion="hinweise-lesen">Hinweise nochmal lesen</button>
      <button type="button" class="btn" data-aktion="tour-starten">Tour starten</button>
    </div></section>`;
}

function datenVerdrahten(wurzel) {
  const knopf = (a) => wurzel.querySelector(`[data-aktion="${a}"]`);
  knopf('kopieren')?.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(stand.daten.projekte_ordner);
      statusZeigen('daten.ordner', '✓ Kopiert');
    } catch (e) { statusZeigen('daten.ordner', 'Kopieren geht hier nicht. Markiere den Pfad und kopiere ihn von Hand.', true); }
  });
  knopf('ordner-oeffnen')?.addEventListener('click', async () => {
    try { await H.api('POST', '/einstellungen/ordner_oeffnen'); }
    catch (e) { statusZeigen('daten.ordner', e.message, true); }
  });
  // Hinweise und Tour kommen aus eigenen Dateien; fehlen sie, tut der Knopf nichts Schlimmes.
  knopf('hinweise-lesen')?.addEventListener('click', async () => {
    try { await (await import('./hinweise.js?v=17')).hinweiseLesen(); } catch (e) { H.toast('Die Hinweise lassen sich gerade nicht öffnen.', true); }
  });
  knopf('tour-starten')?.addEventListener('click', async () => {
    try { await (await import('./tour.js?v=17')).tourStarten(); } catch (e) { H.toast('Die Tour gibt es in dieser Version noch nicht.', true); }
  });
}

/* ---------------- Seite ---------------- */

const BEREICH_TEXT = {
  ki: '',
  faecher: '',
  aussehen: '',
  standards: 'Gilt nur für neue Projekte. Bestehende Projekte änderst du in ihren Einstellungen.',
  daten: '',
};

/** Zusammengehörige Felder je Bereich: [Überschrift, gehört die Kennung dazu?]; was nirgends passt, kommt ans Ende. */
const GRUPPEN = {
  standards: [
    ['Übungen je Thema', id => ['standards.quiz_pro_thema', 'standards.karten', 'standards.probeaufgaben_pro_thema'].includes(id)],
    ['Text und Prüfung', id => ['standards.erklaerstil', 'standards.max_korrekturrunden'].includes(id)],
    ['Aussehen', id => id === 'standards.farbschema'],
  ],
  daten: [
    ['Funktionen', id => id.startsWith('app.') || id.startsWith('funktionen.')],
    ['Verhalten', id => id.startsWith('vorgaenge.') || id.startsWith('aktualisierung.') || id.startsWith('server.')],
    ['GitHub Pages', id => id.startsWith('pages.')],
  ],
};

function felderBauen(bereich, felder) {
  const karte = (titel, liste) => `<section class="karte einst-karte" data-einst-bereich="${bereich}">${titel ? `<h2 class="einst-titel">${H.esc(titel)}</h2>` : ''}${liste.map(feldBauen).join('') || '<p class="muted">Hier gibt es nichts einzustellen.</p>'}</section>`;
  const arten = GRUPPEN[bereich];
  if (!arten) return karte('', felder);
  const teile = arten.map(([titel, passt]) => [titel, felder.filter(f => passt(f.id))]);
  teile.push(['Weiteres', felder.filter(f => !arten.some(([, passt]) => passt(f.id)))]);
  return teile.filter(([, liste]) => liste.length).map(([titel, liste]) => karte(titel, liste)).join('') || karte('', []);
}

/** Zeichnet die Einstellungsseite in `app`; `bereich` ist `ki`, `faecher`, `aussehen`, `standards` oder `daten`. */
export async function seiteEinstellungen(bereich, app) {
  if (!BEREICHE.some(([k]) => k === bereich)) bereich = 'ki';
  await kiNamenLaden();
  stand = await H.api('GET', '/einstellungen');
  // „KIs im Schalter“ gibt es als Schalter an den Karten (Claude, Gemini, Lokal) und an den Profilen
  const felder = stand.register.filter(r => r.bereich === bereich && r.id !== 'modell.auswahl');
  app.innerHTML = `<div class="eng einst"><h1>Einstellungen</h1>
    <nav class="einst-nav" aria-label="Bereiche der Einstellungen">${BEREICHE.map(([k, t]) =>
      `<a href="#/einstellungen/${k}" data-bereich="${k}"${k === bereich ? ' aria-current="page"' : ''}>${H.esc(t)}</a>`).join('')}</nav>
    ${stand.lesefehler ? `<div class="einst-fehler karte" role="alert"><strong>Die Konfigurationsdatei ist fehlerhaft.</strong>
      <p>${H.esc(stand.lesefehler)}</p><p class="klein">Behebe den Fehler in <code>${H.esc(stand.info.config_pfad)}</code>. Bis dahin gelten die zuletzt gültigen Werte und die Felder sind gesperrt.</p></div>` : ''}
    ${BEREICH_TEXT[bereich] ? `<p class="muted">${H.esc(BEREICH_TEXT[bereich])}</p>` : ''}
    ${bereich === 'faecher' ? '<div data-bereich="einstellungen-faecher"></div>' : bereich === 'aussehen' ? aussehenBauen() : felderBauen(bereich, felder)}
    ${bereich === 'ki' ? `<section class="block einst-kis"><h2 class="einst-titel">Deine KIs</h2>${kartenBauen()}</section><div data-bereich="einstellungen-ki"></div>` : ''}
    ${bereich === 'daten' ? `${datenBlock()}<div data-bereich="einstellungen-daten"></div>` : ''}</div>`;

  feldVerdrahten(app);
  radioVerdrahten(app);
  const nb = app.querySelector('#neuBauenBtn'); if (nb) nb.onclick = neuBauenOeffnen;
  if (bereich === 'daten') datenVerdrahten(app);
  if (bereich === 'ki') kartenVerdrahten(app);
  if (bereich === 'faecher') await bereichFaecher(app.querySelector('[data-bereich="einstellungen-faecher"]'));
  neustartHinweise();
  const ort = app.querySelector(`[data-bereich="einstellungen-${bereich}"]`);
  if (ort) await H.bereichFuellen(`einstellungen-${bereich}`, ort, { stand, anheften, neuZeichnen, angeheftet: angeheftet() });
}
