"""Warnkarte des DWD in Pixeln: ganz Deutschland oder die Gegend um den Ort."""
import asyncio, colorsys, io, logging, math
from datetime import datetime, timedelta
import httpx
from PIL import Image
from . import symbole, zeichen
from .bild import DUNKEL, GRAU, TAGE, WARNFARBE, WEISS, Flaeche, _uhrzeit, gross_breite, hinweis, sauber, umbrechen, warnungen

log = logging.getLogger("pixoo-board")
LAND = (26, 74, 58)
STUFEN = ["minor", "moderate", "severe", "extreme"]
DE = (5.5, 47.0, 15.5, 55.3)      # West, Sued, Ost, Nord




class KartenFehler(Exception):
    pass


HITZE = (255, 120, 200)
WMS = "https://maps.dwd.de/geoserver/dwd/wms"
FEIN = 8            # so viele Kartenpixel je Leuchtpunkt laden
HOCH = 2.5          # Grad von Nord nach Sued auf der Karte der Umgebung


def _klasse(r, g, b) -> int:
    """-2 Grenzlinie, -1 kein Land, 0 keine Warnung, 1 bis 4 Warnstufe, 5 Hitze oder UV"""
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if s < .06 and v > .8:
        return -1
    if v < .55 or s < .15:
        return -2
    h *= 360
    return 3 if h < 18 or h >= 345 else 2 if h < 49 else 1 if h < 69 else 4 if h >= 318 else 5 if h >= 240 else 0


def raster(karte: Image.Image, breite: int, hoehe: int) -> list[list]:
    """Karte auf wenige Pixel bringen: je Pixel die Stufe oder None. Kleine Gebiete mit hoher Stufe gehen nicht unter."""
    karte = karte.convert("RGB")
    w, h = karte.size
    px, merk, zeilen = karte.load(), {}, []
    for y in range(hoehe):
        zeile = []
        for x in range(breite):
            n = [0] * 8     # hinten liegen -2 und -1
            for j in range(y * h // hoehe, (y + 1) * h // hoehe):
                for i in range(x * w // breite, (x + 1) * w // breite):
                    c = px[i, j]
                    if c not in merk:
                        merk[c] = _klasse(*c)
                    n[merk[c]] += 1
            land = sum(n[:6])
            if not land or land + n[-2] < sum(n) * .45:
                zeile.append(None)
            else:
                zeile.append(next((k for k in (4, 3, 2, 1, 5) if n[k] >= land * .34), 0))
        zeilen.append(zeile)
    return zeilen


def ausschnitt(lat: float, lon: float) -> tuple:
    """West, Sued, Ost, Nord der Umgebung. Der Ort sitzt etwas unter der Mitte, am Rand von Deutschland rueckt die Karte nach innen."""
    b = HOCH / math.cos(math.radians(lat))
    nord = max(DE[1] + HOCH, min(DE[3], lat + HOCH / 2 + .32))
    west = max(DE[0], min(DE[2] - b, lon - b / 2))
    return west, nord - HOCH, west + b, nord


async def _holen(c: httpx.AsyncClient, kasten: tuple, breite: int, hoehe: int) -> list[list]:
    r = await c.get(WMS, params={"service": "WMS", "version": "1.1.0", "request": "GetMap", "layers": "dwd:Warngebiete_Kreise,dwd:Warnungen_Landkreise",
                                 "bbox": ",".join(f"{v:.4f}" for v in kasten), "width": breite * FEIN, "height": hoehe * FEIN,
                                 "srs": "EPSG:4326", "styles": "", "format": "image/png"})
    r.raise_for_status()

    def lesen():
        with Image.open(io.BytesIO(r.content)) as b:
            return raster(b, breite, hoehe)
    erg = await asyncio.to_thread(lesen)
    if not any(s is not None for z in erg for s in z):
        raise ValueError("Karte ist leer")
    return erg


async def laden(lat: float, lon: float) -> dict:
    """Aktuelle Warnkarte des DWD: ganz Deutschland und die Umgebung des Ortes"""
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            return {"de": await _holen(c, DE, 47, 64), "umgebung": await _holen(c, ausschnitt(lat, lon), 64, 64), "lat": lat, "lon": lon}
    except (httpx.HTTPError, ValueError, OSError) as e:
        log.warning("Warnkarte nicht abrufbar: %r", e)
        raise KartenFehler("Die Warnkarte ist gerade nicht abrufbar") from e


def _male(f: Flaeche, r: list, x0: int, kasten: tuple, karte: dict, phase: int):
    for y, zeile in enumerate(r):
        for x, stufe in enumerate(zeile):
            if stufe is not None:
                f.d.point((x0 + x, y), LAND if not stufe else tuple(round(v * .82) for v in (HITZE if stufe == 5 else WARNFARBE[STUFEN[stufe - 1]])))
    w, s, o, n = kasten
    _ort(f, x0 + min(len(r[0]) - 1, int((karte["lon"] - w) / (o - w) * len(r[0]))), min(len(r) - 1, int((n - karte["lat"]) / (n - s) * len(r))), phase)


def _ort(f: Flaeche, x: int, y: int, phase: int):
    """Der eigene Ort pulsiert"""
    f.d.rectangle((x - 1, y - 1, x + 1, y + 1), (0, 0, 0))
    f.d.point((x, y), WEISS)
    if phase % symbole.PHASEN < 5:
        for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            f.d.point((x + a, y + b), WEISS)


def deutschland(karte: dict, phase: int = symbole.STAND) -> Image.Image:
    f, r = Flaeche(), karte["de"]
    _male(f, r, 5, DE, karte, phase)
    da = {s for z in r for s in z}
    for i, stufe in enumerate(STUFEN):    # welche Stufen es gerade irgendwo gibt
        f.d.rectangle((58, 57 - 8 * i, 62, 61 - 8 * i), WARNFARBE[stufe] if i + 1 in da else DUNKEL)
    return f.bild


def umgebung(karte: dict, phase: int = symbole.STAND) -> Image.Image:
    f = Flaeche()
    _male(f, karte["umgebung"], 0, ausschnitt(karte["lat"], karte["lon"]), karte, phase)
    return f.bild


def _wie_lange(sek: float) -> str:
    m = max(0, int(sek // 60)); return f"{m // 60}:{m % 60:02d}"


def streifen(f: Flaeche, w: dict, t: datetime, y: int, stunden: int = 24):
    """Zeitstrahl der naechsten Stunden, farbig von Beginn bis Ende der Warnung"""
    farbe = WARNFARBE[w["stufe"]]
    f.d.rectangle((2, y, 61, y + 5), DUNKEL)
    pos = lambda z: 2 + min(1, max(0, (z - t).total_seconds() / 3600 / stunden)) * 59
    f.d.rectangle((round(pos(w["von"] or t)), y, round(pos(w["bis"] or t + timedelta(hours=stunden))), y + 5), farbe)
    f.d.line((2, y - 2, 2, y + 7), WEISS)
    for k in range(6, stunden, 6):
        f.d.point((round(2 + k / stunden * 59), y + 7), GRAU)


def zeit(w: dict, t: datetime, phase: int = symbole.STAND) -> Image.Image:
    """Warnung mit Staerke der Boeen und Zeitstrahl"""
    f, farbe = Flaeche(), WARNFARBE[w["stufe"]]
    schrift = (0, 0, 0) if w["stufe"] in ("minor", "moderate") else WEISS
    zeilen = umbrechen(sauber(("Vorabinfo " if w.get("vorab") else "") + w["ereignis"]), 60, 2)
    if zeilen[-1].endswith("...") or zeilen[-1].endswith("…"):    # Boeen stehen ohnehin gross darunter
        zeilen = umbrechen(sauber(w["ereignis"].split(" mit ")[0]), 60, 2)
    unten = 10 if len(zeilen) == 1 else 18
    f.d.rectangle((0, 0, 63, unten), farbe)
    for i, z in enumerate(zeilen):
        f.text(32, 3 + 8 * i, z, schrift, mitte=True)
    art, boe = zeichen.warnart(w["ereignis"]), str(w.get("boe") or "")
    if boe:
        g = 2 if len(zeilen) == 1 else 1
        b, y = gross_breite(boe, g), 15 if g == 2 else 23
        x = (64 - b - 20) // 2
        f.gross(x, y, boe, WEISS, g)
        f.text(x + b + 2, 24 if g == 2 else 25, "km/h", GRAU)
    elif art and len(zeilen) == 1:
        zeichen.warnung(f.bild, 14, art, phase)
    else:
        f.text(32, 25, f"Stufe {STUFEN.index(w['stufe']) + 1} von 4", WEISS, mitte=True)
    streifen(f, w, t, 38)
    f.text(2, 49, "ab " + _uhrzeit(w["von"], t) if w["von"] and w["von"] > t else "jetzt", farbe)
    f.text(2, 57, "bis " + _uhrzeit(w["bis"], t) if w["bis"] else "Ende offen", GRAU)
    return f.bild


def countdown(w: dict, t: datetime) -> Image.Image:
    f, farbe, kommt = Flaeche(), WARNFARBE[w["stufe"]], bool(w["von"] and w["von"] > t)
    ziel = w["von"] if kommt else w["bis"]
    f.text(32, 3, "Beginnt in" if kommt else "Dauert noch" if ziel else "Warnung gilt", GRAU, mitte=True)
    z = _wie_lange((ziel - t).total_seconds()) if ziel else "jetzt"
    if ziel:
        g = 2 if gross_breite(z, 2) <= 62 else 1
        f.gross((64 - gross_breite(z, g)) // 2, 13 if g == 2 else 17, z, farbe, g)
    else:
        f.text(32, 18, z, farbe, mitte=True)
    streifen(f, w, t, 38)
    for x, wann, rechts in ((1, w["von"] or t, False), (63, w["bis"], True)):
        if wann:
            f.text(x, 50, f"{wann:%H:%M}", WEISS, rechts=rechts)
            f.text(x, 57, TAGE[wann.weekday()], GRAU, rechts=rechts)
    return f.bild


ANSICHTEN = ("", "karte", "umgebung", "karten", "zeit", "countdown", "karte_countdown")


def seiten(ansicht: str, liste: list[dict], ort: str, t: datetime, karte: dict | None, ladend: str, beide: bool, phase: int = symbole.STAND) -> list:
    """Seiten der Unwetter-Folie. Mit beide=True gehoeren immer zwei Bilder zusammen: (links, rechts)"""
    warn = warnungen(liste, ort, t, phase)
    ersatz = lambda: hinweis("Warnkarte", ladend)[0]
    de = lambda: deutschland(karte, phase) if karte else ersatz()
    um = lambda: umgebung(karte, phase) if karte else ersatz()
    zeiten = lambda: [zeit(w, t, phase) for w in liste] or warn
    noch = lambda: [countdown(w, t) for w in liste] or warn
    if not beide:
        return {"": lambda: warn, "karte": lambda: [de()], "umgebung": lambda: [um()], "karten": lambda: [de(), um()],
                "zeit": zeiten, "countdown": noch, "karte_countdown": lambda: [de(), *noch()]}[ansicht]()
    if ansicht == "karten":
        return [(de(), um())]
    if ansicht in ("karte", "karte_countdown", "zeit"):
        links = um() if ansicht == "zeit" else de()
        return [(links, s) for s in (noch() if ansicht == "karte_countdown" else zeiten())]
    if ansicht == "countdown" and liste:
        return list(zip(warn, noch()))
    rechts = um if ansicht == "umgebung" else de
    return [(s, rechts() if karte else s) for s in warn]
