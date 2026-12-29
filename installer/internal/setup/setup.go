// Package setup führt das Setup-Skript im Protokoll-Modus aus (Feature 015 T012, contracts/setup-protokoll.md): Zeilen
// werden zu Ereignissen, Antworten gehen über stdin. Eigene Setup-Logik gibt es hier nicht (FR-005).
package setup

import (
	"bufio"
	"context"
	"errors"
	"io"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"

	"genut/installer/internal/system"
	"genut/installer/internal/texte"
)

// Ereignis ist eine Zeile des Protokolls, schon geprüft und zerlegt.
type Ereignis struct {
	Art      string // SCHRITT, FORTSCHRITT, INFO, OK, WARN, LOG, FRAGE, BROWSER
	ID       string
	Text     string
	Standard string
	Prozent  int // -1 = unbekannt
	Adresse  string
}

// Fehler, die der Ablauf unterscheiden muss.
var (
	ErrKeinProtokoll = errors.New("das Setup kennt den Protokoll-Modus nicht")
	ErrNeuer         = errors.New("das Setup spricht eine neuere Protokoll-Version")
	ErrPasstNicht    = errors.New("diese Frage ist nicht (mehr) offen")
	ErrWert          = errors.New("diese Antwort ist nicht erlaubt")
)

// Ergebnis steht in der ENDE-Zeile.
type Ergebnis struct {
	Code int
	Text string
}

// Lauf ist ein laufendes Setup.
type Lauf struct {
	mu    sync.Mutex
	ein   io.WriteCloser
	offen *Ereignis // Frage, auf die noch eine Antwort fehlt
}

// Befehl startet das Skript im Ordner; Tests setzen einen eigenen.
func Befehl(ordner string) []string {
	if runtime.GOOS == "windows" {
		ps := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
		if _, err := os.Stat(ps); err != nil {
			ps = "powershell.exe"
		}
		// -InputFormat None: sonst wartet Windows PowerShell selbst auf stdin
		return []string{ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-InputFormat", "None", "-File", filepath.Join(ordner, "setup.ps1"), "-Gui"}
	}
	bash := "/bin/bash"
	if _, err := os.Stat(bash); err != nil {
		bash = "bash"
	}
	return []string{bash, filepath.Join(ordner, "setup.sh"), "--gui"}
}

var (
	nachEnde = 10 * time.Second // so lange darf das Skript nach ENDE noch brauchen
	nachExit = 2 * time.Second  // Rest der Ausgabe nach dem Ende des Skripts
	sanft    = 5 * time.Second  // Zeit zum Aufräumen beim Abbrechen
)

// Ausfuehren läuft bis ENDE. melden bekommt jedes Ereignis der Reihe nach und darf darin l.Antworten aufrufen.
func Ausfuehren(ctx context.Context, ordner string, befehl []string, start func(*Lauf), melden func(Ereignis)) (Ergebnis, error) {
	cmd := exec.Command(befehl[0], befehl[1:]...)
	cmd.Dir = ordner
	cmd.Env = umgebung()
	system.EigeneGruppe(cmd)
	ein, err := cmd.StdinPipe()
	if err != nil {
		return Ergebnis{}, err
	}
	lesen, schreiben, err := os.Pipe()
	if err != nil {
		return Ergebnis{}, err
	}
	cmd.Stdout, cmd.Stderr = schreiben, schreiben
	if err := cmd.Start(); err != nil {
		lesen.Close()
		schreiben.Close()
		return Ergebnis{}, err
	}
	schreiben.Close()
	l := &Lauf{ein: ein}
	start(l)

	fertig, schluss := make(chan struct{}), make(chan struct{})
	defer close(schluss)
	go func() { _ = cmd.Wait(); close(fertig) }()
	zeilen := make(chan string, 64)
	go func() { // endet mit der Ausgabe; ein Enkelprozess, der sie offen hält, hält nur diese Goroutine auf
		defer lesen.Close()
		defer close(zeilen)
		r := bufio.NewReaderSize(lesen, 64<<10)
		for {
			z, err := r.ReadString('\n')
			if z != "" {
				select {
				case zeilen <- strings.ToValidUTF8(strings.TrimRight(z, "\r\n"), "\uFFFD"):
				case <-schluss:
					return
				}
			}
			if err != nil {
				return
			}
		}
	}()
	beenden := func() {
		l.schliessen() // EOF: Das Setup räumt selbst auf und endet mit 130
		select {
		case <-fertig:
		case <-time.After(sanft):
			system.BaumBeenden(cmd.Process, false)
			select {
			case <-fertig:
			case <-time.After(sanft):
				system.BaumBeenden(cmd.Process, true)
			}
		}
	}

	proto, exit := false, (<-chan struct{})(fertig)
	var rest <-chan time.Time
	for {
		select {
		case <-ctx.Done():
			beenden()
			return Ergebnis{Code: 130}, ctx.Err()
		case <-exit:
			exit, rest = nil, time.After(nachExit)
			continue
		case <-rest:
			return l.ohneEnde(cmd, proto)
		case z, offen := <-zeilen:
			if !offen {
				select {
				case <-fertig:
				case <-ctx.Done():
					beenden()
					return Ergebnis{Code: 130}, ctx.Err()
				case <-time.After(nachEnde):
					beenden()
				}
				return l.ohneEnde(cmd, proto)
			}
			felder := strings.Split(z, "\t")
			if felder[0] == "PROTO" && !proto {
				if len(felder) < 2 || felder[1] != "1" {
					beenden()
					return Ergebnis{}, ErrNeuer
				}
				proto = true
				continue
			}
			if felder[0] == "ENDE" && proto && len(felder) >= 2 {
				e := Ergebnis{Text: strings.Join(felder[2:], " ")}
				if e.Code, err = strconv.Atoi(felder[1]); err != nil {
					e.Code = 1
				}
				select {
				case <-fertig:
				case <-time.After(nachEnde):
					beenden()
				}
				return e, nil
			}
			e := zerlegen(felder, z)
			if !proto {
				e = Ereignis{Art: "LOG", Text: sauber(z)}
			}
			l.merken(e)
			if e.Art != "LOG" || e.Text != "" {
				melden(e)
			}
		}
	}
}

func (l *Lauf) ohneEnde(cmd *exec.Cmd, proto bool) (Ergebnis, error) {
	l.schliessen()
	if !proto {
		return Ergebnis{Code: 1}, ErrKeinProtokoll
	}
	code := 1
	if cmd.ProcessState != nil && cmd.ProcessState.ExitCode() > 0 {
		code = cmd.ProcessState.ExitCode()
	}
	return Ergebnis{Code: code, Text: texte.T("Das Setup wurde unerwartet beendet.")}, nil
}

func (l *Lauf) schliessen() {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.offen = nil
	_ = l.ein.Close()
}

// merken verfolgt, was gerade offen ist.
func (l *Lauf) merken(e Ereignis) {
	if e.Art == "FRAGE" {
		l.mu.Lock()
		defer l.mu.Unlock()
		l.offen = &e
	}
}

// Antworten prüft den Wert gegen die offene Frage und schreibt ihn an das Setup.
func (l *Lauf) Antworten(id, wert string) error {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.offen == nil || l.offen.ID != id {
		return ErrPasstNicht
	}
	if wert != "j" && wert != "n" && wert != "" {
		return ErrWert
	}
	l.offen = nil
	_, err := io.WriteString(l.ein, wert+"\n")
	return err
}

func sauber(text string) string {
	return strings.TrimSpace(strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return ' '
		}
		return r
	}, text))
}

// zerlegen macht aus einer Zeile ein Ereignis; Unbekanntes oder Unvollständiges wird LOG.
func zerlegen(f []string, zeile string) Ereignis {
	feld := func(i int) string {
		if i < len(f) {
			return sauber(f[i])
		}
		return ""
	}
	e := Ereignis{Art: f[0], ID: feld(1), Prozent: -1}
	genug := map[string]int{"SCHRITT": 3, "FORTSCHRITT": 3, "INFO": 2, "OK": 2, "WARN": 2, "LOG": 2, "FRAGE": 4, "BROWSER": 2}[e.Art]
	if genug == 0 || len(f) < genug {
		return Ereignis{Art: "LOG", Text: sauber(zeile)}
	}
	switch e.Art {
	case "SCHRITT":
		e.Text = feld(2)
	case "FORTSCHRITT":
		e.ID, e.Text = "", feld(2)
		if n, err := strconv.Atoi(feld(1)); err == nil && n >= 0 && n <= 100 {
			e.Prozent = n
		}
	case "INFO", "OK", "WARN", "LOG":
		e.ID, e.Text = "", feld(1)
	case "FRAGE":
		e.Standard, e.Text = feld(2), feld(3)
	case "BROWSER":
		u, err := url.Parse(feld(1))
		if err != nil || u.Scheme != "https" || u.Host == "" || u.User != nil {
			return Ereignis{Art: "LOG", Text: "Adresse verworfen: " + feld(1)}
		}
		e.ID, e.Adresse = "", u.String()
	}
	return e
}

// umgebung mit der Sprache fürs Setup, ohne Variablen, die Windows PowerShell stören.
func umgebung() []string {
	var erg []string
	for _, z := range os.Environ() {
		if name, _, _ := strings.Cut(z, "="); !strings.EqualFold(name, "PSModulePath") && !strings.HasPrefix(name, "GENUT_INSTALLER_") && name != "GENUT_SPRACHE" {
			erg = append(erg, z)
		}
	}
	return append(erg, "GENUT_SPRACHE="+texte.Sprache())
}
