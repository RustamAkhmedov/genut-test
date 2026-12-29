//go:build komplett

package mitgebracht

import (
	_ "embed"
	"strings"
)

// paket.zip legt nur installer/bauen.py --komplett für die Dauer des Bauens hierher.
//
//go:embed paket.zip
var paket string

// Eingebettet liefert das mitgelieferte genUt.
func Eingebettet() (*Paket, error) { return Oeffnen(strings.NewReader(paket), int64(len(paket))) }
