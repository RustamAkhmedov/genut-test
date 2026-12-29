package ablauf

import (
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const maxZeilen = 4000

// Verlauf sind die „Technischen Details“: im Speicher, am Ende als Datei im Zielordner.
type Verlauf struct {
	mu     sync.Mutex
	zeilen []string
}

// Zeile hängt eine Zeile mit Uhrzeit an.
func (v *Verlauf) Zeile(text string) {
	v.mu.Lock()
	defer v.mu.Unlock()
	if len(v.zeilen) >= maxZeilen {
		v.zeilen = append(v.zeilen[:0], v.zeilen[maxZeilen/4:]...)
	}
	v.zeilen = append(v.zeilen, time.Now().Format("15:04:05")+" "+text)
}

// Text liefert alles, optional mit Kopf.
func (v *Verlauf) Text() string {
	v.mu.Lock()
	defer v.mu.Unlock()
	return strings.Join(v.zeilen, "\n") + "\n"
}

// VorherSichern hebt den Verlauf eines abgebrochenen Versuchs auf, bevor der neue ihn überschreibt.
func VorherSichern(ziel string) {
	ordner := filepath.Join(ziel, ".werkzeuge")
	_ = os.Rename(filepath.Join(ordner, "installer.log"), filepath.Join(ordner, "installer-vorher.log"))
}

// Speichern legt den Verlauf in `.werkzeuge/installer.log` ab, wenn es dort eine Installation gibt.
func (v *Verlauf) Speichern(ziel string) {
	ordner := filepath.Join(ziel, ".werkzeuge")
	if s, err := os.Stat(ordner); err == nil && s.IsDir() {
		_ = os.WriteFile(filepath.Join(ordner, "installer.log"), []byte(v.Text()), 0o600)
	}
}
