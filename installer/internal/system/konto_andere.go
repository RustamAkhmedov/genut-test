//go:build !linux

package system

// AusFremdemKonto weiß es hier nicht: Unter macOS schützt die Startdatei, unter Windows die verborgene Aufrufzeile.
func AusFremdemKonto(_, _ string) bool { return false }
