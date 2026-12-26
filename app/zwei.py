"""Zweiter Bildschirm (iDotMatrix, 64x64). Er kann nur Bluetooth, deshalb holt ein ESP32 die Bilder hier ab."""
import asyncio, binascii, io, statistics, time
from collections import deque
from PIL import Image
from .schau import Schau, jetzt

WARTEN = 20          # so lange haelt das Board eine Anfrage offen, wenn sich nichts aendert
MIN_HELL = 5         # dunkler geht das Geraet nicht (am echten ausprobiert), darunter werden die Bilder dunkler gerechnet
STILL = WARTEN + 20  # danach gilt der ESP32 als weg


def gif(streifen: Image.Image, tempo: int, anteil: float = 1) -> bytes:
    """Alle Bilder in ein GIF. Eine gemeinsame Farbtafel, damit nichts flackert."""
    if anteil < 1:
        streifen = streifen.point([round(v * anteil) for v in range(256)] * 3)
    if (farben := streifen.getcolors(256)) is not None:   # wenige Farben: jede genau treffen
        nr = {f: i for i, (_, f) in enumerate(farben)}
        p = Image.frombytes("P", streifen.size, bytes(nr[f] for f in streifen.getdata()))
        p.putpalette([c for f in nr for c in f])
    else:
        p = streifen.quantize(256, dither=Image.Dither.NONE)
    bilder = [p.crop((0, y, 64, y + 64)) for y in range(0, p.height, 64)]
    b = io.BytesIO()
    bilder[0].save(b, "GIF", save_all=True, append_images=bilder[1:], duration=max(20, tempo or 1000), loop=0, disposal=1, optimize=False)
    return b.getvalue()


def abdunkeln(hell: int) -> float:
    """Anteil der Farbwerte unter 5 %. Am echten Geraet bleiben die LEDs bei einem Fuenftel ganz aus,
    deshalb sanft: 1 % = 0,6 bis 4 % = 0,9."""
    return 1 if hell >= MIN_HELL else 0.5 + hell / 10


SCHWARZ = gif(Image.new("RGB", (64, 64)), 1000)


class Zwei(Schau):
    def __init__(self, haupt: Schau):
        super().__init__(haupt.sp, haupt)
        self.stand = int(time.time()) % 1_000_000_000   # nach einem Neustart garantiert ein anderer
        self.zustand, self.daten, self.crc, self.gebaut = None, b"", 0, None
        self.neues = asyncio.Event()
        self.kontakt, self.ble, self.esp_fehler = 0.0, False, ""
        self.uebernommen = -1 # Fassung der gemeinsamen Diashow, die gerade dran ist
        self.sendet = None    # (Pruefsumme, seit wann, Groesse) der laufenden Uebertragung
        self.zeiten = deque(maxlen=60)   # (Groesse, Sekunden) der letzten Uebertragungen
        self.gezeigt = None   # Pruefsumme des Bildes, das der ESP32 zuletzt bestaetigt hat
        self.wartet = None    # Bild, dessen Uebertragung noch laeuft: (Pruefsumme, seit wann)

    @property
    def d(self):
        return self.sp.sicht(2)

    @property
    def da(self) -> bool:
        return bool(self.sp.daten["zwei"])

    async def _ausgeben(self, t, uhr, im_popup):
        an, hell = self._licht(t, im_popup)
        pause = self.d["pause"]
        aus = not an and not pause
        ziel = "aus" if aus else (self.version, abdunkeln(hell))
        if self.gebaut != ziel:
            wechsel = not aus and (not self.gebaut or self.gebaut[0] != ziel[0])
            # Zum Ausschalten erst ein schwarzes Bild: Selbst wenn ihn etwas weckt, bleibt er dunkel
            self.daten = SCHWARZ if aus else await asyncio.to_thread(gif, self.bild, self.tempo, ziel[1])
            self.gebaut, self.crc = ziel, binascii.crc32(self.daten)
            self.sendet = None if aus else (self.crc, time.monotonic(), len(self.daten))
            if wechsel and self.beide and self.beide.da and not im_popup:
                self.beide.geht_los(len(self.daten))
            self.wartet = (self.crc, uhr) if wechsel and not im_popup else None
        neu = {"an": pause or an, "hell": MIN_HELL if aus else max(MIN_HELL, hell), "art": "uhr" if pause else "bild", "bild": self.crc}
        if neu != self.zustand:
            self.zustand = neu
            self.stand += 1
            self.neues.set()
            self.neues = asyncio.Event()
        self._melden()

    def angekommen(self, fassung: int) -> bool:
        """Ist das aktuelle Bild auf dem Bildschirm? Auch wahr, wenn sich das Warten nicht lohnt."""
        if not self.verbunden or self.d["pause"] or self.popup_bild is not None or self.gebaut == "aus":
            return True
        return self.uebernommen == fassung and bool(self.gebaut) and self.gebaut[0] == self.version and self.gezeigt == self.crc

    def gleich_da(self, fassung: int, vorlauf: float, klein: int) -> bool:
        """Ist das Bild voraussichtlich in hoechstens vorlauf Sekunden da? Richtet sich danach,
        wie lange aehnlich grosse Bilder zuletzt gebraucht haben. Ohne Erfahrung starten kleine sofort."""
        if not self.sendet or self.uebernommen != fassung or not self.gebaut or self.gebaut[0] != self.version:
            return False
        _, seit, n = self.sendet
        frueher = [s for g, s in self.zeiten if abs(g - n) <= max(400, n * 0.2)][-5:]
        if not frueher:
            return n <= klein
        return time.monotonic() - seit >= statistics.median(frueher) - vorlauf

    def _melden(self):
        if time.time() - self.kontakt > STILL:
            self.verbunden, self.fehler = False, "Der ESP32 meldet sich nicht. Hat er Strom und WLAN?"
        elif not self.ble:
            self.verbunden, self.fehler = False, self.esp_fehler or "Der ESP32 sucht den Bildschirm per Bluetooth."
        else:
            self.verbunden, self.fehler = True, ""

    async def holen(self, stand: int, bild: int, ble: bool, fehler: str) -> tuple[dict, bytes]:
        self.kontakt, self.ble, self.esp_fehler = time.time(), ble, fehler
        self.gezeigt = bild
        if self.sendet and self.sendet[0] == bild:
            if self.ble:
                self.zeiten.append((self.sendet[2], time.monotonic() - self.sendet[1]))
            self.sendet = None
            self._neu_da()
        if self.wartet and self.wartet[0] == bild:
            self.bis += min(15, time.monotonic() - self.wartet[1])  # Uebertragung geht nicht von der Anzeigedauer ab
            self.wartet = None
        self._melden()
        if stand == self.stand or self.zustand is None:
            try:
                await asyncio.wait_for(self.neues.wait(), WARTEN if ble else 5)
            except TimeoutError:
                pass
            self.kontakt = time.time()
        z, daten = self.zustand or {"an": True, "hell": 50, "art": "nichts", "bild": 0}, self.daten
        if z["art"] != "bild" or z["bild"] == bild or binascii.crc32(daten) != z["bild"]:
            daten = b""
        t = jetzt()
        return {**z, "stand": self.stand, "laenge": len(daten),
                "zeit": [t.year % 100, t.month, t.day, t.isoweekday(), t.hour, t.minute, t.second]}, daten

    async def schleife(self):
        while True:
            if self.da:
                await self._runde()
            await asyncio.sleep(0.1 if self.beide.wartet else 0.5)
