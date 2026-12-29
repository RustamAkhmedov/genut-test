// Arbeitsblatt (Feature 017, US8). Wird von ui/app.js als Modul geladen: export function start(hooks).
// Links wählen, rechts die fertige Druckseite. Titel der Aufgaben und Fragen kommen fertig gerendert vom Server
// (genut/funktionen/arbeitsblatt/routen.py, HTML darin ist schon Text), alles andere geht über textContent.
import { t } from '../sprache.js?v=19';

let H = null;

function el(tag, klasse, text) {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
}
function gerendert(tag, klasse, html) {
  const e = el(tag, klasse);
  e.innerHTML = html;
  e.querySelectorAll('a').forEach((a) => a.replaceWith(...a.childNodes));   // steht in einem Haken: kein Link darin
  return e;
}
/** Zeichenvorrat der Formeln: Die Texte verweisen nur darauf. Ohne die ID, die auch das MathJax der App benutzt. */
function vorrat(html) {
  const z = gerendert('div', null, html);
  z.hidden = true;
  z.querySelector('#MJX-SVG-global-cache')?.removeAttribute('id');
  return z;
}
function knopf(klasse, text, klick) {
  const b = el('button', klasse, text);
  b.type = 'button'; b.onclick = klick;
  return b;
}
const pfad = (slug, rest = '') => `/projekte/${encodeURIComponent(slug)}/arbeitsblatt${rest}`;

/* ---------------- Auswahl ---------------- */
/** Feld mit allen Aufgaben oder Fragen; `geaendert()` nach jeder Änderung. */
function auswahlFeld(titel, eintraege, gewaehlt, hoechstens, geaendert) {
  const feld = el('fieldset', 'block ab-feld'), legende = el('legend'), zahl = el('span', 'klein muted ab-zahl');
  legende.append(el('span', null, titel), zahl);
  const liste = el('div', 'ab-liste'), haken = [];
  const zeichnen = () => {
    const n = haken.filter((h) => h.checked).length;
    zahl.textContent = t('{gewaehlt} von {alle}', { gewaehlt: n, alle: haken.length });
    haken.forEach((h) => { h.disabled = !h.checked && n >= hoechstens; });
    voll.hidden = n < hoechstens || haken.length <= hoechstens;
  };
  const alle = (an) => { haken.forEach((h, i) => { h.checked = an && i < hoechstens; }); zeichnen(); geaendert(); };
  const reihe = el('div', 'reihe');
  reihe.append(knopf('btn klein', t('Alle'), () => alle(true)), knopf('btn klein', t('Keine'), () => alle(false)));
  const voll = el('p', 'klein muted ab-voll', t('Mehr als {anzahl} passen nicht auf ein Blatt.', { anzahl: hoechstens }));
  for (const e of eintraege) {
    const zeile = el('label', 'ab-zeile'), h = el('input'), mitte = el('div', 'ab-text');
    h.type = 'checkbox'; h.value = e.id; h.checked = gewaehlt.has(e.id); h.autocomplete = 'off';
    h.onchange = () => { zeichnen(); geaendert(); };
    haken.push(h);
    const meta = el('div', 'ab-meta');
    if (e.thema) meta.append(gerendert('span', 'ab-thema', e.thema));
    if (e.schwierigkeit) meta.append(el('span', null, t('Schwierigkeit {stufe} von 3', { stufe: e.schwierigkeit })));
    if (e.pruefung === 'fehler') meta.append(el('span', 'ab-warnung', t('⚠ nicht bestätigt')));
    else if (e.pruefung === 'nicht_pruefbar') meta.append(el('span', 'ab-warnung', t('⚠ ungeprüft')));
    mitte.append(gerendert('div', 'ab-prosa', e.text), meta);
    zeile.append(h, mitte);
    liste.append(zeile);
  }
  if (haken.length) feld.append(legende, reihe, voll, liste);
  else feld.append(legende, el('p', 'klein muted', t('Davon gibt es in diesem Projekt noch nichts.')));
  zeichnen();
  return { feld, ids: () => haken.filter((h) => h.checked).map((h) => h.value) };
}

/* ---------------- Seite ---------------- */
async function tabArbeitsblatt(p, ziel) {
  const d = await H.api('GET', pfad(p.slug));
  if (!d.aufgaben.length && !d.fragen.length) {
    ziel.replaceChildren(H.leer({ titel: t('Noch keine Aufgaben'), text: t('Für ein Arbeitsblatt braucht das Projekt Aufgaben oder Quizfragen. Beides entsteht mit der Lernseite.'),
      aktion: { text: t('Zum Generieren'), klick: () => { location.hash = `#/p/${p.slug}/generieren`; } } }));
    return;
  }
  const kopf = el('div', 'schritt-kopf'), links = el('div'), h2 = el('h2'), reihe = el('div', 'reihe');
  h2.append(el('span', 'marker', t('Arbeitsblatt')));
  links.append(h2, el('p', null, t('Wähle Aufgaben und Quizfragen aus. Daraus entsteht ein Blatt zum Drucken, für eine Gruppe oder verschieden gemischt für zwei, mit oder ohne Lösungen.')));
  const mischen = knopf('btn', t('Neu mischen'), () => speichern({ neu_mischen: true }));
  const drucken = knopf('btn primary', t('Drucken'), () => { rahmen.contentWindow.focus(); rahmen.contentWindow.print(); });
  reihe.append(mischen, drucken);
  kopf.append(links, reihe);

  const auswahl = el('div', 'ab-auswahl');
  if (d.fehlend) auswahl.append(el('p', 'hinweis-box', d.fehlend === 1 ? t('1 gewählte Aufgabe oder Frage gibt es nicht mehr. Sie fehlt auf dem Blatt.')
    : t('{anzahl} gewählte Aufgaben oder Fragen gibt es nicht mehr. Sie fehlen auf dem Blatt.', { anzahl: d.fehlend })));
  const titelFeld = el('label', 'feld', t('Titel')), titel = el('input');
  titel.type = 'text'; titel.maxLength = 120; titel.value = d.titel; titel.placeholder = d.name; titel.autocomplete = 'off';
  titel.oninput = () => planen();
  titelFeld.append(titel);
  const gruppenFeld = el('label', 'feld', t('Gruppen')), gruppen = el('select');
  gruppen.append(new Option(t('Eine Gruppe'), '1'), new Option(t('Zwei Gruppen (A und B)'), '2'));
  gruppen.value = String(d.gruppen); gruppen.autocomplete = 'off';
  gruppen.onchange = () => planen();
  gruppenFeld.append(gruppen);
  const loesungenFeld = el('label', 'ab-schalter'), loesungen = el('input');
  loesungen.type = 'checkbox'; loesungen.checked = d.loesungen; loesungen.autocomplete = 'off';
  loesungen.onchange = () => planen();
  loesungenFeld.append(loesungen, t('Lösungen mitdrucken'));
  const loesungenText = el('p', 'klein muted ab-loesungen', t('Ausschalten, bevor du das Blatt als PDF an die Klasse gibst.')), loesungenBlock = el('div');
  loesungenBlock.append(loesungenFeld, loesungenText);
  const aufgaben = auswahlFeld(t('Aufgaben'), d.aufgaben, new Set(d.auswahl.aufgaben), d.hoechstens, () => planen());
  const fragen = auswahlFeld(t('Quizfragen'), d.fragen, new Set(d.auswahl.fragen), d.hoechstens, () => planen());
  auswahl.append(titelFeld, gruppenFeld, loesungenBlock, aufgaben.feld, fragen.feld);

  const vorschau = el('section', 'ab-vorschau'), rahmen = el('iframe'), stand = el('p', 'sr');
  rahmen.title = t('Vorschau des Arbeitsblatts');
  stand.setAttribute('role', 'status');
  vorschau.append(rahmen, stand);
  const spalten = el('div', 'ab-spalten');
  spalten.append(auswahl, vorschau);
  ziel.replaceChildren(vorrat(d.zeichen), kopf, spalten);

  let wecker = null, offen = 0;
  const leerNoch = () => !aufgaben.ids().length && !fragen.ids().length;
  const knoepfe = () => { mischen.disabled = leerNoch(); drucken.disabled = leerNoch() || offen > 0 || wecker !== null; };
  const laden = () => { rahmen.src = `/api${pfad(p.slug, '/druck')}?t=${Date.now()}`; };
  rahmen.onload = () => { if (rahmen.src) stand.textContent = t('Vorschau aktualisiert'); };
  /** Kurz warten, bis fertig getippt und geklickt ist. Gedruckt wird erst, was auch gespeichert ist. */
  function planen() { clearTimeout(wecker); wecker = setTimeout(() => speichern(), 350); knoepfe(); }
  let kette = Promise.resolve();   // Änderungen der Reihe nach, sonst überholt eine alte die neue
  function speichern(mehr = {}) {
    clearTimeout(wecker); wecker = null;
    offen += 1; knoepfe();
    kette = kette.then(async () => {
      try {
        await H.api('PUT', pfad(p.slug), { titel: titel.value, aufgaben: aufgaben.ids(), fragen: fragen.ids(), gruppen: Number(gruppen.value), loesungen: loesungen.checked, ...mehr });
        if (offen === 1) {
          const geladen = new Promise((ja) => { rahmen.addEventListener('load', ja, { once: true }); });
          laden();
          if (rahmen.isConnected) await geladen;
        }
      } catch (e) { H.toast(e.message, true); }
      offen -= 1; knoepfe();
    });
  }
  knoepfe();
  laden();
}

export function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-arbeitsblatt]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/arbeitsblatt.css'; l.dataset.arbeitsblatt = '1';
    document.head.appendChild(l);
  }
  H.schritt('arbeitsblatt', t('Arbeitsblatt'), (p) => p.hat_seite, tabArbeitsblatt);
}
