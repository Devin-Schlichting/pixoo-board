import asyncio, os, sys, tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
os.environ.update(DATEN=tempfile.mkdtemp(), TEST="1", TZ="Europe/Berlin")
sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]
import icalendar, pytest
from falscher_pixoo import FalscherPixoo
from app import bild, kalender, schau as sm, wetter
from app.speicher import Speicher
Z = ZoneInfo("Europe/Berlin")


ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:x
BEGIN:VEVENT
UID:1
DTSTART;TZID=Europe/Berlin:20261005T080000
DTEND;TZID=Europe/Berlin:20261005T093000
RRULE:FREQ=WEEKLY;BYDAY=MO
EXDATE;TZID=Europe/Berlin:20261228T080000
SUMMARY:Berufsschule
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261224
DTEND;VALUE=DATE:20261227
SUMMARY:Weihnachten
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART:20261226T170000Z
DTEND:20261226T193000Z
SUMMARY:Essen
END:VEVENT
BEGIN:VEVENT
UID:4
STATUS:CANCELLED
DTSTART:20261226T100000Z
DTEND:20261226T110000Z
SUMMARY:Abgesagt
END:VEVENT
BEGIN:VEVENT
UID:5
DTSTART;TZID=Europe/Berlin:20261226T220000
DTEND;TZID=Europe/Berlin:20261227T020000
SUMMARY:Party
END:VEVENT
END:VCALENDAR"""


@pytest.fixture
def s(tmp_path):
    return sm.Schau(Speicher(str(tmp_path)))


def test_termine(s, monkeypatch):
    t = datetime(2026, 12, 26, 16, 0, tzinfo=Z)
    l = kalender.termine_aus(icalendar.Calendar.from_ical(ICS), t.date(), t.date() + timedelta(days=12), Z, "#ff0000")
    s.termine = {"a": {"liste": l, "um": 1, "fehler": "", "versuch": 0}}
    d = dict(s._kalender_tage("zwei", t))
    assert [(e["zeit"], e["titel"]) for e in d[date(2026, 12, 26)]] == [("", "Weihnachten"), ("18:00-20:30", "Essen"), ("22:00", "Party")]
    assert [(e["zeit"], e["titel"]) for e in d[date(2026, 12, 27)]] == [("bis 02:00", "Party")]
    w = dict(s._kalender_tage("woche", t))
    assert w[date(2026, 12, 28)] == []          # Serientermin faellt an dem Tag aus
    assert [e["titel"] for e in dict(s._kalender_tage("heute", t.replace(hour=23)))[t.date()]] == ["Weihnachten", "Party"]
    assert any(x["titel"] == "Berufsschule" and x["start"].date() == date(2027, 1, 4) for x in l)


def test_nacht():
    n = {"aktiv": True, "von": "23:00", "bis": "06:30"}
    assert [sm.in_nacht(n, datetime(2026, 1, 1, h)) for h in (22, 23, 3, 7)] == [False, True, True, False]


def test_wetter():
    st = [{"zeit": datetime(2026, 12, 26, h, tzinfo=Z), "temperature": h / 2 - 3, "icon": "rain" if 9 < h < 14 else "cloudy",
           "precipitation_probability": None if h < 16 else h, "precipitation": 0} for h in range(24)]
    t = wetter.auswerten(st, date(2026, 12, 26), Z)
    assert t == [{"datum": "2026-12-26", "min": -3.0, "max": 8.5, "regen": 23, "icon": "drizzle"}]
    assert len(wetter.auswerten(st[22:], date(2026, 12, 26), Z)) == 1   # auch spaet abends gibt es "heute"
    w = {"temperatur": 8.7, "icon": "cloudy", "wind": 18.4, "tage": t}
    for a in ("jetzt", "tage"):
        mit, ohne = (bild.wetter(w, o, a, date(2026, 12, 26))[0] for o in ("Brake", ""))
        assert mit.size == (64, 64) and mit.crop((0, 0, 64, 8)).getbbox() and not ohne.crop((0, 0, 64, 4)).getbbox()


@pytest.mark.parametrize("t", ["🎄🎄", "", "Donaudampfschifffahrtsgesellschaftskapitän", "a\nb", "Łódź", "漢字"])
def test_texte(t):
    e = [{"zeit": "08:00", "titel": t, "farbe": (9, 9, 9)}]
    tage = [(date(2026, 12, 26) + timedelta(days=i), e * 9) for i in range(7)]
    assert len(bild.liste(tage[:1], date(2026, 12, 26), bild.BLAU, "x")) > 1
    bild.woche(tage, date(2026, 12, 26), bild.BLAU)
    for z in bild.umbrechen(bild.sauber(t), 58, 2):
        assert bild.breite(z) <= 58


def test_diashow(s, monkeypatch, request):
    p = FalscherPixoo()
    request.addfinalizer(lambda: (p.s.shutdown(), p.s.server_close()))
    s.d["pixoo"]["ip"] = "127.0.0.1"
    o = s.d["folien"][0]["ort"]
    s.wetter[(o["lat"], o["lon"])] = {"daten": {"temperatur": 5, "wind": 10, "icon": "cloudy", "tage": []}, "um": sm.time.time(), "fehler": "", "versuch": 0}
    uhr = [1000.0]
    monkeypatch.setattr(sm.time, "monotonic", lambda: uhr[0])

    async def lauf():
        folge = []
        for _ in range(450):
            await s.schritt()
            f = s._folie()["typ"]
            if not folge or folge[-1][0] != f:
                folge.append([f, uhr[0]])
            uhr[0] += 1
        return folge
    f = asyncio.run(lauf())
    assert s.verbunden, s.fehler
    assert [x[0] for x in f[:4]] == ["wetter", "kalender", "uhr", "wetter"]
    assert f[1][1] - f[0][1] == 10
    assert len(p.bilder) > 40 and not any(b["Command"] == "Draw/SendHttpGif" and b["PicID"] > 32 for b in p.befehle)
    s.d["pause"] = True
    n = len(p.bilder)
    asyncio.run(asyncio.wait_for(_neu(s), 5))
    assert p.befehle[-1] == {"Command": "Channel/SetIndex", "SelectIndex": 0} and len(p.bilder) == n


async def _neu(s):
    s.pixoo = sm.Pixoo(); s.pixoo.ip = "127.0.0.1"   # neue Ereignisschleife braucht neuen HTTP-Client
    await s.schritt()


def _gif(n, dauer, groesse=(64, 64)):
    import io
    from PIL import Image
    b = [Image.new("RGB", groesse, (i * 3 % 256, 90, 255 - i)) for i in range(n)]
    p = io.BytesIO(); b[0].save(p, "GIF", save_all=True, append_images=b[1:], duration=dauer, loop=0)
    return p.getvalue()


def test_medien(s, tmp_path):
    from app.medien import MedienFehler
    m = s.medien.neu("lang", _gif(80, 50, (200, 100)), False)
    assert (m["anzahl"], m["tempo"]) == (40, 100) and s.medien.streifen(m["id"]).size == (64, 2560)
    assert s.medien.neu("kurz", _gif(3, 200), True)["tempo"] == 200
    with pytest.raises(MedienFehler):
        s.medien.neu("x", b"<svg>", False)
    s.medien.weg(m["id"])
    assert not (s.medien.ordner / f"{m['id']}.gif").exists()


def test_bilder_in_der_schau(s, monkeypatch):
    p = FalscherPixoo(8099)
    s.pixoo.setze_ip("127.0.0.1:8099"); s.d["pixoo"]["ip"] = "127.0.0.1:8099"
    s.d["medien"] = [s.medien.neu("a", _gif(5, 100), False), s.medien.neu("b", _gif(1, 100), False)]
    def f(i, typ, ansicht): return {"id": i, "typ": typ, "ansicht": ansicht, "aktiv": True, "dauer": 5, "ort": None, "leer_ueberspringen": False, "name": "Katze"}
    s.d["folien"] = [f("1", "bild", "alle"), f("2", "divoom", "favoriten"), f("3", "divoom", "datei:group1/M00/x"), f("4", "uhr", "")]
    uhr = [1000.0]
    monkeypatch.setattr(sm.time, "monotonic", lambda: uhr[0])

    async def lauf():
        for _ in range(45):
            await s.schritt(); assert s.verbunden, s.fehler
            uhr[0] += 1
    asyncio.run(lauf())
    b = [(x["Command"], x.get("PicNum"), x.get("PicOffset"), x.get("FileId"), x.get("Index")) for x in p.befehle]
    g = "Draw/SendHttpGif"
    assert [x[2] for x in b if x[1] == 5][:5] == [0, 1, 2, 3, 4]
    assert ("Channel/CloudIndex", None, None, None, 1) in b and ("Draw/SendRemote", None, None, "group1/M00/x", None) in b
    # Zweite Runde zeigt das zweite eigene Bild
    zweite = b.index(("Draw/SendRemote", None, None, "group1/M00/x", None))
    assert [x for x in b[zweite:] if x[0] == g][1][1] == 1


def _divoom_datei(art, bilder, tempo=80):
    """Gegenstueck zum Entschluesseln, nur fuer Tests."""
    import lzallright
    from struct import pack
    from Crypto.Cipher import AES
    def kacheln(b):
        n = b.width // 16
        return b"".join(b.crop((x * 16, y * 16, x * 16 + 16, y * 16 + 16)).tobytes() for y in range(n) for x in range(n))
    aes = lambda d: AES.new(b"78hrey23y28ogs89", AES.MODE_CBC, b"1234567890123456").encrypt(d + b"\0" * (-len(d) % 16))
    n = bilder[0].width // 16
    if art == 9:
        return bytes([9, 0]) + pack(">H", tempo) + aes(b"".join(map(kacheln, bilder)))
    lzo = lambda b: bytes(lzallright.LZOCompressor().compress(kacheln(b)))
    if art == 17:
        d = lzo(bilder[0]); return pack(">BBBI", 17, n, n, len(d)) + aes(d)
    if art == 18:
        return pack(">BBHBB", 18, len(bilder), tempo, n, n) + aes(b"".join(pack(">I", len(x)) + x for x in map(lzo, bilder)))
    aus = pack(">BBHBB", 26, len(bilder), tempo, n, n)
    for b in bilder:
        roh = kacheln(b); punkte = [roh[i:i + 3] for i in range(0, len(roh), 3)]
        pal = sorted(set(punkte)); bits = (len(pal) - 1).bit_length(); z = 0
        for i, p in enumerate(punkte): z |= pal.index(p) << i * bits
        d = bytes([0] * 5 + [12, len(pal) % 256, 0]) + b"".join(pal) + z.to_bytes((4096 * bits + 7) // 8, "little")
        aus += pack(">I", len(d)) + d
    return aus


@pytest.mark.parametrize("art,groesse,anzahl", [(9, 16, 3), (17, 32, 1), (17, 64, 1), (18, 32, 4), (18, 64, 2), (26, 64, 2)])
@pytest.mark.parametrize("farben", [1, 2, 5, 16, 100, 256])
def test_divoom_format(art, groesse, anzahl, farben):
    import random
    from PIL import Image
    from app import divoom
    r = random.Random(farben); pal = [(i, 255 - i, i * 7 % 256) for i in range(farben)]
    bilder = []
    for _ in range(anzahl):
        b = Image.new("RGB", (groesse, groesse)); b.putdata([r.choice(pal) for _ in range(groesse ** 2)]); bilder.append(b)
    roh = _divoom_datei(art, bilder)
    aus, tempo = divoom.entschluesseln(roh)
    assert [x.tobytes() for x in aus] == [x.resize((64, 64), 0).tobytes() for x in bilder]
    assert tempo == (1000 if art == 17 else 80)
    for kaputt in (roh[:20], b"\x63" + roh[1:], b""):
        with pytest.raises(divoom.DivoomFehler):
            divoom.entschluesseln(kaputt)
    ref = Path("/home/claude/ref/ax")
    if ref.exists() and groesse == 64 and farben > 1:  # Gegenprobe mit apixoo
        import io; sys.path.insert(0, str(ref)); from apixoo.pixel_bean_decoder import PixelBeanDecoder
        p = PixelBeanDecoder.decode_stream(io.BytesIO(roh))
        assert [tuple(p._palettes[i]) for z in p._frames_data[0] for i in z] == list(aus[0].getdata())


def test_divoom_aus_eigenem_speicher(s):
    from PIL import Image
    p = FalscherPixoo(8098)
    s.pixoo.setze_ip("127.0.0.1:8098"); s.d["pixoo"]["ip"] = "127.0.0.1:8098"
    b = [Image.new("RGB", (64, 64), (i // 2 * 5, 0, 99)) for i in range(60)]  # je zwei gleiche Bilder hintereinander
    datei = "group1/M00/a/b"
    s.vorschau._speichern(s.vorschau._pfad(datei), _divoom_datei(26, b, 100))
    streifen, tempo = s.vorschau.fertig(datei)
    assert streifen.height <= 64 * 40 and abs(streifen.height // 64 * tempo - 6000) <= 40
    s.d["pixoo"]["animation"] = "fluessig"
    s.d["folien"] = [{"id": "1", "typ": "divoom", "ansicht": "datei:" + datei, "name": "x", "aktiv": True, "dauer": 5, "ort": None, "leer_ueberspringen": False}]
    asyncio.run(s.schritt())
    assert s.verbunden and s.ladezeit["bilder"] == len(p.bilder) == streifen.height // 64
    assert not any(x["Command"] == "Draw/SendRemote" for x in p.befehle)


def test_live_und_verkleinern(s, monkeypatch):
    import random
    from PIL import Image
    from app.pixoo import verkleinern
    r = random.Random(1)
    def rausch(n): b = Image.new("RGB", (n, n)); b.putdata([(r.randrange(256),) * 3 for _ in range(n * n)]); return b
    for n in (16, 32, 64):
        g = rausch(n).resize((64, 64), 0).tobytes()
        assert verkleinern([g, g])[0] == n
    p = FalscherPixoo(8097)
    s.pixoo.setze_ip("127.0.0.1:8097"); s.d["pixoo"]["ip"] = "127.0.0.1:8097"
    m = {"id": "m", "name": "m", "anzahl": 12, "tempo": 100}
    st = Image.new("RGB", (64, 64 * 12))
    for i in range(12): st.paste(rausch(64), (0, 64 * i))
    st.save(s.medien.ordner / "m.png"); s.d["medien"] = [m]
    s.d["folien"] = [{"id": "1", "typ": "bild", "ansicht": "m", "name": "", "aktiv": True, "dauer": 5, "ort": None, "leer_ueberspringen": False},
                     {"id": "2", "typ": "uhr", "ansicht": "", "name": "", "aktiv": True, "dauer": 5, "ort": None, "leer_ueberspringen": False}]
    uhr = [1000.0]
    monkeypatch.setattr(sm.time, "monotonic", lambda: uhr[0])
    async def lauf():
        for _ in range(90):
            await s.schritt(); assert s.verbunden, s.fehler
            uhr[0] += 0.05
    asyncio.run(lauf())
    b = [x for x in p.befehle if x["Command"] == "Draw/SendHttpGif"]
    assert s.live and all(x["PicNum"] == 1 for x in b) and len({x["PicData"] for x in b}) == 12
    async def grob():
        s.pixoo = sm.Pixoo(); s.pixoo.ip = "127.0.0.1:8097"; s.d["pixoo"]["animation"] = "grob"
        await s.schritt()
    asyncio.run(grob())
    assert p.befehle[-1]["PicWidth"] == 32 and s.live["modus"] == "grob"
    async def rest():
        s.pixoo = sm.Pixoo(); s.pixoo.ip = "127.0.0.1:8097"
        uhr[0] += 5; await s.schritt()
    asyncio.run(rest())
    assert s.live is None and s._folie()["typ"] == "uhr"


def test_warnungen(s, monkeypatch):
    zeit = [datetime(2026, 12, 26, 18, 0, tzinfo=Z)]
    monkeypatch.setattr(sm, "jetzt", lambda: zeit[0])
    def a(ereignis, stufe, **k):
        return {"event_de": ereignis, "severity": stufe, "onset": "2026-12-26T23:00:00+00:00", "expires": "2026-12-27T05:00:00+00:00", "status": "actual", **k}
    roh = [a("WINDBÖEN", "minor"), a("SCHWERES GEWITTER mit ORKANBÖEN", "severe")]
    antwort = [roh]
    async def holen(lat, lon, hoehe, zone):
        if antwort[0] is None: raise wetter.WetterFehler("weg")
        return [{"ereignis": wetter._ereignis(x["event_de"]), "stufe": x["severity"], "vorab": False, "von": datetime(2026, 12, 27, 0, tzinfo=Z),
                 "bis": datetime(2026, 12, 27, 6, tzinfo=Z)} for x in sorted(antwort[0], key=lambda x: x["severity"], reverse=True)]
    monkeypatch.setattr(wetter, "warnungen", holen)
    f = {"id": "w", "typ": "warnung", "ansicht": "", "name": "", "aktiv": True, "dauer": 5, "ort": {"name": "Brake", "lat": 1, "lon": 2}, "leer_ueberspringen": True}
    s.d["folien"], s.d["ort"] = [f], f["ort"]
    def runde():
        for e in s.warnungen.values(): e["versuch"] = 0
        asyncio.run(s._warnungen_holen())
    runde()
    assert [w["ereignis"] for w in s._gueltig((1, 2))] == ["Schweres Gewitter mit Orkanböen", "Windböen"]
    seiten, leer = s.bauen(f); assert len(seiten) == 2 and not leer
    antwort[0] = None; runde(); assert len(s.bauen(f)[0]) == 2      # bei einer Stoerung gilt der letzte Stand
    antwort[0] = roh; runde()
    zeit[0] += timedelta(hours=13); assert s.bauen(f)[1]   # abgelaufen
    antwort[0] = []; runde(); assert s.bauen(f)[1]
    s.warnungen[(1, 2)].update(um=0, fehler="weg"); assert not s.bauen(f)[1]  # keine falsche Entwarnung


def test_dwd_direkt(monkeypatch):
    import httpx, time as zeit_
    def ms(h): return int(datetime(2026, 12, 27, h, tzinfo=Z).timestamp() * 1000)
    brake = [53.2, 8.3, 53.4, 8.3, 53.4, 8.6, 53.2, 8.6]
    def w(ereignis, level, von, bis, p=brake, **k):
        return {"event": ereignis, "level": level, "start": ms(von), "end": ms(bis), "isVorabinfo": False, "regions": [{"polygon": p, **k}]}
    liste = [w("WINDBÖEN", 2, 0, 6), w("WINDBÖEN", 2, 5, 9), w("STURMBÖEN", 3, 0, 6, altitudeStart=1000), w("ORKAN", 5, 0, 6, [50, 8, 51, 8, 51, 9, 50, 9])]
    now = [w("starkes Gewitter", 4, 1, 2)]
    e = wetter.dwd_auswerten([{"warnings": liste}, {"warnings": now}], 53.33, 8.48, 2, Z)
    assert [(x["ereignis"], x["stufe"], x["von"].hour, x["bis"].hour) for x in e] == [("starkes Gewitter", "severe", 1, 2), ("Windböen", "minor", 0, 9)]
    assert len(wetter.dwd_auswerten([{"warnings": liste}], 53.33, 8.48, 1200, Z)) == 2
    alt = [False]
    def antwort(r):
        if r.headers.get("if-none-match") == "x":
            return httpx.Response(304)
        return httpx.Response(200, headers={"etag": "x"}, json={"time": (zeit_.time() - (9000 if alt[0] else 60)) * 1000, "warnings": liste if "gemeinde" in str(r.url) else now})
    echt = httpx.AsyncClient
    monkeypatch.setattr(wetter.httpx, "AsyncClient", lambda **k: echt(transport=httpx.MockTransport(antwort)))
    wetter._puffer.clear()
    for _ in range(2):  # zweites Mal kommt aus dem Puffer
        assert len(asyncio.run(wetter.warnungen(53.33, 8.48, 2, Z))) == 2
    wetter._puffer.clear(); alt[0] = True
    with pytest.raises(wetter.WetterFehler):
        asyncio.run(wetter.warnungen(53.33, 8.48, 2, Z))
    wetter._puffer.clear()


def test_tagessymbol():
    def tag(mm, icon="partly-cloudy-day", t=7, chance=66):
        return [{"icon": icon, "precipitation": mm[h % len(mm)], "precipitation_probability": chance, "temperature": t,
                 "_zeit": datetime(2026, 12, 27, h, tzinfo=Z)} for h in range(24)]
    brake = [.3, .4, .4, .4, .4, .2, .1, 0, .2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, .3, .2, .3, .4, .5]  # echter 27.12.: App zeigt Regen
    assert wetter._tag_icon(tag(brake)) == "drizzle"
    assert wetter._tag_icon(tag([.5])) == "rain" and wetter._tag_icon(tag([0, 0, 0, 12])) == "heavy"
    assert [wetter._stunden_icon(61, r, 90, True) for r in (.4, 1, 3, 11)] == ["cloudy", "drizzle", "rain", "heavy"]
    assert wetter._tag_icon(tag(brake, t=-3)) == "snow"
    assert wetter._tag_icon(tag([0, 0, 0, 0, 0, 0, 0, .1])) == "partly-cloudy-day"
    assert wetter._tag_icon(tag([0], "clear-day")) == "clear-day"


KATALOG = """ID    ICAO NAME                 LAT    LON     ELEV
----- ---- -------------------- -----  ------- -----
01001 ENJA JAN MAYEN             70.56   -8.40    10
10129 ---- BREMERHAVEN           53.32    8.35     7
 E235 ---- BRAKE                 53.21    8.30     4
K1481 ---- ELSFLETH              53.14    8.28     2
 X136 ---- SWIS-PUNKT            53.20    8.30     1
"""
TU = """Stations_id von_datum bis_datum Stationshoehe geoBreite geoLaenge Stationsname Bundesland Abgabe
----------- --------- --------- ------------- --------- --------- ----------------------------------------- ---------- ------
00044 20070208 20261225             44     52.9336    8.2370 Gro\xdfenkneten                             Niedersachsen                            Frei
00099 19970101 20100101              4     53.3300    8.4800 Laengst zu                               Niedersachsen                            Frei
00701 19971119 20261226              7     53.5332    8.5761 Bremerhaven                              Bremen                                   Frei
"""
FF = TU + "00642 19951123 20261225              4     53.3518    8.4969 Brake                                    Niedersachsen                            Frei\n"


def test_stationen():
    k = wetter.katalog_lesen(KATALOG)
    assert [x["id"] for x in k] == ["10129", "E235", "K1481"] and k[1]["lat"] == 53.35 and k[1]["lon"] == 8.5
    assert wetter.naechste(k, 53.33, 8.48)[0]["name"] == "Brake"
    m = wetter.messstationen_lesen(TU, date(2026, 12, 26))
    assert [x["id"] for x in wetter.naechste(m, 53.33, 8.48, 9)] == ["00701", "00044"]


def test_mosmix_und_alles_zusammen(monkeypatch):
    import httpx, io, zipfile
    kmz = (Path(__file__).parent / "mosmix_beispiel.kmz").read_bytes()
    st = wetter.mosmix_lesen(kmz, 51.97, 7.63)
    assert st[0]["zeit"].isoformat() == "2023-04-12T10:00:00+00:00" and -20 < st[0]["temperature"] < 40 and len(st) > 200
    assert {x["icon"] for x in st} <= {"clear-day", "clear-night", "partly-cloudy-day", "partly-cloudy-night", "cloudy", "drizzle", "rain", "heavy", "fog", "snow", "sleet", "hail", "thunderstorm"}
    assert wetter._hell(53, 8, datetime(2026, 12, 26, 12, tzinfo=Z)) and not wetter._hell(53, 8, datetime(2026, 12, 26, 17, tzinfo=Z))
    jetzt = datetime(2023, 4, 12, 14, 5, tzinfo=Z)
    class Uhr(datetime):
        @classmethod
        def now(cls, z=None): return jetzt.astimezone(z)
    monkeypatch.setattr(wetter, "datetime", Uhr)
    def zip_(spalte, werte):
        p = io.BytesIO()
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("produkt_x.txt", f"STATIONS_ID;MESS_DATUM;  QN;{spalte};eor\r\n" + "".join(f"  1;{t};    2; {w};eor\r\n" for t, w in werte))
        return p.getvalue()
    tage = {"K1481": {"days": [{"dayDate": "2023-04-12", "temperatureMin": 57, "temperatureMax": 85, "icon": 7}, {"dayDate": "2023-04-13", "temperatureMin": 57, "temperatureMax": 32767, "icon": 7}]}}
    weg, urls = set(), []
    def antwort(r):
        u = str(r.url); urls.append(u)
        if any(w in u for w in weg): return httpx.Response(500)
        if "katalog" in u: return httpx.Response(200, content=KATALOG.encode("latin-1"))
        if "tu_Besch" in u: return httpx.Response(200, content=TU.encode("latin-1"))
        if "ff_Besch" in u: return httpx.Response(200, content=FF.encode("latin-1"))
        if "TU_00701" in u: return httpx.Response(200, content=zip_("TT_10", [("202304121140", "  9.4"), ("202304121150", "  9.5"), ("202304121200", "-999")]))
        if "wind_00642" in u: return httpx.Response(200, content=zip_("FF_10", [("202304121150", "  5.0")]))
        if "MOSMIX_L_LATEST" in u: return httpx.Response(200, content=kmz)
        if "warnwetter" in u: return httpx.Response(200, json=tage if "K1481" in u else {})
        return httpx.Response(404)
    echt = httpx.AsyncClient
    monkeypatch.setattr(wetter.httpx, "AsyncClient", lambda **k: echt(transport=httpx.MockTransport(antwort)))
    wetter._listen.clear(); wetter._frueher.clear()
    b = asyncio.run(wetter.laden(53.33, 8.48, Z))
    assert (b["temperatur"], round(b["wind"])) == (9.5, 18)
    assert b["messung"] == "Temperatur gemessen in Bremerhaven (23 km), Wind in Brake (3 km). " and b["quelle"] == "Vorhersage vom DWD für Elsfleth (11 km), wie in der WarnWetter-App." and b["tage"][0]["max"] == 8.5
    e = asyncio.run(wetter.laden(53.23748, 8.45664, Z))
    assert (e["tage"][0]["min"], e["tage"][0]["max"], e["tage"][0]["icon"]) == (5.7, 8.5, "drizzle") and "WarnWetter" in e["quelle"]
    assert not any("brightsky" in u or "open-meteo" in u for u in urls)
    weg.add("warnwetter")     # ohne App-Werte zaehlt die naechste Station
    assert asyncio.run(wetter.laden(53.33, 8.48, Z))["quelle"] == "Vorhersage vom DWD für Brake (3 km)."
    weg.add("10_minutes"); wetter._listen.clear()     # ohne Messwerte hilft die Vorhersage
    assert asyncio.run(wetter.laden(53.33, 8.48, Z))["messung"].startswith("Temperatur aus der Vorhersage")
    weg.add("MOSMIX")
    with pytest.raises(wetter.WetterFehler): asyncio.run(wetter.laden(53.33, 8.48, Z))
    assert [o["name"] for o in asyncio.run(wetter.orte("br"))] == ["Brake", "Bremerhaven"]
    wetter._listen.clear()


def test_runden():
    assert [bild._grad(x) for x in (8.5, 6.5, 5.7, 9.2, -0.4, -2.5, -2.6)] == ["9°", "7°", "6°", "9°", "0°", "-2°", "-3°"]


def test_server_startet(tmp_path, monkeypatch):
    """Laedt die echte App und fragt die wichtigsten Adressen ab."""
    import importlib, sys
    from fastapi.testclient import TestClient
    monkeypatch.setenv("DATEN", str(tmp_path))
    sys.modules.pop("app.main", None)
    m = importlib.import_module("app.main")
    async def kein_netz(*a, **k):
        raise wetter.WetterFehler("kein Netz")
    monkeypatch.setattr(wetter, "laden", kein_netz)
    monkeypatch.setattr(wetter, "warnungen", kein_netz)
    ort = {"name": "Brake", "lat": 53.33, "lon": 8.48}
    with TestClient(m.app) as c:
        m.sp.daten["folien"] = [{**f, "ort": ort} if f["typ"] in ("wetter", "warnung") else f for f in m.sp.daten["folien"]]
        m.schau.wetter[(53.33, 8.48)] = {"daten": {"messung": "M. ", "quelle": "Q"}, "um": 9e12, "fehler": "", "versuch": 9e12}
        assert c.get("/").status_code == 200 and c.get("/api/zustand").status_code == 200
        for symbol in ("symbol-180.png", "symbol-192.png"):
            assert symbol in c.get("/").text and c.get("/" + symbol).headers["content-type"] == "image/png"
        s = c.get("/api/status").json()
        m.schau.termine["k"] = {"liste": [{"titel": "Training", "start": m.jetzt(), "ende": m.jetzt() + timedelta(hours=1), "ganztag": False, "farbe": "#ff0000"}], "um": 1, "fehler": "", "versuch": 9e12}
        t = c.get("/api/termine").json()
        assert len(t) == 7 and [e["titel"] for e in t[0]["liste"]] == ["Training"] and t[0]["liste"][0]["farbe"].startswith("#")
        z = c.put("/api/ort", json={"name": "Jever", "lat": 53.5, "lon": 7.9}).json()
        assert {f["ort"]["name"] for f in z["folien"] if f["typ"] == "wetter"} == {"Jever"} and z["ort"]["name"] == "Jever"
        assert c.put("/api/folien", json=[{"typ": "wetter"}]).json()["folien"][0]["ort"]["name"] == "Jever"
    assert {"wetterquelle", "wetter", "kalender", "stand", "folie", "zeit"} <= s.keys()
    assert s["wetterquelle"] and all(q.endswith("Q") for q in s["wetterquelle"].values())


def test_wetter_uebersteht_neustart(tmp_path, monkeypatch):
    s = schau_neu(tmp_path) if "schau_neu" in globals() else sm.Schau(Speicher(str(tmp_path)))
    ort = {"name": "Brake", "lat": 53.33, "lon": 8.48}
    s.d["folien"] = [{"id": "w", "typ": "wetter", "aktiv": True, "dauer": 10, "ansicht": "jetzt", "ort": ort, "leer_ueberspringen": False},
                     {"id": "v", "typ": "warnung", "aktiv": True, "dauer": 10, "ansicht": "", "ort": ort, "leer_ueberspringen": True},
                     {"id": "u", "typ": "uhr", "aktiv": True, "dauer": 10, "ansicht": "", "ort": None, "leer_ueberspringen": False}]
    s.sp.sichern()
    assert s._aktive() == [2]                       # noch nichts geladen: Wetter wartet
    heute = sm.jetzt()
    async def laden(*a): return {"temperatur": 8.5, "wind": 20.0, "icon": "cloudy", "quelle": "Q", "messung": "M",
                                 "tage": [{"datum": heute.date().isoformat(), "min": 1.0, "max": 9.0, "regen": 10, "icon": "rain"}]}
    async def warn(*a): return [{"ereignis": "Windböen", "stufe": "minor", "vorab": False, "von": heute, "bis": heute + timedelta(hours=5)}]
    monkeypatch.setattr(wetter, "laden", laden); monkeypatch.setattr(wetter, "warnungen", warn)
    asyncio.run(s._wetter_holen()); asyncio.run(s._warnungen_holen())
    assert s._aktive() == [0, 1, 2]
    neu = sm.Schau(Speicher(str(tmp_path)))         # Neustart
    assert neu._aktive() == [0, 1, 2]
    assert neu.wetter[(53.33, 8.48)]["versuch"] == 0 and neu._gueltig((53.33, 8.48))[0]["bis"] == heute + timedelta(hours=5)
    async def kaputt(*a): raise wetter.WetterFehler("weg")
    neu.wetter.clear(); monkeypatch.setattr(wetter, "laden", kaputt); asyncio.run(neu._wetter_holen())
    assert 0 in neu._aktive()                       # Fehler werden gezeigt, nicht verschwiegen
    (tmp_path / "wetter.json").write_text("kaputt")
    assert sm.Schau(Speicher(str(tmp_path))).wetter == {}


def _bsh(hw=789, um=None):
    um = um or datetime(2026, 12, 26, 19, 30, tzinfo=Z)
    ev = [(3, "NW", {"forecast_value": 327}), (8, "HW", {"forecast_value": hw, "mos_forecast_r0_value": 1}), (15, "NW", {"mos_forecast_r0_value": 336}), (21, "HW", {"tidal_prediction_value": "721"})]
    kurve = [{"timestamp": str(um + timedelta(minutes=10 * i)), "tidal_prediction": "500", ("measurement" if i < 0 else "automated_curve_forecast"): str(470 - 2 * i)} for i in range(-30, 100)]
    return {"type": "Feature", "properties": {"mean_high_water": 714.0, "mean_low_water": 317.0, "official_warning_level_region": "Wasserstandsvorhersage",
            "forecast_text": {"de": "Hochwasser <b>0 bis 2 dm </b><b>höher</b>."}, "curve": kurve,
            "high_water_low_water": [{"event_timestamp": str(um + timedelta(hours=h)), "event": a, "tidal_prediction_value": "700", **w} for h, a, w in ev]}}


def test_pegel(monkeypatch):
    import httpx
    from app import pegel
    t = datetime(2026, 12, 26, 19, 30, tzinfo=Z).timestamp()
    d = pegel.bsh_auswerten(_bsh())
    assert [(e["art"], e["hoehe"]) for e in d["ereignisse"]] == [("NW", 327), ("HW", 789), ("NW", 336), ("HW", 721)]
    assert d["text"] == "Hochwasser 0 bis 2 dm höher." and d["lage"] == "" and not pegel.flut(d, t)
    assert [pegel.einstufen(x) for x in (75, 76, 151, 251, 351)] == ["", "Erhöhter Wasserstand", "Sturmflut", "Schwere Sturmflut", "Sehr schwere Sturmflut"]
    assert pegel.flut(pegel.bsh_auswerten(_bsh(980)), t)["stufe"] == "Schwere Sturmflut"
    werte = [{"timestamp": datetime.fromtimestamp(t - 60 * i, Z).isoformat(), "value": 470.0 + i} for i in range(60)]
    assert pegel.wsv_auswerten(werte, t) == {"stand": 470.0, "gemessen": t, "trend": -1}
    with pytest.raises(ValueError):
        pegel.wsv_auswerten(werte, t + 3600)
    monkeypatch.setattr(pegel.time, "time", lambda: t)
    weg, n = set(), []
    def antwort(r):
        n.append(r.url.host)
        if r.url.host in weg: return httpx.Response(503)
        return httpx.Response(200, json=_bsh() if "bsh" in r.url.host else werte)
    echt = httpx.AsyncClient
    monkeypatch.setattr(pegel.httpx, "AsyncClient", lambda **k: echt(transport=httpx.MockTransport(antwort)))
    a = asyncio.run(pegel.laden("brake", None))
    assert (a["stand"], a["trend"], len(n)) == (470.0, -1, 2)
    asyncio.run(pegel.laden("brake", a)); assert len(n) == 3          # Vorhersage nur alle 15 Minuten
    weg.add("www.pegelonline.wsv.de")
    b = asyncio.run(pegel.laden("brake", a)); assert b["stand"] is None
    weg.add("gdi.bsh.de")
    with pytest.raises(pegel.PegelFehler): asyncio.run(pegel.laden("brake", None))
    j = datetime.fromtimestamp(t, Z)
    for x in (a, b, {**a, "stand": 1012.0}, {**a, **pegel.bsh_auswerten(_bsh(1100))}):
        assert bild.pegel(x, "Brake", j)[0].size == (64, 64)


def test_wetter_bewegt(tmp_path, request):
    from app import symbole
    from PIL import Image, ImageChops
    arten = ("clear-day", "clear-night", "partly-cloudy-day", "partly-cloudy-night", "cloudy", "fog", "wind", "drizzle", "rain", "heavy", "sleet", "snow", "hail", "thunderstorm")
    assert set(wetter.DWD_SYMBOL.values()) | set(wetter.NASS) <= set(arten)
    for a in arten:
        ph = []
        for p in range(symbole.PHASEN):
            im = Image.new("RGB", (40, 40)); symbole.zeichne(im, 10, 10, a, p); ph.append(im)
            x, y, x2, y2 = im.getbbox()
            assert x >= 9 and y >= 9 and x2 <= 30 and y2 <= 30, (a, p, im.getbbox())
        assert any(ImageChops.difference(ph[0], x).getbbox() for x in ph[1:]), a
    p = FalscherPixoo()
    request.addfinalizer(lambda: (p.s.shutdown(), p.s.server_close()))
    s = sm.Schau(Speicher(str(tmp_path)))
    s.d["pixoo"] |= {"ip": "127.0.0.1", "animation": "fluessig"}
    s.d["folien"] = s.d["folien"][:1]
    o, tag = s.d["folien"][0]["ort"], sm.jetzt().date().isoformat()
    s.wetter[(o["lat"], o["lon"])] = {"daten": {"temperatur": 5, "wind": 10, "icon": "rain", "tage": [{"datum": tag, "min": 1, "max": 2, "regen": 3, "icon": "snow"}]}, "um": sm.time.time(), "fehler": "", "versuch": 0}
    async def lauf(n):
        for _ in range(n):
            await s.schritt(); await asyncio.sleep(.1)
    asyncio.run(lauf(12))
    assert s.bild.height == 576 and s.tempo == 330 and s.live and s.verbunden
    g = [b for b in p.befehle if b["Command"] == "Draw/SendHttpGif"]
    assert len(g) >= 3 and all(b["PicNum"] == 1 for b in g)       # Einzelbilder, kein Ladebildschirm
    s.d["pixoo"]["wetter_bewegt"] = False
    n = len(p.bilder); asyncio.run(lauf(6))
    assert s.bild.height == 64 and not s.live and len(p.bilder) == n + 1


def test_symbole_ueberall(tmp_path):
    from app import pegel, symbole, zeichen
    j = datetime(2026, 12, 26, 20, 10, tzinfo=Z)
    w = lambda n, von=-1, bis=6: {"ereignis": n, "stufe": "minor", "vorab": False, "von": j + timedelta(hours=von), "bis": bis and j + timedelta(hours=bis)}
    paare = {"Windböen": "wind", "Schweres Gewitter mit Orkanböen": "thunderstorm", "Starkes Tauwetter": "tauwetter", "Schneeverwehung": "snow", "Glätte": "glaette",
             "Strenger Frost": "frost", "Starke Hitze": "hitze", "Ergiebiger Dauerregen": "heavy", "Nebel": "fog", "Etwas Neues": None}
    assert {k: zeichen.warnart(k) for k in paare} == paare
    for n in paare:
        for von, bis in ((-1, 6), (2, 3), (2, 20), (2, None), (-1, None)):
            seiten = bild.bewegt(lambda p: bild.warnungen([w(n, von, bis)], "Brake", j, p))
            assert len(seiten) == 1 and seiten[0].size == (64, 576)
    tag = date(2026, 12, 26)
    a, b = bild.bewegt(lambda p: bild.liste([(tag, []), (tag + timedelta(days=1), [{"zeit": "8:00", "titel": "Zahnarzt", "farbe": bild.BLAU}])], tag, bild.BLAU, "Keine Termine", "kalender", p))
    assert a.height == 576 and b.height == 64        # nur wo sich etwas bewegt
    s = sm.Schau(Speicher(str(tmp_path)))
    s.d["folien"] = [{"id": "e", "typ": "warnung", "aktiv": True, "dauer": 10, "ansicht": "", "ort": {"name": "B", "lat": 1, "lon": 2}, "leer_ueberspringen": False}]
    s.warnungen[(1, 2)] = {"liste": [], "um": sm.time.time(), "fehler": "", "versuch": 0}
    asyncio.run(s.schritt())
    assert s.bild.height == 576 and s.art == ("medium", "symbol")
    s.d["pixoo"]["wetter_bewegt"] = False
    assert s.bauen(s.d["folien"][0])[0][0].height == 64


def test_bestellung_aufraeumen(tmp_path):
    import json
    a = Speicher(str(tmp_path))
    vorher = list(a.daten["folien"])
    a.daten["bestellung"] = "https://geheim"
    a.daten["folien"].insert(1, {"id": "b", "typ": "bestellung", "aktiv": True, "dauer": 10, "ansicht": "", "ort": None, "leer_ueberspringen": True})
    a.sichern()
    b = Speicher(str(tmp_path))
    assert "bestellung" not in b.daten and b.daten["folien"] == vorher
    assert "geheim" not in (tmp_path / "einstellungen.json").read_text("utf-8")


def test_nachtmodus(tmp_path, monkeypatch, request):
    p = FalscherPixoo()
    request.addfinalizer(lambda: (p.s.shutdown(), p.s.server_close()))
    s = sm.Schau(Speicher(str(tmp_path)))
    s.d["folien"] = [f for f in s.d["folien"] if f["typ"] == "uhr"]
    s.d["pixoo"] |= {"ip": "127.0.0.1", "helligkeit": 80, "nacht": {"aktiv": True, "von": "22:00", "bis": "06:00"}}
    uhr = [datetime(2026, 12, 26, 21, 0, tzinfo=Z)]
    monkeypatch.setattr(sm, "jetzt", lambda: uhr[0])
    def schritt():
        n = len(p.befehle); asyncio.run(s.schritt()); assert s.verbunden, s.fehler
        return {b["Command"]: b for b in p.befehle[n:]}
    assert schritt()["Channel/SetBrightness"]["Brightness"] == 80
    uhr[0] = datetime(2026, 12, 26, 23, 0, tzinfo=Z)
    assert schritt()["Channel/OnOffScreen"]["OnOff"] == 0                     # wie bisher: ganz aus
    s.d["pixoo"]["nacht"] |= {"art": "dunkel", "helligkeit": 1}
    b = schritt()
    assert b["Channel/OnOffScreen"]["OnOff"] == 1 and b["Channel/SetBrightness"]["Brightness"] == 1 and "Draw/SendHttpGif" in b
    s.d["pixoo"]["helligkeit"], s.d["pixoo"]["nacht"]["helligkeit"] = 10, 40  # nachts nie heller als am Tag
    assert schritt()["Channel/SetBrightness"]["Brightness"] == 10
    uhr[0] = datetime(2026, 12, 27, 7, 0, tzinfo=Z); s.d["pixoo"]["helligkeit"] = 80
    assert schritt()["Channel/SetBrightness"]["Brightness"] == 80


def test_windrichtung():
    from PIL import ImageDraw, Image
    assert [bild.himmelsrichtung(g) for g in (0, 22, 23, 90, 180, 225, 315, 338, 360)] == [0, 0, 1, 2, 4, 5, 7, 0, 0]
    # Spitze liegt da, wohin der Wind weht: Nordwind nach unten, Westwind nach rechts ...
    ziel = [(0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0), (1, 1)]
    for r, (zx, zy) in enumerate(ziel):
        im = Image.new("RGB", (7, 7)); bild.windpfeil(ImageDraw.Draw(im), 0, 0, r, (255, 255, 255))
        p = [(x - 3, y - 3) for x in range(7) for y in range(7) if im.getpixel((x, y)) != (0, 0, 0)]
        sx, sy = sum(x for x, _ in p), sum(y for _, y in p)
        assert (sx > 0) - (sx < 0) == zx and (sy > 0) - (sy < 0) == zy, r
    w = {"temperatur": 4, "icon": "rain", "wind": 18, "tage": []}
    ohne = bild.wetter(w, "", "jetzt", date(2026, 12, 26))[0]                  # alter Stand ohne Richtung
    assert bild.wetter(w | {"richtung": 315}, "", "jetzt", date(2026, 12, 26))[0].tobytes() != ohne.tobytes()


def warte_auf(p, sek=15):
    import time
    ende = time.monotonic() + sek
    while time.monotonic() < ende:
        if p():
            return True
        time.sleep(0.05)
    return False


def test_zweiter_bildschirm(tmp_path, monkeypatch):
    """Echter Server, echtes ESP32-Programm, nachgebauter Bluetooth-Bildschirm."""
    import binascii, importlib, io, json, shutil, socket, threading, uvicorn, httpx
    from PIL import Image
    import esp_nachbau as en
    monkeypatch.setenv("DATEN", str(tmp_path / "d"))
    sys.modules.pop("app.main", None)
    m = importlib.import_module("app.main")
    import app.zwei as az; monkeypatch.setattr(az, "WARTEN", 3)
    async def kein_netz(*a, **k):
        raise wetter.WetterFehler("kein Netz")
    monkeypatch.setattr(wetter, "laden", kein_netz)
    monkeypatch.setattr(wetter, "warnungen", kein_netz)
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(m.app, port=port, log_level="warning", timeout_graceful_shutdown=1))
    threading.Thread(target=srv.run, daemon=True).start()
    assert warte_auf(lambda: srv.started)
    c = httpx.Client(base_url=f"http://127.0.0.1:{port}/api/", timeout=30, trust_env=False)
    nr = {"params": {"schirm": 2}}
    uhr = {"typ": "uhr", "dauer": 600}
    try:
        assert c.get("status", **nr).status_code == 404 and c.get("status").json()["schirme"] == 1
        c.put("folien", json=[uhr, {"typ": "divoom", "ansicht": "empfohlen", "dauer": 600}])
        esp = tmp_path / "esp"; esp.mkdir()
        for n in ("board.py", "idm.py"):
            shutil.copy(m.ESP / n, esp)
        (esp / "config.json").write_text(json.dumps({"ssid": "x", "passwort": "y", "board": f"http://127.0.0.1:{port}"}))
        monkeypatch.chdir(esp)
        schirm = en.Schirm()
        board, idm = en.lade(esp, schirm)
        b = board.Bruecke(); halt = []
        def lauf():
            while not halt:
                try:
                    b.runde()
                except (idm.Fehler, OSError, ValueError) as e:
                    b.fehler = str(e)
                    b.d.trennen()
                except en.Reset:
                    halt.append("reset")
        t = threading.Thread(target=lauf, daemon=True); t.start()
        zeigt = lambda typ: (s := c.get("status", **nr).json()) and Image.open(io.BytesIO(schirm.bilder[-1])).convert("RGB").tobytes() == Image.open(io.BytesIO(c.get("bild.png", **nr).content)).convert("RGB").crop((0, 0, 64, 64)).tobytes()
        assert warte_auf(lambda: schirm.bilder) and warte_auf(lambda: c.get("status", **nr).json()["verbunden"])
        z = c.get("zustand", **nr).json()
        assert [f["typ"] for f in z["folien"]] == ["uhr"] and len(z["schirme"]) == 2 and z["pixoo"]["ip"] == ""   # Divoom-Zufallsbilder kann er nicht
        assert schirm.befehle[0][2:4] == b"\x01\x80" and warte_auf(lambda: zeigt("uhr"))
        # Folien und Helligkeit sind unabhaengig
        assert "warnung" not in c.get("zustand").json()
        m.schau.warnungen[(53.33, 8.48)] = {"liste": [], "um": 9e12, "fehler": "", "versuch": 9e12}
        c.put("folien", json=[{"typ": "warnung", "dauer": 600}], **nr)
        c.post("weiter", **nr)
        assert [f["typ"] for f in c.get("zustand").json()["folien"]] == ["uhr", "divoom"]
        assert warte_auf(lambda: c.get("status", **nr).json()["bilder"] > 1 and zeigt("er") and Image.open(io.BytesIO(schirm.bilder[-1])).n_frames > 1)
        g = c.get("zustand", **nr).json()["pixoo"]
        c.put("geraet", json={**g, "helligkeit": 1, "name": "Regal"}, **nr)
        assert warte_auf(lambda: bytes((5, 0, 4, 128, 5)) in schirm.befehle) and c.get("zustand").json()["pixoo"]["helligkeit"] == 60
        assert c.get("zustand").json()["schirme"] == ["", "Regal"]
        # Unter 5 % kann das Geraet nicht, dann kommen dunklere Bilder: bei 1 % 60 Prozent der Farbwerte
        hellste = lambda: max(m for _, m in Image.open(io.BytesIO(schirm.bilder[-1])).convert("RGB").getextrema())
        assert warte_auf(lambda: hellste() == 153)
        # Nachts aus, danach wieder an
        nacht = {"aktiv": True, "von": "00:00", "bis": "23:59", "art": "aus", "helligkeit": 1}
        c.put("geraet", json={**g, "nacht": nacht}, **nr); assert warte_auf(lambda: not schirm.an and hellste() == 0)
        n = len(schirm.befehle); assert warte_auf(lambda: len(schirm.befehle) > n) and warte_auf(lambda: not schirm.an, 1)      # bleibt auch bei der Lebensprobe aus
        schirm.befehle.clear(); c.put("geraet", json=g, **nr); assert warte_auf(lambda: schirm.an and bytes((5, 0, 7, 1, 1)) in schirm.befehle and hellste() > 200)
        # Pause zeigt seine eigene Uhr, danach kommt das Bild wieder
        n = len(schirm.bilder); c.put("pause", json={"pause": True}, **nr)
        assert warte_auf(lambda: any(x[2:4] == b"\x06\x01" for x in schirm.befehle)) and not c.get("status").json()["pause"]
        c.put("pause", json={"pause": False}, **nr); assert warte_auf(lambda: len(schirm.bilder) > n)
        # Verbindung reisst ab: Bild wird danach neu geschickt
        n = len(schirm.bilder); schirm.da = False; schirm.trenne()
        assert warte_auf(lambda: "findet den Bildschirm nicht" in c.get("status", **nr).json()["fehler"])
        schirm.da = True
        assert warte_auf(lambda: len(schirm.bilder) > n and c.get("status", **nr).json()["verbunden"])
        # Grosses GIF kommt in Teilen heil an
        im = [Image.effect_noise((64, 64), 90 + i).convert("RGB") for i in range(12)]; r = io.BytesIO(); im[0].save(r, "GIF", save_all=True, append_images=im[1:], duration=100, loop=0)
        mid = c.post("medien?name=a", content=r.getvalue(), headers={"content-type": "application/octet-stream"}).json()["medien"][0]["id"]
        fs = c.put("folien", json=[{"typ": "bild", "ansicht": mid, "dauer": 600}], **nr).json()["folien"]; c.post(f"folien/{fs[0]['id']}/zeigen", **nr)
        assert warte_auf(lambda: len(schirm.bilder[-1]) > 20000 and zeigt("bild"))
        assert c.delete(f"medien/{mid}").status_code == 200 and c.get("zustand", **nr).json()["folien"] == []
        # Neue Programmfassung wird vom Board geholt, die alte bleibt liegen
        neu = tmp_path / "neu"; shutil.copytree(m.ESP, neu); (neu / "board.py").write_text((neu / "board.py").read_text() + "\n# neu\n")
        monkeypatch.setattr(m, "ESP", neu); c.put("folien", json=[uhr], **nr)
        assert warte_auf(lambda: halt) and (esp / "board.py").read_text().endswith("# neu\n")
        assert not (esp / "board.py.alt").read_text().endswith("# neu\n") and json.loads((esp / "probe.json").read_text())["starts"] == 0
        t.join(5)
        assert c.delete("zwei").status_code == 409
        m.zwei.kontakt = 0; m.zwei._melden()
        assert c.delete("zwei").status_code == 204 and c.get("status").json()["schirme"] == 1
    finally:
        halt.append("ende") if "halt" in dir() else None
        srv.should_exit = True


def test_esp_nimmt_alte_fassung(tmp_path, monkeypatch):
    """main.py stellt nach mehreren Fehlstarts die alte Fassung wieder her."""
    import json, types
    monkeypatch.chdir(tmp_path)
    for n in ("board.py", "idm.py"):
        Path(n).write_text("kaputt"); Path(n + ".alt").write_text("gut")
    Path("probe.json").write_text(json.dumps({"programm": {"board.py": [1, 2]}, "starts": 0}))
    quelle = (Path(__file__).parent.parent / "esp32" / "main.py").read_text().split("\nzurueck()\n")[0].replace(", machine", "")
    for i in range(5):
        assert Path("board.py").read_text() == "kaputt"
        ns = {}; exec(quelle, ns); ns["zurueck"]()
    assert Path("board.py").read_text() == "gut" and json.loads(Path("schlecht.json").read_text()) == {"board.py": [1, 2]} and not Path("probe.json").exists()


def test_umstellung_auf_neue_website(tmp_path):
    """Einstellungen aus 1.6: Erinnerungsfolien fallen weg, der Ort bleibt wie er war."""
    import json
    ort = {"name": "Elsfleth", "lat": 53.2, "lon": 8.4, "hoehe": 3}
    f = lambda typ, **k: {"id": typ, "typ": typ, "aktiv": True, "dauer": 10, "ansicht": "", "ort": None, "leer_ueberspringen": False, **k}
    alt = {"warnung": {"popup": "schwer"}, "erinnerungen": [{"id": "x", "text": "Müll"}],
           "folien": [f("wetter", ansicht="jetzt", ort=ort), f("erinnerungen"), f("pegel", ansicht="brake")],
           "zwei": {"warnung": {"popup": "alle"}, "folien": [f("warnung", ort=ort), f("erinnerungen")], "pixoo": {"name": ""}, "popup": {}, "pause": False, "warn_gezeigt": []}}
    (tmp_path / "einstellungen.json").write_text(json.dumps(alt))
    sp = Speicher(str(tmp_path)); d = sp.daten
    assert [x["typ"] for x in d["folien"]] == ["wetter", "pegel"] and [x["typ"] for x in d["zwei"]["folien"]] == ["warnung"]
    assert d["ort"] == ort and d["warnung"]["popup"] == "schwer" and d["erinnerungen"]     # 1.6 kaeme damit noch zurecht
    assert "erinnerungen" not in sp.oeffentlich() and "erinnerungen" not in sp.oeffentlich(2)
    stand = (tmp_path / "einstellungen.json").read_text(); Speicher(str(tmp_path)); assert (tmp_path / "einstellungen.json").read_text() == stand


def test_idm_galerie(tmp_path, monkeypatch):
    """Nachgebauter iDotMatrix-Server: Liste, verschleiertes Bild, Anzeige auf beiden Geraeten."""
    import base64, json, urllib.parse, httpx
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad, unpad
    from app import idm_galerie as g, divoom
    monkeypatch.setattr(g, "PAUSE", 0); g._listen.clear()
    aes = lambda: AES.new(g.SCHLUESSEL, AES.MODE_CBC, g.IV)
    roh = _gif(5, 120); text = ("x" * 32 + urllib.parse.quote(base64.b64encode(roh).decode()[::-1]) + "y" * 32).encode()
    gefragt = []
    def server(r):
        gefragt.append(str(r.url))
        if r.url.host == "images.heaton.com.cn":
            return httpx.Response(200, content=text)
        q = dict(x.split("=", 1) for x in unpad(aes().decrypt(base64.b64decode(r.content)), 16).decode().split("&"))
        assert urllib.parse.unquote(q["category_name"]) == "节日_IDM" and q["width"] == "64" and len(r.url.params["sign"]) == 32
        s = [{"file_id": 7, "file_path": g.BILDER + "abc123"}, {"file_id": 8, "file_path": "http://boese.example/x"}, {"file_id": 9}]
        a = {"status": 0, "data": {"totalPage": 1, "records": s}}
        return httpx.Response(200, content=base64.b64encode(aes().encrypt(pad(json.dumps(a).encode(), 16))))
    echt = httpx.AsyncClient
    monkeypatch.setattr(g.httpx, "AsyncClient", lambda **k: echt(transport=httpx.MockTransport(server), **k))
    async def lauf():
        l = await g.galerie("feste", 1)
        assert l == [{"name": "Feste 7", "datei": "idm/abc123", "von": "iDotMatrix"}] and await g.galerie("feste", 2) == []
        n = len(gefragt); await g.galerie("feste", 1); assert len(gefragt) == n        # Liste gemerkt
        s = sm.Schau(Speicher(str(tmp_path)))
        s.d["folien"] = [{"id": "i", "typ": "divoom", "aktiv": True, "dauer": 10, "ansicht": "datei:idm/abc123", "name": "Feste 7", "ort": None, "leer_ueberspringen": False}]
        await s.schritt(); assert s.art == ("bild",)                                   # der Pixoo kann es nicht selbst holen
        await s._vorschau_holen(); await s.vorschau.gif("idm/abc123"); await s.schritt()
        assert s.art == ("medium", "datei:idm/abc123") and s.bild.height == 320 and s.tempo == 120
        assert sum("images" in u for u in gefragt) == 1
    asyncio.run(lauf())
    assert not g.DATEI.match("idm/../x") and not g.DATEI.match("idm/a/b") and g.auspacken(roh) == roh
    with pytest.raises(ValueError):
        g.auspacken(b"<html>" + b"a" * 100 + "ä".encode())


def test_himmel_und_countdown():
    from app import himmel as h
    auf, unter = h.sonne(date(2026, 12, 28), 53.33, 8.48, Z)
    assert (auf.hour, unter.hour) == (8, 16) and 35 <= auf.minute <= 43 and 10 <= unter.minute <= 18
    assert h.sonne(date(2026, 12, 21), 78.2, 15.6, Z) == (None, None)                      # Polarnacht
    assert h.mond(datetime(2026, 12, 24, 2, 28, tzinfo=Z))[0] > .995 and h.vollmond(date(2026, 12, 28), Z) == date(2027, 1, 22)
    assert h.ostern(2026) == date(2026, 4, 5) and h.ostern(2027) == date(2027, 3, 28)
    d = date(2026, 12, 27)
    assert h.ziel("feiertag", d) == (date(2027, 1, 1), "Neujahr") and h.ziel("weihnachten", d)[0] == date(2027, 12, 24)
    assert h.ziel("ostern", d)[0] == date(2027, 3, 28) and h.ziel("wochenende", d)[0] == d and h.ziel("wochenende", date(2026, 12, 28))[0] == date(2027, 1, 2)
    assert h.ziel("eigen", d, "Urlaub", "2027-02-11") == (date(2027, 2, 11), "Urlaub") and h.ziel("eigen", d, "", "2026-12-01") is None and h.ziel("eigen", d) is None
    assert h.ziel("eigen", d, "Oma", "1950-01-09", True)[0] == date(2027, 1, 9) and h.ziel("eigen", d, "x", "2024-02-29", True)[0] == date(2028, 2, 29)


def test_neue_folien(tmp_path, monkeypatch):
    """Jede Ansicht laesst sich mit und ohne Daten zeichnen, eigene Farben kommen an."""
    from app import bild, main as m, tafeln
    t0 = datetime(2026, 12, 28, 16, 42, tzinfo=Z); monkeypatch.setattr(sm, "jetzt", lambda: t0)
    s = sm.Schau(Speicher(str(tmp_path))); ort = s.d["ort"]; k = (ort["lat"], ort["lon"])
    f = lambda typ, a="", **x: {"id": typ + a, "typ": typ, "ansicht": a, "aktiv": True, "dauer": 10, "ort": ort, "leer_ueberspringen": False, "name": "", **x}
    alle = [f(typ, a) for typ, l in m.ANSICHTEN.items() for a in l]
    def pruefe():
        for x in alle:
            for seite in s.bauen(x)[0]:
                assert seite.width == 64 and seite.height in (64, 576), x
    pruefe()
    jetzt = sm.time.time()
    s.wetter[k] = {"daten": {"temperatur": 5.0, "wind": 24, "boeen": 41, "richtung": 315, "icon": "rain", "tage": [], "stunden": [{"um": t0.timestamp() + i * 3600, "t": i - 4.0, "regen": 50} for i in range(14)]}, "um": jetzt, "fehler": "", "versuch": jetzt}
    ts = t0.timestamp()
    s.pegel["brake"] = {"daten": {"ereignisse": [{"art": "HW", "zeit": ts + 9000, "hoehe": 410.0, "ueber": 0, "stufe": ""}, {"art": "NW", "zeit": ts + 30000, "hoehe": 40.0, "ueber": 0, "stufe": ""}],
                                  "kurve": [[ts - 9e4, 50.0], [ts, 300.0], [ts + 9e4, 80.0]], "stand": 300.0, "gemessen": ts, "trend": 1, "text": "", "lage": ""}, "um": jetzt, "fehler": "", "versuch": jetzt}
    s.d["kalender"] = [{"id": "k"}]
    termin = {"start": t0 + timedelta(hours=1, minutes=18), "ende": t0 + timedelta(hours=3), "ganztag": False, "titel": "Training", "farbe": "#00ff00"}
    s.termine["k"] = {"liste": [{**termin, "start": t0 - timedelta(hours=1)}, termin], "um": 1, "fehler": "", "versuch": 0}
    pruefe()
    assert s._naechster(t0) == termin
    farben = lambda x: {c for _, c in s.bauen(x)[0][0].getcolors(5000)}
    assert bild.PALETTE["rosa"] in farben(f("uhr", farbe_zahl="rosa")) and bild.PALETTE["rosa"] not in farben(f("uhr"))
    assert bild.PALETTE["gruen"] in farben(f("uhr", farbe_text="gruen")) and bild.WAHL.get() == (None, None)
    assert farben(f("wetter", "jetzt", farbe_zahl="rosa")) != farben(f("wetter", "jetzt"))     # auch aus dem Zwischenspeicher richtig
    assert s.bauen(f("countdown", "eigen", datum="2020-01-01"))[1] and not s.bauen(f("countdown", "eigen", name="Urlaub", datum="2027-02-11"))[1]
    assert sm.mit_wetter(f("uhr", "wetter")) and not sm.mit_wetter(f("uhr"))
    assert all((Path(m.__file__).parent / "static" / "vorlagen" / (x + ".gif")).exists() for x in ("uhr", "jahr", "warnung", "pegel-latte", "countdown-feiertag"))
    assert [" ".join(tafeln.zahlwort(n)) for n in (0, 1, 16, 20, 21, 42, 57)] == ["null", "eins", "sechzehn", "zwanzig", "einund zwanzig", "zweiund vierzig", "siebenund fünfzig"]
    for n in range(1440):      # jede Minute passt aufs Bild, nichts stoesst am Rand an
        b = tafeln.uhr_worte(t0.replace(hour=n // 60, minute=n % 60)).getbbox()
        assert b[0] >= 0 and b[2] <= 64 and b[3] <= 64


def test_bewegte_vorschau(tmp_path):
    import importlib, io
    from PIL import Image
    from fastapi.testclient import TestClient
    os.environ["DATEN"] = str(tmp_path); sys.modules.pop("app.main", None); m = importlib.import_module("app.main")
    with TestClient(m.app) as c:
        mid = c.post("/api/medien?name=a", content=_gif(5, 100), headers={"content-type": "application/octet-stream"}).json()["medien"][0]["id"]
        l = c.put("/api/folien", json=[{"typ": "uhr", "ansicht": "gross"}, {"typ": "countdown", "ansicht": "silvester"}, {"typ": "bild", "ansicht": mid}, {"typ": "kalender", "ansicht": "zwei"}]).json()["folien"]
        c.post("/api/testeintraege"); time_ = __import__("time"); time_.sleep(1)
        r = [c.get(f"/api/folien/{f['id']}/bild.gif") for f in l]
        n = [getattr(Image.open(io.BytesIO(x.content)), "n_frames", 1) for x in r]
        assert n[0] == 1 and n[1] == 9 and n[2] == 5 and n[3] >= 2, n              # Kalender: alle Seiten nacheinander
        assert Image.open(io.BytesIO(r[2].content)).info["duration"] == 100
        assert c.get(f"/api/folien/{l[1]['id']}/bild.gif", headers={"if-none-match": r[1].headers["etag"]}).status_code == 304
        assert c.get("/api/folien/weg/bild.gif").status_code == 404


def test_beide_zusammen(tmp_path, monkeypatch):
    """Eine Diashow fuer beide: jeder zeigt seine Haelfte, und der Divoom wartet auf den langsameren."""
    import io, json, time
    from PIL import Image
    from fastapi.testclient import TestClient
    import importlib
    monkeypatch.setenv("DATEN", str(tmp_path / "d")); sys.modules.pop("app.main", None)
    m = importlib.import_module("app.main")
    async def kein_netz(*a, **k):
        raise wetter.WetterFehler("kein Netz")
    monkeypatch.setattr(wetter, "laden", kein_netz); monkeypatch.setattr(wetter, "warnungen", kein_netz)
    import app.zwei as az, app.zusammen as zu; monkeypatch.setattr(az, "WARTEN", .2); monkeypatch.setattr(zu, "KLEIN", 0); monkeypatch.setattr(zu, "VORLAUF", -9)
    bunt = Image.new("RGB", (128, 64), (250, 0, 0)); bunt.paste((0, 0, 250), (64, 0, 128, 64))
    def png(b): r = io.BytesIO(); b.save(r, "PNG"); return r.getvalue()
    with TestClient(m.app) as c:
        z = {"modus": "leinwand", "anordnung": "rechts"}
        assert c.put("/api/zusammen", json=z).status_code == 409 and c.get("/api/status?schirm=3").status_code == 404
        mid = c.post("/api/medien?name=a", content=png(bunt), headers={"content-type": "application/octet-stream"}).json()["medien"][0]["id"]
        c.put("/api/folien", json=[{"typ": "bild", "ansicht": mid, "dauer": 600}, {"typ": "uhr", "dauer": 600}, {"typ": "divoom", "ansicht": "empfohlen"}])
        halt = {"stand": -1, "bild": -1}
        def hole(bestaetigen=True):
            kopf, _, daten = c.get("/api/zwei/holen", params=halt).content.partition(b"\n")
            k = json.loads(kopf); halt["stand"] = k["stand"]
            if bestaetigen and daten: halt["bild"] = k["bild"]
            return k
        hole()
        c.put("/api/folien?schirm=2", json=[{"typ": "uhr", "dauer": 600}])
        d = c.put("/api/zusammen", json=z).json()
        assert d["zusammen"] == {**z, "art": "leinwand"} and [f["typ"] for f in c.get("/api/zustand?schirm=3").json()["folien"]] == ["bild", "uhr"]
        assert [f["typ"] for f in c.get("/api/zustand?schirm=2").json()["folien"]] == ["uhr"]     # eigene Folien bleiben erhalten
        farbe = lambda n: Image.open(io.BytesIO(c.get(f"/api/bild.png?schirm={n}").content)).convert("RGB").getpixel((40, 32))
        rot, blau = (250, 0, 0), (0, 0, 250)
        assert warte_auf(lambda: hole() and (farbe(1), farbe(2)) == (rot, blau))
        c.put("/api/zusammen", json={**z, "anordnung": "links"}); assert warte_auf(lambda: hole() and (farbe(1), farbe(2)) == (blau, rot))
        assert Image.open(io.BytesIO(c.get("/api/bild.png?schirm=3").content)).size == (128, 64)
        # Uebereinander: oben und unten beide Farben, aber die Website bekommt ein hohes Bild
        c.put("/api/zusammen", json={**z, "anordnung": "unten"}); assert warte_auf(lambda: hole() and Image.open(io.BytesIO(c.get("/api/bild.png?schirm=3").content)).size == (64, 128))
        c.put("/api/zusammen", json=z); assert warte_auf(lambda: hole() and (farbe(1), farbe(2)) == (rot, blau))
        assert warte_auf(lambda: hole() and not m.beide.wartet)
        # Naechste Folie: Solange der zweite sein Bild nicht bestaetigt hat, bleibt beim ersten das alte stehen
        c.post("/api/weiter?schirm=3")
        assert warte_auf(lambda: hole(False) and farbe(2) != blau)
        time.sleep(1); assert farbe(1) == rot and m.beide.wartet
        halt["stand"] = -1; assert warte_auf(lambda: hole() and farbe(1) != rot)
        # Beide gleich
        c.put("/api/zusammen", json={**z, "modus": "gleich"})
        assert warte_auf(lambda: hole() and m.schau.bild.tobytes() == m.zwei.bild.tobytes())
        assert c.put("/api/folien?schirm=3", json=[{"typ": "divoom", "ansicht": "empfohlen"}]).status_code == 422
        assert c.delete(f"/api/medien/{mid}").status_code == 200 and [f["typ"] for f in c.get("/api/zustand?schirm=3").json()["folien"]] == ["uhr"]
        c.put("/api/zusammen", json={**z, "modus": "getrennt"}); assert c.get("/api/status").json()["schirme"] == 2
        # Ausgeschaltet bleiben Folien und Auswahl, die Vorschau richtet sich nach der Auswahl
        einzeln = c.get("/api/zustand").json()["folien"]; d = c.get("/api/zustand?schirm=3").json(); fid = d["folien"][0]["id"]
        breite = lambda: Image.open(io.BytesIO(c.get(f"/api/folien/{fid}/bild.png?schirm=3").content)).width
        assert d["zusammen"]["art"] == "gleich" and breite() == 64
        c.put("/api/zusammen", json={**z, "modus": "getrennt", "art": "leinwand"}); assert breite() == 128 and not m.beide.da
        assert c.get("/api/zustand").json()["folien"] == einzeln
    # Das Hafenbild kommt beim Neustart genau einmal dazu und bleibt nach dem Loeschen weg
    for n in range(2):
        with TestClient(m.app) as c:
            f = c.get("/api/zustand").json()["medien"]
            assert [x["name"] for x in f] == ["Hafen"] and [x["typ"] for x in m.sp.daten["zusammen"]["folien"]] == ["uhr", "bild"]
    with TestClient(m.app) as c:
        c.delete(f"/api/medien/{f[0]['id']}")
    with TestClient(m.app) as c:
        assert c.get("/api/zustand").json()["medien"] == []


def test_breite_bilder(tmp_path):
    """Alte 64er-Bilder werden fuer die Leinwand gestreckt, neue liegen in voller Breite da."""
    from PIL import Image
    from app import breit
    from app.medien import Medien
    q = Image.new("RGB", (64, 64)); q.paste((255, 0, 0), (0, 16, 32, 48)); q.paste((0, 0, 255), (32, 16, 64, 48))
    for hoch in (False, True):
        assert breit.strecken(q, hoch).size == (128, 64)
    assert [breit.strecken(q, False).getpixel((x, 30)) for x in (5, 120)] == [(255, 0, 0), (0, 0, 255)]
    md = Medien(tmp_path); m = md.neu("a", _gif(5, 100), False)
    assert all(md.streifen(m["id"], f).size == (128, 320) for f in ("breit", "hoch"))
    (md.ordner / f"{m['id']}-breit.png").unlink(); md.puffer.clear()
    assert md.streifen(m["id"], "breit").size == (128, 320)
    md.weg(m["id"]); assert not list(md.ordner.iterdir())


def test_leinwand_folien():
    from datetime import date, datetime, timezone, timedelta
    from app import breit
    t = datetime(2026, 12, 27, 12, tzinfo=timezone.utc); s = t.timestamp()
    tage = [{"datum": (t.date() + timedelta(days=i)).isoformat(), "min": -12, "max": 30, "regen": 100, "icon": "rain"} for i in range(8)]
    w = {"tage": tage, "temperatur": 4.0, "wind": 18, "richtung": 315, "icon": "rain"}
    for n, a in ((8, "jetzt"), (8, "tage"), (3, "tage"), (1, "jetzt")):
        assert breit.wetter({**w, "tage": tage[:n]}, "Brake", a, t.date()).size == (128, 64)
    e = [{"art": "HW", "zeit": s + i * 20000, "hoehe": 410.0, "ueber": 200, "stufe": "Sturmflut"} for i in range(1, 4)]
    p = {"ereignisse": e, "kurve": [[s - 9e4, 50.0], [s, 300.0], [s + 9e4, 80.0]], "stand": 300.0, "gemessen": s, "trend": -1}
    for hoch in (False, True):
        for x in (p, {**p, "stand": None, "trend": None, "gemessen": 0}, {**p, "kurve": [], "stand": None, "trend": None, "ereignisse": []}):
            assert breit.pegel(x, "Brake", t, hoch).size == (128, 64)


def test_divoom_startet_rechtzeitig(s, monkeypatch):
    """Er faengt so an, dass beide gleichzeitig fertig sind. Ohne Erfahrung starten kleine Bilder sofort."""
    from app import zwei as az, zusammen as zu
    uhr = [100.0]; monkeypatch.setattr(az.time, "monotonic", lambda: uhr[0])
    z = az.Zwei(s); z.uebernommen, z.version, z.gebaut = 7, 3, (3, 1)
    z.sendet = (1, 100.0, 5000)
    assert z.gleich_da(7, .4, 6000) and not z.gleich_da(7, .4, 3000)
    z.zeiten.extend([(5100, 2.0), (4900, 2.2), (5000, 9.0), (20000, 8.0)])
    uhr[0] = 101.7; assert not z.gleich_da(7, .4, 6000)
    uhr[0] = 101.9; assert z.gleich_da(7, .4, 6000) and not z.gleich_da(8, .4, 6000)
    b = zu.Zusammen(s, z); assert b.vorlauf() == zu.VORLAUF
    b.geht_los(5000); uhr[0] += 1; b.wartet, b.frei_um = 0.0, uhr[0]; uhr[0] += .3; b.ist_da(s); uhr[0] += .2; b.ist_da(z)
    assert b.gemessen[0] == {"bytes": 5000, "geladen": .3, "divoom": 1.3, "idotmatrix": 1.5} and round(b.vorlauf(), 2) == .3


def test_neue_boards_auf_der_leinwand(tmp_path, monkeypatch):
    """Jede Ansicht passt auch ueber beide Bildschirme, nebeneinander und uebereinander."""
    from app import main as m, zusammen as zu, zwei as zw
    t0 = datetime(2026, 12, 28, 16, 42, tzinfo=Z)
    for x in (sm, zu):
        monkeypatch.setattr(x, "jetzt", lambda: t0)
    sp = Speicher(str(tmp_path)); sp.zwei_anlegen(); s = sm.Schau(sp); b = zu.Zusammen(s, zw.Zwei(s)); ort = sp.daten["ort"]
    alle = [{"id": typ + a, "typ": typ, "ansicht": a, "aktiv": True, "dauer": 10, "ort": ort, "leer_ueberspringen": False, "name": ""} for typ, l in m.ANSICHTEN.items() for a in l]
    def pruefe():
        for modus, wo in (("leinwand", "rechts"), ("leinwand", "oben"), ("gleich", "rechts")):
            sp.daten["zusammen"].update(modus=modus, anordnung=wo)
            for x in alle:
                seiten = b.bauen(x)[0]
                assert seiten and all(p.size[0] == (128 if modus == "leinwand" else 64) and p.height in (64, 576) for p in seiten), (modus, wo, x)
                streifen, dauern = b.ablauf(x)
                assert streifen.size == ((64, 128 * len(dauern)) if modus == "leinwand" and wo == "oben" else (128 if modus == "leinwand" else 64, 64 * len(dauern)))
    pruefe()
    jetzt, ts = sm.time.time(), t0.timestamp()
    tage = [{"datum": (t0.date() + timedelta(days=i)).isoformat(), "min": 1, "max": 5, "regen": 50, "icon": "rain"} for i in range(8)]
    s.wetter[(ort["lat"], ort["lon"])] = {"daten": {"temperatur": 5.0, "wind": 24, "boeen": 41, "richtung": 315, "icon": "rain", "tage": tage, "stunden": [{"um": ts + i * 3600, "t": i - 4.0, "regen": 50} for i in range(14)]}, "um": jetzt, "fehler": "", "versuch": jetzt}
    s.pegel["brake"] = {"daten": {"ereignisse": [{"art": "HW", "zeit": ts + 9000, "hoehe": 410.0, "ueber": 0, "stufe": ""}], "kurve": [[ts - 9e4, 50.0], [ts, 300.0], [ts + 9e4, 80.0]], "stand": 300.0, "gemessen": ts, "trend": 1, "text": "", "lage": ""}, "um": jetzt, "fehler": "", "versuch": jetzt}
    sp.daten["kalender"] = [{"id": "k"}]
    s.termine["k"] = {"liste": [{"start": t0 + timedelta(hours=1), "ende": t0 + timedelta(hours=3), "ganztag": False, "titel": "Training", "farbe": "#00ff00"}], "um": 1, "fehler": "", "versuch": 0}
    pruefe()


def test_warnkarte(tmp_path, monkeypatch):
    import asyncio, io, httpx
    from PIL import Image
    from app import warnkarte as wk, main as m, zusammen as zu, zwei as zw
    farben = {(198, 230, 100): 0, (247, 250, 20): 1, (255, 255, 0): 1, (250, 153, 0): 2, (252, 170, 50): 2, (240, 40, 10): 3, (244, 87, 60): 3, (189, 82, 124): 4, (175, 0, 100): 4,
              (203, 174, 220): 5, (170, 100, 250): 5, (243, 150, 224): 5, (255, 255, 255): -1, (90, 90, 90): -2}
    assert {c: wk._klasse(*c) for c in farben} == farben
    # Umgebung bleibt innerhalb der Deutschlandkarte und enthaelt den Ort
    for lat, lon in ((53.33, 8.48), (47.5, 10.2), (54.9, 8.4), (51.1, 15.0), (50.8, 6.0)):
        w, s, o, n = wk.ausschnitt(lat, lon)
        assert w < lon < o and s < lat < n and w >= 5.5 and o <= 15.5 and s >= 47 and n <= 55.3
    def antwort(r):
        g = (int(r.url.params["width"]), int(r.url.params["height"])); b = Image.new("RGB", g, "white")
        if not leer:
            b.paste((198, 230, 100), (16, 16, g[0] - 16, g[1] - 16)); b.paste((255, 255, 0), (16, 16, g[0] // 2, g[1] - 16)); b.paste((240, 40, 10), (80, 80, 96, 96))
        p = io.BytesIO(); b.save(p, "PNG"); return httpx.Response(200, content=p.getvalue())
    leer, echt = False, httpx.AsyncClient
    monkeypatch.setattr(wk.httpx, "AsyncClient", lambda **k: echt(transport=httpx.MockTransport(antwort)))
    k = asyncio.run(wk.laden(53.33, 8.48))
    assert (len(k["de"][0]), len(k["de"])) == (47, 64) and k["de"][0][0] is None and k["de"][30][5] == 1 and k["de"][30][40] == 0 and k["de"][11][11] == 3
    # Alle Ansichten, auch mit langen Namen, ohne Ende, ohne Karte und ohne Warnung
    t0 = datetime(2026, 12, 27, 17, tzinfo=Z); sp = Speicher(str(tmp_path)); sp.zwei_anlegen(); sp.daten["zusammen"]["modus"] = "leinwand"
    for x in (sm, zu):
        monkeypatch.setattr(x, "jetzt", lambda: t0)
    s = sm.Schau(sp); b = zu.Zusammen(s, zw.Zwei(s)); o = sp.daten["ort"]; ort = (o["lat"], o["lon"]); jetzt = sm.time.time()
    g = lambda **x: {"ereignis": "Windböen", "stufe": "minor", "von": t0 + timedelta(hours=5), "bis": t0 + timedelta(hours=25), "vorab": False, "boe": 75, **x}
    listen = ([], [g()], [g(ereignis="Extrem heftiger Dauerregen mit orkanartigen Böen", stufe="extreme", boe=140, von=None, bis=None, vorab=True), g(ereignis="Frost", boe=0), g(von=t0 + timedelta(hours=130), bis=t0 + timedelta(hours=140))])
    for karte in ({**k, "lat": ort[0], "lon": ort[1]}, None):
        s.karten[ort] = {"daten": karte, "um": jetzt, "fehler": "", "versuch": jetzt}
        for liste in listen:
            s.warnungen[ort] = {"liste": liste, "um": jetzt, "fehler": "", "versuch": jetzt}
            for a in m.ANSICHTEN["warnung"]:
                f = {"id": "w", "typ": "warnung", "ansicht": a, "aktiv": True, "dauer": 10, "ort": o, "leer_ueberspringen": True, "name": ""}
                for wer, breite in ((s, 64), (b, 128)):
                    seiten, ist_leer = wer.bauen(f)
                    assert seiten and ist_leer == (not liste) and all(x.width == breite and x.height in (64, 576) for x in seiten), (a, breite, len(liste))
    # Eine leere Karte gilt nicht als Entwarnung, und bei Fehlern bleibt der letzte Stand
    s.karten.clear(); s.d["folien"][:] = [{"id": "w", "typ": "warnung", "ansicht": "karte", "aktiv": True, "dauer": 10, "ort": o}]
    asyncio.run(s._karten_holen()); assert s.karten[ort]["daten"] and not s.karten[ort]["fehler"]
    leer = True; s.karten[ort]["versuch"] = 0
    asyncio.run(s._karten_holen()); assert s.karten[ort]["daten"] and s.karten[ort]["fehler"]
    assert wetter._boe({"event": "STURMBÖEN", "description": "zwischen 70 km/h (20 m/s, 38 kn, Bft 8) und 85 km/h (24 m/s)"}) == 85 and wetter._boe({"event": "FROST", "description": "99 km/h"}) == 0


def test_website_wird_nach_update_neu_geladen():
    from fastapi.testclient import TestClient
    from app import main as m, update
    c = TestClient(m.app)
    for pfad in ("/", "/index.html"):
        r = c.get(pfad); assert r.status_code == 200 and f'app.js?v={update.VERSION}"' in r.text and f'stil.css?v={update.VERSION}"' in r.text and r.headers["cache-control"] == "no-cache"
    r = c.get("/app.js?v=1"); assert r.headers["cache-control"] == "no-cache"
    assert c.get("/app.js", headers={"if-none-match": r.headers["etag"]}).status_code == 304
