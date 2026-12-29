// gen_Ut – kurze Tour beim ersten Start (Feature 010, research R10, contracts/ui.md „Tour“).
// driver.js (MIT, mitgeliefert unter ui/vendor/driver/) wird erst geladen, wenn die Tour startet. Alle Texte sind fest
// im Code, nichts kommt aus Dateien oder vom Server. Am Ende (Fertig, Überspringen, Escape) merkt sich der Server,
// dass die Tour gesehen wurde (`POST /api/hinweise/tour`).
import { t } from './sprache.js?v=18';

let laden = null;      // Promise: Skript und Stil sind geladen
let aktiv = false;     // läuft gerade eine Tour?

function ressourcenLaden() {
  if (window.driver && window.driver.js) return Promise.resolve();
  if (laden) return laden;
  laden = new Promise((ok, fehl) => {
    const stil = document.createElement('link');
    stil.rel = 'stylesheet'; stil.href = '/ui/vendor/driver/driver.css';
    const skript = document.createElement('script');
    skript.src = '/ui/vendor/driver/driver.js.iife.js';
    skript.onload = () => ok();
    skript.onerror = () => { laden = null; fehl(new Error(t('Die Tour konnte nicht geladen werden.'))); };
    document.head.append(stil, skript);
  });
  return laden;
}

const sichtbar = (el) => !!el && el.getClientRects().length > 0 && !el.closest('[hidden]');

/** Wartet, bis die Projektliste gezeichnet ist (Ziel der Schritte 2 und 3). */
async function projektlisteAbwarten() {
  if (location.hash !== '' && location.hash !== '#/' && location.hash !== '#') location.hash = '#/';
  for (let i = 0; i < 60; i++) {
    if (sichtbar(document.querySelector('[data-tour="neu"]'))) return true;
    await new Promise((r) => setTimeout(r, 100));
  }
  return false;
}

/** Die fünf Schritte; fehlt oder versteckt sich ein Element (z. B. der KI-Schalter bei nur einer KI), entfällt der Schritt. */
function schritte() {
  const alle = [
    { el: '.ki-schalter', titel: t('KI wählen'), text: t('Hier wählst du, welche KI deine Fotos liest und die Lernseite schreibt.'), seite: 'bottom' },
    { el: '[data-tour="neu"]', titel: t('Neues Projekt'), text: t('Mit „Neues Projekt“ legst du für jedes Thema ein Projekt an.'), seite: 'bottom' },
    { el: '[data-tour="schritte"]', titel: t('So geht’s'), text: t('Jedes Projekt geht in Schritten: Fotos → Transkripte → Generieren → Vorschau.'), seite: 'bottom' },
    { el: '.hilfe-q', titel: t('Hilfe'), text: t('Wo ein ? steht, bekommst du eine kurze Erklärung.'), seite: 'bottom' },
    { el: 'nav a[href^="#/einstellungen"]', titel: t('Einstellungen'), text: t('Unter Einstellungen änderst du KI, Farben und Standards – und startest diese Tour neu.'), seite: 'bottom' },
  ];
  return alle
    .map((s) => ({ s, element: document.querySelector(s.el) }))
    .filter(({ element }) => sichtbar(element))
    .map(({ s, element }) => ({ element, popover: { title: s.titel, description: s.text, side: s.seite, align: 'start' } }));
}

async function fertigMelden() {
  try { await fetch('/api/hinweise/tour', { method: 'POST', headers: { 'X-Genut': '1' } }); } catch (e) { /* beim nächsten Mal wieder */ }
}

/** Startet die Tour auf der Projektliste. `false`, wenn sie nicht starten kann (Dialog offen, läuft schon, nichts zu zeigen). */
export async function tourStarten() {
  if (aktiv) return false;
  if (document.querySelector('dialog[open]')) return false;   // erst nach dem Hinweis bzw. Dialog
  aktiv = true;
  try {
    await ressourcenLaden();
    if (!(await projektlisteAbwarten())) { aktiv = false; return false; }
    const liste = schritte();
    if (!liste.length) { aktiv = false; return false; }
    const d = window.driver.js.driver({
      showProgress: true, progressText: t('{nr} von {anzahl}', { nr: '{{current}}', anzahl: '{{total}}' }),
      nextBtnText: t('Weiter'), prevBtnText: t('Zurück'), doneBtnText: t('Fertig'),
      allowClose: true, allowKeyboardControl: true, popoverClass: 'genut-tour',
      overlayOpacity: 0.55, stagePadding: 6, smoothScroll: false,
      steps: liste,
      // „Überspringen“ neben „Weiter“ (Escape und das × tun dasselbe): die Tour gilt danach als gesehen
      onPopoverRender: (popover) => {
        popover.closeButton?.setAttribute('aria-label', t('Schließen'));
        if (popover.footerButtons.querySelector('.genut-ueberspringen')) return;
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'genut-ueberspringen'; b.textContent = t('Überspringen');
        b.addEventListener('click', () => d.destroy());
        popover.footerButtons.prepend(b);
      },
      onDestroyed: () => { aktiv = false; fertigMelden(); },
    });
    d.drive();
    return true;
  } catch (e) {
    aktiv = false;
    throw e;
  }
}
