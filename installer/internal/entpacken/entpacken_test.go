package entpacken

import (
	"archive/zip"
	"context"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"genut/installer/internal/fehler"
)

type eintrag struct {
	name, text string
	modus      fs.FileMode
}

func bauen(t *testing.T, eintraege ...eintrag) string {
	t.Helper()
	datei := filepath.Join(t.TempDir(), "p.zip")
	f, err := os.Create(datei)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	z := zip.NewWriter(f)
	for _, e := range eintraege {
		h := &zip.FileHeader{Name: e.name, Method: zip.Deflate}
		h.SetMode(e.modus | 0o644)
		w, err := z.CreateHeader(h)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write([]byte(e.text)); err != nil {
			t.Fatal(err)
		}
	}
	if err := z.Close(); err != nil {
		t.Fatal(err)
	}
	return datei
}

func TestEntpacken(t *testing.T) {
	ziel := filepath.Join(t.TempDir(), "Lea Müller", "neu")
	letzter := 0
	err := Entpacken(context.Background(), bauen(t, eintrag{"genut-v1/", "", fs.ModeDir}, eintrag{"genut-v1/setup.sh", "#!/bin/sh", 0o755},
		eintrag{"genut-v1/ui/Übung.js", "x", 0}), ziel, func(p int) { letzter = p })
	if err != nil || letzter != 100 {
		t.Fatal(err, letzter)
	}
	if b, _ := os.ReadFile(filepath.Join(ziel, "ui", "Übung.js")); string(b) != "x" {
		t.Fatal("Inhalt fehlt")
	}
	if s, _ := os.Stat(filepath.Join(ziel, "setup.sh")); runtime.GOOS != "windows" && s.Mode().Perm()&0o100 == 0 {
		t.Fatal("Ausführrecht fehlt")
	}
}

func TestBoeseNamen(t *testing.T) {
	for _, name := range []string{"../x", "g/../../x", "/etc/x", "g/..", "C:/x", "g/c:x", `g\..\x`, `\\server\x`, "g//x", "g/./x", "g/nul", "g/CON.txt",
		"g/com1", "g/ende.", "g/ende ", "g/a\x00b", "g/a\nb", "g/a|b", "nur-datei", "anderer/x"} {
		ordner := t.TempDir()
		ziel := filepath.Join(ordner, "innen", "neu")
		err := Entpacken(context.Background(), bauen(t, eintrag{"g/gut.txt", "ok", 0}, eintrag{name, "böse", 0}), ziel, nil)
		if fehler.Code(err) != "E_ZIP" {
			t.Errorf("%q: %v", name, err)
		}
		if reste, _ := os.ReadDir(ordner); len(reste) != 0 {
			t.Errorf("%q: es wurde schon etwas geschrieben", name)
		}
	}
}

func TestSymlinkUndDoppelte(t *testing.T) {
	for _, e := range [][]eintrag{{{"g/link", "/etc", fs.ModeSymlink}}, {{"g/a", "", 0}, {"g/A", "", 0}}, {{"g/geraet", "", fs.ModeDevice}}} {
		if err := Entpacken(context.Background(), bauen(t, e...), filepath.Join(t.TempDir(), "z"), nil); fehler.Code(err) != "E_ZIP" {
			t.Errorf("%v: %v", e, err)
		}
	}
}

func TestGrenzen(t *testing.T) {
	altB, altD := MaxBytes, MaxDateien
	defer func() { MaxBytes, MaxDateien = altB, altD }()
	MaxBytes = 10
	if err := Entpacken(context.Background(), bauen(t, eintrag{"g/a", "0123456789ab", 0}), filepath.Join(t.TempDir(), "z"), nil); fehler.Code(err) != "E_ZIP" {
		t.Error("Größe:", err)
	}
	MaxBytes, MaxDateien = altB, 1
	if err := Entpacken(context.Background(), bauen(t, eintrag{"g/a", "", 0}, eintrag{"g/b", "", 0}), filepath.Join(t.TempDir(), "z"), nil); fehler.Code(err) != "E_ZIP" {
		t.Error("Anzahl:", err)
	}
	kaputt := filepath.Join(t.TempDir(), "k.zip")
	_ = os.WriteFile(kaputt, []byte("PK kein zip"), 0o644)
	if err := Entpacken(context.Background(), kaputt, filepath.Join(t.TempDir(), "z"), nil); fehler.Code(err) != "E_ZIP" {
		t.Error("kaputt:", err)
	}
}

func TestAbbruch(t *testing.T) {
	ctx, ab := context.WithCancel(context.Background())
	ab()
	if err := Entpacken(ctx, bauen(t, eintrag{"g/a", "x", 0}), filepath.Join(t.TempDir(), "z"), nil); err != context.Canceled {
		t.Fatal(err)
	}
}
