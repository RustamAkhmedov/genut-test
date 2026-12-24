// genUt-Installer: lädt das neueste genUt von GitHub, prüft es, packt es aus und führt dessen Setup-Skript in einem Fenster
// aus (Feature 015, specs/015-website-installer/contracts/installer.md). Nur Standardbibliothek.
package main

import (
	"embed"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/signal"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"

	"genut/installer/internal/ablauf"
	"genut/installer/internal/fenster"
	"genut/installer/internal/release"
	"genut/installer/internal/server"
	"genut/installer/internal/system"
)

//go:embed ui
var ui embed.FS

// version setzt der Build: -ldflags "-X main.version=0.5.0"
var version = "entwicklung"

func main() { os.Exit(laufen(os.Args[1:], os.Stdout, os.Stderr)) }

type schalter struct {
	ziel, quelle, antworten  string
	ohneFenster, kiAus, vers bool
}

const hilfe = `genUt-Installer

  genut-installer [--ziel <ordner>] [--ohne-fenster] [--antworten <datei>] [--ki-aus] [--version] [--hilfe]

  --ziel <ordner>       Zielordner (sonst der Standard des Systems)
  --ohne-fenster        Fortschritt als Text; Fragen beantworten --antworten oder der Standard
  --antworten <datei>   eine Antwort je Zeile, der Reihe nach
  --ki-aus              KI-Schritte überspringen
  --quelle <adresse>    Testquelle statt GitHub, nur mit GENUT_INSTALLER_TEST=1
`

func laufen(args []string, aus, fehlaus io.Writer) int {
	var s schalter
	f := flag.NewFlagSet("genut-installer", flag.ContinueOnError)
	f.SetOutput(io.Discard)
	f.StringVar(&s.ziel, "ziel", "", "")
	f.StringVar(&s.quelle, "quelle", "", "")
	f.StringVar(&s.antworten, "antworten", "", "")
	f.BoolVar(&s.ohneFenster, "ohne-fenster", false, "")
	f.BoolVar(&s.kiAus, "ki-aus", false, "")
	f.BoolVar(&s.vers, "version", false, "")
	zeigeHilfe := f.Bool("hilfe", false, "")
	if err := f.Parse(args); err != nil || f.NArg() > 0 {
		if errors.Is(err, flag.ErrHelp) {
			fmt.Fprint(aus, hilfe)
			return 0
		}
		if err == nil {
			err = fmt.Errorf("unbekannt: %s", f.Arg(0))
		}
		fmt.Fprintf(fehlaus, "%v\n\n%s", err, hilfe)
		return 2
	}
	if *zeigeHilfe {
		fmt.Fprint(aus, hilfe)
		return 0
	}
	if s.vers {
		fmt.Fprintln(aus, "genUt-Installer "+version)
		return 0
	}
	quelle := release.GitHub()
	if s.quelle != "" {
		if os.Getenv("GENUT_INSTALLER_TEST") != "1" {
			fmt.Fprintln(fehlaus, "--quelle gilt nur mit GENUT_INSTALLER_TEST=1.")
			return 2
		}
		var err error
		if quelle, err = release.Test(s.quelle); err != nil {
			fmt.Fprintln(fehlaus, err)
			return 2
		}
	}
	e := ablauf.Einstellungen{Version: version, Ziel: s.ziel, Quelle: quelle, KIAus: s.kiAus}
	if s.ohneFenster {
		automatik, err := antworten(s.antworten)
		if err != nil {
			fmt.Fprintln(fehlaus, err)
			return 2
		}
		e.Automatik = automatik
	}
	a, err := ablauf.Neu(e)
	if err != nil {
		system.Melden("genUt-Installer", err.Error())
		return 1
	}
	signale := make(chan os.Signal, 1)
	signal.Notify(signale, os.Interrupt, syscall.SIGTERM, syscall.SIGHUP)
	if s.ohneFenster {
		return ohneFenster(a, signale, aus)
	}
	return mitFenster(a, signale)
}

// antworten liest die Datei; sind alle Zeilen verbraucht, gilt der Standard. Eine Anmeldung bei Claude braucht ein Fenster.
func antworten(datei string) (func(ablauf.Frage) (string, bool), error) {
	var zeilen []string
	if datei != "" {
		text, err := os.ReadFile(datei)
		if err != nil {
			return nil, err
		}
		zeilen = strings.Split(strings.TrimRight(strings.ReplaceAll(string(text), "\r", ""), "\n"), "\n")
	}
	var mu sync.Mutex
	return func(f ablauf.Frage) (string, bool) {
		mu.Lock()
		defer mu.Unlock()
		if f.Art == "warten" {
			return "", false
		}
		if len(zeilen) > 0 {
			w := zeilen[0]
			zeilen = zeilen[1:]
			return w, true
		}
		if f.ID == "claude_anmelden" {
			return "n", true
		}
		return "", true
	}, nil
}

func ohneFenster(a *ablauf.Ablauf, signale chan os.Signal, aus io.Writer) int {
	ereignisse, weg := a.Zuhoeren()
	gelesen := make(chan struct{})
	go func() {
		defer close(gelesen)
		zuletzt := -100
		for e := range ereignisse {
			switch d := e.Daten.(type) {
			case ablauf.Meldung:
				fmt.Fprintf(aus, "  %-4s %s\n", d.Art, d.Text)
			case ablauf.Zustand:
				if d.Phase == ablauf.Willkommen || d.Phase == ablauf.Aktualisieren || d.Phase == ablauf.Reparieren || d.Phase == ablauf.Fortsetzen {
					fmt.Fprintf(aus, "%s: %s (alt %q, neu %q)\n", d.Phase, d.Ziel, d.VersionAlt, d.VersionNeu)
				}
			case map[string]string:
				if e.Art == "schritt" {
					fmt.Fprintf(aus, "[%s] %s\n", d["id"], d["titel"])
				}
			case map[string]any:
				if p, ok := d["prozent"].(int); ok && (p < zuletzt || p >= zuletzt+25) {
					zuletzt = p
					fmt.Fprintf(aus, "  %3d%% %v\n", p, d["text"])
				}
			}
		}
	}()
	go func() {
		<-signale
		a.Abbrechen()
	}()
	_ = a.Pruefen("")
	a.Warten()
	if z := a.Zustand(); z.Phase != ablauf.Fehler && z.Phase != ablauf.Start {
		modus := z.Phase
		if modus == ablauf.Willkommen {
			modus = "installieren"
		} else if modus == ablauf.Fortsetzen {
			modus = ablauf.Reparieren
		}
		_ = a.Starten("", modus)
		a.Warten()
	}
	z := a.Zustand()
	weg()
	<-gelesen
	switch {
	case z.Phase == ablauf.Fertig:
		fmt.Fprintln(aus, "FERTIG "+z.Ziel)
		return 0
	case z.Fehler != nil && z.Phase == ablauf.Fehler:
		fmt.Fprintf(aus, "FEHLER %s %s\n", z.Fehler.Code, z.Fehler.Text)
		fmt.Fprint(aus, a.Verlauf.Text())
		switch z.Fehler.Code {
		case "E_ZIEL", "E_GIT", "E_ROOT", "E_PFAD", "E_SCHREIBEN", "E_NEUER":
			return 3
		}
		return 1
	}
	fmt.Fprintln(aus, "ABGEBROCHEN")
	return 130
}

func mitFenster(a *ablauf.Ablauf, signale chan os.Signal) int {
	if adresse := fenster.Laufender(); adresse != "" { // schon offen: nur das Fenster nochmal zeigen
		f, err := fenster.Oeffnen(adresse)
		if err != nil {
			system.Melden("genUt-Installer", "Der Installer läuft schon, sein Fenster ließ sich aber nicht öffnen.")
			return 1
		}
		if f.App {
			<-f.Zu
			f.Schliessen()
		}
		return 0
	}
	seiten, err := fs.Sub(ui, "ui")
	if err != nil {
		return 1
	}
	s, err := server.Starten(a, seiten)
	if err != nil {
		system.Melden("genUt-Installer", "Der Installer konnte sein Fenster nicht vorbereiten: "+err.Error())
		return 1
	}
	defer s.Schliessen()
	sperre, err := fenster.Sperren(s.Adresse)
	if err != nil {
		a.Verlauf.Zeile("Sperrdatei: " + err.Error())
	}
	defer sperre.Freigeben()
	_ = a.Pruefen("")
	f, err := fenster.Oeffnen(s.Adresse)
	if err != nil {
		system.Melden("genUt-Installer", "Es ließ sich kein Browser öffnen. Öffne diese Adresse selbst:\n"+s.Adresse)
	}
	defer f.Schliessen()
	warten(a, s, f, signale)
	a.Abbrechen()
	aufgeraeumt := make(chan struct{})
	go func() { a.Warten(); close(aufgeraeumt) }()
	select {
	case <-aufgeraeumt:
	case <-time.After(ablauf.Frist): // den Rest holt der nächste Start nach
	}
	return 0
}

// warten endet mit dem Fenster: „genUt öffnen“, Fenster zu, Signal, oder zu lange kein Lebenszeichen.
func warten(a *ablauf.Ablauf, s *server.Server, f *fenster.Fenster, signale chan os.Signal) {
	frist := 10 * time.Minute // Tab im Standardbrowser
	if f.App && runtime.GOOS == "darwin" {
		frist = 15 * time.Second // macOS: Der Browser läuft nach dem letzten Fenster weiter
	}
	zu := f.Zu
	takt := time.NewTicker(time.Second)
	defer takt.Stop()
	for {
		select {
		case <-s.Ende:
			return
		case <-signale:
			return
		case <-zu:
			zu = nil
			if gesehen, _, _ := s.Leben(); gesehen {
				return
			}
			// Der Browser ging sofort wieder zu, ohne die Seite zu laden: normaler Browser als Ersatz
			a.Verlauf.Zeile("Das App-Fenster ließ sich nicht öffnen, nehme den Standardbrowser")
			frist = 10 * time.Minute
			if err := system.AdresseOeffnen(s.Adresse); err != nil {
				system.Melden("genUt-Installer", "Es ließ sich kein Browser öffnen. Öffne diese Adresse selbst:\n"+s.Adresse)
			}
		case <-takt.C:
			gesehen, verbunden, seit := s.Leben()
			if !verbunden && (gesehen && seit > frist || seit > 10*time.Minute) {
				a.Verlauf.Zeile("Kein Fenster mehr offen")
				return
			}
		}
	}
}
