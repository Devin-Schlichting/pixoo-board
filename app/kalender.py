"""Apple-Kalender (iCloud, CalDAV) und Kalender-Links (ICS)."""
import os
from datetime import date, datetime, time, timedelta
import caldav
import httpx
import icalendar
import recurring_ical_events
from caldav.elements import ical
from caldav.lib import error as cal_error

ICLOUD = os.environ.get("CALDAV_URL", "https://caldav.icloud.com/")
FARBEN = ["#3fa7ff", "#ff5d5d", "#4cd964", "#ffb020", "#c77dff", "#ff7ac6"]


class KalenderFehler(Exception):
    pass


def _farbe(roh, nr: int) -> str:
    s = str(roh or "")
    if len(s) in (7, 9) and s[0] == "#":
        try:
            int(s[1:], 16)
            return s[:7].lower()
        except ValueError:
            pass
    return FARBEN[nr % len(FARBEN)]


def _client(benutzer, passwort):
    return caldav.DAVClient(url=ICLOUD, username=benutzer, password=passwort, timeout=30)


def _uebersetzt(e: Exception) -> KalenderFehler:
    if isinstance(e, cal_error.AuthorizationError):
        return KalenderFehler("Anmeldung abgelehnt. Es muss ein app-spezifisches Passwort sein, "
                              "nicht das normale Apple-Passwort.")
    return KalenderFehler("iCloud ist gerade nicht erreichbar")


def icloud_liste(benutzer: str, passwort: str) -> list[dict]:
    try:
        with _client(benutzer, passwort) as c:
            erg = []
            for k in c.principal().calendars():
                try:
                    if "VEVENT" not in k.get_supported_components():
                        continue
                except (KeyError, cal_error.DAVError):
                    pass
                try:
                    farbe = k.get_property(ical.CalendarColor())
                except cal_error.DAVError:
                    farbe = None
                erg.append({"url": str(k.url), "name": k.get_display_name() or "Kalender",
                            "farbe": _farbe(farbe, len(erg)), "aktiv": True})
            return erg
    except Exception as e:
        raise _uebersetzt(e) from e


def _lokal(wert, zone):
    if isinstance(wert, datetime):
        return wert.astimezone(zone) if wert.tzinfo else wert.replace(tzinfo=zone)
    return datetime.combine(wert, time(), zone)


def termine_aus(kal: icalendar.Calendar, von: date, bis: date, zone, farbe: str) -> list[dict]:
    """Termine im Bereich [von, bis), Serientermine aufgeloest."""
    start, ende = datetime.combine(von, time(), zone), datetime.combine(bis, time(), zone)
    erg = []
    for t in recurring_ical_events.of(kal, skip_bad_series=True).between(start, ende):
        if str(t.get("STATUS", "")).upper() == "CANCELLED" or "DTSTART" not in t:
            continue
        roh = t["DTSTART"].dt
        ganz = not isinstance(roh, datetime)
        s, e = _lokal(roh, zone), _lokal(t.end, zone)
        if ganz and e <= s:
            e = datetime.combine(s.date() + timedelta(days=1), time(), zone)
        erg.append({"titel": str(t.get("SUMMARY", "")).strip() or "Ohne Titel",
                    "start": s, "ende": e, "ganztag": ganz, "farbe": farbe})
    return erg


def _ics(url: str) -> bytes:
    if url.lower().startswith("webcal://"):
        url = "https://" + url[9:]
    try:
        r = httpx.get(url, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return r.content
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise KalenderFehler("Der Kalender-Link lässt sich nicht öffnen") from e


def _parse(daten) -> icalendar.Calendar:
    try:
        return icalendar.Calendar.from_ical(daten)
    except (ValueError, IndexError) as e:
        raise KalenderFehler("Hinter dem Link steckt kein Kalender") from e


# (Tage ab heute, von, bis, Titel, Farbe); ohne Uhrzeit = ganztaegig
TEST = [
    (0, "18:00", "19:30", "Training", "#4cd964"), (0, "20:15", "22:00", "Kino mit Freunden", "#3fa7ff"),
    (1, "", "", "Geburtstag Oma", "#ff7ac6"), (1, "10:00", "11:30", "Frühstück bei Oma", "#ff7ac6"),
    (1, "15:00", "16:00", "Fahrrad reparieren", "#3fa7ff"), (2, "08:00", "15:00", "Berufsschule", "#ffb020"),
    (3, "08:00", "15:00", "Berufsschule", "#ffb020"), (3, "17:30", "18:00", "Zahnarzt", "#ff5d5d"),
    (4, "09:00", "10:00", "Teammeeting", "#ffb020"), (6, "19:00", "23:00", "Spieleabend", "#4cd964"),
]


def testtermine(von: date, bis: date, zone) -> list[dict]:
    erg = []
    for tage, a, b, titel, farbe in TEST:
        tag = von + timedelta(days=tage)
        if tag >= bis:
            continue
        if a:
            s, e = (datetime.combine(tag, time.fromisoformat(u), zone) for u in (a, b))
        else:
            s, e = (datetime.combine(tag + timedelta(days=i), time(), zone) for i in (0, 1))
        erg.append({"titel": titel, "start": s, "ende": e, "ganztag": not a, "farbe": farbe})
    return erg


def laden(quelle: dict, von: date, bis: date, zone) -> list[dict]:
    if quelle["typ"] == "test":
        return testtermine(von, bis, zone)
    if quelle["typ"] == "ics":
        return termine_aus(_parse(_ics(quelle["url"])), von, bis, zone, quelle["farbe"])
    erg = []
    aktive = [k for k in quelle["kalender"] if k["aktiv"]]
    if not aktive:
        return erg
    try:
        with _client(quelle["benutzer"], quelle["passwort"]) as c:
            for k in aktive:
                # Einen Tag Rand mitnehmen; genau zugeschnitten wird in termine_aus.
                treffer = c.calendar(url=k["url"]).search(
                    event=True, expand=False,
                    start=datetime.combine(von - timedelta(days=1), time(), zone),
                    end=datetime.combine(bis + timedelta(days=1), time(), zone))
                for t in treffer:
                    try:
                        erg += termine_aus(_parse(t.data), von, bis, zone, k["farbe"])
                    except (KalenderFehler, ValueError):
                        continue  # ein kaputter Eintrag soll nicht den ganzen Kalender blockieren
    except Exception as e:
        raise _uebersetzt(e) from e
    return erg
