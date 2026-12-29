//go:build !komplett

package mitgebracht

// Eingebettet: Der kleine Installer bringt nichts mit.
func Eingebettet() (*Paket, error) { return nil, nil }
