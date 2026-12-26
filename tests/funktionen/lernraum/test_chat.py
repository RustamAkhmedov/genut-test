"""Klassenchat (specs/016-lernraum, T029): Raum im Speicher, Schnittstelle nach außen, lokale Routen."""
import pytest

from genut.funktionen.lernraum import zustand
from genut.funktionen.lernraum.zustand import Abgelehnt, Raum

from .hilfen import ADRESSE, beitreten, geraet, kopf, kunde, offener_raum
from .test_routen import _schueler, _stand, _starten, c  # noqa: F401  (Fixture)


@pytest.fixture
def uhr():
    class Uhr:
        t = 1000.0

        def __call__(self):
            return self.t
    return Uhr()


@pytest.fixture
def raum(uhr):
    return offener_raum(uhr=uhr)


def _rein(raum, name="Anna", n=1):
    return raum.beitreten(name, geraet(n))


def _texte(chat):
    return [n["text"] for n in chat["neu"]]


# ---------------------------------------------------------------- Im Speicher

def test_schreiben_sehen_alle_mit_name_und_zeit(raum):
    a, b = _rein(raum), _rein(raum, "Ben", 2)
    raum.schreiben(a, "  Hallo\r\n\r\n\r\nalle  ")
    raum.schreiben(None, "Guten Morgen")
    n = raum.stand_aussen(b, 0)["chat"]["neu"]
    assert [(x["von"], x["name"], x["text"]) for x in n] == [(a.id, "Anna", "Hallo\nalle"), ("lehrperson", "", "Guten Morgen")]
    assert set(n[0]) == {"id", "von", "name", "text", "zeit"} and n[0]["zeit"] > 1_700_000_000
    assert raum.stand_lokal(0)["chat"] == raum.stand_aussen(a, 0)["chat"]


@pytest.mark.parametrize("text", ["", " \n\t ", "\u202e\u200b", "\ud800", None, 3, ["x"], "x" * 501])
def test_text_1_bis_500_zeichen(raum, text):
    a = _rein(raum)
    with pytest.raises(Abgelehnt, match="text"):
        raum.schreiben(a, text)
    assert raum.stand_aussen(a, 0)["chat"]["neu"] == []


def test_text_ohne_steuerzeichen_emojis_bleiben(raum):
    a = _rein(raum)
    raum.schreiben(a, "x" * 500)
    raum.schreiben(a, "a\u202eb\x00c 👩\u200d🏫")
    assert _texte(raum.stand_aussen(a, 0)["chat"])[1] == "abc 👩\u200d🏫"


def test_hoechstens_fuenf_in_zehn_sekunden_je_person(raum, uhr):
    a, b = _rein(raum), _rein(raum, "Ben", 2)
    for i in range(5):
        raum.schreiben(a, str(i))
    with pytest.raises(Abgelehnt, match="zu_schnell"):
        raum.schreiben(a, "6")
    raum.schreiben(b, "Ben darf")
    for _ in range(8):
        raum.schreiben(None, "Lehrperson auch")
    uhr.t += 10.1
    raum.schreiben(a, "wieder")


def test_die_letzten_300_bleiben(raum):
    a = _rein(raum)
    for i in range(305):
        raum.schreiben(None, str(i))
    texte = _texte(raum.stand_aussen(a, 0)["chat"])
    assert len(texte) == zustand.MAX_NACHRICHTEN == 300 and texte[0] == "5" and texte[-1] == "304"


def test_pause_und_stumm(raum):
    a, b = _rein(raum), _rein(raum, "Ben", 2)
    raum.stumm_schalten(a.id, True)
    with pytest.raises(Abgelehnt, match="stumm"):
        raum.schreiben(a, "x")
    raum.schreiben(b, "geht")
    nr = raum.stand_aussen(b, 0)["nr"]
    raum.chat_pausieren(True)
    with pytest.raises(Abgelehnt, match="pausiert"):
        raum.schreiben(b, "x")
    raum.schreiben(None, "Kurz Pause")
    assert raum.stand_aussen(b, nr)["raum"]["chat_an"] is False and raum.stand_lokal(nr)["raum"]["chat_an"] is False
    raum.chat_pausieren(False)
    raum.stumm_schalten(a.id, False)
    raum.schreiben(a, "wieder da")


def test_entfernte_und_beendet(raum):
    a, b = _rein(raum), _rein(raum, "Ben", 2)
    raum.entfernen(a.id)
    with pytest.raises(Abgelehnt, match="sitzung"):
        raum.schreiben(a, "noch da?")
    raum.beenden()
    for wer in (b, None):
        with pytest.raises(Abgelehnt, match="kein_raum"):
            raum.schreiben(wer, "x")


def test_nur_neues_und_geloeschtes(raum):
    """Eine Nachricht schickt nicht jedes Mal den ganzen Chat an alle."""
    a = _rein(raum)
    raum.schreiben(a, "eins")
    erst = raum.stand_aussen(a, 0)
    assert erst["chat"]["voll"] is True and erst["chat"]["weg"] == []
    raum.schreiben(None, "zwei")
    zweit = raum.stand_aussen(a, erst["nr"])
    assert set(zweit) == {"nr", "chat"} and zweit["chat"]["voll"] is False and _texte(zweit["chat"]) == ["zwei"]
    eins = erst["chat"]["neu"][0]["id"]
    assert raum.nachricht_loeschen(eins) is True and raum.nachricht_loeschen(eins) is False
    dritt = raum.stand_aussen(a, zweit["nr"])
    assert dritt["chat"] == {"voll": False, "neu": [], "weg": [eins], "namen": {}}
    assert "eins" not in str(raum.stand_aussen(a, 0)) and "eins" not in str(raum.stand_lokal(0))
    # Wer beides verpasst hat, bekommt die gelöschte Nachricht nie zu sehen
    assert _texte(raum.stand_aussen(a, erst["nr"])["chat"]) == ["zwei"]


def test_neuer_raum_ersetzt_den_alten_chat(raum):
    raum.schreiben(None, "alt")
    nr = raum.stand_lokal(0)["nr"]
    neu = Raum("tunnel")
    neu.oeffnen(ADRESSE)
    assert neu.stand_lokal(nr)["chat"] == {"voll": True, "neu": [], "weg": [], "namen": {}}


# ---------------------------------------------------------------- Von außen

def test_schnittstelle(raum):
    k = kunde(raum)
    ich = beitreten(k)
    assert k.post("chat", json={"text": "x"}).status_code == 403
    r = k.post("chat", json={"text": "Hallo", "von": "lehrperson", "name": "Lehrperson"}, headers=kopf(ich))
    assert r.status_code == 204 and r.content == b""
    n = k.get("stand", headers=kopf(ich)).json()["chat"]["neu"][0]
    assert n["von"] == ich["id"] and n["name"] == "Anna"      # Kennzeichen nur vom Server (FR-023)
    r = k.post("chat", json={"text": " "}, headers=kopf(ich))
    assert (r.status_code, r.json()) == (422, {"fehler": "text"})
    assert k.post("chat", json={"text": "ü" * 500}, headers=kopf(ich)).status_code == 204
    assert k.post("chat", json={"text": "x" * 5000}, headers=kopf(ich)).status_code == 413
    for _ in range(3):
        k.post("chat", json={"text": "x"}, headers=kopf(ich))
    r = k.post("chat", json={"text": "x"}, headers=kopf(ich))
    assert (r.status_code, r.json()) == (429, {"fehler": "zu_schnell"})
    raum.stumm_schalten(ich["id"], True)
    r = k.post("chat", json={"text": "x"}, headers=kopf(ich))
    assert (r.status_code, r.json()) == (403, {"fehler": "stumm"})
    raum.stumm_schalten(ich["id"], False)
    raum.chat_pausieren(True)
    r = k.post("chat", json={"text": "x"}, headers=kopf(ich))
    assert (r.status_code, r.json()) == (403, {"fehler": "pausiert"})


def test_wer_lehrperson_heisst_ist_es_nicht(raum):
    k = kunde(raum)
    ich = beitreten(k, "Lehrperson")
    k.post("chat", json={"text": "Alle nach Hause"}, headers=kopf(ich))
    n = k.get("stand", headers=kopf(ich)).json()["chat"]["neu"][0]
    assert n["von"] != "lehrperson" and n["von"] == ich["id"]


# ---------------------------------------------------------------- Lehrperson

@pytest.mark.parametrize("methode, pfad, koerper", [("POST", "/chat", {"text": "x"}), ("POST", "/chat/pause", {"an": True}),
                                                    ("DELETE", "/chat/x", None)])
def test_schreibschutz(c, methode, pfad, koerper):  # noqa: F811
    r = c.request(methode, "/api/lernraum" + pfad, json=koerper, headers={"X-Genut": "0"})
    assert r.status_code == 403
    r = c.request(methode, "/api/lernraum" + pfad, json=koerper)
    assert r.status_code == 409 and r.json()["detail"] == "kein_raum"


def test_lokale_routen(c, tunnel_attrappe):  # noqa: F811
    k, ich = _schueler(_starten(c)["raum"]["link"])
    assert k.post("/chat", json={"text": "Frage!"}).status_code == 204
    assert c.post("/api/lernraum/chat", json={"text": "Antwort"}).status_code == 200
    assert c.post("/api/lernraum/chat", json={"text": " "}).json()["detail"] == "text"
    chat = _stand(c)["chat"]["neu"]
    assert [(n["von"], n["text"]) for n in chat] == [(ich["id"], "Frage!"), ("lehrperson", "Antwort")]
    assert c.delete(f"/api/lernraum/chat/{chat[0]['id']}").status_code == 200
    assert c.delete(f"/api/lernraum/chat/{chat[0]['id']}").status_code == 404
    assert [n["text"] for n in k.get("/stand").json()["chat"]["neu"]] == ["Antwort"]
    assert c.post("/api/lernraum/chat/pause", json={"an": True}).status_code == 200
    assert k.post("/chat", json={"text": "x"}).json() == {"fehler": "pausiert"}
    c.post("/api/lernraum/beenden")
    assert _stand(c)["chat"] is None


# ---------------------------------------------------------------- Name ändern

def test_name_aendern_gilt_auch_fuer_alte_nachrichten(uhr):
    """Sonst könnte jemand etwas schreiben, sich umbenennen, und die Lehrperson wüsste nicht, wen sie stummschalten soll."""
    raum = offener_raum(uhr=uhr)
    a, b = raum.beitreten("Ana", geraet(1)), raum.beitreten("Ben", geraet(2))
    raum.schreiben(a, "Hallo")
    raum.schreiben(b, "Hi")
    raum.stumm_schalten(a.id, True)
    nr = raum.stand_aussen(b, 0)["nr"]
    assert raum.beitreten("Anna", geraet(1)) is a and a.stumm
    for stand in (raum.stand_aussen(b, nr), raum.stand_lokal(nr)):
        assert stand["chat"] == {"voll": False, "weg": [], "neu": [], "namen": {a.id: "Anna"}}
    assert raum.stand_aussen(a, nr)["ich"]["name"] == "Anna"
    frisch = raum.stand_aussen(b, 0)["chat"]
    assert [n["name"] for n in frisch["neu"]] == ["Anna", "Ben"] and frisch["namen"] == {}
    # nichts Neues mehr, und nach dem Entfernen bleibt der letzte Name stehen
    assert "chat" not in raum.stand_aussen(b, raum.stand_aussen(b, 0)["nr"])
    raum.entfernen(a.id)
    assert raum.stand_aussen(b, nr)["chat"]["namen"] == {a.id: "Anna"}


def test_name_aendern_begrenzt_und_ohne_doppelte(uhr):
    raum = offener_raum(uhr=uhr)
    a, _ = raum.beitreten("Ana", geraet(1)), raum.beitreten("Ben", geraet(2))
    assert raum.beitreten("ben", geraet(1)).name == "ben 2"
    raum.beitreten("Anna", geraet(1))
    raum.beitreten("Anne", geraet(1))
    with pytest.raises(Abgelehnt) as e:
        raum.beitreten("Anni", geraet(1))
    assert e.value.grund == "zu_oft" and a.name == "Anne"
    assert raum.beitreten("Anne", geraet(1)) is a          # derselbe Name ist keine Änderung
    uhr.t += 61
    assert raum.beitreten("Anni", geraet(1)).name == "Anni"
    raum.absperren(True)
    assert raum.beitreten("Anja", geraet(1)).name == "Anja"   # wer drin ist, darf auch im abgesperrten Raum
