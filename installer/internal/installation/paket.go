package installation

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"genut/installer/internal/fehler"
	"genut/installer/internal/system"
	"genut/installer/internal/texte"
)

// macOS: genUt ist ein einziges Paket. Das Programm liegt in genUt.app/Contents/Resources/genut, Projekte und
// Einstellungen liegen außerhalb, damit sie beim Löschen der App bleiben. Dieselbe Regel steht in setup.sh,
// deinstallieren.sh und genut/config.py. Sie hängt nur am Pfad, nicht am System (so testbar unter Linux).
var imPaket = filepath.Join("Contents", "Resources", "genut")

// Paket liefert „…/genUt.app“, wenn der Ordner das Programm eines Pakets ist, sonst "".
func Paket(ordner string) string {
	if p, ok := strings.CutSuffix(ordner, string(filepath.Separator)+imPaket); ok && len(filepath.Base(p)) > 4 && strings.HasSuffix(p, ".app") {
		return p
	}
	return ""
}

// Anzeige ist der Ort, den Menschen sehen: die App statt ihres Inneren.
func Anzeige(ordner string) string {
	if p := Paket(ordner); p != "" {
		return p
	}
	return ordner
}

// Innen ist der Programmordner zu einem Ort aus Anzeige.
func Innen(ordner string) string {
	if runtime.GOOS != "windows" && strings.HasSuffix(ordner, ".app") {
		return filepath.Join(ordner, imPaket)
	}
	return ordner
}

// Daten: wo projekte, config.toml und .env liegen.
func Daten(ordner string) string {
	heim, err := os.UserHomeDir()
	if Paket(ordner) == "" || err != nil {
		return ordner
	}
	return filepath.Join(heim, "Library", "Application Support", "genUt")
}

// vorPaket ist der Programmordner früherer Versionen neben der App: „…/genUt“ zu „…/genUt.app“.
func vorPaket(ordner string) string { return strings.TrimSuffix(Paket(ordner), ".app") }

// umzugPruefen ergänzt den Stand eines Pakets um das, was von früher da ist.
func umzugPruefen(s *Stand) {
	alt := vorPaket(s.Ordner)
	if alt == "" {
		return
	}
	if _, err := os.Lstat(filepath.Join(alt, ".git")); err == nil {
		return
	}
	if !umzugSicher(alt) {
		s.Warnung = strings.TrimSpace(s.Warnung + " " + texte.T("Neben der App liegt ein Ordner genUt, den auch andere Konten ändern können oder der nur ein Verweis ist. Er wird nicht übernommen und bleibt, wie er ist."))
		return
	}
	switch {
	case istGenut(alt) && !schulversion(alt):
		s.Umzug = alt
		if !s.Installation {
			s.Zieht, s.Version = true, version(alt)
			s.Warnung = texte.T("genUt steckt ab jetzt ganz in der App. Deine Projekte und Einstellungen ziehen mit um.")
		}
	case nurProjekte(alt):
		s.Umzug = alt
	}
	if !s.Installation && !s.Zieht && (s.Umzug != "" || projekteIn(Daten(s.Ordner))) {
		s.Projekte = true
		s.Warnung = texte.T("Deine Projekte von früher sind noch da. Nach der Installation findest du sie wieder in genUt.")
	}
}

// umzugSicher: Übernommen wird nur ein echter Ordner (kein Verweis), der samt Schlüsseln, Einstellungen und Node allein dem
// eigenen Konto gehört.
func umzugSicher(alt string) bool {
	info, err := os.Lstat(alt)
	if errors.Is(err, os.ErrNotExist) {
		return true
	}
	if err != nil || !info.IsDir() || nurMeins(alt) != nil {
		return false
	}
	for _, n := range append([]string{".werkzeuge/node/bin", ".werkzeuge/node/bin/node", "versionen/AKTIV"}, einstellungen...) {
		if system.NurMeins(filepath.Join(alt, filepath.FromSlash(n))) != nil {
			return false
		}
	}
	return true
}

// einstellungen liegen bei einem Paket außerhalb der App.
var einstellungen = []string{"config.toml", "config.toml.bak", ".env"}

func projekteIn(ordner string) bool {
	treffer, _ := os.ReadDir(filepath.Join(ordner, "projekte"))
	for _, e := range treffer {
		if datei(ordner, "projekte", e.Name(), "projekt.json") {
			return true
		}
	}
	return false
}

// DatenHolen kopiert vor dem Einrichten Schlüssel und Einstellungen der alten Installation. Die alte bleibt dabei ganz;
// scheitert das Einrichten, läuft sie weiter.
func (v *Vorgang) DatenHolen(s Stand) error {
	if !s.Zieht {
		return nil
	}
	daten := Daten(s.Ordner)
	kopie := map[string]string{}
	for _, name := range einstellungen {
		kopie[name] = filepath.Join(daten, name)
		v.j.Daten = append(v.j.Daten, kopie[name])
	}
	if err := v.merken(); err != nil {
		return fehler.Neu("E_SCHREIBEN", err)
	}
	for _, name := range []string{"versionen/AKTIV", ".werkzeuge/installation.tsv", ".werkzeuge/node"} {
		kopie[name] = v.ziel(name)
	}
	for name, nach := range kopie {
		von := filepath.Join(s.Umzug, filepath.FromSlash(name))
		if _, err := os.Lstat(von); err != nil {
			continue
		}
		err := os.RemoveAll(nach)
		if err == nil {
			err = os.MkdirAll(filepath.Dir(nach), 0o755)
		}
		if err == nil {
			err = kopieren(von, nach)
		}
		if err != nil {
			return fehler.Neu("E_SCHREIBEN", err)
		}
	}
	return nil
}

// paketMerken hält fest, wie die App vor einer Neuinstallation aussah.
func (v *Vorgang) paketMerken() {
	p := Paket(v.j.Ziel)
	if p == "" || !v.j.Neu {
		return
	}
	if _, err := os.Lstat(p); err != nil {
		v.j.PaketNeu = true
	}
	b, _ := os.ReadFile(filepath.Join(p, "Contents", "MacOS", "genut"))
	v.j.Starter = string(b)
}

// paketZurueck: Der alte Starter kommt zurück, eine neu angelegte App und kopierte Einstellungen verschwinden.
func (v *Vorgang) paketZurueck() error {
	p := Paket(v.j.Ziel)
	if p == "" || !v.j.Neu {
		return nil
	}
	if _, err := os.Lstat(v.j.Ziel); err == nil {
		return nil // das Programm blieb liegen
	}
	for _, d := range v.j.Daten {
		if err := os.Remove(d); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
	}
	if len(v.j.Daten) > 0 {
		_ = os.Remove(Daten(v.j.Ziel)) // nur, wenn er leer ist
	}
	if v.j.PaketNeu {
		return loeschen(p)
	}
	if v.j.Starter == "" {
		return nil
	}
	starter := filepath.Join(p, "Contents", "MacOS", "genut")
	if err := os.WriteFile(starter+".neu", []byte(v.j.Starter), 0o755); err != nil {
		return err
	}
	return os.Rename(starter+".neu", starter)
}

// Umziehen verschiebt nach dem Einrichten die Projekte aus dem alten Ordner und entfernt ihn. Projekte werden nie
// gelöscht: Was sich nicht verschieben lässt, bleibt liegen und steht in der Meldung (ok = false).
func Umziehen(s Stand) (ok bool, meldung string) {
	if s.Umzug == "" {
		return true, ""
	}
	da := projekteIn(s.Umzug)
	if err := projekteVerschieben(filepath.Join(s.Umzug, "projekte"), filepath.Join(Daten(s.Ordner), "projekte")); err != nil {
		return false, texte.T("Nicht alle Projekte konnten umziehen. Der Rest liegt unverändert in %s (%s).", filepath.Join(s.Umzug, "projekte"), err.Error())
	}
	altesProgrammEntfernen(s.Umzug, s.Ordner)
	if da {
		return true, texte.T("Deine Projekte sind mit umgezogen")
	}
	return true, ""
}

func projekteVerschieben(von, nach string) error {
	info, err := os.Lstat(von)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	} else if err != nil {
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 { // Projekte woanders: Der Verweis zieht um, mit vollem Pfad
		echt, err := filepath.EvalSymlinks(von)
		if err != nil {
			return err
		}
		if projekteIn(filepath.Dir(nach)) {
			return errors.New("dort liegen schon Projekte")
		}
		if err := os.Remove(nach); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
		if err := os.Symlink(echt, nach); err != nil {
			return err
		}
		return os.Remove(von)
	}
	if err := os.MkdirAll(nach, 0o755); err != nil {
		return err
	}
	eintraege, err := os.ReadDir(von)
	if err != nil {
		return err
	}
	var rest []string
	for _, e := range eintraege {
		a, b := filepath.Join(von, e.Name()), filepath.Join(nach, e.Name())
		if _, err := os.Lstat(b); err == nil { // gibt es dort schon: nie überschreiben
			if e.IsDir() {
				rest = append(rest, e.Name())
			}
			continue
		}
		if err := umbenennen(a, b); err != nil {
			rest = append(rest, e.Name()+": "+err.Error())
		}
	}
	if len(rest) > 0 {
		return errors.New(strings.Join(rest, ", "))
	}
	return nil
}

// altesProgrammEntfernen löscht im alten Ordner nur, was zu genUt gehört. Bleibt etwas Eigenes übrig, bekommt der Ordner
// einen anderen Namen: Er soll nicht mehr wie die App heißen.
func altesProgrammEntfernen(alt, neu string) {
	namen := map[string]bool{".venv": true, "node_modules": true, ".werkzeuge": true, "start.sh": true, "start.command": true, "config.toml": true,
		"config.toml.bak": true, ".env": true, "genut.egg-info": true, ".DS_Store": true, ".localized": true, "projekte": true}
	if eintraege, err := os.ReadDir(neu); err == nil {
		for _, e := range eintraege {
			namen[e.Name()] = true
		}
	}
	if liesmichVonUns(alt) {
		namen[Liesmich] = true
	}
	if datei(alt, "tests", "conftest.py") && istGenut(alt) { // früher dabei, heute nicht mehr in jeder Ausgabe
		namen["tests"] = true
	}
	eintraege, _ := os.ReadDir(alt)
	for _, e := range eintraege {
		if namen[e.Name()] && e.Name() != "projekte" {
			_ = loeschen(filepath.Join(alt, e.Name()))
		}
	}
	projekte := filepath.Join(alt, "projekte")
	if !projekteIn(alt) { // nur noch Verwaltungsdateien, die es am neuen Ort schon gibt
		for _, n := range []string{"zustand.json", "gruppen.json", ".DS_Store"} {
			_ = os.Remove(filepath.Join(projekte, n))
		}
	}
	_ = os.Remove(projekte)
	if os.Remove(alt) == nil {
		return
	}
	if _, err := os.Lstat(alt + " (" + texte.T("alte Dateien") + ")"); err != nil {
		_ = os.Rename(alt, alt+" ("+texte.T("alte Dateien")+")")
	}
}
