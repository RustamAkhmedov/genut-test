// Package texte: Der deutsche Satz ist der Schlüssel, wie in genUt selbst (017 research R1), Englisch steht in en.json
// ({"deutsch": "english"}). Fehlt ein Eintrag, erscheint Deutsch.
//
// Welche Sprache gilt (T042): --sprache, sonst GENUT_SPRACHE, sonst die des Browsers, in dem das Fenster aufgeht. Bis der sich
// meldet, und ohne Fenster, die des Systems. Das Setup bekommt sie über GENUT_SPRACHE (alte Setups kennen --sprache nicht).
package texte

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"sync"
)

//go:embed en.json
var roh []byte

var (
	mu       sync.RWMutex
	sprache  = "de"
	fest     bool // gewählt oder vom Browser bestimmt, ändert sich nicht mehr
	englisch = map[string]string{}
)

func init() { _ = json.Unmarshal(roh, &englisch) }

// Waehlen setzt die Sprache beim Start; schalter ist der Wert von --sprache oder "".
func Waehlen(schalter string) error {
	if schalter != "" && schalter != "de" && schalter != "en" {
		setzen(ausCode(system()), false)
		return Fehler("--sprache kennt de und en.")
	}
	if schalter == "" {
		if s := os.Getenv("GENUT_SPRACHE"); s == "de" || s == "en" {
			schalter = s
		}
	}
	if schalter != "" {
		setzen(schalter, true)
	} else {
		setzen(ausCode(system()), false)
	}
	return nil
}

// AusBrowser übernimmt Accept-Language der ersten Anfrage, wenn keine Sprache gewählt ist: Deutsch oder sonst Englisch.
func AusBrowser(acceptLanguage string) {
	erste, _, _ := strings.Cut(acceptLanguage, ",")
	erste, _, _ = strings.Cut(erste, ";")
	if erste = strings.TrimSpace(erste); erste != "" && erste != "*" {
		setzen(ausCode(erste), true)
	}
}

func setzen(code string, endgueltig bool) {
	mu.Lock()
	defer mu.Unlock()
	if !fest {
		sprache, fest = code, endgueltig
	}
}

// ausCode: "de_AT.UTF-8", "de-AT" → de; nichts Bestimmtes (LANG=C) → de; alles andere → en.
func ausCode(code string) string {
	code = strings.ToLower(code)
	if code == "" || code == "c" || strings.HasPrefix(code, "c.") || code == "posix" || strings.HasPrefix(code, "de") {
		return "de"
	}
	return "en"
}

// Sprache ist "de" oder "en".
func Sprache() string {
	mu.RLock()
	defer mu.RUnlock()
	return sprache
}

// T übersetzt einen Satz; Werte kommen wie bei fmt.Sprintf an ihre Stelle.
func T(deutsch string, werte ...any) string {
	text := deutsch
	if Sprache() == "en" && englisch[deutsch] != "" {
		text = englisch[deutsch]
	}
	if len(werte) > 0 {
		return fmt.Sprintf(text, werte...)
	}
	return text
}

// Fehler ist ein fester Fehlertext, der erst beim Anzeigen übersetzt wird (Paketvariablen entstehen vor der Sprachwahl).
type Fehler string

func (f Fehler) Error() string { return T(string(f)) }

// Modul ist /texte.js für das Fenster (ui/installer.js nutzt daraus dieselben Schlüssel).
func Modul() []byte {
	tabelle, s := map[string]string{}, Sprache()
	if s == "en" {
		tabelle = englisch
	}
	b, _ := json.Marshal(tabelle)
	return fmt.Appendf(nil, "export const SPRACHE = %q;\nexport const TEXTE = %s;\n", s, b)
}
