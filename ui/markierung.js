// Markierungen im Transkript (Feature 012). Zwilling von genut/markierung.py: gleiche Regeln, gleiche Falltabelle
// (tests/fixtures/markierungen.json). Dazu `umschalten` für den Knopf „Markieren“.
//
// Kennzeichen: <mark>…</mark> inline oder als Block (eine Zeile nur <mark>, Inhalt, eine Zeile nur </mark>).
// In Code-Zäunen, Inline-Code und TeX ist <mark> normaler Text und zählt nicht.

const PLATZ = "\ue000";   // ersetzt geschützte Zeichen (Code, TeX); Zeilenumbrüche bleiben
const TAG = /<\/?mark>/gi;
const BLOCK_AUF = /^[ \t\r]*<mark>[ \t\r]*$/i;
const BLOCK_ZU = /^[ \t\r]*<\/mark>[ \t\r]*$/i;

// ---- Anfang und Ende in einem Durchgang finden (Zwilling von genut/textstellen.py).

// Nächstes Vorkommen ab einer Position oder -1. Die Positionen je Suchtext dürfen nur wachsen.
function suche(text) {
  const stand = new Map();
  return (was, pos) => {
    let p = stand.get(was);
    if (p === -1 || p >= pos) return p;
    if (typeof was === "string") p = text.indexOf(was, pos);
    else { was.lastIndex = pos; const m = was.exec(text); p = m ? m.index : -1; }
    stand.set(was, p);
    return p;
  };
}

// TeX-Stellen als [von, bis]: \(…\) und \[…\] mit mindestens `min` Zeichen Inhalt, auch über Zeilen hinweg.
export function texStellen(text, min = 1) {
  const ab = suche(text), aus = [];
  for (let pos = 0; ;) {
    const a = ab("\\(", pos), b = ab("\\[", pos);
    if (a < 0 && b < 0) return aus;
    const rund = a >= 0 && (b < 0 || a < b), von = rund ? a : b;
    const ende = ab(rund ? "\\)" : "\\]", von + 2 + min);
    if (ende < 0) pos = von + 1;
    else { aus.push([von, ende + 2]); pos = ende + 2; }
  }
}

// text mit neu(stück) statt jeder Stelle [von, bis]
export function ersetzeStellen(text, stellen, neu) {
  const teile = [];
  let pos = 0;
  for (const [von, bis] of stellen) { teile.push(text.slice(pos, von), neu(text.slice(von, bis))); pos = bis; }
  teile.push(text.slice(pos));
  return teile.join("");
}

// Bereiche, in denen <mark> normaler Text ist: TeX in einer Zeile, abgesetztes TeX bis zur nächsten Leerzeile, Inline-Code
export function geschuetzt(text) {
  const ab = suche(text), aus = [], leerzeile = /\n[ \t]*\n/g;
  const laeufe = [...text.matchAll(/`+/g)].map((m) => [m.index, m[0].length]);
  const naechster = [], letzter = new Map();   // der nächste gleich lange Lauf
  for (let i = laeufe.length - 1; i >= 0; i--) { naechster[i] = letzter.get(laeufe[i][1]) ?? -1; letzter.set(laeufe[i][1], i); }
  let lauf = 0;
  for (let pos = 0; ;) {
    while (lauf < laeufe.length && (laeufe[lauf][0] < pos || laeufe[lauf][1] > 2)) lauf++;
    const a = ab("\\(", pos), b = ab("\\[", pos), c = lauf < laeufe.length ? laeufe[lauf][0] : -1;
    const da = [a, b, c].filter((x) => x >= 0);
    if (!da.length) return aus;
    const von = Math.min(...da);
    let bis = -1;
    if (von === c) {
      if (naechster[lauf] >= 0) {
        const [start, laenge] = laeufe[naechster[lauf]], zeile = ab("\n", von + laenge);
        if (zeile < 0 || zeile > start) bis = start + laenge;
      }
    } else {
      const ende = ab(von === a ? "\\)" : "\\]", von + 2), halt = ab(von === a ? "\n" : leerzeile, von + 2);
      if (ende >= 0 && (halt < 0 || halt > ende)) bis = ende + 2;
    }
    if (bis < 0) pos = von + 1;
    else { aus.push([von, bis]); pos = bis; }
  }
}

// Paare <mark>…</mark> einer Zeile als [von, bis, Inhalt], vom ersten offenen Kennzeichen bis zum nächsten Ende
function inlinePaare(zeile) {
  const aus = [];
  let offen = null;
  for (const m of zeile.matchAll(TAG)) {
    if (m[0][1] !== "/") offen ??= m.index;
    else if (offen !== null) { aus.push([offen, m.index + 7, zeile.slice(offen + 6, m.index)]); offen = null; }
  }
  return aus;
}

// `## Titel ##` → [2, "Titel"] oder null, wie genut/einlesen.py `ueberschrift`
export function ueberschrift(zeile) {
  const m = /^(#{1,6})\s/.exec(zeile);
  if (!m) return null;
  const text = zeile.slice(m[0].length).trimStart();
  if (!text) return zeile.length > m[0].length ? [m[1].length, zeile[zeile.length - 1]] : null;
  let ohne = text.trimEnd(), n = ohne.length;
  while (n && ohne[n - 1] === "#") n--;
  ohne = ohne.slice(0, n).trimEnd();
  return [m[1].length, ohne || text[0]];
}

// Alle Überschriften außerhalb von Code-Zäunen mit Ebene, Zeilenbereich und Textlänge des Abschnitts
export function ueberschriften(md) {
  const zeilen = md.split("\n"), aus = [], summe = [0];
  let code = false;
  zeilen.forEach((z, i) => {
    summe.push(summe[i] + z.length);
    if (z.trim().startsWith("```")) { code = !code; return; }
    const u = code ? null : ueberschrift(z);
    if (u) aus.push({ zeile: i, ebene: u[0], text: ohneKennzeichenZeile(u[1]) });   // ohne <mark> (012, R6)
  });
  const ende = Array(7).fill(zeilen.length);   // je Ebene: Zeile der nächsten gleich hohen oder höheren Überschrift
  for (let i = aus.length - 1; i >= 0; i--) {
    const u = aus[i];
    u.ende = ende[u.ebene];
    u.zeichen = summe[u.ende] - summe[u.zeile + 1];
    ende.fill(u.zeile, u.ebene);
  }
  return aus;
}

const platzhalter = (s) => s.replace(/[^\r\n]/g, PLATZ);
const ohneTags = (s) => s.replace(TAG, "");

// Zustand je Zeile bezüglich eines Code-Zauns: 0 außerhalb, 1 öffnende Zeile, 2 innen, 3 schließende Zeile
function zaunZustaende(zeilen) {
  const z = [];
  let innen = false;
  for (const zeile of zeilen) {
    if (zeile.trim().startsWith("```")) {
      z.push(innen ? 3 : 1);
      innen = !innen;
    } else {
      z.push(innen ? 2 : 0);
    }
  }
  return z;
}

// Wie md, aber Code-Zäune, Inline-Code und TeX bestehen nur aus Platzhalterzeichen (gleiche Länge).
function maske(md) {
  const zeilen = md.split("\n");
  const zust = zaunZustaende(zeilen);
  for (let i = 0; i < zeilen.length; i++) if (zust[i]) zeilen[i] = platzhalter(zeilen[i]);
  const text = zeilen.join("\n");
  return ersetzeStellen(text, geschuetzt(text), platzhalter);
}

// Zählende Markierungen mit ihrer Lage: { art: "inline"|"block", von, bis, ... } (Offsets in md)
function finde(md) {
  const m = maske(md).split("\n");
  const starts = [];
  let pos = 0;
  for (const z of m) { starts.push(pos); pos += z.length + 1; }
  const out = [];
  let offen = null;
  for (let i = 0; i < m.length; i++) {
    const z = m[i];
    if (BLOCK_AUF.test(z)) {
      if (offen === null) offen = i;
    } else if (BLOCK_ZU.test(z)) {
      if (offen !== null) {
        if (m.slice(offen + 1, i).some((x) => ohneTags(x).trim())) {
          out.push({ art: "block", zeileVon: offen, zeileBis: i, von: starts[offen], bis: starts[i] + z.length });
        }
        offen = null;
      }
    } else {
      for (const [von, bis, inhalt] of inlinePaare(z)) {
        if (ohneTags(inhalt).trim()) out.push({ art: "inline", zeile: i, von: starts[i] + von, bis: starts[i] + bis });
      }
    }
  }
  return { treffer: out, zeilen: m, starts };
}

export function anzahl(md) {
  return finde(md).treffer.length;
}

// Entfernt alle Kennzeichen außerhalb von Code und TeX: Zeilen, die nur aus Kennzeichen bestehen, ganz, sonst die Tags.
export function ohneKennzeichen(md) {
  const m = maske(md).split("\n");
  const aus = [];
  md.split("\n").forEach((z, i) => {
    const treffer = [...m[i].matchAll(TAG)];
    if (!treffer.length) { aus.push(z); return; }
    if (!ohneTags(m[i]).trim()) return;
    let pos = 0;
    const teile = [];
    for (const t of treffer) { teile.push(z.slice(pos, t.index)); pos = t.index + t[0].length; }
    teile.push(z.slice(pos));
    aus.push(teile.join(""));
  });
  return aus.join("\n");
}

// Für Überschriftstexte: Tags weg, Rand bereinigt.
export function ohneKennzeichenZeile(text) {
  let pos = 0;
  const teile = [];
  for (const t of maske(text).matchAll(TAG)) { teile.push(text.slice(pos, t.index)); pos = t.index + t[0].length; }
  teile.push(text.slice(pos));
  return teile.join("").trim();
}

// Entfernt die Bereiche [von, bis) aus text und rechnet Positionen um.
function entferne(text, bereiche, positionen) {
  const sortiert = [...bereiche].sort((a, b) => a[0] - b[0]);
  let neu = "";
  let pos = 0;
  for (const [von, bis] of sortiert) { neu += text.slice(pos, von); pos = bis; }
  neu += text.slice(pos);
  const umrechnen = (p) => {
    let weg = 0;
    for (const [von, bis] of sortiert) {
      if (p >= bis) weg += bis - von;
      else if (p > von) weg += p - von;
    }
    return p - weg;
  };
  return { text: neu, positionen: positionen.map(umrechnen) };
}

function innerhalbCode(maskeText, pos) {
  return pos > 0 && pos < maskeText.length && maskeText[pos - 1] === PLATZ && maskeText[pos] === PLATZ;
}

// Knopf „Markieren“. Liefert { text, anfang, ende } (neuer Text und neue Auswahl) oder null, wenn nichts zu tun ist:
// - Auswahl in einer Zeile → <mark>Auswahl</mark>
// - Auswahl über mehrere Zeilen → auf ganze Zeilen erweitert, <mark> davor und </mark> danach je als eigene Zeile
// - Cursor oder Auswahl in einer zählenden Markierung → deren Kennzeichen werden entfernt
// - in Code oder ohne etwas Sinnvolles → null
export function umschalten(text, anfang, ende) {
  if (anfang > ende) [anfang, ende] = [ende, anfang];
  anfang = Math.max(0, Math.min(anfang, text.length));
  ende = Math.max(0, Math.min(ende, text.length));
  const m = maske(text);
  const { treffer } = finde(text);

  // 1) Liegt der Cursor oder die ganze Auswahl in einer Markierung: entfernen
  const drin = treffer.find((t) => anfang >= t.von && ende <= t.bis);
  if (drin) {
    const z = text.split("\n");
    if (drin.art === "inline") {
      const s = drin.von, e = drin.bis;
      const r = entferne(text, [[s, s + 6], [e - 7, e]], [anfang, ende]);
      return { text: r.text, anfang: r.positionen[0], ende: r.positionen[1] };
    }
    const starts = [];
    let pos = 0;
    for (const x of z) { starts.push(pos); pos += x.length + 1; }
    const zeileEnde = (i) => Math.min(starts[i] + z[i].length + 1, text.length);   // samt Zeilenumbruch
    let bereiche = [[starts[drin.zeileVon], zeileEnde(drin.zeileVon)]];
    // schließende Zeile: ihren Zeilenumbruch mitnehmen; ist es die letzte Zeile, stattdessen den davor
    if (drin.zeileBis === z.length - 1 && starts[drin.zeileBis] > 0) {
      bereiche.push([starts[drin.zeileBis] - 1, text.length]);
    } else {
      bereiche.push([starts[drin.zeileBis], zeileEnde(drin.zeileBis)]);
    }
    const r = entferne(text, bereiche, [anfang, ende]);
    return { text: r.text, anfang: r.positionen[0], ende: r.positionen[1] };
  }

  if (anfang === ende) return null;   // nichts ausgewählt und keine Markierung getroffen

  // 2) Auswahl in Code: nichts tun
  if (innerhalbCode(m, anfang) || innerhalbCode(m, ende)) return null;
  let sel = text.slice(anfang, ende);

  // 3) Eine Zeile: inline
  if (!sel.includes("\n")) {
    const links = sel.length - sel.trimStart().length;
    const rechts = sel.length - sel.trimEnd().length;
    if (links + rechts >= sel.length) return null;
    const a = anfang + links, e = ende - rechts;
    const neu = text.slice(0, a) + "<mark>" + text.slice(a, e) + "</mark>" + text.slice(e);
    return { text: neu, anfang: a + 6, ende: e + 6 };
  }

  // 4) Mehrere Zeilen: auf ganze Zeilen erweitern, leere Randzeilen weglassen
  const zeilen = text.split("\n");
  const zust = zaunZustaende(zeilen);
  const starts = [];
  let p = 0;
  for (const x of zeilen) { starts.push(p); p += x.length + 1; }
  const zeileVon = (pos) => { let i = 0; while (i + 1 < starts.length && starts[i + 1] <= pos) i++; return i; };
  let z1 = zeileVon(anfang);
  let z2 = zeileVon(ende);
  if (ende > anfang && ende === starts[z2] && z2 > z1) z2--;   // Auswahl endet am Anfang einer Zeile: diese nicht mitnehmen
  while (z1 <= z2 && !zeilen[z1].trim()) z1++;
  while (z2 >= z1 && !zeilen[z2].trim()) z2--;
  if (z1 > z2) return null;
  if (zust[z1] === 2 || zust[z1] === 3) return null;   // Einfügestelle vor z1 läge im Code-Zaun
  if (zust[z2] === 1 || zust[z2] === 2) return null;   // Einfügestelle nach z2 läge im Code-Zaun
  const davor = zeilen.slice(0, z1).concat(["<mark>"]);
  const mitte = zeilen.slice(z1, z2 + 1);
  const danach = ["</mark>"].concat(zeilen.slice(z2 + 1));
  const neu = davor.concat(mitte, danach).join("\n");
  const neuAnfang = davor.join("\n").length + 1;
  const neuEnde = neuAnfang + mitte.join("\n").length;
  return { text: neu, anfang: neuAnfang, ende: neuEnde };
}

// Für die Vorschau: Zeilen, die nur ein Block-Kennzeichen enthalten, als Map Zeile → 'auf' | 'zu' (zählender Block)
// oder 'weg' (ohne Wirkung: unpaarig oder ohne Inhalt).
export function blockZeilen(md) {
  const { treffer, zeilen } = finde(md);
  const karte = new Map();
  zeilen.forEach((z, i) => { if (BLOCK_AUF.test(z) || BLOCK_ZU.test(z)) karte.set(i, 'weg'); });
  for (const t of treffer) if (t.art === 'block') { karte.set(t.zeileVon, 'auf'); karte.set(t.zeileBis, 'zu'); }
  return karte;
}
