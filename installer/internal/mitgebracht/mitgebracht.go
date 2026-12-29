// Package mitgebracht hält das genUt, das der Komplett-Installer enthält: Programm, Python, Node.js und Pakete in einem Zip
// (Feature 020, gebaut von installer/laufzeit.py). Der kleine Installer hat keins und lädt es von GitHub.
package mitgebracht

import (
	"archive/zip"
	"errors"
	"io"
	"regexp"
	"strings"
)

// Paket ist das eingebettete Zip.
type Paket struct {
	Zip     *zip.Reader
	Version string
}

var versionszeile = regexp.MustCompile(`(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"`)

// Oeffnen liest Inhaltsverzeichnis und Version.
func Oeffnen(daten io.ReaderAt, groesse int64) (*Paket, error) {
	z, err := zip.NewReader(daten, groesse)
	if err != nil {
		return nil, err
	}
	for _, f := range z.File {
		if _, rest, _ := strings.Cut(f.Name, "/"); rest != "pyproject.toml" {
			continue
		}
		r, err := f.Open()
		if err != nil {
			return nil, err
		}
		defer r.Close()
		b, err := io.ReadAll(io.LimitReader(r, 1<<20))
		if err != nil {
			return nil, err
		}
		if m := versionszeile.FindSubmatch(b); m != nil {
			return &Paket{z, string(m[1])}, nil
		}
	}
	return nil, errors.New("im Paket fehlt pyproject.toml mit einer Version")
}
