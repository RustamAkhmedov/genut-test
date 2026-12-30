package installation

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"genut/installer/internal/fehler"
	"genut/installer/internal/system"
)

// journal steht als Marker im Arbeitsordner, bevor sich am Ziel etwas ändert. Daraus stellt der nächste Start nach einem
// Absturz den alten Stand wieder her.
type journal struct {
	Ziel        string    `json:"ziel"`
	Neu         bool      `json:"neu"` // Neuinstallation: im Ziel war nichts Eigenes
	ZielWarDa   bool      `json:"ziel_war_da"`
	Vorhandenes []string  `json:"vorhandenes"` // was vor einer Neuinstallation schon im Ordner lag (z. B. desktop.ini)
	Version     string    `json:"version"`
	Beginn      time.Time `json:"beginn"`
	Eintraege   []tausch  `json:"eintraege"`
	Fertig      bool      `json:"fertig"`              // alles steht, nur noch wegräumen
	Behalten    bool      `json:"behalten,omitempty"`  // Neuinstallation: Programmdateien stehen, nur das Einrichten fehlt
	PaketNeu    bool      `json:"paket_neu,omitempty"` // macOS: Die App gab es vorher nicht
	Starter     string    `json:"starter,omitempty"`   // macOS: Starter der App vor dem Umzug
	Daten       []string  `json:"daten,omitempty"`     // macOS: kopierte Einstellungen außerhalb der App
}

type tausch struct {
	Name  string `json:"name"`
	WarDa bool   `json:"war_da"`
}

// Vorgang ist ein laufender Austausch.
type Vorgang struct {
	ordner string
	j      journal
}

func arbeitsordner(ziel string) string { return filepath.Join(filepath.Dir(ziel), Arbeitsordner) }

// Beginnen legt den Arbeitsordner an. Reste eines früheren Versuchs müssen vorher weg sein (Aufraeumen).
func Beginnen(s Stand, version string) (*Vorgang, error) {
	v := &Vorgang{ordner: arbeitsordner(s.Ordner), j: journal{Ziel: s.Ordner, Neu: !s.Installation, Version: version, Beginn: time.Now()}}
	if eintraege, err := os.ReadDir(s.Ordner); err == nil {
		v.j.ZielWarDa = true
		if v.j.Neu {
			for _, e := range eintraege {
				v.j.Vorhandenes = append(v.j.Vorhandenes, e.Name())
			}
		}
	}
	v.paketMerken()
	if err := os.MkdirAll(filepath.Dir(s.Ordner), 0o755); err != nil {
		return nil, fehler.Neu("E_SCHREIBEN", err)
	}
	if err := os.Mkdir(v.ordner, 0o700); err != nil {
		return nil, fehler.Neu("E_REST", err)
	}
	if err := v.merken(); err != nil {
		return nil, fehler.Neu("E_SCHREIBEN", err)
	}
	return v, nil
}

// Zip ist der Platz für den Download, Neu der für den entpackten Stand.
func (v *Vorgang) Zip() string { return filepath.Join(v.ordner, "genut.zip") }
func (v *Vorgang) Neu() string { return filepath.Join(v.ordner, "neu") }

func (v *Vorgang) alt(name string) string { return filepath.Join(v.ordner, "alt", name) }
func (v *Vorgang) ziel(name string) string {
	return filepath.Join(v.j.Ziel, filepath.FromSlash(name))
}

func (v *Vorgang) merken() error {
	b, err := json.Marshal(v.j)
	if err != nil {
		return err
	}
	return sicherSchreiben(filepath.Join(v.ordner, Marker), b)
}

func sicherSchreiben(datei string, b []byte) error {
	f, err := os.OpenFile(datei+".tmp", os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	_, err = f.Write(b)
	if e := f.Sync(); err == nil {
		err = e
	}
	if e := f.Close(); err == nil {
		err = e
	}
	if err != nil {
		return err
	}
	return os.Rename(datei+".tmp", datei)
}

// schutzliste: Mindeststand plus `installer-schutz.txt` aus dem Zip plus ein Projektordner innerhalb der Installation.
func (v *Vorgang) schutzliste() []string {
	liste := append([]string(nil), geschuetzt...)
	if text, err := os.ReadFile(filepath.Join(v.Neu(), "installer-schutz.txt")); err == nil {
		for _, zeile := range strings.Split(strings.TrimPrefix(string(text), "\ufeff"), "\n") {
			zeile = strings.TrimSpace(zeile)
			if zeile == "" || strings.HasPrefix(zeile, "#") {
				continue
			}
			p := path.Clean(strings.ReplaceAll(zeile, `\`, "/"))
			if p != "." && p != ".." && !strings.HasPrefix(p, "../") && !strings.HasPrefix(p, "/") && !strings.Contains(p, ":") {
				liste = append(liste, p)
			}
		}
	}
	if projekte := os.Getenv("GENUT_PROJEKTE"); projekte != "" {
		if rel, err := filepath.Rel(v.j.Ziel, projekte); err == nil && filepath.IsLocal(rel) && rel != "." {
			liste = append(liste, filepath.ToSlash(rel))
		}
	}
	return liste
}

// Einsetzen ersetzt die obersten Einträge des Ziels durch die neuen; die alten wandern nach `alt/`. Geschütztes bleibt
// liegen bzw. wird in ersetzte Ordner übernommen. Schlägt etwas fehl, steht danach wieder der alte Stand.
func (v *Vorgang) Einsetzen() error {
	if !istGenut(v.Neu()) {
		return fehler.Neu("E_ZIP", errors.New("Merkmale von genUt fehlen"))
	}
	neu, err := os.ReadDir(v.Neu())
	if err != nil {
		return err
	}
	schutz := v.schutzliste()
	v.j.Eintraege = nil
	for _, e := range neu {
		_, fehlt := os.Lstat(v.ziel(e.Name()))
		warDa := fehlt == nil
		if warDa && oben(schutz, e.Name()) {
			continue
		}
		if warDa && v.j.Neu && !belanglos[strings.ToLower(e.Name())] { // kein genUt da: Das hat jemand selbst hineingelegt
			return fehler.Neu("E_ZIEL", fmt.Errorf("%s liegt schon dort", e.Name()))
		}
		v.j.Eintraege = append(v.j.Eintraege, tausch{e.Name(), warDa})
	}
	if err := os.MkdirAll(filepath.Join(v.ordner, "alt"), 0o700); err != nil {
		return err
	}
	if err := v.merken(); err != nil {
		return err
	}
	if err := v.tauschen(schutz); err != nil {
		if zurueck := v.Zurueck(); zurueck != nil {
			return fehler.Neu("E_REST", errors.Join(err, zurueck))
		}
		return fehler.Neu("E_DATEI", err)
	}
	return nil
}

func (v *Vorgang) tauschen(schutz []string) error {
	if v.j.Neu {
		if err := os.MkdirAll(v.j.Ziel, 0o755); err != nil {
			return err
		}
		if err := os.WriteFile(v.ziel(Marker), []byte(v.j.Version+"\n"), 0o644); err != nil {
			return err
		}
	}
	for _, e := range v.j.Eintraege {
		if e.WarDa {
			if err := umbenennen(v.ziel(e.Name), v.alt(e.Name)); err != nil {
				return err
			}
		}
		if err := umbenennen(filepath.Join(v.Neu(), e.Name), v.ziel(e.Name)); err != nil {
			return err
		}
		if !e.WarDa {
			continue
		}
		for _, p := range schutz {
			erster, rest, tief := strings.Cut(p, "/")
			if !tief || !strings.EqualFold(erster, e.Name) {
				continue
			}
			quelle := filepath.Join(v.alt(e.Name), filepath.FromSlash(rest))
			if _, err := os.Lstat(quelle); err != nil {
				continue
			}
			ziel := filepath.Join(v.ziel(e.Name), filepath.FromSlash(rest))
			if err := os.RemoveAll(ziel); err != nil {
				return err
			}
			if err := kopieren(quelle, ziel); err != nil { // kopieren, nicht verschieben: `alt/` bleibt vollständig
				return err
			}
		}
	}
	return v.mitgebrachtesHolen()
}

// Was der Komplett-Installer mitbringt, holt sich das Setup aus diesem Ordner. Bis es fertig ist, wartet die alte
// Python-Umgebung daneben (setup.sh und setup.ps1, umgebung_einsetzen).
const (
	mitgebracht = ".werkzeuge/mitgebracht"
	venvVorher  = ".werkzeuge/venv-vorher"
)

// mitgebrachtesHolen: `.werkzeuge` ist geschützt und wird beim Aktualisieren nicht ersetzt, dieser Unterordner schon.
func (v *Vorgang) mitgebrachtesHolen() error {
	quelle := filepath.Join(v.Neu(), filepath.FromSlash(mitgebracht))
	if _, err := os.Lstat(quelle); err != nil {
		return nil // kleiner Installer, oder `.werkzeuge` war neu und ist schon als Ganzes da
	}
	if err := loeschen(v.ziel(mitgebracht)); err != nil {
		return err
	}
	return umbenennen(quelle, v.ziel(mitgebracht))
}

func (v *Vorgang) umgebungZurueck() error {
	if err := loeschen(v.ziel(mitgebracht)); err != nil {
		return err
	}
	if _, err := os.Lstat(v.ziel(venvVorher)); err != nil {
		return nil
	}
	if err := loeschen(v.ziel(".venv")); err != nil {
		return err
	}
	return umbenennen(v.ziel(venvVorher), v.ziel(".venv"))
}

func oben(schutz []string, name string) bool {
	for _, p := range schutz {
		if strings.EqualFold(p, name) {
			return true
		}
	}
	return false
}

// unfertig liegt in einer neuen Installation, bis das Einrichten einmal durchgelaufen ist.
const unfertig = ".werkzeuge/installer-unfertig"

// Behalten: Ab jetzt lohnt es sich, eine Neuinstallation fortzusetzen. Wird der Installer abgeschossen (z. B. von einem
// Virenscanner), lässt der nächste Start alles liegen und macht beim Einrichten weiter. Abbrechen löscht weiterhin alles.
func (v *Vorgang) Behalten() error {
	if !v.j.Neu {
		return nil
	}
	if err := os.MkdirAll(v.ziel(".werkzeuge"), 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(v.ziel(unfertig), []byte(v.j.Version+"\n"), 0o644); err != nil {
		return err
	}
	v.j.Behalten = true
	return v.merken()
}

// Eingerichtet vermerkt, dass das Einrichten einmal ganz durchgelaufen ist.
func Eingerichtet(ziel string) { _ = os.Remove(filepath.Join(ziel, filepath.FromSlash(unfertig))) }

// Abschliessen behält den neuen Stand und räumt auf. Fehler beim Aufräumen schaden nicht (nächster Start).
func (v *Vorgang) Abschliessen() error {
	v.j.Fertig = true
	if err := v.merken(); err != nil {
		return err
	}
	if v.j.Neu && liesmichVonUns(v.j.Ziel) {
		_ = os.Remove(v.ziel(Liesmich)) // „genUt wurde aus diesem Ordner entfernt“ stimmt jetzt nicht mehr
	}
	return v.wegraeumen()
}

func (v *Vorgang) wegraeumen() error {
	if err := os.Remove(v.ziel(Marker)); err != nil && !errors.Is(err, os.ErrNotExist) && !errors.Is(err, errNichtOrdner) {
		return err
	}
	for _, name := range []string{"weg", "neu", "alt", "genut.zip"} { // der Marker geht zuletzt
		if err := loeschen(filepath.Join(v.ordner, name)); err != nil {
			return err
		}
	}
	return loeschen(v.ordner)
}

// Zurueck stellt den Stand vor Einsetzen wieder her; beliebig oft wiederholbar.
func (v *Vorgang) Zurueck() error {
	if v.j.Behalten { // sonst setzte der nächste Start eine halb gelöschte Installation fort
		v.j.Behalten = false
		if err := v.merken(); err != nil {
			return err
		}
	}
	if v.j.Neu {
		if err := v.neuesEntfernen(); err != nil {
			return err
		}
		if v.j.PaketNeu && Paket(v.j.Ziel) != "" {
			if _, err := os.Lstat(v.j.Ziel); err != nil {
				return v.paketZurueck() // samt Arbeitsordner, der in der App liegt
			}
		} else if err := v.paketZurueck(); err != nil {
			return err
		}
	} else if err := v.altesZurueck(); err != nil {
		return err
	}
	v.j.Fertig = true
	if err := v.merken(); err != nil {
		return err
	}
	return v.wegraeumen()
}

func (v *Vorgang) altesZurueck() error {
	if err := v.umgebungZurueck(); err != nil {
		return err
	}
	weg := filepath.Join(v.ordner, "weg")
	for i := len(v.j.Eintraege) - 1; i >= 0; i-- {
		e := v.j.Eintraege[i]
		_, altFehlt := os.Lstat(v.alt(e.Name))
		if e.WarDa && altFehlt != nil {
			continue // war noch nicht an der Reihe, im Ziel liegt das Original
		}
		if _, err := os.Lstat(v.ziel(e.Name)); err == nil {
			if err := os.MkdirAll(weg, 0o700); err != nil {
				return err
			}
			if err := loeschen(filepath.Join(weg, e.Name)); err != nil {
				return err
			}
			if err := umbenennen(v.ziel(e.Name), filepath.Join(weg, e.Name)); err != nil {
				return err
			}
		}
		if e.WarDa {
			if err := umbenennen(v.alt(e.Name), v.ziel(e.Name)); err != nil {
				return err
			}
		}
	}
	return nil
}

// neuesEntfernen löscht eine unfertige Neuinstallation. Nur mit dem eigenen Marker im Ziel, und nie, wenn dort schon
// Projekte liegen.
func (v *Vorgang) neuesEntfernen() error {
	vorher := map[string]bool{Marker: true}
	for _, name := range v.j.Vorhandenes {
		vorher[name] = true
	}
	// Projekte, die schon vorher da waren, bleiben über `vorher` liegen und halten das Aufräumen nicht auf
	if !datei(v.j.Ziel, Marker) || (hatProjekte(v.j.Ziel) && !vorher["projekte"]) {
		return nil
	}
	eintraege, err := os.ReadDir(v.j.Ziel)
	if err != nil {
		return err
	}
	for _, e := range eintraege {
		if !vorher[e.Name()] {
			if err := loeschen(v.ziel(e.Name())); err != nil {
				return err
			}
		}
	}
	if err := os.Remove(v.ziel(Marker)); err != nil {
		return err
	}
	if !v.j.ZielWarDa {
		return os.Remove(v.j.Ziel) // nur, wenn er wirklich leer ist
	}
	return nil
}

func hatProjekte(ziel string) bool {
	eintraege, _ := os.ReadDir(filepath.Join(ziel, "projekte"))
	for _, e := range eintraege {
		if e.IsDir() {
			return true
		}
	}
	return false
}

// Aufraeumen beseitigt Reste eines abgebrochenen Versuchs neben diesem Ziel: Der alte Stand kommt zurück, eine halbe
// Neuinstallation verschwindet, außer es fehlte nur noch das Einrichten (siehe Behalten).
func Aufraeumen(ziel string) error {
	ordner := arbeitsordner(ziel)
	info, err := os.Lstat(ordner)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil || !info.IsDir() {
		return fehler.Neu("E_REST", fmt.Errorf("%s: %v", ordner, err))
	}
	// Neben dem Ziel kann jeder etwas ablegen, der dort schreiben darf: Nur Eigenes zählt
	for _, n := range []string{"", Marker, "alt", "neu", "weg", "genut.zip"} {
		if err := system.NurMeins(filepath.Join(ordner, n)); err != nil {
			return fehler.Neu("E_FREMD", err)
		}
	}
	v := &Vorgang{ordner: ordner}
	text, err := os.ReadFile(filepath.Join(ordner, Marker))
	if err == nil {
		err = json.Unmarshal(text, &v.j)
	}
	if err == nil {
		err = v.j.pruefen(ordner)
	}
	if err != nil {
		if alt, _ := os.ReadDir(filepath.Join(ordner, "alt")); len(alt) > 0 {
			return fehler.Neu("E_REST", fmt.Errorf("%s enthält einen alten Stand, aber keinen lesbaren Vermerk: %v", ordner, err))
		}
		if err := loeschen(ordner); err != nil {
			return fehler.Neu("E_REST", err)
		}
		return nil
	}
	if v.j.Fertig {
		err = v.wegraeumen()
	} else if v.j.Behalten {
		err = v.Abschliessen()
	} else {
		err = v.Zurueck()
	}
	if err != nil {
		return fehler.Neu("E_REST", err)
	}
	return nil
}

// pruefen: Aus dem Vermerk werden Pfade, die der Installer verschiebt und löscht. Erlaubt sind nur Einträge des Ziels neben dem
// Arbeitsordner und die Einstellungen, die DatenHolen kopiert.
func (j journal) pruefen(ordner string) error {
	if filepath.Clean(j.Ziel) != j.Ziel || filepath.Dir(j.Ziel) != filepath.Dir(ordner) {
		return fmt.Errorf("fremdes Ziel %q", j.Ziel)
	}
	for _, e := range j.Eintraege {
		if e.Name == "." || !filepath.IsLocal(e.Name) || strings.ContainsAny(e.Name, `/\:`) {
			return fmt.Errorf("ungültiger Eintrag %q", e.Name)
		}
	}
	for _, d := range j.Daten {
		if !slices.ContainsFunc(einstellungen, func(n string) bool { return d == filepath.Join(Daten(j.Ziel), n) }) {
			return fmt.Errorf("fremde Datei %q", d)
		}
	}
	return nurMeins(j.Ziel)
}

// umbenennen und loeschen warten kurz: Unter Windows hält ein Virenscanner neue Dateien oft einen Moment fest.
func umbenennen(von, nach string) error {
	return wiederholen(func() error { return rename(von, nach) })
}

func loeschen(p string) error { return wiederholen(func() error { return os.RemoveAll(p) }) }

var rename = os.Rename // Tests spielen hier Abstürze ein

// Geduld ist die längste Wartezeit auf eine festgehaltene Datei (Tests kürzen sie).
var Geduld = 5 * time.Second

func wiederholen(tun func() error) error {
	ende := time.Now().Add(Geduld)
	for pause := 50 * time.Millisecond; ; pause *= 2 {
		err := tun()
		if err == nil || errors.Is(err, os.ErrNotExist) || time.Now().Add(pause).After(ende) {
			return err
		}
		time.Sleep(pause)
	}
}

func kopieren(von, nach string) error {
	info, err := os.Lstat(von)
	if err != nil {
		return err
	}
	switch {
	case info.Mode()&os.ModeSymlink != 0:
		wohin, err := os.Readlink(von)
		if err != nil {
			return err
		}
		return os.Symlink(wohin, nach)
	case info.IsDir():
		if err := os.MkdirAll(nach, info.Mode().Perm()|0o700); err != nil {
			return err
		}
		eintraege, err := os.ReadDir(von)
		if err != nil {
			return err
		}
		for _, e := range eintraege {
			if err := kopieren(filepath.Join(von, e.Name()), filepath.Join(nach, e.Name())); err != nil {
				return err
			}
		}
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(nach), 0o755); err != nil {
		return err
	}
	ein, err := os.Open(von)
	if err != nil {
		return err
	}
	defer ein.Close()
	aus, err := os.OpenFile(nach, os.O_CREATE|os.O_EXCL|os.O_WRONLY, info.Mode().Perm())
	if err != nil {
		return err
	}
	_, err = io.Copy(aus, ein)
	if e := aus.Close(); err == nil {
		err = e
	}
	if err == nil {
		err = os.Chtimes(nach, info.ModTime(), info.ModTime())
	}
	return err
}
