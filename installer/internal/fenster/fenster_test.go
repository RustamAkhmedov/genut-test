package fenster

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func TestOrte(t *testing.T) {
	env := func(n string) string {
		return map[string]string{"HOME": "/h", "PATH": "/usr/bin", "ProgramFiles": "P", "LOCALAPPDATA": "L"}[n]
	}
	for sys, soll := range map[string]string{"linux": "/usr/bin/google-chrome-stable", "darwin": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
		"windows": "P/Google/Chrome/Application/chrome.exe"} {
		if o := orte(programme[0], sys, env); len(o) < 2 || filepath.ToSlash(o[0]) != soll {
			t.Error(sys, o)
		}
	}
}

func TestAttrappenBrowser(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Attrappe ist ein Shell-Skript")
	}
	ordner := t.TempDir()
	browser, log := filepath.Join(ordner, "chrome"), filepath.Join(ordner, "log")
	_ = os.WriteFile(browser, []byte("#!/bin/sh\necho \"$@\" > "+log+"\nexec sleep 60\n"), 0o755)
	t.Setenv("GENUT_INSTALLER_TEST", "1")
	t.Setenv("GENUT_INSTALLER_BROWSER", browser)
	f, err := Oeffnen("http://127.0.0.1:5/?t=x")
	if err != nil || !f.App {
		t.Fatal(err)
	}
	for i := 0; i < 100; i++ {
		if b, _ := os.ReadFile(log); len(b) > 0 {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if b, _ := os.ReadFile(log); !strings.Contains(string(b), "--app=http://127.0.0.1:5/?t=x --user-data-dir="+f.profil) {
		t.Error(string(b))
	}
	f.Schliessen()
	if _, err := os.Stat(f.profil); err == nil {
		t.Error("Profil liegt noch da")
	}
	select {
	case <-f.Zu:
	default:
		t.Error("Browser läuft noch")
	}
	// ohne Chrome/Edge: Standardbrowser
	t.Setenv("GENUT_INSTALLER_BROWSER", "keiner")
	t.Setenv("GENUT_INSTALLER_OEFFNER", "true")
	if f, err := Oeffnen("http://127.0.0.1:5/"); err != nil || f.App {
		t.Error(err)
	}
}

func TestSperre(t *testing.T) {
	t.Setenv("GENUT_INSTALLER_TEST", "1")
	t.Setenv("GENUT_INSTALLER_SPERRE", t.TempDir())
	if Laufender() != "" {
		t.Error("ohne Datei")
	}
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Set-Cookie", "genut_installer_1=x")
		w.Header().Set("Location", "/")
		w.WriteHeader(http.StatusSeeOther)
	}))
	sperre, err := Sperren(s.URL + "/?t=x")
	if err != nil || Laufender() != s.URL+"/?t=x" {
		t.Error("läuft nicht erkannt", err)
	}
	if info, _ := os.Stat(sperre.datei); runtime.GOOS != "windows" && info.Mode().Perm() != 0o600 {
		t.Error("Token für andere lesbar")
	}
	s.Close()
	if Laufender() != "" {
		t.Error("abgestürzter Installer gilt als laufend")
	}
	sperre.Freigeben()
	(*Sperre)(nil).Freigeben()
}
