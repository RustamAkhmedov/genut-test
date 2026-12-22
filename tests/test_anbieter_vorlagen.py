from genut.modelle.anbieter_vorlagen import VORLAGEN, Vorlage, vorlage

CLOUD = ["openai", "xai", "openrouter", "mistral", "groq", "deepseek"]


def test_acht_kennungen():
    assert list(VORLAGEN) == [*CLOUD, "lmstudio", "eigen"]
    assert all(isinstance(v, Vorlage) and v.kennung == k for k, v in VORLAGEN.items())


def test_cloud_vorlagen_haben_empfehlung_und_schluesselseite():
    for k in CLOUD:
        v = VORLAGEN[k]
        assert v.empfohlen and v.schluessel_seite and v.schluessel == "pflicht" and not v.lokal
        assert v.schluessel_seite.startswith("https://")


def test_adressen():
    for v in VORLAGEN.values():
        if v.url is None:
            assert v.kennung == "eigen"
            continue
        assert not v.url.endswith("/")
        assert v.url.startswith("https://") or v.kennung == "lmstudio"
    assert VORLAGEN["lmstudio"].url == "http://localhost:1234/v1"
    assert VORLAGEN["deepseek"].url == "https://api.deepseek.com"   # ohne /v1


def test_besonderheiten():
    assert VORLAGEN["groq"].max_bilder == 3
    lm = VORLAGEN["lmstudio"]
    assert lm.schluessel == "optional" and lm.lokal and lm.beispiele and lm.empfohlen is None
    assert VORLAGEN["eigen"].schluessel == "optional" and VORLAGEN["eigen"].url is None
    assert "ChatGPT-Plus-Abo" in VORLAGEN["openai"].hinweis
    assert VORLAGEN["mistral"].empfohlen == "ministral-14b-latest"


def test_unbekannt_ist_eigen():
    assert vorlage("gibt-es-nicht") is VORLAGEN["eigen"]
    assert vorlage("openai") is VORLAGEN["openai"]
