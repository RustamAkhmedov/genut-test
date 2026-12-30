//go:build !windows

package system

import (
	"errors"
	"io/fs"
	"os"
	"os/user"
	"strconv"
	"syscall"
)

// Ich ist das Konto, dem alles gehören muss (Tests spielen hier ein fremdes ein).
var Ich = os.Geteuid

// NurMeins liefert einen Fehler, wenn der Eintrag einem anderen Konto gehört oder andere ihn ändern dürfen. Fehlt er, ist alles gut.
func NurMeins(pfad string) error {
	info, err := os.Lstat(pfad)
	if errors.Is(err, fs.ErrNotExist) {
		return nil
	} else if err != nil {
		return err
	}
	s, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return nil
	}
	switch {
	case int(s.Uid) != Ich():
		return errors.New(pfad + " gehört einem anderen Konto")
	case info.Mode()&fs.ModeSymlink != 0: // die Rechte eines Links sagen nichts
		return nil
	case info.Mode().Perm()&0o002 != 0, info.Mode().Perm()&0o020 != 0 && !eigeneGruppe(s.Uid, s.Gid):
		return errors.New(pfad + " dürfen auch andere Konten ändern")
	}
	return nil
}

// eigeneGruppe: Ubuntu und andere geben jedem Konto eine gleichnamige Gruppe, dort sind Ordner für die Gruppe schreibbar.
func eigeneGruppe(uid, gid uint32) bool {
	if uid == gid {
		return true
	}
	u, err1 := user.LookupId(strconv.Itoa(int(uid)))
	g, err2 := user.LookupGroupId(strconv.Itoa(int(gid)))
	return err1 == nil && err2 == nil && u.Username == g.Name
}
