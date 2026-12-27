"""Sonne, Mond und Feiertage: alles berechnet, ohne Internet."""
import math
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from .wetter import _hell


@lru_cache(64)
def sonne(tag: date, lat: float, lon: float, zone) -> tuple[datetime | None, datetime | None]:
    """Auf- und Untergang auf die Minute genau (Fehler etwa zwei Minuten)"""
    start = datetime.combine(tag, time(), zone).astimezone(timezone.utc)
    auf = unter = None
    vorher = _hell(lat, lon, start)
    for m in range(1, 1500):
        t = start + timedelta(minutes=m)
        if t.astimezone(zone).date() != tag:
            break
        if (jetzt := _hell(lat, lon, t)) != vorher:
            if jetzt:
                auf = t.astimezone(zone)
            else:
                unter = t.astimezone(zone)
            vorher = jetzt
    return auf, unter


def mond(t: datetime) -> tuple[float, bool]:
    """Beleuchteter Anteil (0 bis 1) und ob er zunimmt. Nach Meeus, Kapitel 48."""
    T = (t.timestamp() / 86400 + 2440587.5 - 2451545) / 36525
    D, M, N = (math.radians(x % 360) for x in (297.8501921 + 445267.1114034 * T, 357.5291092 + 35999.0502909 * T, 134.9633964 + 477198.8675055 * T))
    i = 180 - math.degrees(D) - 6.289 * math.sin(N) + 2.1 * math.sin(M) - 1.274 * math.sin(2 * D - N) - 0.658 * math.sin(2 * D) - 0.214 * math.sin(2 * N) - 0.11 * math.sin(D)
    return (1 + math.cos(math.radians(i))) / 2, math.sin(math.radians(i)) > 0


@lru_cache(8)
def vollmond(tag: date, zone) -> date:
    """Naechster Vollmond ab diesem Tag"""
    t = datetime.combine(tag, time(), zone)
    while not mond(t)[1]:              # erst zum Neumond, falls er gerade abnimmt
        t += timedelta(hours=1)
    while mond(t)[1]:
        t += timedelta(hours=1)
    return t.date()


def ostern(jahr: int) -> date:
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    return date(jahr, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def feiertage(jahr: int) -> dict[date, str]:
    """Gesetzliche Feiertage in Niedersachsen"""
    o = ostern(jahr)
    return {date(jahr, 1, 1): "Neujahr", o - timedelta(2): "Karfreitag", o + timedelta(1): "Ostermontag", date(jahr, 5, 1): "Tag der Arbeit",
            o + timedelta(39): "Himmelfahrt", o + timedelta(50): "Pfingstmontag", date(jahr, 10, 3): "Tag der Einheit",
            date(jahr, 10, 31): "Reformationstag", date(jahr, 12, 25): "1. Weihnachtstag", date(jahr, 12, 26): "2. Weihnachtstag"}


ZIELE = {"feiertag": "Nächster Feiertag", "weihnachten": "Weihnachten", "silvester": "Silvester", "ostern": "Ostern", "wochenende": "Wochenende", "eigen": "Eigenes Datum"}


def _jaehrlich(tag: date, heute: date) -> date:
    for jahr in range(heute.year, heute.year + 9):
        try:
            if (t := tag.replace(year=jahr)) >= heute:
                return t
        except ValueError:            # 29. Februar
            continue
    return tag


def ziel(was: str, heute: date, name: str = "", datum: str = "", jaehrlich: bool = False) -> tuple[date, str] | None:
    """Worauf der Countdown zaehlt. None: nichts eingetragen oder schon vorbei."""
    if was == "eigen":
        try:
            tag = date.fromisoformat(datum)
        except ValueError:
            return None
        tag = _jaehrlich(tag, heute) if jaehrlich else tag
        return (tag, name or "Mein Tag") if tag >= heute else None
    if was == "weihnachten":
        return _jaehrlich(date(heute.year, 12, 24), heute), "Weihnachten"
    if was == "silvester":
        return _jaehrlich(date(heute.year, 12, 31), heute), "Silvester"
    if was == "ostern":
        return next(o for j in (0, 1) if (o := ostern(heute.year + j)) >= heute), "Ostern"
    if was == "wochenende":
        return heute + timedelta((5 - heute.weekday()) % 7 if heute.weekday() < 5 else 0), "Wochenende"
    return min((t, n) for j in (0, 1) for t, n in feiertage(heute.year + j).items() if t >= heute)
