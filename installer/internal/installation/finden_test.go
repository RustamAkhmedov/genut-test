package installation

import (
	"encoding/binary"
	"path/filepath"
	"runtime"
	"testing"
	"unicode/utf16"
)

// lnk baut eine Verknüpfung nach [MS-SHLLINK] mit allen Teilen vor dem Arbeitsordner.
func lnk(ordner string) []byte {
	b := make([]byte, 76)
	binary.LittleEndian.PutUint32(b, 76)
	binary.LittleEndian.PutUint32(b[20:], 1|2|4|8|16|0x80)
	b = append(b, 3, 0, 9, 9, 9)          // LinkTargetIDList
	b = append(b, 8, 0, 0, 0, 7, 7, 7, 7) // LinkInfo
	for _, s := range []string{"Lernseiten", `.\x`, ordner} {
		z := utf16.Encode([]rune(s))
		b = binary.LittleEndian.AppendUint16(b, uint16(len(z)))
		for _, c := range z {
			b = binary.LittleEndian.AppendUint16(b, c)
		}
	}
	return b
}

func TestLnkOrdner(t *testing.T) {
	soll := `D:\Lea Müller\genUt`
	ganz := lnk(soll)
	if ist := lnkOrdner(ganz); ist != soll {
		t.Errorf("%q", ist)
	}
	for n := range ganz { // abgeschnitten: nie ein Absturz, nie ein halber Pfad
		if ist := lnkOrdner(ganz[:n]); ist != "" {
			t.Fatalf("%d Bytes: %q", n, ist)
		}
	}
}

func TestAusEintrag(t *testing.T) {
	h := t.TempDir()
	schreiben(t, h, map[string]string{
		".local/share/applications/genut-genut.desktop":   "[Desktop Entry]\nName=genUt\nPath=/home/lea/Lea M\\\\x/genUt\nIcon=x\n",
		"Applications/genUt.app/Contents/MacOS/genut":     "#!/bin/bash\ncd \"/Users/lea/\\$geld \\\"x\\\"/genUt\" || exit 1\n",
		"Microsoft/Windows/Start Menu/Programs/genUt.lnk": string(lnk(`C:\genUt`)),
	})
	for system, soll := range map[string]string{"linux": `/home/lea/Lea M\x/genUt`, "darwin": `/Users/lea/$geld "x"/genUt`, "windows": `C:\genUt`} {
		if ist := ausEintrag(system, h, h); ist != soll {
			t.Errorf("%s: %q", system, ist)
		}
		if ist := ausEintrag(system, t.TempDir(), t.TempDir()); ist != "" {
			t.Errorf("%s ohne Eintrag: %q", system, ist)
		}
	}
}

func TestFindenNimmtDieInstallierteVersion(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("der Eintrag ist je System anders, siehe TestAusEintrag")
	}
	h := t.TempDir()
	t.Setenv("HOME", h)
	standard := filepath.Join(h, ".local", "share", "genUt")
	schreiben(t, standard, map[string]string{"projekte/mathe/projekt.json": "{}"}) // nur behaltene Projekte
	if ist := Finden(standard); ist != standard {
		t.Errorf("ohne Installation: %q", ist)
	}
	alt := altbau(t)
	schreiben(t, h, map[string]string{".local/share/applications/genut-genut.desktop": "[Desktop Entry]\nPath=" + alt + "\n"})
	if ist := Finden(standard); ist != alt {
		t.Errorf("Installation woanders: %q", ist)
	}
	schreiben(t, alt, map[string]string{".git/HEAD": "x"}) // Entwicklungsordner: nie vorschlagen
	if ist := Finden(standard); ist != standard {
		t.Errorf("Git-Ordner: %q", ist)
	}
}
