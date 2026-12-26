// gen_Ut – Hinweis-Popup beim ersten Start und KI-Hinweis vor dem ersten Vorgang je KI (Feature 010, contracts/ui.md).
// Alle Texte kommen vom Server (`GET /api/hinweise`) und gehen nur über `textContent` in die Seite (Constitution VI).
// Den Zwang setzt der Server (409 mit `hinweis`); diese Datei sorgt dafür, dass die Person den Hinweis vorher sieht.

let H = { api: null, toast: null, nachStart: async () => {} };   // nachStart(ersterStart): Rolle (016), Dialog „Deine Schule“ (014)

export function hinweiseStart(helfer) { H = helfer; }

const MONATE = ['Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];
/** „2026-12“ → „Dezember 2026“ */
const stand = (geprueft) => {
  const m = /^(\d{4})-(\d{2})$/.exec(geprueft || '');
  return m && MONATE[+m[2] - 1] ? `${MONATE[+m[2] - 1]} ${m[1]}` : '';
};

const holen = () => H.api('GET', '/hinweise');

/* ---------------- Dialog ---------------- */
let dlg = null;
let schlange = Promise.resolve();   // ein Dialog nach dem anderen

function dialog() {
  if (!dlg) {
    dlg = document.getElementById('hinweis');
    if (!dlg) {
      dlg = document.createElement('dialog'); dlg.id = 'hinweis'; dlg.className = 'hinweis';
      document.body.appendChild(dlg);
    }
    dlg.setAttribute('aria-labelledby', 'hinweisTitel');
    // Escape (und ein Klick daneben) schließt nichts: gelesen wird nur über die Knöpfe. Ausnahme: ein Knopf mit `escape`.
    dlg.addEventListener('cancel', (ev) => { ev.preventDefault(); dlg.querySelector('[data-escape]')?.click(); });
  }
  return dlg;
}

const el = (tag, klasse, text) => {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
};

/** Inhalt eines Hinweises (Titel, Absätze, Link, Stand) in `ziel` setzen. `tiefe`: 2 = Titel als h2, Absatztitel h3. */
function inhaltFuellen(ziel, h, { titelId = null, ueberschrift = 'h2' } = {}) {
  const t = el(ueberschrift, 'hinweis-titel', h.titel);
  if (titelId) t.id = titelId;
  ziel.append(t);
  for (const a of h.absaetze || []) {
    if (a.titel) ziel.append(el(ueberschrift === 'h2' ? 'h3' : 'h4', null, a.titel));
    ziel.append(el('p', null, a.text));
  }
  if (h.link && /^https:\/\//.test(h.link.url || '')) {
    const p = el('p', 'hinweis-link');
    const a = el('a', null, h.link.text);
    a.href = h.link.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    p.append(a); ziel.append(p);
  }
  const s = stand(h.geprueft);
  if (s) ziel.append(el('p', 'muted klein hinweis-stand', `Stand ${s}`));
}

/** Zeigt einen Dialog; liefert den `data-aktion`-Wert des gedrückten Knopfes. `knoepfe`: [{aktion, text, primaer, escape}]. */
function zeigen(hinweise, knoepfe) {
  const lauf = schlange.then(() => new Promise((fertig) => {
    const d = dialog();
    d.replaceChildren();
    const box = el('div', 'hinweis-fenster'), text = el('div', 'hinweis-text');
    text.tabIndex = 0;   // mit den Pfeiltasten scrollbar
    hinweise.forEach((h, i) => inhaltFuellen(text, h, { titelId: i === 0 ? 'hinweisTitel' : null, ueberschrift: hinweise.length > 1 && i > 0 ? 'h3' : 'h2' }));
    const leiste = el('div', 'reihe ende hinweis-aktionen');
    for (const k of knoepfe) {
      const b = el('button', `btn${k.primaer ? ' primary' : ''}`, k.text);
      b.type = 'button'; b.dataset.aktion = k.aktion;
      if (k.escape) b.dataset.escape = '';
      b.addEventListener('click', () => { d.close(); fertig(k.aktion); });
      leiste.append(b);
    }
    box.append(text, leiste); d.append(box);
    d.showModal();
    (leiste.querySelector('.primary') || leiste.querySelector('button')).focus();
  }));
  schlange = lauf.catch(() => {});
  return lauf;
}

/* ---------------- Bestätigen ---------------- */
async function bestaetigen(h) {
  try {
    await H.api('POST', '/hinweise/bestaetigen', { kennung: h.kennung, version: h.version });
    return true;
  } catch (e) { H.toast(e.message, true); return false; }
}

let popup = null;   // läuft gerade der Starthinweis? (alle Aufträge warten darauf)

async function startPopup(d) {
  if (popup) return popup;
  popup = (async () => {
    let aktuell = d;
    for (;;) {
      await zeigen([aktuell.start], [{ aktion: 'verstanden', text: 'Verstanden', primaer: true }]);
      if (await bestaetigen(aktuell.start)) break;
      aktuell = await holen();   // z. B. veraltete Version: neu laden und noch einmal zeigen
      if (aktuell.start.bestaetigt) break;
    }
  })().finally(() => { popup = null; });
  return popup;
}

/** Beim Start der App: Popup zeigen, wenn der Starthinweis in dieser Version noch nicht bestätigt ist. Danach einmal
 *  „Deine Schule“ (014, auch nach einem Update) und nur beim allerersten Mal die kurze Tour (Datei kann fehlen). */
export async function popupPruefen() {
  try {
    const d = await holen();
    if (!d.start.bestaetigt) await startPopup(d);
    const erstes = !d.start.bestaetigt && !d.tour;
    await H.nachStart(erstes);
    if (erstes) await (await import('./tour.js?v=17')).tourStarten();
  } catch (e) { /* ohne Antwort des Servers kein Popup: der Server sperrt Aufträge ohnehin */ }
}

async function kiHinweis(h) {
  const wahl = await zeigen([h], [{ aktion: 'abbrechen', text: 'Abbrechen' }, { aktion: 'verstanden', text: 'Verstanden', primaer: true }]);
  if (wahl !== 'verstanden') return false;
  return bestaetigen(h);
}

/** Vor jedem KI-Auftrag. `true`: weitermachen (bestätigt oder nichts nötig), `false`: nicht starten. */
export async function hinweiseVorAuftrag({ modell } = {}) {
  let d;
  try { d = await holen(); } catch (e) { return true; }   // der Server entscheidet (409)
  if (!d.start.bestaetigt) {
    await startPopup(d);
    d = await holen();
    if (!d.start.bestaetigt) return false;
  } else if (popup) await popup;
  const kennung = modell ? d.zuordnung[modell] : null;
  const h = kennung ? d.ki[kennung] : null;
  if (!h || h.bestaetigt) return true;
  return kiHinweis(h);
}

/** Der Server hat mit 409 und `hinweis` geantwortet: Hinweis jetzt zeigen. `true`, wenn bestätigt (dann noch einmal starten). */
export async function hinweisNachholen(kennung) {
  const d = await holen();
  if (kennung === 'start') {
    if (d.start.bestaetigt) return true;
    await startPopup(d);
    return (await holen()).start.bestaetigt;
  }
  const h = d.ki[kennung];
  if (!h || h.bestaetigt) return true;
  return kiHinweis(h);
}

/** Hinweis eines Moduls (`weitere`) zeigen, wenn er noch nicht bestätigt ist. `true`: bestätigt, weitermachen;
 *  `false`: Knopf `abbrechen` (Text) oder Escape, nichts gemerkt. */
export async function hinweisModul(kennung, abbrechen = 'Abbrechen') {
  let h;
  try { h = (await holen()).weitere?.[kennung]; } catch (e) { H.toast(e.message, true); return false; }
  if (!h || h.bestaetigt) return true;
  const wahl = await zeigen([h], [{ aktion: 'abbrechen', text: abbrechen, escape: true }, { aktion: 'verstanden', text: 'Verstanden', primaer: true }]);
  return wahl === 'verstanden' && bestaetigen(h);
}

/** `fn()` ausführen; antwortet der Server mit 409 und `hinweis`, den Hinweis zeigen und einmal neu versuchen. */
export async function mitHinweis(fn, abbruch) {
  try { return await fn(); } catch (e) {
    if (!e.hinweis) throw e;
    if (!await hinweisNachholen(e.hinweis)) throw abbruch ? abbruch() : e;
    return fn();
  }
}

/* ---------------- Nachlesen ---------------- */
/** „Hinweise nochmal lesen“: Starthinweis, alle KI-Hinweise und die Hinweise der Module (mit Text), ein Knopf
 *  „Schließen“; ändert nichts. */
export async function hinweiseLesen() {
  const d = await holen();
  const module = Object.values(d.weitere || {}).filter((h) => h.absaetze?.length);
  await zeigen([d.start, ...Object.values(d.ki), ...module], [{ aktion: 'schliessen', text: 'Schließen', primaer: true }]);
}
