//go:build !windows

package system

import (
	"os"
	"os/exec"
	"syscall"
)

// Root meldet, ob der Installer mit Verwaltungsrechten läuft (macOS/Linux, FR-004).
func Root() bool { return os.Geteuid() == 0 }

// FreierPlatz in Bytes auf der Platte dieses vorhandenen Ordners.
func FreierPlatz(ordner string) (uint64, error) {
	var s syscall.Statfs_t
	if err := syscall.Statfs(ordner, &s); err != nil {
		return 0, err
	}
	return uint64(s.Bavail) * uint64(s.Bsize), nil
}

// ProzessLebt: EPERM heißt, es gibt ihn (er gehört jemand anderem).
func ProzessLebt(pid int) bool {
	if pid <= 0 {
		return false
	}
	err := syscall.Kill(pid, 0)
	return err == nil || err == syscall.EPERM
}

// OhneKonsole ist nur unter Windows nötig.
func OhneKonsole(*exec.Cmd) {}

// EigeneGruppe: der ganze Prozessbaum lässt sich später mit BaumBeenden beenden.
func EigeneGruppe(cmd *exec.Cmd) { cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true} }

func losloesen(cmd *exec.Cmd) { cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true} }

// BaumBeenden beendet einen mit EigeneGruppe gestarteten Prozess samt Kindern (sanft oder hart).
func BaumBeenden(p *os.Process, hart bool) {
	sig := syscall.SIGTERM
	if hart {
		sig = syscall.SIGKILL
	}
	_ = syscall.Kill(-p.Pid, sig)
}

// Melden zeigt einen Fehler, bevor es ein Fenster gibt.
func Melden(titel, text string) { _, _ = os.Stderr.WriteString(titel + ": " + text + "\n") }
