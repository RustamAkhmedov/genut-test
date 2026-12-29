// Live-Fragen und „Wo hakt die Klasse?“ (Feature 016): auswählen, live auswerten, gespeicherte Auswertungen, neue Übungen.
// Fragen kommen fertig gerendert vom Server (genut/funktionen/lernraum/fragen.py, HTML darin ist schon Text), alles andere
// geht über textContent.
import { T } from './lernraum_texte.js';
import { datum, vergleiche } from '../sprache.js?v=18';

const MAX_FRAGEN = 30;
let H, el, knopf, raum;   // raum: { laeuft(), auffrischen() } aus lernraum.js

export function fragenStart(helfer) { ({ H, el, knopf, raum } = helfer); }

const buchstabe = (i) => String.fromCharCode(65 + i);
const optionName = (f, i) => (f?.art === 'wahrfalsch' ? [T.wahr, T.falsch][i] : buchstabe(i));

function gerendert(tag, klasse, html) {
  const e = el(tag, klasse);
  e.innerHTML = html;
  e.querySelectorAll('a').forEach((a) => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  return e;
}
/** Zeichenvorrat der Formeln: Die Fragen verweisen nur darauf, er muss auf der Seite stehen (R9). Ohne die ID, die auch
 *  das MathJax der App für seinen eigenen Vorrat benutzt. */
function vorrat(html) {
  const z = gerendert('div', null, html || '');
  z.hidden = true;
  z.querySelector('#MJX-SVG-global-cache')?.removeAttribute('id');
  return z;
}

/* ---------------- Liste der Fragen mit Zahlen ---------------- */

/** Zeigt ein Paket und füllt danach nur noch die Zahlen nach: Aufgeklapptes und der Fokus bleiben. */
class Liste {
  /** `neu(frageId)`: Knopf „Neue Erklärung und Übungen“, `null` = ohne (Beamer). */
  constructor(neu) {
    this.neu = neu;
    this.ol = el('ol', 'lr-hakt');
    this.zeilen = new Map();
  }

  /** `texte`: Frage → fertiger Text (fehlt er, gibt es die Frage nicht mehr). `loesung`: richtige Antwort und Verteilung zeigen. */
  fuellen(summen, texte, loesung) {
    const reihenfolge = summen.map((z) => {
      const art = `${z.id}|${loesung}`;
      let li = this.zeilen.get(z.id);
      if (li?.dataset.art !== art) {
        li = this.zeile(z, texte[z.id], loesung);
        li.dataset.art = art;
        this.zeilen.set(z.id, li);
      }
      this.zahlen(li, z, texte[z.id], loesung);
      return li;
    });
    if (reihenfolge.some((li, i) => this.ol.children[i] !== li) || this.ol.children.length !== reihenfolge.length) {
      this.ol.replaceChildren(...reihenfolge);
    }
  }

  zeile(z, f, loesung) {
    const li = el('li'), kopf = el('div', 'lr-hakt-kopf');
    kopf.append(f ? gerendert('span', 'eyebrow', f.thema_html) : el('span', 'eyebrow'), el('span', 'lr-hakt-zahl'));
    li.append(kopf, f ? gerendert('div', 'lr-prosa lr-hakt-frage', f.frage_html) : el('p', 'muted', T.frageWeg));
    const opt = el('ul', 'lr-verteilung');
    z.antworten.forEach((_, i) => {
      const o = el('li'), balken = el('span', 'lr-balken');
      balken.setAttribute('aria-hidden', 'true');
      balken.append(el('i'));
      const text = f?.art === 'mc' ? gerendert('div', 'lr-prosa', f.optionen_html[i]) : el('div', null, f ? optionName(f, i) : '');
      o.append(el('span', 'lr-buchstabe', f?.art === 'wahrfalsch' ? '' : buchstabe(i)), text, el('span', 'lr-merke'), balken, el('span', 'lr-anzahl'));
      if (loesung && i === z.richtig) o.classList.add('richtig');
      opt.append(o);
    });
    li.append(opt);
    if (loesung && f) {
      const d = el('details'), s = el('summary', null, T.erklaerung);
      d.append(s, gerendert('div', 'lr-prosa', f.erklaerung_html));
      const r = el('div', 'lr-hakt-fuss');
      r.append(d);
      if (this.neu) r.append(knopf(T.neueErklaerung, () => this.neu(z.id), 'klein lr-neu'));
      li.append(r);
    }
    return li;
  }

  zahlen(li, z, f, loesung) {
    li.querySelector('.lr-hakt-zahl').replaceChildren(...(z.anzahl
      ? [el('strong', null, T.falschAnteil(z.falsch)), ` ${T.vonAntworten(z.anzahl)}`] : [T.keineAntwort]));
    li.classList.toggle('schwer', z.anzahl > 0 && z.falsch >= 50);
    [...li.querySelectorAll('.lr-verteilung>li')].forEach((o, i) => {
      const anteil = z.anzahl ? Math.round(100 * z.antworten[i] / z.anzahl) : 0;
      o.querySelector('.lr-balken').hidden = !loesung;
      o.querySelector('.lr-balken i').style.width = `${anteil}%`;
      o.querySelector('.lr-anzahl').textContent = loesung ? String(z.antworten[i]) : '';
      const haeufig = loesung && i === z.haeufigste_falsche;
      o.classList.toggle('haeufig', haeufig);
      o.querySelector('.lr-merke').textContent = loesung && i === z.richtig ? T.richtig : haeufig ? T.haeufigFalsch : '';
    });
    const neu = li.querySelector('.lr-neu');
    if (neu) neu.hidden = !z.falsch;
  }
}

/* ---------------- Im laufenden Raum ---------------- */
let live = null;        // { paket, liste, inhalt }
let gross = null;       // Beamer-Ansicht, solange sie offen ist

/** Fortschritt von „Neue Erklärung und Übungen“: ein Element für alle Seiten, damit er beim Blättern bleibt. */
const auftrag = { box: null, laeuft: false };
function auftragBox() {
  if (!auftrag.box) { auftrag.box = el('div', 'lr-auftrag'); auftrag.box.setAttribute('aria-live', 'polite'); }
  return auftrag.box;
}

export function fragenBlock() {
  live = null;
  const b = el('section', 'block lr-fragen');
  b.append(el('h2', null, T.fragen), el('div', 'lr-fragen-inhalt'), auftragBox());
  return b;
}

export function fragenFuellen(ziel, S, d) {
  const ort = ziel.querySelector('.lr-fragen-inhalt'), p = S.paket;
  if (!p) {
    if ('paket' in d) { live = null; ziel.querySelector('.lr-fragen h2').textContent = T.fragen; ort.replaceChildren(el('p', 'lr-text', T.fragenText), auswahlBauen()); }
    return;
  }
  if (live?.paket !== p.id || live.zustand !== p.zustand) {
    const liste = live?.paket === p.id ? live.liste : new Liste((frage) => neueErklaerung(p.auswertung, p.nummer, frage));
    live = { paket: p.id, zustand: p.zustand, liste, texte: Object.fromEntries(p.fragen.map((f) => [f.id, f])) };
    ziel.querySelector('.lr-fragen h2').textContent = T.wohakt;
    ort.replaceChildren(vorrat(p.zeichen), liveKopf(p), el('p', 'hinweis-box lr-wenige'), liste.ol);
  }
  const s = S.summen;
  if (s?.paket !== p.id) return;
  ort.querySelector('.lr-geantwortet').textContent = T.geantwortet(s.teilnehmer);
  wenigeZeigen(ort.querySelector('.lr-wenige'), s);
  live.liste.fuellen(s.fragen, live.texte, true);
  grossFuellen(p, s);
}

function wenigeZeigen(e, s) {
  e.hidden = !s.wenige || !s.teilnehmer;
  if (e.textContent !== T.wenige) e.textContent = T.wenige;
}

function liveKopf(p) {
  const k = el('div', 'lr-fragen-kopf'), offen = p.zustand === 'offen';
  const links = el('div', 'lr-name');
  links.append(el('strong', null, p.titel), ' ', el('span', `chip ${offen ? 'ok' : ''}`, offen ? T.offen : T.geschlossen), el('span', 'klein muted lr-geantwortet'));
  const r = el('div', 'reihe');
  r.append(knopf(T.gross, grossZeigen));
  if (offen) {
    r.append(knopf(T.fragenSchliessen, async () => { await H.api('POST', `/lernraum/pakete/${p.id}/schliessen`); await raum.auffrischen(); }, 'primary'));
    k.append(links, r);
    return k;
  }
  r.append(knopf(T.nochmalStellen, () => stellen(p.slug, p.fragen.map((f) => f.id))));
  k.append(links, r, auswahlBauen());
  return k;
}

async function stellen(slug, fragen) {
  await H.api('POST', '/lernraum/pakete', { slug, fragen });
  H.toast(T.gestellt);
  await raum.auffrischen();
}

/** Für den Beamer. Solange die Fragen offen sind, ohne Lösung und Verteilung: Sonst schreibt die Klasse ab. */
function grossZeigen() {
  const d = el('dialog', 'lr-gross-fragen'), kopf = el('div', 'lr-gross-kopf');
  const zu = el('button', 'btn', T.schliessen);
  zu.type = 'button';
  zu.addEventListener('click', () => d.close());
  kopf.append(el('h2', null, T.wohakt), el('span', 'lr-geantwortet'), zu);
  gross = { d, liste: new Liste(null), zuletzt: null };
  d.append(kopf, el('p', 'muted lr-gross-hinweis', T.loesungSpaeter), gross.liste.ol);
  d.addEventListener('close', () => { d.remove(); gross = null; });
  document.body.append(d);
  d.showModal();
  if (letzteLive) grossFuellen(...letzteLive);
}
let letzteLive = null;
function grossFuellen(p, s) {
  letzteLive = [p, s];
  if (!gross) return;
  if (gross.zuletzt !== p.id) { gross.zuletzt = p.id; gross.liste.zeilen.clear(); }
  const zu = p.zustand !== 'offen';
  gross.d.querySelector('.lr-geantwortet').textContent = T.geantwortet(s.teilnehmer);
  gross.d.querySelector('.lr-gross-hinweis').hidden = zu;
  gross.liste.fuellen(s.fragen, Object.fromEntries(p.fragen.map((f) => [f.id, f])), zu);
}

/* ---------------- Fragen auswählen ---------------- */
function auswahlBauen() {
  const w = el('div', 'lr-projekt'), wahl = el('select');
  wahl.setAttribute('aria-label', T.projektWaehlen);
  wahl.append(el('option', null, T.keinQuiz));
  wahl.disabled = true;
  const los = knopf(T.fragenWaehlen, () => waehlen(wahl.value));
  los.disabled = true;
  H.api('GET', '/projekte').then((alle) => {
    const mit = alle.filter((p) => p.zahlen?.quiz).sort((a, b) => vergleiche(a.name, b.name));
    if (!mit.length) return;
    wahl.replaceChildren(...mit.map((p) => { const o = el('option', null, p.name); o.value = p.slug; return o; }));
    wahl.disabled = los.disabled = false;
  }).catch((e) => H.toast(e.message, true));
  w.append(wahl, los);
  return w;
}

async function waehlen(slug) {
  const { titel, zeichen, fragen, freigegeben } = await H.api('GET', `/lernraum/fragen/${encodeURIComponent(slug)}`);
  if (!fragen.length) throw new Error('keine_fragen');
  const d = el('dialog', 'schule lr-wahl'), box = el('form', 'schule-box'), inhalt = el('div', 'schule-inhalt'), fuss = el('div', 'schule-fuss');
  const h = el('h2', null, T.wahlTitel(titel));
  h.id = 'lrWahlTitel'; d.setAttribute('aria-labelledby', h.id);
  inhalt.append(vorrat(zeichen), h);
  if (freigegeben) inhalt.append(el('p', 'hinweis-box', T.schonFrei));
  const themen = new Map();
  for (const f of fragen) themen.set(f.thema_id, [...(themen.get(f.thema_id) || []), f]);
  for (const liste of themen.values()) {
    const fs = el('fieldset'), lg = el('legend');
    const alle = el('button', 'btn klein leise', T.alle);
    alle.type = 'button';
    alle.addEventListener('click', () => {
      const felder = [...fs.querySelectorAll('input')], an = felder.some((x) => !x.checked);
      felder.forEach((x) => { x.checked = an; });
      zaehlen();
    });
    lg.append(gerendert('span', null, liste[0].thema_html), ' ', alle);
    fs.append(lg, ...liste.map((f) => {
      const l = el('label', 'lr-wahl-frage'), x = el('input');
      x.type = 'checkbox'; x.value = f.id;
      l.append(x, gerendert('div', 'lr-prosa', f.frage_html));
      return l;
    }));
    inhalt.append(fs);
  }
  const zahl = el('span', 'schule-zaehler'), ab = el('button', 'btn', T.abbrechen);
  zahl.setAttribute('aria-live', 'polite');
  ab.type = 'button'; ab.addEventListener('click', () => d.close());
  const gewaehlt = () => [...inhalt.querySelectorAll('input:checked')].map((x) => x.value);
  const los = knopf(T.stellen, async () => { await stellen(slug, gewaehlt()); d.close(); }, 'primary');
  function zaehlen() {
    const n = gewaehlt().length;
    zahl.textContent = n > MAX_FRAGEN ? T.zuVieleGewaehlt(n, MAX_FRAGEN) : T.gewaehlt(n);
    los.disabled = !n || n > MAX_FRAGEN;
  }
  const r = el('div', 'reihe');
  r.append(ab, los);
  fuss.append(zahl, r);
  box.append(inhalt, fuss);
  box.addEventListener('submit', (ev) => ev.preventDefault());
  box.addEventListener('change', zaehlen);
  d.append(box);
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  zaehlen();
  d.showModal();
  inhalt.querySelector('input').focus();
}

/* ---------------- Neue Erklärung und Übungen (FR-021) ---------------- */
async function neueErklaerung(datei, paket, frage) {
  if (auftrag.laeuft) { H.toast(T.auftragLaeuft, true); return; }
  const h = await H.api('GET', `/lernraum/auswertungen/${encodeURIComponent(datei)}/hinweis?frage=${encodeURIComponent(frage)}&paket=${paket}`);
  if (!await H.frage(T.neueErklaerung, `<p>${H.esc(T.neuText(h.thema))}</p>`, T.neuLos)) return;
  const box = auftragBox(), vg = el('div');
  auftrag.laeuft = true;
  box.replaceChildren(vg);
  // Nicht auf das Ende warten: Der Knopf ist sonst minutenlang gesperrt
  (async () => {
    try {
      const e = await H.auftrag(h.slug, { art: 'ergaenzen', hinweis: h.hinweis }, vg, { zusammenfassung: () => T.neuFertig, rueckfrage: true });
      if (e?.typ !== 'fertig') { if (e) H.toast(H.endeText(e), e.typ === 'fehler'); return; }
      await H.diagrammeZeichnen(h.slug);
      const fertig = el('div', 'hinweis-box lr-neu-fertig'), r = el('div', 'reihe');
      const ansehen = el('a', 'btn', T.neuAnsehen);
      ansehen.href = `#/p/${h.slug}/vorschau`;
      r.append(ansehen);
      if (raum.laeuft()) {
        r.append(knopf(T.aktualisieren, async () => {
          await H.api('POST', '/lernraum/freigaben/projekt', { slug: h.slug });
          H.toast(T.aktualisiert);
          box.replaceChildren();
          await raum.auffrischen();
        }, 'primary'));
      }
      fertig.append(el('p', null, T.neuBereit(h.thema)), r);
      box.append(fertig);
    } catch (e) { H.toast(T.fehler[e.message] || e.message, true); } finally { auftrag.laeuft = false; }
  })();
}

/* ---------------- Gespeicherte Auswertungen ---------------- */
const datumText = (iso) => datum(iso, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

/** Liste auf der Startseite des Unterrichts; ohne Auswertung bleibt sie leer. */
export async function fruehere(ort) {
  let liste = [];
  try { liste = (await H.api('GET', '/lernraum/auswertungen')).auswertungen; } catch (e) { return; }
  if (!liste.length) return;
  const b = el('section', 'block lr-fruehere'), ul = el('ul', 'lr-freigaben');
  b.append(el('h2', null, T.fruehere), ul);
  ul.append(...liste.map((a) => {
    const li = el('li'), text = el('div', 'lr-name'), link = el('a', 'btn klein', T.ansehen);
    link.href = `#/unterricht/auswertung/${encodeURIComponent(a.datei)}`;
    link.setAttribute('aria-label', `${T.ansehen}: ${datumText(a.datum)}`);
    text.append(el('strong', null, datumText(a.datum)), el('span', 'klein muted', a.pakete.map((p) => T.paketKurz(p.titel, p.fragen)).join(', ')));
    li.append(text, link);
    return li;
  }));
  ort.append(b);
}

export async function auswertungSeite(datei, app) {
  const a = await H.api('GET', `/lernraum/auswertungen/${encodeURIComponent(datei)}`).catch((e) => { throw new Error(T.fehler[e.message] || e.message); });
  const s = el('div', 'lr-seite'), kopf = el('div', 'schritt-kopf'), links = el('div'), r = el('div', 'reihe');
  links.append(el('h1', null, T.wohakt), el('p', null, datumText(a.datum)));
  const zurueck = el('a', 'btn', T.zurueck);
  zurueck.href = '#/unterricht';
  if (!a.laeuft) {
    r.append(knopf(T.loeschen, async () => {
      if (!await H.frage(T.loeschenFrage, `<p>${H.esc(T.loeschenText)}</p>`, T.loeschen, true)) return;
      await H.api('DELETE', `/lernraum/auswertungen/${encodeURIComponent(datei)}`);
      H.toast(T.geloescht);
      location.hash = '#/unterricht';
    }, 'gefahr'));
  }
  r.append(zurueck);
  kopf.append(links, r);
  s.append(kopf, auftragBox());
  a.pakete.forEach((p, i) => {
    const b = el('section', 'block lr-fragen'), liste = new Liste(p.projekt ? (frage) => neueErklaerung(datei, i, frage) : null);
    const wenige = el('p', 'hinweis-box');
    wenigeZeigen(wenige, p);
    b.append(vorrat(p.zeichen), el('h2', null, p.titel), el('p', 'klein muted', T.geantwortet(p.teilnehmer)), wenige, liste.ol);
    liste.fuellen(p.fragen, p.texte, true);
    s.append(b);
  });
  app.replaceChildren(s);
}
