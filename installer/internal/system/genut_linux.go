package system

import (
	"os"
	"path/filepath"
	"strings"
)

// GenutOrdner nennt die Arbeitsordner aller eigenen Prozesse, die wie genUt aussehen (`… -m genut fenster` oder `serve`). genUt
// startet immer in seinem Ordner. Ob dort wirklich eines liegt und wem es gehört, prüft der Aufrufer.
func GenutOrdner() []string {
	var ordner []string
	aufrufe, _ := filepath.Glob("/proc/[0-9]*/cmdline")
	for _, a := range aufrufe {
		text, err := os.ReadFile(a)
		if err != nil || !(strings.Contains(string(text), "\x00-m\x00genut\x00fenster\x00") || strings.Contains(string(text), "\x00-m\x00genut\x00serve\x00")) {
			continue
		}
		if o, err := os.Readlink(filepath.Join(filepath.Dir(a), "cwd")); err == nil { // nur bei eigenen Prozessen lesbar
			ordner = append(ordner, o)
		}
	}
	return ordner
}
