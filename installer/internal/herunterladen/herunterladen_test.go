package herunterladen

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"genut/installer/internal/fehler"
	"genut/installer/internal/release"
)

func TestLaden(t *testing.T) {
	inhalt := []byte("ein kleines zip")
	fremd := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write(inhalt) }))
	defer fremd.Close()
	mux := http.NewServeMux()
	mux.HandleFunc("/gut", func(w http.ResponseWriter, r *http.Request) { w.Write(inhalt) })
	mux.HandleFunc("/manipuliert", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("ein böses zip")) })
	mux.HandleFunc("/abgeschnitten", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Length", "15")
		w.Write(inhalt[:5])
	})
	mux.HandleFunc("/gekuerzt", func(w http.ResponseWriter, r *http.Request) { w.Write(inhalt[:5]) })
	mux.HandleFunc("/weiter", func(w http.ResponseWriter, r *http.Request) { http.Redirect(w, r, "/gut", http.StatusFound) })
	mux.HandleFunc("/fremd", func(w http.ResponseWriter, r *http.Request) { http.Redirect(w, r, fremd.URL, http.StatusFound) })
	mux.HandleFunc("/haengt", func(w http.ResponseWriter, r *http.Request) {
		w.Write(inhalt[:5])
		w.(http.Flusher).Flush()
		<-r.Context().Done()
	})
	s := httptest.NewServer(mux)
	defer s.Close()
	q, _ := release.Test(s.URL)
	summe := sha256.Sum256(inhalt)
	alt := stillzeit
	stillzeit = 300 * time.Millisecond
	defer func() { stillzeit = alt }()
	for pfad, code := range map[string]string{"/gut": "", "/weiter": "", "/manipuliert": "E_SUMME", "/gekuerzt": "E_SUMME", "/abgeschnitten": "E_NETZ",
		"/fremd": "E_NETZ", "/haengt": "E_NETZ", "/gibtsnicht": "E_RELEASE"} {
		datei, letzte := filepath.Join(t.TempDir(), "genut.zip"), int64(0)
		err := Laden(context.Background(), q, release.Release{ZipURL: s.URL + pfad, SHA256: hex.EncodeToString(summe[:])}, datei,
			func(b, _ int64) { letzte = b })
		if fehler.Code(err) != code || (code == "" && (err != nil || letzte != int64(len(inhalt)))) {
			t.Errorf("%s: %v (%d Bytes)", pfad, err, letzte)
		}
		if reste, _ := os.ReadDir(filepath.Dir(datei)); (code == "") != (len(reste) == 1) {
			t.Errorf("%s: Dateien %v", pfad, reste)
		}
	}
	ctx, ab := context.WithCancel(context.Background())
	time.AfterFunc(50*time.Millisecond, ab)
	stillzeit = alt
	if err := Laden(ctx, q, release.Release{ZipURL: s.URL + "/haengt"}, filepath.Join(t.TempDir(), "z"), nil); err != context.Canceled {
		t.Error("Abbruch:", err)
	}
}
