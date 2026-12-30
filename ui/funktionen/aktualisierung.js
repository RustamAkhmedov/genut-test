// Modul „aktualisierung“ (Feature 015): Leiste über der Kopfzeile, wenn es eine neuere Version gibt. Der Server fragt
// höchstens einmal am Tag nach; „Später“ blendet genau diese Version aus.
import { t } from '../sprache.js?v=20';
const el = (tag, klasse, text) => {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (text != null) e.textContent = text;
  return e;
};

function leisteZeigen(H, { version, url }) {
  const leiste = el('div', 'akt-leiste');
  leiste.setAttribute('role', 'region');
  leiste.setAttribute('aria-label', t('Neue Version'));
  leiste.append(el('p', null, t('Neue Version verfügbar ({version}). Deine Projekte bleiben beim Aktualisieren erhalten.', { version })));
  if (/^https:\/\//.test(url || '')) {
    const link = el('a', 'btn klein', t('Zur Download-Seite'));
    link.href = url; link.target = '_blank'; link.rel = 'noopener';
    leiste.append(link);
  }
  const spaeter = el('button', 'btn klein', t('Später'));
  spaeter.type = 'button';
  spaeter.addEventListener('click', async () => {
    try {
      await H.api('POST', '/aktualisierung/spaeter', { version });
      leiste.remove();
    } catch (e) { H.toast(e.message, true); }
  });
  leiste.append(spaeter);
  document.body.prepend(leiste);
}

export function start(H) {
  if (!document.querySelector('link[data-aktualisierung]')) {
    const l = document.createElement('link');
    l.rel = 'stylesheet'; l.href = '/ui/funktionen/aktualisierung.css'; l.dataset.aktualisierung = '1';
    document.head.appendChild(l);
  }
  // Nicht darauf warten: Die Prüfung darf 5 Sekunden dauern, die Oberfläche soll sofort da sein
  H.api('GET', '/aktualisierung').then((z) => { if (z.neu) leisteZeigen(H, z); }).catch(() => {});
}
