//go:build windows

package fenster

import (
	"strings"
	"syscall"
	"unsafe"
)

// registry liest „App Paths“ (abweichende Installationsorte).
func registry(exe string) (erg []string) {
	pfad, err := syscall.UTF16PtrFromString(`Software\Microsoft\Windows\CurrentVersion\App Paths\` + exe)
	if err != nil {
		return nil
	}
	for _, wurzel := range []syscall.Handle{syscall.HKEY_CURRENT_USER, syscall.HKEY_LOCAL_MACHINE} {
		var h syscall.Handle
		if syscall.RegOpenKeyEx(wurzel, pfad, 0, syscall.KEY_READ, &h) != nil {
			continue
		}
		var art uint32
		puffer := make([]uint16, 1024)
		groesse := uint32(len(puffer) * 2)
		if syscall.RegQueryValueEx(h, nil, nil, &art, (*byte)(unsafe.Pointer(&puffer[0])), &groesse) == nil && art == syscall.REG_SZ {
			erg = append(erg, strings.Trim(syscall.UTF16ToString(puffer), `"`))
		}
		_ = syscall.RegCloseKey(h)
	}
	return erg
}
