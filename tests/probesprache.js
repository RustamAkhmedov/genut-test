// Für tests/test_ui_sprache.py: meldet jeden sichtbaren Text, der nicht ganz in ⟦…⟧ steht (Probe-Sprache `xx`), über
// window.__fund. Nicht durch t() gelaufen heißt: Er bliebe auf Englisch deutsch.
(() => {
  const gesehen = new Set();
  const ohneKlammern = (text) => {
    let tiefe = 0, rest = '';
    for (const z of text) { if (z === '⟦') tiefe++; else if (z === '⟧') tiefe = Math.max(0, tiefe - 1); else if (!tiefe) rest += z; }
    return rest;
  };
  const melden = (text, el, art) => {
    const rest = ohneKlammern(text).trim();
    if (!/[A-Za-zÄÖÜäöü]{3}/.test(rest) || gesehen.has(art + rest)) return;
    gesehen.add(art + rest);
    const weg = [];
    for (let e = el, i = 0; e && i < 3; i++, e = e.parentElement) weg.unshift(e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().replace(/\s+/g, '.') : ''));
    window.__fund(JSON.stringify([rest.slice(0, 200), art, weg.join(' > '), location.hash]));
  };
  // Ein Satz mit <strong> besteht aus mehreren Textknoten: Klammern, die im selben Absatz davor offen sind, zählen mit
  const mitDavor = (n) => {
    const absatz = n.parentElement.closest('p,li,div,td,dd,label,button,h1,h2,h3,summary') || n.parentElement;
    const lauf = document.createTreeWalker(absatz, NodeFilter.SHOW_TEXT);
    let tiefe = 0;
    for (let x = lauf.nextNode(); x && x !== n; x = lauf.nextNode()) for (const z of x.data) tiefe += z === '⟦' ? 1 : z === '⟧' ? -1 : 0;
    return '⟦'.repeat(Math.max(0, tiefe)) + n.data;
  };
  const durchgehen = (n) => {
    if (n.nodeType === Node.TEXT_NODE) {
      if (n.parentElement && !n.parentElement.closest('script,style,mjx-container,svg,pre,code,textarea,.knoten .txt,.wh-prosa,.ab-prosa,.ab-thema')) melden(mitDavor(n), n.parentElement, 'text');
      return;
    }
    if (n.nodeType !== Node.ELEMENT_NODE) return;
    for (const a of ['title', 'aria-label', 'placeholder', 'alt']) if (n.hasAttribute(a) && !n.closest('mjx-container')) melden(n.getAttribute(a), n, a);
    n.childNodes.forEach(durchgehen);
  };
  window.__probe = () => durchgehen(document.body);
  let uhr = 0;
  const los = () => {
    window.__probe();
    new MutationObserver(() => { clearTimeout(uhr); uhr = setTimeout(window.__probe, 30); })
      .observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['title', 'aria-label', 'placeholder'] });
  };
  if (document.body) los(); else addEventListener('DOMContentLoaded', los);
})();
