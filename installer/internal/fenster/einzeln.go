package fenster

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Sperre sorgt dafür, dass nur ein Installer läuft: Die Datei (nur für dieses Konto lesbar) nennt die Adresse des ersten.
type Sperre struct{ datei string }

type sperrInhalt struct {
	Adresse string `json:"adresse"`
}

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

// Laufender liefert die Adresse eines schon laufenden Installers oder "".
func Laufender() string {
	datei, err := sperrdatei()
	if err != nil {
		return ""
	}
	text, err := os.ReadFile(datei)
	var s sperrInhalt
	if err != nil || json.Unmarshal(text, &s) != nil {
		return ""
	}
	u, err := url.Parse(s.Adresse)
	if err != nil || u.Scheme != "http" || u.Hostname() != "127.0.0.1" {
		return ""
	}
	k := http.Client{Timeout: 2 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	a, err := k.Get(s.Adresse)
	if err != nil {
		return ""
	}
	a.Body.Close()
	if a.StatusCode == http.StatusSeeOther && strings.HasPrefix(a.Header.Get("Set-Cookie"), "genut_installer_") {
		return s.Adresse
	}
	return ""
}

// Sperren trägt die eigene Adresse ein.
func Sperren(adresse string) (*Sperre, error) {
	datei, err := sperrdatei()
	if err != nil {
		return nil, err
	}
	b, _ := json.Marshal(sperrInhalt{adresse})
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
