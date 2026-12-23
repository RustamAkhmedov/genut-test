package main

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func legen(t *testing.T, ordner string, dateien map[string]string) {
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

func gibt(teile ...string) bool {
	_, err := os.Lstat(filepath.Join(teile...))
	return err == nil
}

const alterStarter = "#!/bin/bash\ncd \"/alt/genUt\" || exit 1\n"

// altMac baut die Lage von 0.4.6: Ordner genUt und kleine App genUt.app nebeneinander.
func altMac(t *testing.T) (programme, app, alt, innen, daten string) {
	t.Helper()
	if runtime.GOOS == "windows" {
		t.Skip("nur macOS, Regeln hängen am Pfad")
	}
	heim := t.TempDir()
	t.Setenv("HOME", heim)
	programme = filepath.Join(heim, "Applications")
	app, alt = filepath.Join(programme, "genUt.app"), filepath.Join(programme, "genUt")
	innen, daten = filepath.Join(app, "Contents", "Resources", "genut"), filepath.Join(heim, "Library", "Application Support", "genUt")
	legen(t, alt, map[string]string{"pyproject.toml": "[project]\nname = \"genut\"\nversion = \"0.5.0\"\n", "genut/__main__.py": "alt", "setup.sh": "alt",
		"ui/app.js": "alt", "start.command": "alt", ".venv/x": "alt", "node_modules/x": "alt", "versionen/AKTIV": "genut", "config.toml": "meins", ".env": "KEY=1",
		".werkzeuge/installation.tsv": "format\t1\nversion\t0.5.0\n", ".werkzeuge/node/bin/node": "node",
		"projekte/mathe/projekt.json": "mathe", "projekte/mathe/fotos/1.jpg": "foto", "projekte/zustand.json": "alt"})
	legen(t, app, map[string]string{"Contents/MacOS/genut": alterStarter, "Contents/Info.plist": "alt"})
	return
}

func TestPaketNeuUndAktualisieren(t *testing.T) {
	programme, app, alt, innen, daten := altMac(t)
	_, _ = os.RemoveAll(alt), os.RemoveAll(app)
	legen(t, daten, map[string]string{"projekte/bio/projekt.json": "bio", "LIESMICH.txt": "genut-deinstalliert\n"})
	code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.5.0", ""), "--ki-aus")
	if code != 0 || !strings.Contains(aus, "FERTIG "+app+"\n") || !gibt(innen, "genut", "__main__.py") || !gibt(daten, "projekte", "bio", "projekt.json") {
		t.Fatal(code, aus)
	}
	code, aus = start(t, "--ziel", app, "--quelle", miniRelease(t, "0.6.0", ""), "--ki-aus")
	if code != 0 || !strings.Contains(aus, `aktualisieren: `+app+` (alt "0.5.0", neu "0.6.0")`) || !strings.Contains(lesen(t, innen, "pyproject.toml"), "0.6.0") {
		t.Fatal(code, aus)
	}
	if e, _ := os.ReadDir(programme); len(e) != 1 || !gibt(innen, ".werkzeuge", "installer.log") {
		t.Error("mehr als die App:", e)
	}
}

func TestPaketFehlerLaesstNichtsUebrig(t *testing.T) {
	programme, app, alt, _, _ := altMac(t)
	_, _ = os.RemoveAll(alt), os.RemoveAll(app)
	if code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.5.0", "manipuliert")); code != 1 || !strings.Contains(aus, "E_SUMME") {
		t.Error(code, aus)
	}
	if e, _ := os.ReadDir(programme); len(e) != 0 { // eine leere App ließe sich nicht öffnen
		t.Error("Reste:", e)
	}
}

func TestUmzugInDieApp(t *testing.T) {
	programme, app, _, innen, daten := altMac(t)
	code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.6.0", ""), "--ki-aus")
	if code != 0 || !strings.Contains(aus, `aktualisieren: `+app+` (alt "0.5.0", neu "0.6.0")`) {
		t.Fatal(code, aus)
	}
	for name, soll := range map[string]string{"projekte/mathe/projekt.json": "mathe", "projekte/mathe/fotos/1.jpg": "foto", "projekte/zustand.json": "alt",
		"config.toml": "meins", ".env": "KEY=1"} {
		if ist := lesen(t, daten, name); ist != soll {
			t.Errorf("%s: %q", name, ist)
		}
	}
	if lesen(t, innen, "versionen", "AKTIV") != "genut" || lesen(t, innen, ".werkzeuge", "node", "bin", "node") != "node" {
		t.Error("Version oder Node fehlt")
	}
	if e, _ := os.ReadDir(programme); len(e) != 1 || e[0].Name() != "genUt.app" {
		t.Error("nicht nur die App:", e)
	}
	if !strings.Contains(lesen(t, innen, ".werkzeuge", "installer.log"), "Deine Projekte sind mit umgezogen") {
		t.Error("Meldung fehlt")
	}
}

func TestUmzugMitFehlerLaesstAllesWieVorher(t *testing.T) {
	programme, app, alt, innen, daten := altMac(t)
	fehler := filepath.Join(t.TempDir(), "fehler")
	_ = os.WriteFile(fehler, nil, 0o600)
	t.Setenv("GENUT_MINI_FEHLER", fehler)
	if code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.6.0", ""), "--ki-aus"); code != 1 || !strings.Contains(aus, "E_SETUP") {
		t.Fatal(code, aus)
	}
	if gibt(innen) || gibt(daten) || lesen(t, app, "Contents", "MacOS", "genut") != alterStarter {
		t.Error("App nicht wie vorher")
	}
	if lesen(t, alt, "projekte", "mathe", "projekt.json") != "mathe" || lesen(t, alt, ".env") != "KEY=1" || !gibt(alt, ".venv", "x") {
		t.Error("alte Installation verändert")
	}
	if e, _ := os.ReadDir(programme); len(e) != 2 {
		t.Error("Reste:", e)
	}
}

func TestUmzugUeberschreibtNichts(t *testing.T) {
	programme, app, alt, _, daten := altMac(t)
	legen(t, daten, map[string]string{"projekte/mathe/projekt.json": "neuer"})
	legen(t, alt, map[string]string{"projekte/chemie/projekt.json": "chemie"})
	if code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.6.0", ""), "--ki-aus"); code != 0 {
		t.Fatal(code, aus)
	}
	if lesen(t, daten, "projekte", "mathe", "projekt.json") != "neuer" || lesen(t, alt, "projekte", "mathe", "projekt.json") != "mathe" ||
		lesen(t, daten, "projekte", "chemie", "projekt.json") != "chemie" {
		t.Error("gleichnamiges Projekt nicht in Ruhe gelassen")
	}

	// Eigene Dateien im alten Ordner bleiben, er heißt danach nicht mehr wie die App
	_ = os.RemoveAll(filepath.Join(daten, "projekte", "mathe"))
	legen(t, alt, map[string]string{"notizen.txt": "eigen"})
	if code, aus := start(t, "--ziel", app, "--quelle", miniRelease(t, "0.7.0", ""), "--ki-aus"); code != 0 {
		t.Fatal(code, aus)
	}
	if lesen(t, daten, "projekte", "mathe", "projekt.json") != "mathe" || lesen(t, programme, "genUt (alte Dateien)", "notizen.txt") != "eigen" || gibt(alt) {
		t.Error("Rest nicht aufgeräumt")
	}
}
