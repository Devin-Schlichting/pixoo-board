"""Divoom-Cloud: Anmeldung, Galerie, Zifferblaetter und Vorschaubilder.

Keine offizielle Schnittstelle. Adressen und Bildformat nach den freien Projekten
redphx/apixoo (MIT, Copyright 2023 redphx), tidyhf/Pixoo64-Advanced-Tools und fabkury/servoom.
"""
import asyncio, hashlib, re
from pathlib import Path
from struct import unpack
import httpx
import lzallright
from Crypto.Cipher import AES
from PIL import Image
from . import idm_galerie
from .medien import lesen

API, DATEIEN = "https://app.divoom-gz.com/", "https://f.divoom-gz.com/"
DATEI = re.compile(r"^group\d+/M\d+(/[A-Za-z0-9_\-]+)+(\.[A-Za-z0-9]+)?$")
MAX_DATEI, MAX_BILDER, MAX_PUFFER = 6 * 1024 * 1024, 200, 600
KATEGORIEN = {18: "Empfohlen", 0: "Neu", 14: "Beliebt", 20: "Von Leuten, denen ich folge", 3: "Figuren", 32: "Tiere",
              33: "Menschen", 5: "Alltag", 6: "Natur", 31: "Pflanzen", 35: "Essen", 34: "Emojis", 7: "Symbole",
              8: "Muster", 9: "Kreativ", 12: "Fotos", 15: "Technik", 17: "Feste und Feiertage"}


ZU_VIEL = "Divoom erlaubt nur etwa 30 Abfragen pro Minute. Warte kurz und versuch es nochmal."


class DivoomFehler(Exception):
    pass


class NichtAngemeldet(DivoomFehler):
    pass


# ---------- Bildformat ----------
def _aes(daten: bytes) -> bytes:
    daten = daten[:len(daten) // 16 * 16]
    return AES.new(b"78hrey23y28ogs89", AES.MODE_CBC, b"1234567890123456").decrypt(daten)


def _kacheln(roh: bytes, reihen: int, spalten: int) -> Image.Image:
    """Das Bild liegt in Kacheln zu 16x16 Pixeln vor."""
    b = Image.new("RGB", (spalten * 16, reihen * 16))
    for i in range(reihen * spalten):
        b.paste(Image.frombytes("RGB", (16, 16), roh[i * 768:(i + 1) * 768]), (i % spalten * 16, i // spalten * 16))
    return b


def _palette64(d: bytes) -> bytes:
    """Ein 64x64-Bild: Farbtabelle, dahinter dicht gepackte Farbnummern."""
    if d[5] != 0x0C:
        raise DivoomFehler("Dieses Bildformat kann das Board noch nicht anzeigen")
    n = d[6] or 256
    bits = (n - 1).bit_length()
    punkte = int.from_bytes(d[8 + n * 3:], "little")
    maske = (1 << bits) - 1
    aus = bytearray()
    gepackt = punkte.to_bytes(max(1, (4096 * bits + 7) // 8 + 2, (punkte.bit_length() + 7) // 8), "little")
    for i in range(4096):
        p = i * bits
        w = int.from_bytes(gepackt[p >> 3:(p >> 3) + 2], "little") >> (p & 7) & maske
        farbe = d[8 + w * 3:11 + w * 3]
        aus += farbe if w < n and len(farbe) == 3 else b"\0\0\0"
    return bytes(aus)


def entschluesseln(roh: bytes) -> tuple[list[Image.Image], int]:
    try:
        art = roh[0]
        if art == 9:
            tempo = unpack(">H", roh[2:4])[0]
            d = _aes(roh[4:])
            bilder = [_kacheln(d[i:i + 768], 1, 1) for i in range(0, len(d) // 768 * 768, 768)]
        elif art == 8:
            bilder, tempo = [_kacheln(_aes(roh[1:])[:768], 1, 1)], 1000
        elif art == 17:
            reihen, spalten, laenge = unpack(">BBI", roh[1:7])
            _pruefen(1, reihen, spalten)
            d = _aes(roh[7:])[:laenge]
            bilder, tempo = [_kacheln(_lzo(d, reihen * spalten * 768), reihen, spalten)], 1000
        elif art in (18, 26):
            anzahl, tempo, reihen, spalten = unpack(">BHBB", roh[1:6])
            _pruefen(anzahl, reihen, spalten)
            if art == 26 and (reihen, spalten) != (4, 4):
                raise DivoomFehler("Dieses Bildformat kann das Board noch nicht anzeigen")
            d, pos, bilder = roh[6:] if art == 26 else _aes(roh[6:]), 0, []
            for _ in range(anzahl):
                n = unpack(">I", d[pos:pos + 4])[0]
                teil = d[pos + 4:pos + 4 + n]
                bilder.append(_kacheln(_palette64(teil) if art == 26 else _lzo(teil, reihen * spalten * 768), reihen, spalten))
                pos += 4 + n
        else:
            raise DivoomFehler("Dieses Bildformat kann das Board noch nicht anzeigen")
    except DivoomFehler:
        raise
    except Exception as e:
        raise DivoomFehler("Das Bild von Divoom ist beschädigt oder hat ein neues Format") from e
    if not bilder:
        raise DivoomFehler("Das Bild von Divoom ist leer")
    return [b if b.size == (64, 64) else b.resize((64, 64), Image.Resampling.NEAREST) for b in bilder[:MAX_BILDER]], max(30, tempo)


def _pruefen(anzahl, reihen, spalten):
    if not anzahl or (reihen, spalten) not in ((1, 1), (2, 2), (4, 4), (8, 8)):
        raise DivoomFehler("Dieses Bildformat kann das Board noch nicht anzeigen")


def _lzo(d: bytes, groesse: int) -> bytes:
    return bytes(lzallright.LZOCompressor.decompress(d, groesse))


# ---------- Vorschaubilder ----------
class Vorschau:
    def __init__(self, ordner):
        self.ordner = Path(ordner) / "divoom"
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.gleichzeitig = asyncio.Semaphore(4)
        self.http = httpx.AsyncClient(timeout=15)
        self.streifen = {}

    def _pfad(self, datei: str) -> Path:
        return self.ordner / (hashlib.sha1(datei.encode()).hexdigest() + ".gif")

    async def gif(self, datei: str) -> Path:
        idm = idm_galerie.DATEI.match(datei)
        if not idm and not DATEI.match(datei):
            raise DivoomFehler("Ungültige Bildnummer")
        p = self._pfad(datei)
        async with self.gleichzeitig:
            if p.exists():
                p.touch()
                return p
            if idm:
                try:
                    bilder, tempo = await idm_galerie.laden(datei)
                except idm_galerie.IdmFehler as e:
                    raise DivoomFehler(str(e)) from e
                await asyncio.to_thread(self._ablegen, p, bilder, tempo)
                return p
            try:
                roh = bytearray()
                async with self.http.stream("GET", DATEIEN + datei) as r:
                    r.raise_for_status()
                    async for teil in r.aiter_bytes():
                        roh += teil
                        if len(roh) > MAX_DATEI:
                            raise DivoomFehler("Das Bild ist zu groß")
            except httpx.HTTPError as e:
                raise DivoomFehler("Divoom liefert dieses Bild gerade nicht") from e
            await asyncio.to_thread(self._speichern, p, bytes(roh))
        return p

    def _speichern(self, p: Path, roh: bytes):
        self._ablegen(p, *entschluesseln(roh))

    def _ablegen(self, p: Path, bilder: list, tempo: int):
        tmp = p.with_suffix(".tmp")
        bilder[0].save(tmp, "GIF", save_all=True, append_images=bilder[1:], duration=tempo, loop=0)
        tmp.replace(p)
        alle = sorted(self.ordner.glob("*.gif"), key=lambda x: x.stat().st_mtime)
        for alt in alle[:-MAX_PUFFER]:
            alt.unlink(missing_ok=True)

    def fertig(self, datei: str) -> tuple[Image.Image, int] | None:
        """Bildstreifen zum Senden (hoechstens 40 Bilder), falls das Bild schon da ist."""
        if datei not in self.streifen:
            p = self._pfad(datei)
            if not p.exists():
                return None
            bilder, tempo = lesen(p.read_bytes(), False)
            s = Image.new("RGB", (64, 64 * len(bilder)))
            for i, b in enumerate(bilder):
                s.paste(b, (0, 64 * i))
            if len(self.streifen) > 20:
                self.streifen.clear()
            self.streifen[datei] = (s, tempo)
        return self.streifen[datei]


# ---------- Cloud ----------
async def _post(pfad: str, daten: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(API + pfad, json=daten)
            if r.status_code == 429:
                raise DivoomFehler(ZU_VIEL)
            r.raise_for_status()
            d = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise DivoomFehler("Der Divoom-Server antwortet nicht") from e
    if not isinstance(d, dict):
        raise DivoomFehler("Der Divoom-Server antwortet unerwartet")
    return d


def fingerabdruck(passwort: str) -> str:
    # Divoom verlangt das Passwort als MD5. Das Klartext-Passwort wird nie gespeichert.
    return hashlib.md5(passwort.encode(), usedforsecurity=False).hexdigest()


async def anmelden(benutzer: str, md5: str) -> dict:
    d = await _post("User/UserLogin", {"Email": benutzer, "Password": md5})
    if d.get("ReturnCode", 0) != 0 or not d.get("Token"):
        raise NichtAngemeldet("Divoom lehnt die Anmeldung ab. Prüfe E-Mail und Passwort.")
    return {"benutzer": benutzer, "md5": md5, "id": d.get("UserId"), "token": d["Token"]}


def _bild(b: dict) -> dict:
    return {"name": str(b.get("FileName") or "Ohne Namen")[:60], "datei": b["FileId"], "likes": b.get("LikeCnt"),
            "von": str(b.get("UserName") or "")[:40]}


async def galerie(konto: dict | None, kategorie: int, neu: bool, seite: int, suche: str = "", menge: int = 24) -> list[dict]:
    """Eine Seite der Galerie. Suche und Kategorien gehen auch ohne Konto."""
    a = (seite - 1) * menge + 1
    # FileSize 7 = 16, 32 und 64 Pixel; Version 19 = auch die neuesten Bilder
    anfrage = {"StartNum": a, "EndNum": a + menge - 1, "Classify": kategorie, "FileSize": 7, "FileType": 5,
               "FileSort": 0 if neu else 1, "Version": 19, "RefreshIndex": 0}
    if konto:
        anfrage |= {"Token": konto["token"], "UserId": konto["id"]}
    if suche:
        anfrage |= {"Keywords": suche, "KeywordsEn": suche}
    d = await _post("SearchGalleryV3" if suche else "GetCategoryFileListV2", anfrage)
    code = d.get("ReturnCode", 0)
    if code == 11:
        raise NichtAngemeldet("Dafür musst du bei Divoom angemeldet sein")
    if code == 12:
        raise DivoomFehler(ZU_VIEL)
    if code not in (0, 1):
        raise DivoomFehler("Divoom hat die Abfrage abgelehnt")
    return [_bild(b) for b in d.get("FileList") or []
            if DATEI.match(str(b.get("FileId", ""))) and not b.get("HideFlag") and not b.get("IsDel")]


async def meine(geraet: dict) -> dict:
    """Bilder, die in der Divoom-App mit Herz markiert oder selbst hochgeladen wurden."""
    erg = {}
    for name, ziel in (("GetImgLikeList", "favoriten"), ("GetImgUploadList", "eigene")):
        d = await _post("Device/" + name, {"DeviceId": geraet["id"], "DeviceMac": geraet["mac"], "Page": 1})
        erg[ziel] = [_bild(b) for b in d.get("ImgList") or [] if b.get("FileId")]
    return erg


async def uhr_arten() -> list[str]:
    return [str(x) for x in (await _post("Channel/GetDialType", {})).get("DialTypeList") or []]


async def uhren(art: str, seite: int) -> dict:
    d = await _post("Channel/GetDialList", {"DialType": art, "Page": seite})
    return {"gesamt": d.get("TotalNum") or 0,
            "liste": [{"id": u["ClockId"], "name": str(u.get("Name") or u["ClockId"])[:60]}
                      for u in d.get("DialList") or [] if isinstance(u.get("ClockId"), int)]}
