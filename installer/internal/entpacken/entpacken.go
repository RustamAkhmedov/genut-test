// Package entpacken packt das Programm-Zip aus: nur schlichte Dateien und Ordner, nichts außerhalb des Zielordners
// (Zip-Slip), mit Obergrenzen gegen Zip-Bomben (Feature 015 T011, research R3).
package entpacken

import (
	"archive/zip"
	"context"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"unicode"

	"genut/installer/internal/fehler"
)

// Grenzen: genUt hat rund 1000 Dateien und 20 MB, mit Python, Node.js und Paketen 6000 und 410 MB.
var (
	MaxDateien = 20000
	MaxBytes   = int64(500 << 20)
)

var reserviert = map[string]bool{"con": true, "prn": true, "aux": true, "nul": true, "conin$": true, "conout$": true}

func init() {
	for i := '1'; i <= '9'; i++ {
		reserviert["com"+string(i)], reserviert["lpt"+string(i)] = true, true
	}
}

// nameErlaubt prüft einen Pfad aus dem Zip auf allen Systemen gleich streng.
func nameErlaubt(name string) error {
	if name == "" || strings.HasPrefix(name, "/") || strings.ContainsAny(name, "\\:*?\"<>|") {
		return errors.New("unerlaubter Pfad")
	}
	for _, r := range name {
		if unicode.IsControl(r) || r == unicode.ReplacementChar {
			return errors.New("unerlaubtes Zeichen")
		}
	}
	for _, teil := range strings.Split(strings.TrimSuffix(name, "/"), "/") {
		if teil == "" || teil == "." || teil == ".." {
			return errors.New("Pfad führt hinaus")
		}
		if strings.HasSuffix(teil, ".") || strings.HasSuffix(teil, " ") {
			return errors.New("unter Windows ungültiger Name")
		}
		stamm, _, _ := strings.Cut(strings.ToLower(teil), ".")
		if reserviert[strings.TrimSpace(stamm)] {
			return errors.New("unter Windows reservierter Name")
		}
	}
	return nil
}

// Entpacken schreibt den Inhalt des einzigen obersten Ordners im Zip nach ziel (neu oder leer). Erst wenn alle Namen
// geprüft sind, entsteht die erste Datei. melden bekommt 0–100.
func Entpacken(ctx context.Context, datei, ziel string, melden func(prozent int)) error {
	z, err := zip.OpenReader(datei)
	if err != nil {
		return fehler.Neu("E_ZIP", err)
	}
	defer z.Close()
	return Auspacken(ctx, &z.Reader, ziel, melden)
}

// Auspacken wie Entpacken, aus einem schon geöffneten Zip (dem des Komplett-Installers).
func Auspacken(ctx context.Context, z *zip.Reader, ziel string, melden func(prozent int)) error {
	if len(z.File) == 0 || len(z.File) > MaxDateien {
		return fehler.Neu("E_ZIP", fmt.Errorf("%d Einträge", len(z.File)))
	}
	wurzel, gesamt, gesehen := "", uint64(0), map[string]bool{}
	for _, f := range z.File {
		if err := nameErlaubt(f.Name); err != nil {
			return fehler.Neu("E_ZIP", fmt.Errorf("%q: %w", f.Name, err))
		}
		if art := f.Mode().Type(); art != 0 && art != fs.ModeDir {
			return fehler.Neu("E_ZIP", fmt.Errorf("%q: weder Datei noch Ordner", f.Name))
		}
		oben, rest, _ := strings.Cut(f.Name, "/")
		if wurzel == "" {
			wurzel = oben
		}
		if oben != wurzel || (rest == "" && !strings.HasSuffix(f.Name, "/")) {
			return fehler.Neu("E_ZIP", fmt.Errorf("%q liegt nicht im Ordner %q", f.Name, wurzel))
		}
		klein := strings.ToLower(strings.TrimSuffix(f.Name, "/"))
		if gesehen[klein] {
			return fehler.Neu("E_ZIP", fmt.Errorf("%q kommt doppelt vor", f.Name))
		}
		gesehen[klein] = true
		gesamt += f.UncompressedSize64
		if f.UncompressedSize64 > uint64(MaxBytes) || gesamt > uint64(MaxBytes) {
			return fehler.Neu("E_ZIP", errors.New("entpackt zu groß"))
		}
	}
	if err := os.MkdirAll(ziel, 0o755); err != nil {
		return err
	}
	geschrieben, zuletzt := int64(0), -1
	for _, f := range z.File {
		if err := ctx.Err(); err != nil {
			return err
		}
		_, rest, _ := strings.Cut(f.Name, "/")
		if rest == "" {
			continue
		}
		pfad := filepath.Join(ziel, filepath.FromSlash(rest))
		if f.Mode().IsDir() {
			if err := os.MkdirAll(pfad, 0o755); err != nil {
				return err
			}
			continue
		}
		n, err := eine(f, pfad, MaxBytes-geschrieben)
		if err != nil {
			return err
		}
		geschrieben += n
		if p := int(geschrieben * 100 / max(int64(gesamt), 1)); melden != nil && p != zuletzt {
			zuletzt = p
			melden(min(p, 100))
		}
	}
	return nil
}

func eine(f *zip.File, pfad string, rest int64) (int64, error) {
	if err := os.MkdirAll(filepath.Dir(pfad), 0o755); err != nil {
		return 0, err
	}
	ein, err := f.Open()
	if err != nil {
		return 0, fehler.Neu("E_ZIP", err)
	}
	defer ein.Close()
	rechte := fs.FileMode(0o644)
	if f.Mode()&0o111 != 0 {
		rechte = 0o755
	}
	aus, err := os.OpenFile(pfad, os.O_CREATE|os.O_EXCL|os.O_WRONLY, rechte)
	if err != nil {
		return 0, err
	}
	n, err := io.Copy(aus, io.LimitReader(ein, rest+1))
	if zu := aus.Close(); err == nil {
		err = zu
	}
	if err != nil {
		return n, fehler.Neu("E_ZIP", err)
	}
	if n > rest {
		return n, fehler.Neu("E_ZIP", errors.New("entpackt zu groß"))
	}
	if !f.Modified.IsZero() {
		_ = os.Chtimes(pfad, f.Modified, f.Modified)
	}
	return n, nil
}
