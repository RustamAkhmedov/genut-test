// Modul „deinstallation“ (Feature 011, specs/011-deinstallation/contracts/ui.md).
// Bereich „genUt entfernen“ unter Einstellungen → Daten, Module und Info und der Dialog in vier Schritten:
// fragen → (Zip sichern als Vorgang aus 008) → bestätigen → letzte Seite. Alle Texte, Pfade und Fehlermeldungen
// gehen nur über textContent (Constitution VI): nichts davon wird je als HTML gesetzt.
import { mitKnoten, t } from '../sprache.js?v=18';
let H = null;
let dlg = null;   // offener Dialog
let z = null;     // Zustand des Dialogs; null = zu

const HILFE_TEXT = t('Entfernt genUt von diesem Rechner: den genUt-Ordner, die Verknüpfung auf dem Schreibtisch und die Startbefehle. Deine Projekte kannst du behalten oder vorher als Zip sichern. Programme, die genUt mitinstalliert hat (Claude, Ollama, uv, Git), bleiben: genUt entfernt sie nie automatisch.');

const GRUND_TEXT = {
  git: t('Dieser genUt-Ordner ist ein Git-Arbeitsordner. Lösche ihn selbst, wenn du genUt nicht mehr brauchst (Projekte vorher sichern).'),
  kein_skript: t('Das Deinstallationsskript fehlt im genUt-Ordner. Lade eine neue Kopie von genUt herunter und starte das Skript daraus.'),
  projektordner_ungueltig: t('Dein Projektordner liegt an einer Stelle, an der genUt nichts löschen darf (zum Beispiel dein Benutzerordner oder ein Ordner, der genUt enthält). Entferne genUt von Hand.'),
};
const PROGRAMM_NAMEN = { claude: 'Claude', ollama: 'Ollama', uv: 'uv', git: 'Git' };
const NEU_PRUEFEN_MS = 2000;

function el(tag, attr = {}, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) {
    if (v === false || v == null) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kind of kinder.flat()) if (kind != null && kind !== false) e.append(kind.nodeType ? kind : document.createTextNode(String(kind)));
  return e;
}
const code = (text) => el('code', {}, text);

/* ---------------- Bereich in den Einstellungen ---------------- */

async function abschnitt(ziel) {
  let zustand;
  try { zustand = await H.api('GET', '/deinstallation'); } catch (e) { return; }   // ohne Antwort: kein Bereich
  if (!zustand || zustand.grund === 'schule' || !ziel.isConnected) return;         // die Schul-Version zeigt nichts
  const k = el('section', { class: 'karte einst-karte deinst-abschnitt', 'aria-labelledby': 'deinst-t' },
    el('h2', { id: 'deinst-t' }, t('genUt entfernen'), ' ', el('span', { 'data-hilfe': 'deinstallation', 'data-name': t('genUt entfernen') })));
  if (zustand.moeglich) {
    k.append(
      el('p', {}, t('Entfernt genUt von diesem Rechner. Deine Projekte kannst du behalten oder vorher als Zip sichern.')),
      el('div', { class: 'reihe' },
        el('button', { type: 'button', class: 'btn gefahr', id: 'deinst-start', onclick: () => oeffnen(zustand) }, t('genUt deinstallieren'))));
  } else if (zustand.grund === 'git') {
    k.append(el('p', { class: 'deinst-git' }, GRUND_TEXT.git), el('p', {}, code(zustand.wurzel)));
  } else {
    k.append(el('p', { class: 'deinst-grund' }, GRUND_TEXT[zustand.grund] || t('Hier lässt sich genUt nicht entfernen.')));
  }
  ziel.append(k);
}

/* ---------------- Dialog ---------------- */

function oeffnen(zustand) {
  if (dlg) return;
  const hat = zustand.projekte.anzahl > 0;
  z = { zustand, schritt: 'fragen', zip: hat, ziel: zustand.schreibtisch || '', projekte: 'behalten', ohneZip: false,
        jobId: null, zipPfad: null, meldung: null, fehler: null, sperre: false, laeuft: zustand.laeuft || null,
        laeuftInfo: null, timer: null };
  dlg = el('dialog', { id: 'deinstallation', class: 'deinst-dlg', 'aria-labelledby': 'deinst-titel' });
  dlg.addEventListener('close', schliessen);
  dlg.addEventListener('cancel', (ev) => { if (z && z.sperre) ev.preventDefault(); });   // Esc nicht mitten im Vorgang
  document.body.append(dlg);
  dlg.showModal();
  zeichnen();
  if (z.laeuft) neuPruefen(true);
}

function schliessen() {
  if (z) clearTimeout(z.timer);
  if (dlg) dlg.remove();
  dlg = null; z = null;
}

/** Schritt neu aufbauen und den Fokus auf den sichersten Knopf („Abbrechen“) setzen. */
function zeichnen() {
  dlg.dataset.schritt = z.schritt;
  const inhalt = { fragen: fragenZeichnen, sichern: sichernZeichnen, bestaetigen: bestaetigenZeichnen }[z.schritt]();
  dlg.replaceChildren(inhalt);
  const ersterKnopf = dlg.querySelector('[data-fokus]');
  if (ersterKnopf) ersterKnopf.focus();
}

const titel = (text) => el('h2', { id: 'deinst-titel' }, text);
const meldungBox = () => (z.meldung
  ? el('div', { class: 'deinst-meldung', role: 'alert', 'data-art': z.meldung.art }, z.meldung.text) : null);

function liste(art, eintraege) {
  return el('ul', { class: 'deinst-liste', 'data-liste': art }, eintraege.map((e) => el('li', {}, e)));
}

/** Namen der Programme, die genUt nie von selbst entfernt (aus dem Manifest, sonst alle vier). */
const fremdNamen = () => (z.zustand.fremd || []).map((f) => PROGRAMM_NAMEN[f.programm] || String(f.programm));

/* ---- Schritt 1: erklären und fragen ---- */

function fragenZeichnen() {
  const zu = z.zustand, pr = zu.projekte, hat = pr.anzahl > 0;
  const kasten = el('div', { class: 'deinst-laeuft', role: 'status' });
  const entfernt = el('div', { 'data-teil': 'entfernt' });
  const bleibt = el('div', { 'data-teil': 'bleibt' });

  const zipHaken = el('input', { type: 'checkbox', id: 'deinst-zip', autocomplete: 'off', checked: z.zip });
  zipHaken.checked = z.zip;
  const zielFeld = el('input', { type: 'text', id: 'deinst-ziel', autocomplete: 'off', spellcheck: 'false', 'aria-label': t('Ordner für das Zip') });
  zielFeld.value = z.ziel;
  const radios = ['behalten', 'loeschen'].map((wert) => {
    const r = el('input', { type: 'radio', name: 'deinst-projekte', value: wert, autocomplete: 'off' });
    r.checked = z.projekte === wert;
    r.onchange = () => { if (r.checked) { z.projekte = wert; aktualisieren(); } };
    return el('label', { class: 'deinst-haken' }, r, wert === 'behalten' ? t('Projekte behalten') : t('Projekte löschen'));
  });
  const ohneHaken = el('input', { type: 'checkbox', id: 'deinst-ohne-zip', autocomplete: 'off' });
  ohneHaken.checked = z.ohneZip;
  const warnung = el('div', { class: 'deinst-warnung', role: 'alert', hidden: true },
    el('p', {}, t('Ohne Sicherung sind deine Projekte danach unwiderruflich weg.')),
    el('label', { class: 'deinst-haken' }, ohneHaken, t('Ich weiß, dass die Projekte dann weg sind')));
  const zielZeile = el('div', { class: 'deinst-ziel' }, el('label', { for: 'deinst-ziel' }, t('Zip speichern in')), zielFeld);

  const weiter = el('button', { type: 'button', class: 'btn primary', id: 'deinst-weiter' }, t('Weiter'));
  const abbrechen = el('button', { type: 'button', class: 'btn', id: 'deinst-abbrechen', 'data-fokus': '' }, t('Abbrechen'));
  abbrechen.onclick = () => dlg.close();

  const projekteBlock = hat ? el('div', { class: 'deinst-projekte' },
    el('label', { class: 'deinst-haken' }, zipHaken, t('Projekte vorher als Zip sichern')),
    zielZeile,
    el('fieldset', { class: 'deinst-wahl' }, el('legend', {}, t('Deine Projekte ({anzahl})', { anzahl: pr.anzahl })), radios),
    warnung) : null;

  /** Alles, was von den Eingaben abhängt: Listen, Warnung, „Weiter“. */
  function aktualisieren() {
    z.zip = hat && zipHaken.checked;
    z.ziel = zielFeld.value;
    z.ohneZip = ohneHaken.checked;
    zielZeile.hidden = !z.zip;
    const loescht = hat && z.projekte === 'loeschen';
    warnung.hidden = !(loescht && !z.zip);
    const entfernte = zu.entfernt_wird.map((pfad) => code(pfad));
    if (loescht) entfernte.push(mitKnoten(t('Deine Projekte ({anzahl}) in {ordner}', { anzahl: pr.anzahl }), { ordner: code(pr.pfad) }));
    entfernt.replaceChildren(el('h3', {}, t('Das wird entfernt')), liste('entfernt', entfernte));
    if (hat && !loescht && pr.innen) entfernt.append(el('p', { class: 'klein muted' }, t('Der Ordner mit deinen Projekten bleibt erhalten, alles andere im genUt-Ordner wird entfernt.')));
    bleibt.replaceChildren(el('h3', {}, t('Das bleibt')),
      liste('bleibt', [
        ...(hat && !loescht ? [mitKnoten(t('Deine Projekte in {ordner}'), { ordner: code(pr.pfad) })] : []),
        ...(!hat ? [t('Es gibt keine Projekte.')] : []),
        t('{programme}: wird nie automatisch entfernt.', { programme: fremdNamen().join(', ') }),
      ]));
    const gesperrt = !!z.laeuft || (loescht && !z.zip && !ohneHaken.checked) || (z.zip && !zielFeld.value.trim());
    weiter.disabled = gesperrt;
    kastenZeichnen(kasten);
  }
  zipHaken.onchange = aktualisieren;
  ohneHaken.onchange = aktualisieren;
  zielFeld.oninput = aktualisieren;
  z.aktualisieren = aktualisieren;
  weiter.onclick = weiterKlick;
  aktualisieren();

  return el('div', { class: 'deinst-box' },
    titel(t('genUt deinstallieren')),
    meldungBox(), kasten, entfernt, bleibt, projekteBlock,
    el('p', {}, mitKnoten(t('genUt beendet sich dabei. Danach findest du einen Bericht in {ordner}.'), { ordner: code(z.zustand.schreibtisch || t('deinem Benutzerordner')) })),
    el('div', { class: 'reihe ende deinst-aktionen' }, abbrechen, weiter));
}

/** Kasten „Gerade läuft ein Vorgang“ mit Link zum Projekt (leer, wenn nichts läuft). */
function kastenZeichnen(kasten) {
  kasten.replaceChildren();
  kasten.hidden = !z.laeuft;
  if (!z.laeuft) return;
  kasten.append(t('Gerade läuft ein Vorgang. Warte, bis er fertig ist, oder brich ihn ab.'));
  const info = z.laeuftInfo;
  if (info && info.slug) {
    kasten.append(' ', el('a', { href: `#/p/${encodeURIComponent(info.slug)}`, onclick: () => dlg.close() },
      t('Zum Projekt {name}', { name: info.name || info.slug })));
  }
}

/** Zustand regelmäßig neu holen, solange ein Vorgang läuft; „Weiter“ wird frei, sobald er endet. */
async function neuPruefen(mitInfo = false) {
  const mein = z;
  if (!mein) return;
  try {
    if (mitInfo) {
      const jobs = await H.api('GET', '/jobs');
      const j = Array.isArray(jobs) ? jobs.find((x) => x.id === mein.laeuft) : null;
      if (z === mein && j) mein.laeuftInfo = { slug: j.slug, name: j.name };
    }
    const neu = await H.api('GET', '/deinstallation');
    if (z !== mein) return;
    mein.zustand = neu;
    mein.laeuft = neu.laeuft || null;
  } catch (e) { /* nächster Versuch */ }
  if (z !== mein) return;
  if (mein.schritt === 'fragen' && mein.aktualisieren) mein.aktualisieren();
  if (mein.laeuft) mein.timer = setTimeout(() => neuPruefen(false), NEU_PRUEFEN_MS);
}

async function weiterKlick() {
  z.meldung = null;
  if (!z.zip) { z.schritt = 'bestaetigen'; return zeichnen(); }
  const mein = z;
  dlg.querySelector('#deinst-weiter').disabled = true;
  try {
    const r = await H.api('POST', '/deinstallation/sicherung', { ziel: z.ziel.trim() });
    if (z !== mein) return;
    z.jobId = r.job;
  } catch (e) {
    if (z !== mein) return;
    z.meldung = { art: 'fehler', text: e.message };
    return zeichnen();
  }
  z.schritt = 'sichern';
  zeichnen();
  sichern();
}

/* ---- Schritt 2: Sicherung (Vorgang aus 008) ---- */

function sichernZeichnen() {
  const vorgang = el('div', { class: 'deinst-vorgang', id: 'deinst-vorgang' });
  z.vorgangEl = vorgang;
  z.sperre = true;
  return el('div', { class: 'deinst-box' }, titel(t('Projekte sichern')), vorgang,
    el('div', { class: 'reihe ende deinst-aktionen', id: 'deinst-sichern-aktionen' }));
}

async function sichern() {
  const mein = z;
  const e = await H.vorgang(mein.vorgangEl, mein.jobId, {
    rueckfrage: false,
    zusammenfassung: (ergebnis) => (ergebnis && ergebnis.zip
      ? `<p>${t('Zip gespeichert: <code>{zip}</code>', { zip: H.esc(ergebnis.zip) })}</p>` : null),
  });
  if (z !== mein) return;
  z.sperre = false;
  if (e.typ !== 'fertig') {
    // abgebrochen oder gescheitert: nichts wurde entfernt, zurück zu Schritt 1
    z.jobId = null;
    z.meldung = e.typ === 'abgebrochen'
      ? { art: 'info', text: t('Die Sicherung wurde abgebrochen. Es wurde nichts entfernt.') }
      : { art: 'fehler', text: [e.titel || e.text || t('Die Sicherung ist fehlgeschlagen.'), e.tipp, t('Es wurde nichts entfernt.')].filter(Boolean).join(' ') };
    z.schritt = 'fragen';
    return zeichnen();
  }
  z.zipPfad = e.ergebnis && e.ergebnis.zip;
  const aktionen = dlg.querySelector('#deinst-sichern-aktionen');
  const kopieren = el('button', { type: 'button', class: 'btn', id: 'deinst-pfad-kopieren' }, t('Pfad kopieren'));
  kopieren.onclick = () => inZwischenablage(z.zipPfad, kopieren);
  const abbrechen = el('button', { type: 'button', class: 'btn', id: 'deinst-abbrechen-2' }, t('Abbrechen'));
  abbrechen.onclick = () => dlg.close();
  const weiter = el('button', { type: 'button', class: 'btn primary', id: 'deinst-weiter-2', 'data-fokus': '' }, t('Weiter'));
  weiter.onclick = () => { z.schritt = 'bestaetigen'; zeichnen(); };
  aktionen.append(kopieren, abbrechen, weiter);
  weiter.focus();
}

/** Text in die Zwischenablage; geht das nicht (kein sicherer Kontext), bleibt der Pfad zum Markieren stehen. */
async function inZwischenablage(text, knopf) {
  const alt = knopf.textContent;
  try { await navigator.clipboard.writeText(text); knopf.textContent = t('✓ Kopiert'); }
  catch (e) { knopf.textContent = t('Kopieren geht hier nicht. Markiere den Text.'); }
  setTimeout(() => { if (knopf.isConnected) knopf.textContent = alt; }, 2500);
}

/* ---- Schritt 3: bestätigen ---- */

function bestaetigenZeichnen() {
  const zu = z.zustand, pr = zu.projekte, hat = pr.anzahl > 0;
  const loescht = hat && z.projekte === 'loeschen';
  const zeilen = [
    hat ? (loescht ? t('Deine Projekte ({anzahl}) werden gelöscht.', { anzahl: pr.anzahl }) : mitKnoten(t('Deine Projekte bleiben in {ordner}.'), { ordner: code(pr.pfad) })) : t('Es gibt keine Projekte.'),
    z.zipPfad ? mitKnoten(t('Sicherung: {ordner}'), { ordner: code(z.zipPfad) }) : (hat ? t('Keine Sicherung.') : null),
    mitKnoten(t('genUt wird entfernt aus {ordner}.'), { ordner: code(zu.wurzel) }),
  ].filter(Boolean);
  const abbrechen = el('button', { type: 'button', class: 'btn', id: 'deinst-abbrechen-3', 'data-fokus': '' }, t('Abbrechen'));
  abbrechen.onclick = () => dlg.close();
  const los = el('button', { type: 'button', class: 'btn gefahr', id: 'deinst-los' }, t('Jetzt deinstallieren'));
  los.onclick = () => starten(los, abbrechen);

  let fehler = null;
  if (z.fehler) {
    const befehl = zu.von_hand && zu.von_hand.befehl;
    const kopierKnopf = el('button', { type: 'button', class: 'btn klein', id: 'deinst-befehl-kopieren' }, t('Kopieren'));
    kopierKnopf.onclick = () => inZwischenablage(befehl, kopierKnopf);
    fehler = el('div', { class: 'deinst-meldung', role: 'alert', 'data-art': 'fehler', id: 'deinst-fehler' },
      el('p', {}, z.fehler),
      befehl ? el('div', { class: 'deinst-von-hand' },
        el('p', {}, t('So entfernst du genUt von Hand: Öffne ein Terminal bzw. die Eingabeaufforderung und gib ein:')),
        el('div', { class: 'deinst-befehl' }, code(befehl), kopierKnopf)) : null);
  }
  return el('div', { class: 'deinst-box' }, titel(t('Jetzt deinstallieren?')),
    liste('zusammenfassung', zeilen),
    el('p', {}, mitKnoten(t('genUt beendet sich dabei. Danach findest du einen Bericht in {ordner}.'), { ordner: code(z.zustand.schreibtisch || t('deinem Benutzerordner')) })),
    fehler,
    el('div', { class: 'reihe ende deinst-aktionen' }, abbrechen, los));
}

async function starten(los, abbrechen) {
  const mein = z;
  z.fehler = null; z.sperre = true;
  los.disabled = true; abbrechen.disabled = true; los.textContent = t('Wird gestartet …');
  const body = { projekte: z.projekte, sicherung: z.jobId, ohne_sicherung: z.ohneZip };
  try {
    const r = await H.api('POST', '/deinstallation/starten', body);
    letzteSeite(r);
  } catch (e) {
    if (z !== mein) return;
    z.sperre = false;
    // Der Server nennt bei einem Startfehler schon den ganzen Satz („Die Deinstallation konnte nicht gestartet werden …“)
    z.fehler = e.status === 500 && e.detail ? e.message
      : t('Die Deinstallation konnte nicht gestartet werden: {grund} genUt bleibt installiert.', { grund: e.message });
    zeichnen();
  }
}

/* ---- Schritt 4: letzte Seite ---- */

function letzteSeite(r) {
  H.alleStoppen();   // der Server beendet sich gleich: keine Abfragen, keine EventSources, kein Neuzeichnen mehr
  const seite = el('section', { class: 'deinst-ende karte', 'aria-labelledby': 'deinst-ende-t' },
    el('h2', { id: 'deinst-ende-t' }, t('genUt wird entfernt.')),
    el('p', {}, mitKnoten(t('Den Bericht findest du gleich unter {ordner}.'), { ordner: code(r.bericht) })),
    el('p', {}, t('Du kannst dieses Fenster jetzt schließen.')));
  if (z) z.sperre = false;
  if (dlg) dlg.close();
  schliessen();      // gleich entfernen: „close“ meldet der Browser erst verzögert, die letzte Seite stünde schon da
  document.querySelector('#app').replaceChildren(seite);
}

export async function start(hooks) {
  H = hooks;
  H.hilfe({ deinstallation: HILFE_TEXT });
  if (!document.querySelector('link[data-deinstallation]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/deinstallation.css'; l.dataset.deinstallation = '1';
    document.head.append(l);
  }
  H.bereich('einstellungen-daten', abschnitt);
}
