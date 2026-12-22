//go:build !windows

package setup

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"testing"
	"time"

	"genut/installer/internal/system"
)

// spielen führt ein Bash-Skript als Setup aus; antwort sieht jedes Ereignis.
func spielen(t *testing.T, ctx context.Context, skript string, antwort func(*Lauf, Ereignis)) ([]Ereignis, Ergebnis, error) {
	t.Helper()
	datei := filepath.Join(t.TempDir(), "s.sh")
	if err := os.WriteFile(datei, []byte(skript), 0o644); err != nil {
		t.Fatal(err)
	}
	var lauf *Lauf
	var alle []Ereignis
	erg, err := Ausfuehren(ctx, filepath.Dir(datei), []string{"bash", datei}, func(l *Lauf) { lauf = l }, func(e Ereignis) {
		alle = append(alle, e)
		if antwort != nil {
			antwort(lauf, e)
		}
	})
	return alle, erg, err
}

func TestAblauf(t *testing.T) {
	alle, erg, err := spielen(t, context.Background(), `printf 'PROTO\t1\nSCHRITT\tpython\tPython\nFORTSCHRITT\t-\tlädt\nFORTSCHRITT\t40\tlädt\n'
printf 'FRAGE\ta\tj\tJa?\n'; read -r a; printf 'INFO\ta=%s\n' "$a"
printf 'WAHL\tb\t1\tWas?\t1=Eins\x1f2=Zwei=2\n'; read -r b; printf 'OK\tb=%s\n' "$b"
printf 'EINGABE\tc\tgeheim\tKey\n'; read -r c; printf 'WARN\t%s\n' "${#c}"
printf 'LINK\thttps://claude.ai/x\tSeite\nBROWSER\tfile:///etc/passwd\nshell: Fehler\nLOG\t\nNEU\tx\n'
printf 'ENDE\t0\talles gut\n'`, func(l *Lauf, e Ereignis) {
		switch e.ID {
		case "a":
			if l.Antworten("falsch", "j") != ErrPasstNicht || l.Antworten("a", "vielleicht") != ErrWert || l.Antworten("a", "j\nj") != ErrWert {
				t.Error("unpassende Antwort angenommen")
			}
			if err := l.Antworten("a", "n"); err != nil {
				t.Error(err)
			}
			if l.Antworten("a", "n") != ErrPasstNicht {
				t.Error("zweite Antwort angenommen")
			}
		case "b":
			if l.Antworten("b", "3") != ErrWert {
				t.Error("fremde Wahl angenommen")
			}
			_ = l.Antworten("b", "2")
		case "c":
			_ = l.Antworten("c", "12345")
		}
	})
	if err != nil || erg != (Ergebnis{0, "alles gut"}) {
		t.Fatal(erg, err)
	}
	var kurz []string
	for _, e := range alle {
		kurz = append(kurz, e.Art+" "+e.ID+" "+e.Text)
	}
	soll := []string{"SCHRITT python Python", "FORTSCHRITT  lädt", "FORTSCHRITT  lädt", "FRAGE a Ja?", "INFO  a=n", "WAHL b Was?", "OK  b=2",
		"EINGABE c Key", "WARN  5", "LINK  Seite", "LOG  Adresse verworfen: file:///etc/passwd", "LOG  shell: Fehler", "LOG  NEU x"}
	if !reflect.DeepEqual(kurz, soll) {
		t.Errorf("%q", kurz)
	}
	if alle[1].Prozent != -1 || alle[2].Prozent != 40 || !alle[7].Geheim || alle[5].Optionen[1] != (Option{"2", "Zwei=2"}) {
		t.Errorf("%+v", alle)
	}
}

func TestWarten(t *testing.T) {
	const skript = `printf 'PROTO\t1\nWARTEN\tw\t300\tWarte\n'
if [ %s = selbst ]; then sleep 0.2; else read -r x; printf 'INFO\t%%s\n' "$x"; if [ "${x#code }" != "$x" ]; then read -r x; fi; fi
printf 'WARTEN_ENDE\tw\n'; if [ "$x" != abbruch ]; then read -r x; fi; printf 'INFO\tSchluss %%s\nENDE\t0\t\n' "$x"`
	for art, soll := range map[string]string{"selbst": "Schluss ok", "abbruch": "abbruch,Schluss abbruch", "code": "code 12ab#x,Schluss abbruch"} {
		alle, _, err := spielen(t, context.Background(), strings.Replace(strings.ReplaceAll(skript, "%%", "%"), "%s", art, 1), func(l *Lauf, e Ereignis) {
			if e.Art != "WARTEN" {
				return
			}
			if l.Antworten("w", "irgendwas") != ErrWert || l.Antworten("w", "code a;b") != ErrWert {
				t.Error("unerlaubte Antwort beim Warten")
			}
			if art == "code" {
				_ = l.Antworten("w", "code 12ab#x")
			}
			if art != "selbst" {
				_ = l.Antworten("w", "abbruch")
			}
		})
		var info []string
		for _, e := range alle {
			if e.Art == "INFO" {
				info = append(info, e.Text)
			}
		}
		if err != nil || strings.Join(info, ",") != soll {
			t.Errorf("%s: %v %v", art, info, err)
		}
	}
}

func TestOhneOderNeueresProtokoll(t *testing.T) {
	if _, _, err := spielen(t, context.Background(), "echo 'Unbekannte Option: --gui' >&2; exit 1", nil); err != ErrKeinProtokoll {
		t.Error(err)
	}
	if _, _, err := spielen(t, context.Background(), `printf 'PROTO\t2\n'; read -r x`, nil); err != ErrNeuer {
		t.Error(err)
	}
	if _, erg, err := spielen(t, context.Background(), `printf 'PROTO\t1\n'; exit 7`, nil); err != nil || erg.Code != 7 {
		t.Error(erg, err)
	}
}

func TestEnkelHaeltAusgabeOffen(t *testing.T) {
	beginn := time.Now()
	if _, erg, err := spielen(t, context.Background(), `printf 'PROTO\t1\n'; sleep 30 & printf 'ENDE\t0\tok\n'`, nil); err != nil || erg.Code != 0 || time.Since(beginn) > 5*time.Second {
		t.Error(erg, err, time.Since(beginn))
	}
}

func TestAbbruchBeendetAlles(t *testing.T) {
	alt := sanft
	sanft = 300 * time.Millisecond
	defer func() { sanft = alt }()
	for _, f := range []struct{ name, skript string }{
		{"räumt selbst auf", `printf 'PROTO\t1\nFRAGE\ta\tj\t%s\n' $$; read -r x || exit 130`},
		{"stellt sich taub", `trap '' TERM; printf 'PROTO\t1\n'; sleep 60 & printf 'FRAGE\ta\tj\t%s\n' $!; while :; do sleep 1; done`},
	} {
		ctx, ab := context.WithCancel(context.Background())
		pid := 0
		_, _, err := spielen(t, ctx, f.skript, func(_ *Lauf, e Ereignis) {
			if e.Art == "FRAGE" {
				pid, _ = strconv.Atoi(e.Text)
				ab()
			}
		})
		if !errors.Is(err, context.Canceled) {
			t.Error(f.name, err)
		}
		time.Sleep(200 * time.Millisecond)
		if stat, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat"); pid == 0 || (err == nil && !strings.Contains(string(stat), ") Z ")) && system.ProzessLebt(pid) {
			t.Error(f.name, "Prozess läuft noch", pid)
		}
	}
}
