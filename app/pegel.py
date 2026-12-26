"""Wasserstand und Gezeiten der Weser.

Messwert:    PEGELONLINE der Wasserstrassen- und Schifffahrtsverwaltung, jede Minute neu
Vorhersage:  amtliche Wasserstandsvorhersage des BSH (CC BY 4.0), auch fuer Sturmfluten
Alle Hoehen in Zentimetern ueber Pegelnull, Zeiten als Unix-Zeit.
"""
import asyncio, logging, re, time
from datetime import datetime
import httpx

BSH = "https://gdi.bsh.de/ldproxy/rest/services/WaterLevelForecast/collections/waterlevelforecastdata/items/{}?f=json"
WSV = "https://www.pegelonline.wsv.de/webservices/rest-api/v2/stations/{}/W/measurements.json?start=PT1H"
PEGEL = {"brake": {"name": "Brake", "wsv": "7febef93-09ce-49e9-9643-ecb3076ce9a7"}}
# Einteilung des BSH fuer die Nordsee: Zentimeter ueber dem mittleren Hochwasser
STUFEN = ((350, "Sehr schwere Sturmflut"), (250, "Schwere Sturmflut"), (150, "Sturmflut"), (75, "Erhöhter Wasserstand"))
FLUT = 150
FEHLER = (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError)
log = logging.getLogger("pixoo-board")


class PegelFehler(Exception):
    pass


def _zeit(t: str) -> float:
    return datetime.fromisoformat(t).timestamp()


def einstufen(ueber: float) -> str:
    return next((name for ab, name in STUFEN if ueber > ab), "")


def bsh_auswerten(daten: dict) -> dict:
    p = daten["properties"]
    mittel = {"HW": float(p["mean_high_water"]), "NW": float(p["mean_low_water"])}
    ereignisse = []
    for e in p["high_water_low_water"]:
        # Erst die amtliche Vorhersage, fuer spaetere Tage die automatische, sonst die reine Gezeit
        wert = next((e[k] for k in ("forecast_value", *(f"mos_forecast_r{i}_value" for i in range(7)), "tidal_prediction_value")
                     if e.get(k) is not None), None)
        if wert is None or e.get("event") not in mittel:
            continue
        ueber = float(wert) - mittel[e["event"]]
        ereignisse.append({"art": e["event"], "zeit": _zeit(e["event_timestamp"]), "hoehe": float(wert), "ueber": ueber,
                           "stufe": einstufen(ueber) if e["event"] == "HW" else ""})
    kurve = []
    for k in p["curve"]:
        wert = next((k[n] for n in ("measurement", "automated_curve_forecast", "tidal_prediction") if k.get(n) is not None), None)
        if wert is not None:
            kurve.append([_zeit(k["timestamp"]), float(wert)])
    if not ereignisse or len(kurve) < 2:
        raise ValueError("Vorhersage ist leer")
    text = re.sub(r"<[^>]*>", "", ((p.get("forecast_text") or {}).get("de") or ""))
    lage = p.get("official_warning_level_region") or ""
    return {"ereignisse": sorted(ereignisse, key=lambda e: e["zeit"]), "kurve": sorted(kurve), "text": " ".join(text.split())[:600],
            "lage": "" if lage == "Wasserstandsvorhersage" else lage[:80]}


def wsv_auswerten(werte: list, jetzt: float) -> dict:
    """Letzter Messwert und Trend ueber etwa 20 Minuten."""
    reihe = sorted((_zeit(w["timestamp"]), float(w["value"])) for w in werte if w.get("value") is not None)
    um, stand = reihe[-1]
    if jetzt - um > 1800:
        raise ValueError("Messwert ist zu alt")
    frueher = min(reihe, key=lambda r: abs(r[0] - (um - 1200)))
    if um - frueher[0] < 300:
        return {"stand": stand, "gemessen": um, "trend": None}
    d = (stand - frueher[1]) / (um - frueher[0]) * 1200
    return {"stand": stand, "gemessen": um, "trend": 1 if d > 2 else -1 if d < -2 else 0}


def hoehe_um(kurve: list, t: float) -> float | None:
    """Wert der Kurve zu einem Zeitpunkt, dazwischen gerade verbunden."""
    for (a, x), (b, y) in zip(kurve, kurve[1:]):
        if a <= t <= b:
            return x + (y - x) * (t - a) / (b - a) if b > a else x
    return None


def flut(daten: dict, jetzt: float) -> dict | None:
    """Hoechste angekuendigte Sturmflut der naechsten 36 Stunden."""
    liste = [e for e in daten["ereignisse"] if e["art"] == "HW" and jetzt - 3600 <= e["zeit"] <= jetzt + 36 * 3600 and e["ueber"] > FLUT]
    return max(liste, key=lambda e: e["hoehe"], default=None)


async def laden(pegel: str, alt: dict | None) -> dict:
    """Vorhersage alle 15 Minuten, Messwert bei jedem Aufruf."""
    jetzt = time.time()
    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as c:
        async def vorhersage():
            if alt and jetzt - alt.get("vorhersage_um", 0) < 900:
                return {k: alt[k] for k in ("ereignisse", "kurve", "text", "lage", "vorhersage_um")}
            try:
                r = await c.get(BSH.format(pegel))
                r.raise_for_status()
                return {**bsh_auswerten(r.json()), "vorhersage_um": jetzt}
            except FEHLER as e:
                log.warning("Wasserstandsvorhersage nicht abrufbar: %r", e)
                if alt and jetzt - alt.get("vorhersage_um", 0) < 12 * 3600:
                    return {k: alt[k] for k in ("ereignisse", "kurve", "text", "lage", "vorhersage_um")}
                raise PegelFehler("Die Wasserstandsvorhersage ist gerade nicht erreichbar") from e

        async def messwert():
            try:
                r = await c.get(WSV.format(PEGEL[pegel]["wsv"]))
                r.raise_for_status()
                return wsv_auswerten(r.json(), jetzt)
            except FEHLER as e:
                log.warning("Pegel nicht abrufbar, nehme die Vorhersage: %r", e)
                return {"stand": None, "gemessen": 0, "trend": None}

        v, m = await asyncio.gather(vorhersage(), messwert())
    return {**v, **m}
