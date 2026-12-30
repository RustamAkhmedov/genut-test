// Package system kapselt, was je Betriebssystem anders ist: freier Platz, lebende Prozesse, Starten ohne Konsole,
// Beenden eines Prozessbaums, Adressen und Ordner öffnen.
package system

import (
	"errors"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
)

// Standardordner nach FR-004, ohne Admin-Rechte.
func Standardordner() (string, error) {
	heim, err := os.UserHomeDir()
	if err != nil {
		return "", err
	}
	switch runtime.GOOS {
	case "windows":
		if lokal := os.Getenv("LOCALAPPDATA"); lokal != "" {
			return filepath.Join(lokal, "genUt"), nil
		}
		return filepath.Join(heim, "AppData", "Local", "genUt"), nil
	case "darwin":
		return filepath.Join(heim, "Applications", "genUt.app"), nil // ein Paket, siehe installation/paket.go
	}
	if daten := os.Getenv("XDG_DATA_HOME"); filepath.IsAbs(daten) {
		return filepath.Join(daten, "genUt"), nil
	}
	return filepath.Join(heim, ".local", "share", "genUt"), nil
}

// AdresseOeffnen öffnet eine https-Adresse (oder die eigene Oberfläche auf 127.0.0.1) im Standardbrowser.
func AdresseOeffnen(adresse string) error {
	u, err := url.Parse(adresse)
	if err != nil || u.Host == "" || !(u.Scheme == "https" || (u.Scheme == "http" && u.Hostname() == "127.0.0.1")) ||
		strings.ContainsAny(adresse, " \"'`\t\r\n") {
		return errors.New("Adresse nicht erlaubt")
	}
	return losschicken(oeffner(adresse))
}

// SeiteOeffnen zeigt eine eigene HTML-Datei im Standardbrowser.
func SeiteOeffnen(datei string) error {
	if s, err := os.Stat(datei); err != nil || !s.Mode().IsRegular() || filepath.Ext(datei) != ".html" {
		return errors.New("keine Seite")
	}
	return losschicken(oeffner(datei))
}

// OrdnerOeffnen zeigt einen vorhandenen Ordner im Dateimanager.
func OrdnerOeffnen(ordner string) error {
	if s, err := os.Stat(ordner); err != nil || !s.IsDir() {
		return errors.New("kein Ordner")
	}
	if runtime.GOOS == "windows" {
		return losschicken([]string{"explorer.exe", ordner})
	}
	if runtime.GOOS == "darwin" && strings.HasSuffix(ordner, ".app") && os.Getenv("GENUT_INSTALLER_OEFFNER") == "" {
		return losschicken([]string{"/usr/bin/open", "-R", ordner}) // zeigen, nicht starten
	}
	return losschicken(oeffner(ordner))
}

func oeffner(ziel string) []string {
	if b := os.Getenv("GENUT_INSTALLER_OEFFNER"); b != "" && os.Getenv("GENUT_INSTALLER_TEST") == "1" {
		return []string{b, ziel}
	}
	switch runtime.GOOS {
	case "windows":
		return []string{"rundll32.exe", "url.dll,FileProtocolHandler", ziel}
	case "darwin":
		return []string{"/usr/bin/open", ziel}
	}
	return []string{"xdg-open", ziel}
}

func losschicken(befehl []string) error {
	cmd := exec.Command(befehl[0], befehl[1:]...)
	OhneKonsole(cmd)
	if err := cmd.Start(); err != nil {
		return err
	}
	go func() { _ = cmd.Wait() }()
	return nil
}

// Losgeloest startet ein Programm, das den Installer überlebt.
func Losgeloest(ordner string, befehl ...string) error {
	cmd := exec.Command(befehl[0], befehl[1:]...)
	cmd.Dir = ordner
	cmd.Env = slices.DeleteFunc(os.Environ(), func(z string) bool { return strings.HasPrefix(z, "GENUT_SPRACHE=") }) // sie ginge dem Umschalter in genUt vor
	losloesen(cmd)
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

// SetupImTerminal öffnet das Setup in einem sichtbaren Terminal (Rückfall für alte Versionen ohne Protokoll-Modus).
func SetupImTerminal(ordner string) error {
	switch runtime.GOOS {
	case "windows":
		cmd := exec.Command("cmd.exe", "/c", "start", "genUt einrichten", filepath.Join(ordner, "setup.bat"))
		cmd.Dir = ordner
		OhneKonsole(cmd)
		return cmd.Run()
	case "darwin":
		return losschicken([]string{"/usr/bin/open", "-a", "Terminal", filepath.Join(ordner, "setup.sh")})
	}
	skript := filepath.Join(ordner, "setup.sh")
	for _, t := range [][]string{{"xdg-terminal-exec"}, {"konsole", "--hold", "-e"}, {"gnome-terminal", "--"}, {"xfce4-terminal", "--hold", "-x"},
		{"x-terminal-emulator", "-e"}, {"xterm", "-hold", "-e"}} {
		if p, err := exec.LookPath(t[0]); err == nil {
			return Losgeloest(ordner, append(append([]string{p}, t[1:]...), "bash", skript)...)
		}
	}
	return errors.New("kein Terminal gefunden")
}
