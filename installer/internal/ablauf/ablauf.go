// Package ablauf ist der Zustandsautomat des Installers (Feature 015 T013/T015, data-model „Installer-Zustände“). Er
// verbindet Ziel, Release, Download, Austausch und Setup und meldet alles als Ereignisse an Fenster oder Prüfmodus.
package ablauf

import (
	"context"
	"errors"
	"fmt"
	"os"
	"runtime"
	"strings"
	"sync"
	"time"

	"genut/installer/internal/entpacken"
	"genut/installer/internal/fehler"
	"genut/installer/internal/herunterladen"
	"genut/installer/internal/installation"
	"genut/installer/internal/release"
	"genut/installer/internal/setup"
	"genut/installer/internal/system"
)

// Phasen des Installers.
const (
	Start         = "start"
	Willkommen    = "willkommen"
	Aktualisieren = "aktualisieren"
	Reparieren    = "reparieren"
	Fortsetzen    = "fortsetzen" // das Einrichten wurde nie fertig
	Laden         = "laden"
	PruefenPhase  = "pruefen"
	Entpacken     = "entpacken"
	Einrichten    = "einrichten"
	Fertig        = "fertig"
	Fehler        = "fehler"
	Abgebrochen   = "abgebrochen"
)

// Schritte der Liste im Fenster.
var schritte = map[string]string{Laden: "Herunterladen", PruefenPhase: "Prüfen", Entpacken: "Entpacken", Einrichten: "Einrichten", Fertig: "Fertig"}

// kiFragen beantwortet der Installer beim Aktualisieren und mit --ki-aus selbst: Es bleibt alles, wie es ist.
var kiFragen = map[string]string{
	"claude_installieren": "n", "claude_anmelden": "n", "git_installieren": "n", "gemini_schluessel": "", "gemini_ungeprueft": "n",
	"ollama_installieren": "n", "lokal_einrichten": "n", "lokal_modell": "0", "lokal_platz": "n", "standard_ki": "", "standard_umstellen": "n",
}

// immer: Python und Node.js kündigt die erste Seite an; genUt öffnet der Installer am Ende selbst (FR-006).
var immer = map[string]string{"py_holen": "j", "node_holen": "j", "jetzt_starten": "n"}

// Ereignis geht als Server-Sent Event ans Fenster bzw. als Zeile an den Prüfmodus.
type Ereignis struct {
	Art   string `json:"art"`
	Daten any    `json:"daten"`
}

// Meldung ist eine Zeile des Setups.
type Meldung struct {
	Art  string `json:"art"` // info, ok, warn, log
	Text string `json:"text"`
}

// Link ist ein Knopf, der eine Seite im normalen Browser öffnet.
type Link struct {
	Adresse string `json:"adresse"`
	Text    string `json:"text"`
}

// Frage ist, was gerade auf eine Antwort wartet.
type Frage struct {
	Art      string         `json:"art"` // frage, eingabe, wahl, warten
	ID       string         `json:"id"`
	Nr       int            `json:"nr"`
	Text     string         `json:"text"`
	Standard string         `json:"standard"`
	Geheim   bool           `json:"geheim"`
	Sekunden int            `json:"sekunden"`
	Optionen []setup.Option `json:"optionen,omitempty"`
	Titel    string         `json:"titel"`
	Hinweise []Meldung      `json:"hinweise"`
	Links    []Link         `json:"links"`
}

// Fehlschlag ist der Fehler fürs Fenster.
type Fehlschlag struct {
	Code         string `json:"code"`
	Text         string `json:"text"`
	Wiederholbar bool   `json:"wiederholbar"`
	Terminal     bool   `json:"terminal"` // „Setup im Terminal öffnen“ anbieten
}

// Zustand ist der ganze sichtbare Stand (GET /api/zustand).
type Zustand struct {
	Phase          string      `json:"phase"`
	Ziel           string      `json:"ziel"`
	Standardordner string      `json:"standardordner"`
	Plattform      string      `json:"plattform"`
	Installer      string      `json:"installer"`
	VersionNeu     string      `json:"version_neu"`
	VersionAlt     string      `json:"version_alt"`
	Warnung        string      `json:"warnung"`
	Modus          string      `json:"modus"`
	Unfertig       bool        `json:"unfertig"` // die vorhandene Installation wurde nie fertig eingerichtet
	Teil           string      `json:"teil"`     // Schritt des Setups
	TeilID         string      `json:"teil_id"`  // dessen Kennung
	Text           string      `json:"text"`     // was gerade passiert
	Prozent        int         `json:"prozent"`  // -1 = unbekannt
	Frage          *Frage      `json:"frage"`
	Fehler         *Fehlschlag `json:"fehler"`
	Ergebnis       []Meldung   `json:"ergebnis"` // KI-Stand für die Schlussseite
	ZipSeite       string      `json:"zip_seite"`
}

// Einstellungen des Aufrufs.
type Einstellungen struct {
	Version   string // des Installers
	Ziel      string
	Quelle    release.Quelle
	KIAus     bool
	Automatik func(Frage) (string, bool) // Prüfmodus: Antwort ohne Fenster
	Befehl    func(ordner string) []string
}

// Ablauf hält den Zustand; alle Methoden sind nebenläufig erlaubt.
type Ablauf struct {
	Verlauf *Verlauf

	e         Einstellungen
	mu        sync.Mutex
	z         Zustand
	hoerer    map[chan Ereignis]bool
	neueste   *release.Release
	lauf      *setup.Lauf
	abbrechen context.CancelFunc
	laeuft    chan struct{} // offen, solange gearbeitet wird
	hinweise  []Meldung
	links     []Link
	erlaubt   map[string]bool
	nr        int
	schluss   bool // das Setup ist beim letzten Schritt, Abbrechen gilt nicht mehr
}

// Neu baut den Ablauf im Zustand „start“.
func Neu(e Einstellungen) (*Ablauf, error) {
	standard, err := system.Standardordner()
	if err != nil {
		return nil, err
	}
	if e.Ziel == "" {
		e.Ziel = installation.Finden(standard)
	}
	if e.Befehl == nil {
		e.Befehl = setup.Befehl
	}
	a := &Ablauf{e: e, Verlauf: &Verlauf{}, hoerer: map[chan Ereignis]bool{}, erlaubt: map[string]bool{release.ZipSeite: true}}
	a.z = Zustand{Phase: Start, Ziel: e.Ziel, Standardordner: standard, Plattform: runtime.GOOS, Installer: e.Version, Prozent: -1, ZipSeite: release.ZipSeite}
	a.Verlauf.Zeile(fmt.Sprintf("genUt-Installer %s, %s/%s, Ziel %s", e.Version, runtime.GOOS, runtime.GOARCH, e.Ziel))
	return a, nil
}

// Zustand liefert eine Kopie.
func (a *Ablauf) Zustand() Zustand {
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.kopie()
}

func (a *Ablauf) kopie() Zustand {
	z := a.z
	if z.Frage != nil {
		f := *z.Frage
		f.Hinweise, f.Links = append([]Meldung{}, f.Hinweise...), append([]Link{}, f.Links...)
		z.Frage = &f
	}
	z.Ergebnis = append([]Meldung{}, z.Ergebnis...)
	return z
}

// Zuhoeren liefert zuerst den ganzen Zustand, dann jedes Ereignis. Wer nicht nachkommt, wird getrennt und fängt neu an.
func (a *Ablauf) Zuhoeren() (<-chan Ereignis, func()) {
	a.mu.Lock()
	defer a.mu.Unlock()
	c := make(chan Ereignis, 512)
	c <- Ereignis{"zustand", a.kopie()}
	a.hoerer[c] = true
	return c, func() {
		a.mu.Lock()
		defer a.mu.Unlock()
		if a.hoerer[c] {
			delete(a.hoerer, c)
			close(c)
		}
	}
}

func (a *Ablauf) senden(art string, daten any) { // a.mu gehalten
	for c := range a.hoerer {
		select {
		case c <- Ereignis{art, daten}:
		default:
			delete(a.hoerer, c)
			close(c)
		}
	}
}

func (a *Ablauf) aendern(tun func(z *Zustand)) {
	a.mu.Lock()
	defer a.mu.Unlock()
	tun(&a.z)
	a.senden("zustand", a.kopie())
}

func (a *Ablauf) schritt(phase string) {
	a.mu.Lock()
	defer a.mu.Unlock()
	a.z.Phase, a.z.Prozent, a.z.Text, a.z.Teil, a.z.TeilID, a.z.Frage, a.z.Fehler = phase, -1, "", "", "", nil, nil
	a.Verlauf.Zeile("== " + schritte[phase])
	a.senden("schritt", map[string]string{"id": phase, "titel": schritte[phase]})
}

func (a *Ablauf) fortschritt(prozent int, text string) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.z.Prozent == prozent && a.z.Text == text {
		return
	}
	a.z.Prozent, a.z.Text = prozent, text
	a.senden("fortschritt", map[string]any{"prozent": prozent, "text": text})
}

func (a *Ablauf) scheitern(err error, terminal bool) {
	f := fehler.Von(err)
	a.Verlauf.Zeile("FEHLER " + f.Error())
	a.mu.Lock()
	defer a.mu.Unlock()
	a.z.Phase, a.z.Frage = Fehler, nil
	a.z.Fehler = &Fehlschlag{f.Code, a.Verlauf.Sauber(f.Text), f.Wiederholbar, terminal}
	a.senden("fehler", a.z.Fehler)
	a.senden("zustand", a.kopie())
}

var (
	// ErrBeschaeftigt: Es läuft schon etwas.
	ErrBeschaeftigt = errors.New("Der Installer arbeitet gerade.")
	// ErrPhase passt nicht zum aktuellen Zustand.
	ErrPhase = errors.New("Das geht in diesem Schritt nicht.")
)

func (a *Ablauf) beginnen(tun func(context.Context)) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.laeuft != nil {
		select {
		case <-a.laeuft:
		default:
			return ErrBeschaeftigt
		}
	}
	ctx, ab := context.WithCancel(context.Background())
	ende := make(chan struct{})
	a.abbrechen, a.laeuft, a.schluss = ab, ende, false
	go func() {
		defer close(ende)
		defer ab()
		tun(ctx)
	}()
	return nil
}

// Warten blockiert, bis die laufende Arbeit zu Ende ist.
func (a *Ablauf) Warten() {
	a.mu.Lock()
	c := a.laeuft
	a.mu.Unlock()
	if c != nil {
		<-c
	}
}

// Pruefen bestimmt Zielordner und neueste Version und landet in willkommen, aktualisieren, reparieren, fortsetzen oder fehler.
func (a *Ablauf) Pruefen(ziel string) error {
	return a.beginnen(func(ctx context.Context) {
		a.aendern(func(z *Zustand) {
			if ziel != "" {
				z.Ziel = strings.TrimSpace(ziel)
			}
			z.Phase, z.Fehler, z.Frage, z.Warnung, z.VersionAlt, z.Modus = Start, nil, nil, "", "", ""
		})
		if _, _, err := a.ermitteln(ctx); err != nil && ctx.Err() == nil {
			a.scheitern(err, false)
		}
	})
}

func (a *Ablauf) ermitteln(ctx context.Context) (installation.Stand, release.Release, error) {
	a.mu.Lock()
	ziel, bekannt := a.z.Ziel, a.neueste
	a.mu.Unlock()
	ziel, err := installation.Saeubern(ziel)
	if err != nil {
		return installation.Stand{}, release.Release{}, err
	}
	if !system.Root() {
		if err := installation.Aufraeumen(ziel); err != nil {
			return installation.Stand{}, release.Release{}, err
		}
	}
	s, err := installation.Pruefen(ziel)
	if err != nil {
		return s, release.Release{}, err
	}
	if bekannt == nil {
		r, err := release.Neueste(ctx, a.e.Quelle)
		if err != nil {
			return s, r, err
		}
		a.Verlauf.Zeile("Neueste Version: " + r.Version)
		bekannt = &r
	}
	phase := Willkommen
	if s.Installation || s.Zieht {
		phase = Aktualisieren
		if n, ok := release.Vergleich(s.Version, bekannt.Version); ok && n == 0 && !s.Zieht {
			phase = Reparieren
		} else if ok && n > 0 {
			return s, *bekannt, fehler.Neu("E_NEUER", fmt.Errorf("%s ist neuer als %s", s.Version, bekannt.Version))
		}
		if s.Unfertig {
			phase = Fortsetzen
		}
		if laeuft(s) {
			return s, *bekannt, fehler.Neu("E_LAEUFT", nil)
		}
	}
	a.mu.Lock()
	a.neueste = bekannt
	a.mu.Unlock()
	a.aendern(func(z *Zustand) {
		z.Phase, z.Ziel, z.Warnung, z.VersionNeu, z.VersionAlt = phase, installation.Anzeige(s.Ordner), s.Warnung, bekannt.Version, s.Version
		z.Unfertig = s.Unfertig
	})
	return s, *bekannt, nil
}

func laeuft(s installation.Stand) bool {
	return installation.Laeuft(s.Ordner) || (s.Umzug != "" && installation.Laeuft(s.Umzug))
}

// Starten installiert, aktualisiert oder repariert. Ein leerer Modus richtet sich nach dem Zustand („Nochmal versuchen“).
func (a *Ablauf) Starten(ziel, modus string) error {
	switch modus {
	case "", "installieren", Aktualisieren, Reparieren:
	default:
		return ErrPhase
	}
	switch phase := a.Zustand().Phase; phase {
	case Willkommen, Aktualisieren, Reparieren, Fortsetzen, Fehler, Abgebrochen:
	default:
		return ErrPhase
	}
	return a.beginnen(func(ctx context.Context) {
		if ziel != "" {
			a.aendern(func(z *Zustand) { z.Ziel = strings.TrimSpace(ziel) })
		}
		err := a.ausfuehren(ctx, modus)
		z := a.Zustand()
		if ctx.Err() != nil && err != nil {
			a.Verlauf.Zeile("Abgebrochen")
			a.mu.Lock()
			a.z.Phase, a.z.Frage = Abgebrochen, nil
			a.senden("abgebrochen", map[string]string{})
			a.senden("zustand", a.kopie())
			a.mu.Unlock()
		} else if err != nil {
			a.scheitern(err, errors.Is(err, setup.ErrKeinProtokoll) && z.VersionAlt == "")
		}
		a.Verlauf.Speichern(installation.Innen(z.Ziel))
	})
}

func (a *Ablauf) ausfuehren(ctx context.Context, modus string) error {
	s, r, err := a.ermitteln(ctx)
	if err != nil {
		return err
	}
	if s.Zieht {
		modus = Aktualisieren
	} else if !s.Installation {
		modus = "installieren"
	} else if modus != Aktualisieren || a.Zustand().Phase == Reparieren || s.Unfertig {
		modus = Reparieren
	}
	a.aendern(func(z *Zustand) { z.Modus = modus })
	a.schritt(Laden)
	if err := installation.PlatzPruefen(s.Ordner); err != nil {
		return err
	}
	v, err := installation.Beginnen(s, r.Version)
	if err != nil {
		return err
	}
	zurueck := func(err error) error {
		if e := v.Zurueck(); e != nil {
			return fehler.Neu("E_REST", errors.Join(err, e))
		}
		return err
	}
	err = herunterladen.Laden(ctx, a.e.Quelle, r, v.Zip(), func(b, gesamt int64) {
		if gesamt > 0 {
			a.fortschritt(int(b*100/gesamt), fmt.Sprintf("%.1f von %.1f MB", float64(b)/1e6, float64(gesamt)/1e6))
		} else {
			a.fortschritt(-1, fmt.Sprintf("%.0f MB", float64(b)/1e6))
		}
	})
	if err != nil {
		return zurueck(err)
	}
	a.schritt(PruefenPhase)
	a.Verlauf.Zeile("SHA-256 stimmt: " + r.SHA256)
	a.schritt(Entpacken)
	if err := entpacken.Entpacken(ctx, v.Zip(), v.Neu(), func(p int) { a.fortschritt(p, "") }); err != nil {
		return zurueck(err)
	}
	if (s.Installation || s.Umzug != "") && laeuft(s) { // inzwischen gestartet?
		return zurueck(fehler.Neu("E_LAEUFT", nil))
	}
	if err := ctx.Err(); err != nil {
		return zurueck(err)
	}
	if err := v.Einsetzen(); err != nil {
		if fehler.Code(err) == "E_ZIP" {
			return zurueck(err)
		}
		return err
	}
	if err := v.DatenHolen(s); err != nil {
		return zurueck(err)
	}
	if !s.Installation && !s.Zieht {
		if err := v.Behalten(); err != nil {
			a.Verlauf.Zeile("Vermerk zum Fortsetzen: " + err.Error())
		}
	} else if s.Unfertig { // was beim abgebrochenen Versuch geschah, bleibt lesbar
		VorherSichern(installation.Innen(s.Ordner))
	}
	a.schritt(Einrichten)
	if err := a.einrichten(ctx, s.Ordner, modus); err != nil {
		if ctx.Err() == nil && !s.Installation && !s.Zieht {
			// Die Programmdateien sind vollständig: behalten, „Nochmal versuchen“ macht beim Einrichten weiter.
			if e := v.Abschliessen(); e != nil {
				a.Verlauf.Zeile("Aufräumen: " + e.Error())
			}
			return err
		}
		return zurueck(err)
	}
	installation.Eingerichtet(s.Ordner)
	if err := v.Abschliessen(); err != nil {
		a.Verlauf.Zeile("Aufräumen (der nächste Start holt es nach): " + err.Error())
	}
	if ok, meldung := installation.Umziehen(s); meldung != "" {
		art := map[bool]string{true: "ok", false: "warn"}[ok]
		a.Verlauf.Zeile(strings.ToUpper(art) + " " + meldung)
		a.mu.Lock()
		a.z.Ergebnis = append(a.z.Ergebnis, Meldung{art, meldung})
		a.mu.Unlock()
	}
	a.schritt(Fertig)
	a.aendern(func(z *Zustand) { z.Prozent = 100 })
	a.mu.Lock()
	a.senden("fertig", map[string]any{"ergebnis": a.z.Ergebnis})
	a.mu.Unlock()
	return nil
}

func (a *Ablauf) einrichten(ctx context.Context, ordner, modus string) error {
	selbst := map[string]string{}
	for id, wert := range immer {
		selbst[id] = wert
	}
	if modus == Aktualisieren || a.e.KIAus {
		for id, wert := range kiFragen {
			selbst[id] = wert
		}
	}
	a.mu.Lock()
	a.z.Ergebnis, a.hinweise, a.links = nil, nil, nil
	a.mu.Unlock()
	erg, err := setup.Ausfuehren(ctx, ordner, a.e.Befehl(ordner), func(l *setup.Lauf) {
		a.mu.Lock()
		a.lauf = l
		a.mu.Unlock()
	}, func(e setup.Ereignis) { a.setupEreignis(e, selbst) })
	a.mu.Lock()
	a.lauf, a.z.Frage = nil, nil
	a.mu.Unlock()
	switch {
	case errors.Is(err, setup.ErrKeinProtokoll):
		return fehler.Neu("E_ALT", err)
	case errors.Is(err, setup.ErrNeuer):
		return fehler.Neu("E_PROTO", err)
	case err != nil:
		if ctx.Err() != nil {
			return err
		}
		return fehler.Neu("E_INTERN", err)
	case erg.Code != 0:
		return fehler.Setup(erg.Text)
	}
	return nil
}

func (a *Ablauf) setupEreignis(e setup.Ereignis, selbst map[string]string) {
	if e.Art == "FORTSCHRITT" {
		a.fortschritt(e.Prozent, a.Verlauf.Sauber(e.Text))
		return
	}
	text := a.Verlauf.Sauber(e.Text)
	if e.Art != "BROWSER" && e.Art != "LINK" && e.Art != "WARTEN_ENDE" {
		a.Verlauf.Zeile(e.Art + " " + strings.TrimSpace(e.ID+" "+text))
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	switch e.Art {
	case "SCHRITT":
		a.hinweise, a.links = nil, nil
		a.z.Teil, a.z.TeilID, a.z.Text, a.z.Prozent = text, e.ID, "", -1
		a.schluss = e.ID == "fertig"
		a.zwischenstand()
		a.senden("schritt", map[string]string{"id": Einrichten, "teil": e.ID, "titel": text})
	case "INFO", "OK", "WARN", "LOG":
		m := Meldung{strings.ToLower(e.Art), text}
		if e.Art != "LOG" {
			a.hinweise = append(a.hinweise, m)
			if a.z.TeilID == "fertig" {
				a.z.Ergebnis = append(a.z.Ergebnis, m)
			}
		}
		a.senden("meldung", m)
	case "BROWSER":
		if err := system.AdresseOeffnen(e.Adresse); err != nil {
			a.Verlauf.Zeile("Browser: " + err.Error())
		}
	case "LINK":
		l := Link{e.Adresse, text}
		a.erlaubt[e.Adresse] = true
		if a.z.Frage != nil { // beim Warten nachgereicht
			a.z.Frage.Links = append(a.z.Frage.Links, l)
		} else {
			a.links = append(a.links, l)
		}
		a.senden("link", l)
	case "FRAGE", "EINGABE", "WAHL", "WARTEN":
		a.nr++
		f := Frage{Art: strings.ToLower(e.Art), ID: e.ID, Nr: a.nr, Text: text, Standard: e.Standard, Geheim: e.Geheim, Sekunden: e.Sekunden,
			Optionen: e.Optionen, Titel: a.z.Teil, Hinweise: append([]Meldung{}, a.hinweise...), Links: append([]Link{}, a.links...)}
		a.hinweise, a.links = nil, nil
		wert, da := selbst[e.ID]
		if !da && a.e.Automatik != nil {
			wert, da = a.e.Automatik(f)
		}
		if da {
			a.antworten(f, wert)
			return
		}
		if e.Art == "WARTEN" && a.e.Automatik != nil {
			return
		}
		a.z.Frage = &f
		a.zwischenstand()
		a.senden(f.Art, f)
	case "WARTEN_ENDE":
		a.z.Frage = nil
		a.senden("warten_ende", map[string]string{"id": e.ID})
	}
}

// zwischenstand schreibt den Verlauf schon während des Einrichtens: Wird der Installer abgeschossen, bliebe sonst nichts.
func (a *Ablauf) zwischenstand() { a.Verlauf.Speichern(installation.Innen(a.z.Ziel)) }

// antworten schreibt an das Setup; Geheimes und Codes kommen nie in den Verlauf (a.mu gehalten).
func (a *Ablauf) antworten(f Frage, wert string) error {
	if a.lauf == nil {
		return ErrPhase
	}
	if f.Art == "eingabe" && f.Geheim {
		a.Verlauf.Geheim(wert)
	}
	if code, ok := strings.CutPrefix(wert, "code "); ok {
		a.Verlauf.Geheim(code)
	}
	if err := a.lauf.Antworten(f.ID, wert); err != nil {
		return err
	}
	switch {
	case f.Art == "eingabe" && wert == "":
		a.Verlauf.Zeile("Antwort " + f.ID + ": übersprungen")
	case f.Art == "eingabe" || strings.HasPrefix(wert, "code "):
		a.Verlauf.Zeile("Antwort " + f.ID + ": (nicht gezeigt)")
	default:
		a.Verlauf.Zeile("Antwort " + f.ID + ": " + wert)
	}
	return nil
}

// Antworten nimmt eine Antwort aus dem Fenster an.
func (a *Ablauf) Antworten(id, wert string) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	f := a.z.Frage
	if f == nil || f.ID != id {
		return setup.ErrPasstNicht
	}
	wert = strings.TrimSpace(wert)
	if err := a.antworten(*f, wert); err != nil {
		return err
	}
	if f.Art != "warten" {
		a.z.Frage = nil
		a.senden("zustand", a.kopie())
	}
	return nil
}

// Abbrechen beendet die laufende Arbeit und räumt auf. Im letzten Schritt ist alles eingerichtet, dann läuft es zu Ende.
func (a *Ablauf) Abbrechen() {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.abbrechen != nil && !a.schluss {
		a.abbrechen()
	}
}

// LinkOeffnen öffnet nur Adressen, die das Setup genannt hat, und die Zip-Seite.
func (a *Ablauf) LinkOeffnen(adresse string) error {
	a.mu.Lock()
	ok := a.erlaubt[adresse]
	a.mu.Unlock()
	if !ok {
		return ErrPhase
	}
	return system.AdresseOeffnen(adresse)
}

// GenutOeffnen startet das App-Fenster losgelöst (FR-006).
func (a *Ablauf) GenutOeffnen() error {
	z := a.Zustand()
	if z.Phase != Fertig {
		return ErrPhase
	}
	befehl := installation.Startbefehl(z.Ziel)
	if _, err := os.Stat(befehl[0]); err != nil {
		return err
	}
	return system.Losgeloest(installation.Innen(z.Ziel), befehl...)
}

// TerminalOeffnen startet das Setup eines genUt ohne Protokoll-Modus im Terminal.
func (a *Ablauf) TerminalOeffnen() error {
	z := a.Zustand()
	if z.Fehler == nil || !z.Fehler.Terminal {
		return ErrPhase
	}
	return system.SetupImTerminal(installation.Innen(z.Ziel))
}

// OrdnerOeffnen zeigt die fertige Installation.
func (a *Ablauf) OrdnerOeffnen() error {
	z := a.Zustand()
	if z.Phase != Fertig && z.VersionAlt == "" {
		return ErrPhase
	}
	return system.OrdnerOeffnen(z.Ziel)
}

// Frist für das Aufräumen, wenn das Fenster zugeht.
const Frist = 30 * time.Second
