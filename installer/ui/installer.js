// Oberfläche des Installers (Feature 015 T016). Der Server schickt den Zustand als Server-Sent Events, Knöpfe schicken POSTs.
// Fremder Text (Setup, Fehlermeldungen) kommt nur über textContent in die Seite.
import {SPRACHE, TEXTE} from "./texte.js";

// Der deutsche Satz ist der Schlüssel (wie in genUt); fehlt die Übersetzung, erscheint Deutsch.
const t = (satz, werte = {}) => (TEXTE[satz] || satz).replace(/\{(\w+)\}/g, (_, name) => werte[name] ?? "");
document.documentElement.lang = SPRACHE;
for (const e of document.querySelectorAll("[data-aria]")) e.setAttribute("aria-label", t(e.getAttribute("aria-label")));
const feste = [...document.querySelectorAll("[data-t]")].map((e) => [e, e.textContent.trim()]);

const $ = (id) => document.getElementById(id);
const el = (name, eigenschaften = {}, ...kinder) => {
  const e = Object.assign(document.createElement(name), eigenschaften);
  e.append(...kinder);
  return e;
};

const ARBEIT = ["laden", "pruefen", "entpacken", "einrichten"];
// Wie viel vom Blatt am Ende jedes Schritts voll ist; Einrichten dauert am längsten und zählt nach seinen Teilen
const ANTEIL = {laden: [0, 15], pruefen: [15, 18], entpacken: [18, 25], einrichten: [25, 100]};
const ANTEIL_KOMPLETT = {entpacken: [0, 50], einrichten: [50, 100]};
const TEILE = ["umgebung", "python", "pakete", "node", "config", "start", "verknuepfungen", "fertig"];
const ORDNERFEHLER = ["E_ZIEL", "E_PFAD", "E_GIT", "E_FREMD", "E_SCHREIBEN", "E_PLATZ", "E_NEUER"];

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
  const werte = {version_alt: z.version_alt || t("unbekannt"), version_neu: z.version_neu, setup_datei: z.plattform === "windows" ? "setup.bat" : "./setup.sh"};
  for (const [e, satz] of feste) if (e.textContent !== t(satz, werte)) e.textContent = t(satz, werte);
  for (const e of document.querySelectorAll("[data-klein]")) e.hidden = z.komplett;
  for (const e of document.querySelectorAll("[data-komplett]")) e.hidden = !z.komplett;
  $("warnung").hidden = !z.warnung || !STARTSEITEN.includes(neu);
  $("warnung").textContent = z.warnung;
  $("pfad").textContent = z.ziel;
  const ordnerfehler = neu === "fehler" && ORDNERFEHLER.includes(z.fehler?.code);
  $("ordner").hidden = !(STARTSEITEN.includes(neu) || ordnerfehler);
  $("technik").hidden = ["start", "beendet"].includes(neu);
  if (gewechselt) {
    $("erweitert").open = ordnerfehler;
    $("ziel").value = z.ziel;
    $("aktionen").replaceChildren(...knoepfe(neu));
    document.querySelector(`[data-ansicht="${neu}"] h1`)?.focus();
    const fertig = z.modus === "aktualisieren" ? t("genUt ist aktualisiert") : t("genUt ist eingerichtet");
    document.querySelector('[data-ansicht="fertig"] h1').textContent = fertig;
    document.title = {arbeit: z.modus === "aktualisieren" ? t("genUt wird aktualisiert") : t("genUt wird eingerichtet"), fertig,
      fehler: t("Fehler – genUt-Installer")}[neu] || t("genUt-Installer");
    if (neu === "fehler") $("fehler-text").textContent = z.fehler?.text || "";
    if (neu === "abgebrochen") $("abgebrochen-text").textContent = z.unfertig ? t("Was schon da war, bleibt. Du kannst später weitermachen.") : z.version_alt
      ? t("genUt {version_alt} ist unverändert da.", werte) : t("Alles, was der Installer angelegt hat, ist wieder weg.");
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
    case "willkommen": return [knopf(t("Installieren"), starten("installieren"), true)];
    case "aktualisieren": return [knopf(t("Aktualisieren"), starten("aktualisieren"), true)];
    case "reparieren": return [knopf(t("Reparieren"), starten("reparieren"), true), knopf(t("Ordner zeigen"), () => senden("/api/ordner"))];
    case "fortsetzen": return [knopf(t("Weitermachen"), starten("reparieren"), true), knopf(t("Ordner zeigen"), () => senden("/api/ordner"))];
    case "arbeit": return [knopf(t("Abbrechen"), abbruchFragen)];
    case "fertig": return [knopf(t("genUt öffnen"), genutOeffnen, true), knopf(t("Ordner zeigen"), () => senden("/api/ordner"))];
    case "abgebrochen": return [knopf(t("Von vorne"), pruefen, true), knopf(t("Schließen"), schliessen)];
    case "fehler": {
      const f = z.fehler, liste = [];
      if (f.terminal) liste.push(knopf(t("Setup im Terminal öffnen"), () => senden("/api/terminal"), true));
      if (f.code === "E_LAEUFT") liste.push(knopf(t("Erneut prüfen"), pruefen, true));
      else if (f.wiederholbar && !ORDNERFEHLER.includes(f.code)) liste.push(knopf(t("Nochmal versuchen"), gewollt || z.modus ? starten(gewollt || z.modus) : pruefen, true));
      liste.push(knopf(t("Technische Details kopieren"), kopieren));
      if (["E_NETZ", "E_LIMIT", "E_RELEASE", "E_SUMME", "E_ZIP", "E_SETUP", "E_PROTO"].includes(f.code))
        liste.push(knopf(t("genUt als Zip laden"), () => senden("/api/zip")));
      return liste;
    }
  }
  return [];
}

function arbeitZeichnen() {
  $("arbeit-titel").textContent = z.unfertig ? t("genUt wird installiert")
    : {aktualisieren: t("genUt wird aktualisiert"), reparieren: t("genUt wird repariert")}[gewollt || z.modus] || t("genUt wird installiert");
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
    const [von, bis] = (z.komplett ? ANTEIL_KOMPLETT : ANTEIL)[z.phase];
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
  const eintrag = z.eintrag || ""; // leer: Der Eintrag im System gehört einem anderen genUt oder ließ sich nicht anlegen
  $("wo").textContent = !eintrag ? t("Dieses genUt hat kein Symbol. Zum Starten öffnest du {datei} im genUt-Ordner.", {datei: {windows: "start.bat", darwin: "start.command"}[z.plattform] || "start.sh"})
    : z.plattform === "darwin" ? t("Du findest genUt ab jetzt im Ordner Programme und in Spotlight.")
    : z.plattform !== "windows" ? t("Du findest genUt ab jetzt in der App-Suche.")
    : !/Startmenü|Start menu/.test(eintrag) ? t("Du findest genUt ab jetzt auf dem Desktop.")
    : !/desktop/i.test(eintrag) ? t("Du findest genUt ab jetzt im Startmenü.")
    : t("Du findest genUt ab jetzt im Startmenü und auf dem Desktop.");
  $("wo").append(" ", t("Dieser Installer wird nicht mehr gebraucht."));
}
const gross = (t) => t.charAt(0).toUpperCase() + t.slice(1);

async function genutOeffnen() {
  await senden("/api/oeffnen");
  beenden(t("genUt öffnet sich"));
}
async function schliessen() {
  await senden("/api/schliessen");
  beenden();
}
function beenden(titel) {
  beendet = true;
  strom.close();
  zeichnen();
  if (titel) $("beendet-titel").textContent = titel;
  window.close(); // klappt im eigenen Fenster; ein Tab bleibt stehen und sagt es
}

async function kopieren() {
  const text = await protokollHolen();
  await navigator.clipboard.writeText(text);
  $("kopieren").textContent = t("Kopiert");
  $("ansage").textContent = t("Technische Details kopiert");
  setTimeout(() => { $("kopieren").textContent = t("Technische Details kopieren"); }, 2000);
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
    dialogNr = 0;
    return;
  }
  if (f.nr === dialogNr) return;
  dialogNr = f.nr;
  $("dialog-titel").textContent = f.titel || t("Frage");
  $("dialog-hinweise").replaceChildren(...f.hinweise.map((m) => el("p", {className: m.art, textContent: m.text})));
  $("dialog-frage").textContent = f.text;
  $("dialog-fehler").hidden = true;
  const antworten = (wert) => async () => {
    $("dialog-fehler").hidden = true;
    try { await senden("/api/antwort", {id: f.id, wert}); } catch (e) {
      $("dialog-fehler").textContent = t("Diese Antwort hat nicht geklappt. Versuche es nochmal.");
      $("dialog-fehler").hidden = false;
    }
  };
  const ja = knopf(t("Ja"), antworten("j"), f.standard === "j"), nein = knopf(t("Nein"), antworten("n"));
  const ganz = knopf(z.modus === "installieren" ? t("Installation abbrechen") : t("Abbrechen"), abbruchFragen);
  ganz.classList.add("leise");
  $("dialog-aktionen").replaceChildren(ja, nein, ganz); // ein „Nein“ als Standard bekommt den Fokus, aber keinen Werbeknopf
  if (!d.open) d.showModal();
  (f.standard === "j" ? ja : nein).focus();
}

function abbruchFragen() {
  $("abbruch-text").textContent = z.unfertig ? t("Du kannst später weitermachen.") : z.modus === "aktualisieren" || z.modus === "reparieren"
    ? t("Dann bleibt deine bisherige Version, wie sie war.") : t("Dann wird alles entfernt, was der Installer bisher angelegt hat.");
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
hoeren("frage", (f) => { z.frage = f; });
strom.addEventListener("error", () => {
  if (++fehlversuche >= 3 && !beendet) { beendet = true; strom.close(); if (z) zeichnen(); }
});

function protokollPlanen() {
  if (protokollGeplant || !$("technik").open) return;
  protokollGeplant = true;
  setTimeout(() => { protokollGeplant = false; protokollHolen().catch(() => {}); }, 500);
}

$("technik").addEventListener("toggle", () => { if ($("technik").open) protokollHolen().catch(() => {}); });
$("kopieren").addEventListener("click", () => kopieren().catch(() => { $("ansage").textContent = t("Kopieren hat nicht geklappt"); }));
$("ordner-form").addEventListener("submit", (e) => { e.preventDefault(); senden("/api/ziel", {ziel: $("ziel").value}).catch(() => {}); });
$("ordner-standard").addEventListener("click", () => { $("ziel").value = z.standardordner; $("ordner-form").requestSubmit(); });
$("abbruch-nein").addEventListener("click", () => $("abbruch").close());
$("abbruch-ja").addEventListener("click", () => { $("abbruch").close(); senden("/api/abbrechen").catch(() => {}); });
$("dialog").addEventListener("cancel", (e) => e.preventDefault()); // Esc schließt keine Frage des Setups
$("dialog").addEventListener("keydown", (e) => { if (e.key === "Escape") e.preventDefault(); });
setInterval(() => { if (!beendet) senden("/api/puls").catch(() => {}); }, 30000);
