"""Lokale HTTP-Schnittstelle des Pixoo 64."""
import base64
import httpx
from PIL import Image

DIVOOM = "https://app.divoom-gz.com/Device/"
# Nach zu vielen Bildern ohne Zuruecksetzen kann der Pixoo haengen bleiben.
MAX_BILDER = 32
GALERIE = {"empfohlen": 0, "favoriten": 1, "abos": 2, "album": 3}


def verkleinern(bilder: list[bytes]) -> tuple[int, list[bytes]]:
    """Grobe Pixelgrafik verlustfrei mit 16 oder 32 Punkten Breite senden. Der Pixoo
    vergroessert sie selbst, und die Uebertragung geht viel schneller."""
    ganz = [Image.frombytes("RGB", (64, 64), b) for b in bilder]
    for breite in (16, 32):
        klein = [b.resize((breite, breite), Image.Resampling.NEAREST) for b in ganz]
        if all(k.resize((64, 64), Image.Resampling.NEAREST).tobytes() == b for k, b in zip(klein, bilder)):
            return breite, [k.tobytes() for k in klein]
    return 64, bilder


class PixooFehler(Exception):
    pass


class Pixoo:
    def __init__(self):
        self.http = httpx.AsyncClient(timeout=6, trust_env=False)
        self.zaehler = 0
        self.ip = ""

    def setze_ip(self, ip: str):
        if ip != self.ip:
            self.ip, self.zaehler = ip, 0

    async def befehl(self, name: str, **werte) -> dict:
        if not self.ip:
            raise PixooFehler("Noch keine IP-Adresse eingetragen")
        try:
            r = await self.http.post(f"http://{self.ip}/post", json={"Command": name, **werte})
            r.raise_for_status()
            daten = r.json() if r.content else {}
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            self.zaehler = 0
            raise PixooFehler(f"Pixoo unter {self.ip} antwortet nicht") from e
        except ValueError as e:
            raise PixooFehler(f"Unter {self.ip} antwortet ein Gerät, aber kein Pixoo") from e
        if not isinstance(daten, dict) or daten.get("error_code", 0) != 0:
            raise PixooFehler(f"Pixoo hat den Befehl {name} abgelehnt")
        return daten

    async def bild(self, rgb: bytes):
        await self.animation([rgb], 1000)

    async def animation(self, bilder: list[bytes], tempo: int, grenze: int = MAX_BILDER):
        breite, bilder = verkleinern(bilder)
        if self.zaehler == 0 or self.zaehler >= grenze:
            await self.befehl("Draw/ResetHttpGifId")
            self.zaehler = 0
        self.zaehler += 1
        for i, rgb in enumerate(bilder):
            await self.befehl("Draw/SendHttpGif", PicNum=len(bilder), PicWidth=breite, PicOffset=i,
                              PicID=self.zaehler, PicSpeed=tempo,
                              PicData=base64.b64encode(rgb).decode())

    async def divoom(self, was: str):
        """Bilder direkt von Divoom: ein bestimmtes Bild oder ein Bereich der Galerie."""
        if was.startswith("datei:"):
            await self.befehl("Draw/SendRemote", FileId=was[6:])
        elif was.startswith("uhr:"):
            await self.befehl("Channel/SetIndex", SelectIndex=0)
            await self.befehl("Channel/SetClockSelectId", ClockId=int(was[4:]))
        else:
            await self.befehl("Channel/SetIndex", SelectIndex=1)
            await self.befehl("Channel/CloudIndex", Index=GALERIE[was])
        self.zaehler = 0

    async def helligkeit(self, wert: int):
        await self.befehl("Channel/SetBrightness", Brightness=wert)

    async def anzeige(self, an: bool):
        await self.befehl("Channel/OnOffScreen", OnOff=1 if an else 0)

    async def uhr_kanal(self):
        """Zurueck zum normalen Zifferblatt aus der Divoom-App."""
        await self.befehl("Channel/SetIndex", SelectIndex=0)


async def _frage(name: str, **werte) -> dict:
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.post(DIVOOM + name, json=werte)
            r.raise_for_status()
            d = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise PixooFehler("Der Divoom-Server antwortet nicht") from e
    if not isinstance(d, dict) or d.get("ReturnCode", 0) != 0:
        raise PixooFehler("Der Divoom-Server hat die Anfrage abgelehnt")
    return d


async def suchen() -> list[dict]:
    liste = (await _frage("ReturnSameLANDevice")).get("DeviceList") or []
    return [{"name": g.get("DeviceName", "Divoom"), "ip": g["DevicePrivateIP"],
             "id": g.get("DeviceId"), "mac": g.get("DeviceMac")} for g in liste if g.get("DevicePrivateIP")]
