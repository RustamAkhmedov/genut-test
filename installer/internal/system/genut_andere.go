//go:build !linux

package system

// GenutOrdner: Windows und macOS nennen den Arbeitsordner anderer Prozesse nicht ohne Weiteres; dort zählen nur die bekannten Orte.
func GenutOrdner() []string { return nil }
