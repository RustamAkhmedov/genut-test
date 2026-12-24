// Oberfläche des Installers (Feature 015 T016). Der Server schickt den Zustand als Server-Sent Events, Knöpfe schicken POSTs.
// Fremder Text (Setup, Fehlermeldungen) kommt nur über textContent in die Seite.
const $ = (id) => document.getElementById(id);
const el = (name, eigenschaften = {}, ...kinder) => {
  const e = Object.assign(document.createElement(name), eigenschaften);
  e.append(...kinder);
  return e;
};

const ARBEIT = ["laden", "pruefen", "entpacken", "einrichten"];
// Wie viel vom Blatt am Ende jedes Schritts voll ist; Einrichten dauert am längsten und zählt nach seinen Teilen
const ANTEIL = {laden: [0, 15], pruefen: [15, 18], entpacken: [18, 25], einrichten: [25, 100]};
const TEILE = ["umgebung", "python", "pakete", "node", "config", "claude", "gemini", "lokal", "standard", "start", "verknuepfungen", "fertig"];
const ORDNERFEHLER = ["E_ZIEL", "E_PFAD", "E_GIT", "E_SCHREIBEN", "E_PLATZ", "E_NEUER"];

let z = null, ansicht = "", beendet = false, dialogNr = 0, voll = 0;
const STARTSEITEN = ["willkommen", "aktualisieren", "reparieren", "fortsetzen"];
let gewollt = ""; // der angeklickte Modus: „Nochmal versuchen“ nach einer Installation heißt für den Server „reparieren“

async function senden(pfad, daten = {}) {
  const a = await fetch(pfad, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(daten)});
  if (!a.ok) throw new Error((await a.text()).trim());
}

function knopf(text, tun, haupt = false) {
  const b = el("button", {type: "button", className: haupt ? "knopf haupt" : "knopf", textContent: text});
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { await tun(); } catch (f) { $("ansage").textContent = f.message; }
    b.disabled = false;
  });
  return b;
}

// ---------------------------------------------------------------- Seiten

function zeichnen() {
  const neu = beendet ? "beendet" : ARBEIT.includes(z.phase) ? "arbeit" : z.phase;
  const gewechselt = neu !== ansicht;
  ansicht = neu;
  for (const s of document.querySelectorAll("[data-ansicht]")) s.hidden = s.dataset.ansicht !== neu;
  for (const f of document.querySelectorAll("[data-feld]")) f.textContent = z[f.dataset.feld] || "unbekannt";
  $("warnung").hidden = !z.warnung || !STARTSEITEN.includes(neu);
  $("warnung").textContent = z.warnung;
  $("pfad").textContent = z.ziel;
  $("setup-datei").textContent = z.plattform === "windows" ? "setup.bat" : "./setup.sh";
  const ordnerfehler = neu === "fehler" && ORDNERFEHLER.includes(z.fehler?.code);
  $("ordner").hidden = !(STARTSEITEN.includes(neu) || ordnerfehler);
  $("technik").hidden = ["start", "beendet"].includes(neu);
  if (gewechselt) {
    $("erweitert").open = ordnerfehler;
    $("ziel").value = z.ziel;
    $("aktionen").replaceChildren(...knoepfe(neu));
    document.querySelector(`[data-ansicht="${neu}"] h1`)?.focus();
    const fertig = z.modus === "aktualisieren" ? "genUt ist aktualisiert" : "genUt ist eingerichtet";
    document.querySelector('[data-ansicht="fertig"] h1').textContent = fertig;
    document.title = {arbeit: z.modus === "aktualisieren" ? "genUt wird aktualisiert" : "genUt wird eingerichtet", fertig, fehler: "Fehler – genUt-Installer"}[neu] || "genUt-Installer";
    if (neu === "fehler") $("fehler-text").textContent = z.fehler?.text || "";
    if (neu === "abgebrochen") $("abgebrochen-text").textContent = z.unfertig ? "Was schon da war, bleibt. Du kannst später weitermachen." : z.version_alt
      ? `genUt ${z.version_alt} ist unverändert da.` : "Alles, was der Installer angelegt hat, ist wieder weg.";
  }
  if (neu === "arbeit") arbeitZeichnen();
  if (neu === "fertig") fertigZeichnen(); // das Ergebnis kommt eine Nachricht nach dem Schritt
  blattZeichnen();
  dialogZeichnen();
}

function knoepfe(seite) {
  const pruefen = () => senden("/api/ziel", {ziel: ""});
  const starten = (modus) => () => { gewollt = modus; return senden("/api/start", {ziel: "", modus}); };
  switch (seite) {
    case "willkommen": return [knopf("Installieren", starten("installieren"), true)];
    case "aktualisieren": return [knopf("Aktualisieren", starten("aktualisieren"), true), knopf("Aktualisieren und Claude einrichten", starten("reparieren"))];
    case "reparieren": return [knopf("Reparieren", starten("reparieren"), true), knopf("Ordner zeigen", () => senden("/api/ordner"))];
    case "fortsetzen": return [knopf("Weitermachen", starten("reparieren"), true), knopf("Ordner zeigen", () => senden("/api/ordner"))];
    case "arbeit": return [knopf("Abbrechen", abbruchFragen)];
    case "fertig": return [knopf("genUt öffnen", genutOeffnen, true), knopf("Ordner zeigen", () => senden("/api/ordner"))];
    case "abgebrochen": return [knopf("Von vorne", pruefen, true), knopf("Schließen", schliessen)];
    case "fehler": {
      const f = z.fehler, liste = [];
      if (f.terminal) liste.push(knopf("Setup im Terminal öffnen", () => senden("/api/terminal"), true));
      if (f.code === "E_LAEUFT") liste.push(knopf("Erneut prüfen", pruefen, true));
      else if (f.wiederholbar && !ORDNERFEHLER.includes(f.code)) liste.push(knopf("Nochmal versuchen", gewollt || z.modus ? starten(gewollt || z.modus) : pruefen, true));
      liste.push(knopf("Technische Details kopieren", kopieren));
      if (["E_NETZ", "E_LIMIT", "E_RELEASE", "E_SUMME", "E_ZIP", "E_SETUP", "E_PROTO"].includes(f.code))
        liste.push(knopf("genUt als Zip laden", () => senden("/api/link", {adresse: z.zip_seite})));
      return liste;
    }
  }
  return [];
}

function arbeitZeichnen() {
  $("arbeit-titel").textContent = z.unfertig ? "genUt wird installiert" : {aktualisieren: "genUt wird aktualisiert", reparieren: "genUt wird repariert"}[gewollt || z.modus] || "genUt wird installiert";
  const nr = ARBEIT.indexOf(z.phase);
  for (const li of $("schritte").children) {
    const i = ARBEIT.indexOf(li.dataset.schritt);
    li.className = i < nr ? "erledigt" : i === nr ? "jetzt" : "";
    if (i === nr) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  }
  const offen = z.prozent < 0;
  $("balken").classList.toggle("offen", offen);
  if (offen) $("balken").removeAttribute("aria-valuenow"); else $("balken").setAttribute("aria-valuenow", z.prozent);
  $("balken").firstElementChild.style.width = offen ? "" : `${z.prozent}%`;
  $("jetzt").textContent = [z.teil, z.text].filter(Boolean).join(": ");
}

function blattZeichnen() {
  if (ansicht === "arbeit") {
    const [von, bis] = ANTEIL[z.phase];
    let teil = Math.max(z.prozent, 0) / 100;
    if (z.phase === "einrichten") {
      const i = TEILE.indexOf(z.teil_id);
      teil = i < 0 ? 0 : (i + teil * .9) / TEILE.length;
    }
    voll = Math.max(voll, von + (bis - von) * teil); // das Blatt wird nie leerer
  } else voll = ansicht === "fertig" ? 100 : ansicht === "beendet" ? voll : 0;
  const zeilen = document.querySelectorAll(".schrift path");
  zeilen.forEach((p, i) => {
    const anteil = Math.min(Math.max(voll / 100 * zeilen.length - i, 0), 1);
    p.classList.toggle("an", anteil > 0);
    p.style.strokeDashoffset = String(100 - anteil * 100);
  });
  $("blatt").classList.toggle("fertig", ansicht === "fertig" || (beendet && voll === 100));
}

function fertigZeichnen() {
  $("ergebnis").replaceChildren(...(z.ergebnis || []).map((m) => el("li", {className: m.art, textContent: gross(m.text)})));
  const wo = {windows: "im Startmenü und auf dem Desktop", darwin: "im Ordner Programme und in Spotlight", linux: "in der App-Suche"}[z.plattform];
  $("wo").textContent = `Du findest genUt ab jetzt ${wo || "in deinen Programmen"}. Dieser Installer wird nicht mehr gebraucht.`;
}
const gross = (t) => t.charAt(0).toUpperCase() + t.slice(1);

async function genutOeffnen() {
  await senden("/api/oeffnen");
  beenden("genUt öffnet sich");
}
async function schliessen() {
  await senden("/api/schliessen");
  beenden();
}
function beenden(titel) {
  beendet = true;
  strom.close();
  if (titel) $("beendet-titel").textContent = titel;
  zeichnen();
  window.close(); // klappt im eigenen Fenster; ein Tab bleibt stehen und sagt es
}

async function kopieren() {
  const text = await protokollHolen();
  await navigator.clipboard.writeText(text);
  $("kopieren").textContent = "Kopiert";
  $("ansage").textContent = "Technische Details kopiert";
  setTimeout(() => { $("kopieren").textContent = "Technische Details kopieren"; }, 2000);
}

async function protokollHolen() {
  const text = await (await fetch("/api/protokoll")).text();
  const p = $("protokoll"), unten = p.scrollTop + p.clientHeight >= p.scrollHeight - 20;
  p.textContent = text;
  if (unten) p.scrollTop = p.scrollHeight;
  return text;
}

// ---------------------------------------------------------------- Fragen des Setups

function dialogZeichnen() {
  const d = $("dialog"), f = beendet ? null : z.frage;
  if (!f) {
    if (d.open) d.close();
    $("dialog-form").reset();
    $("dialog-frage").replaceChildren(); // ein eingegebener Schlüssel bleibt nicht im Dokument
    dialogNr = 0;
    return;
  }
  if (f.nr === dialogNr) return linksZeichnen(f);
  dialogNr = f.nr;
  $("dialog-titel").textContent = f.titel || "Frage";
  $("dialog-hinweise").replaceChildren(...f.hinweise.map((m) => el("p", {className: m.art, textContent: m.text})));
  $("dialog-fehler").hidden = true;
  const bereich = $("dialog-frage"), aktionen = $("dialog-aktionen");
  const antworten = (wert) => async () => {
    $("dialog-fehler").hidden = true;
    try { await senden("/api/antwort", {id: f.id, wert}); } catch (e) {
      $("dialog-fehler").textContent = "Diese Antwort hat nicht geklappt. Prüfe sie und versuche es nochmal.";
      $("dialog-fehler").hidden = false;
    }
  };
  let fokus, abschicken = antworten("");
  if (f.art === "frage") {
    bereich.replaceChildren(el("p", {textContent: f.text}));
    const ja = knopf("Ja", antworten("j"), f.standard === "j"), nein = knopf("Nein", antworten("n"));
    aktionen.replaceChildren(ja, nein); // ein „Nein“ als Standard bekommt den Fokus, aber keinen Werbeknopf
    fokus = f.standard === "j" ? ja : nein;
    abschicken = null;
  } else if (f.art === "eingabe") {
    const feld = el("input", {type: f.geheim ? "password" : "text", id: "antwort", autocomplete: "off", spellcheck: false});
    const zeile = el("div", {className: "feldzeile"}, feld);
    if (f.geheim) {
      const zeigen = el("button", {type: "button", className: "knopf", textContent: "Zeigen"});
      zeigen.addEventListener("click", () => {
        feld.type = feld.type === "password" ? "text" : "password";
        zeigen.textContent = feld.type === "password" ? "Zeigen" : "Verbergen";
      });
      zeile.append(zeigen);
    }
    bereich.replaceChildren(el("label", {htmlFor: "antwort", textContent: f.text.replace(/ \(leer = überspringen\)$/, "")}), zeile);
    abschicken = () => {
      if (feld.value.trim()) return antworten(feld.value)();
      $("dialog-fehler").textContent = "Das Feld ist leer. Füge etwas ein oder klicke auf „Überspringen“.";
      $("dialog-fehler").hidden = false;
      feld.focus();
    };
    aktionen.replaceChildren(knopf("Weiter", abschicken, true), knopf("Überspringen", antworten("")));
    fokus = feld;
  } else if (f.art === "wahl") {
    const gruppe = el("fieldset", {}, el("legend", {textContent: f.text}), ...(f.optionen || []).map((o) =>
      el("label", {className: "wahl"}, el("input", {type: "radio", name: "wahl", value: o.wert, checked: o.wert === f.standard}), el("span", {textContent: o.text}))));
    bereich.replaceChildren(gruppe);
    abschicken = () => antworten(gruppe.querySelector("input:checked")?.value ?? "")();
    aktionen.replaceChildren(knopf("Übernehmen", abschicken, true));
    fokus = gruppe.querySelector("input:checked") || gruppe.querySelector("input");
  } else {
    const code = el("input", {type: "text", id: "code", autocomplete: "off", spellcheck: false});
    const code_senden = () => code.value.trim() && antworten("code " + code.value.trim())();
    bereich.replaceChildren(el("p", {textContent: f.text}),
      el("p", {className: "hinweis", textContent: "Es geht von selbst weiter, sobald du fertig bist."}),
      el("details", {}, el("summary", {textContent: "Die Seite zeigt einen Code?"}),
        el("label", {htmlFor: "code", textContent: "Code"}), el("div", {className: "feldzeile"}, code, knopf("Senden", code_senden))));
    aktionen.replaceChildren(knopf("Überspringen", antworten("abbruch")));
    abschicken = code_senden;
    fokus = aktionen.firstElementChild;
  }
  const ganz = knopf(z.modus === "installieren" ? "Installation abbrechen" : "Abbrechen", abbruchFragen);
  ganz.classList.add("leise");
  aktionen.append(ganz);
  bereich.append(el("div", {className: "reihe", id: "dialog-links"}));
  linksZeichnen(f);
  $("dialog-form").onsubmit = (e) => { e.preventDefault(); abschicken?.(); };
  if (!d.open) d.showModal();
  fokus?.focus();
}

function linksZeichnen(f) {
  const reihe = $("dialog-links");
  if (!reihe || reihe.childElementCount === f.links.length) return;
  reihe.replaceChildren(...f.links.map((l) => knopf(l.text, () => senden("/api/link", {adresse: l.adresse}))));
}

function abbruchFragen() {
  $("abbruch-text").textContent = z.unfertig ? "Du kannst später weitermachen." : z.modus === "aktualisieren" || z.modus === "reparieren"
    ? "Dann bleibt deine bisherige Version, wie sie war." : "Dann wird alles entfernt, was der Installer bisher angelegt hat.";
  $("abbruch").showModal();
  $("abbruch-nein").focus();
}

// ---------------------------------------------------------------- Verbindung

const strom = new EventSource("/api/ereignisse");
let fehlversuche = 0, protokollGeplant = false;
const hoeren = (art, tun) => strom.addEventListener(art, (e) => { tun(JSON.parse(e.data)); if (z) zeichnen(); });

hoeren("zustand", (d) => { z = d; fehlversuche = 0; });
hoeren("schritt", (d) => {
  Object.assign(z, {phase: d.id, prozent: -1, text: "", teil: d.teil ? d.titel : "", teil_id: d.teil || ""});
  $("ansage").textContent = d.titel;
});
hoeren("fortschritt", (d) => Object.assign(z, d));
hoeren("meldung", (m) => {
  if (m.art === "ok" || m.art === "warn") $("ansage").textContent = m.text;
  if (m.art === "info" && z.prozent < 0) z.text = m.text;
  protokollPlanen();
});
hoeren("link", (l) => { if (z.frage) z.frage.links.push(l); });
for (const art of ["frage", "eingabe", "wahl", "warten"]) hoeren(art, (f) => { z.frage = f; });
hoeren("warten_ende", () => { z.frage = null; });
strom.addEventListener("error", () => {
  if (++fehlversuche >= 3 && !beendet) { beendet = true; strom.close(); if (z) zeichnen(); }
});

function protokollPlanen() {
  if (protokollGeplant || !$("technik").open) return;
  protokollGeplant = true;
  setTimeout(() => { protokollGeplant = false; protokollHolen().catch(() => {}); }, 500);
}

$("technik").addEventListener("toggle", () => { if ($("technik").open) protokollHolen().catch(() => {}); });
$("kopieren").addEventListener("click", () => kopieren().catch(() => { $("ansage").textContent = "Kopieren hat nicht geklappt"; }));
$("ordner-form").addEventListener("submit", (e) => { e.preventDefault(); senden("/api/ziel", {ziel: $("ziel").value}).catch(() => {}); });
$("ordner-standard").addEventListener("click", () => { $("ziel").value = z.standardordner; $("ordner-form").requestSubmit(); });
$("abbruch-nein").addEventListener("click", () => $("abbruch").close());
$("abbruch-ja").addEventListener("click", () => { $("abbruch").close(); senden("/api/abbrechen").catch(() => {}); });
$("dialog").addEventListener("cancel", (e) => e.preventDefault()); // Esc schließt keine Frage des Setups
$("dialog").addEventListener("keydown", (e) => { if (e.key === "Escape") e.preventDefault(); });
setInterval(() => { if (!beendet) senden("/api/puls").catch(() => {}); }, 30000);
