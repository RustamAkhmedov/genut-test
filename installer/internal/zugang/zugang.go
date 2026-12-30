// Package zugang regelt, wer die Oberfläche des Installers öffnen darf.
//
// Der Schlüssel steht nur im Speicher und in der Sperrdatei (nur für dieses Konto lesbar), nie in einer Aufrufzeile: Unter
// Linux und macOS liest jedes Konto am Rechner die Aufrufzeilen aller Programme. Dort steht höchstens ein Code, der genau
// einmal gilt. Unter Linux prüft der Server zusätzlich, ob er aus dem eigenen Konto kommt, unter macOS steht er nur in einer
// privaten Startdatei (Package fenster). Windows zeigt fremden Konten keine Aufrufzeilen.
package zugang

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"strings"
)

// Zugang gehört zu einem laufenden Installer.
type Zugang struct {
	Host       string `json:"host"` // 127.0.0.1:<port>
	Schluessel string `json:"schluessel"`
}

// Zufall liefert 24 zufällige Bytes als Text.
func Zufall() string {
	b := make([]byte, 24)
	if _, err := rand.Read(b); err != nil {
		panic(err) // ohne Zufall kein Schutz
	}
	return hex.EncodeToString(b)
}

// Neu erzeugt einen Zugang mit frischem Schlüssel.
func Neu(host string) Zugang { return Zugang{Host: host, Schluessel: Zufall()} }

func (z Zugang) siegel(zweck, wert string) string {
	m := hmac.New(sha256.New, []byte(z.Schluessel))
	m.Write([]byte(zweck + "\x00" + wert))
	return hex.EncodeToString(m.Sum(nil))
}

// Adresse öffnet die Oberfläche genau einmal; jeder Aufruf liefert eine neue.
func (z Zugang) Adresse() string {
	nummer := Zufall()
	return "http://" + z.Host + "/?t=" + nummer + "." + z.siegel("oeffnen", nummer)
}

// Pruefen liefert die Nummer eines echten Codes; ob sie schon benutzt ist, weiß der Server.
func (z Zugang) Pruefen(code string) (nummer string, ok bool) {
	nummer, siegel, _ := strings.Cut(code, ".")
	return nummer, z.Schluessel != "" && nummer != "" && hmac.Equal([]byte(siegel), []byte(z.siegel("oeffnen", nummer)))
}

// Beweis zeigt einem zweiten Start, dass hier wirklich der Installer aus der Sperrdatei antwortet.
func (z Zugang) Beweis(frage string) string { return z.siegel("beweis", frage) }
