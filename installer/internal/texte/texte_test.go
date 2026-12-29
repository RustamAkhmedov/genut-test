package texte

import (
	"strings"
	"testing"
)

func TestSprache(t *testing.T) {
	alt := englisch
	defer func() { sprache, englisch = "de", alt }()
	englisch = map[string]string{"%d Dateien": "%d files"}
	if T("%d Dateien", 3) != "3 Dateien" || !strings.Contains(string(Modul()), "TEXTE = {}") {
		t.Error("Deutsch")
	}
	sprache = "en"
	if T("%d Dateien", 3) != "3 files" || T("Fehlt noch") != "Fehlt noch" || !strings.Contains(string(Modul()), `"%d Dateien":"%d files"`) {
		t.Error("Englisch")
	}
}
