package ablauf

import (
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const maxZeilen = 4000

// Verlauf sind die „Technischen Details“: im Speicher, am Ende als Datei im Zielordner. Geheimnisse kommen nie hinein,
// auch nicht, wenn ein Programm sie ausgeben sollte (SC-008).
type Verlauf struct {
	mu      sync.Mutex
	zeilen  []string
	geheim  []string
	beginnt time.Time
}

// Geheim merkt einen Wert, der ab jetzt in keinem Text mehr auftaucht.
func (v *Verlauf) Geheim(wert string) {
	if wert = strings.TrimSpace(wert); len(wert) >= 4 {
		v.mu.Lock()
		v.geheim = append(v.geheim, wert)
		v.mu.Unlock()
	}
}

// Sauber ersetzt gemerkte Geheimnisse.
func (v *Verlauf) Sauber(text string) string {
	v.mu.Lock()
	defer v.mu.Unlock()
	for _, g := range v.geheim {
		text = strings.ReplaceAll(text, g, "•••")
	}
	return text
}

// Zeile hängt eine Zeile mit Uhrzeit an.
func (v *Verlauf) Zeile(text string) {
	text = v.Sauber(text)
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
