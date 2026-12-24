package installation

import (
	"crypto/sha256"
	"errors"
	"fmt"
	"io/fs"
	"net"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"

	"genut/installer/internal/fehler"
)

const pyproject = "[project]\nname = \"genut\"\nversion = \"%s\"\n"

func schreiben(t *testing.T, ordner string, dateien map[string]string) {
	t.Helper()
	for name, text := range dateien {
		p := filepath.Join(ordner, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(text), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

// summen: Pfad → Prüfsumme bzw. Linkziel für den ganzen Ordner.
func summen(t *testing.T, ordner string) map[string]string {
	t.Helper()
	erg := map[string]string{}
	err := filepath.WalkDir(ordner, func(p string, e fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		rel, _ := filepath.Rel(ordner, p)
		rel = filepath.ToSlash(rel)
		switch {
		case e.Type()&fs.ModeSymlink != 0:
			erg[rel], _ = os.Readlink(p)
		case e.IsDir():
			erg[rel] = "ordner"
		default:
			b, err := os.ReadFile(p)
			if err != nil {
				return err
			}
			erg[rel] = fmt.Sprintf("%x", sha256.Sum256(b))
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return erg
}

var persoenlich = map[string]string{
	"projekte/mathe/dokument.json": "{}", "projekte/zustand.json": "z", "projekte/faecher.json": "f", ".env": "GEMINI_API_KEY=marker",
	"config.toml": "meins", "config.toml.bak": "vorher", ".werkzeuge/fenster/pfad.txt": "p", ".venv/bin/python": "py",
	"node_modules/a/b.js": "n", "versionen/AKTIV": "genut", "eigene-notizen.txt": "nicht vom Zip",
}

func altbau(t *testing.T) string {
	ziel := filepath.Join(t.TempDir(), "Lea Müller", "genUt")
	schreiben(t, ziel, persoenlich)
	schreiben(t, ziel, map[string]string{"pyproject.toml": fmt.Sprintf(pyproject, "0.4.0"), "genut/__main__.py": "alt", "setup.sh": "alt", "setup.ps1": "alt",
		"genut/funktionen/alt_modul/__init__.py": "NAME = 'alt'", "ui/app.js": "alt", "versionen/genut.toml": "alt"})
	return ziel
}

var neueDateien = map[string]string{
	"pyproject.toml": fmt.Sprintf(pyproject, "0.5.0"), "genut/__main__.py": "neu", "setup.sh": "neu", "setup.ps1": "neu", "ui/app.js": "neu",
	"versionen/genut.toml": "neu", "config.toml": "vorlage", "docs/index.html": "neu", "installer-schutz.txt": "# Kommentar\r\nui/eigenes.css\n../../böse\n/etc\n",
}

func beginnen(t *testing.T, ziel string) *Vorgang {
	t.Helper()
	s, err := Pruefen(ziel)
	if err != nil {
		t.Fatal(err)
	}
	v, err := Beginnen(s, "0.5.0")
	if err != nil {
		t.Fatal(err)
	}
	schreiben(t, v.Neu(), neueDateien)
	return v
}

func ohneReste(t *testing.T, ziel string) {
	t.Helper()
	if _, err := os.Lstat(arbeitsordner(ziel)); !errors.Is(err, os.ErrNotExist) {
		t.Error("Arbeitsordner liegt noch da")
	}
	if datei(ziel, Marker) {
		t.Error("Marker liegt noch im Ziel")
	}
}

func TestUpdateLaesstAllesPersoenliche(t *testing.T) {
	ziel := altbau(t)
	schreiben(t, ziel, map[string]string{"ui/eigenes.css": "meins"}) // durch installer-schutz.txt geschützt
	vorher := summen(t, ziel)
	s, err := Pruefen(ziel)
	if err != nil || !s.Installation || s.Version != "0.4.0" {
		t.Fatalf("%+v %v", s, err)
	}
	v := beginnen(t, ziel)
	if err := v.Einsetzen(); err != nil {
		t.Fatal(err)
	}
	if err := v.Abschliessen(); err != nil {
		t.Fatal(err)
	}
	nachher := summen(t, ziel)
	for name := range persoenlich {
		if vorher[name] != nachher[name] {
			t.Errorf("%s verändert", name)
		}
	}
	if vorher["ui/eigenes.css"] != nachher["ui/eigenes.css"] {
		t.Error("Schutz aus installer-schutz.txt fehlt")
	}
	if _, da := nachher["genut/funktionen/alt_modul"]; da {
		t.Error("gestrichenes Modul ist noch da")
	}
	if b, _ := os.ReadFile(filepath.Join(ziel, "genut", "__main__.py")); string(b) != "neu" {
		t.Error("Programm nicht ersetzt")
	}
	if _, da := nachher["docs/index.html"]; !da {
		t.Error("neuer Ordner fehlt")
	}
	ohneReste(t, ziel)
}

func TestZurueckNachFehlerImSetup(t *testing.T) {
	ziel := altbau(t)
	vorher := summen(t, ziel)
	v := beginnen(t, ziel)
	if err := v.Einsetzen(); err != nil {
		t.Fatal(err)
	}
	if err := v.Zurueck(); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(vorher, summen(t, ziel)) {
		t.Error("alter Stand ist nicht wieder da")
	}
	ohneReste(t, ziel)
}

// Ein Absturz nach jedem einzelnen Umbenennen, auch während des Rückwegs: Der nächste Start stellt den alten Stand her.
func TestAbsturzAnJederStelle(t *testing.T) {
	defer func() { rename = os.Rename }()
	stellen := 0
	for n := 1; n < 200; n++ {
		ziel := altbau(t)
		vorher := summen(t, ziel)
		v := beginnen(t, ziel)
		zaehler, abgestuerzt := 0, false
		rename = func(a, b string) error {
			if zaehler++; zaehler == n {
				panic("Absturz")
			}
			return os.Rename(a, b)
		}
		func() {
			defer func() {
				if recover() != nil {
					abgestuerzt = true
				}
			}()
			if err := v.Einsetzen(); err != nil {
				t.Fatal(err)
			}
			if err := v.Zurueck(); err != nil {
				t.Fatal(err)
			}
		}()
		rename = os.Rename
		if err := Aufraeumen(ziel); err != nil {
			t.Fatalf("Stelle %d: %v", n, err)
		}
		if !reflect.DeepEqual(vorher, summen(t, ziel)) {
			t.Fatalf("Stelle %d: alter Stand ist nicht wieder da", n)
		}
		ohneReste(t, ziel)
		if !abgestuerzt {
			break
		}
		stellen++
	}
	if stellen < 20 {
		t.Fatalf("nur %d Stellen geprüft", stellen)
	}
}

// Lässt sich eine Datei nicht ersetzen (Windows: noch offen), stellt Einsetzen den alten Stand selbst wieder her.
func TestDateiFestgehalten(t *testing.T) {
	alt := Geduld
	Geduld = 0
	defer func() { rename, Geduld = os.Rename, alt }()
	for n := 1; n <= 10; n++ {
		ziel := altbau(t)
		vorher := summen(t, ziel)
		v := beginnen(t, ziel)
		zaehler := 0
		rename = func(a, b string) error {
			if zaehler++; zaehler == n {
				return errors.New("Zugriff verweigert")
			}
			return os.Rename(a, b)
		}
		err := v.Einsetzen()
		rename = os.Rename
		if fehler.Code(err) != "E_DATEI" {
			t.Fatalf("Stelle %d: %v", n, err)
		}
		if !reflect.DeepEqual(vorher, summen(t, ziel)) {
			t.Fatalf("Stelle %d: alter Stand ist nicht wieder da", n)
		}
		ohneReste(t, ziel)
	}
}

func TestNeuinstallation(t *testing.T) {
	for _, art := range []string{"fehlt", "leer", "nur desktop.ini"} {
		ziel := filepath.Join(t.TempDir(), "neu hier", "genUt")
		if art != "fehlt" {
			_ = os.MkdirAll(ziel, 0o755)
		}
		if art == "nur desktop.ini" {
			schreiben(t, ziel, map[string]string{"desktop.ini": "x"})
		}
		// abgebrochen: alles Eigene verschwindet, auch was das Setup angelegt hat
		v := beginnen(t, ziel)
		if err := v.Einsetzen(); err != nil {
			t.Fatal(art, err)
		}
		schreiben(t, ziel, map[string]string{".venv/x": "1", ".env": "KEY", "projekte/zustand.json": "{}"})
		if err := Aufraeumen(ziel); err != nil { // wie nach einem Absturz
			t.Fatal(art, err)
		}
		eintraege, err := os.ReadDir(ziel)
		if art == "fehlt" && !errors.Is(err, os.ErrNotExist) || art == "leer" && len(eintraege) != 0 || art == "nur desktop.ini" && len(eintraege) != 1 {
			t.Errorf("%s: Rest %v %v", art, eintraege, err)
		}
		ohneReste(t, ziel)
		// zweiter Versuch gelingt und nimmt die Vorlage config.toml
		v = beginnen(t, ziel)
		if err := errors.Join(v.Einsetzen(), v.Abschliessen()); err != nil {
			t.Fatal(art, err)
		}
		if b, _ := os.ReadFile(filepath.Join(ziel, "config.toml")); string(b) != "vorlage" {
			t.Error(art, "config.toml fehlt")
		}
		ohneReste(t, ziel)
	}
}

func TestUnfertigeInstallationMitProjektenBleibt(t *testing.T) {
	ziel := filepath.Join(t.TempDir(), "genUt")
	v := beginnen(t, ziel)
	if err := v.Einsetzen(); err != nil {
		t.Fatal(err)
	}
	schreiben(t, ziel, map[string]string{"projekte/bio/dokument.json": "{}"})
	if err := Aufraeumen(ziel); err != nil {
		t.Fatal(err)
	}
	if !datei(ziel, "projekte", "bio", "dokument.json") || !datei(ziel, "setup.sh") {
		t.Error("Projekte gelöscht")
	}
	ohneReste(t, ziel)
}

// Ein Virenscanner beendet den Installer mitten im Einrichten (2026-12-24): Der nächste Start macht weiter.
func TestUnterbrochenesEinrichtenBleibt(t *testing.T) {
	ziel := filepath.Join(t.TempDir(), "genUt")
	bisEinrichten := func() *Vorgang {
		v := beginnen(t, ziel)
		if err := errors.Join(v.Einsetzen(), v.Behalten()); err != nil {
			t.Fatal(err)
		}
		schreiben(t, ziel, map[string]string{".venv/x": "1"})
		return v
	}
	// bewusst abgebrochen: alles weg
	if err := bisEinrichten().Zurueck(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(ziel); !errors.Is(err, os.ErrNotExist) {
		t.Error("Abbrechen lässt etwas liegen", err)
	}
	// abgeschossen
	bisEinrichten()
	if err := Aufraeumen(ziel); err != nil {
		t.Fatal(err)
	}
	s, err := Pruefen(ziel)
	if err != nil || !s.Installation || !s.Unfertig || !datei(ziel, ".venv", "x") || !datei(ziel, "setup.sh") {
		t.Errorf("%+v %v", s, err)
	}
	ohneReste(t, ziel)
	schreiben(t, ziel, map[string]string{"start.sh": "x"}) // selbst mit setup.sh fertig gemacht
	if s, _ := Pruefen(ziel); s.Unfertig {
		t.Error("fertig, aber als unfertig gemeldet")
	}
	_ = os.Remove(filepath.Join(ziel, "start.sh"))
	Eingerichtet(ziel)
	if s, _ := Pruefen(ziel); s.Unfertig || !s.Installation {
		t.Errorf("%+v", s)
	}
}

func TestReste(t *testing.T) {
	// Vermerk unlesbar, aber alter Stand vorhanden: nichts anrühren
	ziel := altbau(t)
	schreiben(t, arbeitsordner(ziel), map[string]string{Marker: "{kaputt", "alt/ui/app.js": "einziger Stand"})
	if err := Aufraeumen(ziel); fehler.Code(err) != "E_REST" || !datei(arbeitsordner(ziel), "alt", "ui", "app.js") {
		t.Error(err)
	}
	// nur ein halber Download: weg damit
	ziel = altbau(t)
	schreiben(t, arbeitsordner(ziel), map[string]string{"genut.zip": "halb"})
	if err := Aufraeumen(ziel); err != nil {
		t.Error(err)
	}
	ohneReste(t, ziel)
}

func TestZipOhneMerkmale(t *testing.T) {
	ziel := altbau(t)
	vorher := summen(t, ziel)
	v := beginnen(t, ziel)
	_ = os.Remove(filepath.Join(v.Neu(), "pyproject.toml"))
	if err := v.Einsetzen(); fehler.Code(err) != "E_ZIP" || !reflect.DeepEqual(vorher, summen(t, ziel)) {
		t.Fatal(err)
	}
}

func TestPruefen(t *testing.T) {
	fremd := t.TempDir()
	schreiben(t, fremd, map[string]string{"urlaub.jpg": "x"})
	gitOrdner := altbau(t)
	schreiben(t, gitOrdner, map[string]string{".git/HEAD": "x"})
	schule := altbau(t)
	schreiben(t, schule, map[string]string{"versionen/AKTIV": "schule\n"})
	eineDatei := filepath.Join(fremd, "urlaub.jpg")
	halb := t.TempDir() // Name stimmt, aber kein genUt-Programm
	schreiben(t, halb, map[string]string{"pyproject.toml": fmt.Sprintf(pyproject, "1.0")})
	for ordner, code := range map[string]string{fremd: "E_ZIEL", gitOrdner: "E_GIT", schule: "E_ZIEL", eineDatei: "E_ZIEL", halb: "E_ZIEL",
		"relativ/genUt": "E_PFAD", "": "E_PFAD", filepath.VolumeName(fremd) + string(filepath.Separator): "E_PFAD"} {
		if _, err := Pruefen(ordner); fehler.Code(err) != code {
			t.Errorf("%q: %v statt %s", ordner, err, code)
		}
	}
	s, err := Pruefen(filepath.Join(fremd, "OneDrive - Schule", "genUt"))
	if err != nil || s.Warnung == "" || s.Installation {
		t.Errorf("OneDrive: %+v %v", s, err)
	}
	if _, err := os.Stat(filepath.Join(fremd, "OneDrive - Schule")); err == nil {
		t.Error("Prüfen hat etwas angelegt")
	}
	if runtime.GOOS != "windows" {
		gesperrt := filepath.Join(t.TempDir(), "gesperrt")
		_ = os.Mkdir(gesperrt, 0o500)
		if _, err := Pruefen(filepath.Join(gesperrt, "genUt")); fehler.Code(err) != "E_SCHREIBEN" {
			t.Errorf("gesperrt: %v", err)
		}
	}
}

func TestVersionAusManifest(t *testing.T) {
	ziel := altbau(t)
	schreiben(t, ziel, map[string]string{".werkzeuge/installation.tsv": "# Kopf\nformat\t1\nversion\t0.4.2\r\neintrag\tordner\tgenut\t.\n"})
	if s, err := Pruefen(ziel); err != nil || s.Version != "0.4.2" {
		t.Fatalf("%+v %v", s, err)
	}
}

func TestLaeuft(t *testing.T) {
	ziel := altbau(t)
	if Laeuft(ziel) {
		t.Error("ohne PID-Datei")
	}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := l.Addr().(*net.TCPAddr).Port
	pid := func(text string) { schreiben(t, ziel, map[string]string{".werkzeuge/server.pid": text}) }
	if pid(fmt.Sprintf("%d %d\n", os.Getpid(), port)); !Laeuft(ziel) {
		t.Error("läuft nicht erkannt")
	}
	if pid(fmt.Sprintf("%d %d\n", 1<<30, port)); Laeuft(ziel) {
		t.Error("toter Prozess")
	}
	l.Close()
	if pid(fmt.Sprintf("%d %d\n", os.Getpid(), port)); Laeuft(ziel) {
		t.Error("Port zu")
	}
	if pid("kaputt"); Laeuft(ziel) {
		t.Error("kaputte Datei")
	}
}

func TestSchutzlisteImRepo(t *testing.T) {
	text, err := os.ReadFile(filepath.Join("..", "..", "..", "installer-schutz.txt"))
	if err != nil {
		t.Fatal(err)
	}
	for _, p := range geschuetzt {
		if !strings.Contains("\n"+strings.ReplaceAll(string(text), "\r", ""), "\n"+p+"\n") {
			t.Errorf("%s fehlt in installer-schutz.txt", p)
		}
	}
}

func TestNeuinstallationNebenBehaltenenProjekten(t *testing.T) {
	behalten := map[string]string{"projekte/mathe/projekt.json": "{}", "projekte/zustand.json": "z"}
	mitLiesmich := map[string]string{"projekte/mathe/projekt.json": "{}", "projekte/zustand.json": "z", Liesmich: liesmichMerkmal + "\ngenUt wurde entfernt.\n"}
	for name, bestand := range map[string]map[string]string{"mit LIESMICH": mitLiesmich, "ohne LIESMICH": behalten} {
		for _, klappt := range []bool{true, false} {
			t.Run(fmt.Sprintf("%s, klappt=%v", name, klappt), func(t *testing.T) {
				ziel := filepath.Join(t.TempDir(), "genUt")
				schreiben(t, ziel, bestand)
				vorher := summen(t, ziel)
				s, err := Pruefen(ziel)
				if err != nil || s.Installation || !s.Projekte || s.Warnung == "" {
					t.Fatalf("%+v %v", s, err)
				}
				v := beginnen(t, ziel)
				if err := v.Einsetzen(); err != nil {
					t.Fatal(err)
				}
				if klappt {
					err = v.Abschliessen()
				} else {
					err = v.Zurueck()
				}
				if err != nil {
					t.Fatal(err)
				}
				nachher := summen(t, ziel)
				for n := range behalten {
					if vorher[n] != nachher[n] {
						t.Errorf("%s verändert", n)
					}
				}
				if klappt {
					if !istGenut(ziel) || datei(ziel, Liesmich) {
						t.Error("genUt fehlt oder LIESMICH.txt ist noch da")
					}
				} else if fmt.Sprint(vorher) != fmt.Sprint(nachher) {
					t.Errorf("nach dem Abbruch anders: %v statt %v", nachher, vorher)
				}
				ohneReste(t, ziel)
			})
		}
	}
}

func TestFremderOrdnerMitProjektenBleibtGesperrt(t *testing.T) {
	for name, bestand := range map[string]map[string]string{
		"fremde projekte":    {"projekte/garten/plan.txt": "x"},
		"noch etwas anderes": {"projekte/mathe/projekt.json": "{}", "brief.txt": "x"},
		"fremdes LIESMICH":   {"projekte/mathe/projekt.json": "{}", Liesmich: "Hallo"},
	} {
		ziel := filepath.Join(t.TempDir(), "x")
		schreiben(t, ziel, bestand)
		if s, err := Pruefen(ziel); err == nil {
			t.Errorf("%s: %+v", name, s)
		}
	}
}
