"""Wettersymbole, 18 x 20 Pixel, mit neun Bewegungsphasen."""
from PIL import Image, ImageDraw

PHASEN, TEMPO, STAND = 9, 330, 3   # Anzahl, Millisekunden je Phase, Phase fuer das Standbild
SONNE, STRAHL, MOND, STERN, MATT = (255, 200, 40), (255, 140, 40), (240, 230, 160), (255, 255, 255), (70, 75, 95)
TROPFEN, TROPFEN2, EIS = (70, 170, 255), (40, 120, 215), (170, 235, 255)
# Wolken: Licht, Mitte, Schatten
HELL = ((226, 234, 246), (196, 206, 224), (150, 162, 188))
GRAU = ((158, 170, 194), (128, 140, 164), (94, 104, 130))
DUNKEL = ((112, 122, 148), (86, 95, 120), (60, 68, 92))
BLITZHELL = ((230, 230, 215), (165, 170, 185), (110, 116, 138))
WIND = ["........aa.......", ".......a..a......", "..........a......", "aaaaaaaaaa.......", ".................",
        ".............bb..", "............b..b.", "...............b.", "..bbbbbbbbbbbbb..", ".................",
        "cccccccccc.......", "..........c......", ".......c..c......", "........cc......."]
WINDFARBE = {"a": (220, 240, 250), "b": (150, 205, 235), "c": (110, 165, 205)}
BLITZ = ["...gg", "..gg.", ".gg..", "ggggg", "..gg.", ".gg..", ".g..."]


def _form(klein: bool):
    b = Image.new("L", (20, 12))
    d = ImageDraw.Draw(b)
    kreise, kasten = (((3, 0, 9, 6), (0, 2, 5, 7), (7, 2, 12, 7)), (2, 4, 10, 7)) if klein else \
                     (((4, 0, 11, 7), (0, 3, 6, 9), (9, 2, 16, 9)), (3, 5, 13, 9))
    for k in kreise:
        d.ellipse(k, 255)
    d.rectangle(kasten, 255)
    return {(i, j) for i in range(20) for j in range(12) if b.getpixel((i, j))}


GROSS, KLEIN = _form(False), _form(True)


def _wolke(d, x, y, farben, klein=False, rand=False):
    form, h = (KLEIN, 8) if klein else (GROSS, 10)
    if rand:  # schwarzer Rand, damit sich die Wolke von Sonne, Mond oder zweiter Wolke abhebt
        for i, j in form:
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    if (i + a, j + b) not in form:
                        d.point((x + i + a, y + j + b), (0, 0, 0))
    for i, j in form:
        ueber = next(k for k in range(12) if (i, j - k - 1) not in form)
        if j == h - 1 or j == h - 2 and i > (6 if klein else 9):
            f = farben[2]
        else:
            f = farben[0] if ueber == 0 or ueber == 1 and (i - 1, j - 1) not in form else farben[1]
        d.point((x + i, y + j), f)


def _sonne(d, cx, cy, p):
    d.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), SONNE)
    schraeg = p in (3, 4, 5, 6)  # Strahlen wechseln sich ab
    e = 6 if schraeg else 7
    for a, b in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        d.line((cx + a * 6, cy + b * 6, cx + a * e, cy + b * e), STRAHL)
    e = 6 if schraeg else 5
    for a in (-1, 1):
        for b in (-1, 1):
            d.line((cx + a * 5, cy + b * 5, cx + a * e, cy + b * e), STRAHL)


def _mond(d, cx, cy, r):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), MOND)
    d.ellipse((cx - r + 4, cy - r - 2, cx + r + 4, cy + r - 2), (0, 0, 0))


def _fallen(im, x, y, p, tempo, teile, art, laenge=3, farbe=TROPFEN):
    """Teile (Spalte, Versatz) fallen unter der Wolke und beginnen oben neu."""
    e = Image.new("RGB", im.size)
    d = ImageDraw.Draw(e)
    for a, versatz in teile:
        px, py = x + a, y + 10 + (versatz + p * tempo) % PHASEN
        if art == "flocke":
            px += (p + versatz) % 4 > 1
            d.line((px - 1, py, px + 1, py), STERN)
            d.line((px, py - 1, px, py + 1), STERN)
        elif art == "korn":
            d.rectangle((px, py, px + 1, py + 1), EIS)
            d.point((px, py), STERN)
        else:
            d.line((px, py, px - 1, py + laenge - 1), farbe)
    k = (x - 1, y + 10, x + 19, y + 19)
    teil = e.crop(k)
    im.paste(teil, k[:2], teil.convert("L").point(lambda v: 255 if v else 0))


def zeichne(im: Image.Image, x: int, y: int, art: str, p: int = STAND):
    d, p = ImageDraw.Draw(im), p % PHASEN
    zug = (0, 1, 1, 2, 2, 2, 1, 1, 0)[p]
    if art == "clear-day":
        _sonne(d, x + 9, y + 8, p)
    elif art == "clear-night":
        _mond(d, x + 8, y + 8, 6)
        if p != 4:
            d.line((x + 14, y + 3, x + 16, y + 3), (200, 205, 220))
            d.line((x + 15, y + 2, x + 15, y + 4), (200, 205, 220))
        else:
            d.point((x + 15, y + 3), STERN)
        d.point((x + 13, y + 8), MATT if p in (1, 2) else STERN)
        d.point((x + 17, y + 12), MATT if p in (6, 7) else STERN)
    elif art == "partly-cloudy-day":
        _sonne(d, x + 11, y + 7, p)
        _wolke(d, x + zug, y + 9, HELL, True, True)
    elif art == "partly-cloudy-night":
        _mond(d, x + 11, y + 5, 5)
        _wolke(d, x + zug, y + 10, HELL, True, True)
        d.point((x + 16, y + 2), MATT if p in (2, 3) else STERN)
        d.point((x + 3, y + 4), MATT if p in (6, 7) else STERN)
    elif art == "fog":
        _wolke(d, x + 1, y, GRAU)
        for i, (a, b) in enumerate(((2, 15), (1, 12), (4, 17))):
            v = (zug - 1) * (1 if i % 2 else -1)
            z = y + 11 + i * 2 + i // 2
            d.line((x + a + v, z, x + b + v, z), (175, 185, 205))
    elif art == "wind":
        for j, reihe in enumerate(WIND):
            for i, z in enumerate(reihe):
                if z != ".":
                    f = WINDFARBE[z]
                    if j in (3, 8, 10) and (i - p * 2 - j) % PHASEN in (0, 1):  # Luecken wandern mit
                        f = tuple(v // 4 for v in f)
                    d.point((x + 1 + i, y + 2 + j), f)
    elif art == "drizzle":
        _wolke(d, x + 1, y, HELL)
        _fallen(im, x, y, p, 1, ((6, 0), (11, 5), (16, 2)), "tropfen", 2)
    elif art == "rain":
        _wolke(d, x + 1, y, GRAU)
        _fallen(im, x, y, p, 2, ((5, 0), (8, 5), (11, 2), (14, 7), (16, 3)), "tropfen")
    elif art == "heavy":
        _wolke(d, x + 1, y, DUNKEL)
        _fallen(im, x, y, p, 3, ((6, 1), (10, 6), (14, 3)), "tropfen", 3, TROPFEN2)
        _fallen(im, x, y, p, 3, ((4, 0), (8, 4), (12, 8), (16, 5)), "tropfen", 4)
    elif art == "sleet":
        _wolke(d, x + 1, y, GRAU)
        _fallen(im, x, y, p, 2, ((8, 0), (16, 5)), "tropfen")
        _fallen(im, x, y, p, 1, ((4, 2), (12, 6)), "flocke")
    elif art == "snow":
        _wolke(d, x + 1, y, HELL)
        _fallen(im, x, y, p, 1, ((4, 0), (9, 5), (14, 2)), "flocke")
    elif art == "hail":
        _wolke(d, x + 1, y, DUNKEL)
        _fallen(im, x, y, p, 3, ((3, 0), (7, 5), (11, 2), (15, 7)), "korn")
    elif art == "thunderstorm":
        _wolke(d, x + 1, y, BLITZHELL if p in (2, 5) else DUNKEL)
        _fallen(im, x, y, p, 2, ((4, 0), (15, 5), (17, 1)), "tropfen")
        if p in (2, 3, 5):
            for j, reihe in enumerate(BLITZ):
                for i, z in enumerate(reihe):
                    if z == "g":
                        d.point((x + 7 + i, y + 10 + j), SONNE)
    else:
        _wolke(d, x + 4 + zug, y + 1, GRAU, True)
        _wolke(d, x + 1 - (p in (2, 3, 4, 5)), y + 5, HELL, False, True)
