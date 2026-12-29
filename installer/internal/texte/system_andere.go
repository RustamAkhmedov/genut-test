//go:build !windows

package texte

import (
	"os"
	"os/exec"
	"regexp"
	"runtime"
)

var ersterEintrag = regexp.MustCompile(`[A-Za-z][A-Za-z-]+`)

// system nennt die Sprache des Systems ("" = unbekannt). Eine App aus dem Finder hat kein LANG, deshalb fragt macOS `defaults`.
func system() string {
	if runtime.GOOS == "darwin" {
		if aus, err := exec.Command("/usr/bin/defaults", "read", "-g", "AppleLanguages").Output(); err == nil {
			if s := ersterEintrag.Find(aus); s != nil {
				return string(s)
			}
		}
	}
	for _, name := range []string{"LC_ALL", "LC_MESSAGES", "LANG"} {
		if s := os.Getenv(name); s != "" {
			return s
		}
	}
	return ""
}
