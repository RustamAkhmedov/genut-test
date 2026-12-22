package release

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"

	"genut/installer/internal/fehler"
)

const s1 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

type github struct {
	api, summen       string
	apiCode, festCode int
}

func (g github) start(t *testing.T) Quelle {
	t.Helper()
	var s *httptest.Server
	s = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case strings.HasPrefix(r.URL.Path, "/repos/"):
			if g.apiCode != 0 {
				w.WriteHeader(g.apiCode)
				return
			}
			fmt.Fprint(w, strings.ReplaceAll(g.api, "BASIS", s.URL))
		case strings.HasSuffix(r.URL.Path, "/SHA256SUMS"):
			if g.festCode != 0 {
				w.WriteHeader(g.festCode)
				return
			}
			fmt.Fprint(w, g.summen)
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(s.Close)
	q, err := Test(s.URL)
	if err != nil {
		t.Fatal(err)
	}
	return q
}

func antwort(tag, zusatz string) string {
	return fmt.Sprintf(`{"tag_name":%q,"draft":false,"prerelease":false%s,"assets":[{"name":"%s.zip","browser_download_url":"BASIS/d/x.zip"},
		{"name":"SHA256SUMS","browser_download_url":"BASIS/d/SHA256SUMS"}]}`, tag, zusatz, tag)
}

func TestNeueste(t *testing.T) {
	summen := s1 + "  genut-v0.5.0.zip\n" + strings.Repeat("b", 64) + " *genUt-Installer-macos.zip\n"
	for name, f := range map[string]struct {
		g             github
		version, code string
	}{
		"normal":                 {github{api: antwort("genut-v0.5.0", ""), summen: summen}, "0.5.0", ""},
		"Abruflimit":             {github{apiCode: 403, summen: summen}, "0.5.0", ""},
		"kaputtes JSON":          {github{api: "<html>", summen: summen}, "0.5.0", ""},
		"fremder Tag":            {github{api: antwort("v9.9.9", ""), summen: summen}, "0.5.0", ""},
		"Vorabversion":           {github{api: `{"tag_name":"genut-v0.6.0","prerelease":true}`, festCode: 404}, "", "E_RELEASE"},
		"Limit und nichts sonst": {github{apiCode: 429, festCode: 429}, "", "E_LIMIT"},
		"Zip ohne Summe":         {github{api: antwort("genut-v0.5.0", ""), summen: "kaputt\n"}, "", "E_RELEASE"},
		"Server kaputt":          {github{apiCode: 502, festCode: 502}, "", "E_NETZ"},
	} {
		r, err := Neueste(context.Background(), f.g.start(t))
		if fehler.Code(err) != f.code || r.Version != f.version || (f.code == "" && r.SHA256 != s1) {
			t.Errorf("%s: %+v %v", name, r, err)
		}
	}
	tot, _ := Test("http://127.0.0.1:1")
	if _, err := Neueste(context.Background(), tot); fehler.Code(err) != "E_NETZ" {
		t.Error("ohne Netz:", err)
	}
}

func TestErlaubt(t *testing.T) {
	for adresse, soll := range map[string]bool{
		"https://github.com/a": true, "https://api.github.com/a": true, "https://release-assets.githubusercontent.com/x": true,
		"http://github.com/a": false, "https://github.com.boese.at/a": false, "https://xgithubusercontent.com/a": false,
		"https://user@github.com/a": false, "https://github.com:8443/a": false, "file:///etc/passwd": false,
	} {
		u, _ := url.Parse(adresse)
		if GitHub().Erlaubt(u) != soll {
			t.Error(adresse)
		}
	}
}

func TestVergleich(t *testing.T) {
	for _, f := range []struct {
		a, b string
		n    int
		ok   bool
	}{{"0.4.0", "0.5.0", -1, true}, {"0.10.0", "0.9.9", 1, true}, {"1.0.0", "1.0.0", 0, true}, {"0.5", "0.5.0", 0, false}, {"0.5.0-rc1", "0.5.0", 0, false}} {
		if n, ok := Vergleich(f.a, f.b); n != f.n || ok != f.ok {
			t.Error(f, n, ok)
		}
	}
}
