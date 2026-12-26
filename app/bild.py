"""Zeichnet die Folien als 64x64-Bilder."""
import math, unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from . import pegel as pg, symbole, zeichen

B = 64
_ttf = Path(__file__).parent / "fonts" / "Tiny5.ttf"
SCHRIFT = ImageFont.truetype(str(_ttf), 8)
ZEICHEN = set(TTFont(_ttf).getBestCmap())

WEISS, GRAU, DUNKEL = (255, 255, 255), (150, 160, 180), (45, 52, 70)
BLAU, GELB, ROT, ORANGE, TUERKIS = (70, 170, 255), (255, 200, 40), (255, 70, 70), (255, 140, 40), (60, 220, 190)
TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
TAGE_LANG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
ERSATZ = {"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "\u00a0": " ", "\u2011": "-", "\t": " ", "\n": " "}

ZIFFERN = {
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111", "3": "01110 10001 00001 00110 00001 10001 01110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "01110 10000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00001 01110",
    "-": "000 000 000 111 000 000 000", ":": "0 0 1 0 1 0 0", "°": "111 101 111 000 000 000 000",
    ",": "0 0 0 0 0 1 1",
    "%": "11001 11001 00010 00100 01000 10011 10011",
}


def sauber(text: str) -> str:
    """Emojis und unbekannte Zeichen entfernen, Akzente notfalls vereinfachen."""
    aus = []
    for z in unicodedata.normalize("NFC", text):
        z = ERSATZ.get(z, z)
        if ord(z) in ZEICHEN:
            aus.append(z)
        else:
            aus += [c for c in unicodedata.normalize("NFKD", z) if ord(c) in ZEICHEN and not unicodedata.combining(c)]
    return " ".join("".join(aus).split())


def breite(text: str) -> int:
    # letzte Leerspalte zaehlt nicht mit
    return max(0, round(SCHRIFT.getlength(text)) - 1)


def kuerzen(text: str, platz: int) -> str:
    if breite(text) <= platz:
        return text
    while text and breite(text + "…") > platz:
        text = text[:-1]
    return text.rstrip() + "…"


def umbrechen(text: str, platz: int, zeilen: int) -> list[str]:
    worte, erg = text.split(), []
    while worte and len(erg) < zeilen:
        if len(erg) == zeilen - 1:
            erg.append(kuerzen(" ".join(worte), platz))
            return erg
        zeile = ""
        while worte and breite((zeile + " " + worte[0]).strip()) <= platz:
            zeile = (zeile + " " + worte.pop(0)).strip()
        if not zeile:  # einzelnes Wort ist laenger als die Zeile: trennen
            w, n = worte[0], 1
            while n < len(w) and breite(w[:n + 1] + "-") <= platz:
                n += 1
            zeile, worte[0] = w[:n] + "-", w[n:]
        erg.append(zeile)
    return erg


class Flaeche:
    def __init__(self):
        self.bild = Image.new("RGB", (B, B))
        self.d = ImageDraw.Draw(self.bild)
        self.d.fontmode = "1"

    def text(self, x, y, t, farbe=WEISS, rechts=False, mitte=False):
        """y ist die Oberkante der Grossbuchstaben (5 Pixel hoch)."""
        if rechts:
            x -= breite(t)
        elif mitte:
            x -= breite(t) // 2
        self.d.text((x, y - 2), t, farbe, SCHRIFT)

    def gross(self, x, y, t, farbe=WEISS, s=2):
        for z in t:
            for j, reihe in enumerate(ZIFFERN[z].split()):
                for i, p in enumerate(reihe):
                    if p == "1":
                        self.d.rectangle((x + i * s, y + j * s, x + i * s + s - 1, y + j * s + s - 1), farbe)
            x += (len(ZIFFERN[z].split()[0]) + 1) * s
        return x


def gross_breite(t, s=2):
    return sum((len(ZIFFERN[z].split()[0]) + 1) * s for z in t) - s


def hell(farbe: str) -> tuple:
    """Kalenderfarbe so anheben, dass sie auf schwarzem Grund lesbar ist."""
    r, g, b = (int(farbe[i:i + 2], 16) for i in (1, 3, 5))
    licht = 0.3 * r + 0.59 * g + 0.11 * b
    if licht < 110:
        m = (110 - licht) / (255 - licht)
        r, g, b = (round(k + (255 - k) * m) for k in (r, g, b))
    return r, g, b


# ---------- Wettersymbole (20x18) ----------
def _temp_farbe(t):
    return (110, 190, 255) if t <= 0 else TUERKIS if t < 12 else GELB if t < 25 else ORANGE


def runden(t: float) -> int:
    """Kaufmaennisch: 8,5 wird 9. Pythons round() macht daraus 8."""
    return math.floor(t + 0.5)


def _grad(t) -> str:
    return f"{runden(t)}°"


# ---------- Folien; jede liefert eine Liste von Seiten ----------
def hinweis(kopf: str, text: str, farbe=GRAU) -> list[Image.Image]:
    f = Flaeche()
    f.text(2, 3, kuerzen(sauber(kopf), 60), farbe)
    f.d.line((0, 11, 63, 11), DUNKEL)
    zeilen = umbrechen(sauber(text), 60, 5)
    y = 38 - len(zeilen) * 4
    for z in zeilen:
        f.text(32, y, z, WEISS, mitte=True)
        y += 9
    return [f.bild]


def bewegt(seiten_je_phase) -> list[Image.Image]:
    """Ruft die Zeichenfunktion fuer jede Phase auf. Seiten, auf denen sich etwas bewegt,
    werden zu einem Streifen mit allen Phasen untereinander, wie bei einem GIF."""
    phasen = [seiten_je_phase(p) for p in range(symbole.PHASEN)]
    erg = []
    for seite in zip(*phasen):
        if all(x.tobytes() == seite[0].tobytes() for x in seite):
            erg.append(seite[0])
            continue
        streifen = Image.new("RGB", (B, B * len(seite)))
        for p, x in enumerate(seite):
            streifen.paste(x, (0, B * p))
        erg.append(streifen)
    return erg


WINDPFEIL = (["...#...", "...#...", "...#...", "...#...", ".#.#.#.", "..###..", "...#..."],
             [".......", ".....#.", "....#..", ".#.#...", ".##....", ".###...", "......."])


def himmelsrichtung(grad: float) -> int:
    """0 = Nord, 1 = Nordost ... 7 = Nordwest"""
    return math.floor(grad / 45 + 0.5) % 8


def windpfeil(d, x, y, woher: int, farbe):
    """Zeigt, wohin der Wind weht. Nordwind zeigt also nach unten."""
    m = WINDPFEIL[woher % 2]
    for _ in range(woher // 2):
        m = ["".join(z) for z in zip(*m[::-1])]
    for j, z in enumerate(m):
        for i, c in enumerate(z):
            if c == "#":
                d.point((x + i, y + j), farbe)


def wetter(daten: dict, ort: str, ansicht: str, heute: date, phase: int = symbole.STAND) -> list[Image.Image]:
    ort = ort.split(" (")[0]   # ohne Ortsnamen rueckt der Inhalt nach oben
    f = Flaeche()
    tage = [t for t in daten["tage"] if t["datum"] >= heute.isoformat()]
    if ansicht == "tage" and tage:
        f.text(32, 3, kuerzen(sauber(ort), 60), GRAU, mitte=True)
        for i, t in enumerate(tage[:3]):
            x, m = i * 22, i * 22 + 9
            tag = date.fromisoformat(t["datum"])
            f.text(m, 13 if ort else 5, "Heute" if tag == heute else TAGE[tag.weekday()], WEISS, mitte=True)
            symbole.zeichne(f.bild, x, 21 if ort else 17, t["icon"], phase)
            for y, wert, farbe in ((42, t["max"], _temp_farbe(t["max"])), (51, t["min"], GRAU)):
                z = _grad(wert)
                f.gross(m + 1 - gross_breite(z, 1) // 2, y, z, farbe, 1)
            if t["regen"] is not None:
                f.d.rectangle((x + 1, 61, x + 17, 62), DUNKEL)
                b = round(17 * t["regen"] / 100)
                if b:
                    f.d.rectangle((x + 1, 61, x + b, 62), BLAU)
        return [f.bild]
    f.text(32, 3, kuerzen(sauber(ort), 60), GRAU, mitte=True)
    t = daten["temperatur"]
    if t is None and tage:
        t = tage[0]["max"]
    oben = 10 if ort else 3
    symbole.zeichne(f.bild, 3, oben, daten["icon"], phase)
    if t is not None:
        s = _grad(t)
        gr = 1 if gross_breite(s) > 40 else 2
        f.gross(63 - gross_breite(s, gr), oben + 2, s, _temp_farbe(t), gr)
    linie = 31 if ort else 26
    f.d.line((0, linie, 63, linie), DUNKEL)
    y1, y2, y3 = (34, 44, 55) if ort else (31, 42, 54)
    if tage:
        h = tage[0]
        # Pfeil hoch = Hoechstwert, Pfeil runter = Tiefstwert
        f.d.polygon(((2, y1 + 5), (4, y1 + 3), (6, y1 + 5)), GRAU)
        f.gross(10, y1, _grad(h["max"]), _temp_farbe(h["max"]), 1)
        f.d.polygon(((2, y2 + 3), (4, y2 + 5), (6, y2 + 3)), GRAU)
        f.gross(10, y2, _grad(h["min"]), _temp_farbe(h["min"]), 1)
        if h["regen"] is not None:
            z = f"{runden(h['regen'])}%"
            x = 63 - gross_breite(z, 1)
            f.gross(x, y1, z, BLAU, 1)
            f.d.line((x - 5, y1, x - 5, y1 + 1), BLAU)
            f.d.rectangle((x - 6, y1 + 2, x - 4, y1 + 5), BLAU)
    if daten["wind"] is not None:
        z = str(runden(daten["wind"]))
        x = 63 - breite("km/h")
        f.text(x, y3 + 2, "km/h", GRAU)
        f.gross(x - 2 - gross_breite(z, 1), y3, z, WEISS, 1)
        if daten.get("richtung") is not None and z != "0":
            r = himmelsrichtung(daten["richtung"])
            windpfeil(f.d, 1, y3, r, TUERKIS)
            f.text(10, y3 + 2, ("N", "NO", "O", "SO", "S", "SW", "W", "NW")[r], TUERKIS)
    return [f.bild]


def _tagname(tag: date, heute: date) -> str:
    d = (tag - heute).days
    return "Heute" if d == 0 else "Morgen" if d == 1 else TAGE_LANG[tag.weekday()]


def _kopf(f, tag, heute, farbe):
    f.d.rectangle((0, 0, 63, 9), tuple(k // 5 for k in farbe))
    f.text(2, 3, _tagname(tag, heute), farbe)
    f.text(62, 3, f"{tag.day}.{tag.month}.", WEISS, rechts=True)


def liste(tage: list[tuple[date, list[dict]]], heute: date, akzent, leer: str, bild: str = "", phase: int = symbole.STAND) -> list[Image.Image]:
    """Eintraege: {zeit, titel, farbe, rot}. Passt es nicht, gibt es weitere Seiten."""
    seiten = []
    for tag, eintraege in tage:
        f = Flaeche()
        _kopf(f, tag, heute, akzent)
        start, y = len(seiten), 13
        if not eintraege:
            if bild == "kalender":
                zeichen.kalender(f.d, 26, 21, phase)
            elif bild == "haken":
                zeichen.haken(f.d, 22, 15, phase)
            f.text(32, 44 if bild else 30, leer, WEISS if bild else GRAU, mitte=True)
        for e in eintraege:
            zeilen = umbrechen(sauber(e["titel"]) or "Ohne Titel", 58, 2)
            hoehe = 8 * (len(zeilen) + bool(e["zeit"])) - 1
            if y + hoehe > 62 and y > 13:
                seiten.append(f.bild)
                f = Flaeche()
                _kopf(f, tag, heute, akzent)
                y = 13
            f.d.rectangle((1, y - 1, 2, y + hoehe - 2), e["farbe"])
            if e["zeit"]:
                f.text(5, y, e["zeit"], ROT if e.get("rot") else e["farbe"])
                y += 8
            for z in zeilen:
                f.text(5, y, z)
                y += 8
            y += 3
        seiten.append(f.bild)
        n = len(seiten) - start
        if n > 1:  # Seitenanzeige: helle und dunkle Striche am unteren Rand
            for i in range(n):
                d = ImageDraw.Draw(seiten[start + i])
                b = max(1, 64 // n)
                for k in range(n):
                    d.line((k * b, 63, k * b + max(0, b - 2), 63), akzent if k == i else DUNKEL)
    return seiten


def woche(tage: list[tuple[date, list[dict]]], heute: date, akzent) -> list[Image.Image]:
    f = Flaeche()
    for i, (tag, eintraege) in enumerate(tage[:7]):
        y = 2 + i * 9
        if tag == heute:
            f.d.rectangle((0, y - 2, 63, y + 6), tuple(k // 5 for k in akzent))
        f.text(1, y, TAGE[tag.weekday()], akzent if tag == heute else
               ORANGE if tag.weekday() >= 5 else GRAU)
        if not eintraege:
            f.d.line((16, y + 3, 18, y + 3), DUNKEL)
            continue
        mehr = f"+{len(eintraege) - 1}" if len(eintraege) > 1 else ""
        platz = 48 - (breite(mehr) + 2 if mehr else 0)
        f.d.rectangle((13, y, 13, y + 4), eintraege[0]["farbe"])
        f.text(16, y, kuerzen(sauber(eintraege[0]["titel"]) or "Termin", platz - 1))
        if mehr:
            f.text(63, y, mehr, GRAU, rechts=True)
    return [f.bild]


def uhr(jetzt: datetime) -> list[Image.Image]:
    f = Flaeche()
    t = jetzt.strftime("%H:%M")
    f.gross((B - gross_breite(t)) // 2, 16, t, WEISS)
    f.text(32, 40, TAGE_LANG[jetzt.weekday()], TUERKIS, mitte=True)
    f.text(32, 50, jetzt.strftime("%d.%m.%Y"), GRAU, mitte=True)
    return [f.bild]


WARNFARBE = {"minor": (255, 215, 0), "moderate": (255, 130, 0), "severe": (240, 30, 30), "extreme": (200, 50, 255)}


def _uhrzeit(z: datetime, jetzt: datetime) -> str:
    return f"{z:%H:%M}" if z.date() == jetzt.date() else f"{TAGE[z.weekday()]} {z:%H:%M}"


def warnungen(liste: list[dict], ort: str, jetzt: datetime, phase: int = symbole.STAND) -> list[Image.Image]:
    if not liste:
        f = Flaeche()
        f.text(32, 3, kuerzen(sauber(ort.split(" (")[0]), 60), GRAU, mitte=True)
        zeichen.haken(f.d, 22, 15, phase)
        f.text(32, 47, "Keine Warnung", WEISS, mitte=True)
        return [f.bild]
    seiten = []
    for w in liste:
        f, farbe = Flaeche(), WARNFARBE[w["stufe"]]
        # Zeitraum: kurz in einer Zeile, sonst in zweien
        von = w["von"] if w["von"] and w["von"] > jetzt else None
        bis = "bis " + _uhrzeit(w["bis"], jetzt) if w["bis"] else ""
        if von and w["bis"] and von.date() == w["bis"].date() and breite(kurz := f"{_uhrzeit(von, jetzt)}-{w['bis']:%H:%M}") <= 60:
            zeiten = [kurz]
        else:
            zeiten = [z for z in ("ab " + _uhrzeit(von, jetzt) if von else "" if bis else "jetzt", bis) if z]
        art, name = zeichen.warnart(w["ereignis"]), sauber(w["ereignis"])
        zeilen = umbrechen(name, 58, 4)
        if art and len(zeilen) <= 2:
            zeichen.warnung(f.bild, 14, art, phase)
            if len(zeiten) == 1:
                y, zy = 39 if len(zeilen) == 1 else 36, 54
            else:
                y, zy = (36, 46) if len(zeilen) == 1 else (34, 49)
            schritt, zs = 8 if len(zeiten) == 1 else 7, 8 if len(zeilen) == 1 else 7
        elif len(zeilen) == 4:
            y, zy, schritt, zs = 15, 47 if len(zeiten) > 1 else 52, 8, 8
        else:  # langer Text: ohne Bild, damit nichts abgeschnitten wird
            y, zy, schritt, zs = 28 - len(zeilen) * 4, 44 if len(zeiten) > 1 else 50, 9, 9
        for i, z in enumerate(zeilen):
            f.text(32, y + i * schritt, z, WEISS, mitte=True)
        for i, z in enumerate(zeiten):
            f.text(32, zy + i * zs, z, farbe, mitte=True)
        f.d.rectangle((0, 0, 63, 63), None, farbe)
        f.d.rectangle((0, 0, 63, 12), farbe)
        schrift = (0, 0, 0) if w["stufe"] in ("minor", "moderate") else WEISS
        if phase % symbole.PHASEN < 7:  # Dreieck blinkt
            f.d.polygon(((8, 2), (3, 10), (13, 10)), schrift)
            f.d.line((8, 5, 8, 7), farbe)
            f.d.point((8, 9), farbe)
        f.text(17, 5, "Vorabinfo" if w.get("vorab") else "Unwetter" if w["stufe"] in ("severe", "extreme") else "Warnung", schrift)
        seiten.append(f.bild)
    return seiten


FLUTFARBE = {"Erhöhter Wasserstand": GELB, "Sturmflut": ROT, "Schwere Sturmflut": ROT, "Sehr schwere Sturmflut": (200, 60, 230)}


def _meter(cm: float, stellen: int = 2) -> str:
    return f"{math.floor(cm / 10 ** (2 - stellen) + 0.5) / 10 ** stellen:.{stellen}f}".replace(".", ",")


def _pfeil(d, x, y, richtung, farbe):
    if richtung:
        o, u = (y, y + 4) if richtung > 0 else (y + 4, y)
        d.polygon(((x, u), (x + 8, u), (x + 4, o)), farbe)
    else:
        d.rectangle((x, y + 1, x + 8, y + 3), farbe)


def pegel(daten: dict, name: str, jetzt: datetime, phase: int = symbole.STAND) -> list[Image.Image]:
    f, t = Flaeche(), jetzt.timestamp()
    warn = pg.flut(daten, t)
    if warn:
        farbe = FLUTFARBE[warn["stufe"]]
        f.d.rectangle((0, 0, 63, 10), farbe)
        f.text(32, 3, "Sturmflut", WEISS, mitte=True)
    else:
        f.text(32, 3, kuerzen(sauber("Weser " + name), 60), GRAU, mitte=True)
    # Stand jetzt, ohne Messwert der Wert aus der Vorhersage in Grau
    stand, trend = daten["stand"], daten["trend"]
    if stand is not None and t - daten["gemessen"] > 1800:
        stand = trend = None
    farbe = WEISS
    if stand is None:
        stand, farbe = pg.hoehe_um(daten["kurve"], t), GRAU
    if trend is None:
        a, b = pg.hoehe_um(daten["kurve"], t - 600), pg.hoehe_um(daten["kurve"], t + 600)
        trend = None if a is None or b is None else (b > a + 2) - (b < a - 2)
    if stand is not None:
        z = _meter(stand, 2 if stand < 1000 else 1)
        x = f.gross(3, 14, z, farbe)
        f.text(x, 23, "m", GRAU)
        if trend is not None:
            c, zug = TUERKIS if trend > 0 else BLAU if trend < 0 else GRAU, (0, 0, 1, 2, 2, 1, 0, 0, 0)[phase % symbole.PHASEN]
            if trend:
                _pfeil(f.d, 53, 18 + trend * (6 - zug), trend, tuple(k // 3 for k in c))
            _pfeil(f.d, 53, 18 - trend * zug, trend, c)
    # Kurve: 4 Stunden zurueck, 14 voraus
    von, bis = t - 4 * 3600, t + 14 * 3600
    punkte = [pg.hoehe_um(daten["kurve"], von + (bis - von) * i / 63) for i in range(64)]
    da = [p for p in punkte if p is not None]
    if da:
        tief, hoch = min(da), max(da)
        nr = round((t - von) / (bis - von) * 63)
        for i, p in enumerate(punkte):
            if p is None:
                continue
            y = 44 - round((p - tief) / max(1, hoch - tief) * 12)
            f.d.line((i, y, i, 45), (16, 52, 92) if i > nr else (24, 84, 150))
            f.d.point((i, y), BLAU if i > nr else (150, 210, 255))
        f.d.line((nr, 31, nr, 45), WEISS)
    # Die naechsten beiden Wendepunkte
    for y, e in zip((49, 57), [e for e in daten["ereignisse"] if e["zeit"] > t]):
        farbe = FLUTFARBE.get(e["stufe"], TUERKIS if e["art"] == "HW" else BLAU)
        f.text(1, y, e["art"], farbe)
        f.text(16, y, f"{datetime.fromtimestamp(e['zeit'], jetzt.tzinfo):%H:%M}", WEISS)
        f.text(63, y, _meter(e["hoehe"], 1) + "m", farbe if e["stufe"] else GRAU, rechts=True)
    return [f.bild]


def sturmflut(e: dict, name: str, jetzt: datetime, phase: int = symbole.STAND) -> Image.Image:
    f, farbe = Flaeche(), FLUTFARBE[e["stufe"]]
    zeichen.wellen(f.d, 49, 62, phase)
    f.d.rectangle((0, 0, 63, 63), None, farbe)
    f.d.rectangle((0, 0, 63, 12), farbe)
    f.text(32, 4, "Sturmflut", WEISS, mitte=True)
    schwer = e["stufe"] != "Sturmflut"
    if schwer:
        f.text(32, 15, e["stufe"].rsplit(" ", 1)[0], farbe, mitte=True)
    z, y = _meter(e["hoehe"], 1), 23 if schwer else 18
    f.text(f.gross(32 - (gross_breite(z) + 8) // 2, y, z), y + 9, "m", GRAU)
    f.text(32, 41 if schwer else 38, _uhrzeit(datetime.fromtimestamp(e["zeit"], jetzt.tzinfo), jetzt), farbe, mitte=True)
    return f.bild


def divoom(name: str) -> list[Image.Image]:
    """Platzhalter fuer die Vorschau; das echte Bild holt sich der Pixoo selbst."""
    f = Flaeche()
    for i, farbe in enumerate((ROT, GELB, TUERKIS, BLAU)):
        f.d.rectangle((14 + i * 10, 8, 19 + i * 10, 13), farbe)
    f.text(32, 21, "Divoom", GRAU, mitte=True)
    for i, z in enumerate(umbrechen(sauber(name) or "Bild", 60, 3)):
        f.text(32, 34 + i * 9, z, WEISS, mitte=True)
    return [f.bild]


def popup(text: str, zeit: str, phase: int = symbole.STAND) -> Image.Image:
    f = Flaeche()
    f.d.rectangle((0, 0, 63, 63), None, GELB)
    f.d.rectangle((0, 0, 63, 11), GELB)
    f.text(3, 4, "Erinnerung", (0, 0, 0))
    zeilen = umbrechen(sauber(text) or "Erinnerung", 56, 4)
    if len(zeilen) <= 2:
        zeichen.glocke(f.d, phase)
        y = 37 if len(zeilen) == 1 else 33
    else:
        y = 33 - len(zeilen) * 4
    for z in zeilen:
        f.text(32, y, z, WEISS, mitte=True)
        y += 9
    f.text(32, 55, zeit, GELB, mitte=True)
    return f.bild
