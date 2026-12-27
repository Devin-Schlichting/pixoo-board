"""Wetter, Vorhersage und Warnungen ausschliesslich vom Deutschen Wetterdienst (DWD).

Vorhersage:   MOSMIX von opendata.dwd.de, dazu die Tageswerte der WarnWetter-App, wo es sie gibt
Messwerte:    10-Minuten-Werte von opendata.dwd.de
Warnungen:    dieselben Dateien wie in der WarnWetter-App
Ortssuche:    Stationsliste des DWD
"""
import asyncio, io, logging, math, re, time, zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import httpx

OFFEN = "https://opendata.dwd.de/"
MOSMIX = OFFEN + "weather/local_forecasts/mos/MOSMIX_L/single_stations/{0}/kml/MOSMIX_L_{1}_{0}.kmz"
ZEHN = OFFEN + "climate_environment/CDC/observations_germany/climate/10_minutes/"
MESSUNG = {  # Groesse: (Stationsliste, Datei je Station, Spalte)
    "temperatur": (ZEHN + "air_temperature/now/zehn_now_tu_Beschreibung_Stationen.txt",
                   ZEHN + "air_temperature/now/10minutenwerte_TU_{}_now.zip", "TT_10"),
    "wind": (ZEHN + "wind/now/zehn_now_ff_Beschreibung_Stationen.txt",
             ZEHN + "wind/now/10minutenwerte_wind_{}_now.zip", "FF_10"),
}
KATALOG = "https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/mosmix_stationskatalog.cfg?view=nasPublication"
DWD = "https://s3.eu-central-1.amazonaws.com/app-prod-static.warnwetter.de/v16/"
DWD_APP = "https://app-prod-ws.warnwetter.de/v30/stationOverviewExtended"
STUFEN = ["minor", "moderate", "severe", "extreme"]  # gelb, orange, rot, violett
REGEN = ("drizzle", "rain", "heavy")
NASS = ("thunderstorm", "hail", "snow", "sleet", *REGEN)
MAX_ENTFERNUNG = 60  # km; weiter weg ist ein Messwert nicht mehr aussagekraeftig
FEHLER = (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError, zipfile.BadZipFile, ET.ParseError)
log = logging.getLogger("pixoo-board")


class WetterFehler(Exception):
    pass


# ---------- Stationen ----------
def entfernung(a: float, b: float, c: float, d: float) -> float:
    """Kilometer zwischen zwei Punkten, fuer kurze Strecken genau genug."""
    return math.hypot((a - c) * 111.2, (b - d) * 111.2 * math.cos(math.radians((a + c) / 2)))


def katalog_lesen(text: str) -> list[dict]:
    erg = []
    for z in text.splitlines():
        m = re.match(r"^\s*(\S{4,5})\s+(\S{4})\s(.{20})\s+(-?\d+)\.(\d\d)\s+(-?\d+)\.(\d\d)\s+(-?\d+)", z)
        if not m or m[1] == "-----" or "SWIS-PUNKT" in m[3]:
            continue
        # Der Katalog nennt Grad und Minuten: 53.21 heisst 53 Grad 21 Minuten
        lat, lon = int(m[4]) + int(m[5]) / 60, int(m[6]) + int(m[7]) / 60
        if (m[1].startswith("10") or m[1][0].isalpha()) and 47.2 < lat < 55.2 and 5.8 < lon < 15.1:
            erg.append({"id": m[1], "name": m[3].strip().title(), "lat": round(lat, 4), "lon": round(lon, 4), "hoehe": int(m[8])})
    if not erg:
        raise ValueError("Stationskatalog ist leer")
    return erg


def messstationen_lesen(text: str, heute: date) -> list[dict]:
    erg, ab = {}, (heute - timedelta(days=3)).strftime("%Y%m%d")
    for z in text.splitlines():
        m = re.match(r"^\s*(\d{1,5})\s+\d{8}\s+(\d{8})\s+(-?\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(.+?)\s{2,}", z)
        if m and m[2] >= ab:
            erg[m[1].zfill(5)] = {"id": m[1].zfill(5), "name": m[6], "lat": float(m[4]), "lon": float(m[5])}
    if not erg:
        raise ValueError("Stationsliste ist leer")
    return list(erg.values())


def naechste(stationen: list[dict], lat: float, lon: float, anzahl: int = 1) -> list[dict]:
    return sorted(({**s, "km": entfernung(lat, lon, s["lat"], s["lon"])} for s in stationen), key=lambda s: s["km"])[:anzahl]


_listen: dict[str, tuple[float, list]] = {}


async def _liste(c: httpx.AsyncClient, url: str, lesen) -> list[dict]:
    """Stationslisten aendern sich selten: einmal am Tag laden, bei Stoerung die alte behalten."""
    um, daten = _listen.get(url, (0, None))
    if daten and time.time() - um < 86400:
        return daten
    try:
        r = await c.get(url, follow_redirects=True)
        r.raise_for_status()
        daten = await asyncio.to_thread(lesen, r.content.decode("latin-1"))
        _listen[url] = (time.time(), daten)
    except FEHLER:
        if not daten:
            raise
    return daten


# ---------- Vorhersage ----------
def _hell(lat: float, lon: float, t: datetime) -> bool:
    """Steht die Sonne ueber dem Horizont?"""
    t = t.astimezone(timezone.utc)
    g = 2 * math.pi / 365 * (t.timetuple().tm_yday - 1 + (t.hour - 12) / 24)
    dekl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
    zeitgl = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    winkel = math.radians((t.hour * 60 + t.minute + zeitgl + 4 * lon) / 4 - 180)
    b = math.radians(lat)
    return math.sin(b) * math.sin(dekl) + math.cos(b) * math.cos(dekl) * math.cos(winkel) > math.sin(math.radians(-0.83))


def _stunden_icon(ww: float | None, regen: float | None, wolken: float | None, hell: bool) -> str:
    """Symbol aus Wettercode (ww), Niederschlag (mm) und Bewoelkung (%)."""
    w = int(ww or 0)
    if w in (17, 29) or w >= 91:
        return "thunderstorm"
    if 45 <= w <= 49:
        return "fog"
    if (regen or 0) > 0.5:
        if w in (56, 57, 66, 67, 68, 69, 83, 84):
            return "sleet"
        if 70 <= w <= 79 or w in (85, 86):
            return "snow"
        if 87 <= w <= 90:
            return "hail"
        return "heavy" if regen >= 10 else "rain" if regen >= 2.5 else "drizzle"  # Stufen des DWD je Stunde
    n = wolken or 0
    return "cloudy" if n >= 80 else ("partly-cloudy-" if n >= 25 else "clear-") + ("day" if hell else "night")


def mosmix_lesen(roh: bytes, lat: float, lon: float) -> list[dict]:
    """Stundenwerte aus einer MOSMIX-Datei (gezipptes KML)."""
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        baum = ET.fromstring(z.read(z.namelist()[0]))
    d = "{https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd}"
    zeiten = [datetime.fromisoformat(e.text) for e in baum.iter(d + "TimeStep")]
    werte = {}
    for f in baum.iter(d + "Forecast"):
        name = f.get(d + "elementName")
        if name in ("TTT", "FF", "DD", "N", "ww", "RR1c", "R101", "FX1"):
            werte[name] = [None if x == "-" else float(x) for x in f.find(d + "value").text.split()]
    erg = []
    for i, t in enumerate(zeiten):
        w = {k: v[i] if i < len(v) else None for k, v in werte.items()}
        erg.append({"zeit": t, "temperature": None if w.get("TTT") is None else round(w["TTT"] - 273.15, 1),
                    "precipitation": w.get("RR1c"), "precipitation_probability": w.get("R101"),
                    "wind": None if w.get("FF") is None else w["FF"] * 3.6, "richtung": w.get("DD"),
                    "boeen": None if w.get("FX1") is None else w["FX1"] * 3.6,
                    "icon": _stunden_icon(w.get("ww"), w.get("RR1c"), w.get("N"), _hell(lat, lon, t))})
    if not erg:
        raise ValueError("Vorhersage ist leer")
    return erg


_frueher: dict[str, list] = {}


async def _mosmix(c: httpx.AsyncClient, st: dict, heute: date) -> list[dict]:
    """Neueste Vorhersage. Sie beginnt erst jetzt, deshalb kommen die Stunden seit
    Mitternacht aus der Vorhersage von gestern Abend dazu."""
    r = await c.get(MOSMIX.format(st["id"], "LATEST"))
    r.raise_for_status()
    neu = await asyncio.to_thread(mosmix_lesen, r.content, st["lat"], st["lon"])
    gestern = (heute - timedelta(days=1)).strftime("%Y%m%d")
    alt = []
    for lauf in ("21", "15"):
        url = MOSMIX.format(st["id"], gestern + lauf)
        if url not in _frueher:
            try:
                r = await c.get(url)
                r.raise_for_status()
                if len(_frueher) > 20:
                    _frueher.clear()
                _frueher[url] = await asyncio.to_thread(mosmix_lesen, r.content, st["lat"], st["lon"])
            except FEHLER:
                continue
        alt = _frueher[url]
        break
    return [s for s in alt if s["zeit"] < neu[0]["zeit"]] + neu


def _regen_staerke(stunden: list[dict]) -> str:
    mengen = [s.get("precipitation") or 0 for s in stunden]
    if max(mengen) >= 10 or sum(mengen) >= 20:
        return "heavy"
    return "rain" if max(mengen) >= 2.5 or sum(mengen) >= 5 else "drizzle"


def _tag_icon(stunden: list[dict]) -> str:
    """Ein Symbol fuer den ganzen Tag. Niederschlag zaehlt nach Tagesmenge, weil leichter
    Regen ueber viele Stunden sonst in keinem einzelnen Stundensymbol auftaucht."""
    alle = [s["icon"].replace("-night", "-day") for s in stunden if s.get("icon")]
    if not alle:
        return "cloudy"
    if "thunderstorm" in alle:
        return "thunderstorm"
    menge = sum(s.get("precipitation") or 0 for s in stunden)
    chance = [s["precipitation_probability"] for s in stunden if s.get("precipitation_probability") is not None]
    nass = Counter("rain" if i in REGEN else i for i in alle if i in NASS)
    if sum(nass.values()) >= 3 or menge >= 1 and (not chance or max(chance) >= 40):
        if nass:
            art = nass.most_common(1)[0][0]
            return _regen_staerke(stunden) if art == "rain" else art
        kalt = [s["temperature"] for s in stunden if (s.get("precipitation") or 0) > 0 and s.get("temperature") is not None]
        return "snow" if kalt and sum(kalt) / len(kalt) <= 0.5 else _regen_staerke(stunden)
    # Sonst das haeufigste Symbol am Tag (7 bis 20 Uhr)
    tags = [s["icon"].replace("-night", "-day") for s in stunden if s.get("icon") and 7 <= s["_zeit"].hour <= 20]
    return Counter(tags or alle).most_common(1)[0][0]


def auswerten(stunden: list[dict], heute: date, zone) -> list[dict]:
    tage: dict[date, list] = {}
    for s in stunden:
        s = {**s, "_zeit": s["zeit"].astimezone(zone)}
        tage.setdefault(s["_zeit"].date(), []).append(s)
    liste = []
    for tag in sorted(tage):
        temps = [s["temperature"] for s in tage[tag] if s["temperature"] is not None]
        if tag < heute or not temps or tag > heute and len(temps) < 12:
            continue
        chance = [s["precipitation_probability"] for s in tage[tag] if s["precipitation_probability"] is not None]
        liste.append({"datum": tag.isoformat(), "min": min(temps), "max": max(temps),
                      "regen": max(chance) if chance else None, "icon": _tag_icon(tage[tag])})
    return liste


# Symbolnummern der WarnWetter-App
DWD_SYMBOL = {1: "clear-day", 2: "partly-cloudy-day", 3: "partly-cloudy-day", 4: "cloudy", 5: "fog", 6: "fog",
              **dict.fromkeys((7, 10, 18), "drizzle"), 8: "rain", **dict.fromkeys((9, 11, 19), "heavy"), **dict.fromkeys((12, 13, 20, 21), "sleet"),
              **dict.fromkeys((14, 15, 16, 22, 23), "snow"), **dict.fromkeys((17, 24, 25), "hail"),
              **dict.fromkeys((26, 27, 28, 29, 30), "thunderstorm"), 31: "wind"}


def dwd_tage(erg: dict, station: dict | None) -> bool:
    """Hoechst-, Tiefstwerte und Symbole durch die Werte der WarnWetter-App ersetzen."""
    tage = {t.get("dayDate"): t for t in (station or {}).get("days") or []}
    gut = lambda x: isinstance(x, int) and x != 32767  # 32767 = kein Wert
    treffer = False
    for t in erg["tage"]:
        d = tage.get(t["datum"])
        if not d or not gut(d.get("temperatureMin")) or not gut(d.get("temperatureMax")):
            continue
        t.update(min=d["temperatureMin"] / 10, max=d["temperatureMax"] / 10, icon=DWD_SYMBOL.get(d.get("icon"), t["icon"]))
        treffer = True
    return treffer


async def _app_station(c: httpx.AsyncClient, nahe: list[dict]) -> tuple[dict, dict | None]:
    """Vorhersagestation wie in der WarnWetter-App: die naechste, die es dort gibt (fuer Brake ist das Elsfleth).
    Gibt es in der Naehe keine, die naechste ueberhaupt, dann ohne App-Werte."""
    wahl = [s for s in nahe if s["km"] <= 20]
    try:
        if wahl:
            r = await c.get(DWD_APP, params={"stationIds": ",".join(s["id"] for s in wahl)})
            r.raise_for_status()
            alle = r.json()
            for s in wahl:
                tage = (alle.get(s["id"]) or {}).get("days") or []
                if any(t.get("temperatureMax") not in (None, 32767) for t in tage):
                    return s, alle[s["id"]]
    except FEHLER as e:
        log.warning("App-Vorhersage nicht abrufbar, nehme MOSMIX: %r", e)
    return nahe[0], None


# ---------- Messwerte ----------
def messwert_lesen(roh: bytes, spalte: str, jetzt: datetime) -> float | None:
    """Neuester Wert, hoechstens zwei Stunden alt."""
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        zeilen = z.read(next(n for n in z.namelist() if n.startswith("produkt"))).decode("latin-1").splitlines()
    kopf = [k.strip() for k in zeilen[0].split(";")]
    i, j = kopf.index(spalte), kopf.index("MESS_DATUM")
    for z in reversed(zeilen[1:]):
        w = [x.strip() for x in z.split(";")]
        if len(w) <= max(i, j) or float(w[i]) <= -999:
            continue
        t = datetime.strptime(w[j], "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
        return float(w[i]) if jetzt - t <= timedelta(hours=2) else None
    return None


async def _messen(c: httpx.AsyncClient, was: str, lat: float, lon: float, jetzt: datetime) -> tuple[float, dict, float | None] | None:
    """Messwert der naechsten Station, die gerade etwas liefert."""
    liste, datei, spalte = MESSUNG[was]
    try:
        stationen = await _liste(c, liste, lambda t: messstationen_lesen(t, jetzt.date()))
    except FEHLER as e:
        log.warning("Messstationen nicht abrufbar: %r", e)
        return None
    for s in naechste(stationen, lat, lon, 5):
        if s["km"] > MAX_ENTFERNUNG:
            break
        try:
            r = await c.get(datei.format(s["id"]))
            r.raise_for_status()
            wert = messwert_lesen(r.content, spalte, jetzt)
        except FEHLER:
            continue
        if wert is not None:
            try:
                grad = messwert_lesen(r.content, "DD_10", jetzt) if was == "wind" else None
            except FEHLER:  # ohne Richtung gilt die aus der Vorhersage
                grad = None
            return wert, s, grad
    return None


def _wo(s: dict) -> str:
    return f"{s['name']} ({round(s['km'])} km)" if s["km"] >= 1 else s["name"]


async def laden(lat: float, lon: float, zone) -> dict:
    jetzt = datetime.now(zone)
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            st, app = await _app_station(c, naechste(await _liste(c, KATALOG, katalog_lesen), lat, lon, 5))
            stunden, temp, wind = await asyncio.gather(
                _mosmix(c, st, jetzt.date()), _messen(c, "temperatur", lat, lon, jetzt), _messen(c, "wind", lat, lon, jetzt))
            erg = {"tage": auswerten(stunden, jetzt.date(), zone)}
            app = dwd_tage(erg, app) if app else False
    except FEHLER as e:
        log.warning("DWD-Wetter nicht abrufbar: %r", e)
        raise WetterFehler("Der Deutsche Wetterdienst ist gerade nicht erreichbar") from e
    nah = min(stunden, key=lambda s: abs(s["zeit"] - jetzt))
    erg["temperatur"] = temp[0] if temp else nah["temperature"]
    erg["wind"] = wind[0] * 3.6 if wind else nah["wind"]
    # Woher der Wind kommt, in Grad
    erg["richtung"] = wind[2] if wind and wind[2] is not None else nah["richtung"]
    erg["icon"] = nah["icon"]
    erg["boeen"] = nah.get("boeen")
    erg["stunden"] = [{"um": s["zeit"].timestamp(), "t": s["temperature"], "regen": s["precipitation_probability"]}
                      for s in stunden if s["temperature"] is not None and -3600 < (s["zeit"] - jetzt).total_seconds() < 20 * 3600]
    erg["quelle"] = f"Vorhersage vom DWD für {_wo(st)}" + (", wie in der WarnWetter-App." if app else ".")
    erg["messung"] = (f"Temperatur gemessen in {_wo(temp[1])}" if temp else "Temperatur aus der Vorhersage") + \
        (f", Wind in {_wo(wind[1])}. " if wind else ", Wind aus der Vorhersage. ")
    return erg


# ---------- Warnungen ----------
def _ereignis(roh: str) -> str:
    """Aus "SCHWERES GEWITTER mit STURMBÖEN" wird "Schweres Gewitter mit Sturmböen"."""
    klein = {"MIT", "UND", "VOR", "DURCH", "IN", "BIS"}
    return " ".join(w.lower() if w in klein else w.capitalize() if w.isupper() else w for w in roh.split())


def _innen(lat: float, lon: float, p: list[float]) -> bool:
    """Liegt der Punkt im Vieleck? p = [Breite, Laenge, Breite, Laenge, ...]"""
    drin, n = False, len(p) // 2
    for i in range(n):
        a, b, c, d = p[2 * i], p[2 * i + 1], p[2 * i - 2], p[2 * i - 1]
        if (a > lat) != (c > lat) and lon < (d - b) * (lat - a) / (c - a) + b:
            drin = not drin
    return drin


def _boe(w: dict) -> int:
    """Staerkste angekuendigte Boe in km/h, 0 wenn es keine Windwarnung ist"""
    if not re.search(r"bö|sturm|orkan|wind|gewitter", str(w.get("event") or "").lower()):
        return 0
    return max((int(z) for z in re.findall(r"(\d{2,3}) km/h", str(w.get("description") or ""))), default=0)


def dwd_auswerten(feeds: list[dict], lat: float, lon: float, hoehe: float, zone) -> list[dict]:
    erg = {}
    for feed in feeds:
        for w in feed["warnings"]:
            gilt = any(_innen(lat, lon, g.get("polygon") or []) and hoehe >= (g.get("altitudeStart") or 0)
                       and hoehe <= (g.get("altitudeEnd") or 9000) for g in w.get("regions") or [])
            if not gilt:
                continue
            zeit = lambda k: datetime.fromtimestamp(w[k] / 1000, zone) if w.get(k) else None
            # Die App zaehlt eins hoeher als der DWD: 2 = gelb bis 5 = violett
            stufe = STUFEN[max(0, min(3, int(w.get("level") or 2) - 2))]
            e = {"ereignis": _ereignis(w.get("event") or "Warnung"), "stufe": stufe, "von": zeit("start"),
                 "bis": zeit("end"), "vorab": bool(w.get("isVorabinfo")), "boe": _boe(w)}
            alt = erg.setdefault((e["ereignis"].lower(), stufe, e["vorab"]), e)
            # Mehrere Meldungen derselben Art zusammenfassen, wenn sie sich beruehren
            if alt is not e:
                alt["boe"] = max(alt["boe"], e["boe"])
                if alt["bis"] and e["von"] and e["von"] <= alt["bis"] and alt["von"] and e["bis"] and e["bis"] >= alt["von"]:
                    alt["von"], alt["bis"] = min(alt["von"], e["von"]), max(alt["bis"], e["bis"])
                else:
                    erg[(e["ereignis"], stufe, e["vorab"], str(e["von"]))] = e
    return sorted(erg.values(), key=lambda w: (w["vorab"], -STUFEN.index(w["stufe"]), str(w["von"])))


_puffer: dict[str, tuple[str, dict]] = {}


async def _feed(c: httpx.AsyncClient, name: str) -> dict:
    """Warnungen der WarnWetter-App. Nur neu laden, wenn sich etwas geaendert hat."""
    marke, daten = _puffer.get(name, ("", None))
    r = await c.get(DWD + name, headers={"If-None-Match": marke} if marke else {})
    if r.status_code != 304:
        r.raise_for_status()
        daten = await asyncio.to_thread(r.json)
        if not isinstance(daten.get("warnings"), list):
            raise ValueError("unerwartete Antwort")
        _puffer[name] = (r.headers.get("etag", ""), daten)
    if time.time() - daten["time"] / 1000 > 2 * 3600:
        raise ValueError("Warnungen sind veraltet")
    return daten


async def warnungen(lat: float, lon: float, hoehe: float, zone) -> list[dict]:
    """Amtliche Warnungen des DWD fuer diesen Punkt."""
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            feeds = [await _feed(c, n) for n in ("gemeinde_warnings_v2.json", "warnings_nowcast.json")]
        return await asyncio.to_thread(dwd_auswerten, feeds, lat, lon, hoehe, zone)
    except FEHLER as e:
        log.warning("DWD-Warnungen nicht abrufbar: %r", e)
        raise WetterFehler("Warnungen sind gerade nicht abrufbar") from e


# ---------- Ortssuche ----------
def _schlicht(t: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.lower().replace(a, b)
    return " ".join(t.split(" (")[0].split())


async def orte(suche: str) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            alle = await _liste(c, KATALOG, katalog_lesen)
    except FEHLER as e:
        raise WetterFehler("Die Stationsliste des DWD ist gerade nicht erreichbar") from e
    q = _schlicht(suche)
    treffer = sorted((s for s in alle if q in _schlicht(s["name"])),
                     key=lambda s: (not _schlicht(s["name"]).startswith(q), len(s["name"]), s["name"]))
    return [{"name": s["name"], "zusatz": f"DWD-Station {s['id']}, {s['hoehe']} m", "lat": s["lat"], "lon": s["lon"],
             "hoehe": s["hoehe"]} for s in treffer[:8]]
