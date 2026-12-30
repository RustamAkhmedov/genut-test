// Fortschrittsanzeige für laufende Vorgänge (Feature 008). ES-Modul, kein Build.
// Alle Texte aus Ereignissen laufen über textContent (Constitution VI); nur `optionen.zusammenfassung`
// liefert fertiges HTML der aufrufenden Stelle (dort ist alles bereits mit esc() gebaut).
import { t, zahl } from './sprache.js?v=20';

const LEBEN_STILL_S = 15;
let helfer = { frage: null, toast: null };

/** Gibt dem Modul `frage` und `toast` aus app.js (werden dort nicht exportiert). */
export function vorgangHelfer(h) { helfer = { ...helfer, ...h }; }

const el = (tag, attr = {}, text) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) { if (v !== undefined && v !== null) e.setAttribute(k, v); }
  if (text !== undefined) e.textContent = text;
  return e;
};

export const uhr = (s) => {
  s = Math.max(0, Math.floor(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** „Verbrauch: 20.000 Eingabe-Token, 9.800 Ausgabe-Token (2 Anfragen)“; fehlende Zahlen entfallen, ohne Verbrauch keine Zeile. */
export function verbrauchText(v) {
  if (!v) return '';
  const gueltig = (n) => (typeof n === 'number' && Number.isFinite(n) ? n : null);
  const ein = gueltig(v.eingabe), aus = gueltig(v.ausgabe), n = gueltig(v.aufrufe);
  if (!ein && !aus) return '';   // auch 0 und 0: der Vorgang brauchte keine KI
  const teile = [];
  if (ein !== null) teile.push(t('{anzahl} Eingabe-Token', { anzahl: zahl(ein) }));
  if (aus !== null) teile.push(t('{anzahl} Ausgabe-Token', { anzahl: zahl(aus) }));
  const token = teile.join(', ');
  if (!n) return t('Verbrauch: {token}', { token });
  return n === 1 ? t('Verbrauch: {token} (1 Anfrage)', { token }) : t('Verbrauch: {token} ({anzahl} Anfragen)', { token, anzahl: n });
}

const MARKE = { fertig: '✓ ', fehler: '✗ ', abgebrochen: '– ', uebersprungen: '↷ ' };

/** Prozent aus den Gewichten: fertige und übersprungene Schritte zählen voll. */
export function prozentAus(schritte) {
  const summe = schritte.reduce((a, s) => a + (s.gewicht || 0), 0);
  if (!summe) return 0;
  const fertig = schritte.filter((s) => s.zustand === 'fertig' || s.zustand === 'uebersprungen')
    .reduce((a, s) => a + (s.gewicht || 0), 0);
  return Math.round(fertig / summe * 100);
}

/** Vorgänge mit offener Fortschrittsanzeige (die Kopfzeile meldet deren Ende nicht noch einmal). */
const offene = new Set();

/** Stopp-Funktionen der offenen Anzeigen und die Kopfzeilen-Abfrage: `alleStoppen()` beendet jede Verbindung zum Server
 *  (Feature 011: Nach dem Start der Deinstallation läuft kein Server mehr, es dürfen keine Fehler erscheinen). */
const stopper = new Set();
let kopfTimer = null, gestoppt = false;
export function alleStoppen() {
  gestoppt = true;
  clearTimeout(kopfTimer);
  for (const stopp of [...stopper]) stopp();
  stopper.clear();
}

export function vorgangZeigen(ziel, jobId, optionen = {}) {
  const hilfFrage = optionen.frage || helfer.frage;
  const hilfToast = optionen.toast || helfer.toast || (() => {});
  return new Promise((resolve0) => {
    offene.add(jobId);
    kopfJetzt();
    const resolve = (e) => { offene.delete(jobId); stopper.delete(stopp); gemeldetMerken(jobId); kopfJetzt(); resolve0(e); };
    // ---- Zustand (wird bei jedem „hallo“ neu aufgebaut, weil der Server alles erneut abspielt) ----
    let s;
    const leer = () => ({ schritte: [], leben: null, tBasis: 0, lokalBasis: performance.now(), ende: null, protokoll: '' });
    s = leer();
    let es = null, neuversuch = null, zeitgeber = null, beendet = false, abbruchGewuenscht = false;
    function stopp() {
      beendet = true;
      if (es) es.close();
      clearTimeout(neuversuch); clearInterval(zeitgeber);
    }
    stopper.add(stopp);

    // ---- DOM ----
    const wurzel = el('section', { class: 'vorgang', 'data-zustand': 'laeuft', 'aria-live': 'polite' });
    const balken = el('div', { class: 'vg-balken', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': '0' });
    const fuell = el('span'); fuell.style.width = '0%'; balken.append(fuell);
    const verbindung = el('div', { class: 'vg-verbindung', hidden: '' }, t('Verbindung zu genUt unterbrochen …'));
    const liste = el('ol', { class: 'vg-schritte' });
    const lang = el('div', { class: 'vg-lang', hidden: '' }, t('Das dauert länger als üblich. Weiter warten oder abbrechen?') + ' ');
    const weiter = el('button', { class: 'btn klein vg-weiter', type: 'button' }, t('Weiter warten'));
    const abbrLang = el('button', { class: 'btn klein vg-abbrechen-lang', type: 'button' }, t('Abbrechen'));
    lang.append(weiter, abbrLang);
    const endeBox = el('div', { class: 'vg-ende', hidden: '' });
    const knoepfe = el('div', { class: 'vg-knoepfe' });
    const abbrechen = el('button', { class: 'btn vg-abbrechen', type: 'button' }, t('Abbrechen'));
    const kopieren = el('a', { href: '#', class: 'vg-details-kopieren', hidden: '' }, t('Technische Details kopieren'));
    knoepfe.append(abbrechen, kopieren);
    wurzel.append(balken, verbindung, liste, lang, endeBox, knoepfe);
    ziel.replaceChildren(wurzel);
    ziel.hidden = false;

    const jetzt = () => s.tBasis + (performance.now() - s.lokalBasis) / 1000;
    const laufend = () => s.schritte.findIndex((x) => x.zustand === 'laeuft');

    // ---- Zeichnen ----
    function zeichnen() {
      const p = s.ende && s.ende.typ === 'fertig' ? 100 : prozentAus(s.schritte);
      fuell.style.width = p + '%';
      balken.classList.toggle('unbestimmt', p === 0 && !s.ende);   // ein einziger langer Schritt: Bewegung statt leerem Balken
      balken.setAttribute('aria-valuenow', String(p));
      if (!s.schritte.length) {
        liste.replaceChildren(el('li', { 'data-zustand': 'laeuft' }, t('Wird gestartet …')));
      } else {
        liste.replaceChildren(...s.schritte.map(schrittZeile));
      }
      uhrenAktualisieren();
    }
    function schrittZeile(x) {
      const li = el('li', { 'data-zustand': x.zustand });
      li.append(document.createTextNode((MARKE[x.zustand] || '') + x.text + ' '));
      li.append(el('span', { class: 'vg-zeit' }));
      if (x.zustand === 'laeuft') li.append(el('div', { class: 'vg-leben', hidden: '' }));
      if (x.details.length) {
        const ul = el('ul', { class: 'vg-details' });
        for (const d of x.details) ul.append(el('li', { 'data-art': d.art || 'info' }, d.text));
        li.append(ul);
      }
      x.li = li;
      return li;
    }
    /** Uhren, Lebenszeichen und „dauert länger“ – jede Sekunde. */
    function uhrenAktualisieren() {
      const n = jetzt();
      for (const x of s.schritte) {
        if (!x.li) continue;
        const z = x.li.querySelector('.vg-zeit');
        if (x.zustand === 'laeuft' && x.start != null) z.textContent = uhr(n - x.start);
        else if (x.start != null && x.ende != null) z.textContent = uhr(x.ende - x.start);
        else z.textContent = '';
      }
      const i = laufend();
      const x = i >= 0 ? s.schritte[i] : null;
      if (x && x.li) {
        const lb = x.li.querySelector('.vg-leben');
        if (lb) {
          if (s.leben && s.leben.t >= x.start) {
            const alt = n - s.leben.t;
            const still = alt > LEBEN_STILL_S;
            lb.hidden = false;
            lb.classList.toggle('vg-still', still);
            lb.textContent = still ? t('Keine Rückmeldung seit {sekunden} s', { sekunden: Math.floor(alt) })
              : t('{text} (vor {sekunden} s geprüft)', { text: s.leben.text || t('KI arbeitet'), sekunden: Math.floor(alt) });
          } else lb.hidden = true;
        }
      }
      const gewaehlt = x && sessionStorage.getItem(`vg-weiter:${jobId}:${i}`);
      lang.hidden = !(x && !s.ende && x.lang_nach_s && x.start != null && n - x.start > x.lang_nach_s && !gewaehlt);
    }

    // ---- Ereignisse ----
    function verarbeiten(e) {
      switch (e.typ) {
        case 'hallo':
          s = { ...leer(), tBasis: e.t_jetzt || 0 };
          break;
        case 'plan':
          s.schritte = (e.schritte || []).map((x) => ({
            text: x.text, gewicht: x.gewicht || 1, lang_nach_s: x.lang_nach_s, zustand: 'kommend',
            start: null, ende: null, details: [], li: null,
          }));
          break;
        case 'schritt': {
          const x = s.schritte[e.nr]; if (!x) break;
          x.zustand = e.zustand;
          if (e.zustand === 'laeuft') x.start = e.t; else x.ende = e.t;
          break;
        }
        case 'detail': {
          const x = s.schritte[e.nr]; if (x) x.details.push({ text: e.text, art: e.art });
          break;
        }
        case 'lebenszeichen': s.leben = { t: e.t, text: e.text }; break;
        case 'fertig': case 'fehler': case 'abgebrochen': ende(e); return;
        default: break;   // log, pruefung, verbrauch: nicht sichtbar (SC-001)
      }
      if (e.typ !== 'lebenszeichen') zeichnen(); else uhrenAktualisieren();
    }

    function ende(e) {
      beendet = true; s.ende = e;
      if (es) es.close();
      clearTimeout(neuversuch); clearInterval(zeitgeber);
      verbindung.hidden = true; lang.hidden = true; abbrechen.hidden = true;
      wurzel.dataset.zustand = e.typ === 'fertig' ? 'fertig' : e.typ === 'fehler' ? 'fehler' : 'abgebrochen';
      zeichnen();
      endeBox.replaceChildren(); endeBox.hidden = false;
      if (e.typ === 'fertig') {
        let html = null;
        try { html = optionen.zusammenfassung ? optionen.zusammenfassung(e.ergebnis, e) : null; } catch (err) { html = null; }
        if (html) { const d = el('div', { class: 'vg-zusammenfassung' }); d.innerHTML = html; endeBox.append(d); }
        else endeBox.append(el('div', { class: 'vg-zusammenfassung' }, e.text || t('Fertig')));
        const v = verbrauchText(e.verbrauch);
        if (v) endeBox.append(el('p', { class: 'vg-verbrauch' }, v));
      } else if (e.typ === 'abgebrochen') {
        endeBox.append(el('strong', {}, t('Abgebrochen')));
        if (e.erhalten) endeBox.append(el('div', { class: 'vg-erhalten' }, e.erhalten));
      } else {
        endeBox.append(el('strong', { class: 'vg-titel' }, e.titel || e.text || t('Der Vorgang ist fehlgeschlagen.')));
        if (e.tipp) endeBox.append(el('div', { class: 'vg-tipp' }, e.tipp));
      }
      // Protokoll vorladen, damit das Kopieren synchron im Klick geschehen kann
      fetch(`/api/jobs/${jobId}/protokoll`).then((r) => (r.ok ? r.text() : '')).then((text) => { s.protokoll = text; }).catch(() => {});
      kopieren.hidden = false;
      kopieren.textContent = e.typ === 'fehler' ? t('Technische Details kopieren') : t('Technische Details');
      kopieren.classList.toggle('klein', e.typ !== 'fehler');
      resolve(e);
    }

    // ---- Verbindung ----
    async function verbinden() {
      if (beendet || gestoppt) return;
      es = new EventSource(`/api/jobs/${jobId}/events`);
      es.onopen = () => { verbindung.hidden = true; };
      es.onmessage = (m) => {
        let e; try { e = JSON.parse(m.data); } catch (err) { return; }
        verbindung.hidden = true;
        verarbeiten(e);
      };
      es.onerror = async () => {
        if (beendet) return;
        es.close();
        let weg = false;
        try { weg = (await fetch(`/api/jobs/${jobId}/protokoll`)).status === 404; } catch (err) { weg = false; }
        if (beendet) return;
        if (weg) {
          const k = s.schritte.findIndex((x) => x.zustand === 'laeuft');
          if (k >= 0) s.schritte[k].zustand = 'fehler';
          ende({ typ: 'fehler', fehler_art: 'neustart', titel: t('Der Vorgang wurde durch einen Neustart von genUt unterbrochen.'),
            tipp: t('Starte ihn bitte noch einmal.'), text: t('Der Vorgang wurde durch einen Neustart von genUt unterbrochen.') });
          return;
        }
        verbindung.hidden = false;
        neuversuch = setTimeout(verbinden, 2000);
      };
    }

    // ---- Bedienung ----
    async function abbruchSenden() {
      abbrechen.disabled = true; abbrechen.textContent = t('Wird abgebrochen …'); abbrLang.disabled = true;
      abbruchGewuenscht = true;
      try { await fetch(`/api/jobs/${jobId}/abbrechen`, { method: 'POST', headers: { 'X-Genut': '1' } }); } catch (err) { /* Strom meldet das Ende */ }
    }
    async function abbruchFragen() {
      if (abbruchGewuenscht || beendet) return;
      if (optionen.rueckfrage && hilfFrage) {
        const ja = await hilfFrage(t('Wirklich abbrechen?'), t('Das bisher Erzeugte wird verworfen.'), t('Ja, abbrechen'), true, t('Weiterlaufen lassen'));
        if (!ja) return;
      }
      abbruchSenden();
    }
    abbrechen.onclick = abbruchFragen;
    abbrLang.onclick = abbruchFragen;
    weiter.onclick = () => {
      const i = laufend();
      if (i >= 0) sessionStorage.setItem(`vg-weiter:${jobId}:${i}`, '1');
      lang.hidden = true;
    };
    kopieren.onclick = (ev) => {
      ev.preventDefault();
      const text = s.protokoll || '';
      let ok = false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).catch(() => {}); ok = true; }
      } catch (err) { ok = false; }
      if (!ok) {
        const ta = el('textarea', { 'aria-hidden': 'true', tabindex: '-1' });
        ta.value = text; ta.style.cssText = 'position:fixed;opacity:0;left:-9999px';
        document.body.append(ta); ta.select();
        try { document.execCommand('copy'); } catch (err) { /* nichts */ }
        ta.remove();
      }
      hilfToast(t('Technische Details kopiert'));
    };

    zeichnen();
    zeitgeber = setInterval(() => { if (!wurzel.isConnected) { stopp(); stopper.delete(stopp); return; } uhrenAktualisieren(); }, 1000);
    verbinden();
  });
}

// ---- Kopfzeile: laufende Vorgänge anderer Projekte, Ende-Meldung (contracts/ui.md „Kopfzeile“) ----
const MELDUNG = {
  transkribieren: [t('Fotos gelesen'), t('Fehler beim Lesen der Fotos')],
  generieren: [t('Lernseite fertig'), t('Fehler beim Generieren')],
  ergaenzen: [t('Ergänzungen fertig'), t('Fehler beim Ergänzen')],
  block_neu: [t('Element neu erzeugt'), t('Fehler beim Neu-Erzeugen')],
  pruefen_bauen: [t('Geprüft und gebaut'), t('Fehler beim Prüfen')],
  sicherung: [t('Sicherung fertig'), t('Fehler bei der Sicherung')],
};
const GEMELDET = 'vg-gemeldet';

function gemeldetLesen() {
  try { const l = JSON.parse(sessionStorage.getItem(GEMELDET)); return Array.isArray(l) ? l : null; } catch (err) { return null; }
}
function gemeldetMerken(id) {
  const l = gemeldetLesen() || [];
  if (!l.includes(id)) { l.push(id); sessionStorage.setItem(GEMELDET, JSON.stringify(l.slice(-100))); }
}
const aktuellerSlug = () => {
  const teile = location.hash.replace(/^#\/?/, '').split('/');
  try { return teile[0] === 'p' && teile[1] ? decodeURIComponent(teile[1]) : null; } catch (e) { return null; }
};

let letzteListe = [];
function kopfZeichnen() {
  const k = document.querySelector('.vg-kopf'); if (!k) return;
  const slug = aktuellerSlug();
  const laufende = letzteListe.filter((j) => j.zustand === 'laeuft' && (j.slug === null || j.slug !== slug));   // ohne Projekt: immer zeigen (011)
  k.replaceChildren();
  laufende.forEach((j, i) => {
    if (i) k.append(document.createTextNode(' · '));
    const ziel = j.slug ? `#/p/${encodeURIComponent(j.slug)}` : '#/einstellungen/daten';   // ohne Projekt: Sicherung (011)
    k.append(el('a', { href: ziel }, `⏳ ${j.name || j.slug || t('Vorgang')} ${t('{prozent} %', { prozent: j.prozent || 0 })}`));
  });
  k.hidden = !laufende.length;
}

function endeMelden(liste) {
  const bekannt = gemeldetLesen();
  const erstes = bekannt === null;
  const gemeldet = bekannt || [];
  for (const j of liste) {
    if (j.zustand === 'laeuft' || (j.vor_s ?? 0) >= 600 || gemeldet.includes(j.id)) continue;
    if (offene.has(j.id)) continue;   // die offene Fortschrittsanzeige zeigt das Ende selbst
    gemeldetMerken(j.id);
    if (erstes) continue;
    const [ok, fehler] = MELDUNG[j.art] || [t('Vorgang fertig'), t('Fehler beim Vorgang')];
    const name = j.name || j.slug || t('Vorgang');
    if (j.zustand === 'fertig') (helfer.toast || (() => {}))(`${name}: ${ok}`);
    else if (j.zustand === 'abgebrochen') (helfer.toast || (() => {}))(t('{name}: abgebrochen', { name }));
    else (helfer.toast || (() => {}))(`${name}: ${fehler}`, true);
  }
  if (erstes && gemeldetLesen() === null) sessionStorage.setItem(GEMELDET, '[]');
}

/** Anzahl der laufenden Vorgänge, aus derselben Liste wie die Kopfzeile (Rückfrage beim Schließen, Feature 013). */
export const laufendeVorgaenge = () => (gestoppt ? 0 : letzteListe.filter((j) => j.zustand === 'laeuft').length);

/** Sofort nachfragen statt erst nach bis zu 15 s: Gerade hat ein Vorgang begonnen oder geendet. */
function kopfJetzt() { clearTimeout(kopfTimer); kopfAbfragen(); }

let kopfRunde = 0;   // nur die neueste Abfrage zählt und plant die nächste
async function kopfAbfragen() {
  if (gestoppt) return;
  const runde = ++kopfRunde;
  let wartezeit = 15000;
  try {
    const r = await fetch('/api/jobs');
    if (r.ok) {
      const liste = await r.json();
      if (runde !== kopfRunde) return;
      if (Array.isArray(liste)) {
        letzteListe = liste;
        kopfZeichnen();
        endeMelden(liste);
        if (liste.length) wartezeit = 3000;
      }
    }
  } catch (err) { /* nächster Versuch */ }
  if (!gestoppt && runde === kopfRunde) kopfTimer = setTimeout(kopfAbfragen, wartezeit);
}

if (typeof document !== 'undefined') {
  window.addEventListener('hashchange', kopfZeichnen);
  kopfAbfragen();
}
