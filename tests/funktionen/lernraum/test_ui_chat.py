"""Klassenchat im Browser: Lehrperson und zwei Schüler (Quickstart 7)."""
from .test_ui_raum import FREMD, HANDY, _bild, _hoechstens, _kein_querscroll, _unterricht, gebaut, leute, server  # noqa: F401  (Fixtures)

BOESE = "<img src=x onerror=window.boese=1> *fett*"


def _expect():
    """Statt `wait_for_function`: Das verbietet die CSP der Raumseite, sobald es ein zweites Mal prüfen muss."""
    from playwright.sync_api import expect
    return expect


def _senden(pg, text):
    pg.fill("#chatText", text)
    pg.press("#chatText", "Enter")
    _expect()(pg.locator("#chatText")).to_have_value("")


def test_schreiben_loeschen_stumm_pause(server, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    a = leute.schueler(link, FREMD)
    b = leute.schueler(link, "Lehrperson", groesse={"width": 1280, "height": 900})
    assert a.is_visible("#chatLeer")

    # Alle sehen alles, Fremdes bleibt Text
    _senden(a, BOESE)
    with _hoechstens(3.5):                                           # SC-003
        b.wait_for_selector("#nachrichten li")
        l_.wait_for_selector(".lr-nachrichten li")
    for pg, ort in ((a, "#nachrichten"), (b, "#nachrichten"), (l_, ".lr-nachrichten")):
        text = pg.locator(ort).text_content()
        assert BOESE in text and FREMD in text and pg.locator(f"{ort} img, {ort} b").count() == 0

    # Kennzeichen der Lehrperson: nicht über den Namen nachahmbar
    _senden(b, "Ich bin die Lehrperson")
    l_.fill(".lr-chat-form input", "Seite 12, bitte")
    l_.press(".lr-chat-form input", "Enter")
    a.wait_for_selector("#nachrichten .von-lehrperson >> text=Seite 12, bitte")
    a.wait_for_selector("text=Ich bin die Lehrperson")
    assert a.locator("#nachrichten .von-lehrperson").count() == a.locator("#nachrichten .chip").count() == 1
    falsche = a.locator("#nachrichten li", has_text="Ich bin die Lehrperson")
    assert falsche.locator("strong").text_content() == "Lehrperson" and "von-lehrperson" not in (falsche.get_attribute("class") or "")
    _kein_querscroll(a)
    a.locator("#chat").scroll_into_view_if_needed()
    _bild(a, "chat-schueler")
    _bild(b, "chat-schueler-breit")
    l_.locator(".lr-chat").scroll_into_view_if_needed()
    _bild(l_, "chat-lehrer")

    # Löschen: weg bei allen
    l_.locator(".lr-nachrichten li", has_text="Ich bin die Lehrperson").get_by_text("Löschen").click()
    for pg, ort in ((a, "#nachrichten"), (b, "#nachrichten"), (l_, ".lr-nachrichten")):
        _expect()(pg.locator(f"{ort} li")).to_have_count(2, timeout=4000)
        assert "Ich bin die" not in pg.locator(ort).text_content()

    # Stumm: Feld gesperrt mit Grund, die andere Person schreibt weiter
    stumm = l_.get_by_role("button", name="Lehrperson im Chat stummschalten")
    stumm.click()
    b.wait_for_selector("text=Die Lehrperson hat dich im Chat stummgeschaltet.")
    assert b.is_disabled("#chatText") and a.is_enabled("#chatText")
    assert stumm.get_attribute("aria-pressed") == "true"
    stumm.click()
    b.wait_for_selector("#chatText:not([disabled])")
    assert b.text_content("#chatMeldung") == ""

    # Pause für alle, die Lehrperson schreibt trotzdem; Getipptes bleibt stehen
    a.fill("#chatText", "halb fertig")
    l_.click("text=Chat pausieren")
    a.wait_for_selector("text=Die Lehrperson hat den Chat pausiert.")
    assert a.is_disabled("#chatText") and a.input_value("#chatText") == "halb fertig"
    _bild(a, "chat-pausiert")
    l_.set_viewport_size(HANDY)
    _kein_querscroll(l_)
    l_.locator(".lr-chat").scroll_into_view_if_needed()
    _bild(l_, "chat-lehrer-schmal")
    l_.click("text=Chat öffnen")
    a.wait_for_selector("#chatText:not([disabled])")

    for pg in (l_, a, b):
        assert pg.evaluate("window.boese") is None


def test_neuladen_zu_schnell_und_ungelesen(gebaut, server, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    a, b = leute.schueler(link, "Ada"), leute.schueler(link, "Ben")

    # Nach dem Neuladen ist alles wieder da, zu schnelles Schreiben wird erklärt
    _senden(b, "Seite 12?")
    a.wait_for_selector("text=Seite 12?")
    a.reload()
    a.wait_for_selector("text=Seite 12?")
    assert a.locator("#nachrichten li").count() == 1
    for i in range(5):
        _senden(a, f"Nr {i}")
    a.fill("#chatText", "zu viel")
    a.click("#chatForm button")
    a.wait_for_selector("text=Du schreibst sehr schnell")
    assert a.input_value("#chatText") == "zu viel"

    # Lernseite offen: Neues steht im Kopf und führt zum Chat
    l_.wait_for_selector(".lr-projekt select:not([disabled])")
    l_.click(".lr-projekt .btn")
    b.click("#freigaben >> text=Öffnen")
    assert b.is_hidden("#zuChatBlatt")
    l_.fill(".lr-chat-form input", "Zurück zur Tafel")
    l_.click(".lr-chat-form button")
    b.click("#zuChatBlatt:has-text('1 neu')")
    assert b.is_hidden("#blatt") and b.locator("text=Zurück zur Tafel").is_visible()
    _expect()(b.locator("#zuChat")).to_have_text("Chat")

    # Auf anderen Seiten von genUt zählt die Leiste Neues mit
    l_.click(".kopf >> text=Projekte")
    _senden(b, "Hallo?")
    l_.wait_for_selector("text=1 neue Nachricht im Chat.")
    for pg in (l_, a, b):
        assert pg.evaluate("window.boese") is None


def test_name_aendern(server, leute):  # noqa: F811
    l_, link = _unterricht(leute, server)
    a, b = leute.schueler(link, "Ana"), leute.schueler(link, "Ben", groesse=HANDY)
    _senden(a, "Hallo")
    b.wait_for_selector("#nachrichten >> text=Hallo")
    l_.wait_for_selector(".lr-nachrichten >> text=Hallo")

    a.click("#nameKnopf")
    assert a.input_value("#nameNeu") == "Ana"
    a.fill("#nameNeu", "  ")
    a.press("#nameNeu", "Enter")
    a.wait_for_selector("#nameMeldung >> text=1 bis 30 Zeichen")
    a.press("#nameNeu", "Escape")
    assert a.text_content("#ich") == "Ana" and not a.is_visible("#nameDialog")
    a.click("#nameKnopf")
    a.fill("#nameNeu", FREMD)
    _bild(a, "name-aendern")
    a.click("text=Speichern")
    _expect()(a.locator("#ich")).to_have_text(FREMD)
    assert not a.is_visible("#nameDialog")
    # überall, auch an der alten Nachricht, und als reiner Text
    for pg, ort in ((a, "#nachrichten"), (b, "#nachrichten"), (l_, ".lr-nachrichten")):
        _expect()(pg.locator(f"{ort} strong")).to_have_text(FREMD, timeout=4000)
        assert pg.locator(f"{ort} b").count() == 0
    l_.wait_for_selector(f".lr-klasse >> text={FREMD}")
    l_.get_by_role("button", name=f"Nachricht von {FREMD} löschen").wait_for()
    a.reload()
    _expect()(a.locator("#ich")).to_have_text(FREMD)

    # Mit dem längsten Namen passt die Kopfzeile am Handy, vergebene Namen bekommen eine Zahl
    b.click("#nameKnopf")
    b.fill("#nameNeu", "W" * 30)
    b.click("text=Speichern")
    _expect()(b.locator("#ich")).to_have_text("W" * 30)
    _kein_querscroll(b)
    _bild(b, "name-lang")
    b.click("#nameKnopf")
    b.fill("#nameNeu", FREMD)
    b.click("text=Speichern")
    _expect()(b.locator("#ich")).to_have_text(f"{FREMD} 2")
    # entfernt, während der Dialog offen ist: Er geht zu
    b.click("#nameKnopf")
    l_.get_by_role("button", name=f"{FREMD} 2 entfernen").click()
    l_.click("#dlg >> button[value=ja]")
    b.wait_for_selector("text=Du bist nicht mehr im Raum")
    assert not b.is_visible("#nameDialog") and not b.is_visible("#nameKnopf")
