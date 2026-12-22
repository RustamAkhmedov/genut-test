"""Symbol der App: `/symbol.svg` je Version, Favicon der Oberfläche, vollständige Symbol-Dateien (Feature 013, US5)."""
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from genut import server

SYMBOLE = server.WURZEL / "ui" / "symbol"


@pytest.fixture
def client():
    return TestClient(server.app)


@pytest.mark.parametrize("aktiv, datei", [
    (None, "genut.svg"), ("genut\n", "genut.svg"), ("schule\n", "genut.svg"), ("privat\n", "genut-privat.svg"),
])
def test_symbol_je_version(client, monkeypatch, tmp_path, aktiv, datei):
    marker = tmp_path / "AKTIV"
    if aktiv is not None:
        marker.write_text(aktiv, encoding="utf-8")
    monkeypatch.setattr(server, "VERSION_AKTIV", marker)
    r = client.get("/symbol.svg")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["cache-control"] == "max-age=86400"
    assert r.content == (SYMBOLE / datei).read_bytes()


def test_oberflaeche_nutzt_symbol_als_favicon(client):
    html = client.get("/ui/").text
    assert '<link rel="icon" type="image/svg+xml" href="/symbol.svg">' in html
    assert html.count('rel="icon"') == 1


@pytest.mark.parametrize("name", ["genut", "genut-privat"])
def test_symbol_dateien_vollstaendig(name):
    for n in (16, 32, 48, 64, 128, 256, 512):
        with Image.open(SYMBOLE / f"{name}-{n}.png") as bild:
            assert bild.size == (n, n) and bild.mode == "RGBA"
    with Image.open(SYMBOLE / f"{name}.ico") as ico:
        assert ico.info["sizes"] == {(n, n) for n in (16, 24, 32, 48, 64, 128, 256)}
    with Image.open(SYMBOLE / f"{name}.icns") as icns:
        assert icns.format == "ICNS" and max(g[0] * g[2] for g in icns.info["sizes"]) == 1024
