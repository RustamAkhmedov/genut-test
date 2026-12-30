// Package installation prüft den Zielordner und tauscht Programmdateien aus, ohne je Projekte, Schlüssel oder
// Einstellungen anzufassen (Feature 015 T011, research R3, FR-004/FR-008).
package installation

import (
	"bufio"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"time"

	"genut/installer/internal/fehler"
	"genut/installer/internal/system"
	"genut/installer/internal/texte"
)

const (
	// Arbeitsordner neben dem Ziel: gleiche Platte, damit Umbenennen reicht.
	Arbeitsordner = ".genut-installer-temp"
	// Marker im Arbeitsordner und (bei einer Neuinstallation) im Ziel, solange etwas halb fertig ist.
	Marker = ".installation-laeuft"
	// MinPlatz: .venv und Node.js brauchen rund 500 MB, beim Aktualisieren liegt die alte .venv solange daneben.
	MinPlatz = uint64(1000 << 20)
)

// geschuetzt ist der Mindeststand der Schutzliste; `installer-schutz.txt` im Zip kann nur ergänzen.
var geschuetzt = []string{"projekte", ".env", "config.toml", "config.toml.bak", ".werkzeuge", ".venv", "node_modules", "versionen/AKTIV"}

// belanglos: legt das System selbst an, ein Ordner mit nur solchen Dateien gilt als leer.
var belanglos = map[string]bool{".ds_store": true, "desktop.ini": true, "thumbs.db": true, ".directory": true, ".localized": true}

// Stand beschreibt den Zielordner.
type Stand struct {
	Ordner       string
	Installation bool   // hier liegt schon genUt
	Version      string // dessen Version
	Unfertig     bool   // sie wurde nie fertig eingerichtet
	Projekte     bool   // hier liegen nur noch die beim Entfernen behaltenen Projekte
	Warnung      string // erlaubt, aber heikel (OneDrive, Netzlaufwerk)
	Umzug        string // macOS: genUt-Ordner von früher neben der App; seine Projekte ziehen nach dem Einrichten um
	Zieht        bool   // er enthält ein ganzes genUt, das durch dieses ersetzt wird
}

// Saeubern macht aus der Eingabe einen vollen Pfad („~/…“ erlaubt).
func Saeubern(eingabe string) (string, error) {
	p := strings.Trim(strings.TrimSpace(eingabe), `"`)
	if p == "~" || strings.HasPrefix(p, "~/") || strings.HasPrefix(p, `~\`) {
		heim, err := os.UserHomeDir()
		if err != nil {
			return "", fehler.Neu("E_PFAD", err)
		}
		p = filepath.Join(heim, p[1:])
	}
	if !filepath.IsAbs(p) || strings.ContainsAny(p, "\x00\r\n\t") {
		return "", fehler.Neu("E_PFAD", fmt.Errorf("kein voller Pfad: %q", p))
	}
	p = filepath.Clean(p)
	if filepath.Dir(p) == p {
		return "", fehler.Neu("E_PFAD", errors.New("Wurzel des Laufwerks"))
	}
	if standard, err := system.Standardordner(); err == nil && p == strings.TrimSuffix(standard, ".app") {
		p = standard // macOS: der Ordner früherer Versionen; genUt steckt jetzt in der App daneben
	}
	return Innen(p), nil
}

// Pruefen beurteilt den Ordner, ohne etwas zu ändern (FR-004).
func Pruefen(ziel string) (Stand, error) {
	ziel, err := Saeubern(ziel)
	if err != nil {
		return Stand{}, err
	}
	s := Stand{Ordner: ziel, Warnung: warnung(ziel)}
	if system.Root() {
		return s, fehler.Neu("E_ROOT", nil)
	}
	info, err := os.Stat(ziel)
	switch {
	case errors.Is(err, os.ErrNotExist):
	case err != nil:
		return s, fehler.Neu("E_SCHREIBEN", err)
	case !info.IsDir():
		return s, fehler.Neu("E_ZIEL", errors.New("ist eine Datei"))
	default:
		if err := nurMeins(ziel); err != nil {
			return s, err
		}
		if _, err := os.Lstat(filepath.Join(ziel, ".git")); err == nil {
			return s, fehler.Neu("E_GIT", nil)
		}
		if istGenut(ziel) {
			if schulversion(ziel) {
				return s, fehler.Neu("E_ZIEL", errors.New("Schul-Version"))
			}
			s.Installation, s.Version, s.Unfertig = true, version(ziel), istUnfertig(ziel)
		} else if leer, err := istLeer(ziel); err != nil {
			return s, fehler.Neu("E_SCHREIBEN", err)
		} else if !leer {
			hinweis := ""
			switch {
			case nurProjekte(ziel):
				s.Projekte = true
				hinweis = texte.T("Hier liegen noch deine Projekte von früher. Sie bleiben und sind nach der Installation wieder da.")
			case liesmichVonUns(ziel):
				hinweis = texte.T("Hier liegen noch eigene Dateien von dir. Sie bleiben, genUt kommt dazu.")
			default:
				return s, fehler.Neu("E_ZIEL", nil)
			}
			s.Warnung = strings.TrimSpace(hinweis + " " + s.Warnung)
		}
	}
	umzugPruefen(&s)
	if err := schreibbar(vorhanden(filepath.Dir(ziel))); err != nil {
		return s, fehler.Neu("E_SCHREIBEN", err)
	}
	if info != nil {
		if err := schreibbar(ziel); err != nil {
			return s, fehler.Neu("E_SCHREIBEN", err)
		}
	}
	return s, nil
}

// nurMeins lehnt einen vorhandenen Ordner ab, den ein anderes Konto angelegt hat oder ändern darf (E_FREMD): Der Installer führt
// daraus Programme aus, zum Beispiel die Python-Umgebung beim Aktualisieren.
func nurMeins(ziel string) error {
	orte := []string{ziel}
	if echt, err := filepath.EvalSymlinks(ziel); err == nil {
		orte = append(orte, echt)
	}
	if p := Paket(ziel); p != "" {
		orte = append(orte, p, filepath.Join(p, "Contents"), filepath.Join(p, "Contents", "Resources"), filepath.Join(p, "Contents", "MacOS"))
	}
	for _, n := range []string{"genut", "setup.sh", "setup.ps1", ".venv", ".venv/bin", ".venv/bin/python", ".venv/Scripts", ".werkzeuge", ".werkzeuge/node", mitgebracht} {
		orte = append(orte, filepath.Join(ziel, filepath.FromSlash(n)))
	}
	for _, o := range orte {
		if err := system.NurMeins(o); err != nil {
			return fehler.Neu("E_FREMD", err)
		}
	}
	return nil
}

// istUnfertig: Der Vermerk des Installers liegt noch da und das Setup kam nie bis zum Startbefehl. Hat jemand das Setup danach
// selbst zu Ende gebracht (setup.bat), ist die Installation trotz Vermerk fertig.
func istUnfertig(ziel string) bool {
	return datei(ziel, ".werkzeuge", "installer-unfertig") && !datei(ziel, "start.sh") && !datei(ziel, "start.bat")
}

// PlatzPruefen vor dem Herunterladen.
func PlatzPruefen(ziel string) error {
	frei, err := system.FreierPlatz(vorhanden(ziel))
	if err == nil && frei < MinPlatz {
		return fehler.Neu("E_PLATZ", fmt.Errorf("%d MB frei", frei>>20))
	}
	return nil // lässt sich der Platz nicht bestimmen, hält das niemanden auf
}

func vorhanden(ordner string) string {
	for {
		if _, err := os.Stat(ordner); err == nil || filepath.Dir(ordner) == ordner {
			return ordner
		}
		ordner = filepath.Dir(ordner)
	}
}

func schreibbar(ordner string) error {
	f, err := os.CreateTemp(ordner, ".genut-probe-*")
	if err != nil {
		return err
	}
	f.Close()
	return os.Remove(f.Name())
}

func istLeer(ordner string) (bool, error) {
	eintraege, err := os.ReadDir(ordner)
	if err != nil {
		return false, err
	}
	for _, e := range eintraege {
		if !belanglos[strings.ToLower(e.Name())] {
			return false, nil
		}
	}
	return true, nil
}

// Liesmich legt die Deinstallation (011) neben behaltene Projekte; die erste Zeile ist ihr Merkmal.
const (
	Liesmich        = "LIESMICH.txt"
	liesmichMerkmal = "genut-deinstalliert"
)

func liesmichVonUns(ordner string) bool {
	text, err := os.ReadFile(filepath.Join(ordner, Liesmich))
	return err == nil && strings.HasPrefix(strings.TrimPrefix(string(text), "\ufeff"), liesmichMerkmal)
}

// nurProjekte: Vom letzten genUt sind nur die behaltenen Projekte übrig. Dann gehört der Ordner genUt, auch ohne Programm.
// Mit dem LIESMICH der Deinstallation dürfen eigene Dateien daneben liegen, die sie übrig gelassen hat.
func nurProjekte(ordner string) bool {
	eintraege, err := os.ReadDir(ordner)
	if err != nil {
		return false
	}
	da, vonUns := false, liesmichVonUns(ordner)
	for _, e := range eintraege {
		switch {
		case belanglos[strings.ToLower(e.Name())]:
		case e.Name() == "projekte" && e.IsDir():
			da = true
		case !vonUns:
			return false
		}
	}
	if !da || vonUns {
		return da
	}
	treffer, _ := os.ReadDir(filepath.Join(ordner, "projekte"))
	for _, e := range treffer {
		if datei(ordner, "projekte", e.Name(), "projekt.json") {
			return true
		}
	}
	return false
}

func datei(teile ...string) bool {
	s, err := os.Stat(filepath.Join(teile...))
	return err == nil && s.Mode().IsRegular()
}

var (
	nameZeile    = regexp.MustCompile(`(?m)^\s*name\s*=\s*"genut"\s*$`)
	versionZeile = regexp.MustCompile(`(?m)^\s*version\s*=\s*"([0-9A-Za-z.+-]+)"\s*$`)
)

// istGenut: Merkmal aus 011, gilt auch für Zip-Installationen ohne Manifest.
func istGenut(ordner string) bool {
	text, err := os.ReadFile(filepath.Join(ordner, "pyproject.toml"))
	return err == nil && nameZeile.Match(text) && datei(ordner, "genut", "__main__.py") &&
		(datei(ordner, "setup.sh") || datei(ordner, "setup.ps1"))
}

func schulversion(ordner string) bool {
	text, _ := os.ReadFile(filepath.Join(ordner, "versionen", "AKTIV"))
	_, err := os.Stat(filepath.Join(ordner, "genut", "schule"))
	return err == nil || strings.TrimSpace(string(text)) == "schule"
}

func version(ordner string) string {
	if f, err := os.Open(filepath.Join(ordner, ".werkzeuge", "installation.tsv")); err == nil {
		defer f.Close()
		for s := bufio.NewScanner(f); s.Scan(); {
			if wert, ok := strings.CutPrefix(strings.TrimRight(s.Text(), "\r"), "version\t"); ok && wert != "" && wert != "unbekannt" {
				return wert
			}
		}
	}
	text, _ := os.ReadFile(filepath.Join(ordner, "pyproject.toml"))
	if m := versionZeile.FindSubmatch(text); m != nil {
		return string(m[1])
	}
	return ""
}

func warnung(ziel string) string {
	klein := strings.ToLower(filepath.ToSlash(ziel))
	switch {
	case strings.HasPrefix(ziel, `\\`):
		return "Das ist ein Netzlaufwerk. genUt läuft dort oft langsam oder gar nicht."
	case strings.Contains(klein, "/onedrive"), strings.Contains(klein, "/dropbox"), strings.Contains(klein, "/mobile documents/"),
		strings.Contains(klein, "/google drive"):
		return "Dieser Ordner wird mit einer Cloud abgeglichen. Das kann genUt stören; besser ist ein Ordner außerhalb."
	}
	return ""
}

// Laeuft prüft die PID-Datei aus 011: Der Prozess lebt und sein Port antwortet.
func Laeuft(ziel string) bool {
	text, err := os.ReadFile(filepath.Join(ziel, ".werkzeuge", "server.pid"))
	if err != nil {
		return false
	}
	teile := strings.Fields(string(text))
	if len(teile) < 2 {
		return false
	}
	pid, err1 := strconv.Atoi(teile[0])
	port, err2 := strconv.Atoi(teile[1])
	if err1 != nil || err2 != nil || port < 1 || port > 65535 || !system.ProzessLebt(pid) {
		return false
	}
	v, err := net.DialTimeout("tcp", net.JoinHostPort("127.0.0.1", strconv.Itoa(port)), time.Second)
	if err != nil {
		return false
	}
	v.Close()
	return true
}

// Startbefehl: das App-Fenster aus 013 mit demselben Befehl wie die Einträge im System (FR-006).
func Startbefehl(ziel string) []string {
	ziel = Innen(ziel)
	if runtime.GOOS == "windows" {
		return []string{filepath.Join(ziel, ".venv", "Scripts", "pythonw.exe"), "-X", "utf8", "-m", "genut", "fenster"}
	}
	return []string{filepath.Join(ziel, ".venv", "bin", "python"), "-m", "genut", "fenster"}
}
