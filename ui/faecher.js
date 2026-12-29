// gen_Ut – Fächerwahl (Feature 014, contracts/ui.md): Dialog „Deine Schule“, Einstellungsbereich „Meine Fächer“,
// Formular „Eigenes Fach“ und das Auswahlfeld bei „Neues Projekt“. Namen (Katalog, eigene Fächer) gehen nur über `esc`
// bzw. `textContent` in die Seite.
import { t, vergleiche } from './sprache.js?v=19';

let H = null;   // Helfer aus app.js: { api, esc, toast, frage }

export function faecherStart(helfer) { H = helfer; }

const anzahlProjekte = (n) => (n === 1 ? t('1 Projekt') : t('{anzahl} Projekte', { anzahl: n }));
const BLEIBEN = t('Sie bleiben sichtbar und lassen sich weiter bearbeiten; nur bei „Neues Projekt“ erscheint das Fach nicht mehr.');
const setzen = (auswahl, aktiv) => H.api('PUT', '/faecher/auswahl', { schulform: auswahl.schulform, fachrichtung: auswahl.fachrichtung, aktiv });

/* ---------------- Auswahlfeld „Neues Projekt“ ---------------- */
const FACH_KEY = 'genut.fach';   // zuletzt bei „Neues Projekt“ gewähltes Fach (nur in diesem Browser)

export function fachMerken(key) {
  try { localStorage.setItem(FACH_KEY, key); } catch (e) { /* ohne Speicher weiter */ }
}

/** `<option>`s der aktiven Fächer (Reihenfolge vom Server: nach Name, „Allgemein“ zuletzt); ab 13 nach Fachbereich.
 *  Vorgewählt ist das zuletzt benutzte Fach, beim ersten Projekt keines: Sonst bliebe leicht das erste der Liste stehen. */
export function fachAuswahlHtml(faecher) {
  const wahl = faecher.filter(f => f.aktiv && f.key !== 'sonstiges');
  let gemerkt = null;
  try { gemerkt = localStorage.getItem(FACH_KEY); } catch (e) { /* ohne Speicher weiter */ }
  const vorbelegt = gemerkt === 'sonstiges' || wahl.some(f => f.key === gemerkt) ? gemerkt : wahl.length ? null : 'sonstiges';
  const option = (key, text) => `<option value="${H.esc(key)}" ${key === vorbelegt ? 'selected' : ''}>${H.esc(text)}</option>`;
  const optionen = (fs) => fs.map(f => option(f.key, f.name + (f.kurz && f.kurz !== f.name ? ` (${f.kurz})` : ''))).join('');
  let html;
  if (wahl.length <= 12) html = optionen(wahl);
  else {
    const gruppen = new Map();
    for (const f of wahl) gruppen.set(f.bereich, [...(gruppen.get(f.bereich) || []), f]);
    html = [...gruppen.values()]
      .sort((a, b) => (a[0].eigen - b[0].eigen) || vergleiche(a[0].bereich_name, b[0].bereich_name))
      .map(fs => `<optgroup label="${H.esc(fs[0].bereich_name)}">${optionen(fs)}</optgroup>`).join('');
  }
  return (vorbelegt ? '' : `<option value="" selected disabled hidden>${t('Fach wählen')}</option>`) + html + option('sonstiges', t('Allgemein'));
}

/* ---------------- Dialog „Deine Schule“ ---------------- */
let offen = null;   // läuft gerade der Dialog? (höchstens einer)

/** Beim Start der App: Dialog zeigen, wenn er noch nie da war (auch nach einem Update). Endet, wenn er zu ist. */
export async function schuleBeimStart() {
  try { if ((await H.api('GET', '/faecher/auswahl')).gesehen) return; } catch (e) { return; }
  await dialogDeineSchule('start');
}

/** `modus`: `start` (Vorauswahl folgt der Schulform, „Später“) oder `aendern` (Haken bleiben, „Vorauswahl übernehmen“,
 *  „Abbrechen“). Liefert `true`, wenn gespeichert wurde. */
export function dialogDeineSchule(modus) {
  offen = offen || dialogZeigen(modus).finally(() => { offen = null; });
  return offen;
}

async function dialogZeigen(modus) {
  let katalog, auswahl, zahlen;
  try {
    const [k, a, f] = await Promise.all([H.api('GET', '/faecher/katalog'), H.api('GET', '/faecher/auswahl'), H.api('GET', '/faecher')]);
    katalog = k; auswahl = a; zahlen = new Map(f.map(x => [x.key, x.projekte]));
  } catch (e) { H.toast(e.message, true); return false; }
  const start = modus === 'start';
  const esc = H.esc;
  const faecher = [...katalog.faecher.filter(f => f.key !== 'sonstiges'), ...auswahl.eigene.map(f => ({ ...f, bereich: 'eigene' }))];
  const bereiche = [...katalog.bereiche.filter(b => b.key !== 'allgemein'), { key: 'eigene', name: t('Eigene Fächer') }];
  let form = auswahl.schulform, richtung = auswahl.fachrichtung;
  let haken = new Set(auswahl.aktiv);
  let vonHand = false;   // Haken seit der letzten Vorauswahl selbst geändert

  const richtungen = () => (katalog.schulformen.find(s => s.key === form) || { fachrichtungen: [] }).fachrichtungen;
  const vollstaendig = () => !!form && (!richtungen().length || !!richtung);
  const vorauswahl = () => katalog.vorauswahl[richtung ? `${form}/${richtung}` : form] || [];
  /** Vorauswahl der Schule; eigene Fächer gehören zu keiner Schule und behalten ihren Haken. */
  const mitVorauswahl = () => new Set([...vorauswahl(), ...auswahl.eigene.map(e => e.key).filter(k => haken.has(k))]);

  const dlg = document.createElement('dialog');
  dlg.id = 'schuleDlg'; dlg.className = 'schule';
  dlg.setAttribute('aria-labelledby', 'schuleTitel');
  const radio = (name, wert, text, an) => `<label class="schule-kachel"><input type="radio" name="${name}" value="${esc(wert)}" ${an ? 'checked' : ''}><span>${esc(text)}</span></label>`;
  dlg.innerHTML = `<form class="schule-box" novalidate>
    <div class="schule-inhalt">
      <h2 id="schuleTitel">${t('Deine Schule')}</h2>
      <p class="muted">${t('Wähle deine Schulform. Dann zeigt genUt die Fächer, die du am ehesten brauchst. Du kannst später alles ändern.')}
        ${t('Die Schulformen sind aus Österreich. Passt keine, nimm „Andere Schule“.')}</p>
      <fieldset class="schule-wahl"><legend>${t('Schulform')}</legend><div>${katalog.schulformen.map(s => radio('schulform', s.key, s.name, s.key === form)).join('')}</div></fieldset>
      <fieldset class="schule-wahl" data-teil="richtung" hidden><legend></legend><div></div></fieldset>
      <div data-teil="faecher"></div>
    </div>
    <div class="schule-fuss"><span class="schule-zaehler" aria-live="polite"></span>
      <div class="reihe ende">
        ${start ? `<button type="button" class="btn" data-aktion="spaeter">${t('Später')}</button>`
          : `<button type="button" class="btn" data-aktion="vorauswahl">${t('Vorauswahl übernehmen')}</button><button type="button" class="btn" data-aktion="abbrechen">${t('Abbrechen')}</button>`}
        <button type="submit" class="btn primary" data-aktion="fertig">${t('Fertig')}</button></div></div></form>`;
  document.body.appendChild(dlg);
  const teil = (n) => dlg.querySelector(`[data-teil="${n}"]`);
  const knopf = (a) => dlg.querySelector(`[data-aktion="${a}"]`);

  function richtungZeichnen() {
    const liste = richtungen(), feld = teil('richtung');
    feld.hidden = !liste.length;
    feld.querySelector('legend').textContent = form === 'htl' ? t('Fachrichtung') : t('Zweig');
    feld.querySelector('div').innerHTML = liste.map(r => radio('fachrichtung', r.key, r.name, r.key === richtung)).join('');
  }

  function faecherZeichnen() {
    const ziel = teil('faecher');
    ziel.hidden = start && !vollstaendig();
    const gruppe = (b) => `<fieldset class="schule-gruppe"><legend>${esc(b.name)}</legend><div>${faecher.filter(f => f.bereich === b.key).map(f =>
      `<label class="schule-fach"><input type="checkbox" data-fach="${esc(f.key)}" ${haken.has(f.key) ? 'checked' : ''}><span>${esc(f.name)}${f.kurz && f.kurz !== f.name ? ` <span class="muted klein">${esc(f.kurz)}</span>` : ''}</span></label>`).join('')}</div></fieldset>`;
    const belegt = bereiche.filter(b => faecher.some(f => f.bereich === b.key));
    const oben = belegt.filter(b => b.key === 'eigene' || faecher.some(f => f.bereich === b.key && haken.has(f.key)));
    const weitere = belegt.filter(b => !oben.includes(b));
    ziel.innerHTML = `${oben.map(gruppe).join('')}
      ${weitere.length ? `<details class="schule-weitere" ${oben.length ? '' : 'open'}><summary>${t('Weitere Fächer')}</summary>${weitere.map(gruppe).join('')}</details>` : ''}
      ${form === 'andere' ? `<p class="muted">${t('Fehlt ein Fach? Unter „Meine Fächer“ in den Einstellungen kannst du eigene anlegen.')}</p>` : ''}`;
  }

  function fussZeichnen() {
    const n = haken.size, bereit = !start || vollstaendig();
    dlg.querySelector('.schule-zaehler').textContent = bereit ? (n === 1 ? t('1 Fach gewählt') : t('{anzahl} Fächer gewählt', { anzahl: n }))
      : (form ? form === 'htl' ? t('Wähle deine Fachrichtung.') : t('Wähle deinen Zweig.') : t('Wähle zuerst deine Schulform.'));
    knopf('fertig').disabled = !bereit;
    if (!start) knopf('vorauswahl').disabled = !vollstaendig() || !vorauswahl().length;
  }

  const ersetzen = () => { haken = mitVorauswahl(); vonHand = false; };

  /** Schulform oder Fachrichtung gewählt. Beim Start folgen die Haken der Vorauswahl, eigene Änderungen nur nach Rückfrage. */
  async function schuleGewaehlt() {
    if (start && vollstaendig()) {
      if (!vonHand || await H.frage(t('Vorauswahl übernehmen?'), `<p>${t('Du hast Fächer selbst an- oder abgewählt. Soll die Vorauswahl deiner Schule sie ersetzen?')}</p>`, t('Ersetzen'))) ersetzen();
    }
    faecherZeichnen(); fussZeichnen();
  }

  dlg.addEventListener('change', (ev) => {
    const el = ev.target;
    if (el.name === 'schulform') { form = el.value; richtung = null; richtungZeichnen(); schuleGewaehlt(); }
    else if (el.name === 'fachrichtung') { richtung = el.value; schuleGewaehlt(); }
    else if (el.dataset.fach) {
      if (el.checked) haken.add(el.dataset.fach); else haken.delete(el.dataset.fach);
      vonHand = true; fussZeichnen();
    }
  });

  return new Promise((fertig) => {
    let ergebnis = null;   // null: noch offen
    const schliessen = (gespeichert) => { ergebnis = gespeichert; dlg.close(); };

    knopf('vorauswahl')?.addEventListener('click', async () => {
      const neu = mitVorauswahl(), weg = [...haken].filter(k => !neu.has(k)).length;
      if (weg && !await H.frage(t('Vorauswahl übernehmen?'), `<p>${weg === 1 ? t('Die Vorauswahl deiner Schule ersetzt deine Haken. 1 Fach verliert dabei den Haken.')
        : t('Die Vorauswahl deiner Schule ersetzt deine Haken. {anzahl} Fächer verlieren dabei den Haken.', { anzahl: weg })}</p>`, t('Ersetzen'))) return;
      ersetzen(); faecherZeichnen(); fussZeichnen();
    });
    knopf('spaeter')?.addEventListener('click', () => dlg.close());
    knopf('abbrechen')?.addEventListener('click', () => dlg.close());

    dlg.querySelector('form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      if (knopf('fertig').disabled) return;
      const betroffen = faecher.filter(f => auswahl.aktiv.includes(f.key) && !haken.has(f.key) && zahlen.get(f.key));
      if (betroffen.length && !await H.frage(t('Fächer mit Projekten abwählen?'),
        `<p>${t('In diesen Fächern hast du schon Projekte:')}</p><ul>${betroffen.map(f => `<li>${esc(f.name)}: ${anzahlProjekte(zahlen.get(f.key))}</li>`).join('')}</ul>
         <p>${t('Die Projekte bleiben sichtbar und lassen sich weiter bearbeiten. Nur bei „Neues Projekt“ erscheinen die Fächer nicht mehr.')}</p>`, t('Abwählen'))) return;
      knopf('fertig').disabled = true;
      try { await setzen({ schulform: form, fachrichtung: richtung }, [...haken]); schliessen(true); }
      catch (e) { H.toast(e.message, true); knopf('fertig').disabled = false; }
    });

    // Escape und jeder andere Weg nach draußen zählen beim Start als „Später“
    dlg.addEventListener('close', async () => {
      dlg.remove();
      if (ergebnis === null && start) {
        try { await H.api('POST', '/faecher/auswahl/spaeter'); } catch (e) { /* dann fragt genUt beim nächsten Start wieder */ }
      }
      fertig(ergebnis === true);
    });

    richtungZeichnen(); faecherZeichnen(); fussZeichnen();
    dlg.showModal();
    (dlg.querySelector('input[name="schulform"]:checked') || dlg.querySelector('input[name="schulform"]'))?.focus();
  });
}

/* ---------------- Einstellungen → „Meine Fächer“ ---------------- */

/** Zeichnet den Bereich in `ziel`; `fokus` ist ein Selektor, der nach dem Neuzeichnen den Fokus bekommt. */
export async function bereichFaecher(ziel, fokus = null) {
  const esc = H.esc;
  const [auswahl, katalog, faecher] = await Promise.all([H.api('GET', '/faecher/auswahl'), H.api('GET', '/faecher/katalog'), H.api('GET', '/faecher')]);
  const schule = katalog.schulformen.find(s => s.key === auswahl.schulform);
  const richtung = schule && schule.fachrichtungen.find(r => r.key === auswahl.fachrichtung);
  const aktive = faecher.filter(f => f.aktiv), versteckt = faecher.filter(f => !f.aktiv);
  const zeile = (f) => `<li data-fach="${esc(f.key)}"><div class="faecher-name"><strong>${esc(f.name)}</strong>${f.kurz && f.kurz !== f.name && f.key !== 'sonstiges' ? ` <span class="chip">${esc(f.kurz)}</span>` : ''}
      <span class="muted klein">${esc(f.profil_name)} · ${anzahlProjekte(f.projekte)}</span></div>
    <div class="reihe">${f.eigen ? `<button type="button" class="btn klein" data-aktion="bearbeiten" aria-label="${t('{name} bearbeiten', { name: esc(f.name) })}">${t('Bearbeiten')}</button>` : ''}${
      f.key === 'sonstiges' ? `<span class="muted klein">${t('immer dabei')}</span>`
        : f.aktiv ? `<button type="button" class="btn klein" data-aktion="entfernen" aria-label="${t('{name} entfernen', { name: esc(f.name) })}">${t('Entfernen')}</button>`
          : `<button type="button" class="btn klein" data-aktion="anzeigen" aria-label="${t('{name} wieder anzeigen', { name: esc(f.name) })}">${t('Wieder anzeigen')}</button>`}</div></li>`;
  const fehler = [auswahl.meldung, ...katalog.fehler].filter(Boolean);
  ziel.innerHTML = `
    ${fehler.length ? `<div class="einst-fehler karte" role="alert"><strong>${t('Bei den Fächern stimmt etwas nicht.')}</strong>${fehler.map(text => `<p>${esc(text)}</p>`).join('')}</div>` : ''}
    <section class="karte einst-karte faecher-karte" aria-labelledby="faecher-schule-t">
      <div class="faecher-kopf"><div><h2 id="faecher-schule-t">${t('Deine Schule')}</h2><p data-schulform>${esc(schule ? schule.name + (richtung ? ` · ${richtung.name}` : '') : t('nicht gewählt'))}</p></div>
        <button type="button" class="btn primary" data-aktion="faecher-aendern">${t('Fächer ändern')}</button></div></section>
    <section class="karte einst-karte faecher-karte" aria-labelledby="faecher-aktiv-t"><h2 id="faecher-aktiv-t" tabindex="-1">${t('Aktive Fächer')}</h2>
      <p class="muted">${t('Diese Fächer stehen bei „Neues Projekt“ zur Wahl.')}</p>
      <ul class="faecher-liste" data-liste="aktiv">${aktive.map(zeile).join('')}</ul>
      <div class="reihe"><button type="button" class="btn" data-aktion="eigenes-fach">${t('Eigenes Fach')}</button>
        <button type="button" class="btn" data-aktion="zuruecksetzen">${t('Zurücksetzen auf Standard')}</button></div></section>
    ${versteckt.length ? `<section class="karte einst-karte faecher-karte" aria-labelledby="faecher-weg-t"><h2 id="faecher-weg-t">${t('Ausgeblendet')}</h2>
      <p class="muted">${t('Abgewählte Fächer mit Projekten und eigene Fächer. Ihre Projekte bleiben in der Projektliste.')}</p>
      <ul class="faecher-liste" data-liste="versteckt">${versteckt.map(zeile).join('')}</ul></section>` : ''}`;
  if (fokus) (ziel.querySelector(fokus) || ziel.querySelector('#faecher-aktiv-t')).focus();

  const neu = (f) => bereichFaecher(ziel, f);
  const aendern = async (tun, f) => { try { await tun(); await neu(f); } catch (e) { H.toast(e.message, true); } };
  const klick = (aktion, fn) => ziel.querySelectorAll(`[data-aktion="${aktion}"]`).forEach(k => {
    k.addEventListener('click', () => fn(faecher.find(f => f.key === k.closest('[data-fach]')?.dataset.fach)));
  });
  klick('faecher-aendern', async () => { if (await dialogDeineSchule('aendern')) await aendern(async () => {}, '[data-aktion="faecher-aendern"]'); });
  klick('entfernen', async (f) => {
    if (await ausblendenErlaubt(f)) await aendern(() => setzen(auswahl, auswahl.aktiv.filter(k => k !== f.key)), '#faecher-aktiv-t');
  });
  klick('anzeigen', (f) => aendern(() => setzen(auswahl, [...auswahl.aktiv, f.key]), `[data-fach="${CSS.escape(f.key)}"] [data-aktion="entfernen"]`));
  klick('bearbeiten', async (f) => { if (await formularEigenesFach(f)) await aendern(async () => {}, `[data-fach="${CSS.escape(f.key)}"] [data-aktion="bearbeiten"]`); });
  klick('eigenes-fach', async () => { if (await formularEigenesFach()) await aendern(async () => {}, '[data-aktion="eigenes-fach"]'); });
  klick('zuruecksetzen', async () => {
    if (!await H.frage(t('Zurücksetzen auf Standard?'), `<p>${t('Dann gelten wieder die 13 Fächer, mit denen genUt startet. Deine Projekte und deine eigenen Fächer bleiben; eigene Fächer sind danach ausgeblendet.')}</p>`, t('Zurücksetzen'))) return;
    await aendern(() => H.api('POST', '/faecher/auswahl/zuruecksetzen'), '[data-aktion="zuruecksetzen"]');
  });
}

async function ausblendenErlaubt(f) {
  return !f.projekte || H.frage(t('„{name}“ entfernen?', { name: f.name }), `<p>${t('In diesem Fach gibt es {projekte}. {bleiben}', { projekte: anzahlProjekte(f.projekte), bleiben: BLEIBEN })}</p>`, t('Entfernen'));
}

/* ---------------- Formular „Eigenes Fach“ ---------------- */

/** Anlegen (ohne `fach`) oder Ändern, Löschen bzw. Ausblenden (Eintrag aus `GET /api/faecher`). `true`: etwas geändert. */
export async function formularEigenesFach(fach = null) {
  const esc = H.esc;
  let profile;
  try { profile = (await H.api('GET', '/faecher/katalog')).profile; } catch (e) { H.toast(e.message, true); return false; }
  const dlg = document.createElement('dialog');
  dlg.id = 'eigenDlg'; dlg.className = 'schule';
  dlg.setAttribute('aria-labelledby', 'eigenTitel');
  const gewaehlt = fach ? fach.profil : 'wissen';
  const weg = !fach ? '' : fach.projekte ? (fach.aktiv ? `<button type="button" class="btn" data-aktion="ausblenden">${t('Ausblenden')}</button>` : '')
    : `<button type="button" class="btn gefahr" data-aktion="loeschen">${t('Löschen')}</button>`;
  const feld = (name, text, steuer, hinweis = '') => `<label class="feld">${text}${steuer}${hinweis}</label><p class="feld-fehler" id="eigen-${name}-fehler" data-fehler="${name}" role="alert"></p>`;
  dlg.innerHTML = `<form class="schule-box" novalidate><div class="schule-inhalt">
      <h2 id="eigenTitel">${fach ? t('Eigenes Fach ändern') : t('Eigenes Fach')}</h2>
      ${feld('name', t('Name'), `<input type="text" name="name" maxlength="60" required aria-describedby="eigen-name-fehler" value="${esc(fach ? fach.name : '')}" placeholder="${t('z. B. Signale und Systeme')}">`)}
      ${feld('kurz', t('Kurzname'), `<input type="text" name="kurz" maxlength="8" aria-describedby="eigen-kurz-fehler" value="${esc(fach ? fach.kurz : '')}">`, `<span class="feld-hinweis">${t('Höchstens 8 Zeichen. Leer lassen: genUt leitet ihn vom Namen ab.')}</span>`)}
      ${feld('profil', t('Profil'), `<select name="profil" aria-describedby="eigen-profil-text">${profile.map(p => `<option value="${esc(p.key)}" ${p.key === gewaehlt ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>`,
        '<span class="feld-hinweis" id="eigen-profil-text"></span>')}
    </div><div class="schule-fuss">${weg}<div class="reihe ende"><button type="button" class="btn" data-aktion="abbrechen">${t('Abbrechen')}</button>
      <button type="submit" class="btn primary" data-aktion="speichern">${t('Speichern')}</button></div></div></form>`;
  document.body.appendChild(dlg);
  const form = dlg.querySelector('form'), f = form.elements;
  const beschreiben = () => { dlg.querySelector('#eigen-profil-text').textContent = (profile.find(p => p.key === f.profil.value) || {}).beschreibung || ''; };
  f.profil.addEventListener('change', beschreiben); beschreiben();

  const fehlerZeigen = (text) => {
    const name = !text ? null : /Kurzname/.test(text) ? 'kurz' : /Profil/.test(text) ? 'profil' : 'name';
    dlg.querySelectorAll('[data-fehler]').forEach(p => { p.textContent = p.dataset.fehler === name ? text : ''; });
    for (const n of ['name', 'kurz', 'profil']) { if (n === name) f[n].setAttribute('aria-invalid', 'true'); else f[n].removeAttribute('aria-invalid'); }
    if (name) f[name].focus();
  };

  return new Promise((fertig) => {
    let geaendert = false;
    const tun = async (fn) => {
      try { await fn(); geaendert = true; dlg.close(); } catch (e) { fehlerZeigen(e.message); }
    };
    const klick = (a, fn) => dlg.querySelector(`[data-aktion="${a}"]`)?.addEventListener('click', fn);
    klick('abbrechen', () => dlg.close());
    klick('loeschen', async () => {
      if (await H.frage(t('„{name}“ löschen?', { name: fach.name }), `<p>${t('In diesem Fach gibt es keine Projekte. Das Fach ist danach weg.')}</p>`, t('Löschen'), true)) await tun(() => H.api('DELETE', `/faecher/eigene/${encodeURIComponent(fach.key)}`));
    });
    klick('ausblenden', async () => {
      if (!await ausblendenErlaubt(fach)) return;
      await tun(async () => { const a = await H.api('GET', '/faecher/auswahl'); await setzen(a, a.aktiv.filter(k => k !== fach.key)); });
    });
    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      const daten = { name: f.name.value, kurz: f.kurz.value, profil: f.profil.value };
      if (!daten.name.trim()) { fehlerZeigen(t('Gib dem Fach einen Namen.')); return; }
      tun(() => (fach ? H.api('PATCH', `/faecher/eigene/${encodeURIComponent(fach.key)}`, daten) : H.api('POST', '/faecher/eigene', daten)));
    });
    dlg.addEventListener('close', () => { dlg.remove(); fertig(geaendert); });
    dlg.showModal();
    f.name.focus();
  });
}
