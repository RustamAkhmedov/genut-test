"""Kommandozeile.

python -m genut serve [--oeffnen]         Web-UI auf 127.0.0.1:8765, der Link zum Öffnen steht im Terminal
python -m genut render <ordner> [ziel]    inhalt.json in <ordner> prüfen und rendern (ohne KI)
python -m genut run <slug>                ganze Pipeline für ein Projekt im Terminal (ohne Kontrolle)
python -m genut neu <name> <fotos…>       Projekt anlegen und Fotos hinzufügen
"""
from __future__ import annotations

import argparse
import atexit
import sys
import threading
import webbrowser
from functools import partial
from pathlib import Path

from .installation import pid_datei_loeschen, pid_datei_schreiben


def _render(args):
    from .pruefer import elemente, pruefe
    from .render.renderer import rendern
    from .schema import Dokument

    ordner = Path(args.ordner)
    doc = Dokument.model_validate_json((ordner / "inhalt.json").read_text(encoding="utf-8"))
    ergebnis = pruefe(doc, set(elemente(doc)), ordner / "fotos")
    zaehl: dict[str, int] = {}
    for i, p in ergebnis.items():
        zaehl[p.status] = zaehl.get(p.status, 0) + 1
        if p.status in ("fehler", "nicht_pruefbar"):
            print(f"  {p.status:15} {i}: {' | '.join(p.meldungen)[:160]}")
    print("Prüfung:", zaehl)
    ziel = Path(args.ziel) if args.ziel else ordner / "out" / "index.html"
    schema = "standard"
    try:  # Projektwahl aus projekt.json, falls vorhanden (Testordner haben keine)
        import json
        schema = json.loads((ordner / "projekt.json").read_text(encoding="utf-8")).get("einstellungen", {}).get("farbschema", "standard")
    except (OSError, ValueError, AttributeError):
        pass
    info = rendern(doc, ordner / "fotos", ordner.name, ziel, ordner / "diagramme", schema)
    print(info["log"], "→", ziel)


def _run(args):
    from .pipeline import Pipeline
    from .projekt import Projekt

    p = Projekt.laden(args.slug)
    pl = Pipeline(p, log=lambda t, **k: print(f"[{t}]", k.get("text", ""), flush=True))
    pl.transkribieren(alle=False)
    for f in p.meta().fotos:
        if f.status == "transkribiert":
            pl.foto_status(f.datei, "kontrolliert")
    pl.generieren()


def _neu(args):
    from .pipeline import fotos_hinzufuegen
    from .projekt import Projekt

    p = Projekt.anlegen(args.name)
    fotos_hinzufuegen(p, [(Path(f).name, Path(f).read_bytes()) for f in args.fotos])
    print(p.slug)


def _laufende_oeffnen(host: str, port: int, oeffnen: bool):
    """Der Port ist belegt. Läuft dort dieses genUt, öffnet sich ein weiteres Fenster wie beim Symbol: Ohne Eintrag im System sind
    start.sh, start.bat und start.command der einzige Weg hinein. Endet es gerade, kommt der freie Port zurück, sonst `None`."""
    from . import zugang
    from .sprache import t

    adresse, rechner, lage = zugang.feste_adresse(host), "localhost" if host == "::1" else "127.0.0.1", "fremd"
    try:
        from .funktionen.fenster import start
        lage = start.port_uebernehmen(adresse, port)
    except ImportError:   # Version ohne App-Fenster
        pass
    if lage == "fremd":
        sys.exit(t("Port {port} ist belegt, vielleicht von einem anderen genUt. Beende es und versuch es noch einmal.", port=port))
    if lage != "eigen":
        return lage
    if oeffnen:
        print(t("genUt läuft schon. Es öffnet sich ein weiteres Fenster."), flush=True)
        start.weiteres_fenster(port, rechner)
    else:
        url = (zugang.lesen() or zugang.aktueller()).adresse(port, rechner)
        print(t("genUt läuft schon. Öffnen (der Link gilt einmal): {url}", url=url), flush=True)
    return None


def _serve(args):
    import uvicorn

    from . import zugang
    from .config import laden
    from .sprache import t

    cfg = laden()["server"]
    host, port = str(cfg["host"]), int(cfg["port"])
    if host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("server.host muss lokal sein (127.0.0.1)")
    sock = zugang.binden(zugang.feste_adresse(host), port)   # zuerst der Port: Schlüssel und PID gehören dem, der ihn hat
    if sock is None:
        sock = _laufende_oeffnen(host, port, args.oeffnen)
    if sock is None:
        return
    pid_datei_schreiben(port)
    atexit.register(pid_datei_loeschen)
    adresse = partial(zugang.aktivieren(port).adresse, port, "localhost" if host == "::1" else "127.0.0.1")
    atexit.register(zugang.loeschen)
    print(t("genUt öffnen (der Link gilt einmal): {url}", url=adresse()), flush=True)
    if args.oeffnen:   # im Hintergrund, mancher Browser kehrt erst beim Schließen zurück
        threading.Thread(target=webbrowser.open, args=(adresse(),), daemon=True).start()
    server = uvicorn.Server(uvicorn.Config("genut.server:app", host=host, port=port, log_level="info"))
    try:
        server.run(sockets=[sock])
    except KeyboardInterrupt:
        pass


def main(argv=None):
    from . import funktionen
    from .config import STANDARD, laden

    try:
        cfg = laden()
    except Exception:  # noqa: BLE001  kaputte config.toml: jeder Befehl meldet sie selbst (`fenster` als Systemmeldung)
        cfg = {k: dict(v) for k, v in STANDARD.items()}
    ap = argparse.ArgumentParser(prog="genut")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--oeffnen", action="store_true", help="dazu der Standardbrowser")
    s.set_defaults(fn=_serve)
    r = sub.add_parser("render")
    r.add_argument("ordner")
    r.add_argument("ziel", nargs="?")
    r.set_defaults(fn=_render)
    u = sub.add_parser("run")
    u.add_argument("slug")
    u.set_defaults(fn=_run)
    n = sub.add_parser("neu")
    n.add_argument("name")
    n.add_argument("fotos", nargs="+")
    n.set_defaults(fn=_neu)
    funktionen.befehle_eintragen(sub, cfg)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
