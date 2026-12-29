"""Website (Feature 015, contracts/website.md „Prüfungen“). `docs/` ist öffentlich, die Vorlagen (`werkzeuge/`) sind privat:
im öffentlichen Repo laufen nur die Prüfungen am fertigen HTML."""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

WURZEL = Path(__file__).resolve().parents[1]
DOCS = WURZEL / "docs"
SPRACHEN = {"de": "", "en": "en/"}   # Ordner je Sprache; Pfade und Anker sind in beiden gleich
PRIVAT = (WURZEL / "werkzeuge" / "website.py").is_file()
nur_privat = pytest.mark.skipif(not PRIVAT, reason="Vorlagen der Website liegen nur im privaten Repo")
if PRIVAT:
    sys.path.insert(0, str(WURZEL / "werkzeuge"))
    import website

if not (DOCS / "index.html").is_file():
    pytest.skip("docs/ fehlt", allow_module_level=True)

SEITEN = sorted(f.relative_to(DOCS).as_posix() for f in DOCS.rglob("*.html")
                if f.parent.name != "beispiele" or f.name == "index.html")


class _Seite(HTMLParser):
    def __init__(self, pfad: str):
        super().__init__()
        self.pfad, self.links, self.quellen, self.bilder, self.ids, self.h = pfad, [], [], [], [], []
        self.html, self.felder, self.knoepfe, self._offen = {}, [], [], None
        self.roh = (DOCS / pfad).read_text(encoding="utf-8")
        self.feed(self.roh)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "html":
            self.html = a
        if tag == "a" and "href" in a:
            self.links.append(a)
        if tag == "img":
            self.bilder.append(a)
        if tag == "input":
            self.felder.append(a)
        if tag == "button":
            self.knoepfe.append([a, ""])
            self._offen = self.knoepfe[-1]
        for n in ("src", "srcset", "poster", "data"):
            if n in a and tag != "a":
                self.quellen.append(a[n])
        if tag == "link" and a.get("rel") in ("stylesheet", "preload", "icon"):
            self.quellen.append(a["href"])
        if re.fullmatch(r"h[1-6]", tag):
            self.h.append(int(tag[1]))

    def handle_data(self, daten):
        if self._offen:
            self._offen[1] += daten

    def handle_endtag(self, tag):
        if tag == "button":
            self._offen = None


GELESEN = {p: _Seite(p) for p in SEITEN}


def _sprache(pfad: str) -> str:
    return "en" if pfad.startswith("en/") else "de"


ERLAUBT = {  # Links nach außen: nur diese Seiten (Quellen der Tutorials, GitHub, offizielle Downloads)
    "github.com", "docs.github.com", "learn.microsoft.com", "support.microsoft.com", "support.apple.com",
    "aistudio.google.com", "ai.google.dev", "support.google.com", "myaccount.google.com", "policies.google.com", "families.google.com",
    "claude.com", "claude.ai", "code.claude.com", "support.claude.com", "privacy.claude.com", "www.anthropic.com",
    "ollama.com", "docs.ollama.com", "lmstudio.ai", "openai.com", "platform.openai.com", "help.openai.com", "developers.openai.com",
    "chatgpt.com", "learn.chatgpt.com", "openrouter.ai", "console.groq.com", "groq.com", "x.ai", "console.x.ai", "docs.x.ai", "docs.grok.com",
    "platform.deepseek.com", "api-docs.deepseek.com", "cdn.deepseek.com", "mistral.ai", "legal.mistral.ai", "help.mistral.ai",
    "docs.mistral.ai", "console.mistral.ai", "admin.mistral.ai", "nodejs.org", "docs.astral.sh", "www.dsb.gv.at", "dsb.gv.at", "openfontlicense.org",
    "go.dev", "signpath.org", "signpath.io", "about.signpath.io", "www.ris.bka.gv.at", "developers.cloudflare.com", "www.cloudflare.com"}


# ---------------------------------------------------------------- 1. Links, Bilder, Erreichbarkeit

@pytest.mark.parametrize("pfad", SEITEN)
def test_interne_links_anker_und_bilder(pfad):
    s, fehler = GELESEN[pfad], []
    for ziel in [a["href"] for a in s.links] + s.quellen:
        u = urlsplit(ziel)
        if u.scheme or ziel.startswith("data:"):
            continue
        assert not ziel.startswith("/"), f"{ziel}: relativ schreiben, die Seite liegt unter /genut/"
        datei = ((DOCS / pfad).parent / unquote(u.path)).resolve() if u.path else DOCS / pfad
        if not datei.is_file():
            fehler.append(f"{ziel}: fehlt")
        elif u.fragment:
            rel = datei.relative_to(DOCS.resolve()).as_posix() if u.path else pfad
            if rel in GELESEN and u.fragment not in GELESEN[rel].ids:
                fehler.append(f"{ziel}: Anker fehlt")
    assert fehler == []


@pytest.mark.parametrize("pfad", SEITEN)
def test_bilder_haben_alt_und_masse(pfad):
    for b in GELESEN[pfad].bilder:
        assert b.get("alt", "").strip() and int(b["width"]) and int(b["height"]), b


def test_jede_seite_ist_erreichbar():
    gefunden, offen = set(), ["index.html"]
    while offen:
        p = offen.pop()
        if p in gefunden:
            continue
        gefunden.add(p)
        for a in GELESEN[p].links if p in GELESEN else []:
            u = urlsplit(a["href"])
            if not u.scheme and u.path.endswith(".html"):
                offen.append(((DOCS / p).parent / u.path).resolve().relative_to(DOCS.resolve()).as_posix())
    assert set(SEITEN) - gefunden == set()


# ---------------------------------------------------------------- 2. Keine Fremdserver

@pytest.mark.parametrize("pfad", SEITEN)
def test_nichts_wird_von_aussen_geladen(pfad):
    s = GELESEN[pfad]
    assert [q for q in s.quellen if urlsplit(q).scheme or q.startswith("//")] == []
    assert not re.search(r"@import|url\(\s*['\"]?https?:", s.roh)
    for a in s.links:
        u = urlsplit(a["href"])
        if u.scheme:
            assert u.scheme == "https" and u.hostname in ERLAUBT, a["href"]
            assert "noopener" in a.get("rel", ""), a["href"]


def test_stil_und_skript_ohne_fremdes():
    css, js = ((DOCS / "assets" / n).read_text(encoding="utf-8") for n in ("site.css", "site.js"))
    assert "http" not in css.replace("http://www.w3.org/2000/svg", "") and not re.search(r"https?://|import\s|fetch\(|cookie", js)
    assert len(js.encode()) <= 12 * 1024


# ---------------------------------------------------------------- 3. Download

def test_download_nennt_die_dateien_des_installers():
    sys.path.insert(0, str(WURZEL / "installer"))
    from bauen import DATEIEN, KOMPLETT
    for seite in ("index.html", "download.html", "en/index.html", "en/download.html"):
        ziele = [a["href"] for a in GELESEN[seite].links]
        for name in (*DATEIEN.values(), *KOMPLETT.values()):
            assert f"https://github.com/RustamAkhmedov/genut-test/releases/latest/download/{name}" in ziele


def test_version_json_nach_schema():
    pfad = DOCS / "version.json"
    if not pfad.is_file():
        pytest.skip("noch kein Release mit Installer")
    d = json.loads(pfad.read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d+\.\d+\.\d+", d["version"]) and re.fullmatch(r"\d{4}-\d\d-\d\d", d["datum"])
    assert set(d["dateien"]) == set(d["komplett"]) == {"windows", "macos", "linux"}
    for e in (*d["dateien"].values(), *d["komplett"].values(), d["zip"]):
        assert e["name"] and e["bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", e["sha256"])
        assert e["sha256"] in GELESEN["download.html"].roh and e["sha256"] in GELESEN["en/download.html"].roh


# ---------------------------------------------------------------- 4. docs/ passt zu den Vorlagen

@nur_privat
def test_docs_entspricht_den_vorlagen():
    assert website.unterschiede(website.erzeugen()) == [], "python werkzeuge/website.py laufen lassen"


@nur_privat
@pytest.mark.parametrize("sprache", SPRACHEN)
def test_alter_und_kosten_stehen_wie_in_den_hinweisen(sprache):
    from genut.sprache import mit_sprache
    with mit_sprache(sprache):
        kis = website.kis()
    for k in kis.values():
        text = _nur_text(SPRACHEN[sprache] + k["seite"])
        assert _glatt(k["alter"]) in text and _glatt(k["kosten"]) in text, k["name"]


def _glatt(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _nur_text(pfad: str) -> str:
    import html
    return _glatt(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", GELESEN[pfad].roh))))


# ---------------------------------------------------------------- 5. Problem-Katalog

@nur_privat
def test_katalog_jeder_anbieter_mal_jeder_fall():
    alle, weg = website.probleme()
    faelle = {f for liste in website.FAELLE.values() for f in liste}
    da = {(a, f) for p in alle for a in p["anbieter"] for f in p["faelle"]}
    fort = {(a, f) for w in weg for a in w["anbieter"] for f in w["faelle"]}
    soll = {(a, f) for a in website.ANBIETER for f in faelle}
    assert sorted(soll - da - fort) == [], "weder erklärt noch bewusst weggelassen"
    assert sorted((da | fort) - soll) == [], "unbekannter Anbieter oder Fall"
    assert sorted(da & fort) == [], "erklärt und trotzdem weggelassen"


@nur_privat
def test_katalog_eintraege_vollstaendig():
    alle, weg = website.probleme()
    assert len({p["kennung"] for p in alle}) == len(alle)
    for p in alle:
        assert p["titel"] and p["warum"] and p["tun"], p["kennung"]
        assert all(q.startswith("https://") for q in p.get("quelle", [])), p["kennung"]
    assert all(w["grund"] for w in weg)


@nur_privat
def test_katalog_kennt_jede_fehlerart_der_app():
    from genut import fehlertexte
    arten = {a for p in website.probleme()[0] for a in p.get("arten", [])} | {a for w in website.probleme()[1] for a in w.get("arten", [])}
    assert sorted(set(fehlertexte.TEXTE) - arten) == [], "neue Fehlerart: Eintrag in werkzeuge/website/probleme.toml anlegen"
    assert sorted(arten - set(fehlertexte.TEXTE)) == []


@nur_privat
def test_katalog_auf_englisch_vollstaendig():
    """Je Kennung dieselben Felder, gleich viele Schritte und dieselben Links und Befehle wie im Deutschen."""
    import tomllib
    de = {p["kennung"]: p for p in website.probleme()[0]}
    en = {p["kennung"]: p for p in tomllib.loads((website.QUELLE / "probleme.en.toml").read_text(encoding="utf-8"))["problem"]}
    assert list(en) == list(de)
    for k, p in en.items():
        assert set(p) == {"kennung", "titel", "warum", "tun"} | ({"alternative"} & set(de[k])), k
        assert type(p["tun"]) is type(de[k]["tun"]) and (isinstance(p["tun"], str) or len(p["tun"]) == len(de[k]["tun"])), k
        for feld in ("warum", "tun", "alternative"):
            a, b = str(de[k].get(feld, "")), str(p.get(feld, ""))
            for muster in (r"\]\(([^)]+)\)", r"`([^`]+)`"):
                assert sorted(re.findall(muster, a)) == sorted(re.findall(muster, b)), (k, feld)


@nur_privat
@pytest.mark.parametrize("sprache", SPRACHEN)
def test_jedes_problem_steht_im_tutorial_seiner_anbieter(sprache):
    ordner = SPRACHEN[sprache]
    for p in website.probleme()[0]:
        for a in p["anbieter"]:
            seite = ordner + website.ANBIETER[a][2]
            assert f"p-{p['kennung']}" in GELESEN[seite].ids, (p["kennung"], seite)
        assert any(l["href"].endswith(f"#p-{p['kennung']}") for l in GELESEN[ordner + "hilfe.html"].links), p["kennung"]


@nur_privat
@pytest.mark.parametrize("sprache", SPRACHEN)
def test_hilfe_nennt_alle_fehler_des_installers(sprache):
    texte, hilfe = website.installer_fehler(sprache), _nur_text(SPRACHEN[sprache] + "hilfe.html")
    assert len(texte) > 15
    assert [c for c, t in texte.items() if _glatt(t) not in hilfe] == []


# ---------------------------------------------------------------- 6. Platzhalter

def test_keine_platzhalter_sobald_die_seite_online_ist():
    muster = r"TODO|Lorem|\[\[|\{\{|\{%|@@"
    for p, s in GELESEN.items():
        assert not re.search(muster, re.sub(r"(?s)<script.*?</script>", "", s.roh)), p
    if (DOCS / ".live").exists():
        assert [p for p, s in GELESEN.items() if "data-platzhalter" in s.roh] == []
        assert (DOCS / "version.json").is_file()


# ---------------------------------------------------------------- 8. Barrierefreiheit

@pytest.mark.parametrize("pfad", SEITEN)
def test_aufbau_der_seite(pfad):
    s = GELESEN[pfad]
    assert s.html.get("lang") == _sprache(pfad)
    assert s.h.count(1) == 1 and s.h[0] == 1
    assert all(b - a <= 1 for a, b in zip(s.h, s.h[1:])), s.h
    assert len(s.ids) == len(set(s.ids))
    assert all(b.get("aria-label") or t.strip() for b, t in s.knoepfe)
    for f in s.felder:
        assert f.get("aria-label") or f'for="{f.get("id")}"' in s.roh or re.search(r"<label[^>]*>(?:(?!</label>).)*<input", s.roh, re.S), f
    assert sum("aria-current" in a for a in s.links) == (0 if pfad.removeprefix("en/").split(".")[0] in ("datenschutz", "offenlegung", "lizenzen", "signierung") else 1)


def _leuchtkraft(h: str) -> float:
    werte = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(f * (w / 12.92 if w <= .03928 else ((w + .055) / 1.055) ** 2.4) for f, w in zip((.2126, .7152, .0722), werte))


def _kontrast(a: str, b: str) -> float:
    x, y = sorted((_leuchtkraft(a), _leuchtkraft(b)), reverse=True)
    return (x + .05) / (y + .05)


def test_kontrast_der_farben():
    css = (DOCS / "assets/site.css").read_text(encoding="utf-8")
    bloecke = [dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})\b", b)) for b in re.findall(r":root[^{]*\{([^}]*)\}", css)]
    hell, dunkel, dunkel_auto = bloecke[:3]
    assert dunkel == dunkel_auto
    for f in (hell, dunkel):
        for grund in ("bg", "surface-1", "karte"):
            for text in ("fg", "fg-muted", "fg-faint", "accent", "gut"):
                assert _kontrast(f[text], f[grund]) >= 4.5, (text, grund, f)
        assert _kontrast(f["auf-accent"], f["accent"]) >= 4.5 and _kontrast(f["ink"], f["papier"]) >= 4.5
        assert _kontrast(f["auf-marker"], f["marker"]) >= 4.5 and _kontrast(f["fg"], f["mark"]) >= 4.5


# ---------------------------------------------------------------- 8b. Zwei Sprachen (017 FR-020 bis FR-022)

DEUTSCH = [p for p in SEITEN if _sprache(p) == "de"]


def _ziele(pfad: str) -> list[str]:
    """Links einer Seite ohne die zur anderen Sprache (`hreflang`); eigene Seiten ab der Startseite ihrer Sprache, fremde ohne deren Sprachteil."""
    aus = []
    for a in GELESEN[pfad].links:
        u = urlsplit(a["href"])
        if "hreflang" in a:
            continue
        if u.scheme:
            aus.append(re.sub(r"/(?:en-gb|en-us|de-at|de-de)/", "/", a["href"]))
        else:
            ziel = ((DOCS / pfad).parent / u.path).resolve().relative_to(DOCS.resolve()).as_posix() if u.path else pfad
            aus.append(ziel.removeprefix("en/") + "#" + u.fragment)
    return sorted(aus)


def test_beide_sprachen_haben_dieselben_seiten():
    assert [p.removeprefix("en/") for p in SEITEN if _sprache(p) == "en"] == DEUTSCH


@pytest.mark.parametrize("pfad", DEUTSCH)
def test_englische_seite_ist_gleich_aufgebaut(pfad):
    de, en = GELESEN[pfad], GELESEN["en/" + pfad]
    assert en.h == de.h
    assert en.ids == de.ids, "Anker heißen in beiden Sprachen gleich"
    assert _ziele("en/" + pfad) == _ziele(pfad)
    namen = [[re.sub(r"^(\.\./)*bilder/(en/)?", "", b["src"].split("?")[0]) for b in s.bilder] for s in (de, en)]
    assert namen[0] == namen[1]


@pytest.mark.parametrize("pfad", DEUTSCH)
def test_umschalter_fuehrt_zur_selben_seite(pfad):
    for von, nach, sprache in ((pfad, "en/" + pfad, "en"), ("en/" + pfad, pfad, "de")):
        (a,) = [a for a in GELESEN[von].links if "sprache" in (a.get("class") or "").split()]
        assert ((DOCS / von).parent / a["href"]).resolve() == (DOCS / nach).resolve()
        assert a["hreflang"] == a["lang"] == sprache
        adressen = dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)"', GELESEN[von].roh))
        heim = "https://rustamakhmedov.github.io/genut-test/"
        assert adressen == {"de": heim + pfad, "en": heim + "en/" + pfad, "x-default": heim + "en/" + pfad}


@pytest.mark.parametrize("pfad", ["en/" + p for p in DEUTSCH])
def test_auf_englischen_seiten_bleibt_kein_deutscher_satz(pfad):
    text = _nur_text(pfad)
    text = re.sub(r"\bDeutsch\b", "", text)
    assert not re.findall(r"[^.]*\b(?:und|oder|nicht|eine|dein|deine|wird|dem|für|mit|auf|kann)\b[^.]*", text)


@pytest.mark.parametrize("name", ["datenschutz", "lizenzen", "offenlegung"])
def test_rechtstexte_verweisen_auf_die_deutsche_fassung(name):
    assert "The German version is the binding one." in _nur_text(f"en/{name}.html")
    assert "binding" not in _nur_text(f"{name}.html")


# ---------------------------------------------------------------- 9. Größe

@pytest.mark.parametrize("pfad", ["index.html", "en/index.html"])
def test_startseite_hoechstens_anderthalb_megabyte(pfad):
    s = GELESEN[pfad]
    dateien = {q.split("?")[0].removeprefix("../") for q in s.quellen} | {f"assets/{q}" for q in re.findall(r"url\((schriften/[^)]+)\)", (DOCS / "assets/site.css").read_text())}
    assert sum((DOCS / d).stat().st_size for d in dateien) + len(s.roh.encode()) <= 1_500_000


# ---------------------------------------------------------------- Beispiele

@nur_privat
@pytest.mark.parametrize("sprache", SPRACHEN)
@pytest.mark.parametrize("name", website.beispiele() if PRIVAT else [])
def test_beispiel_ist_geprueft_und_klein_genug(name, sprache):
    from genut.pruefer import elemente, pruefe
    from genut.schema import Dokument
    from genut.sprache import mit_sprache
    ordner = website.beispiel_ordner(name, sprache)
    roh = (ordner / "inhalt.json").read_text(encoding="utf-8")
    assert "Testfall" not in roh and "Absichtlich" not in roh
    doc = Dokument.model_validate_json(roh)
    assert doc.projekt.sprache == sprache
    with mit_sprache(sprache):
        assert {p.status for p in pruefe(doc, set(elemente(doc)), ordner / "fotos").values()} <= {"ok", "ungeprueft"}
    datei = DOCS / f"{SPRACHEN[sprache]}beispiele/{name}.html"
    assert f'<html lang="{sprache}"' in datei.read_text(encoding="utf-8")
    assert datei.stat().st_size <= 1_500_000
    assert not re.search(r'<(?:script|img|iframe)[^>]+src="https?:|<link[^>]+href="https?:', datei.read_text(encoding="utf-8"))


@nur_privat
def test_video_nur_wenn_es_eines_gibt(tmp_path, monkeypatch):
    """018 R4: ohne Datei keine Spur, mit Datei lädt erst der Klick, und im Release-Zip fehlt sie."""
    from PIL import Image
    quelle = tmp_path / "website"
    monkeypatch.setattr(website, "QUELLE", quelle)
    (quelle / "video").mkdir(parents=True)
    assert website._video("", "lernraum", "Text") == ""
    (quelle / "video" / "lernraum.mp4").write_bytes(b"x")
    Image.new("RGB", (64, 36)).save(quelle / "video" / "lernraum.webp")
    html = website._video("../", "lernraum", "Text")
    assert 'preload="none"' in html and 'src="../video/lernraum.mp4"' in html and 'width="64" height="36"' in html and "autoplay" not in html
    assert set(website._kopien()) == {"video/lernraum.mp4", "video/lernraum.webp"}


@nur_privat
def test_video_kommt_nie_ins_zip(tmp_path, monkeypatch):
    import zipfile

    import oeffentlich
    (tmp_path / "q" / "docs" / "video").mkdir(parents=True)
    (tmp_path / "q" / "versionen").mkdir()
    for f in ("docs/index.html", "docs/video/lernraum.mp4", "versionen/genut.toml"):
        (tmp_path / "q" / f).write_text("x")
    monkeypatch.setattr(oeffentlich, "oeffentliche_dateien", lambda: ["docs/index.html", "docs/video/lernraum.mp4"])
    monkeypatch.setattr(oeffentlich, "VERSIONEN", ("genut",))
    (z,) = oeffentlich.zips(tmp_path / "q", tmp_path / "zips", "9.9.9")
    assert [n.split("/", 1)[1] for n in zipfile.ZipFile(z).namelist()] == ["docs/index.html", "config.toml"]
