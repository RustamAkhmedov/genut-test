// Package herunterladen lädt das Programm-Zip und gibt es erst nach bestandener SHA-256-Prüfung frei (Feature 015 T010).
package herunterladen

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"time"

	"genut/installer/internal/fehler"
	"genut/installer/internal/release"
)

var (
	maxBytes  = int64(300 << 20)
	stillzeit = 60 * time.Second // so lange darf nichts ankommen
)

// Laden schreibt nach datei+".teil" und prüft; erst dann bekommt die Datei ihren Namen. melden bekommt Bytes und Gesamt
// (0 = unbekannt).
func Laden(ctx context.Context, q release.Quelle, r release.Release, datei string, melden func(bytes, gesamt int64)) error {
	innen, ab := context.WithCancel(ctx)
	defer ab()
	a, err := q.Holen(innen, r.ZipURL)
	if err != nil {
		return err
	}
	defer a.Body.Close()
	waechter := time.AfterFunc(stillzeit, ab)
	defer waechter.Stop()
	teil := datei + ".teil"
	defer os.Remove(teil)
	aus, err := os.OpenFile(teil, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	defer aus.Close()
	pruefsumme, puffer, bytes := sha256.New(), make([]byte, 128<<10), int64(0)
	for {
		n, lesen := a.Body.Read(puffer)
		if n > 0 {
			waechter.Reset(stillzeit)
			if bytes += int64(n); bytes > maxBytes {
				return fehler.Neu("E_SUMME", errors.New("Datei zu groß"))
			}
			pruefsumme.Write(puffer[:n])
			if _, err := aus.Write(puffer[:n]); err != nil {
				return fehler.Neu("E_PLATZ", err)
			}
			if melden != nil {
				melden(bytes, max(a.ContentLength, 0))
			}
		}
		if lesen == io.EOF {
			break
		}
		if lesen != nil {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			return fehler.Neu("E_NETZ", fmt.Errorf("nach %d Bytes: %w", bytes, lesen))
		}
	}
	if err := aus.Close(); err != nil {
		return fehler.Neu("E_PLATZ", err)
	}
	if ist := hex.EncodeToString(pruefsumme.Sum(nil)); ist != r.SHA256 {
		return fehler.Neu("E_SUMME", fmt.Errorf("%s: %s statt %s", r.ZipName, ist, r.SHA256))
	}
	return os.Rename(teil, datei)
}
