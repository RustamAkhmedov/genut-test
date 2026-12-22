package server

import (
	"bufio"
	"io"
	"net/http"
	"net/http/cookiejar"
	"path/filepath"
	"strings"
	"testing"
	"testing/fstest"
	"time"

	"genut/installer/internal/ablauf"
	"genut/installer/internal/release"
)

func bauen(t *testing.T) (*Server, *ablauf.Ablauf, *http.Client) {
	t.Helper()
	q, _ := release.Test("http://127.0.0.1:1")
	a, err := ablauf.Neu(ablauf.Einstellungen{Ziel: filepath.Join(t.TempDir(), "genUt"), Quelle: q})
	if err != nil {
		t.Fatal(err)
	}
	s, err := Starten(a, fstest.MapFS{"index.html": {Data: []byte("<title>genUt</title>")}})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(s.Schliessen)
	dose, _ := cookiejar.New(nil)
	return s, a, &http.Client{Jar: dose, Timeout: 5 * time.Second}
}

func fragen(t *testing.T, k *http.Client, art, adresse, koerper string, aendern func(*http.Request)) (int, string) {
	t.Helper()
	r, _ := http.NewRequest(art, adresse, strings.NewReader(koerper))
	r.Header.Set("Content-Type", "application/json")
	if aendern != nil {
		aendern(r)
	}
	a, err := k.Do(r)
	if err != nil {
		t.Fatal(err)
	}
	defer a.Body.Close()
	b, _ := io.ReadAll(a.Body)
	return a.StatusCode, string(b)
}

func TestSchutz(t *testing.T) {
	s, _, k := bauen(t)
	basis := "http://" + s.host
	if !strings.HasPrefix(s.host, "127.0.0.1:") {
		t.Fatal(s.host)
	}
	for _, pfad := range []string{"/", "/?t=falsch", "/api/zustand", "/api/ereignisse", "/api/protokoll"} {
		if code, _ := fragen(t, http.DefaultClient, "GET", basis+pfad, "", nil); code != 403 {
			t.Error(pfad, code)
		}
	}
	if code, text := fragen(t, k, "GET", s.Adresse, "", nil); code != 200 || !strings.Contains(text, "genUt") {
		t.Fatal(code, text)
	}
	if code, _ := fragen(t, k, "GET", basis+"/api/zustand", "", nil); code != 200 {
		t.Error("mit Cookie:", code)
	}
	if code, _ := fragen(t, k, "GET", basis+"/api/zustand", "", func(r *http.Request) { r.Host = "boese.at" }); code != 403 {
		t.Error("fremder Host (DNS-Rebinding):", code)
	}
	for ursprung, soll := range map[string]int{"": 403, "http://boese.at": 403, "null": 403, basis: 200} {
		if code, _ := fragen(t, k, "POST", basis+"/api/puls", "{}", func(r *http.Request) { r.Header.Set("Origin", ursprung) }); code != soll {
			t.Errorf("Ursprung %q: %d", ursprung, code)
		}
	}
	eigener := func(r *http.Request) { r.Header.Set("Origin", basis) }
	for _, f := range []struct {
		pfad, koerper string
		code          int
	}{{"/api/oeffnen", "{}", 409}, {"/api/antwort", `{"id":"x","wert":"j"}`, 409}, {"/api/link", `{"adresse":"https://boese.at"}`, 409},
		{"/api/terminal", "{}", 409}, {"/api/ordner", "{}", 409}, {"/api/start", `{"modus":"loeschen"}`, 409}, {"/api/puls", "kein json", 400}, {"/api/nichts", "{}", 405}} {
		if code, _ := fragen(t, k, "POST", basis+f.pfad, f.koerper, eigener); code != f.code {
			t.Error(f.pfad, code)
		}
	}
	if code, _ := fragen(t, k, "DELETE", basis+"/api/puls", "", eigener); code != 403 {
		t.Error("DELETE:", code)
	}
}

func TestEreignisse(t *testing.T) {
	s, a, k := bauen(t)
	fragen(t, k, "GET", s.Adresse, "", nil)
	if gesehen, _, _ := s.Leben(); gesehen {
		t.Error("noch hat sich kein Fenster gemeldet")
	}
	antwort, err := k.Get("http://" + s.host + "/api/ereignisse")
	if err != nil {
		t.Fatal(err)
	}
	defer antwort.Body.Close()
	_ = a.Pruefen("")
	var arten []string
	for z := bufio.NewScanner(antwort.Body); z.Scan(); {
		if art, ok := strings.CutPrefix(z.Text(), "event: "); ok {
			if arten = append(arten, art); art == "fehler" {
				break
			}
		}
	}
	if len(arten) < 3 || arten[0] != "zustand" {
		t.Error(arten)
	}
	if _, verbunden, _ := s.Leben(); !verbunden {
		t.Error("Verbindung nicht erkannt")
	}
	if z := a.Zustand(); z.Fehler == nil || z.Fehler.Code != "E_NETZ" || !z.Fehler.Wiederholbar {
		t.Errorf("%+v", z)
	}
}
