package system

import (
	"encoding/binary"
	"encoding/hex"
	"net/netip"
	"os"
	"strconv"
	"strings"
)

// AusFremdemKonto: Gehört die Gegenstelle dieser Verbindung auf 127.0.0.1 einem anderen Konto? `von` ist ihre Adresse, `an` die
// eigene. Der Kernel nennt zu jeder Verbindung das Konto; lässt er sich nicht fragen, hält das niemanden auf.
func AusFremdemKonto(von, an string) bool {
	return fremdLaut([]string{"/proc/net/tcp", "/proc/net/tcp6"}, von, an, os.Getuid())
}

func fremdLaut(dateien []string, von, an string, ich int) bool {
	v, err1 := netip.ParseAddrPort(von)
	a, err2 := netip.ParseAddrPort(an)
	if err1 != nil || err2 != nil {
		return true
	}
	lesbar := false
	for i, d := range dateien {
		text, err := os.ReadFile(d)
		if err != nil {
			continue
		}
		lesbar = lesbar || i == 0
		for _, zeile := range strings.Split(string(text), "\n") {
			f := strings.Fields(zeile) // sl local_address rem_address st tx:rx tr:tm retrnsmt uid …
			if len(f) > 7 && f[1] == kernelAdresse(v, i == 1) && f[2] == kernelAdresse(a, i == 1) {
				uid, err := strconv.Atoi(f[7])
				return err != nil || uid != ich
			}
		}
	}
	return lesbar
}

// kernelAdresse schreibt eine IPv4-Adresse wie /proc/net/tcp: 32-Bit-Wörter in der Bytefolge des Rechners.
func kernelAdresse(a netip.AddrPort, v6 bool) string {
	ip := a.Addr().Unmap().As4()
	roh := ip[:]
	if v6 {
		roh = append(append(make([]byte, 10), 0xff, 0xff), roh...)
	}
	aus := make([]byte, len(roh))
	for i := 0; i < len(roh); i += 4 {
		binary.NativeEndian.PutUint32(aus[i:], binary.BigEndian.Uint32(roh[i:]))
	}
	return strings.ToUpper(hex.EncodeToString(aus)) + ":" + strings.ToUpper(strconv.FormatUint(0x10000+uint64(a.Port()), 16)[1:])
}
