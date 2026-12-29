import os
import shutil
from pathlib import Path

import pytest

# Kein Test räumt Protokolle auf (Feature 013): `dev/projekte` enthält Rustams echte Projekte. Als Umgebungsvariable
# und schon beim Import, damit es auch für Server in eigenen Prozessen und modulweite Fixtures gilt.
# Nur tests/test_protokolle.py schaltet es mit einem Projektordner in `tmp_path` gezielt ein.
os.environ["GENUT_OHNE_AUFRAEUMEN"] = "1"
# Kein Test (auch kein eigener Serverprozess) fragt GitHub nach neuen Versionen (Feature 015).
os.environ["GENUT_RELEASE_QUELLE"] = ""
# Alle Tests laufen auf Deutsch, auch auf einem englischen Rechner; Sprachtests stellen selbst um (Feature 017).
os.environ["GENUT_SPRACHE"] = "de"

from genut.schema import Dokument
from starlette.testclient import TestClient

_client_init = TestClient.__init__


def _client_wie_die_oberflaeche(self, app, base_url=None, *args, headers=None, **kw):
    """`TestClient(app)` spricht genUt an wie die eigene Oberfläche, sonst lehnt der Türsteher alles ab
    (genut/schutz.py). Wer `base_url` oder `headers` selbst setzt, bekommt genau das."""
    if base_url is None and headers is None:
        headers = {"X-Genut": "1"}
    _client_init(self, app, base_url or "http://127.0.0.1:8765", *args, headers=headers, **kw)


TestClient.__init__ = _client_wie_die_oberflaeche


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config):
    """`-n auto` (steht in `addopts`) nimmt ca. 45 % der Threads: die UI-Tests starten dazu noch Browser und Server,
    mit mehr Workern lag der Rechner bei 100 %. Überschreiben: `-n 4` oder `-n0` (seriell, z. B. für `--pdb`);
    `PYTEST_XDIST_AUTO_NUM_WORKERS` hat Vorrang."""
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None
    return max(1, int((os.cpu_count() or 2) * 0.45))


def pytest_configure(config):
    """Worker laufen mit niedrigerer Priorität (erben auch Browser und Server der UI-Tests): der Desktop bleibt flüssig."""
    if os.environ.get("PYTEST_XDIST_WORKER") and hasattr(os, "nice"):
        os.nice(10)


FIX = Path(__file__).parent / "fixtures" / "integral"


@pytest.fixture
def doc() -> Dokument:
    return Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8"))


@pytest.fixture
def projekte(tmp_path, monkeypatch):
    monkeypatch.setenv("GENUT_PROJEKTE", str(tmp_path / "projekte"))
    return tmp_path / "projekte"


@pytest.fixture
def projekt_mit_inhalt(projekte):
    from genut.projekt import Projekt

    p = Projekt.anlegen("Test Integral")
    shutil.copy(FIX / "fotos" / "001.jpg", p.fotos / "001.jpg")
    p.inhalt_speichern(Dokument.model_validate_json((FIX / "inhalt.json").read_text(encoding="utf-8")))
    return p


@pytest.fixture(autouse=True)
def ohne_ki_quelle(monkeypatch):
    """Kein Test fragt echte KIs ab (Constitution VII): `ki_bereit` liefert None, außer der Test
    registriert selbst eine Fake-Quelle."""
    import genut.server  # noqa: F401  Module vorher einhängen, sonst registriert erst der Test-Import die Quelle
    from genut import funktionen

    monkeypatch.setattr(funktionen, "_ki_quelle", None)


@pytest.fixture(autouse=True)
def hinweise_bestaetigt(request, monkeypatch):
    """Alle Hinweise (Feature 010) gelten als bestätigt, sonst bräche jeder Test, der einen Vorgang startet, mit 409.
    Tests der Sperre selbst tragen `@pytest.mark.ohne_hinweise`. (`pruefen` wird ersetzt statt `zustand.json` zu
    schreiben, damit kein Test den Projektordner des Rechners anfasst.)"""
    if request.node.get_closest_marker("ohne_hinweise") is None:
        from genut import hinweise

        monkeypatch.setattr(hinweise, "pruefen", lambda ki: None)


def projekt_fach_setzen(projekt, name: str, profil: str = "wissen", aktiv: bool = True) -> str:
    """Eigenes Fach (Feature 014) anlegen und das Projekt darauf umstellen; liefert den Schlüssel."""
    from genut import faecherwahl

    key = faecherwahl.eigenes_anlegen(name, "", profil).key
    if not aktiv:
        w = faecherwahl.laden()
        faecherwahl.setzen(w.schulform, w.fachrichtung, [k for k in w.aktiv if k != key])
    m = projekt.meta()
    m.fach = key
    projekt.meta_speichern(m)
    if projekt.inhalt_pfad.exists():
        doc = projekt.inhalt()
        doc.projekt.fach = key
        projekt.inhalt_speichern(doc)
    return key


def alle_hinweise_bestaetigen(projekte=None) -> None:
    """Für Tests mit einem **eigenen Serverprozess** (Playwright): dort greift die Ersetzung von `hinweise.pruefen`
    nicht. Schreibt `zustand.json` in den Projektordner `projekte` bzw. den gerade gültigen (`GENUT_PROJEKTE`).
    Auch der Dialog „Deine Schule“ (Feature 014) gilt als gesehen (`faecher.json`), er läge sonst über jeder Seite."""
    from genut import faecherwahl, hinweise

    alt = os.environ.get("GENUT_PROJEKTE")
    if projekte is not None:
        os.environ["GENUT_PROJEKTE"] = str(projekte)
    try:
        for kennung, h in hinweise.alle().items():
            hinweise.bestaetigen(kennung, h.version)
        faecherwahl.spaeter()
    finally:
        if projekte is not None:
            if alt is None:
                os.environ.pop("GENUT_PROJEKTE", None)
            else:
                os.environ["GENUT_PROJEKTE"] = alt


@pytest.fixture(autouse=True)
def env_nicht_im_projekt(tmp_path, monkeypatch):
    """`genut.env_datei.pfad()` zeigt in jedem Test in einen Temp-Ordner: kein Test fasst Rustams echte `.env` an."""
    from genut import env_datei

    monkeypatch.setattr(env_datei, "pfad", lambda: tmp_path / ".env")


from tests.fixtures.fake_cli_bin import fake_cli  # noqa: E402,F401  (Fixture für die CLI-Programme, siehe dort)
