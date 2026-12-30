/* Modul „anbieter“ (Feature 009): Einrichten-Dialog für API-Profile, Schritte 1–6 (contracts/ui.md), und für
 * Abo-Programme (Codex, Grok, Vibe; Nachtrag CLI): Schritt 1 → „p“ (Programm und Anmeldung) → 5 → 6.
 * Alle Texte von außen (Modellnamen, Gründe, Namen) gehen nur über textContent. Der Schlüssel steht nur im
 * Eingabefeld von Schritt 3 und im JS-Speicher des offenen Dialogs; nach dem Weitergehen ist das Feld weg. */
import { t } from '../sprache.js?v=19';

let H = null;
let dlg = null;
let z = null;   // Zustand des offenen Dialogs; null = zu

const KOSTEN_TEST = t('Der Verbindungstest gleich schickt drei kleine Anfragen.');
const KOSTEN_TEST_CLI = t('Der Verbindungstest gleich ruft dein Programm einmal mit einem kleinen Bild auf (das braucht etwas Kontingent deines Abos).');
const PUNKTE = [['text', t('Text')], ['bild', t('Bild lesen')], ['json', t('Antwort im nötigen Format')]];
const PUNKTE_CLI = [['programm', t('Programm und Anmeldung')], ['bild', t('Bild lesen')], ['json', t('Antwort im nötigen Format')]];
const ZUSTAND_ZEICHEN = { wartet: '·', laeuft: '…', ok: '✓', fehler: '✗' };

function el(tag, attr = {}, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) {
    if (v === false || v == null) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e[k] = v;
    else if (k === 'data') for (const [dk, dv] of Object.entries(v)) e.dataset[dk] = dv;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kind of kinder.flat()) if (kind != null && kind !== false) e.append(kind.nodeType ? kind : document.createTextNode(String(kind)));
  return e;
}
const kurzerName = (v) => v.name.replace(/ \(.*\)$/, '');
/** Links nur mit https (die Adressen stammen aus den Vorlagen, trotzdem kein javascript: o. ä.). */
const sicherLink = (url, text) => (typeof url === 'string' && /^https:\/\//.test(url)
  ? el('a', { href: url, target: '_blank', rel: 'noopener' }, text) : null);
const projektSlug = () => (location.hash.match(/^#\/p\/([^/]+)/) || [])[1] || null;

/* ---------------- Öffnen und Schließen ---------------- */
async function oeffnen(opt = {}) {
  if (z) return;
  const ziel = opt && opt.ziel ? opt : null;   // Modus „ziel“: ein vorhandenes Profil ändern (Feature 010)
  z = { ziel: ziel ? ziel.profil.kennung : null, zielArt: ziel ? ziel.art : null, fertig: ziel ? ziel.fertig : null, schritt: ziel ? 'lade' : 1, vorlagen: [], programme: [], programm: null, programmeFehler: false, pruefen: false, cliModell: '', vorlage: null, url: '', schluessel: '', warnung: null, bestaetigt: false,
        modelle: [], frei: false, alle: false, suche: '', modell: '', test: null, zustand: null, timer: null,
        start: 0, name: '', fuerProjekt: true, fuerStandard: false, fehler: '', slug: projektSlug(), laeuft: false };
  dlg = el('dialog', { class: 'an-dlg', 'aria-labelledby': 'anTitel' });
  dlg.addEventListener('close', schliessen);
  document.body.append(dlg);
  dlg.showModal();
  zeichnen();
  const programmeLaden = H.api('GET', '/anbieter/programme').then((r) => { if (z) z.programme = r.programme || []; },
    () => { if (z) z.programmeFehler = true; });
  try {
    z.vorlagen = (await H.api('GET', '/anbieter/vorlagen')).vorlagen;
  } catch (e) { z.fehler = e.message; }
  if (z) zeichnen();
  await programmeLaden;
  if (z && ziel) return zielStart(ziel.profil);
  if (z && z.schritt === 1) zeichnen();
}

/** Modus „ziel“: Start je Art (`schluessel`: Schlüssel tauschen, `modell`: Modell wechseln, `programm`: erneut testen). */
async function zielStart(profil) {
  z.name = profil.name;
  if (z.zielArt === 'programm') {
    z.programm = z.programme.find((p) => p.vorlage === profil.vorlage) || null;
    z.cliModell = profil.modell || '';
    if (!z.programm) { z.fehler = t('Das Programm dieses Profils gibt es nicht.'); return zeichnen(); }
    return weiter('p');
  }
  z.vorlage = z.vorlagen.find((v) => v.kennung === profil.vorlage) || null;
  z.url = profil.url || ''; z.modell = profil.modell || '';
  if (!z.vorlage) { z.fehler = t('Der Anbieter dieses Profils ist unbekannt.'); return zeichnen(); }
  if (z.zielArt === 'schluessel') return weiter(3);
  try { const r = await modelleLaden(); if (z) weiter(r.bestaetigen ? '3a' : 4); } catch (e) { if (z) { z.fehler = e.message; zeichnen(); } }
}

/** Modellliste holen; bei `ziel` nimmt der Server den gespeicherten Schlüssel. */
async function modelleLaden() {
  const v = z.vorlage;
  const r = await H.api('POST', '/anbieter/modelle', { vorlage: v.kennung, url: v.url === null ? z.url.trim() : undefined,
    schluessel: z.schluessel || undefined, ziel: z.ziel || undefined, unverschluesselt: z.bestaetigt || undefined });
  if (!z) return r;
  z.warnung = r.warnung;
  if (r.bestaetigen) return r;   // http ins Internet: der Server hat noch nichts geschickt, zuerst Schritt 3a
  z.modelle = r.modelle; z.frei = r.frei_eingeben || !r.modelle.length;
  const empf = r.modelle.find((m) => m.empfohlen);
  if (!z.modell || !r.modelle.some((m) => m.id === z.modell)) z.modell = z.modell && z.frei ? z.modell : (empf ? empf.id : '');
  return r;
}

/** Bestandener Test eines vorhandenen Profils: Änderung übernehmen (kein Name-Schritt). */
async function uebernehmen() {
  const art = z.programm ? 'cli-profile' : 'profile';
  try {
    await H.api('PATCH', `/anbieter/${art}/${encodeURIComponent(z.ziel)}`, { test: z.test });
    const fertig = z.fertig;
    H.toast(t('„{name}“ ist geändert', { name: z.name }));
    dlg.close();
    if (fertig) fertig();
  } catch (e) { if (z) { z.fehler = e.message; z.schritt = 5; zeichnen(); } }
}

function schliessen() {
  if (!z) return;
  if (z.timer) clearInterval(z.timer);
  if (z.test && z.zustand && z.zustand.zustand === 'laeuft') H.api('POST', `/anbieter/test/${z.test}/abbrechen`).catch(() => {});
  z = null;
  dlg.remove(); dlg = null;
}

/* ---------------- Rahmen ---------------- */
function rahmen(titel, inhalt, aktionen) {
  dlg.replaceChildren(el('div', { class: 'an-box' },
    el('button', { type: 'button', class: 'an-x', id: 'anX', 'aria-label': t('Abbrechen und Dialog schließen'), title: t('Abbrechen'), onclick: () => dlg.close() }, '×'),
    el('h2', { id: 'anTitel' }, titel),
    el('div', { class: 'an-inhalt', 'aria-live': 'polite' }, inhalt),
    el('div', { class: 'reihe ende an-aktionen' }, aktionen)));
  if (z.gezeichnet === z.schritt) return;   // gleicher Schritt wird neu gezeichnet (Test läuft): Fokus nicht stehlen
  z.gezeichnet = z.schritt;
  const fokus = dlg.querySelector('[data-fokus]') || dlg.querySelector('.an-aktionen .primary') || dlg.querySelector('.an-aktionen button');
  if (fokus) fokus.focus();
}
const knopf = (text, onclick, optionen = {}) => el('button', {
  type: 'button', class: 'btn' + (optionen.primaer ? ' primary' : ''), onclick, id: optionen.id, disabled: optionen.aus }, text);
const abbrechenKnopf = () => knopf(t('Abbrechen'), () => dlg.close());
const fehlerBox = (text) => text ? el('p', { class: 'an-fehler', role: 'alert' }, text) : null;

function zeichnen() {
  if (!z) return;
  ({ lade: schrittLade, 1: schritt1, 2: schritt2, 3: schritt3, '3a': schritt3a, 4: schritt4, 5: schritt5, 6: schritt6, p: schrittP })[z.schritt]();
}
function weiter(schritt) { z.schritt = schritt; z.fehler = ''; zeichnen(); }

function schrittLade() {
  rahmen(z.ziel ? t('Einen Moment …') : t('Weitere Anbieter einrichten'), [el('p', { class: 'muted' }, z.fehler ? null : t('Wird geladen …')), fehlerBox(z.fehler)],
    [abbrechenKnopf()]);
}

/* ---------------- 1 Anbieter ---------------- */
function schritt1() {
  const karten = z.vorlagen.map((v) => el('button', {
    type: 'button', role: 'radio', class: 'an-karte', 'aria-checked': String(z.vorlage === v), data: { vorlage: v.kennung },
    onclick: () => { z.vorlage = v; z.programm = null; z.modelle = []; z.modell = ''; z.fehler = ''; zeichnen(); } },
  el('strong', {}, v.name), v.lokal ? el('span', { class: 'chip' }, t('läuft auf deinem Rechner')) : null));
  const eigen = z.vorlage && z.vorlage.url === null;
  const urlFeld = eigen ? el('label', { class: 'feld' }, t('Adresse des Anbieters'),
    el('input', { type: 'text', id: 'anUrl', value: z.url, placeholder: 'https://…/v1', autocomplete: 'off', spellcheck: 'false', 'data-fokus': true,
      oninput: (ev) => { z.url = ev.target.value; weiterKnopf.disabled = !gueltig(); } })) : null;
  const gueltig = () => Boolean(z.programm) || (Boolean(z.vorlage) && (!eigen || /^https?:\/\/\S+$/i.test(z.url.trim())));
  const weiterKnopf = knopf(t('Weiter'), () => { if (gueltig()) weiter(z.programm ? 'p' : 2); }, { primaer: true, aus: !gueltig(), id: 'anWeiter' });
  const programmKarten = z.programme.map((p) => el('button', {
    type: 'button', role: 'radio', class: 'an-karte', 'aria-checked': String(z.programm != null && z.programm.vorlage === p.vorlage), data: { programm: p.vorlage },
    onclick: () => { z.programm = p; z.vorlage = null; z.fehler = ''; zeichnen(); } },
  el('strong', {}, p.name), p.installiert ? el('span', { class: 'chip' }, t('gefunden')) : null));
  rahmen(t('Weitere Anbieter einrichten'), [
    el('h3', { class: 'an-gruppe' }, t('Mit API-Schlüssel')),
    el('p', {}, t('Wähle den Anbieter, bei dem du einen API-Schlüssel hast.')),
    z.vorlagen.length ? el('div', { class: 'an-karten', role: 'radiogroup', 'aria-label': t('Anbieter mit API-Schlüssel') }, karten) : el('p', { class: 'muted' }, t('Anbieter werden geladen …')),
    urlFeld,
    el('h3', { class: 'an-gruppe' }, t('Mit deinem Abo-Programm')),
    el('p', {}, t('Du hast ein Abo (ChatGPT, SuperGrok oder Mistral) und das passende Programm auf diesem Rechner? Dann nutzt genUt es, ohne API-Schlüssel.')),
    z.programme.length ? el('div', { class: 'an-karten', role: 'radiogroup', 'aria-label': t('Abo-Programm') }, programmKarten)
      : el('p', { class: 'muted' }, z.programmeFehler ? t('Die Programme konnten nicht geprüft werden.') : t('Programme werden gesucht …')),
    fehlerBox(z.fehler)], [abbrechenKnopf(), weiterKnopf]);
  const aktiv = dlg.querySelector('.an-karte[aria-checked="true"]');
  if (aktiv && !eigen) aktiv.focus();
}

/* ---------------- p Programm und Anmeldung (Abo-Programme) ---------------- */
function kopieren(text) {
  const fertig = () => H.toast(t('Befehl kopiert'));
  const nein = () => H.toast(t('Kopieren hat nicht geklappt: markiere den Befehl und drücke Strg+C'), true);
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(fertig, nein); else nein();
}
function befehlBlock(art, titel, text, hinweis) {
  return el('div', { class: 'an-befehl', data: { befehl: art } },
    el('p', {}, titel),
    el('div', { class: 'an-code-zeile' },
      el('code', { class: 'an-code' }, text),
      knopf(t('Kopieren'), () => kopieren(text), { id: `an-kopieren-${art}` })),
    hinweis ? el('p', { class: 'muted klein' }, hinweis) : null);
}
const mitLink = (text, url, linkText) => el('p', { class: 'klein' }, text, ' ', sicherLink(url, linkText));
async function neuPruefen() {
  z.pruefen = true; zeichnen();
  try {
    const r = await H.api('GET', '/anbieter/programme?neu=1');
    if (!z) return;
    z.programme = r.programme || [];
    z.programm = z.programme.find((x) => x.vorlage === z.programm.vorlage) || z.programm;
    z.fehler = '';
  } catch (e) { if (z) z.fehler = e.message; }
  if (z) { z.pruefen = false; zeichnen(); }
}
function schrittP() {
  const p = z.programm;
  const angemeldet = p.angemeldet;
  const zeile = (was, zustand, zeichen, text) => el('li', { class: 'an-punkt', data: { zeile: was, zustand } },
    el('span', { class: 'an-zeichen', 'aria-hidden': 'true' }, zeichen), el('span', { class: 'an-punkt-text' }, text), el('span'));
  const zeilen = [p.installiert
    ? zeile('programm', 'ok', '✓', p.version ? t('Programm gefunden ({version})', { version: p.version }) : t('Programm gefunden'))
    : zeile('programm', 'fehler', '✗', t('Programm nicht gefunden'))];
  if (p.installiert) {
    zeilen.push(angemeldet === 'ja' ? zeile('anmeldung', 'ok', '✓', t('Angemeldet'))
      : angemeldet === 'nein' ? zeile('anmeldung', 'fehler', '✗', t('Nicht angemeldet'))
        : zeile('anmeldung', 'offen', '?', p.anmeldung_hinweis || t('Ob du angemeldet bist, zeigt der Verbindungstest.')));
  }
  const teile = [el('ul', { class: 'an-punkte' }, zeilen)];
  if (p.problem) teile.push(el('p', { class: 'an-fehler', role: 'alert', data: { hinweis: 'problem' } }, p.problem));
  if (!p.installiert) {
    teile.push(p.befehle.installieren
      ? befehlBlock('installieren', t('So installierst du das Programm (im Terminal, genUt installiert nichts selbst):'), p.befehle.installieren, p.befehle.installieren_hinweis)
      : el('p', { class: 'an-fehler', role: 'alert', data: { hinweis: 'kein-system' } }, t('Für dein System gibt es {name} nicht.', { name: p.name })));
  }
  if ((p.installiert && angemeldet !== 'ja') || (!p.installiert && p.befehle.installieren)) {
    teile.push(befehlBlock('anmelden', p.installiert ? t('So meldest du dich an (im Terminal):') : t('Danach meldest du dich an (im Terminal):'), p.befehle.anmelden));
  }
  if (p.warnung) teile.push(el('p', { class: 'an-warnung', data: { hinweis: 'warnung' } }, p.warnung));
  const h = p.hinweise || {};
  teile.push(el('div', { class: 'an-hinweise' },
    p.agb.einstufung === 'unklar'
      ? el('p', { class: 'an-warnung', data: { hinweis: 'agb' } }, t('Bedingungen: {hinweis}', { hinweis: p.agb.hinweis }), ' ', sicherLink(p.agb.link, t('Bedingungen lesen')))
      : el('p', { class: 'klein', data: { hinweis: 'agb' } }, t('Bedingungen: {hinweis}', { hinweis: p.agb.hinweis }), ' ', sicherLink(p.agb.link, t('Bedingungen lesen'))),
    mitLink(p.alter.text, p.alter.link, t('Mehr dazu')),
    mitLink(p.training.text, p.training.link, t('Mehr dazu')),
    h.sicherheit ? el('p', { class: 'klein', data: { hinweis: 'sicherheit' } }, h.sicherheit) : null,
    h.verbrauch ? el('p', { class: 'klein', data: { hinweis: 'verbrauch' } }, h.verbrauch) : null,
    h.personen ? el('p', { class: 'klein', data: { hinweis: 'personen' } }, h.personen) : null));
  teile.push(el('details', { class: 'an-erweitert' }, el('summary', {}, t('Erweitert')),
    el('label', { class: 'feld' }, t('Modell (leer = Standard des Programms)'),
      el('input', { type: 'text', id: 'anCliModell', value: z.cliModell, autocomplete: 'off', spellcheck: 'false', maxlength: '200',
        oninput: (ev) => { z.cliModell = ev.target.value; } }))));
  teile.push(el('p', { class: 'muted' }, KOSTEN_TEST_CLI), fehlerBox(z.fehler));
  const bereit = p.installiert && angemeldet !== 'nein' && !p.problem;
  rahmen(t('{name}: Programm und Anmeldung', { name: p.name }), el('div', { class: 'an-programm' }, teile), [
    knopf(t('Zurück'), () => weiter(1)),
    knopf(z.pruefen ? t('Prüfe …') : t('Erneut prüfen'), neuPruefen, { id: 'anNeuPruefen', aus: z.pruefen }),
    knopf(t('Verbindung testen'), () => { if (bereit) testStarten(); }, { primaer: true, id: 'anTesten', aus: !bereit })]);
}

/* ---------------- 2 Kosten ---------------- */
function schritt2() {
  const v = z.vorlage;
  const texte = v.lokal
    ? [t('Alles bleibt auf deinem Rechner, es kostet nichts.')]
    : [v.url === null ? t('Jede Lernseite kostet bei diesem Anbieter etwas Geld (meist wenige Cent, bei vielen Fotos mehr). Du zahlst direkt beim Anbieter.')
      : t('Jede Lernseite kostet bei {name} etwas Geld (meist wenige Cent, bei vielen Fotos mehr). Du zahlst direkt beim Anbieter.', { name: kurzerName(v) }),
      v.hinweis];
  rahmen(t('{name}: Kosten', { name: kurzerName(v) }), [...texte.filter(Boolean).map((text) => el('p', {}, text)), el('p', { class: 'muted' }, KOSTEN_TEST)],
    [knopf(t('Zurück'), () => weiter(1)), knopf(t('Verstanden'), () => weiter(3), { primaer: true })]);
}

/* ---------------- 3 Schlüssel ---------------- */
function schritt3() {
  const v = z.vorlage;
  const optional = v.schluessel === 'optional';
  const feld = el('input', { type: 'password', id: 'anSchluessel', autocomplete: 'off', spellcheck: 'false', 'data-fokus': true,
    placeholder: z.schluessel ? t('Schlüssel ist eingegeben (zum Ändern neu eintippen)') : '', 'aria-describedby': 'anHilfe' });
  const fehlerStelle = el('div', {}, fehlerBox(z.fehler));
  const los = async () => {
    const neu = feld.value.trim();
    if (neu) z.schluessel = neu;
    feld.value = '';
    if (!z.schluessel && !optional) { fehlerStelle.replaceChildren(fehlerBox(t('Bitte gib einen Schlüssel ein'))); feld.focus(); return; }
    weiterKnopf.disabled = true; fehlerStelle.replaceChildren(el('p', { class: 'muted' }, t('Modelle werden geladen …')));
    z.bestaetigt = false;
    if (z.ziel && !/^http:/i.test(z.url)) { testStarten(); return; }   // Schlüssel tauschen: gleiches Modell, gleich testen
    const modell = z.modell;
    try {
      const r = await modelleLaden();
      if (!z) return;
      if (r.bestaetigen) weiter('3a');
      else if (z.ziel) { z.modell = modell; testStarten(); }
      else weiter(4);
    } catch (e) {
      if (!z) return;
      weiterKnopf.disabled = false; fehlerStelle.replaceChildren(fehlerBox(e.message)); feld.focus();
    }
  };
  const weiterKnopf = knopf(t('Weiter'), los, { primaer: true, id: 'anWeiter' });
  const form = el('form', { class: 'an-form', onsubmit: (ev) => { ev.preventDefault(); los(); } },
    el('label', { class: 'feld' }, optional ? t('Schlüssel (kann leer bleiben)') : t('API-Schlüssel'), feld),
    el('p', { id: 'anHilfe', class: 'muted klein' }, optional ? t('Leer lassen, wenn dein Anbieter keinen verlangt.') : t('Der Schlüssel bleibt auf diesem Rechner (Datei .env) und wird nur an den Anbieter geschickt.')),
    v.schluessel_seite ? el('p', {}, el('a', { href: v.schluessel_seite, target: '_blank', rel: 'noopener' }, t('Wo bekomme ich einen Schlüssel?'))) : null,
    fehlerStelle);
  rahmen(z.ziel ? t('{name}: neuer Schlüssel', { name: z.name }) : t('{name}: Schlüssel', { name: kurzerName(v) }), form, [z.ziel ? abbrechenKnopf() : knopf(t('Zurück'), () => weiter(2)), weiterKnopf]);
}

/* ---------------- 3a Warnung (http) ---------------- */
function schritt3a() {
  const haken = el('input', { type: 'checkbox', id: 'anTrotzdem', 'data-fokus': true, onchange: (ev) => { z.bestaetigt = ev.target.checked; weiterKnopf.disabled = !z.bestaetigt; } });
  haken.checked = z.bestaetigt;
  const fehlerStelle = el('div', {}, fehlerBox(z.fehler));
  const los = async () => {
    if (z.zielArt === 'schluessel') { testStarten(); return; }
    weiterKnopf.disabled = true; fehlerStelle.replaceChildren(el('p', { class: 'muted' }, t('Modelle werden geladen …')));
    try { await modelleLaden(); if (z) weiter(4); } catch (e) {
      if (!z) return;
      weiterKnopf.disabled = false; fehlerStelle.replaceChildren(fehlerBox(e.message));
    }
  };
  const weiterKnopf = knopf(t('Weiter'), los, { primaer: true, aus: !z.bestaetigt });
  rahmen(t('Adresse ist nicht verschlüsselt'), [
    el('p', { class: 'an-warnung' }, t('Diese Adresse ist nicht verschlüsselt (http). Dein Schlüssel könnte unterwegs mitgelesen werden.')),
    el('label', { class: 'an-haken' }, haken, ' ', t('Trotzdem verwenden')), fehlerStelle],
  [z.ziel ? abbrechenKnopf() : knopf(t('Zurück'), () => weiter(3)), weiterKnopf]);
}

/* ---------------- 4 Modell ---------------- */
function schritt4() {
  const sichtbar = () => z.modelle.filter((m) => (z.alle || !m.versteckt) && m.id.toLowerCase().includes(z.suche.trim().toLowerCase()));
  const liste = el('div', { class: 'an-liste', role: 'radiogroup', 'aria-label': t('Modell') });
  const testKnopf = knopf(t('Verbindung testen'), () => { if (z.modell.trim()) testStarten(); }, { primaer: true, id: 'anTesten', aus: !z.modell.trim() });
  const waehlen = (id) => { z.modell = id; testKnopf.disabled = !z.modell.trim(); fuellen(); };
  function fuellen() {
    const eintraege = sichtbar();
    liste.replaceChildren(...eintraege.map((m) => el('button', {
      type: 'button', role: 'radio', class: 'an-modell', 'aria-checked': String(z.modell === m.id), data: { modell: m.id }, onclick: () => waehlen(m.id) },
    el('span', { class: 'an-modell-name' }, m.id),
    m.empfohlen ? el('span', { class: 'chip ok an-empfohlen' }, t('Empfohlen')) : null,
    m.bilder === true ? el('span', { class: 'chip an-bild' }, t('kann Bilder')) : null)));
    if (!eintraege.length) liste.replaceChildren(el('p', { class: 'muted' }, t('Kein Modell gefunden.')));
  }
  const hatVersteckte = z.modelle.some((m) => m.versteckt);
  const teile = [];
  if (z.frei) {
    teile.push(el('label', { class: 'feld' }, t('Modell (so, wie es der Anbieter nennt)'),
      el('input', { type: 'text', id: 'anModellFrei', value: z.modell, autocomplete: 'off', spellcheck: 'false', 'data-fokus': true,
        oninput: (ev) => { z.modell = ev.target.value; testKnopf.disabled = !z.modell.trim(); } })));
  } else {
    teile.push(el('label', { class: 'feld' }, t('Modell suchen'),
      el('input', { type: 'text', id: 'anSuche', value: z.suche, autocomplete: 'off', spellcheck: 'false', 'data-fokus': true,
        oninput: (ev) => { z.suche = ev.target.value; fuellen(); } })));
    if (hatVersteckte) {
      const alle = el('input', { type: 'checkbox', id: 'anAlle', onchange: (ev) => { z.alle = ev.target.checked; fuellen(); } });
      alle.checked = z.alle;
      teile.push(el('label', { class: 'an-haken' }, alle, ' ' + t('Alle anzeigen (auch Modelle, die vermutlich nicht passen)')));
    }
    teile.push(liste);
    fuellen();
  }
  teile.push(fehlerBox(z.fehler));
  const form = el('form', { class: 'an-form', onsubmit: (ev) => { ev.preventDefault(); if (z.modell.trim()) testStarten(); } }, teile);
  rahmen(z.ziel ? t('{name}: Modell wechseln', { name: z.name }) : t('{name}: Modell wählen', { name: kurzerName(z.vorlage) }), form,
    [z.ziel ? abbrechenKnopf() : knopf(t('Zurück'), () => weiter(z.warnung ? '3a' : 3)), testKnopf]);
}

/* ---------------- 5 Test ---------------- */
async function testStarten() {
  const v = z.vorlage;
  z.zustand = null; z.test = null; z.fehler = '';
  z.schritt = 5; zeichnen();
  try {
    const r = await H.api('POST', '/anbieter/test', z.programm
      ? { art: 'cli', vorlage: z.programm.vorlage, modell: z.cliModell.trim(), ziel: z.ziel || undefined }
      : { vorlage: v.kennung, url: v.url === null ? z.url.trim() : undefined, modell: z.modell.trim(), schluessel: z.schluessel || undefined, ziel: z.ziel || undefined, unverschluesselt: z.bestaetigt || undefined });
    if (!z) return;
    z.test = r.test; z.start = Date.now();
    z.timer = setInterval(abfragen, 1000);
    abfragen();
  } catch (e) { if (z) { z.fehler = e.message; zeichnen(); } }
}

async function abfragen() {
  if (!z || !z.test || z.laeuft) return;
  z.laeuft = true;
  try {
    const s = await H.api('GET', `/anbieter/test/${z.test}`);
    if (!z) return;
    z.zustand = s; z.name = z.name || s.vorschlag_name;
    if (s.zustand !== 'laeuft') {
      clearInterval(z.timer); z.timer = null;
      if (s.zustand === 'bestanden') { zeichnen(); setTimeout(() => { if (z && z.schritt === 5 && z.zustand.zustand === 'bestanden') { if (z.ziel) uebernehmen(); else weiter(6); } }, 700); return; }
    }
    if (z.schritt === 5) zeichnen();
  } catch (e) {
    if (z) { clearInterval(z.timer); z.timer = null; z.fehler = e.message; zeichnen(); }
  } finally { if (z) z.laeuft = false; }
}

function schritt5() {
  const s = z.zustand;
  const zeilen = (z.programm ? PUNKTE_CLI : PUNKTE).map(([k, text], i) => {
    const p = s ? s.punkte[i] : { zustand: 'wartet', grund: null, dauer_s: null };
    const uhr = p.zustand === 'laeuft' ? `${Math.max(0, Math.round((Date.now() - z.start) / 1000))} s` : (p.dauer_s != null ? `${p.dauer_s} s` : '');
    return el('li', { class: 'an-punkt', data: { punkt: k, zustand: p.zustand } },
      el('span', { class: 'an-zeichen', 'aria-hidden': 'true' }, ZUSTAND_ZEICHEN[p.zustand] || '·'),
      el('span', { class: 'an-punkt-text' }, text, p.grund ? el('span', { class: 'an-grund' }, p.grund) : null),
      el('span', { class: 'an-uhr muted' }, uhr));
  });
  const aktionen = [];
  const ende = s && s.zustand !== 'laeuft';
  if (!ende && !z.fehler) aktionen.push(knopf(t('Abbrechen'), () => { if (z.test) H.api('POST', `/anbieter/test/${z.test}/abbrechen`).catch(() => {}); }, { id: 'anTestAbbrechen' }));
  if (ende && s.zustand !== 'bestanden' || z.fehler) {
    const zurueck = z.programm ? 'p' : (z.zielArt === 'schluessel' ? 3 : 4);
    aktionen.push(knopf(z.programm || z.zielArt === 'schluessel' ? t('Zurück') : t('Anderes Modell wählen'), () => { clearInterval(z.timer); z.timer = null; z.test = null; z.zustand = null; weiter(zurueck); }, { primaer: !z.programm && z.zielArt !== 'schluessel', id: 'anAnderes' }));
    if (z.programm) aktionen.push(knopf(t('Nochmal testen'), () => testStarten(), { primaer: true, id: 'anNochmal' }));
  }
  if (!ende && z.fehler) aktionen.unshift(abbrechenKnopf());
  const hinweis = ende && s.zustand === 'abgebrochen' ? el('p', {}, t('Der Test wurde abgebrochen.'))
    : ende && s.zustand === 'bestanden' ? el('p', { class: 'an-ok' }, t('Alles bestanden.')) : null;
  rahmen(t('Verbindung wird getestet'), [el('ul', { class: 'an-punkte' }, zeilen), hinweis, fehlerBox(z.fehler)], aktionen);
}

/* ---------------- 6 Name ---------------- */
function schritt6() {
  const slug = z.slug;
  const name = el('input', { type: 'text', id: 'anName', value: z.name, maxlength: '60', autocomplete: 'off', 'data-fokus': true,
    oninput: (ev) => { z.name = ev.target.value; } });
  const projekt = slug ? el('input', { type: 'checkbox', id: 'anFuerProjekt', onchange: (ev) => { z.fuerProjekt = ev.target.checked; } }) : null;
  if (projekt) projekt.checked = z.fuerProjekt;
  const standard = el('input', { type: 'checkbox', id: 'anFuerStandard', onchange: (ev) => { z.fuerStandard = ev.target.checked; } });
  standard.checked = z.fuerStandard;
  const fehlerStelle = el('div', {}, fehlerBox(z.fehler));
  const speichern = async () => {
    speicherKnopf.disabled = true; fehlerStelle.replaceChildren();
    try {
      const fuer = slug && z.fuerProjekt ? 'projekt' : (z.fuerStandard ? 'standard' : null);
      const r = await H.api('POST', '/anbieter/profile', { test: z.test, name: z.name.trim(), fuer, slug: fuer === 'projekt' ? slug : undefined });
      if (slug && z.fuerProjekt && z.fuerStandard) await H.api('PUT', '/ki', { standard: r.ki });
      H.toast(t('KI „{name}“ eingerichtet', { name: r.name }));
      const fertig = H.kiGeaendert;
      dlg.close();
      if (fertig) fertig();
    } catch (e) {
      if (!z) return;
      speicherKnopf.disabled = false; fehlerStelle.replaceChildren(fehlerBox(e.message)); name.focus();
    }
  };
  const speicherKnopf = knopf(t('Speichern'), speichern, { primaer: true, id: 'anSpeichern' });
  const form = el('form', { class: 'an-form', onsubmit: (ev) => { ev.preventDefault(); speichern(); } },
    el('label', { class: 'feld' }, t('Name dieser KI'), name),
    slug ? el('label', { class: 'an-haken' }, projekt, ' ' + t('Für dieses Projekt verwenden')) : null,
    el('label', { class: 'an-haken' }, standard, ' ' + t('Als Standard für neue Projekte')),
    fehlerStelle);
  rahmen(t('Fast fertig'), form, [abbrechenKnopf(), speicherKnopf]);
}

/* ---------------- Einstellungen: Weitere Anbieter verwalten (Feature 010, contracts/ui.md) ---------------- */
const PFAD = { api: 'profile', cli: 'cli-profile' };

/** Kleiner Dialog mit einem Textfeld (Umbenennen). Fehler des Servers (z. B. 409) stehen im Dialog. */
function umbenennenDialog(profil, art, nachher) {
  const d = el('dialog', { class: 'an-dlg', 'aria-labelledby': 'anUmbTitel' });
  const feld = el('input', { type: 'text', id: 'anUmbName', value: profil.name, maxlength: '60', autocomplete: 'off', 'data-fokus': true });
  const fehlerStelle = el('div');
  const speichern = async () => {
    knopfOk.disabled = true; fehlerStelle.replaceChildren();
    try {
      await H.api('PATCH', `/anbieter/${PFAD[art]}/${encodeURIComponent(profil.kennung)}`, { name: feld.value.trim() });
      d.close(); H.toast(t('Umbenannt')); nachher();
    } catch (e) { knopfOk.disabled = false; fehlerStelle.replaceChildren(fehlerBox(e.message)); feld.focus(); }
  };
  const knopfOk = el('button', { type: 'button', class: 'btn primary', id: 'anUmbSpeichern', onclick: speichern }, t('Speichern'));
  d.append(el('form', { class: 'an-box an-form', onsubmit: (ev) => { ev.preventDefault(); speichern(); } },
    el('h2', { id: 'anUmbTitel' }, t('Umbenennen')),
    el('label', { class: 'feld' }, t('Name dieser KI'), feld), fehlerStelle,
    el('div', { class: 'reihe ende' }, el('button', { type: 'button', class: 'btn', onclick: () => d.close() }, t('Abbrechen')), knopfOk)));
  d.addEventListener('close', () => d.remove());
  document.body.append(d); d.showModal(); feld.select();
}

async function loeschenFrage(profil, art, nachher) {
  const n = profil.projekte || 0;
  const html = `<p>${n === 1 ? t('1 Projekt nutzt dieses Profil. Es zeigt danach „Profil fehlt“.')
    : n ? t('{anzahl} Projekte nutzen dieses Profil. Sie zeigen danach „Profil fehlt“.', { anzahl: n }) : t('Kein Projekt nutzt dieses Profil.')}</p>
    ${art === 'api' ? `<p class="muted klein">${t('Der gespeicherte Schlüssel wird ebenfalls gelöscht.')}</p>` : ''}`;
  if (!await H.frage(t('„{name}“ löschen?', { name: profil.name }), html, t('Löschen'), true)) return;
  try {
    await H.api('DELETE', `/anbieter/${PFAD[art]}/${encodeURIComponent(profil.kennung)}`);
    H.toast(t('Gelöscht')); await nachher();
  } catch (e) { H.toast(e.message, true); }
}

function profilZeile(p, art, daten) {
  const bereit = p.bereit;
  const zustand = bereit ? t('✓ bereit') : (art === 'cli' ? t('Programm fehlt') : t('kein Schlüssel'));
  const an = (daten.angeheftet || []).includes(p.ki);
  const nurEine = (daten.angeheftet || []).length === 1 && an;
  const zeile = el('li', { class: 'an-profil', data: { profil: p.ki } });
  const haken = el('input', { type: 'checkbox', role: 'switch', 'data-pin': p.ki, onchange: async () => {
    try { await daten.anheften(p.ki, haken.checked); await daten.neuZeichnen(`[data-pin="${p.ki}"]`); } catch (e) { haken.checked = !haken.checked; H.toast(e.message, true); }
  } });
  haken.checked = an; haken.disabled = nurEine;
  const nachher = () => daten.neuZeichnen(`[data-profil="${p.ki}"] button`);
  const aktion = (text, fn, aktionName) => el('button', { type: 'button', class: 'btn klein', 'data-aktion': aktionName, onclick: fn }, text);
  const knoepfe = [aktion(t('Umbenennen'), () => umbenennenDialog(p, art, nachher), 'umbenennen')];
  if (art === 'api') {
    knoepfe.push(aktion(t('Schlüssel tauschen'), () => oeffnen({ ziel: true, art: 'schluessel', profil: p, fertig: nachher }), 'schluessel'));
    knoepfe.push(aktion(t('Modell wechseln'), () => oeffnen({ ziel: true, art: 'modell', profil: p, fertig: nachher }), 'modell'));
  } else {
    knoepfe.push(aktion(t('Erneut testen / Modell wechseln'), () => oeffnen({ ziel: true, art: 'programm', profil: p, fertig: nachher }), 'programm'));
  }
  knoepfe.push(aktion(t('Löschen'), () => loeschenFrage(p, art, nachher), 'loeschen'));
  zeile.append(
    el('div', { class: 'an-profil-kopf' }, el('strong', {}, p.name), el('span', { class: 'chip' + (bereit ? ' ok' : '') }, zustand),
      art === 'cli' ? el('span', { class: 'chip' }, t('Abo')) : null),
    el('p', { class: 'muted klein an-profil-info' },
      [art === 'cli' ? (p.vorlage) : p.vorlage, p.modell || t('Standard'), art === 'api' ? p.maske : null].filter(Boolean).join(' · ')),
    el('p', { class: 'klein an-profil-benutzt' }, p.projekte === 1 ? t('Wird von 1 Projekt benutzt') : t('Wird von {anzahl} Projekten benutzt', { anzahl: p.projekte || 0 })),
    el('label', { class: 'einst-haken' }, haken, ' ' + t('In der KI-Auswahl zeigen')),
    el('div', { class: 'reihe an-profil-aktionen' }, knoepfe));
  return zeile;
}

async function verwaltungZeichnen(element, daten) {
  let liste;
  try { liste = await H.api('GET', '/anbieter/profile'); } catch (e) { element.replaceChildren(fehlerBox(e.message)); return; }
  const api = liste.api_profile || [], cli = liste.cli_profile || [];
  const abschnitt = el('section', { class: 'karte an-verwaltung', 'aria-labelledby': 'anVerwTitel' }, el('h2', { id: 'anVerwTitel', class: 'einst-titel' }, t('Weitere Anbieter')));
  if (!api.length && !cli.length) {
    abschnitt.append(H.leer({ titel: t('Noch keine weiteren Anbieter'), text: t('Hast du einen API-Schlüssel oder ein Abo-Programm (Codex, Grok, Vibe)? Richte es hier ein, dann kannst du es in der KI-Auswahl wählen.') }));
  } else {
    abschnitt.append(el('ul', { class: 'an-profile' },
      api.map((p) => profilZeile(p, 'api', daten)), cli.map((p) => profilZeile(p, 'cli', daten))));
  }
  abschnitt.append(el('div', { class: 'reihe' }, el('button', { type: 'button', class: 'btn primary', id: 'anNeu',
    onclick: () => oeffnen({ ziel: null }) }, t('+ Neue KI einrichten'))));
  element.replaceChildren(abschnitt);
}

/* ---------------- Start des Moduls ---------------- */
export function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-anbieter]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/anbieter.css'; l.dataset.anbieter = '1';
    document.head.appendChild(l);
  }
  H.apiEinrichten(() => oeffnen());
  H.bereich('einstellungen-ki', verwaltungZeichnen);
}
