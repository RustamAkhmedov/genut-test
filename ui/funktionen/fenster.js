// Modul „fenster“ (Feature 013, specs/013-app-fenster/contracts/ui.md).
// Puls: sagt dem Server jede Minute, dass noch eine genut-Seite offen ist. Ohne eigenes Fenster (Ersatz-Tab, macOS)
// beendet sich genUt, wenn er 10 Minuten ausbleibt. Fehler sind egal: Der nächste Puls kommt gleich.
// Browser-Leiste: Im Ersatz-Tab (weder Chrome noch Edge gefunden) steht über der Kopfzeile, was damit besser geht.
import { t } from '../sprache.js?v=18';
const TAKT_MS = 60000;
const ZU = 'genut.browser_leiste_zu';   // „×“: bis genUt (und damit der Tab) neu startet

let H = null;

function puls() {
  fetch('/api/fenster/puls', { method: 'POST', headers: { 'X-Genut': '1' } }).catch(() => {});
}

const el = (tag, klasse, text) => {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
};

const istLinux = () => /linux/i.test(navigator.userAgentData?.platform || navigator.platform || '') && !/android/i.test(navigator.userAgent);

function leisteZeigen(download) {
  const leiste = el('div', 'fen-leiste');
  leiste.setAttribute('role', 'region');
  leiste.setAttribute('aria-label', t('Hinweis zum Browser'));
  const text = el('p');
  text.append(el('strong', null, t('Mit Chrome oder Edge bekommst du ein eigenes Fenster und die Spracherkennung.')));
  if (istLinux()) text.append(' ', el('small', null, t('Oder über die Paketverwaltung deines Systems.')));
  leiste.append(text);
  if (/^https:\/\//.test(download || '')) {
    const link = el('a', 'btn klein', t('Chrome herunterladen'));
    link.href = download; link.target = '_blank'; link.rel = 'noopener';
    leiste.append(link);
  }
  const nie = el('button', 'btn klein', t('Nicht mehr zeigen'));
  nie.type = 'button';
  nie.addEventListener('click', async () => {
    try {
      await H.api('POST', '/hinweise/bestaetigen', { kennung: 'leiste:browser', version: 1 });
      leiste.remove();
    } catch (e) { H.toast(e.message, true); }
  });
  const zu = el('button', 'btn klein fen-zu', '×');
  zu.type = 'button';
  zu.setAttribute('aria-label', t('Hinweis schließen'));
  zu.addEventListener('click', () => {
    try { sessionStorage.setItem(ZU, '1'); } catch (e) { /* dann kommt sie beim Neuladen wieder */ }
    leiste.remove();
  });
  leiste.append(nie, zu);
  document.body.prepend(leiste);
}

async function leistePruefen() {
  try { if (sessionStorage.getItem(ZU)) return; } catch (e) { /* ohne Speicher einfach zeigen */ }
  let z;
  try { z = await H.api('GET', '/fenster/zustand'); } catch (e) { return; }
  if (z.leiste) leisteZeigen(z.download);
}

export function start(hooks) {
  H = hooks;
  if (!document.querySelector('link[data-fenster]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/fenster.css'; l.dataset.fenster = '1';
    document.head.appendChild(l);
  }
  leistePruefen();
  puls();
  setInterval(puls, TAKT_MS);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') puls(); });
}
