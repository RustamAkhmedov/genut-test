/* genUt-Website: Menü, hell/dunkel, Systemerkennung, Kopieren, Szene, Suche. Ohne Bibliotheken; die Seite geht auch ohne dieses Skript. */
(() => {
  const $ = (s, o = document) => o.querySelector(s), $$ = (s, o = document) => [...o.querySelectorAll(s)];
  const wurzel = document.documentElement, EN = wurzel.lang === 'en', L = (de, en) => EN ? en : de, komma = (z, n = 3) => L(z.toFixed(n).replace('.', ','), z.toFixed(n));

  /* Menü (schmal) */
  const menue = $('.menue'), leiste = $('.leiste');
  const zu = () => { leiste.classList.remove('offen'); menue.setAttribute('aria-expanded', 'false'); };
  menue.onclick = () => menue.setAttribute('aria-expanded', String(leiste.classList.toggle('offen')));
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && leiste.classList.contains('offen')) { zu(); menue.focus(); } });

  /* hell/dunkel */
  const systemDunkel = matchMedia('(prefers-color-scheme:dark)');
  const istDunkel = () => (wurzel.dataset.modus ? wurzel.dataset.modus === 'dunkel' : systemDunkel.matches);
  const modusSagen = () => $('.modus').setAttribute('aria-pressed', String(istDunkel()));
  modusSagen(); systemDunkel.addEventListener('change', modusSagen);
  $('.modus').onclick = () => {
    wurzel.dataset.modus = istDunkel() ? 'hell' : 'dunkel'; modusSagen();
    try { localStorage.setItem('genut-modus', wurzel.dataset.modus); } catch (e) { /* ohne Speicher gilt es nur für diese Seite */ }
  };

  /* Sprache wechseln, ohne die Stelle zu verlieren (die Anker heißen in beiden Sprachen gleich) */
  $('.sprache').onclick = (e) => { e.currentTarget.hash = location.hash; };

  /* Kopieren */
  const kopieren = async (text, knopf) => {
    const alt = knopf.textContent;
    try { await navigator.clipboard.writeText(text); knopf.textContent = L('Kopiert', 'Copied'); } catch (e) { knopf.textContent = L('Geht nicht', 'Not possible'); }
    knopf.classList.add('fertig');
    setTimeout(() => { knopf.textContent = alt; knopf.classList.remove('fertig'); }, 1600);
  };
  $$('[data-kopieren]').forEach((k) => { k.onclick = () => kopieren(k.dataset.kopieren, k); });

  /* System erkennen */
  const a = navigator.userAgent, handy = /Android|iPhone|iPad|iPod/.test(a) || (/Mac/.test(a) && navigator.maxTouchPoints > 1);
  const system = handy ? '' : /Windows/.test(a) ? 'windows' : /Mac/.test(a) ? 'macos' : /Linux|X11/.test(a) ? 'linux' : '';
  if (handy) wurzel.classList.add('am-handy');
  if (system) $$('[data-system=' + system + ']').forEach((z) => { z.classList.add('erkannt'); z.parentElement.classList.add('hat-erkannt'); z.parentElement.prepend(z); });
  $$('[data-teilen]').forEach((k) => {
    k.onclick = () => { const url = new URL(k.dataset.teilen, location.href).href; if (navigator.share) navigator.share({ title: 'genUt', url }).catch(() => {}); else kopieren(url, k); };
  });

  /* Sprung zu einer zugeklappten Frage */
  const aufklappen = () => { const z = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1))); if (z && z.tagName === 'DETAILS') { z.open = true; z.scrollIntoView(); } };
  addEventListener('hashchange', aufklappen); aufklappen();

  /* Beim Scrollen: Teile treten einmal auf, Schlaufen wachsen mit */
  const ruhig = matchMedia('(prefers-reduced-motion:reduce)');
  if (!ruhig.matches) {
    /* Überschrift erst beim Auftritt in Wörter zerlegen, mit genau den Umbrüchen, die gerade da sind; danach kommt der alte Inhalt zurück */
    const zerlegen = (h) => {
      const alt = [...h.childNodes].map((n) => n.cloneNode(true)), lauf = document.createTreeWalker(h, NodeFilter.SHOW_TEXT), texte = [], neu = [];
      while (lauf.nextNode()) texte.push(lauf.currentNode);
      let zeile = 0, unten = null;
      for (const t of texte) {
        const teile = []; let stelle = 0;
        for (const w of t.data.split(/(\s+)/)) {
          if (w.trim()) {
            const r = document.createRange(); r.setStart(t, stelle); r.setEnd(t, stelle + w.length);
            const l = r.getClientRects()[0], umbruch = unten !== null && l.top > unten - l.height * .4;
            if (umbruch) { zeile++; teile.push(document.createElement('br')); }
            if (umbruch || unten === null) unten = l.bottom;
            const aussen = document.createElement('i'), innen = document.createElement('i');
            aussen.className = 'wort'; innen.textContent = w; aussen.style.setProperty('--z', zeile); aussen.append(innen); teile.push(aussen);
          } else if (w) teile.push(w);
          stelle += w.length;
        }
        neu.push([t, teile]);
      }
      for (const [t, teile] of neu) t.replaceWith(...teile);
      h.classList.remove('roll'); h.classList.add('zeilen'); void h.offsetWidth;
      return alt;
    };
    const wartet = new Set();
    const zeigen = (e, i) => {
      if (!wartet.delete(e)) return;
      auge.unobserve(e);
      const alt = e.tagName === 'H2' ? zerlegen(e) : null;
      e.style.setProperty('--i', i); e.classList.add('da');
      setTimeout(() => { if (alt) e.replaceChildren(...alt); e.classList.remove('roll', 'zeilen', 'da'); e.style.removeProperty('--i'); }, 1500 + i * 70);
    };
    const auge = new IntersectionObserver((es) => es.filter((x) => x.isIntersecting).forEach((x, i) => zeigen(x.target, Math.min(i, 7))), { rootMargin: '0px 0px -8% 0px' });
    const unten = $$('.abschnitt h2,.rand,.paare>div,.ablauf li,.runde-rahmen,.buehne figure,.faecher p,.system,.liste li,.fragen .frage,.stapel tbody tr,.abschnitt .mehr,.vermerk').filter((e) => e.getBoundingClientRect().top > innerHeight);
    for (const e of unten) { wartet.add(e); e.classList.add('roll'); auge.observe(e); }
    const alles = () => [...wartet].forEach((e) => zeigen(e, 0));
    addEventListener('beforeprint', alles);

    /* Schlaufen und Fotos hängen am Scrollen (--p von 0 bis 1): Lage einmal messen, dann nur rechnen; [Auswahl, Beginn, Ende] in Anteilen des Wegs durchs Fenster */
    const wege = [['.schlaufen', .08, .62], ['.ablauf-bild', 0, .38], ['.handys .bild', 0, .45]];
    let teile = [], dran = 0;
    const rollen = () => {
      const y = Math.max(scrollY, 0), h = innerHeight;
      for (const t of teile) t.e.style.setProperty('--p', (t.kopf ? Math.min(y / (h * .5), 1) : Math.min(Math.max(((y + h - t.oben) / (h + t.hoch) - t.von) / (t.bis - t.von), 0), 1)).toFixed(3));
      if (y + h >= wurzel.scrollHeight - 4) alles();
    };
    const messen = () => {
      wurzel.classList.remove('rollt');     // ohne Drehung und Versatz messen
      teile = wege.flatMap(([auswahl, von, bis]) => $$(auswahl).map((e) => { const r = e.getBoundingClientRect(); return { e, von, bis, oben: r.top + scrollY, hoch: r.height, kopf: e.matches('.kopf-schlaufen') }; })).filter((t) => t.hoch);
      rollen(); wurzel.classList.add('rollt');
    };
    addEventListener('scroll', () => { dran = dran || requestAnimationFrame(() => { dran = 0; rollen(); }); }, { passive: true });
    wurzel.classList.add('neu'); messen(); setTimeout(() => wurzel.classList.remove('neu'), 1800);
    new ResizeObserver(messen).observe(document.body);
    ruhig.addEventListener('change', () => location.reload());
  }

  /* Unterricht: Kreis. Der Strich zur nächsten Station gibt den Takt (animationend), so halten Zeigen, Tastatur und „Anhalten“ alles an */
  const runde = $('.runde');
  if (runde) {
    const stationen = $$('li', runde), boegen = $$('.bogen', runde), halt = $('.halt');
    const an = (n) => [stationen, boegen].forEach((l) => l.forEach((e, i) => e.classList.toggle('an', i === n)));
    stationen.forEach((e, i) => { $('button', e).onclick = () => { an(-1); void runde.offsetWidth; an(i); }; });
    if (!ruhig.matches) {
      an(0); halt.hidden = false;
      runde.addEventListener('animationend', (e) => { const i = boegen.indexOf(e.target); if (i >= 0) an((i + 1) % boegen.length); });
      halt.onclick = () => { halt.textContent = runde.classList.toggle('steht') ? L('Weiter', 'Resume') : L('Anhalten', 'Pause'); };
      new IntersectionObserver(([x]) => runde.classList.toggle('laeuft', x.isIntersecting), { threshold: .35 }).observe(runde);
    }
  }

  /* Suche der Hilfe */
  const feld = $('#suche');
  if (feld) {
    // „Schlüssel“, „Schluessel“ und „Schlussel“ finden dasselbe
    const norm = (t) => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ß/g, 'ss').replace(/([aou])e/g, '$1');
    const eintraege = $$('[data-suche]').map((e) => [e, norm(`${e.textContent} ${e.dataset.worte || ''}`)]);
    const suchen = () => {
      const woerter = norm(feld.value).split(/\s+/).filter(Boolean); let n = 0;
      for (const [e, t] of eintraege) { e.hidden = !woerter.every((w) => t.includes(w)); n += !e.hidden; }
      $$('[data-gruppe]').forEach((g) => { g.classList.toggle('sucht', woerter.length > 0); g.hidden = !$$('[data-suche]', g).some((e) => !e.hidden); });
      $('#treffer').textContent = !woerter.length ? '' : n ? `${n} ${n === 1 ? L('Eintrag', 'answer') : L('Einträge', 'answers')}` : L('Nichts gefunden. Probier ein kürzeres Wort, zum Beispiel „Schlüssel“.', 'Nothing found. Try a shorter word, for example “key”.');
    };
    feld.oninput = suchen; if (feld.value) suchen();
  }

  /* Die Szene auf der Startseite */
  const szene = $('.szene');
  if (!szene) return;
  let uhr;
  const fertig = () => { clearTimeout(uhr); szene.classList.remove('spielt'); };
  const laeuft = () => { uhr = setTimeout(fertig, 6600); };
  if (szene.classList.contains('spielt')) laeuft();
  $('.demo', szene).addEventListener('focusin', fertig);
  $('.nochmal', szene).onclick = () => { if (matchMedia('(prefers-reduced-motion:reduce)').matches) return; fertig(); void szene.offsetWidth; szene.classList.add('spielt'); laeuft(); };

  const reiter = $$('[role=tab]', szene);
  const zeigen = (r, fokus) => {
    for (const x of reiter) { const an = x === r; x.setAttribute('aria-selected', an); x.tabIndex = an ? 0 : -1; $('#' + x.getAttribute('aria-controls')).hidden = !an; }
    if (fokus) r.focus();
  };
  reiter.forEach((r, i) => {
    r.onclick = () => zeigen(r);
    r.onkeydown = (e) => {
      const z = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: reiter.length - 1 }[e.key];
      if (z !== undefined) { e.preventDefault(); zeigen(reiter.at(z % reiter.length), true); }
    };
  });

  /* Lernen: obere Grenze b verschieben */
  const regler = $('#grenze');
  const zeichnen = () => {
    const b = +regler.value, x = 24 + b * 86;   // die Parabel ist genau eine quadratische Bézierkurve
    $('.flaeche', szene).setAttribute('d', `M24 104Q${24 + b * 43} 104 ${x} ${104 - b * b * 10}V104Z`);
    const t = komma(b, 1).replace(/[.,]0$/, '');
    $$('.wert-b', szene).forEach((e) => { e.textContent = t; });
    $('.wert-a', szene).textContent = komma(b ** 3 / 3);
    regler.setAttribute('aria-valuetext', `${L('Obere Grenze', 'Upper limit')} ${t}, ${L('Fläche', 'area')} ${komma(b ** 3 / 3)}`);
  };
  regler.oninput = zeichnen; zeichnen();

  /* Aufgaben: Lösungsweg aufdecken */
  const schritte = $$('#t-aufgaben li'), weg = $('#aufdecken'); let offen = 0;
  weg.onclick = () => {
    offen = offen === schritte.length ? 0 : offen + 1;
    schritte.forEach((s, i) => { s.classList.toggle('auf', i < offen); s.setAttribute('aria-hidden', i >= offen); });
    $('#t-aufgaben .geprueft').style.visibility = offen === schritte.length ? 'visible' : 'hidden';
    weg.textContent = offen === schritte.length ? L('Von vorne', 'Start over') : offen ? L('Nächster Schritt', 'Next step') : L('Lösungsweg aufdecken', 'Show the solution');
  };
  schritte.forEach((s) => s.setAttribute('aria-hidden', 'true'));

  /* Karten und Quiz */
  const karte = $('.dreh', szene);
  karte.onclick = () => karte.setAttribute('aria-pressed', karte.getAttribute('aria-pressed') !== 'true');
  $$('.antworten button', szene).forEach((k) => {
    k.onclick = () => {
      $$('.antworten button', szene).forEach((x) => { x.className = x.dataset.r ? 'richtig' : x === k ? 'falsch' : ''; });
      $('#antwort').textContent = k.dataset.r ? L('Stimmt. 2³ geteilt durch 3 ist 8/3.', 'Correct. 2³ divided by 3 is 8/3.') : k.dataset.warum;
    };
  });
})();
