// Package server bietet die Oberfläche des Installers auf 127.0.0.1 an (Feature 015 T013, FR-010, contracts/installer.md):
// zufälliger Port, Token, geprüfter Host und Ursprung.
package server

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"

	"genut/installer/internal/ablauf"
	"genut/installer/internal/setup"
	"genut/installer/internal/texte"
)

// Server hält die Verbindung zwischen Fenster und Ablauf.
type Server struct {
	Adresse string        // mit Token, für den ersten Aufruf
	Offen   chan struct{} // das Fenster hat die Seite zum ersten Mal geholt, die Sprache steht fest
	Ende    chan struct{} // genUt ist geöffnet, der Installer darf gehen

	a          *ablauf.Ablauf
	host       string
	token      string
	cookie     string
	http       *http.Server
	mu         sync.Mutex
	zuletzt    time.Time
	verbunden  int
	jeGesehen  bool
	endeEinmal sync.Once
	aufEinmal  sync.Once
}

// Starten lauscht auf einem zufälligen Port von 127.0.0.1.
func Starten(a *ablauf.Ablauf, ui fs.FS) (*Server, error) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, err
	}
	roh := make([]byte, 24)
	if _, err := rand.Read(roh); err != nil {
		return nil, err
	}
	s := &Server{a: a, host: l.Addr().String(), token: hex.EncodeToString(roh), Offen: make(chan struct{}), Ende: make(chan struct{}), zuletzt: time.Now()}
	s.cookie = "genut_installer_" + strings.TrimPrefix(s.host, "127.0.0.1:") // Cookies gelten sonst für alle Ports
	s.Adresse = "http://" + s.host + "/?t=" + s.token
	s.http = &http.Server{Handler: s.schutz(s.routen(ui)), ReadHeaderTimeout: 10 * time.Second}
	go func() { _ = s.http.Serve(l) }()
	return s, nil
}

// Schliessen beendet den Server samt offenen Ereignisströmen.
func (s *Server) Schliessen() { _ = s.http.Close() }

// Leben: Hat sich das Fenster je gemeldet, ist es gerade verbunden, und wie lange ist das letzte Zeichen her?
func (s *Server) Leben() (jeGesehen, verbunden bool, seit time.Duration) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.verbunden > 0 {
		return true, true, 0
	}
	return s.jeGesehen, false, time.Since(s.zuletzt)
}

func (s *Server) zeichen(verbindung int) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.zuletzt, s.jeGesehen = time.Now(), true
	s.verbunden += verbindung
}

func (s *Server) gleich(wert string) bool {
	return subtle.ConstantTimeCompare([]byte(wert), []byte(s.token)) == 1
}

func (s *Server) schutz(weiter http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h := w.Header()
		h.Set("Cache-Control", "no-store")
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("X-Frame-Options", "DENY")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; "+
			"base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
		if r.Host != s.host {
			http.Error(w, "Host nicht erlaubt", http.StatusForbidden)
			return
		}
		if r.Method == http.MethodGet && r.URL.Path == "/" && r.URL.Query().Has("t") {
			if !s.gleich(r.URL.Query().Get("t")) {
				http.Error(w, "Token falsch", http.StatusForbidden)
				return
			}
			s.aufEinmal.Do(func() {
				texte.AusBrowser(r.Header.Get("Accept-Language"))
				close(s.Offen)
			})
			http.SetCookie(w, &http.Cookie{Name: s.cookie, Value: s.token, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
			http.Redirect(w, r, "/", http.StatusSeeOther) // der Token bleibt nicht in der Adresszeile
			return
		}
		c, err := r.Cookie(s.cookie)
		if err != nil || !s.gleich(c.Value) {
			http.Error(w, texte.T("Kein Zugriff. Starte den Installer neu."), http.StatusForbidden)
			return
		}
		if r.Method != http.MethodGet && (r.Method != http.MethodPost || r.Header.Get("Origin") != "http://"+s.host) {
			http.Error(w, "Ursprung nicht erlaubt", http.StatusForbidden)
			return
		}
		weiter.ServeHTTP(w, r)
	})
}

func (s *Server) routen(ui fs.FS) http.Handler {
	m := http.NewServeMux()
	m.Handle("GET /", http.FileServerFS(ui))
	m.HandleFunc("GET /texte.js", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/javascript; charset=utf-8")
		_, _ = w.Write(texte.Modul())
	})
	m.HandleFunc("GET /api/zustand", func(w http.ResponseWriter, r *http.Request) { antwort(w, s.a.Zustand()) })
	m.HandleFunc("GET /api/ereignisse", s.ereignisse)
	m.HandleFunc("GET /api/protokoll", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		fmt.Fprint(w, s.a.Verlauf.Text())
	})
	post := func(pfad string, tun func(d daten) error) {
		m.HandleFunc("POST "+pfad, func(w http.ResponseWriter, r *http.Request) {
			s.zeichen(0)
			var d daten
			if !strings.HasPrefix(r.Header.Get("Content-Type"), "application/json") ||
				json.NewDecoder(http.MaxBytesReader(w, r.Body, 16<<10)).Decode(&d) != nil {
				http.Error(w, "Anfrage ungültig", http.StatusBadRequest)
				return
			}
			if err := tun(d); err != nil {
				code := http.StatusConflict
				if errors.Is(err, setup.ErrWert) {
					code = http.StatusUnprocessableEntity
				}
				http.Error(w, err.Error(), code)
				return
			}
			antwort(w, map[string]bool{"ok": true})
		})
	}
	post("/api/ziel", func(d daten) error { return s.a.Pruefen(d.Ziel) })
	post("/api/start", func(d daten) error { return s.a.Starten(d.Ziel, d.Modus) })
	post("/api/antwort", func(d daten) error { return s.a.Antworten(d.ID, d.Wert) })
	post("/api/abbrechen", func(daten) error { s.a.Abbrechen(); return nil })
	post("/api/zip", func(daten) error { return s.a.ZipOeffnen() })
	post("/api/ordner", func(daten) error { return s.a.OrdnerOeffnen() })
	post("/api/terminal", func(daten) error { return s.a.TerminalOeffnen() })
	post("/api/puls", func(daten) error { return nil })
	post("/api/oeffnen", func(daten) error {
		if err := s.a.GenutOeffnen(); err != nil {
			return err
		}
		s.endeEinmal.Do(func() { time.AfterFunc(700*time.Millisecond, func() { close(s.Ende) }) })
		return nil
	})
	post("/api/schliessen", func(daten) error {
		switch s.a.Zustand().Phase {
		case ablauf.Laden, ablauf.PruefenPhase, ablauf.Entpacken, ablauf.Einrichten:
			return ablauf.ErrPhase
		}
		s.endeEinmal.Do(func() { time.AfterFunc(300*time.Millisecond, func() { close(s.Ende) }) })
		return nil
	})
	return m
}

type daten struct {
	Ziel  string `json:"ziel"`
	Modus string `json:"modus"`
	ID    string `json:"id"`
	Wert  string `json:"wert"`
}

func antwort(w http.ResponseWriter, d any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(d)
}

func (s *Server) ereignisse(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	strom := http.NewResponseController(w)
	c, weg := s.a.Zuhoeren()
	defer weg()
	s.zeichen(1)
	defer s.zeichen(-1)
	wach := time.NewTicker(10 * time.Second)
	defer wach.Stop()
	for {
		var err error
		select {
		case <-r.Context().Done():
			return
		case <-wach.C:
			_, err = fmt.Fprint(w, ": wach\n\n")
		case e, ok := <-c:
			if !ok {
				return
			}
			b, _ := json.Marshal(e.Daten)
			_, err = fmt.Fprintf(w, "event: %s\ndata: %s\n\n", e.Art, b)
		}
		if err != nil || strom.Flush() != nil {
			return
		}
	}
}
