//go:build windows

package system

import (
	"errors"
	"os"
	"strings"
	"syscall"
	"unsafe"
)

var (
	besitzAbfrage = syscall.NewLazyDLL("advapi32.dll").NewProc("GetNamedSecurityInfoW")
	freigeben     = syscall.NewLazyDLL("kernel32.dll").NewProc("LocalFree")
)

// NurMeins liefert einen Fehler, wenn der Eintrag einem anderen Konto gehört. Fehlt er oder kennt das Laufwerk keine Besitzer
// (FAT, manche Netzlaufwerke), ist alles gut.
func NurMeins(pfad string) error {
	if _, err := os.Lstat(pfad); err != nil {
		return nil
	}
	besitzer, err := besitzerVon(pfad)
	if err != nil || besitzer == "" {
		return nil
	}
	token, err := syscall.OpenCurrentProcessToken()
	if err != nil {
		return nil
	}
	defer token.Close()
	ich, err := token.GetTokenUser()
	if err != nil {
		return nil
	}
	meine, err := ich.User.Sid.String()
	if err != nil || fremderBesitzer(besitzer, meine) {
		return errors.New(pfad + " gehört einem anderen Konto")
	}
	return nil
}

// fremderBesitzer: Was mit Verwaltungsrechten angelegt wurde, gehört der Gruppe Administratoren oder dem System. Alles andere
// als ein Benutzerkonto (S-1-5-21-…, S-1-12-1-…) sagt nichts, zum Beispiel auf einem Netzlaufwerk.
func fremderBesitzer(besitzer, ich string) bool {
	return besitzer != ich && (strings.HasPrefix(besitzer, "S-1-5-21-") || strings.HasPrefix(besitzer, "S-1-12-1-"))
}

func besitzerVon(pfad string) (string, error) {
	p, err := syscall.UTF16PtrFromString(pfad)
	if err != nil {
		return "", err
	}
	var sid *syscall.SID
	var beschreibung syscall.Handle
	const datei, besitzer = 1, 1 // SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION
	r, _, _ := besitzAbfrage.Call(uintptr(unsafe.Pointer(p)), datei, besitzer, uintptr(unsafe.Pointer(&sid)), 0, 0, 0, uintptr(unsafe.Pointer(&beschreibung)))
	if r != 0 {
		return "", syscall.Errno(r)
	}
	defer freigeben.Call(uintptr(beschreibung))
	if sid == nil {
		return "", nil
	}
	return sid.String()
}
