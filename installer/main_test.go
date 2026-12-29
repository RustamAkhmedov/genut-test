package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"errors"
	"fmt"
	"io/fs"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"genut/installer/internal/ablauf"
	"genut/installer/internal/mitgebracht"
	"genut/installer/internal/release"
)

// miniZip packt testdaten/mini, optional mit weiteren Dateien.
func miniZip(t *testing.T, version string, dazu map[string]string) []byte {
	t.Helper()
	var puffer bytes.Buffer
	z := zip.NewWriter(&puffer)
	legen := func(name string, b []byte) error {
		w, err := z.Create("genut-v" + version + "/" + name)
		if err == nil {
			_, err = w.Write(b)
		}
		return err
	}
	wurzel := filepath.Join("testdaten", "mini")
	err := filepath.WalkDir(wurzel, func(p string, e fs.DirEntry, err error) error {
		if err != nil || e.IsDir() {
			return err
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(wurzel, p)
		if rel == "pyproject.toml" {
			b = bytes.Replace(b, []byte("0.0.0"), []byte(version), 1)
		}
		return legen(filepath.ToSlash(rel), b)
	})
	for name, text := range dazu {
		err = errors.Join(err, legen(name, []byte(text)))
	}
	if err = errors.Join(err, z.Close()); err != nil {
		t.Fatal(err)
	}
	return puffer.Bytes()
}

// miniRelease antwortet wie GitHub (dasselbe Mini-Release wie testdaten/server.py).
func miniRelease(t *testing.T, version string, anhang string) string {
	t.Helper()
	inhalt := miniZip(t, version, nil)
	name := "genut-v" + version + ".zip"
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		basis := "http://" + r.Host + "/d/"
		switch {
		case strings.HasPrefix(r.URL.Path, "/repos/"):
			fmt.Fprintf(w, `{"tag_name":"genut-v%s","assets":[{"name":"%s","browser_download_url":"%s"},{"name":"SHA256SUMS","browser_download_url":"%s"}]}`,
				version, name, basis+name, basis+"SHA256SUMS")
		case strings.HasSuffix(r.URL.Path, "/SHA256SUMS"):
			fmt.Fprintf(w, "%x  %s\n", sha256.Sum256(inhalt), name)
		case strings.HasSuffix(r.URL.Path, "/"+name):
			w.Write(append(append([]byte{}, inhalt...), anhang...))
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(s.Close)
	return s.URL
}

func start(t *testing.T, args ...string) (int, string) {
	t.Helper()
	t.Setenv("GENUT_INSTALLER_TEST", "1")
	var aus bytes.Buffer
	code := laufen(append([]string{"--ohne-fenster"}, args...), &aus, &aus)
	return code, aus.String()
}

func lesen(t *testing.T, teile ...string) string {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(teile...))
	if err != nil {
		t.Error(err)
	}
	return strings.ReplaceAll(string(b), "\r", "")
}

func TestVonAnfangBisEnde(t *testing.T) {
	ziel := filepath.Join(t.TempDir(), "Lea Müller", "genUt")

	// Neuinstallation: Fragen beantwortet ohne Fenster der Standard
	code, aus := start(t, "--ziel", ziel, "--quelle", miniRelease(t, "0.5.0", ""))
	if code != 0 || !strings.Contains(aus, "FERTIG "+ziel) {
		t.Fatal(code, aus)
	}
	if a := lesen(t, ziel, "antworten.txt"); a != "py_holen=j\nbrowser=\nstarten=n\n" {
		t.Errorf("Antworten: %q", a)
	}

	// Update: Persönliches bleibt
	for name, text := range map[string]string{"projekte/mathe/dokument.json": "{}", "config.toml": "meins", ".env": "KEY=1", "versionen/AKTIV": "genut", "ui/alt.js": "weg damit"} {
		p := filepath.Join(ziel, filepath.FromSlash(name))
		_ = os.MkdirAll(filepath.Dir(p), 0o755)
		_ = os.WriteFile(p, []byte(text), 0o644)
	}
	code, aus = start(t, "--ziel", ziel, "--quelle", miniRelease(t, "0.6.0", ""))
	if code != 0 || !strings.Contains(aus, `aktualisieren: `+ziel+` (alt "0.5.0", neu "0.6.0")`) {
		t.Fatal(code, aus)
	}
	if lesen(t, ziel, "projekte", "mathe", "dokument.json") != "{}" || lesen(t, ziel, "config.toml") != "meins" ||
		lesen(t, ziel, "versionen", "AKTIV") != "genut" || lesen(t, ziel, ".env") != "KEY=1" {
		t.Error("Persönliches verändert")
	}
	if _, err := os.Stat(filepath.Join(ziel, "ui", "alt.js")); err == nil {
		t.Error("gestrichene Datei ist noch da")
	}

	// Setup scheitert beim nächsten Update: alte Version steht wieder da
	fehler := filepath.Join(t.TempDir(), "fehler")
	_ = os.WriteFile(fehler, nil, 0o600)
	t.Setenv("GENUT_MINI_FEHLER", fehler)
	code, aus = start(t, "--ziel", ziel, "--quelle", miniRelease(t, "0.7.0", ""))
	if code != 1 || !strings.Contains(aus, "FEHLER E_SETUP Das Einrichten ist fehlgeschlagen: pip install ist fehlgeschlagen.") {
		t.Error(code, aus)
	}
	if !strings.Contains(lesen(t, ziel, "pyproject.toml"), "0.6.0") {
		t.Error("Rückweg fehlt")
	}

	// Neuinstallation mit Setup-Fehler: Programm bleibt, zweiter Versuch macht weiter
	neu := filepath.Join(t.TempDir(), "genUt")
	if code, _ := start(t, "--ziel", neu, "--quelle", miniRelease(t, "0.7.0", "")); code != 1 {
		t.Error("Fehler erwartet:", code)
	}
	_ = os.Remove(fehler)
	if code, aus := start(t, "--ziel", neu, "--quelle", miniRelease(t, "0.7.0", "")); code != 0 || !strings.Contains(aus, "fortsetzen: ") {
		t.Error(code, aus)
	}
	for _, z := range []string{ziel, neu} {
		if _, err := os.Stat(filepath.Join(filepath.Dir(z), ".genut-installer-temp")); err == nil {
			t.Error("Arbeitsordner liegt noch da")
		}
	}
}

func TestAblehnungen(t *testing.T) {
	voll := t.TempDir()
	_ = os.WriteFile(filepath.Join(voll, "urlaub.jpg"), []byte("x"), 0o644)
	ziel := filepath.Join(t.TempDir(), "genUt")
	for _, f := range []struct {
		args []string
		code int
		text string
	}{
		{[]string{"--ziel", voll, "--quelle", miniRelease(t, "0.5.0", "")}, 3, "E_ZIEL"},
		{[]string{"--ziel", ziel, "--quelle", miniRelease(t, "0.5.0", "manipuliert")}, 1, "E_SUMME"},
		{[]string{"--ziel", ziel, "--quelle", "http://127.0.0.1:1"}, 1, "E_NETZ"},
		{[]string{"--gibtsnicht"}, 2, "gibtsnicht"},
		{[]string{"--quelle", "ftp://x"}, 2, "--quelle"},
		{[]string{"--hilfe"}, 0, "--ohne-fenster"},
		{[]string{"--version"}, 0, "genUt-Installer "},
	} {
		if code, aus := start(t, f.args...); code != f.code || !strings.Contains(aus, f.text) {
			t.Errorf("%v: %d %s", f.args, code, aus)
		}
	}
	if _, err := os.Stat(ziel); err == nil {
		t.Error("Ziel wurde trotz Fehler angelegt")
	}
	if d, _ := os.ReadDir(filepath.Dir(ziel)); len(d) != 0 {
		t.Error("Reste:", d)
	}
	t.Setenv("GENUT_INSTALLER_TEST", "")
	var aus bytes.Buffer
	if code := laufen([]string{"--quelle", "http://127.0.0.1:1"}, &aus, &aus); code != 2 {
		t.Error("--quelle ohne Testmodus:", code)
	}
}

func TestAltesSetupOhneProtokoll(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Skript für Bash")
	}
	skript := filepath.Join("testdaten", "mini", "setup.sh")
	original := lesen(t, skript)
	t.Cleanup(func() { _ = os.WriteFile(skript, []byte(original), 0o755) })
	_ = os.WriteFile(skript, []byte("echo 'Unbekannte Option: --gui' >&2; exit 1\n"), 0o755)
	if code, aus := start(t, "--ziel", filepath.Join(t.TempDir(), "genUt"), "--quelle", miniRelease(t, "0.3.0", "")); code != 1 || !strings.Contains(aus, "E_ALT") {
		t.Error(code, aus)
	}
}

// Der Komplett-Installer setzt sein eigenes genUt ein, ohne Netz, und bringt die Umgebung am geschützten Ordner vorbei.
func TestKomplett(t *testing.T) {
	ziel := filepath.Join(t.TempDir(), "Lea Müller", "genUt")
	komplett := func(version string) (ablauf.Zustand, string) {
		t.Helper()
		b := miniZip(t, version, map[string]string{".werkzeuge/mitgebracht/umgebung/marke.txt": version})
		p, err := mitgebracht.Oeffnen(bytes.NewReader(b), int64(len(b)))
		if err != nil || p.Version != version {
			t.Fatal(p, err)
		}
		nirgends, _ := release.Test("http://127.0.0.1:1")
		a, err := ablauf.Neu(ablauf.Einstellungen{Ziel: ziel, Quelle: nirgends, Paket: p, Automatik: true})
		if err != nil {
			t.Fatal(err)
		}
		_ = a.Pruefen("")
		a.Warten()
		_ = a.Starten("", "")
		a.Warten()
		return a.Zustand(), a.Verlauf.Text()
	}
	if z, log := komplett("0.5.0"); z.Phase != ablauf.Fertig || !z.Komplett || strings.Contains(log, "Herunterladen") || lesen(t, ziel, ".venv", "marke.txt") != "0.5.0" {
		t.Fatalf("%+v %s", z, log)
	} else if n := len(z.Ergebnis); n == 0 || !strings.HasPrefix(z.Ergebnis[n-1].Text, "Welche KI") {
		t.Errorf("nach der ersten Installation fehlt der Hinweis auf die KI: %+v", z.Ergebnis)
	}
	legen(t, ziel, map[string]string{"projekte/mathe/dokument.json": "{}", ".env": "KEY=1", ".werkzeuge/node/bin/node": "node"})

	// Fehler beim Update, nachdem die neue Umgebung schon steht: die alte kommt zurück
	fehler := filepath.Join(t.TempDir(), "fehler")
	_ = os.WriteFile(fehler, nil, 0o600)
	t.Setenv("GENUT_MINI_FEHLER", fehler)
	if z, log := komplett("0.6.0"); z.Phase != ablauf.Fehler || lesen(t, ziel, ".venv", "marke.txt") != "0.5.0" || !strings.Contains(lesen(t, ziel, "pyproject.toml"), "0.5.0") {
		t.Fatalf("%+v %s", z, log)
	}
	if gibt(ziel, ".werkzeuge", "mitgebracht") || gibt(ziel, ".werkzeuge", "venv-vorher") {
		t.Error("Reste der neuen Umgebung")
	}
	_ = os.Remove(fehler)
	if z, log := komplett("0.6.0"); z.Phase != ablauf.Fertig || lesen(t, ziel, ".venv", "marke.txt") != "0.6.0" {
		t.Fatalf("%+v %s", z, log)
	}
	if lesen(t, ziel, "projekte", "mathe", "dokument.json") != "{}" || lesen(t, ziel, ".env") != "KEY=1" || !gibt(ziel, ".werkzeuge", "node", "bin", "node") {
		t.Error("Persönliches verändert")
	}
	if z, _ := komplett("0.5.0"); z.Fehler == nil || z.Fehler.Code != "E_NEUER" {
		t.Errorf("älteres Paket: %+v", z)
	}
}

// Die Tests prüfen deutsche Texte, die Rechner bei GitHub sind englisch.
func TestMain(m *testing.M) {
	os.Setenv("GENUT_SPRACHE", "de")
	os.Exit(m.Run())
}
