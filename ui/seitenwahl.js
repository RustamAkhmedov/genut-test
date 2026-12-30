// genUt – Auswahl der Seiten einer langen PDF (Feature 021): Kapitel zum Anhaken und ein Feld wie beim Drucken.
// Beides beschreibt dieselbe Menge von Seiten. Kapitelnamen kommen aus der PDF, also von außen: immer mit `esc`.
import { t, zahl } from './sprache.js?v=20';

const VOLLE_SEITE = 2500;   // Zeichen, nur um eine Textmenge anschaulich in Seiten zu nennen
const SCAN = -1, KAPUTT = -2;
/** Textmenge in vollen Seiten, mindestens eine. */
export const inSeiten = (zeichen) => zahl(Math.max(1, Math.round(zeichen / VOLLE_SEITE)));

/** „1–20, 45“ → aufsteigende Seiten; `Error` mit verständlichem Text. Gleiche Regeln wie `seiten_lesen` in genut/unterlagen.py. */
export function seitenLesen(text, anzahl) {
  const out = new Set();
  for (const roh of text.split(/[,;]/)) {
    const teil = roh.trim();
    if (!teil) continue;
    const m = /^([0-9]{1,9})(?:\s*[-–—]\s*([0-9]{1,9}))?$/.exec(teil);
    if (!m) throw new Error(t('„{teil}“ ist keine Seitenangabe. Schreib zum Beispiel 1–20, 45.', { teil: teil.slice(0, 30) }));
    const a = +m[1], b = +(m[2] || m[1]), von = Math.min(a, b), bis = Math.max(a, b);
    if (von < 1 || bis > anzahl) throw new Error(t('„{teil}“ geht nicht: Die PDF hat die Seiten 1 bis {anzahl}.', { teil: teil.slice(0, 30), anzahl }));
    if (out.size < anzahl) for (let s = von; s <= bis; s++) out.add(s);
  }
  return [...out].sort((x, y) => x - y);
}

/** Aufsteigende Seiten → „1–20, 45“. */
export function seitenText(seiten) {
  const teile = [];
  for (const s of seiten) {
    const letzter = teile[teile.length - 1];
    if (letzter && s === letzter[1] + 1) letzter[1] = s; else teile.push([s, s]);
  }
  return teile.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(', ');
}

/** Öffnet die Auswahl. `aendern`: ersetzt die bisherige Auswahl statt etwas dazuzunehmen. Liefert die Antwort des Servers
    oder `null` bei „Abbrechen“. `h` = { api, esc, kiName }. */
export async function seitenWaehlen(h, slug, id, aendern = false) {
  const { esc } = h;
  const pfad = `/projekte/${slug}/unterlagen/${id}`;
  const u = await h.api('GET', pfad);
  const d = document.getElementById('dlg'), f = document.getElementById('dlgForm');
  const $ = (s) => f.querySelector(s);
  const dabei = new Set(aendern ? [] : u.dabei);
  let gewaehlt = new Set(aendern ? u.dabei : []);
  let uebersprungen = 0, zeichen = null, zaehlFehler = '', fehler = '', arbeitet = false, antwort = null;
  const bereich = (k) => (k.von === k.bis ? t('S. {nr}', { nr: k.von }) : t('S. {von}–{bis}', { von: k.von, bis: k.bis }));
  // Baum: Unterkapitel sind zu, außer es gibt nur ein einziges oberstes Kapitel
  const eltern = u.kapitel.map((k, i) => { let j = i - 1; while (j >= 0 && u.kapitel[j].ebene >= k.ebene) j--; return j; });
  const kinder = u.kapitel.map((_, i) => eltern[i + 1] === i);
  const oberste = eltern.filter((e) => e < 0).length;
  const offen = new Set(oberste === 1 ? [eltern.indexOf(-1)] : []);
  const mitUnter = kinder.some(Boolean);
  const titel = aendern ? t('Seiten ändern') : u.dabei.length ? t('Weitere Seiten') : t('Welche Seiten?');
  f.innerHTML = `<h2 tabindex="-1" autofocus>${titel}</h2>
    <p class="muted">${t('<strong>{name}</strong> hat {seiten} Seiten.', { name: esc(u.name), seiten: zahl(u.seiten) })} ${aendern
      ? t('Der Text wird neu eingelesen. Was du daran geändert hast, geht verloren.')
      : t('Nimm am besten ein Kapitel, mach daraus die Lernseite und hol das nächste später dazu.')}</p>
    ${u.kapitel.length ? `<fieldset class="block kapitel-wahl"><legend>${t('Kapitel')}</legend><div class="kapitel-liste${mitUnter ? ' mit-unter' : ''}">${u.kapitel.map((k, i) => `
      <div class="kapitel" data-i="${i}" style="--ebene:${k.ebene}">${kinder[i] ? `<button type="button" class="kapitel-auf" aria-label="${esc(t('Unterkapitel von {titel}', { titel: k.titel }))}"></button>` : ''}
        <label class="thema-zeile"><input type="checkbox" data-kapitel="${i}"><span>${esc(k.titel)}</span><span class="chip" hidden></span><span class="muted klein kapitel-seiten">${bereich(k)}</span></label></div>`).join('')}</div>
      ${u.gekuerzt ? `<p class="muted klein">${t('Das Verzeichnis ist sehr lang, nur der Anfang steht hier. Den Rest wählst du über die Seiten.')}</p>` : ''}</fieldset>` : ''}
    <div class="seiten-feld"><label class="feld"><span class="feld-kopf">${t('Seiten')}<span data-hilfe="feld.seiten"></span></span>
      <input type="text" id="seitenFeld" inputmode="text" autocomplete="off" spellcheck="false" maxlength="5000" placeholder="${t('z. B. 1–20, 45')}" aria-describedby="seitenArt"></label>
      <div class="reihe"><button class="btn klein" type="button" id="seitenAlle">${t('Alle')}</button><button class="btn klein" type="button" id="seitenKeine">${t('Keine')}</button></div>
      <p class="muted klein" id="seitenArt">${t('Gezählt wird ab der ersten Seite der Datei, wie im PDF-Programm. Die aufgedruckten Seitenzahlen können davon abweichen.')}</p></div>
    <div class="seiten-fuss"><div role="status" id="seitenStand"></div>
    <div class="reihe ende"><button class="btn" type="button" id="seitenNein">${t('Abbrechen')}</button><button class="btn primary" type="button" id="seitenJa">${t('Seiten übernehmen')}</button></div></div>`;
  const feld = $('#seitenFeld'), ja = $('#seitenJa');
  const kapitelSeiten = (k) => { const out = []; for (let s = k.von; s <= k.bis; s++) if (!dabei.has(s)) out.push(s); return out; };

  const kapitelZeichnen = () => {
    for (const zeile of f.querySelectorAll('.kapitel')) {
      const i = +zeile.dataset.i, k = u.kapitel[i], frei = kapitelSeiten(k), n = frei.filter((s) => gewaehlt.has(s)).length;
      const cb = zeile.querySelector('input'), chip = zeile.querySelector('.chip'), auf = zeile.querySelector('.kapitel-auf');
      cb.checked = n > 0 && n === frei.length; cb.indeterminate = n > 0 && n < frei.length; cb.disabled = !frei.length;
      zeile.querySelector('label').classList.toggle('dabei', !frei.length);
      const teil = frei.length < k.bis - k.von + 1;
      chip.hidden = !teil; chip.textContent = !teil ? '' : frei.length ? t('teilweise dabei') : t('schon dabei');
      if (auf) auf.setAttribute('aria-expanded', String(offen.has(i)));
      let sichtbar = true;
      for (let e = eltern[i]; e >= 0; e = eltern[e]) if (!offen.has(e)) sichtbar = false;
      zeile.hidden = !sichtbar;
    }
  };
  const standZeichnen = () => {
    const seiten = [...gewaehlt], wert = (s) => (zeichen ? zeichen[s - 1] : 0);
    const scans = seiten.filter((s) => wert(s) === SCAN).length, kaputt = seiten.filter((s) => wert(s) === KAPUTT).length;
    const leer = zeichen ? seiten.filter((s) => wert(s) === 0).length : 0;
    const text = u.wartet - (aendern ? u.eigene_zeichen : 0) + scans * u.scan_zeichen + seiten.reduce((x, s) => x + Math.max(0, wert(s)), 0);
    const saetze = [seiten.length === 1 ? t('1 Seite gewählt.') : seiten.length ? t('{anzahl} Seiten gewählt.', { anzahl: zahl(seiten.length) }) : t('Noch keine Seite gewählt.')];
    if (uebersprungen) saetze.push(uebersprungen === 1 ? t('1 ist schon dabei und wird nicht doppelt genommen.') : t('{anzahl} sind schon dabei und werden nicht doppelt genommen.', { anzahl: zahl(uebersprungen) }));
    if (!zeichen && !zaehlFehler) saetze.push(t('Gescannte Seiten werden gezählt …'));
    if (scans) saetze.push(scans === 1 ? t('1 davon ist gescannt und kostet beim Ablesen eine Anfrage an die KI.') : t('{anzahl} davon sind gescannt und kosten beim Ablesen je eine Anfrage an die KI.', { anzahl: scans }));
    if (leer) saetze.push(leer === 1 ? t('1 leere Seite wird übersprungen.') : t('{anzahl} leere Seiten werden übersprungen.', { anzahl: leer }));
    if (kaputt) saetze.push(kaputt === 1 ? t('1 Seite lässt sich nicht lesen.') : t('{anzahl} Seiten lassen sich nicht lesen.', { anzahl: kaputt }));
    const zuVieleScans = scans > u.max_scans;
    const warnung = zuVieleScans ? t('Höchstens {max} gescannte Seiten gehen auf einmal. Nimm weniger und hol den Rest danach.', { max: u.max_scans })
      : seiten.length && text > u.grenze ? t('Das ist viel Text für eine Lernseite: rund {seiten} volle Seiten. Mit {ki} empfiehlt genUt höchstens etwa {grenze}, sonst wird sie oberflächlich oder bricht ab. Nimm besser ein Kapitel nach dem anderen.',
        { seiten: inSeiten(text), ki: esc(h.kiName(u.ki)), grenze: inSeiten(u.grenze) }) + (u.wartet - (aendern ? u.eigene_zeichen : 0) > 0 ? ' ' + t('Mitgezählt ist Text, der noch nicht in der Lernseite steckt.') : '') : '';
    $('#seitenStand').innerHTML = `${fehler ? `<p class="seiten-fehler">${esc(fehler)}</p>` : `<p>${saetze.join(' ')}</p>`}${zaehlFehler ? `<p class="seiten-fehler">${esc(zaehlFehler)}</p>` : ''}${!fehler && warnung ? `<div class="hinweis-box">${warnung}</div>` : ''}`;
    feld.setAttribute('aria-invalid', String(Boolean(fehler)));
    ja.disabled = arbeitet || Boolean(fehler) || !seiten.length || zuVieleScans || (!zeichen && !zaehlFehler);
    ja.textContent = arbeitet ? t('Lese ein …') : t('Seiten übernehmen');
    if (document.activeElement === feld) {   // die Fußzeile ist gewachsen: Feld beim Tippen sichtbar halten
      const verdeckt = feld.getBoundingClientRect().bottom + 12 - $('.seiten-fuss').getBoundingClientRect().top;
      if (verdeckt > 0) d.scrollTop += verdeckt;
    }
  };
  const zeichnen = () => { kapitelZeichnen(); standZeichnen(); };
  const setzen = (seiten) => {   // Auswahl von außerhalb des Felds: Das Feld zieht nach
    gewaehlt = new Set([...seiten].sort((a, b) => a - b)); uebersprungen = 0; fehler = '';
    feld.value = seitenText([...gewaehlt]); zeichnen();
  };
  feld.addEventListener('input', () => {
    try {
      const alle = seitenLesen(feld.value, u.seiten);
      gewaehlt = new Set(alle.filter((s) => !dabei.has(s))); uebersprungen = alle.length - gewaehlt.size; fehler = '';
    } catch (e) { fehler = e.message; }
    zeichnen();
  });
  for (const cb of f.querySelectorAll('[data-kapitel]')) cb.addEventListener('change', () => {
    const neu = new Set(gewaehlt);
    for (const s of kapitelSeiten(u.kapitel[+cb.dataset.kapitel])) if (cb.checked) neu.add(s); else neu.delete(s);
    setzen(neu);
  });
  for (const b of f.querySelectorAll('.kapitel-auf')) b.addEventListener('click', () => {
    const i = +b.closest('.kapitel').dataset.i;
    if (!offen.delete(i)) offen.add(i);
    kapitelZeichnen();
  });
  $('#seitenAlle').onclick = () => setzen(kapitelSeiten({ von: 1, bis: u.seiten }));
  $('#seitenKeine').onclick = () => setzen([]);
  $('#seitenNein').onclick = () => { if (!arbeitet) d.close('nein'); };
  ja.onclick = async () => {
    arbeitet = true; standZeichnen();
    try { antwort = await h.api('POST', `${pfad}/uebernehmen`, { seiten: seitenText([...gewaehlt]), aendern }); d.close('ja'); }
    catch (e) { arbeitet = false; fehler = e.message; standZeichnen(); fehler = ''; ja.disabled = false; }
  };
  f.onkeydown = (ev) => { if (ev.key === 'Enter' && ev.target === feld) { ev.preventDefault(); if (!ja.disabled) ja.click(); } };
  d.oncancel = (ev) => { if (arbeitet) ev.preventDefault(); };
  setzen(gewaehlt);
  const zu = new Promise((resolve) => { d.onclose = () => { f.onkeydown = d.oncancel = null; resolve(antwort); }; });
  d.returnValue = ''; d.showModal();
  h.api('GET', `${pfad}/zeichen`).then((r) => { zeichen = r.zeichen; }, (e) => { zaehlFehler = e.message; }).then(() => { if (d.open && f.contains(ja)) standZeichnen(); });
  return zu;
}
