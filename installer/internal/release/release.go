// Package release bestimmt die neueste genUt-Version bei GitHub (Feature 015 T009, research R7): erst über die API, bei
// Abruflimit oder Fehler über die festen Adressen `releases/latest/download/…`.
package release

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"

	"genut/installer/internal/fehler"
)

const (
	repo       = "RustamAkhmedov/genut-test"
	summenName = "SHA256SUMS"
	// ZipSeite ist der Weg ohne Installer.
	ZipSeite = "https://github.com/" + repo + "/releases/latest"
)

var (
	tagForm = regexp.MustCompile(`^genut-v([0-9]+\.[0-9]+\.[0-9]+)$`)
	zipForm = regexp.MustCompile(`^genut-v([0-9]+\.[0-9]+\.[0-9]+)\.zip$`)
	summe   = regexp.MustCompile(`^([0-9a-fA-F]{64}) [ *]([^/\\]+)$`)
)

// Quelle ist GitHub oder (nur im Testmodus) ein Testserver, der wie GitHub antwortet.
type Quelle struct {
	API, Web string
	test     string // erlaubter Host im Testmodus
}

// GitHub ist die einzige Quelle im Normalbetrieb.
func GitHub() Quelle { return Quelle{API: "https://api.github.com", Web: "https://github.com"} }

// Test baut eine Quelle für `--quelle`.
func Test(basis string) (Quelle, error) {
	u, err := url.Parse(strings.TrimSuffix(basis, "/"))
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return Quelle{}, errors.New("--quelle braucht eine Adresse wie http://127.0.0.1:8099")
	}
	return Quelle{API: u.String(), Web: u.String(), test: u.Host}, nil
}

// Erlaubt: nur HTTPS von GitHub (FR-003), im Testmodus nur der Testserver.
func (q Quelle) Erlaubt(u *url.URL) bool {
	if q.test != "" {
		return u.Host == q.test
	}
	h := strings.ToLower(u.Hostname())
	return u.Scheme == "https" && u.User == nil && (u.Port() == "" || u.Port() == "443") &&
		(h == "github.com" || h == "api.github.com" || strings.HasSuffix(h, ".githubusercontent.com"))
}

// Client folgt Weiterleitungen nur zu erlaubten Adressen und nutzt den Proxy des Systems.
func (q Quelle) Client() *http.Client {
	t := http.DefaultTransport.(*http.Transport).Clone()
	t.TLSHandshakeTimeout, t.ResponseHeaderTimeout = 15*time.Second, 30*time.Second
	return &http.Client{Transport: t, CheckRedirect: func(r *http.Request, bisher []*http.Request) error {
		if len(bisher) >= 10 {
			return errors.New("zu viele Weiterleitungen")
		}
		if !q.Erlaubt(r.URL) {
			return fmt.Errorf("Weiterleitung zu %s abgewiesen", r.URL.Host)
		}
		return nil
	}}
}

// Holen fragt eine erlaubte Adresse ab und übersetzt Fehler in E_NETZ/E_LIMIT/E_RELEASE.
func (q Quelle) Holen(ctx context.Context, adresse string) (*http.Response, error) {
	u, err := url.Parse(adresse)
	if err != nil || !q.Erlaubt(u) {
		return nil, fehler.Neu("E_RELEASE", fmt.Errorf("Adresse nicht erlaubt: %q", adresse))
	}
	r, err := http.NewRequestWithContext(ctx, http.MethodGet, adresse, nil)
	if err != nil {
		return nil, err
	}
	r.Header.Set("User-Agent", "genut-installer")
	a, err := q.Client().Do(r)
	if err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, fehler.Neu("E_NETZ", err)
	}
	if a.StatusCode == http.StatusOK {
		return a, nil
	}
	a.Body.Close()
	ursache := fmt.Errorf("%s: HTTP %d", u.Path, a.StatusCode)
	switch {
	case a.StatusCode == http.StatusForbidden || a.StatusCode == http.StatusTooManyRequests:
		return nil, fehler.Neu("E_LIMIT", ursache)
	case a.StatusCode >= 500:
		return nil, fehler.Neu("E_NETZ", ursache)
	}
	return nil, fehler.Neu("E_RELEASE", ursache)
}

// Release ist die neueste Version mit Adresse und Prüfsumme des Programm-Zips.
type Release struct {
	Version string
	ZipName string
	ZipURL  string
	SHA256  string
}

// Neueste fragt die API und weicht bei jedem Fehler auf die festen Adressen aus.
func Neueste(ctx context.Context, q Quelle) (Release, error) {
	ctx, ab := context.WithTimeout(ctx, 60*time.Second)
	defer ab()
	r, err := ueberAPI(ctx, q)
	if err == nil {
		return r, nil
	}
	if ctx.Err() == context.Canceled {
		return Release{}, ctx.Err()
	}
	r, zweiter := ueberFesteAdresse(ctx, q)
	if zweiter == nil {
		return r, nil
	}
	if ctx.Err() == context.Canceled {
		return Release{}, ctx.Err()
	}
	erster := fehler.Von(err)
	if erster.Code == "E_LIMIT" && fehler.Code(zweiter) == "E_NETZ" {
		erster = fehler.Von(zweiter)
	}
	return Release{}, fehler.Neu(erster.Code, errors.Join(err, zweiter))
}

func ueberAPI(ctx context.Context, q Quelle) (Release, error) {
	a, err := q.Holen(ctx, q.API+"/repos/"+repo+"/releases/latest")
	if err != nil {
		return Release{}, err
	}
	defer a.Body.Close()
	var d struct {
		Tag      string `json:"tag_name"`
		Entwurf  bool   `json:"draft"`
		Vorab    bool   `json:"prerelease"`
		Beilagen []struct {
			Name string `json:"name"`
			URL  string `json:"browser_download_url"`
		} `json:"assets"`
	}
	if err := json.NewDecoder(io.LimitReader(a.Body, 5<<20)).Decode(&d); err != nil {
		return Release{}, fehler.Neu("E_RELEASE", err)
	}
	m := tagForm.FindStringSubmatch(d.Tag)
	if m == nil || d.Entwurf || d.Vorab {
		return Release{}, fehler.Neu("E_RELEASE", fmt.Errorf("Tag %q, Entwurf %v, Vorabversion %v", d.Tag, d.Entwurf, d.Vorab))
	}
	r, summen := Release{Version: m[1], ZipName: d.Tag + ".zip"}, ""
	for _, b := range d.Beilagen {
		switch b.Name {
		case r.ZipName:
			r.ZipURL = b.URL
		case summenName:
			summen = b.URL
		}
	}
	if r.ZipURL == "" || summen == "" {
		return Release{}, fehler.Neu("E_RELEASE", errors.New("Zip oder "+summenName+" fehlt im Release"))
	}
	if u, err := url.Parse(r.ZipURL); err != nil || !q.Erlaubt(u) {
		return Release{}, fehler.Neu("E_RELEASE", fmt.Errorf("Adresse nicht erlaubt: %q", r.ZipURL))
	}
	liste, err := pruefsummen(ctx, q, summen)
	if err != nil {
		return Release{}, err
	}
	if r.SHA256 = liste[r.ZipName]; r.SHA256 == "" {
		return Release{}, fehler.Neu("E_RELEASE", errors.New(r.ZipName+" fehlt in "+summenName))
	}
	return r, nil
}

func ueberFesteAdresse(ctx context.Context, q Quelle) (Release, error) {
	basis := q.Web + "/" + repo + "/releases/latest/download/"
	liste, err := pruefsummen(ctx, q, basis+summenName)
	if err != nil {
		return Release{}, err
	}
	for name, wert := range liste {
		if m := zipForm.FindStringSubmatch(name); m != nil {
			return Release{Version: m[1], ZipName: name, ZipURL: basis + name, SHA256: wert}, nil
		}
	}
	return Release{}, fehler.Neu("E_RELEASE", errors.New("kein Programm-Zip in "+summenName))
}

func pruefsummen(ctx context.Context, q Quelle, adresse string) (map[string]string, error) {
	a, err := q.Holen(ctx, adresse)
	if err != nil {
		return nil, err
	}
	defer a.Body.Close()
	text, err := io.ReadAll(io.LimitReader(a.Body, 1<<20))
	if err != nil {
		return nil, fehler.Neu("E_NETZ", err)
	}
	liste := map[string]string{}
	for _, zeile := range strings.Split(string(text), "\n") {
		if m := summe.FindStringSubmatch(strings.TrimRight(zeile, "\r")); m != nil {
			liste[m[2]] = strings.ToLower(m[1])
		}
	}
	return liste, nil
}

// Vergleich zweier Versionen X.Y.Z: -1, 0 oder 1; ok ist false, wenn eine davon keine ist.
func Vergleich(a, b string) (int, bool) {
	x, ok1 := zahlen(a)
	y, ok2 := zahlen(b)
	if !ok1 || !ok2 {
		return 0, false
	}
	for i := range x {
		if x[i] != y[i] {
			if x[i] < y[i] {
				return -1, true
			}
			return 1, true
		}
	}
	return 0, true
}

func zahlen(v string) (erg [3]int, ok bool) {
	teile := strings.Split(v, ".")
	if len(teile) != 3 {
		return erg, false
	}
	for i, t := range teile {
		n, err := strconv.Atoi(t)
		if err != nil || n < 0 || strings.HasPrefix(t, "+") {
			return erg, false
		}
		erg[i] = n
	}
	return erg, true
}
