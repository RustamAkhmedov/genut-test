package fenster

import (
	"crypto/hmac"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"time"

	"genut/installer/internal/zugang"
)

// Sperre sorgt dafür, dass nur ein Installer läuft: Die Datei (nur für dieses Konto lesbar) nennt Port und Schlüssel des ersten.
type Sperre struct{ datei string }

func sperrdatei() (string, error) {
	ordner := os.Getenv("GENUT_INSTALLER_SPERRE")
	if ordner == "" || os.Getenv("GENUT_INSTALLER_TEST") != "1" {
		basis, err := os.UserCacheDir()
		if err != nil {
			return "", err
		}
		ordner = filepath.Join(basis, "genut-installer")
	}
	return filepath.Join(ordner, "laeuft.json"), os.MkdirAll(ordner, 0o700)
}

// Laufender liefert eine frische Adresse eines schon laufenden Installers oder "". Er muss beweisen, dass er den Schlüssel
// aus der Sperrdatei kennt: Nach einem Absturz kann auf dem Port längst ein anderes Programm lauschen.
func Laufender() string {
	datei, err := sperrdatei()
	if err != nil {
		return ""
	}
	text, err := os.ReadFile(datei)
	var z zugang.Zugang
	if err != nil || json.Unmarshal(text, &z) != nil || len(z.Schluessel) < 32 {
		return ""
	}
	if name, _, err := net.SplitHostPort(z.Host); err != nil || name != "127.0.0.1" {
		return ""
	}
	k := http.Client{Timeout: 2 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	frage := zugang.Zufall()
	a, err := k.Get("http://" + z.Host + "/beweis?frage=" + frage)
	if err != nil {
		return ""
	}
	defer a.Body.Close()
	beweis, _ := io.ReadAll(io.LimitReader(a.Body, 200))
	if a.StatusCode == http.StatusOK && hmac.Equal(beweis, []byte(z.Beweis(frage))) {
		return z.Adresse()
	}
	return ""
}

// Sperren trägt den eigenen Zugang ein.
func Sperren(z zugang.Zugang) (*Sperre, error) {
	datei, err := sperrdatei()
	if err != nil {
		return nil, err
	}
	b, _ := json.Marshal(z)
	if err := os.Remove(datei); err != nil && !errors.Is(err, os.ErrNotExist) { // neu anlegen, damit die Rechte stimmen
		return nil, err
	}
	return &Sperre{datei}, os.WriteFile(datei, b, 0o600)
}

// Freigeben löscht die Sperre.
func (s *Sperre) Freigeben() {
	if s != nil {
		_ = os.Remove(s.datei)
	}
}
