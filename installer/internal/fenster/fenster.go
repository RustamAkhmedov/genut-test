// Package fenster zeigt die Oberfläche in Chrome oder Edge als eigenes Fenster mit Wegwerf-Profil, sonst im Standardbrowser
// (Feature 015 T014). Orte und Startschalter wie genut/funktionen/fenster/browser.py (013).
package fenster

import (
	"html"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"time"

	"genut/installer/internal/system"
)

type programm struct {
	windowsOrdner, windowsExe, macos string
	linux                            []string
	flatpak, snap                    string
}

// Chrome vor Edge wie in der App.
var programme = []programm{
	{filepath.Join("Google", "Chrome"), "chrome.exe", "Google Chrome", []string{"google-chrome-stable", "google-chrome"}, "com.google.Chrome", "google-chrome"},
	{filepath.Join("Microsoft", "Edge"), "msedge.exe", "Microsoft Edge", []string{"microsoft-edge-stable", "microsoft-edge"}, "com.microsoft.Edge", ""},
}

// Finden liefert Chrome oder Edge oder "". `GENUT_INSTALLER_BROWSER` (Pfad oder `keiner`) gilt nur im Testmodus.
func Finden() string {
	if v := os.Getenv("GENUT_INSTALLER_BROWSER"); v != "" && os.Getenv("GENUT_INSTALLER_TEST") == "1" {
		if v == "keiner" {
			return ""
		}
		return v
	}
	for _, p := range programme {
		for _, ort := range orte(p, runtime.GOOS, os.Getenv) {
			if s, err := os.Stat(ort); err == nil && s.Mode().IsRegular() {
				return ort
			}
		}
	}
	return ""
}

func orte(p programm, sys string, env func(string) string) (erg []string) {
	heim := env("HOME")
	switch sys {
	case "windows":
		for _, v := range []string{"ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"} {
			if env(v) != "" {
				erg = append(erg, filepath.Join(env(v), p.windowsOrdner, "Application", p.windowsExe))
			}
		}
		return append(erg, registry(p.windowsExe)...)
	case "darwin":
		for _, basis := range []string{"/", heim} {
			erg = append(erg, filepath.Join(basis, "Applications", p.macos+".app", "Contents", "MacOS", p.macos))
		}
		return erg
	}
	for _, ordner := range filepath.SplitList(env("PATH")) {
		for _, name := range p.linux {
			erg = append(erg, filepath.Join(ordner, name))
		}
	}
	for _, basis := range []string{"/var/lib", filepath.Join(heim, ".local", "share")} {
		erg = append(erg, filepath.Join(basis, "flatpak", "exports", "bin", p.flatpak))
	}
	if p.snap != "" {
		erg = append(erg, filepath.Join("/snap/bin", p.snap))
	}
	return erg
}

func schalter(url, profil string) []string {
	return []string{"--app=" + url, "--user-data-dir=" + profil, "--class=genut-installer", "--window-size=760,780", "--no-first-run",
		"--no-default-browser-check", "--disable-sync", "--disable-background-mode", "--disable-features=msEdgeStartupBoost,Translate"}
}

// Fenster ist die offene Oberfläche.
type Fenster struct {
	App    bool          // eigenes Fenster (sonst ein Tab im Standardbrowser)
	Zu     chan struct{} // App: der Browser-Prozess ist zu Ende
	cmd    *exec.Cmd
	profil string // macOS: darin liegt auch die Startdatei
	start  string // Ordner der Startdatei für den Standardbrowser
	einmal sync.Once
}

// mitStartdatei: Unter macOS sieht jedes Konto die Aufrufzeilen aller Programme. Der Browser bekommt deshalb eine private Datei,
// die ihn weiterschickt. Unter Linux prüft der Server stattdessen das Konto (system.AusFremdemKonto): Ein Browser aus Snap oder
// Flatpak könnte die Datei nicht lesen.
var mitStartdatei = runtime.GOOS == "darwin"

// startdatei legt die Weiterleitung in einen Ordner, den nur dieses Konto lesen kann.
func startdatei(ordner, adresse string) (string, error) {
	datei := filepath.Join(ordner, "start.html")
	return datei, os.WriteFile(datei, []byte(`<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=`+
		html.EscapeString(adresse)+`"><title>genUt</title>`), 0o600)
}

// Oeffnen startet das Fenster; ohne Chrome/Edge oder wenn der Start scheitert, den Standardbrowser.
func Oeffnen(url string) (*Fenster, error) {
	f := &Fenster{Zu: make(chan struct{})}
	if pfad := Finden(); pfad != "" {
		profil, err := os.MkdirTemp("", "genut-installer-")
		ziel := url
		if err == nil && mitStartdatei {
			if ziel, err = startdatei(profil, url); err != nil {
				os.RemoveAll(profil)
			}
			ziel = "file://" + ziel
		}
		if err == nil {
			f.cmd, f.profil = exec.Command(pfad, schalter(ziel, profil)...), profil
			system.EigeneGruppe(f.cmd)
			if err = f.cmd.Start(); err == nil {
				f.App = true
				go func() { _ = f.cmd.Wait(); close(f.Zu) }()
				return f, nil
			}
			os.RemoveAll(profil)
			f.cmd, f.profil = nil, ""
		}
	}
	return f, f.Standardbrowser(url)
}

// Standardbrowser öffnet die Oberfläche als Tab.
func (f *Fenster) Standardbrowser(url string) error {
	if !mitStartdatei {
		return system.AdresseOeffnen(url)
	}
	if f.start == "" {
		ordner, err := os.MkdirTemp("", "genut-installer-")
		if err != nil {
			return err
		}
		f.start = ordner
	}
	datei, err := startdatei(f.start, url)
	if err != nil {
		return err
	}
	return system.SeiteOeffnen(datei)
}

// Schliessen beendet das eigene Fenster und löscht das Wegwerf-Profil.
func (f *Fenster) Schliessen() {
	f.einmal.Do(func() {
		if f.start != "" {
			os.RemoveAll(f.start)
		}
		if f.cmd == nil {
			return
		}
		for i, hart := range []bool{false, true} {
			select {
			case <-f.Zu:
			default:
				system.BaumBeenden(f.cmd.Process, hart)
				select {
				case <-f.Zu:
				case <-time.After(time.Duration(3-i) * time.Second):
				}
			}
		}
		for i := 0; i < 20 && os.RemoveAll(f.profil) != nil; i++ { // Hilfsprozesse schreiben noch kurz weiter
			time.Sleep(100 * time.Millisecond)
		}
	})
}
