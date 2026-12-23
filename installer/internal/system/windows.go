//go:build windows

package system

import (
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"syscall"
	"unsafe"
)

const (
	ohneFenster = 0x08000000 // CREATE_NO_WINDOW
	losgeloest  = 0x00000008 // DETACHED_PROCESS
	neueGruppe  = 0x00000200 // CREATE_NEW_PROCESS_GROUP
	nurAuskunft = 0x1000     // PROCESS_QUERY_LIMITED_INFORMATION
	laeuftNoch  = 259        // STILL_ACTIVE
	keineRechte = syscall.Errno(5)
)

var platzAbfrage = syscall.NewLazyDLL("kernel32.dll").NewProc("GetDiskFreeSpaceExW")

// Root: Unter Windows verweigert der Installer nichts (FR-004 gilt für macOS/Linux).
func Root() bool { return false }

// FreierPlatz in Bytes für dieses Konto auf der Platte dieses vorhandenen Ordners.
func FreierPlatz(ordner string) (uint64, error) {
	p, err := syscall.UTF16PtrFromString(ordner)
	if err != nil {
		return 0, err
	}
	var frei uint64
	r, _, fehler := platzAbfrage.Call(uintptr(unsafe.Pointer(p)), uintptr(unsafe.Pointer(&frei)), 0, 0)
	if r == 0 {
		return 0, fehler
	}
	return frei, nil
}

// ProzessLebt prüft über den Exit-Code, ob es den Prozess noch gibt.
func ProzessLebt(pid int) bool {
	if pid <= 0 {
		return false
	}
	h, err := syscall.OpenProcess(nurAuskunft, false, uint32(pid))
	if err != nil {
		return err == keineRechte
	}
	defer syscall.CloseHandle(h)
	var code uint32
	return syscall.GetExitCodeProcess(h, &code) == nil && code == laeuftNoch
}

// OhneKonsole: kein sichtbares Konsolenfenster (research R9). Nie HideWindow: Das versteckt auch die Fenster von Programmen
// mit Oberfläche, und damit startete der Browser des Installers bis 0.4.3 unsichtbar.
func OhneKonsole(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: ohneFenster}
}

// EigeneGruppe: taskkill /T findet die Kinder über den Prozessbaum, hier reicht „ohne Konsole“.
func EigeneGruppe(cmd *exec.Cmd) { OhneKonsole(cmd) }

func losloesen(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: losgeloest | neueGruppe}
}

// BaumBeenden beendet einen Prozess samt Kindern; sanft gibt es für Programme ohne Fenster nicht.
func BaumBeenden(p *os.Process, _ bool) {
	cmd := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "System32", "taskkill.exe"), "/T", "/F", "/PID", strconv.Itoa(p.Pid))
	OhneKonsole(cmd)
	_ = cmd.Run()
	_ = p.Kill()
}

var meldung = syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")

// Melden zeigt einen Fehler, bevor es ein Fenster gibt (das Programm hat keine Konsole).
func Melden(titel, text string) {
	t, err1 := syscall.UTF16PtrFromString(titel)
	x, err2 := syscall.UTF16PtrFromString(text)
	if err1 == nil && err2 == nil {
		meldung.Call(0, uintptr(unsafe.Pointer(x)), uintptr(unsafe.Pointer(t)), 0x30)
	}
}
