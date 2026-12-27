"""Online-Galerie der iDotMatrix-App: fuenf Listen mit fertigen 64x64-Animationen.

Keine offizielle Schnittstelle. Ablauf nach markusressel/idotmatrix-api-client (docs/DEVICE-PROTOCOL.md).
Der Server gehoert dem Hersteller, deshalb: Pausen zwischen den Abfragen und jedes Bild nur einmal laden.
Die Bilder haben keine Namen, gesucht werden kann also nur nach Kategorien.
"""
import asyncio, base64, hashlib, json, re, secrets, time
from urllib.parse import quote_plus, unquote
import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from .medien import MedienFehler, lesen

LISTE, BILDER = "https://manage.heaton.com.cn/api/rm/getMaterialUnderCategory", "https://images.heaton.com.cn/download/"
SCHLUESSEL, IV = b"Jy47rzJAgKMfrcc92PamyyukQqB7wmFu", b"0" * 16
KOPF = {"User-Agent": "okhttp/4.12.0"}
DATEI = re.compile(r"^idm/[A-Za-z0-9_\-]+(\.[A-Za-z0-9]+)?$")
KATEGORIEN = {"alltag": ("日常", "Alltag"), "feste": ("节日", "Feste"), "emojis": ("表情", "Emojis"),
              "kreativ": ("创意", "Kreativ"), "geschaeft": ("商业", "Geschäft")}
WORTE = {"feste": "fest feier weihnacht christmas xmas santa nikolaus ostern easter halloween silvester neujahr new year geburtstag birthday valentin party",
         "emojis": "emoji smiley gesicht face smile lachen", "kreativ": "kreativ kunst creative art muster",
         "geschaeft": "geschäft laden shop business open geöffnet sale rabatt", "alltag": "alltag daily"}
MENGE, PAUSE, MERKEN, MAX = 12, 0.5, 900, 6 * 1024 * 1024


class IdmFehler(Exception):
    pass


def kategorie_zu(wort: str) -> str | None:
    """Kategorie, die zu einem Suchwort passt"""
    w = wort.lower().strip()
    return next((k for k, l in WORTE.items() if len(w) > 2 and any(x.startswith(w) or len(x) > 3 and w.startswith(x) for x in l.split())), None)


def _kodiert(werte: dict) -> str:
    return quote_plus("&".join(f"{k}={v}" for k, v in sorted(werte.items())), safe="&=?")


def anfrage(werte: dict, zeit: str, zufall: str) -> tuple[dict, bytes]:
    sign = hashlib.md5(_kodiert({**werte, "random": zufall, "timestamp": zeit, "app_key": SCHLUESSEL.decode()}).encode(), usedforsecurity=False).hexdigest()
    return {"sign": sign, "timestamp": zeit, "random": zufall}, base64.b64encode(AES.new(SCHLUESSEL, AES.MODE_CBC, IV).encrypt(pad(_kodiert(werte).encode(), 16)))


def antwort(roh: bytes) -> dict:
    d = json.loads(unpad(AES.new(SCHLUESSEL, AES.MODE_CBC, IV).decrypt(base64.b64decode(roh)), 16))
    if d.get("status") != 0:
        raise ValueError(d.get("msg"))
    return d["data"]


def auspacken(roh: bytes) -> bytes:
    """Das Bild kommt als Base64 rueckwaerts, mit je 32 Fuellzeichen vorn und hinten."""
    if roh.startswith((b"GIF8", b"\x89PNG", b"\xff\xd8\xff")):
        return roh
    return base64.b64decode("".join(unquote(roh.decode("ascii")[32:-32].replace("+", "-"))[::-1].split()), validate=True)


_dran, _zuletzt, _listen = asyncio.Lock(), 0.0, {}


async def _warte():
    """Alle Abfragen nacheinander, mit Abstand"""
    global _zuletzt
    async with _dran:
        if (p := _zuletzt + PAUSE - time.monotonic()) > 0:
            await asyncio.sleep(p)
        _zuletzt = time.monotonic()


async def galerie(kategorie: str, seite: int) -> list[dict]:
    if (e := _listen.get((kategorie, seite))) and time.monotonic() - e[0] < MERKEN:
        return e[1]
    name, titel = KATEGORIEN[kategorie]
    werte = {"appid": "140", "sort": "1", "page": str(seite), "count": str(MENGE), "category_name": name + "_IDM", "type": "动画",
             "label": "ALL,", "width": "64", "height": "64", "filter_tags": "IDM_", "file_lang": "none,en"}
    params, inhalt = anfrage(werte, str(int(time.time())), secrets.token_hex(4))
    await _warte()
    try:
        async with httpx.AsyncClient(timeout=15, headers=KOPF) as c:
            r = await c.post(LISTE, params=params, content=inhalt, headers={"Content-Type": "text/plain; charset=utf-8"})
            r.raise_for_status()
        d = antwort(r.content)
        # Hinter der letzten Seite faengt mancher Server wieder von vorn an
        eintraege = d.get("records") or [] if seite <= int(d.get("totalPage") or 1) else []
        erg = [{"name": f"{titel} {b['file_id']}", "datei": k, "von": "iDotMatrix"} for b in eintraege
               if str(b.get("file_path", "")).startswith(BILDER) and DATEI.match(k := "idm/" + b["file_path"][len(BILDER):])]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise IdmFehler("Die iDotMatrix-Galerie antwortet gerade nicht") from e
    if len(_listen) > 100:
        _listen.clear()
    _listen[kategorie, seite] = (time.monotonic(), erg)
    return erg


async def laden(datei: str) -> tuple[list, int]:
    """Bild holen: Einzelbilder und Tempo"""
    await _warte()
    try:
        roh = bytearray()
        async with httpx.AsyncClient(timeout=20, headers=KOPF) as c, c.stream("GET", BILDER + datei[4:]) as r:
            r.raise_for_status()
            async for teil in r.aiter_bytes():
                roh += teil
                if len(roh) > MAX:
                    raise ValueError("zu gross")
        return await asyncio.to_thread(lesen, auspacken(bytes(roh)), False)
    except (httpx.HTTPError, ValueError, OSError, MedienFehler) as e:
        raise IdmFehler("Dieses Bild liefert iDotMatrix gerade nicht") from e
