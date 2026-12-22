// Markierungen im Transkript (Feature 012). Zwilling von genut/markierung.py: gleiche Regeln, gleiche Falltabelle
// (tests/fixtures/markierungen.json). Dazu `umschalten` für den Knopf „Markieren“.
//
// Kennzeichen: <mark>…</mark> inline oder als Block (eine Zeile nur <mark>, Inhalt, eine Zeile nur </mark>).
// In Code-Zäunen, Inline-Code und TeX ist <mark> normaler Text und zählt nicht.

const PLATZ = "\ue000";   // ersetzt geschützte Zeichen (Code, TeX); Zeilenumbrüche bleiben
const TAG = /<\/?mark>/gi;
const BLOCK_AUF = /^[ \t\r]*<mark>[ \t\r]*$/i;
const BLOCK_ZU = /^[ \t\r]*<\/mark>[ \t\r]*$/i;
const INLINE = /<mark>([^\n]*?)<\/mark>/gi;
const GESCHUETZT = /\\\([^\n]*?\\\)|\\\[(?:(?!\n[ \t]*\n)[\s\S])*?\\\]|(?<!`)(`{1,2})(?!`)[^\n]*?(?<!`)\1(?!`)/g;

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
  return zeilen.join("\n").replace(GESCHUETZT, (m) => platzhalter(m));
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
      for (const t of z.matchAll(INLINE)) {
        if (ohneTags(t[1]).trim()) {
          out.push({ art: "inline", zeile: i, von: starts[i] + t.index, bis: starts[i] + t.index + t[0].length });
        }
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
