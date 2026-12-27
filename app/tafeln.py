"""Weitere Folien: Uhren, Himmel, Countdown, Kalenderblatt und Weser-Varianten."""
import math
from datetime import date, datetime, timedelta
from PIL import Image, ImageDraw
from . import bild, pegel as pg, symbole
from .bild import (BLAU, DUNKEL, FLUTFARBE, GELB, GRAU, ORANGE, ROT, SCHRIFT, TAGE, TAGE_LANG, TUERKIS, WEISS, Flaeche, _grad, _meter, _pfeil,
                   _temp_farbe, breite, gross_breite, himmelsrichtung, kuerzen, runden, sauber, umbrechen)

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
LILA, ROSA, GRUEN = (170, 120, 255), (255, 110, 170), (90, 210, 90)


def _mitte(f, y, t, farbe=WEISS, s=2, x=32, **k):
    f.gross(x - gross_breite(t, s) // 2, y, t, farbe, s, **k)


# ---------- Uhren ----------
def uhr_zeiger(t: datetime) -> Image.Image:
    f, z, w = Flaeche(), bild.zahl(WEISS), bild.zahl(TUERKIS)
    ort = lambda a, r: (31.5 + math.sin(a) * r, 31.5 - math.cos(a) * r)
    for i in range(60):
        a = i * math.pi / 30
        if i % 5:
            x, y = ort(a, 30)
            f.d.point((round(x), round(y)), DUNKEL)
        else:
            f.d.line((*ort(a, 30), *ort(a, 30 - (5 if i % 15 == 0 else 3))), bild.schrift(WEISS if i % 15 == 0 else GRAU))
    # Das Datum steht dort, wo gerade kein Zeiger ist
    stunde, minute = (t.hour % 12 + t.minute / 60) / 12 * 2 * math.pi, t.minute / 60 * 2 * math.pi
    frei = max((0, math.pi), key=lambda a: min(1 - math.cos(a - b) for b in (stunde, minute)))
    f.text(32, 14 if frei == 0 else 45, str(t.day), GRAU, mitte=True)
    f.d.line((31.5, 31.5, *ort(stunde, 15)), z, 3)
    f.d.line((31.5, 31.5, *ort(minute, 24)), w, 2)
    f.d.rectangle((30, 30, 33, 33), ROT)
    return f.bild


EINER = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn",
         "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
ZEHNER = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig"]


def zahlwort(n: int) -> list[str]:
    """Bis 59, lange Zahlen in zwei Teilen: ["zweiund", "vierzig"]"""
    if n < 20:
        return [EINER[n]]
    return ([("ein" if n % 10 == 1 else EINER[n % 10]) + "und"] if n % 10 else []) + [ZEHNER[n // 10]]


def _wortbild(t: str, s: int) -> Image.Image:
    g = Image.new("1", (64, 12))
    d = ImageDraw.Draw(g)
    d.fontmode = "1"
    d.text((0, 0), t, 1, SCHRIFT)
    g = g.crop(g.getbbox())
    return g.resize((g.width * s, g.height * s), Image.Resampling.NEAREST)


def _worte(zeilen: list, tag: str) -> Image.Image:
    """zeilen: [(Wort, Farbe)]. Darunter steht der Wochentag, falls noch Platz ist."""
    f = Flaeche()
    teile = [(_wortbild(w, 1 if w == "Uhr" or breite(w) > 31 else 2), c) for w, c in zeilen]
    hoehe = sum(g.height for g, _ in teile)
    mit_tag = hoehe + 2 * len(teile) <= 52
    platz = 54 if mit_tag else 64
    luecke = max(1, min(5, (platz - 2 - hoehe) // max(1, len(teile) - 1)))
    y = (platz - hoehe - luecke * (len(teile) - 1)) // 2
    for g, farbe in teile:
        x = 32 - g.width // 2
        f.bild.paste(farbe, (x, y, x + g.width, y + g.height), g)
        y += g.height + luecke
    if mit_tag:
        f.text(32, 57, tag, GRAU, mitte=True)
    return f.bild


def _wortzeilen(t: datetime) -> tuple[list, list]:
    stunde = [(w, bild.zahl(WEISS)) for w in (["ein"] if t.hour == 1 else zahlwort(t.hour))] + [("Uhr", bild.schrift(GRAU))]
    farbe = bild.schrift(WEISS) if bild.WAHL.get()[1] else bild.zahl(TUERKIS)
    return stunde, [(w, farbe) for w in zahlwort(t.minute)] if t.minute else []


def uhr_worte(t: datetime) -> Image.Image:
    """Auf die Minute genau: sechzehn Uhr zweiundvierzig"""
    stunde, minute = _wortzeilen(t)
    return _worte(stunde + minute, TAGE_LANG[t.weekday()])


def uhr_wetter(t: datetime, daten: dict | None, phase: int = symbole.STAND) -> Image.Image:
    f = Flaeche()
    _mitte(f, 5, f"{t:%H:%M}")
    f.d.line((0, 24, 63, 24), DUNKEL)
    if daten and daten["temperatur"] is not None:
        symbole.zeichne(f.bild, 4, 28, daten["icon"], phase)
        z = _grad(daten["temperatur"])
        _mitte(f, 30, z, _temp_farbe(daten["temperatur"]), 2 if gross_breite(z) < 36 else 1, 46)
    else:
        f.text(32, 35, TAGE_LANG[t.weekday()], WEISS, mitte=True)
    f.text(32, 54, f"{TAGE[t.weekday()]}, {t.day}. {MONATE[t.month - 1][:3]}", GRAU, mitte=True)
    return f.bild


def uhr_gross(t: datetime) -> Image.Image:
    f = Flaeche()
    _mitte(f, 2, f"{t:%H}", WEISS, 4)
    _mitte(f, 34, f"{t:%M}", TUERKIS, 4, als_schrift=True)
    return f.bild


# ---------- Wetter und Himmel ----------
def stunden(daten: dict, jetzt: datetime) -> Image.Image:
    f = Flaeche()
    l = [s for s in daten.get("stunden") or [] if s["um"] > jetzt.timestamp() - 1800][:12]
    if len(l) < 6:
        return bild.hinweis("Wetter", "Wird geladen")[0]
    f.text(32, 3, f"{len(l)} Stunden", GRAU, mitte=True)
    w = [s["t"] for s in l]
    tief, hoch = min(w), max(w)
    x = lambda i: round(2 + i * 59 / (len(l) - 1))
    y = lambda t: 36 - round((t - tief) / max(4, hoch - tief) * 13)
    for i, s in enumerate(l):
        if h := round((s["regen"] or 0) * .14):
            f.d.rectangle((x(i) - 1, 52 - h, x(i) + 2, 52), (24, 84, 150))
    for i in range(len(l) - 1):
        f.d.line((x(i), y(w[i]), x(i + 1), y(w[i + 1])), bild.zahl(GELB))
    f.d.line((0, 53, 63, 53), DUNKEL)
    # Beschriftet werden Anfang, Ende und der Extremwert dazwischen, falls dort Platz ist
    stellen = [0, len(l) - 1]
    mitte = range(3, len(l) - 3)
    k = max(mitte, key=lambda i: abs(w[i] - (w[0] + w[-1]) / 2), default=None)
    if k is not None and runden(w[k]) not in (runden(w[0]), runden(w[-1])):
        stellen.append(k)
    for i in stellen:
        z = _grad(w[i])
        b = gross_breite(z, 1)
        f.gross(max(1, min(63 - b, x(i) - b // 2)), y(w[i]) - 10, z, _temp_farbe(w[i]), 1)
    for i in range(0, len(l) - 1, 4):
        f.text(x(i), 57, f"{datetime.fromtimestamp(l[i]['um'], jetzt.tzinfo):%H}", GRAU)
    return f.bild


def wind(daten: dict) -> Image.Image:
    f = Flaeche()
    f.d.ellipse((13, 9, 50, 46), None, DUNKEL)
    grad = daten.get("richtung")
    nah = himmelsrichtung(grad) if grad is not None else -9
    for i, (t, x, y) in enumerate((("N", 32, 2), ("O", 58, 26), ("S", 32, 49), ("W", 6, 26))):
        f.text(x, y, t, WEISS if abs((nah - i * 2 + 4) % 8 - 4) <= 1 else GRAU, mitte=True)
    v = runden(daten["wind"] or 0)
    if grad is not None and v:
        a, c = math.radians(grad + 180), bild.zahl(TUERKIS)   # der Pfeil zeigt, wohin er weht
        ort = lambda w, r: (31.5 + math.sin(w) * r, 27.5 - math.cos(w) * r)
        f.d.line((*ort(a + math.pi, 15), *ort(a, 14)), c, 2)
        for q in (-.55, .55):
            f.d.line((*ort(a, 16), *ort(a + q, 8)), c, 2)
    f.text(1, 57, f"{v} km/h", WEISS)
    b = daten.get("boeen")
    if b is not None and runden(b) > v:
        t = f"Böen {runden(b)}"
        if breite(t) + breite(f"{v} km/h") > 59:
            t = f"{runden(b)}"
        f.text(63, 57, t, ORANGE, rechts=True)
    return f.bild


def _dauer(s: float) -> str:
    m = max(0, int(s // 60))
    return f"{m // 60}:{m % 60:02}"


def sonne(auf: datetime | None, unter: datetime | None, t: datetime) -> Image.Image:
    f = Flaeche()
    f.text(32, 3, "Sonne", GELB, mitte=True)
    if not auf or not unter:
        f.text(32, 30, "geht heute", WEISS, mitte=True)
        f.text(32, 39, "nicht unter" if unter is None and auf is None else "nur einmal", WEISS, mitte=True)
        return f.bild
    anteil = (t - auf) / (unter - auf)
    bogen = lambda i: (round(32 - math.cos(math.radians(i)) * 27), round(42 - math.sin(math.radians(i)) * 28))
    for i in range(181):
        f.d.point(bogen(i), ORANGE if i <= anteil * 180 else DUNKEL)
    f.d.line((0, 43, 63, 43), (60, 70, 90))
    if 0 <= anteil <= 1:
        x, y = bogen(anteil * 180)
        f.d.ellipse((x - 4, y - 4, x + 4, y + 4), GELB)
        f.d.rectangle((0, 44, 63, 48), (0, 0, 0))
    _mitte(f, 25, _dauer((unter - auf).total_seconds()), WEISS, 1)
    f.text(32, 34, "Stunden", GRAU, mitte=True)
    for x, y, r, farbe, z in ((0, 49, 1, ORANGE, auf), (0, 57, -1, LILA, unter)):
        _pfeil(f.d, x, y, r, farbe)
        f.text(12, y, "auf" if r > 0 else "unter", GRAU)
        f.text(63, y, f"{z.hour}:{z:%M}", WEISS, rechts=True)
    return f.bild


def mond(anteil: float, nimmt_zu: bool, voll: date) -> Image.Image:
    f, r = Flaeche(), 17
    krater = ((-5, -4, 14), (4, 6, 20), (-6, 7, 7), (7, -7, 6))
    for y in range(-r, r + 1):
        for x in range(-r, r + 1):
            if x * x + y * y <= r * r + r * .8:
                rand = math.sqrt(max(0, r * r + r * .8 - y * y)) * (1 - 2 * anteil)
                hell = x >= rand if nimmt_zu else x <= -rand
                fleck = any((x - a) ** 2 + (y - b) ** 2 < c for a, b, c in krater)
                f.d.point((32 + x, 19 + y), ((186, 186, 168) if fleck else (240, 240, 220)) if hell else (28, 32, 46))
    for x, y in ((5, 7), (58, 11), (7, 33), (56, 31), (11, 18)):
        f.d.point((x, y), GRAU)
    name = "Vollmond" if anteil > .985 else "Neumond" if anteil < .015 else "nimmt zu" if nimmt_zu else "nimmt ab"
    f.text(32, 41, name, WEISS, mitte=True)
    f.text(32, 50, f"zu {round(anteil * 100)}% voll" if name[:2] == "ni" else f"{voll.day}. {MONATE[voll.month - 1]}", GRAU, mitte=True)
    if name[:2] == "ni":
        f.text(32, 58, f"voll am {voll.day}.{voll.month}.", GRAU, mitte=True)
    return f.bild


# ---------- Kalender ----------
def naechster(termin: dict, t: datetime) -> Image.Image:
    """termin: {start, ende, ganztag, titel, farbe}"""
    f, farbe = Flaeche(), bild.hell(termin["farbe"])
    a = bild.akzent()
    f.d.rectangle((0, 0, 63, 9), tuple(k // 5 for k in a))
    f.text(32, 3, "Als Nächstes", a, mitte=True)
    s, tage = (termin["start"] - t).total_seconds(), (termin["start"].date() - t.date()).days
    if termin["ganztag"] or s >= 86400:
        z, einheit = str(tage), "Tag" if tage == 1 else "Tage"
    elif s < 3600:
        z, einheit = str(max(1, math.ceil(s / 60))), "Min"
    else:
        z, einheit = _dauer(s), "Std"
    b = gross_breite(z) + 3 + breite(einheit)
    x = f.gross(32 - b // 2, 15, z)
    f.text(x + 1, 24, einheit, GRAU)
    zeilen = umbrechen(sauber(termin["titel"]) or "Termin", 58, 2)
    y = 36 if len(zeilen) == 2 else 40
    f.d.rectangle((1, y - 1, 2, y + 8 * len(zeilen) + 5), farbe)
    wann = ("" if tage < 1 else "morgen " if tage == 1 else f"{TAGE[termin['start'].weekday()]} ") + ("" if termin["ganztag"] else f"{termin['start']:%H:%M}")
    f.text(5, y, wann.strip() or "heute", farbe)
    for i, zeile in enumerate(zeilen):
        f.text(5, y + 8 * (i + 1), zeile)
    return f.bild


def monat(heute: date, belegt: set) -> Image.Image:
    f, a = Flaeche(), bild.akzent(TUERKIS)
    f.text(32, 2, MONATE[heute.month - 1], a, mitte=True)
    erster = heute.replace(day=1)
    tage = ((erster + timedelta(32)).replace(day=1) - erster).days
    versatz = erster.weekday()
    reihen = (versatz + tage + 6) // 7
    hoehe = 9 if reihen <= 5 else 7
    oben = 19 if reihen <= 5 else 18
    for i, t in enumerate("MDMDFSS"):
        f.text(5 + i * 9, 11 if reihen <= 5 else 10, t, ORANGE if i > 4 else GRAU, mitte=True)
    for d in range(1, tage + 1):
        p = versatz + d - 1
        x, y, tag = p % 7 * 9 + 1, oben + p // 7 * hoehe, erster.replace(day=d)
        # Nachbarn leicht verschieden hell, sonst laufen die Zahlen ineinander
        c = bild.zahl(WEISS)
        c = tuple(round(k * ((1, .72)[p % 2] if tag >= heute else (.55, .38)[p % 2])) for k in c)
        if tag == heute:
            f.d.rectangle((x - 1, y - 1, x + 7, y + 5), (200, 50, 40))
            c = WEISS
        f.d.text((x + 4 - breite(str(d)) // 2, y - 2), str(d), c, SCHRIFT)
        if tag in belegt:
            f.d.line((x + 1, y + 6, x + 6, y + 6), GRUEN)
    return f.bild


def jahr(heute: date) -> Image.Image:
    f = Flaeche()
    erster, letzter = date(heute.year, 1, 1), date(heute.year, 12, 31)
    n, alle = (heute - erster).days + 1, (letzter - erster).days + 1
    f.text(32, 3, f"KW {heute.isocalendar().week}", TUERKIS, mitte=True)
    _mitte(f, 13, f"{min(99, n * 100 // alle) if n < alle else 100}%")
    f.text(32, 32, f"von {heute.year}", GRAU, mitte=True)
    c = bild.zahl(TUERKIS)
    for i in range(12):
        x = 2 + i * 5
        f.d.rectangle((x, 42, x + 3, 50), c if i < heute.month - 1 else tuple(k // 2 for k in c) if i == heute.month - 1 else DUNKEL)
    rest = alle - n
    f.text(32, 55, "letzter Tag" if not rest else f"noch {rest} {'Tag' if rest == 1 else 'Tage'}", GRAU, mitte=True)
    return f.bild


BILDCHEN = {
    "baum": ("....g....", "...ggg...", "...grg...", "..ggggg..", "..gygrg..", ".ggggggg.", ".grggygg.", "ggggggggg", "....b....", "....b...."),
    "sonne": ("....y....", ".y.....y.", "...yyy...", "..yyyyy..", "y.yyyyy.y", "..yyyyy..", "...yyy...", ".y.....y.", "....y....", "........."),
    "torte": (".o..o..o.", ".w..w..w.", ".w..w..w.", "ppppppppp", "pwpwpwpwp", "bbbbbbbbb", "bbbbbbbbb", "wwwwwwwww", "bbbbbbbbb", "bbbbbbbbb"),
    "ei": ("...ttt...", "..ttttt..", ".ttttttt.", ".yyyyyyy.", "ppppppppp", "ppppppppp", ".yyyyyyy.", ".ttttttt.", "..ttttt..", "........."),
    "herz": (".........", ".rr...rr.", "rrrr.rrrr", "rrrrrrrrr", "rrrrrrrrr", ".rrrrrrr.", "..rrrrr..", "...rrr...", "....r....", "........."),
}
FARBEN = {"g": (60, 180, 80), "r": ROT, "y": GELB, "b": (150, 95, 55), "o": ORANGE, "w": WEISS, "p": ROSA, "t": TUERKIS}


def _motiv(name: str) -> str:
    n = name.lower()
    return next((m for m, w in (("baum", ("weihnacht", "advent", "nikolaus")), ("ei", ("oster", "karfreitag")), ("torte", ("geburtstag", "geb.")),
                                ("sonne", ("urlaub", "ferien", "reise", "sommer", "himmelfahrt", "wochenende")), ("herz", ("hochzeit", "jahrestag", "valentin"))) if any(x in n for x in w)), "stern")


def countdown(tag: date, name: str, heute: date, phase: int = symbole.STAND) -> Image.Image:
    f, n, motiv = Flaeche(), (tag - heute).days, _motiv(name)
    zeilen = umbrechen(sauber(name) or "Mein Tag", 62, 2)
    z = str(n)
    s = 4 if len(z) < 3 else 3 if len(z) == 3 else 2
    if n > 0:
        zwei = len(zeilen) == 2
        s = min(s, 3) if zwei or len(z) == 2 and motiv != "stern" else s      # daneben ist dann Platz fuer das Motiv
        f.text(32, 2, "Noch", GRAU, mitte=True)
        _mitte(f, 10 if s == 4 else 11 if zwei else 13, z, GELB, s)
        f.text(32, 36 if zwei else 41, "Tag bis" if n == 1 else "Tage bis", GRAU, mitte=True)
        y = 47 if zwei else 52
    else:
        f.text(32, 3, "Heute ist", GRAU, mitte=True)
        y = 45 if len(zeilen) == 2 else 49
    for i, t in enumerate(zeilen):
        f.text(32, y + i * 9, t, WEISS, mitte=True)
    frei = (64 - gross_breite(z, s)) // 2 if n > 0 else 40
    plaetze = ((23, 17),) if n == 0 else ((max(1, frei // 2 - 5), 18), (63 - max(1, frei // 2 - 5) - 8, 18)) if frei >= 11 else ()
    if motiv == "stern":   # kleine Feuerwerke
        for k, (x, y, c) in enumerate(((7, 14, ROT), (56, 12, BLAU), (8, 32, TUERKIS), (55, 31, ROSA)) if n and frei >= 11 else ((13, 22, ROT), (33, 31, GELB), (51, 20, BLAU)) if not n else ()):
            r = (phase + k * 2) % symbole.PHASEN
            if r < 7:
                r = 1 + min(r, 4) * (1 if n else 1.6)
                for q in range(8):
                    f.d.point((round(x + math.sin(q * math.pi / 4) * r), round(y + math.cos(q * math.pi / 4) * r)), c)
                if r < 4:
                    f.d.point((x, y), WEISS)
    else:
        for x, y in plaetze:
            y += (0, 0, 0, 1, 1, 1, 1, 0, 0)[phase % symbole.PHASEN]
            for j, reihe in enumerate(BILDCHEN[motiv]):
                for i, c in enumerate(reihe):
                    if c != ".":
                        g = 1 if n else 2       # am Tag selbst gross in der Mitte
                        f.d.rectangle((x + i * g, y + j * g, x + i * g + g - 1, y + j * g + g - 1), FARBEN[c])
    return f.bild


# ---------- Weser ----------
def _stand(daten: dict, t: float) -> tuple:
    stand, trend = daten["stand"], daten["trend"]
    if stand is None or t - daten["gemessen"] > 1800:
        stand, trend = pg.hoehe_um(daten["kurve"], t), None
    if trend is None:
        a, b = pg.hoehe_um(daten["kurve"], t - 600), pg.hoehe_um(daten["kurve"], t + 600)
        trend = 0 if a is None or b is None else (b > a + 2) - (b < a - 2)
    return stand, trend


def _farbe(e: dict):
    return FLUTFARBE.get(e["stufe"], TUERKIS if e["art"] == "HW" else BLAU)


def _welle(x: int, phase: int) -> int:
    return round(math.sin((x / 64 * 2 + phase / symbole.PHASEN) * 2 * math.pi) * 1.6)


def weser_countdown(daten: dict, jetzt: datetime, phase: int = symbole.STAND) -> Image.Image:
    f, t = Flaeche(), jetzt.timestamp()
    e = next((e for e in daten["ereignisse"] if e["zeit"] > t), None)
    if not e:
        return bild.hinweis("Weser", "Keine Vorhersage")[0]
    flut = bool(e["stufe"])
    f.text(32, 3, "Sturmflut in" if flut and "flut" in e["stufe"].lower() else "Hochwasser in" if e["art"] == "HW" else "Niedrigwasser in", _farbe(e), mitte=True)
    _mitte(f, 13, _dauer(e["zeit"] - t + 59))
    f.text(32, 31, f"{datetime.fromtimestamp(e['zeit'], jetzt.tzinfo):%H:%M}  {_meter(e['hoehe'], 1)}m", GRAU, mitte=True)
    w = 55 + _welle(32, phase)
    f.d.polygon(((22, w - 5), (42, w - 5), (38, w + 2), (26, w + 2)), (200, 70, 60))
    f.d.rectangle((28, w - 11, 34, w - 6), WEISS)
    for x in (30, 33):
        f.d.point((x, w - 9), BLAU)
    for x in range(64):
        y = 55 + _welle(x, phase)
        f.d.line((x, y, x, 63), (24, 84, 150))
        f.d.point((x, y), (150, 210, 255))
    return f.bild


def latte(daten: dict, jetzt: datetime, phase: int = symbole.STAND) -> Image.Image:
    f, t = Flaeche(), jetzt.timestamp()
    stand, trend = _stand(daten, t)
    if stand is None:
        return bild.hinweis("Weser", "Keine Messwerte")[0]
    nah = [e["hoehe"] for e in daten["ereignisse"] if abs(e["zeit"] - t) < 14 * 3600] + [stand]
    tief, hoch = min(nah), max(nah)
    oben = 56 - round((stand - tief) / max(1, hoch - tief) * 26)      # Wasser zwischen Zeile 30 und 56
    for x in range(64):
        f.d.line((x, oben + (_welle(x, phase) > 0), x, 63), (16, 60, 110))
    f.d.rectangle((3, 2, 12, 63), (225, 225, 215))
    for i in range(13):
        f.d.rectangle((3 if i % 2 else 7, 3 + i * 5, 7 if i % 2 else 12, 5 + i * 5), ROT)
    f.text(18, 3, "Weser", GRAU)
    x = f.gross(18, 12, _meter(stand, 1))
    f.text(x, 21, "m", GRAU)
    if trend:
        _pfeil(f.d, 54, 15 - trend * (0, 0, 1, 2, 2, 1, 0, 0, 0)[phase % symbole.PHASEN], trend, TUERKIS if trend > 0 else BLAU)
    for y, e in zip((38, 47), [e for e in daten["ereignisse"] if e["zeit"] > t]):
        f.text(18, y, e["art"], _farbe(e))
        f.text(63, y, f"{datetime.fromtimestamp(e['zeit'], jetzt.tzinfo):%H:%M}", WEISS, rechts=True)
    f.text(18, 56, "steigt" if trend > 0 else "fällt" if trend < 0 else "steht", WEISS)
    return f.bild
