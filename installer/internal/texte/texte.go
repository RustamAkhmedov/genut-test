// Package texte: Der deutsche Satz ist der Schlüssel, wie in genUt selbst (017 research R1). en.json ({"deutsch": "english"})
// füllt 017 T042 und setzt dann auch die Sprache; fehlt ein Eintrag, erscheint Deutsch.
package texte

import (
	_ "embed"
	"encoding/json"
	"fmt"
)

//go:embed en.json
var roh []byte

var (
	sprache  = "de"
	englisch = map[string]string{}
)

func init() { _ = json.Unmarshal(roh, &englisch) }

// T übersetzt einen Satz; Werte kommen wie bei fmt.Sprintf an ihre Stelle.
func T(deutsch string, werte ...any) string {
	text := deutsch
	if sprache == "en" && englisch[deutsch] != "" {
		text = englisch[deutsch]
	}
	if len(werte) > 0 {
		return fmt.Sprintf(text, werte...)
	}
	return text
}

// Modul ist /texte.js für das Fenster (ui/installer.js nutzt daraus dieselben Schlüssel).
func Modul() []byte {
	tabelle := map[string]string{}
	if sprache == "en" {
		tabelle = englisch
	}
	b, _ := json.Marshal(tabelle)
	return fmt.Appendf(nil, "export const SPRACHE = %q;\nexport const TEXTE = %s;\n", sprache, b)
}
