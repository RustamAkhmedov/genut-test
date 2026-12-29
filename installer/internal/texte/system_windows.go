package texte

import "syscall"

// system nennt die Anzeigesprache von Windows; die unteren zehn Bit der Kennung sind die Sprache, 7 ist Deutsch.
func system() string {
	id, _, _ := syscall.NewLazyDLL("kernel32.dll").NewProc("GetUserDefaultUILanguage").Call()
	switch {
	case id == 0:
		return ""
	case id&0x3ff == 7:
		return "de"
	}
	return "en"
}
