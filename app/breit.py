"""Zeichnet die Folien fuer beide Bildschirme zusammen.

Jedes Bild ist 128x64: links der Teil fuer den ersten, rechts der fuer den zweiten Bildschirm.
Stehen sie uebereinander (hoch), ist links der obere und rechts der untere."""
from datetime import date, datetime
from PIL import Image, ImageDraw
from . import pegel as pg, symbole, tafeln
from .bild import (B, BLAU, DUNKEL, FLUTFARBE, GRAU, TAGE, TAGE_LANG, TUERKIS, WEISS, Flaeche, _grad, _meter, _pfeil,
                   _temp_farbe, gross_breite, hinweis, kuerzen, sauber, uhr as _uhr, wetter as _wetter)

MONATE = tafeln.MONATE


def paar(a: Image.Image, b: Image.Image) -> Image.Image:
    """Zwei Bilder nebeneinander. Bewegen sich beide, laufen sie im gleichen Takt."""
    n = max(a.height, b.height) // B
    aus = Image.new("RGB", (2 * B, B * n))
    for x, teil in ((0, a), (B, b)):
        m = teil.height // B
        for i in range(n):
            y = i % m * B
            aus.paste(teil.crop((0, y, B, y + B)), (x, i * B))
    return aus


def uhr(t: datetime) -> Image.Image:
    a, b = Flaeche(), Flaeche()
    for f, z in ((a, f"{t:%H}"), (b, f"{t:%M}")):
        f.gross((B - gross_breite(z, 5)) // 2, 8, z, WEISS, 5)
    a.text(32, 52, TAGE_LANG[t.weekday()], TUERKIS, mitte=True)
    b.text(32, 52, f"{t.day}. {MONATE[t.month - 1]}", GRAU, mitte=True)
    return paar(a.bild, b.bild)


def uhr_gross(t: datetime) -> Image.Image:
    a, b = Flaeche(), Flaeche()
    a.gross((B - gross_breite(f"{t:%H}", 5)) // 2, 14, f"{t:%H}", WEISS, 5)
    b.gross((B - gross_breite(f"{t:%M}", 5)) // 2, 14, f"{t:%M}", TUERKIS, 5, als_schrift=True)
    return paar(a.bild, b.bild)


def worte(t: datetime) -> Image.Image:
    stunde, minute = tafeln._wortzeilen(t)
    return paar(tafeln._worte(stunde, TAGE_LANG[t.weekday()]), tafeln._worte(minute, f"{t.day}. {MONATE[t.month - 1]}") if minute else datum(t.date()))


def datum(tag: date) -> Image.Image:
    """Kalenderblatt, wenn der zweite Bildschirm sonst nichts zu zeigen haette"""
    f, z = Flaeche(), str(tag.day)
    f.text(32, 6, TAGE_LANG[tag.weekday()], TUERKIS, mitte=True)
    f.gross((B - gross_breite(z, 4)) // 2, 18, z, WEISS, 4)
    f.text(32, 53, MONATE[tag.month - 1], GRAU, mitte=True)
    return f.bild


def _drei_tage(tage: list, heute: date, phase: int) -> Image.Image:
    f = Flaeche()
    for i, t in enumerate(tage[:3]):
        x, m, tag = i * 22, i * 22 + 9, date.fromisoformat(t["datum"])
        f.text(m, 5, "Heute" if tag == heute else TAGE[tag.weekday()], WEISS, mitte=True)
        symbole.zeichne(f.bild, x, 16, t["icon"], phase)
        for y, wert, farbe in ((39, t["max"], _temp_farbe(t["max"])), (49, t["min"], GRAU)):
            z = _grad(wert)
            f.gross(m + 1 - gross_breite(z, 1) // 2, y, z, farbe, 1)
        if t["regen"] is not None:
            f.d.rectangle((x + 1, 60, x + 17, 61), DUNKEL)
            if b := round(17 * t["regen"] / 100):
                f.d.rectangle((x + 1, 60, x + b, 61), BLAU)
    return f.bild


def wetter(daten: dict, ort: str, ansicht: str, heute: date, phase: int = symbole.STAND) -> Image.Image:
    tage = [t for t in daten["tage"] if t["datum"] >= heute.isoformat()]
    if ansicht == "tage" and len(tage) >= 6:
        return paar(_drei_tage(tage, heute, phase), _drei_tage(tage[3:], heute, phase))
    jetzt = _wetter(daten, ort, "jetzt", heute, phase)[0]
    return paar(jetzt, _drei_tage(tage[1:], heute, phase) if len(tage) > 1 else jetzt)


def seiten(tage: list[list[Image.Image]], heute: date) -> list[Image.Image]:
    """Kalenderseiten verteilen: ein Tag je Bildschirm, ein einzelner Tag laeuft ueber beide."""
    if len(tage) == 1:
        s = tage[0] if len(tage[0]) > 1 else [*tage[0], datum(heute)]
        return [paar(s[i], s[min(i + 1, len(s) - 1)]) for i in range(0, len(s), 2)]
    a, b = tage
    return [paar(a[min(i, len(a) - 1)], b[min(i, len(b) - 1)]) for i in range(max(len(a), len(b)))]


def pegel(daten: dict, name: str, jetzt: datetime, hoch: bool, phase: int = symbole.STAND) -> Image.Image:
    a, b, t = Flaeche(), Flaeche(), jetzt.timestamp()
    warn = pg.flut(daten, t)
    if warn:
        a.d.rectangle((0, 0, 63, 10), FLUTFARBE[warn["stufe"]])
        a.text(32, 3, "Sturmflut", WEISS, mitte=True)
    else:
        a.text(32, 3, kuerzen(sauber("Weser " + name), 60), GRAU, mitte=True)
    stand, trend, farbe = daten["stand"], daten["trend"], WEISS
    if stand is not None and t - daten["gemessen"] > 1800:
        stand = trend = None
    if stand is None:
        stand, farbe = pg.hoehe_um(daten["kurve"], t), GRAU
    if trend is None:
        x, y = pg.hoehe_um(daten["kurve"], t - 600), pg.hoehe_um(daten["kurve"], t + 600)
        trend = None if x is None or y is None else (y > x + 2) - (y < x - 2)
    if stand is not None:
        a.text(a.gross(3, 14, z := _meter(stand, 2 if stand < 1000 else 1), farbe), 23, "m", GRAU)
        if trend is not None:
            zug = (0, 0, 1, 2, 2, 1, 0, 0, 0)[phase % symbole.PHASEN]
            _pfeil(a.d, 53, 18 - trend * zug, trend, TUERKIS if trend > 0 else BLAU if trend < 0 else GRAU)
    kommt = [e for e in daten["ereignisse"] if e["zeit"] > t]
    f, y0 = (a, 35) if hoch else (b, 3)
    for y, e in zip((y0, y0 + 9, y0 + 18), kommt):
        c = FLUTFARBE.get(e["stufe"], TUERKIS if e["art"] == "HW" else BLAU)
        f.text(1, y, e["art"], c)
        f.text(16, y, f"{datetime.fromtimestamp(e['zeit'], jetzt.tzinfo):%H:%M}", WEISS)
        f.text(63, y, _meter(e["hoehe"], 1) + "m", c if e["stufe"] else GRAU, rechts=True)
    # Kurve: nebeneinander ueber beide Bildschirme, uebereinander gross auf dem unteren
    breit, oben, unten = (64, 6, 52) if hoch else (128, 35, 54)
    von, bis = t - 4 * 3600, t + (14 if hoch else 24) * 3600
    punkte = [pg.hoehe_um(daten["kurve"], von + (bis - von) * i / (breit - 1)) for i in range(breit)]
    if da := [p for p in punkte if p is not None]:
        tief, hoechst, nr = min(da), max(da), round((t - von) / (bis - von) * (breit - 1))
        for i, p in enumerate(punkte):
            f, x = (b, i) if hoch else ((a, b)[i // B], i % B)
            if p is not None:
                y = unten - round((p - tief) / max(1, hoechst - tief) * (unten - oben))
                f.d.line((x, y, x, 63), (16, 52, 92) if i > nr else (24, 84, 150))
                f.d.point((x, y), BLAU if i > nr else (150, 210, 255))
            if i == nr:
                f.d.line((x, oben - 3, x, 63), WEISS)
    return paar(a.bild, b.bild)


def strecken(streifen: Image.Image, hoch: bool) -> Image.Image:
    """Quadratisches 64er-Bild ueber beide ziehen: die Mitte ausschneiden und verdoppeln"""
    n = streifen.height // B
    aus = Image.new("RGB", (2 * B, streifen.height))
    for i in range(n):
        o = i * B
        for k in (0, 1):
            teil = (16, o + 32 * k, 48, o + 32 * k + 32) if hoch else (32 * k, o + 16, 32 * k + 32, o + 48)
            aus.paste(streifen.crop(teil).resize((B, B), Image.Resampling.NEAREST), (k * B, o))
    return aus
