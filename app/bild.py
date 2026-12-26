"""Zeichnet die Folien als 64x64-Bilder."""
import math, unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from . import pegel as pg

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
def _sonne(d, cx, cy, r, strahlen=True):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), GELB)
    if strahlen:
        a, e, q = r + 2, r + 3, r + 1
        for x, y, x2, y2 in ((0, -a, 0, -e), (0, a, 0, e), (-a, 0, -e, 0), (a, 0, e, 0),
                             (q, q, q + 1, q + 1), (-q, q, -q - 1, q + 1), (q, -q, q + 1, -q - 1), (-q, -q, -q - 1, -q - 1)):
            d.line((cx + x, cy + y, cx + x2, cy + y2), ORANGE)


def _mond(d, cx, cy, r, grund=(0, 0, 0)):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), (240, 230, 160))
    d.ellipse((cx - r + 4, cy - r - 2, cx + r + 4, cy + r - 2), grund)


def _wolke(d, x, y, farbe=(200, 210, 225)):
    d.ellipse((x + 4, y, x + 11, y + 7), farbe)
    d.ellipse((x, y + 3, x + 6, y + 9), farbe)
    d.ellipse((x + 9, y + 2, x + 16, y + 9), farbe)
    d.rectangle((x + 3, y + 5, x + 13, y + 9), farbe)


def symbol(d, x, y, art):
    dunkel = (130, 142, 165)
    if art == "clear-day":
        _sonne(d, x + 9, y + 8, 4)
    elif art == "clear-night":
        _mond(d, x + 9, y + 8, 6)
    elif art == "partly-cloudy-day":
        _sonne(d, x + 12, y + 6, 4)
        _wolke(d, x, y + 6)
    elif art == "partly-cloudy-night":
        _mond(d, x + 11, y + 5, 5)
        _wolke(d, x, y + 6)
    elif art == "fog":
        for i, (a, b) in enumerate(((3, 15), (0, 12), (4, 18), (1, 14))):
            d.line((x + a, y + 3 + i * 4, x + b, y + 3 + i * 4), GRAU)
    elif art == "wind":
        for a, b, z in ((0, 12, 4), (3, 17, 8), (0, 10, 12)):
            d.line((x + a, y + z, x + b, y + z), (190, 220, 240))
            d.line((x + b + 1, y + z - 1, x + b + 1, y + z - 2), (190, 220, 240))
    elif art in ("rain", "sleet", "snow", "hail", "thunderstorm"):
        _wolke(d, x + 1, y, dunkel)
        if art == "thunderstorm":
            d.line((x + 10, y + 10, x + 7, y + 13), GELB)
            d.line((x + 7, y + 13, x + 11, y + 13), GELB)
            d.line((x + 11, y + 13, x + 8, y + 17), GELB)
        else:
            for i, (a, z) in enumerate(((4, 12), (9, 13), (14, 12), (6, 16), (12, 16))):
                if art == "rain" or (art == "sleet" and i % 2 == 0):
                    d.line((x + a, y + z, x + a - 1, y + z + 1), BLAU)
                else:
                    d.point((x + a, y + z), WEISS)
                    if art == "hail":
                        d.point((x + a + 1, y + z), WEISS)
    else:
        _wolke(d, x + 1, y + 4)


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


def wetter(daten: dict, ort: str, ansicht: str, heute: date) -> list[Image.Image]:
    ort = ort.split(" (")[0]   # ohne Ortsnamen rueckt der Inhalt nach oben
    f = Flaeche()
    tage = [t for t in daten["tage"] if t["datum"] >= heute.isoformat()]
    if ansicht == "tage" and tage:
        f.text(32, 3, kuerzen(sauber(ort), 60), GRAU, mitte=True)
        for i, t in enumerate(tage[:3]):
            x, m = i * 22, i * 22 + 9
            tag = date.fromisoformat(t["datum"])
            f.text(m, 13 if ort else 5, "Heute" if tag == heute else TAGE[tag.weekday()], WEISS, mitte=True)
            symbol(f.d, x, 21 if ort else 17, t["icon"])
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
    symbol(f.d, 3, 16 if ort else 10, daten["icon"])
    if t is not None:
        s = _grad(t)
        gr = 1 if gross_breite(s) > 40 else 2
        f.gross(63 - gross_breite(s, gr), 17 if ort else 11, s, _temp_farbe(t), gr)
    f.d.line((0, 39, 63, 39), DUNKEL)
    if tage:
        h = tage[0]
        # Pfeil hoch = Hoechstwert, Pfeil runter = Tiefstwert
        f.d.polygon(((2, 48), (4, 46), (6, 48)), GRAU)
        f.gross(10, 43, _grad(h["max"]), _temp_farbe(h["max"]), 1)
        f.d.polygon(((2, 57), (4, 59), (6, 57)), GRAU)
        f.gross(10, 54, _grad(h["min"]), _temp_farbe(h["min"]), 1)
        if h["regen"] is not None:
            z = f"{runden(h['regen'])}%"
            x = 63 - gross_breite(z, 1)
            f.gross(x, 43, z, BLAU, 1)
            f.d.line((x - 5, 43, x - 5, 44), BLAU)
            f.d.rectangle((x - 6, 45, x - 4, 48), BLAU)
    if daten["wind"] is not None:
        z = str(runden(daten["wind"]))
        x = 63 - breite("km/h")
        f.text(x, 56, "km/h", GRAU)
        f.gross(x - 2 - gross_breite(z, 1), 54, z, GRAU, 1)
    return [f.bild]


def _tagname(tag: date, heute: date) -> str:
    d = (tag - heute).days
    return "Heute" if d == 0 else "Morgen" if d == 1 else TAGE_LANG[tag.weekday()]


def _kopf(f, tag, heute, farbe):
    f.d.rectangle((0, 0, 63, 9), tuple(k // 5 for k in farbe))
    f.text(2, 3, _tagname(tag, heute), farbe)
    f.text(62, 3, f"{tag.day}.{tag.month}.", WEISS, rechts=True)


def liste(tage: list[tuple[date, list[dict]]], heute: date, akzent, leer: str) -> list[Image.Image]:
    """Eintraege: {zeit, titel, farbe, rot}. Passt es nicht, gibt es weitere Seiten."""
    seiten = []
    for tag, eintraege in tage:
        f = Flaeche()
        _kopf(f, tag, heute, akzent)
        start, y = len(seiten), 13
        if not eintraege:
            for i, z in enumerate(umbrechen(leer, 60, 2)):
                f.text(32, 30 + i * 9, z, GRAU, mitte=True)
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


def warnungen(liste: list[dict], ort: str, jetzt: datetime) -> list[Image.Image]:
    if not liste:
        f = Flaeche()
        f.text(32, 3, kuerzen(sauber(ort.split(" (")[0]), 60), GRAU, mitte=True)
        f.d.line((22, 29, 29, 36), (76, 217, 100), 2)
        f.d.line((29, 36, 42, 21), (76, 217, 100), 2)
        f.text(32, 47, "Keine Warnung", WEISS, mitte=True)
        return [f.bild]
    seiten = []
    for w in liste:
        f, farbe = Flaeche(), WARNFARBE[w["stufe"]]
        f.d.rectangle((0, 0, 63, 63), None, farbe)
        f.d.rectangle((0, 0, 63, 12), farbe)
        schrift = (0, 0, 0) if w["stufe"] in ("minor", "moderate") else WEISS
        f.d.polygon(((8, 2), (3, 10), (13, 10)), schrift)
        f.d.line((8, 5, 8, 7), farbe)
        f.d.point((8, 9), farbe)
        f.text(17, 5, "Vorabinfo" if w.get("vorab") else "Unwetter" if w["stufe"] in ("severe", "extreme") else "Warnung", schrift)
        zeilen = umbrechen(sauber(w["ereignis"]), 58, 3)
        y = 28 - len(zeilen) * 4
        for z in zeilen:
            f.text(32, y, z, WEISS, mitte=True)
            y += 9
        if w["von"] and w["von"] > jetzt:
            f.text(32, 44, "ab " + _uhrzeit(w["von"], jetzt), farbe, mitte=True)
        else:
            f.text(32, 44, "jetzt", farbe, mitte=True)
        if w["bis"]:
            f.text(32, 53, "bis " + _uhrzeit(w["bis"], jetzt), farbe, mitte=True)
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


def pegel(daten: dict, name: str, jetzt: datetime) -> list[Image.Image]:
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
            _pfeil(f.d, 53, 18, trend, TUERKIS if trend > 0 else BLAU if trend < 0 else GRAU)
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


def sturmflut(e: dict, name: str, jetzt: datetime) -> Image.Image:
    f, farbe = Flaeche(), FLUTFARBE[e["stufe"]]
    f.d.rectangle((0, 0, 63, 63), None, farbe)
    f.d.rectangle((0, 0, 63, 12), farbe)
    f.text(32, 4, "Sturmflut", WEISS, mitte=True)
    if e["stufe"] != "Sturmflut":
        f.text(32, 16, e["stufe"].rsplit(" ", 1)[0], farbe, mitte=True)
    z = _meter(e["hoehe"], 1)
    x = 32 - (gross_breite(z) + 8) // 2
    f.text(f.gross(x, 25, z), 34, "m", GRAU)
    f.text(32, 44, sauber("Weser " + name), GRAU, mitte=True)
    f.text(32, 53, _uhrzeit(datetime.fromtimestamp(e["zeit"], jetzt.tzinfo), jetzt), farbe, mitte=True)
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


def popup(text: str, zeit: str) -> Image.Image:
    f = Flaeche()
    f.d.rectangle((0, 0, 63, 63), None, GELB)
    f.d.rectangle((0, 0, 63, 11), GELB)
    f.text(3, 4, "Erinnerung", (0, 0, 0))
    zeilen = umbrechen(sauber(text) or "Erinnerung", 56, 4)
    y = 33 - len(zeilen) * 4
    for z in zeilen:
        f.text(32, y, z, WEISS, mitte=True)
        y += 9
    f.text(32, 55, zeit, GELB, mitte=True)
    return f.bild
