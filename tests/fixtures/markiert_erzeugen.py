"""Erzeugt ein Testblatt für „Nur Markiertes übernehmen“ (Feature 012, quickstart „Handprobe mit echter KI“).

    .venv/bin/python tests/fixtures/markiert_erzeugen.py /pfad/blatt.png

Ein weißes A4-Blatt mit unterstrichener Überschrift und zehn nummerierten Aufgaben. Aufgabe 3 ist mit gelbem
Textmarker hinterlegt, Aufgabe 5 eingekreist, Aufgabe 8 hat einen Stern am Rand. Die Überschrift ist nur
unterstrichen und gilt nicht als Markierung. Keine KI, nur Pillow.
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

BREITE, HOEHE = 1240, 1754
RAND = 150
ZEILE = 38
ABSTAND = 60          # zwischen zwei Aufgaben
KOPF = 240            # y der ersten Aufgabe

AUFGABEN = [
    "Berechne die Masse von 0,50 mol Natriumchlorid.",
    "Wie viele Teilchen sind in 2,0 mol Wasser enthalten?",
    "Stelle die Reaktionsgleichung für die Verbrennung von Propan auf.",
    "Welches Volumen hat 1,0 mol Gas bei Normbedingungen?",
    "Bestimme die Stoffmenge von 36 g Wasser.",
    "Erkläre, warum bei der Neutralisation Wärme frei wird.",
    "Berechne die Konzentration einer Lösung mit 4,0 g NaOH in 250 mL.",
    "Gib die Oxidationszahlen in Kaliumpermanganat an.",
    "Nenne drei Merkmale einer Redoxreaktion.",
    "Wie lautet das Massenwirkungsgesetz für die Ammoniaksynthese?",
]
ZWEITE_ZEILE = "Rechne mit Zwischenschritten, Einheit nicht vergessen."


def _schrift(groesse: int):
    for name in ("DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
                 "/Library/Fonts/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(name, groesse)
        except OSError:
            continue
    return ImageFont.load_default(groesse)


def _stern(zeichner: ImageDraw.ImageDraw, mitte: tuple[int, int], r: int, farbe) -> None:
    import math
    punkte = []
    for i in range(10):
        winkel = -math.pi / 2 + i * math.pi / 5
        radius = r if i % 2 == 0 else r * 0.4
        punkte.append((mitte[0] + radius * math.cos(winkel), mitte[1] + radius * math.sin(winkel)))
    zeichner.polygon(punkte, fill=farbe)


def erzeugen(ziel: Path) -> Path:
    bild = Image.new("RGB", (BREITE, HOEHE), "white")
    d = ImageDraw.Draw(bild)
    titel, text = _schrift(54), _schrift(28)
    d.text((RAND, 100), "Übungsblatt Stöchiometrie", fill=(20, 20, 20), font=titel)
    breite = d.textlength("Übungsblatt Stöchiometrie", font=titel)
    d.line([(RAND, 172), (RAND + breite, 172)], fill=(20, 20, 20), width=4)      # unterstrichen, aber keine Markierung

    felder = {}
    y = KOPF
    for nr, aufgabe in enumerate(AUFGABEN, 1):
        d.text((RAND, y), f"{nr}. {aufgabe}", fill=(20, 20, 20), font=text)
        d.text((RAND + 40, y + ZEILE), ZWEITE_ZEILE, fill=(60, 60, 60), font=text)
        breit = max(d.textlength(f"{nr}. {aufgabe}", font=text), 40 + d.textlength(ZWEITE_ZEILE, font=text))
        felder[nr] = (RAND - 10, y - 8, int(RAND + breit + 12), y + 2 * ZEILE + 8)
        y += 2 * ZEILE + ABSTAND

    # Markierungen: halbtransparent gelb (Aufgabe 3), roter Ellipsen-Umriss (5), Stern am Rand (8)
    gelb = Image.new("RGB", bild.size, "white")
    ImageDraw.Draw(gelb).rectangle(felder[3], fill=(255, 238, 60))
    bild = ImageChops.multiply(bild, gelb)          # wie ein Textmarker: die Schrift bleibt dunkel
    d = ImageDraw.Draw(bild)
    x0, y0, x1, y1 = felder[5]
    d.ellipse((x0 - 50, y0 - 14, x1 + 20, y1 + 14), outline=(200, 30, 30), width=5)
    _stern(d, (RAND - 70, (felder[8][1] + felder[8][3]) // 2), 24, (20, 20, 20))

    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    bild.save(ziel)
    return ziel


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Aufruf: python tests/fixtures/markiert_erzeugen.py <ziel.png>")
    print(erzeugen(Path(sys.argv[1])))
