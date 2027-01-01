package installation

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"unicode/utf16"

	"genut/installer/internal/release"
	"genut/installer/internal/system"
)

// Finden schlägt den Ordner vor: die schon installierte genUt-Version, sonst den Standardordner. Ohne das entstünde
// eine zweite Installation, wenn genUt woanders liegt (Bot-Test Runde 2). Liegen mehrere da, zählt das laufende, sonst das
// neueste, das fertig eingerichtet ist, sonst der Eintrag im System: Der zeigt nach „Nein“ im Setup weiter auf ein altes genUt.
func Finden(standard string) string {
	heim, err := os.UserHomeDir()
	if err != nil {
		return standard
	}
	orte := []string{ausEintrag(runtime.GOOS, heim, os.Getenv("APPDATA")), standard, filepath.Join(heim, "genUt")}
	if runtime.GOOS == "darwin" { // die App lässt sich verschieben
		orte = append(orte, "/Applications/genUt.app")
	}
	orte = append(orte, system.GenutOrdner()...)
	var beste *Stand
	for _, o := range orte {
		if o == "" || !filepath.IsAbs(o) {
			continue
		}
		s, err := Pruefen(o)
		if err != nil || !(s.Installation || s.Zieht) {
			continue
		}
		if Laeuft(s.Ordner) || (s.Umzug != "" && Laeuft(s.Umzug)) {
			return Anzeige(s.Ordner)
		}
		if beste == nil || besser(s, *beste) {
			beste = &s
		}
	}
	if beste != nil {
		return Anzeige(beste.Ordner)
	}
	return standard
}

// besser: a statt b vorschlagen? Bei Gleichstand bleibt b, es kam zuerst.
func besser(a, b Stand) bool {
	if a.Unfertig != b.Unfertig {
		return b.Unfertig
	}
	n, ok := release.Vergleich(a.Version, b.Version)
	return ok && n > 0
}

var (
	pfadZeile = regexp.MustCompile(`(?m)^Path=(.+?)\r?$`)
	cdZeile   = regexp.MustCompile(`(?m)^cd "(.+)" \|\| exit 1$`)
	maskiert  = regexp.MustCompile(`\\(.)`)
)

// ausEintrag liest den genUt-Ordner aus dem Eintrag, den das Setup angelegt hat (setup.sh, setup.ps1).
func ausEintrag(system, heim, appdata string) string {
	switch system {
	case "windows":
		if appdata == "" {
			return ""
		}
		b, _ := os.ReadFile(filepath.Join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "genUt.lnk"))
		return lnkOrdner(b)
	case "darwin":
		b, _ := os.ReadFile(filepath.Join(heim, "Applications", "genUt.app", "Contents", "MacOS", "genut"))
		if m := cdZeile.FindSubmatch(b); m != nil {
			return maskiert.ReplaceAllString(string(m[1]), "$1")
		}
	default:
		b, _ := os.ReadFile(filepath.Join(heim, ".local", "share", "applications", "genut-genut.desktop"))
		if m := pfadZeile.FindSubmatch(b); m != nil {
			return strings.NewReplacer(`\\`, `\`, `\s`, " ").Replace(string(m[1]))
		}
	}
	return ""
}

// lnkOrdner liest „Ausführen in“ aus einer Windows-Verknüpfung ([MS-SHLLINK] 2.1–2.4), "" bei allem Unerwarteten.
func lnkOrdner(b []byte) string {
	if len(b) < 76 || binary.LittleEndian.Uint32(b) != 76 {
		return ""
	}
	merkmale := binary.LittleEndian.Uint32(b[20:])
	if merkmale&0x80 == 0 { // nicht Unicode
		return ""
	}
	b = b[76:]
	if merkmale&1 != 0 { // LinkTargetIDList: Länge ohne die zwei Bytes selbst
		if len(b) < 2 || len(b) < 2+int(binary.LittleEndian.Uint16(b)) {
			return ""
		}
		b = b[2+int(binary.LittleEndian.Uint16(b)):]
	}
	if merkmale&2 != 0 { // LinkInfo: Länge einschließlich der vier Bytes
		if len(b) < 4 {
			return ""
		}
		n := uint64(binary.LittleEndian.Uint32(b))
		if n < 4 || n > uint64(len(b)) {
			return ""
		}
		b = b[n:]
	}
	for _, bit := range []uint32{4, 8, 16} { // Name, relativer Pfad, Arbeitsordner
		if merkmale&bit == 0 {
			continue
		}
		if len(b) < 2 {
			return ""
		}
		n := 2 * int(binary.LittleEndian.Uint16(b))
		if len(b) < 2+n {
			return ""
		}
		if bit == 16 {
			zeichen := make([]uint16, n/2)
			for i := range zeichen {
				zeichen[i] = binary.LittleEndian.Uint16(b[2+2*i:])
			}
			return string(utf16.Decode(zeichen))
		}
		b = b[2+n:]
	}
	return ""
}
