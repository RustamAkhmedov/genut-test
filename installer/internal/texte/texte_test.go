package texte

import (
	"strings"
	"testing"
)

func zuruecksetzen() { sprache, fest = "de", false }

func TestSprache(t *testing.T) {
	alt := englisch
	defer func() { zuruecksetzen(); englisch = alt }()
	zuruecksetzen()
	englisch = map[string]string{"%d Dateien": "%d files"}
	if T("%d Dateien", 3) != "3 Dateien" || !strings.Contains(string(Modul()), "TEXTE = {}") {
		t.Error("Deutsch")
	}
	setzen("en", true)
	if T("%d Dateien", 3) != "3 files" || T("Fehlt noch") != "Fehlt noch" || !strings.Contains(string(Modul()), `"%d Dateien":"%d files"`) {
		t.Error("Englisch")
	}
	if Fehler("%d Dateien").Error() != "%d files" {
		t.Error("Fehler übersetzt erst beim Anzeigen")
	}
}

func TestWahl(t *testing.T) {
	defer zuruecksetzen()
	for _, f := range []struct{ schalter, umgebung, browser, erwartet string }{
		{"", "", "de-AT,de;q=0.9,en;q=0.8", "de"},
		{"", "", "en-US,en;q=0.9", "en"},
		{"", "", "fr-FR,de;q=0.5", "en"},
		{"en", "de", "de", "en"},
		{"", "de", "en-US", "de"},
		{"", "xx", "en-US", "en"},
	} {
		zuruecksetzen()
		t.Setenv("GENUT_SPRACHE", f.umgebung)
		if err := Waehlen(f.schalter); err != nil {
			t.Fatal(err)
		}
		AusBrowser(f.browser)
		AusBrowser("it") // ein zweites Fenster ändert nichts mehr
		if Sprache() != f.erwartet {
			t.Errorf("%+v: %s", f, Sprache())
		}
	}
	zuruecksetzen()
	if Waehlen("fr") == nil {
		t.Error("--sprache fr muss scheitern")
	}
	for code, erwartet := range map[string]string{"": "de", "C.UTF-8": "de", "POSIX": "de", "de_AT.UTF-8": "de", "en_US.UTF-8": "en", "cs_CZ.UTF-8": "en"} {
		if ausCode(code) != erwartet {
			t.Errorf("%q", code)
		}
	}
}
