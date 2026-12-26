"""Weitere Symbole: Warnungen, Glocke, Kalender, Haken und Wellen. Phasen wie in symbole.py."""
import math
from PIL import Image, ImageDraw
from . import symbole
from .symbole import PHASEN

WEISS, BLAU, TIEFBLAU, GELB, ORANGE = (255, 255, 255), (70, 170, 255), (24, 84, 150), (255, 200, 40), (255, 140, 40)
EIS, AUGE = (170, 235, 255), (20, 20, 30)
FLOCKE = [".....#.....", "...#.#.#...", "....###....", ".#...#...#.", "..#..#..#..", "###########", "..#..#..#..",
          ".#...#...#.", "....###....", "...#.#.#...", ".....#....."]
KREUZ = [".#.", "###", ".#."]
GLOCKE = ["......##......", ".....#gg#.....", "....gggggg....", "...ghggggdg...", "...ghggggdg...", "...ghggggdg...",
          "..ghgggggddg..", "..ghgggggddg..", ".ghggggggdddg.", "gggggggggggggg", "..............", ".....kkkk.....", "......kk......"]
GLOCKENFARBE = {"g": GELB, "h": (255, 238, 150), "d": (205, 140, 20), "#": (255, 225, 110), "k": (205, 140, 20)}
KALENDER = ["..w......w..", "rrwrrrrrrwrr", "rrwrrrrrrwrr", "rrrrrrrrrrrr", "wwwwwwwwwwww", "wwgwgwwgwgww", "wwwwwwwwwwww",
            "wwgwgwwgwgww", "wwwwwwwwwwww", "wwgwgwwwwwww", "wwwwwwwwwwww"]
LIEFER = (255, 128, 0)
ROLLER = ["...........hhh......",
          "..........hhhhh.....",
          "..........hhvvv.....",
          "..bbbbbb...kkk......",
          "..bwbbwb..jjjj......",
          "..bbwwbb..jjjjj..l..",
          "..bbbbbb..jjjj.j.l..",
          "..bbbbbb..jjj..jjg..",
          ".rrrrrrrrhppp...rg..",
          "rrrrrrrrrrppp..rrr..",
          "rrrrrrrrrrrpprrrrr..",
          "..rrr..rrrrrrrrr.r..",
          ".sssss.........sssss",
          ".ss.ss.........ss.ss",
          ".sssss.........sssss",
          "..sss...........sss."]
ROLLERFARBE = {"h": (235, 70, 60), "v": (120, 190, 235), "k": (240, 200, 165), "j": (70, 120, 220), "b": LIEFER, "w": (255, 240, 220),
               "r": (210, 55, 50), "p": (60, 65, 95), "l": (255, 230, 130), "g": (180, 185, 200), "s": (150, 158, 180)}
WARNARTEN = (("gewitter", "thunderstorm"), ("tauwetter", "tauwetter"), ("schnee", "snow"), ("glätte", "glaette"), ("glatteis", "glaette"),
             ("frost", "frost"), ("hitze", "hitze"), ("nebel", "fog"), ("regen", "heavy"), ("bö", "wind"), ("sturm", "wind"), ("orkan", "wind"), ("wind", "wind"))


def _muster(d, x, y, muster, farben):
    for j, reihe in enumerate(muster):
        for i, z in enumerate(reihe):
            if z in farben:
                d.point((x + i, y + j), farben[z])


def _strahlen(d, x, y, p):
    """Kleine Sonne mit Mittelpunkt (x, y)."""
    d.ellipse((x - 3, y - 3, x + 3, y + 3), GELB)
    for q in ((0, -5), (0, 5), (-5, 0), (5, 0)) if p < 5 else ((-4, -4), (4, -4), (-4, 4), (4, 4)):
        d.point((x + q[0], y + q[1]), ORANGE)


def _thermometer(d, x, y, voll, farbe):
    glas, rand = (60, 66, 85), (200, 208, 225)
    d.rounded_rectangle((x, y, x + 5, y + 12), 2, glas, rand)
    d.ellipse((x - 2, y + 9, x + 7, y + 18), glas, rand)
    d.ellipse((x, y + 11, x + 5, y + 16), farbe)
    d.rectangle((x + 2, y + 12 - voll, x + 3, y + 13), farbe)
    for i in range(3):
        d.point((x + 8, y + 2 + i * 3), (150, 160, 180))


def warnart(ereignis: str) -> str | None:
    name = ereignis.lower()
    return next((a for wort, a in WARNARTEN if wort in name), None)


def warnung(im: Image.Image, y: int, art: str, p: int):
    """Bild zur Warnung, waagerecht in der Mitte, 19 Pixel hoch."""
    d, p = ImageDraw.Draw(im), p % PHASEN
    if art == "glaette":
        _muster(d, 26, y + 2, FLOCKE, {"#": EIS})
        if p in (2, 3):
            d.line((35, y + 1, 36, y + 2), WEISS)
        d.line((19, y + 16, 44, y + 16), (90, 150, 190))
        d.line((22 + p, y + 16, 26 + p, y + 16), WEISS)
    elif art == "frost":
        _thermometer(d, 25, y, 2 + (p in (4, 5, 6)), BLAU)
        _muster(d, 36, y + 3 + p // 5, KREUZ, {"#": WEISS})
        _muster(d, 40, y + 10 - p // 5, KREUZ, {"#": EIS})
    elif art == "hitze":
        _thermometer(d, 25, y, 8 + (p in (3, 4, 5, 6)), (255, 70, 60))
        _strahlen(d, 41, y + 6, p)
    elif art == "tauwetter":
        schnee, schatten, hut, breit = (235, 242, 252), (170, 188, 215), (70, 60, 75), int(p > 4)
        d.ellipse((17 - breit, y + 15, 41 + breit, y + 19), TIEFBLAU)
        d.line((20, y + 16, 38, y + 16), BLAU)
        for k in ((22, y + 8, 36, y + 17), (25, y + 2, 33, y + 10)):
            d.ellipse(k, schnee)
            d.arc(k, 0, 100, schatten)
        d.rectangle((26, y, 32, y + 2), hut)
        d.line((24, y + 3, 34, y + 3), hut)
        for q in ((28, 5), (31, 5), (29, 12), (29, 14)):
            d.point((q[0], y + q[1]), AUGE)
        d.line((29, y + 7, 33, y + 7), ORANGE)
        for x, o in ((22, 0), (37, 5)):
            t = y + 8 + (o + p) % 9
            d.line((x, t, x, t + 1), BLAU)
        _strahlen(d, 45, y + 4, p)
    else:
        symbole.zeichne(im, 23, y, art, p)


def glocke(d, p: int):
    v = (0, 1, 2, 1, 0, -1, -2, -1, 0)[p % PHASEN]
    for j, reihe in enumerate(GLOCKE):
        _muster(d, 25 - round(v * (j - 1) / 11 * 1.5), 15 + j, [reihe], GLOCKENFARBE)
    if abs(v) == 2:
        x = 43 if v < 0 else 20
        d.line((x, 18, x, 22), (255, 238, 150))


def kalender(d, x: int, y: int, p: int):
    _muster(d, x, y, KALENDER, {"r": (235, 75, 70), "w": (235, 240, 248), "g": (150, 162, 188)})
    a, b = ((2, 5), (4, 5), (7, 5), (9, 5), (2, 7), (4, 7), (7, 7), (9, 7), (2, 9))[p % PHASEN]
    d.point((x + a, y + b), BLAU)


def haken(d, x: int, y: int, p: int):
    d.ellipse((x, y, x + 20, y + 20), (18, 60, 34), (76, 217, 100))
    punkte = ((5, 10), (6, 11), (7, 12), (8, 13), (9, 12), (10, 11), (11, 10), (12, 9), (13, 8), (14, 7), (15, 6))
    for a, b in punkte[:max(2, p % PHASEN * 4)]:
        d.rectangle((x + a, y + b, x + a + 1, y + b + 1), WEISS)


def wellen(d, y: int, unten: int, p: int):
    for x in range(1, 63):
        a = y + round(2 * (1 + math.sin((x + p * 2) * 2 * math.pi / 18)))
        d.line((x, a, x, unten), TIEFBLAU)
        d.point((x, a), (120, 200, 255))


def roller(d, p: int):
    """Lieferroller, der auf der Stelle faehrt. Die Strasse zieht vorbei."""
    p %= PHASEN
    for j, reihe in enumerate(ROLLER):
        _muster(d, 22, 13 + j + (p % 2 if j < 12 else 0), [reihe], ROLLERFARBE)
    for i in range(-1, 6):
        x = i * 14 - p * 14 // PHASEN
        d.line((x, 30, x + 7, 30), (90, 98, 120))
    for y, versatz in ((17, 0), (21, 5), (25, 9)):
        x = 16 - (p * 2 + versatz) % 12
        d.line((max(0, x), y, x + 4, y), (110, 120, 145))
