// Package fehler hält die Fehlercodes des Installers samt Klartext (contracts/installer.md, „Fehlertexte“).
package fehler

import (
	"errors"

	"genut/installer/internal/texte"
)

// Fehler trägt einen Code, den Text für das Fenster und die technische Ursache für den Detail-Verlauf.
type Fehler struct {
	Code         string
	Text         string
	Wiederholbar bool
	Ursache      error
}

func (f *Fehler) Error() string {
	if f.Ursache != nil {
		return f.Code + ": " + f.Text + " (" + f.Ursache.Error() + ")"
	}
	return f.Code + ": " + f.Text
}

func (f *Fehler) Unwrap() error { return f.Ursache }

type eintrag struct {
	text         string
	wiederholbar bool
}

var tabelle = map[string]eintrag{
	"E_NETZ":      {"Keine Verbindung zu GitHub. Prüfe dein Internet und versuche es nochmal.", true},
	"E_LIMIT":     {"GitHub antwortet gerade nicht (Abruflimit). Versuche es in ein paar Minuten nochmal.", true},
	"E_RELEASE":   {"Bei GitHub gibt es gerade keine passende genUt-Version für diesen Installer. Versuche es später nochmal.", true},
	"E_SUMME":     {"Die heruntergeladene Datei ist beschädigt (Prüfsumme stimmt nicht). Nochmal herunterladen?", true},
	"E_ZIP":       {"Das Paket enthält kein gültiges genUt. Es wurde nichts installiert.", true},
	"E_ZIEL":      {"In diesem Ordner liegt schon etwas anderes. Wähle einen leeren oder neuen Ordner.", true},
	"E_PFAD":      {"Das ist kein gültiger Ordner. Gib den ganzen Pfad an, zum Beispiel den vorgeschlagenen.", true},
	"E_GIT":       {"Das ist ein Git-Arbeitsordner. Dort installiert genUt nichts.", true},
	"E_FREMD":     {"Dieser Ordner gehört einem anderen Konto an diesem Computer, oder andere Konten dürfen ihn ändern. Wähle einen anderen Ordner.", true},
	"E_SCHREIBEN": {"In diesen Ordner darf der Installer nicht schreiben. Wähle einen Ordner in deinem Benutzerkonto.", true},
	"E_PLATZ":     {"Zu wenig freier Speicher (mindestens 1 GB).", true},
	"E_ROOT":      {"Bitte nicht als Administrator ausführen.", false},
	"E_LAEUFT":    {"genUt läuft noch. Schließe das genUt-Fenster und alle offenen Lernseiten, warte eine Minute und klicke „Erneut prüfen“.", true},
	"E_NEUER":     {"In diesem Ordner ist schon eine neuere genUt-Version installiert. Es gibt nichts zu tun.", false},
	"E_DATEI":     {"Eine Datei ließ sich nicht ersetzen. Schließe genUt und offene Fenster dieses Ordners und versuche es nochmal. Dein alter Stand ist unverändert.", true},
	"E_REST":      {"Von einem früheren, abgebrochenen Versuch liegen noch Dateien da, die sich nicht aufräumen lassen. Sieh in den technischen Details nach.", true},
	"E_SETUP":     {"Das Einrichten ist fehlgeschlagen.", true},
	"E_PROTO":     {"Dieses genUt braucht einen neueren Installer.", false},
	"E_ALT":       {"Diese genUt-Version lässt sich nur im Terminal einrichten.", false},
	"E_INTERN":    {"Im Installer ist etwas schiefgegangen.", true},
}

// Neu baut den Fehler mit dem Text aus der Tabelle.
func Neu(code string, ursache error) *Fehler {
	e, ok := tabelle[code]
	if !ok {
		e = tabelle["E_INTERN"]
	}
	return &Fehler{Code: code, Text: texte.T(e.text), Wiederholbar: e.wiederholbar, Ursache: ursache}
}

// Setup baut E_SETUP mit dem Text des Setups.
func Setup(text string) *Fehler {
	f := Neu("E_SETUP", nil)
	if text != "" {
		f.Text = texte.T("Das Einrichten ist fehlgeschlagen: %s", text)
	}
	return f
}

// Von macht aus jedem Fehler einen Fehler mit Code.
func Von(err error) *Fehler {
	var f *Fehler
	if errors.As(err, &f) {
		return f
	}
	return Neu("E_INTERN", err)
}

// Code liefert den Code oder "".
func Code(err error) string {
	var f *Fehler
	if errors.As(err, &f) {
		return f.Code
	}
	return ""
}
