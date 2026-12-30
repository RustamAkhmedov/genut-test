// Modul „lernraum“ (Feature 016): Seite der Lehrperson unter #/unterricht (specs/016-lernraum/contracts/lokal.md).
// Der Stand kommt aus Abfragen, die nur geänderte Abschnitte liefern. Namen und Dateinamen sind fremd: nur textContent.
import { T } from './lernraum_texte.js';
import { t, vergleiche } from '../sprache.js?v=19';
import { fragenStart, fragenBlock, fragenFuellen, fruehere, auswertungSeite } from './lernraum_fragen.js';
import { chatStart, chatAnwenden, chatBlock, chatFuellen, chatUngelesen } from './lernraum_chat.js';
import { verbindenStart } from './lernraum_verbinden.js';
import { eigenStart, eigenLaden, eigenAdresse } from './lernraum_eigen.js';

const GROSS = 5 * 1024 * 1024;
let H = null;
let S = { raum: null, teilnehmer: [], freigaben: [], paket: null, summen: null, programm: null };
let nr = 0;
let wecker = null, fragt = null;
let ziel = null;             // Element der Seite, solange sie offen ist
let ansicht = null;          // was gerade gezeichnet ist: start | laedt | startet | fehler | raum | ende
let startNachLaden = null;   // Weg, der nach dem Laden des Programms startet
let startFehler = null;      // Kennung eines abgelehnten Starts
let endet = false;           // „Beenden“ läuft
let leiste = null;           // Hinweis auf den anderen Seiten

const el = (tag, klasse, text) => {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
};
const knopf = (text, klick, klasse = '') => {
  const b = el('button', `btn ${klasse}`.trim(), text);
  b.type = 'button';
  b.addEventListener('click', async () => {
    b.disabled = true;
    try { await klick(b); } catch (e) { H.toast(T.fehler[e.message] || e.message, true); }
    b.disabled = false;
  });
  return b;
};
const EIGENE_FEHLER = ['schluessel', 'eigen_dns', 'eigen_port', 'eigen_ziel', 'eigen_fehlt', 'port_belegt'];
const laeuft = () => ['offen', 'abgesperrt'].includes(S.raum?.zustand);
const anzahlDa = () => S.teilnehmer.filter((tn) => tn.da).length;

/* ---------------- Stand ---------------- */
async function holen() {
  const d = await H.api('GET', `/lernraum/stand?seit=${nr}`);
  nr = d.nr;
  for (const k of ['raum', 'teilnehmer', 'freigaben', 'paket', 'summen', 'programm']) if (k in d) S[k] = d[k];
  if ('chat' in d) chatAnwenden(d.chat, location.hash.startsWith('#/unterricht'));
  if (startNachLaden && S.programm?.zustand !== 'laedt') {
    const bereit = S.programm?.zustand === 'bereit', weg = startNachLaden;
    startNachLaden = null;
    if (bereit) { await starten(weg); return; }
  }
  zeichnen(d);
}

/** Eine Abfrage zur Zeit. Ohne Raum und ohne offene Seite ruht sie. */
function abfragen() {
  clearTimeout(wecker);
  if (!fragt) {
    fragt = holen().catch(() => { /* genUt antwortet gerade nicht, gleich noch einmal */ }).finally(() => {
      fragt = null;
      const eilig = S.raum?.zustand === 'startet' || S.programm?.zustand === 'laedt';
      if (S.raum || ziel || eilig) wecker = setTimeout(abfragen, eilig ? 700 : 2000);
    });
  }
  return fragt;
}
/** Nach einer eigenen Änderung: sicher ein Stand, der sie schon enthält. */
async function auffrischen() { if (fragt) await fragt; await abfragen(); }

/* ---------------- Starten und beenden ---------------- */
async function starten(weg) {
  startFehler = null;
  if (!await H.hinweisModul('lernraum')) return;
  if (weg !== 'wlan' && S.programm?.zustand !== 'bereit') {
    startNachLaden = weg;
    await H.api('POST', '/lernraum/programm');
  } else {
    try { await H.api('POST', '/lernraum/starten', { weg }); } catch (e) {
      if (!T.fehler[e.message]) throw e;
      startFehler = e.message;
    }
  }
  ansicht = null;
  // nicht auf eine Abfrage warten, die uns selbst aufgerufen hat (Start nach dem Laden)
  setTimeout(auffrischen, 0);
}

async function beenden(ohneFrage = false) {
  if (!ohneFrage && !await H.frage(T.beendenFrage, `<p>${H.esc(T.beendenText)}</p>`, T.beenden, true)) return;
  endet = true; startNachLaden = null; ansicht = null; zeichnen({});
  try { await H.api('POST', '/lernraum/beenden'); } finally { endet = false; ansicht = null; startFehler = null; await auffrischen(); }
  if (!ohneFrage) H.toast(T.beendet);
}

/* ---------------- Zeichnen ---------------- */
function welcheAnsicht() {
  if (endet || S.raum?.zustand === 'beendet') return 'ende';
  if (laeuft()) return 'raum';
  if (S.raum?.zustand === 'startet') return 'startet';
  if (S.raum?.zustand === 'fehler' || startFehler) return 'fehler';
  if (S.programm?.zustand === 'laedt') return 'laedt';
  return S.programm?.zustand === 'fehler' ? 'fehler' : 'start';
}

function zeichnen(d) {
  leisteZeichnen();
  startKnopfZeichnen();
  if (!ziel?.isConnected) { ziel = null; return; }
  const neu = welcheAnsicht();
  if (neu !== ansicht) {
    ansicht = neu;
    ziel.replaceChildren(ANSICHTEN[neu]());
    d = S;   // alle Teile füllen
  }
  if (neu === 'raum') raumFuellen(d);
  if (neu === 'startet' && d.raum) {
    ziel.querySelector('.lr-schritt').textContent = T.schritt[S.raum.schritt] || '';
    ziel.querySelector('.lr-ausweg').hidden = S.raum.schritt !== 'dns_lange';
  }
  if (neu === 'laedt' && d.programm) {
    ziel.querySelector('progress').value = S.programm.prozent;
    ziel.querySelector('.lr-schritt').textContent = t('{prozent} %', { prozent: S.programm.prozent });
  }
}

function kopf(titel, text, ...knoepfe) {
  const k = el('div', 'schritt-kopf'), links = el('div');
  const h = el('h1', null, titel);
  links.append(h);
  if (text) links.append(el('p', null, text));
  k.append(links);
  if (knoepfe.length) { const r = el('div', 'reihe'); r.append(...knoepfe); k.append(r); }
  return k;
}
function wege(tunnelText) {
  const w = el('div', 'lr-wege');
  const a = el('section', 'block'), b = el('section', 'block'), eigen = eigenAdresse();
  const erstesMal = S.programm?.zustand === 'bereit' ? [] : [el('p', 'klein muted', T.startenErstesMal)];
  if (eigen) {
    const g = el('section', 'block');
    a.append(el('p', null, T.startenText), el('p', 'klein muted', T.eigenText(eigen)), ...erstesMal, knopf(tunnelText, () => starten('eigen'), 'primary'));
    g.append(el('p', null, T.gratisText), knopf(T.gratis, () => starten('tunnel')));
    w.append(a, g);
  } else {
    a.append(el('p', null, T.startenText), el('p', 'klein muted', T.startenFrueh), ...erstesMal, knopf(tunnelText, () => starten('tunnel'), 'primary'));
    w.append(a);
  }
  b.append(el('p', null, T.wlanText), knopf(T.wlan, () => starten('wlan')));
  w.append(b);
  return w;
}
function warten(titel, text, balken) {
  const f = document.createDocumentFragment(), b = el('section', 'block lr-warten');
  b.setAttribute('aria-live', 'polite');
  const p = el('progress');
  p.max = 100;
  if (balken) p.value = 0;
  p.setAttribute('aria-label', titel);
  b.append(p, el('p', 'lr-schritt', ''));
  if (text) b.append(el('p', 'klein muted', text));
  f.append(kopf(titel, null, ...(endet ? [] : [knopf(T.abbrechen, () => beenden(true))])), b);
  return f;
}

const ANSICHTEN = {
  start: () => {
    const f = document.createDocumentFragment(), alt = el('div');
    f.append(kopf(T.titel, T.einleitung), wege(T.starten), alt);
    fruehere(alt);
    return f;
  },
  laedt: () => warten(T.programmLaedt, null, true),
  startet: () => {
    const f = warten(T.startet, S.raum.weg === 'tunnel' ? T.geduld : null, false);
    // Fehlt das WLAN, lehnt der Server ab und der Tunnel wartet weiter
    const b = el('section', 'block lr-ausweg');
    b.hidden = true;
    b.append(el('p', null, T.ausweg), knopf(T.wlan, async () => { await H.api('POST', '/lernraum/starten', { weg: 'wlan' }); await auffrischen(); }));
    f.append(b);
    return f;
  },
  ende: () => warten(T.wirdBeendet, null, false),
  fehler: () => {
    const f = document.createDocumentFragment();
    const art = startFehler || S.raum?.fehler?.art || S.programm?.fehler || 'netz';
    const b = el('div', 'hinweis-box lr-fehler');
    b.setAttribute('role', 'alert');
    const eigen = EIGENE_FEHLER.includes(art);
    b.append(el('p', null, T.fehler[art] || T.fehler.netz));
    if (eigen) b.append(el('p', null, T.eigenAusweg)); else if (!startFehler) b.append(el('p', null, T.hotspot));
    f.append(kopf(eigen ? T.eigenKlapptNicht : startFehler ? T.titel : T.klapptNicht), b, wege(T.nochmal));
    return f;
  },
  raum: raumBauen,
};

/* ---------------- Laufender Raum ---------------- */
function raumBauen() {
  const f = document.createDocumentFragment();
  const k = kopf(T.laeuft, null,
    knopf('', async () => { await H.api('POST', '/lernraum/absperren', { an: S.raum.zustand === 'offen' }); await auffrischen(); }, 'lr-sperre'),
    knopf(T.beenden, () => beenden(), 'gefahr'));
  k.querySelector('h1').append(' ', el('span', 'chip lr-zustand'));

  const rein = el('section', 'block lr-rein');
  rein.append(el('h2', null, T.beitreten));
  const qr = el('button', 'lr-qr');
  qr.type = 'button'; qr.setAttribute('aria-label', T.gross);
  const bild = el('img'); bild.alt = T.qrAlt;
  qr.append(bild); qr.addEventListener('click', grossZeigen);
  const link = el('input', 'lr-link');
  link.type = 'text'; link.readOnly = true; link.setAttribute('aria-label', T.linkName);
  link.addEventListener('focus', () => link.select());
  const reihe = el('div', 'reihe');
  reihe.append(knopf(T.kopieren, async () => {
    try { await navigator.clipboard.writeText(S.raum.link); H.toast(T.kopiert); } catch (e) { link.focus(); link.select(); H.toast(T.kopierenSelbst); }
  }, 'primary'), knopf(T.gross, grossZeigen));
  rein.append(qr, link, reihe);

  const klasse = el('section', 'block');
  const kt = el('h2', null, T.klasse); kt.append(' ', el('span', 'lr-zahl'));
  klasse.append(kt, el('ul', 'lr-klasse'));

  const material = el('section', 'block lr-material');
  material.append(el('h2', null, T.material), freigebenBauen(), el('ul', 'lr-freigaben'));

  const raster = el('div', 'lr-raster');
  raster.append(rein, klasse, material, fragenBlock(), chatBlock());
  f.append(k, el('div', 'lr-meldungen'), raster);
  return f;
}

function raumFuellen(d) {
  const q = (s) => ziel.querySelector(s);
  if (d.raum) {
    const r = S.raum, zu = r.zustand === 'abgesperrt';
    q('.lr-zustand').textContent = zu ? T.gesperrt : T.offen;
    q('.lr-zustand').className = `chip lr-zustand ${zu ? 'warn' : 'ok'}`;
    q('.lr-sperre').textContent = zu ? T.aufsperren : T.absperren;
    q('.lr-qr img').src = r.qr;
    q('.lr-link').value = r.link;
    const texte = [r.getrennt && (r.fehler?.art === 'limit' ? T.getrenntLimit : T.getrennt), r.getrennt && EIGENE_FEHLER.includes(r.fehler?.art) && T.fehler[r.fehler.art], !r.getrennt && r.adresse_neu && T.adresseNeu, r.weg === 'wlan' && T.wlanHinweis].filter(Boolean);
    q('.lr-meldungen').replaceChildren(...texte.map((text) => { const b = el('div', 'hinweis-box', text); b.setAttribute('role', 'status'); return b; }));
    const g = document.querySelector('.lr-gross');
    if (g) { g.querySelector('img').src = r.qr; g.querySelector('.lr-gross-link').textContent = r.link; }
  }
  if (d.teilnehmer) {
    q('.lr-zahl').textContent = anzahlDa() || '';
    q('.lr-klasse').replaceChildren(...(S.teilnehmer.length ? S.teilnehmer.map((tn) => {
      const li = el('li', tn.da ? '' : 'weg');
      li.append(el('span', 'lr-name', tn.name));
      if (!tn.da) li.append(el('span', 'klein muted', T.weg));
      const s = knopf(T.stumm, async () => { await H.api('POST', `/lernraum/teilnehmer/${tn.id}/stumm`, { an: !tn.stumm }); await auffrischen(); },
        `klein leise${tn.stumm ? ' lr-stumm' : ''}`);
      s.setAttribute('aria-pressed', String(tn.stumm));
      s.setAttribute('aria-label', T.stummName(tn.name)); s.title = T.stummTitel;
      const b = knopf(T.entfernen, async () => {
        if (!await H.frage(T.entfernenFrage(tn.name), `<p>${H.esc(T.entfernenText)}</p>`, T.entfernen, true)) return;
        await H.api('POST', `/lernraum/teilnehmer/${tn.id}/entfernen`);
        await auffrischen();
        if (S.raum?.zustand !== 'offen') return;
        if (!await H.frage(T.sperrenFrage, `<p>${H.esc(T.sperrenText(tn.name))}</p>`, T.absperren, false, T.offenLassen)) return;
        await H.api('POST', '/lernraum/absperren', { an: true });
        await auffrischen();
      }, 'klein leise gefahr');
      b.setAttribute('aria-label', T.entfernenName(tn.name));
      li.append(s, b);
      return li;
    }) : [el('li', 'muted', T.niemand)]));
  }
  if (d.chat || d.raum) chatFuellen(ziel, S.raum.chat_an);
  if ('paket' in d || d.summen) fragenFuellen(ziel, S, d);
  if (d.freigaben) q('.lr-freigaben').replaceChildren(...(S.freigaben.length ? S.freigaben.map(freigabeZeile) : [el('li', 'muted', T.nichtsFrei)]));
}

/** Für den Beamer: QR-Code und Link so groß wie möglich, ohne Namen und Knöpfe drumherum. */
function grossZeigen() {
  const d = el('dialog', 'lr-gross');
  const bild = el('img'); bild.src = S.raum.qr; bild.alt = T.qrAlt;
  const zu = el('button', 'btn', T.schliessen);
  zu.type = 'button'; zu.addEventListener('click', () => d.close());
  d.append(el('p', null, T.grossText), bild, el('p', 'lr-gross-link', S.raum.link));
  if (S.raum.weg === 'wlan') d.append(el('p', null, T.grossWlan));
  d.append(zu);
  d.addEventListener('close', () => d.remove());
  document.body.append(d);
  d.showModal();
}

/* ---------------- Freigeben ---------------- */
function freigebenBauen() {
  const w = el('div', 'lr-freigeben');
  const wahl = el('select'); wahl.setAttribute('aria-label', T.projektWaehlen);
  wahl.append(el('option', null, T.projektLeer)); wahl.disabled = true;
  const los = knopf(T.freigeben, async () => {
    const titel = wahl.selectedOptions[0].textContent;
    await H.api('POST', '/lernraum/freigaben/projekt', { slug: wahl.value });
    H.toast(T.freigegeben(titel));
    await auffrischen();
  }, 'primary');
  los.disabled = true;
  H.api('GET', '/projekte').then((alle) => {
    const fertig = alle.filter((p) => p.hat_seite).sort((a, b) => vergleiche(a.name, b.name));
    if (!fertig.length) return;
    wahl.replaceChildren(...fertig.map((p) => { const o = el('option', null, p.name); o.value = p.slug; return o; }));
    wahl.disabled = los.disabled = false;
  }).catch((e) => H.toast(e.message, true));

  const eingabe = el('input'); eingabe.type = 'file'; eingabe.hidden = true;
  eingabe.accept = '.pdf,.png,.jpg,.jpeg,.webp,.docx,.pptx,.xlsx,.odt,.txt';
  const datei = knopf(T.datei, () => eingabe.click());
  eingabe.addEventListener('change', async () => {
    const f = eingabe.files[0];
    eingabe.value = '';
    if (!f) return;
    datei.disabled = true;
    try {
      if (f.size > 25 * 1024 * 1024) throw new Error('zu_gross');
      if (f.size >= GROSS && !await H.frage(T.gross5Frage, `<p>${H.esc(T.gross5Text(Math.round(f.size / 1048576)))}</p>`, T.trotzdem)) return;
      const daten = new FormData();
      daten.append('datei', f);
      H.toast(T.dateiLaedt);
      await H.api('POST', '/lernraum/freigaben/datei', daten);
      H.toast(T.freigegeben(f.name));
      await auffrischen();
    } catch (e) { H.toast(T.fehler[e.message] || e.message, true); } finally { datei.disabled = false; }
  });
  const links = el('div', 'lr-projekt'), rechts = el('div', 'lr-datei');
  links.append(wahl, los);
  rechts.append(datei, eingabe, el('p', 'klein muted', T.dateiText));
  w.append(links, rechts);
  return w;
}

function freigabeZeile(f) {
  const li = el('li'), text = el('div', 'lr-name'), r = el('div', 'reihe');
  text.append(el('strong', null, f.titel), el('span', 'klein muted', f.art === 'lernseite' ? T.lernseite : T.groesse(f.groesse)));
  if (f.art === 'lernseite') {
    r.append(knopf(T.aktualisieren, async () => {
      await H.api('POST', '/lernraum/freigaben/projekt', { slug: f.slug });
      H.toast(T.aktualisiert);
      await auffrischen();
    }, 'klein leise'));
  }
  r.append(knopf(T.zuruecknehmen, async () => { await H.api('DELETE', `/lernraum/freigaben/${f.id}`); await auffrischen(); }, 'klein leise gefahr'));
  li.append(text, r);
  return li;
}

/* ---------------- Auf den anderen Seiten ---------------- */
function leisteZeichnen() {
  if (!leiste?.isConnected) return;
  const zeigen = laeuft() && !location.hash.startsWith('#/unterricht');
  if (!zeigen) { leiste.replaceChildren(); return; }
  if (!leiste.firstChild) {
    const b = el('div', 'lr-leiste'), a = el('a', 'btn klein', T.zumUnterricht);
    a.href = '#/unterricht';
    b.append(el('p'), a);
    leiste.append(b);
  }
  const text = T.leiste(anzahlDa(), chatUngelesen());
  if (leiste.querySelector('p').textContent !== text) leiste.querySelector('p').textContent = text;
}

/* ---------------- Rolle (R12) ---------------- */
let startKnopf = null;   // auf der Startseite: „Unterricht starten“, „Unterricht läuft“ oder „Verbinden“
let rolle = null;
async function rolleZeigen() {
  ({ rolle } = await H.api('GET', '/lernraum/rolle'));
  startKnopfZeichnen();
}
/** Ein laufender Unterricht geht vor, auch wenn die Rolle „Lernen“ ist. */
function startKnopfZeichnen() {
  if (!startKnopf?.isConnected || !rolle) return;
  const an = laeuft(), text = an ? T.laeuft : rolle === 'unterrichten' ? T.menue : T.verbinden;
  if (startKnopf.textContent === text) return;
  startKnopf.classList.toggle('laeuft', an);
  startKnopf.href = an || rolle === 'unterrichten' ? '#/unterricht' : '#/verbinden';
  startKnopf.replaceChildren(text);
  if (an) { const p = el('span', 'lr-punkt'); p.setAttribute('aria-hidden', 'true'); startKnopf.prepend(p); }
}

/** Nur beim allerersten Start. „Später“ und Escape zählen als „Lernen“, das ist auch der Standard. */
function rolleFragen() {
  return new Promise((fertig) => {
    const d = el('dialog', 'schule lr-rolle'), box = el('div', 'schule-inhalt'), h = el('h2', null, T.rolleFrage);
    h.id = 'lrRolleTitel'; d.setAttribute('aria-labelledby', h.id);
    const wahl = el('div', 'lr-rolle-wahl');
    for (const [rolle, titel, text] of [['lernen', T.rolleLernen, T.rolleLernenText], ['unterrichten', T.rolleUnterrichten, T.rolleUnterrichtenText]]) {
      const b = knopf('', async () => {
        if (rolle !== 'lernen') { await H.api('PATCH', '/einstellungen', { 'app.rolle': rolle }); if (startKnopf) await rolleZeigen(); }
        d.close();
      });
      b.dataset.rolle = rolle;
      b.append(el('strong', null, titel), el('span', null, text));
      wahl.append(b);
    }
    const fuss = el('div', 'reihe ende');
    fuss.append(knopf(T.spaeter, () => d.close()));
    box.append(h, wahl, el('p', 'klein muted', T.rolleSpaeter), fuss);
    d.append(box);
    d.addEventListener('close', () => { d.remove(); fertig(); });
    document.body.append(d);
    d.showModal();
  });
}

/* ---------------- Start ---------------- */
export async function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-lernraum]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/lernraum.css'; l.dataset.lernraum = '1';
    document.head.appendChild(l);
  }
  verbindenStart({ H, el, knopf });
  eigenStart({ H, el, knopf });
  fragenStart({ H, el, knopf, raum: { laeuft, auffrischen } });
  chatStart({ H, el, knopf, raum: { auffrischen } });
  H.route('unterricht', async (teile, app) => {
    if (teile[0] === 'auswertung' && teile[1]) { ziel = null; await auswertungSeite(decodeURIComponent(teile[1]), app); return; }
    ziel = el('div', 'lr-seite');
    app.replaceChildren(ziel);
    ansicht = null;
    nr = 0;
    await eigenLaden();
    await auffrischen();
  });
  H.bereich('projektliste-aktionen', async (e) => {
    startKnopf = el('a', 'btn lr-start');
    e.append(startKnopf);
    await rolleZeigen();
  });
  H.bereich('erster-start', rolleFragen);
  H.bereich('kopf-hinweis', (e) => {
    leiste = el('div');
    e.append(leiste);
    leisteZeichnen();
  });
  // Schließt das Fenster, endet genUt und damit der Unterricht: Standardfrage des Browsers
  window.addEventListener('beforeunload', (ev) => { if (laeuft() && !endet) { ev.preventDefault(); ev.returnValue = ''; } });
  abfragen();   // läuft schon ein Raum (Seite neu geladen)?
}
