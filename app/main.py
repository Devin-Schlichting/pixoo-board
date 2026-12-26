import asyncio, binascii, io, ipaddress, json, logging, os, re
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from . import divoom, kalender, pixoo, symbole, update, wetter
from .medien import MAX_BYTES, MedienFehler
from .pixoo import GALERIE
from .schau import Schau, in_nacht, jetzt, naechste
from .speicher import Speicher, neue_id, nur_pixoo
from .zwei import Zwei

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
sp = Speicher(os.environ.get("DATEN", "/data"))
schau: Schau = None
zwei: Zwei = None
nr = ContextVar("bildschirm", default=1)   # welchen Bildschirm die Anfrage meint


async def _bildschirm(schirm: Annotated[int, Field(ge=1, le=2)] = 1):
    if schirm == 2 and not sp.daten["zwei"]:
        raise HTTPException(404, "Der zweite Bildschirm ist nicht eingerichtet. Lade die Seite neu.")
    nr.set(schirm)


def D():
    """Einstellungen des gewaehlten Bildschirms"""
    return sp.sicht(nr.get())


def S() -> Schau:
    return zwei if nr.get() == 2 else schau


@asynccontextmanager
async def leben(_):
    global schau, zwei
    schau = Schau(sp)
    zwei = Zwei(schau)
    schau.weitere.append(zwei)
    aufgaben = [asyncio.create_task(schau.schleife()), asyncio.create_task(zwei.schleife()), asyncio.create_task(schau.daten_schleife())]
    yield
    for a in aufgaben:
        a.cancel()


app = FastAPI(title="LED Control", lifespan=leben, dependencies=[Depends(_bildschirm)])
Uhrzeit = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class Ort(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    hoehe: float = 0


class Folie(BaseModel):
    id: str = ""
    typ: Literal["wetter", "kalender", "erinnerungen", "uhr", "bild", "divoom", "warnung", "pegel"]
    aktiv: bool = True
    dauer: int = Field(10, ge=3, le=3600)
    ansicht: str = Field("", max_length=300)
    name: str = Field("", max_length=60)
    ort: Ort | None = None
    leer_ueberspringen: bool = False
    ort_zeigen: bool = True


ANSICHTEN = {"pegel": ("brake",), "warnung": ("",), "wetter": ("jetzt", "tage"), "uhr": ("",),
             "kalender": ("heute", "morgen", "zwei", "woche"), "erinnerungen": ("heute", "morgen", "zwei", "woche")}


class Nacht(BaseModel):
    aktiv: bool
    von: Uhrzeit
    bis: Uhrzeit
    art: Literal["aus", "dunkel"] = "aus"
    helligkeit: int = Field(1, ge=1, le=100)


class Geraet(BaseModel):
    ip: str = ""
    name: str = Field("", max_length=20)
    helligkeit: int = Field(ge=1, le=100)
    animation: Literal["sofort", "grob", "fluessig"] = "sofort"
    wetter_bewegt: bool = True
    nacht: Nacht

    @field_validator("ip")
    @classmethod
    def _ip(cls, v):
        v = v.strip()
        if v:
            a = ipaddress.ip_address(v)
            if not a.is_private or a.is_loopback and not os.environ.get("TEST"):
                raise ValueError("keine Adresse aus dem Heimnetz")
        return v


class Popup(BaseModel):
    aktiv: bool
    dauer: int = Field(ge=5, le=600)


class Erinnerung(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    zeit: datetime
    wiederholung: Literal["keine", "taeglich", "woechentlich", "monatlich"] = "keine"


class ICloud(BaseModel):
    benutzer: str = Field(min_length=3, max_length=200)
    passwort: str = Field(min_length=1, max_length=200)


class Link(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(pattern=r"(?i)^(https?|webcal)://", max_length=2000)


def _png(b) -> Response:
    p = io.BytesIO()
    b.save(p, "PNG")
    return Response(p.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


def _finde(liste, id_):
    e = next((x for x in liste if x["id"] == id_), None)
    if e is None:
        raise HTTPException(404, "Gibt es nicht mehr. Lade die Seite neu.")
    return e


@app.get("/api/zustand")
def zustand():
    return sp.oeffentlich(nr.get())


def _quellen(folien) -> dict:
    erg = {}
    for f in folien:
        if f["typ"] == "wetter" and f["ort"]:
            w = (schau.wetter.get((f["ort"]["lat"], f["ort"]["lon"])) or {}).get("daten") or {}
            erg[f["id"]] = (w.get("messung", "") if f["ansicht"] == "jetzt" else "") + w.get("quelle", "")
        if f["typ"] == "pegel" and (p := (schau.pegel.get(f["ansicht"]) or {}).get("daten")):
            erg[f["id"]] = (f"Lage an der Nordsee: {p['lage']}. " if p["lage"] else "") + p["text"] + \
                " Höhen über Pegelnull. Messwert: PEGELONLINE (WSV), Vorhersage: BSH."
    return erg


@app.get("/api/status")
def status():
    d, schau = D(), S()
    quellen = {k: {"fehler": e["fehler"], "um": e["um"]} for k, e in schau.termine.items()}
    orte = {f["id"]: (schau.wetter.get((f["ort"]["lat"], f["ort"]["lon"])) or {}).get("fehler", "")
            for f in d["folien"] if f["typ"] == "wetter" and f["ort"]}
    orte |= {f["id"]: (schau.warnungen.get((f["ort"]["lat"], f["ort"]["lon"])) or {}).get("fehler", "")
             for f in d["folien"] if f["typ"] == "warnung" and f["ort"]}
    orte |= {f["id"]: (schau.pegel.get(f["ansicht"]) or {}).get("fehler", "") for f in d["folien"] if f["typ"] == "pegel"}
    return {"stand": sp.stand, "bilder": schau.bild.height // 64, "tempo": schau.tempo, "ladezeit": schau.ladezeit, "version": schau.version, "folie": schau.folie_id, "seite": schau.seite, "seiten": schau.seiten,
            "popup": schau.popup_bild is not None, "pause": d["pause"],
            "nacht": d["pixoo"]["nacht"].get("art", "aus") if in_nacht(d["pixoo"]["nacht"], jetzt()) else "",
            "ip": d["pixoo"]["ip"], "schirm": nr.get(), "schirme": 2 if sp.daten["zwei"] else 1, "verbunden": schau.verbunden, "fehler": schau.fehler,
            "kalender": quellen, "wetter": orte,
            "wetterquelle": _quellen(d["folien"]), "programm": update.VERSION, "zeit": jetzt().strftime("%Y-%m-%dT%H:%M")}


@app.get("/api/bild.png")
def aktuelles_bild():
    return _png(S().bild)


@app.get("/api/folien/{fid}/bild.png")
def folien_bild(fid: str):
    f = _finde(D()["folien"], fid)
    seite = S().bauen(f)[0][0]
    # Bei bewegten Symbolen die Phase nehmen, die als Standbild am besten aussieht
    y = 64 * symbole.STAND if f["typ"] not in ("bild", "divoom") and seite.height > 64 else 0
    return _png(seite.crop((0, y, 64, y + 64)))


@app.put("/api/folien")
def folien_setzen(folien: Annotated[list[Folie], Field(max_length=40)]):
    neu, ids = [], set()
    for f in folien:
        e = f.model_dump()
        if f.typ == "bild":
            if e["ansicht"] != "alle" and not any(m["id"] == e["ansicht"] for m in sp.daten["medien"]):
                continue  # das Bild wurde inzwischen geloescht
        elif f.typ == "divoom":
            a = e["ansicht"]
            if a not in GALERIE and not (a[:6] == "datei:" and divoom.DATEI.match(a[6:])) and not re.match(r"^uhr:\d{1,7}$", a):
                raise HTTPException(422, "Unbekanntes Divoom-Bild")
            if nr.get() == 2 and nur_pixoo(e):
                raise HTTPException(422, "Das kann nur der Pixoo anzeigen")
        elif e["ansicht"] not in ANSICHTEN[f.typ]:
            e["ansicht"] = ANSICHTEN[f.typ][0]
        if not e["id"] or e["id"] in ids:
            e["id"] = neue_id()
        ids.add(e["id"])
        neu.append(e)
    D()["folien"] = neu
    sp.sichern()
    schau.neu_laden()
    return sp.oeffentlich(nr.get())


@app.post("/api/weiter", status_code=204)
def naechstes():
    S().weiter()


@app.post("/api/folien/{fid}/zeigen", status_code=204)
def folie_zeigen(fid: str):
    _finde(D()["folien"], fid)
    S().zeigen(fid)


class Pause(BaseModel):
    pause: bool


@app.put("/api/pause", status_code=204)
def pause(p: Pause):
    D()["pause"] = p.pause
    sp.sichern()


@app.put("/api/geraet")
def geraet(g: Geraet):
    D()["pixoo"] = g.model_dump()
    sp.sichern()
    S().pause_bis = 0
    return sp.oeffentlich(nr.get())


@app.put("/api/popup")
def popup_setzen(p: Popup):
    D()["popup"] = p.model_dump()
    sp.sichern()
    return sp.oeffentlich(nr.get())


class Warnung(BaseModel):
    popup: Literal["aus", "schwer", "alle"]


@app.put("/api/warnung")
def warnung_setzen(w: Warnung):
    D()["warnung"] = w.model_dump()
    sp.sichern()
    schau.neu_laden()
    return sp.oeffentlich(nr.get())


@app.post("/api/pixoo/suchen")
async def pixoo_suchen():
    try:
        return await pixoo.suchen()
    except pixoo.PixooFehler as e:
        raise HTTPException(502, str(e)) from e


@app.get("/api/orte")
async def orte(q: Annotated[str, Field(min_length=2, max_length=80)]):
    try:
        return await wetter.orte(q)
    except wetter.WetterFehler as e:
        raise HTTPException(502, str(e)) from e


# ---------- Eigene Bilder und Divoom-Galerie ----------
@app.post("/api/medien", status_code=201)
async def medium_neu(r: Request, name: str = "Bild", ganz: bool = False):
    if r.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Falsche Art von Anfrage")
    roh = bytearray()
    async for teil in r.stream():
        roh += teil
        if len(roh) > MAX_BYTES:
            raise HTTPException(413, "Die Datei ist zu groß. Mehr als 20 MB gehen nicht.")
    if len(sp.daten["medien"]) >= 200:
        raise HTTPException(409, "Es sind schon 200 Bilder da. Lösch erst ein paar.")
    try:
        m = await asyncio.to_thread(schau.medien.neu, name, bytes(roh), ganz)
    except MedienFehler as e:
        raise HTTPException(422, str(e)) from e
    sp.daten["medien"].append(m)
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.get("/api/medien/{mid}.gif")
def medium_gif(mid: str):
    _finde(sp.daten["medien"], mid)
    return FileResponse(schau.medien.ordner / f"{mid}.gif", media_type="image/gif",
                        headers={"Cache-Control": "max-age=86400"})


@app.delete("/api/medien/{mid}")
def medium_weg(mid: str):
    sp.daten["medien"].remove(_finde(sp.daten["medien"], mid))
    for wo in (sp.daten, sp.daten["zwei"]):
        if wo:
            wo["folien"] = [f for f in wo["folien"] if not (f["typ"] == "bild" and f["ansicht"] == mid)]
    sp.sichern()
    schau.medien.weg(mid)
    return sp.oeffentlich(nr.get())


class DivoomKonto(BaseModel):
    benutzer: str = Field(min_length=3, max_length=200)
    passwort: str = Field(min_length=1, max_length=200)


async def _divoom(aufruf):
    try:
        return await aufruf
    except divoom.DivoomFehler as e:
        raise HTTPException(502, str(e)) from e


@app.post("/api/divoom/konto", status_code=201)
async def divoom_anmelden(k: DivoomKonto):
    sp.daten["divoom"] = await _divoom(divoom.anmelden(k.benutzer.strip(), divoom.fingerabdruck(k.passwort)))
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.delete("/api/divoom/konto")
def divoom_abmelden():
    sp.daten["divoom"] = None
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.get("/api/divoom/kategorien")
def divoom_kategorien():
    return [{"id": i, "name": n} for i, n in divoom.KATEGORIEN.items()]


@app.get("/api/divoom/galerie")
async def divoom_galerie(kategorie: int = 18, neu: bool = False, seite: Annotated[int, Field(ge=1, le=500)] = 1,
                         suche: Annotated[str, Field(max_length=60)] = ""):
    konto, suche = sp.daten["divoom"], suche.strip()
    if kategorie not in divoom.KATEGORIEN:
        raise HTTPException(422, "Diese Kategorie gibt es nicht")
    if kategorie == 20 and not suche and not konto:
        raise HTTPException(409, "Dafür musst du bei Divoom angemeldet sein")
    try:
        return await divoom.galerie(konto, kategorie, neu, seite, suche)
    except divoom.NichtAngemeldet as e:
        if not konto:
            raise HTTPException(409, str(e)) from e
    except divoom.DivoomFehler as e:
        raise HTTPException(502, str(e)) from e
    # Sitzung abgelaufen: einmal frisch anmelden und nochmal versuchen
    frisch = await _divoom(divoom.anmelden(konto["benutzer"], konto["md5"]))
    if sp.daten["divoom"]:
        sp.daten["divoom"] = frisch
        sp.sichern()
    return await _divoom(divoom.galerie(frisch, kategorie, neu, seite, suche))


@app.get("/api/divoom/meine")
async def divoom_meine():
    ip = sp.daten["pixoo"]["ip"]
    if not ip:
        raise HTTPException(409, "Trag zuerst unter „Gerät“ deinen Pixoo ein")
    g = next((g for g in await pixoo_suchen() if g["ip"] == ip), None)
    if not g:
        raise HTTPException(502, "Divoom kennt deinen Pixoo gerade nicht. Ist er in der Divoom-App angemeldet?")
    return await _divoom(divoom.meine(g))


@app.get("/api/divoom/bild.gif")
async def divoom_bild(datei: Annotated[str, Field(max_length=300)]):
    return FileResponse(await _divoom(schau.vorschau.gif(datei)), media_type="image/gif",
                        headers={"Cache-Control": "max-age=86400"})


@app.get("/api/divoom/uhren")
async def divoom_uhren(art: Annotated[str, Field(max_length=60)] = "", seite: Annotated[int, Field(ge=1, le=100)] = 1):
    if not art:
        return await _divoom(divoom.uhr_arten())
    return await _divoom(divoom.uhren(art, seite))


# ---------- Erinnerungen ----------
def _e(e: Erinnerung) -> dict:
    z = e.zeit
    if z.tzinfo:
        z = z.astimezone(jetzt().tzinfo)
    return {"text": e.text.strip() or "Erinnerung", "zeit": z.strftime("%Y-%m-%dT%H:%M"), "tag": z.day,
            "wiederholung": e.wiederholung, "erledigt": False}


@app.post("/api/erinnerungen", status_code=201)
def erinnerung_neu(e: Erinnerung):
    sp.daten["erinnerungen"].append({"id": neue_id(), **_e(e)})
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.put("/api/erinnerungen/{eid}")
def erinnerung_aendern(eid: str, e: Erinnerung):
    _finde(sp.daten["erinnerungen"], eid).update(_e(e))
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.post("/api/erinnerungen/{eid}/erledigt")
def erinnerung_erledigt(eid: str):
    """Einmalige abhaken, wiederkehrende auf den naechsten Termin stellen."""
    e = _finde(sp.daten["erinnerungen"], eid)
    if e["wiederholung"] == "keine":
        e["erledigt"] = not e["erledigt"]
    else:
        z = datetime.fromisoformat(e["zeit"]).replace(tzinfo=jetzt().tzinfo)
        e["zeit"] = naechste(z, e["wiederholung"], e.get("tag")).strftime("%Y-%m-%dT%H:%M")
    # Haengt die Erinnerung gerade als Vollbild oder in der Warteschlange, dann weg damit
    for s in (schau, zwei):
        s.popup_liste = [p for p in s.popup_liste if p[0] != eid]
        s.popup_bis = 0
    sp.sichern()
    return sp.oeffentlich(nr.get())


@app.delete("/api/erinnerungen/{eid}")
def erinnerung_weg(eid: str):
    sp.daten["erinnerungen"].remove(_finde(sp.daten["erinnerungen"], eid))
    for s in (schau, zwei):
        s.popup_liste = [p for p in s.popup_liste if p[0] != eid]
    sp.sichern()
    return sp.oeffentlich(nr.get())


# ---------- Kalender ----------
@app.post("/api/kalender/icloud", status_code=201)
async def icloud(i: ICloud):
    benutzer, passwort = i.benutzer.strip(), i.passwort.strip()
    try:
        liste = await asyncio.to_thread(kalender.icloud_liste, benutzer, passwort)
    except kalender.KalenderFehler as e:
        raise HTTPException(502, str(e)) from e
    if not liste:
        raise HTTPException(502, "Anmeldung klappt, aber es gibt dort keine Kalender")
    _test_weg()
    alt = next((k for k in sp.daten["kalender"] if k["typ"] == "icloud" and k["benutzer"] == benutzer), None)
    if alt:
        an = {k["url"]: k["aktiv"] for k in alt["kalender"]}
        for k in liste:
            k["aktiv"] = an.get(k["url"], True)
        alt.update(passwort=passwort, kalender=liste)
    else:
        sp.daten["kalender"].append({"id": neue_id(), "typ": "icloud", "name": "Apple Kalender",
                                     "benutzer": benutzer, "passwort": passwort, "kalender": liste})
    sp.sichern()
    schau.neu_laden(kalender_=True)
    return sp.oeffentlich(nr.get())


@app.post("/api/kalender/link", status_code=201)
async def kalender_link(l: Link):
    q = {"id": neue_id(), "typ": "ics", "name": l.name.strip(), "url": l.url.strip(),
         "farbe": kalender.FARBEN[len(sp.daten["kalender"]) % len(kalender.FARBEN)]}
    heute = jetzt()
    try:
        await asyncio.to_thread(kalender.laden, q, heute.date(), heute.date(), heute.tzinfo)
    except kalender.KalenderFehler as e:
        raise HTTPException(502, str(e)) from e
    sp.daten["kalender"].append(q)
    sp.sichern()
    schau.neu_laden(kalender_=True)
    return sp.oeffentlich(nr.get())


def _test_weg():
    sp.daten["kalender"] = [k for k in sp.daten["kalender"] if k["typ"] != "test"]
    sp.daten["erinnerungen"] = [e for e in sp.daten["erinnerungen"] if not e.get("test")]


@app.post("/api/testeintraege", status_code=201)
def testeintraege():
    """Beispiel-Termine und -Erinnerungen zum Ansehen. Verschwinden, sobald iCloud verbunden ist."""
    _test_weg()
    sp.daten["kalender"].append({"id": neue_id(), "typ": "test", "name": "Testeinträge"})
    heute = jetzt().replace(tzinfo=None, second=0, microsecond=0)
    for text, tage, stunde, minute in (("Müll rausbringen", 0, 20, 0), ("Berichtsheft schreiben", 1, 17, 0), ("Pflanzen gießen", 1, 19, 30)):
        z = (heute + timedelta(days=tage)).replace(hour=stunde, minute=minute)
        if z > heute:
            sp.daten["erinnerungen"].append({"id": neue_id(), "text": text, "zeit": z.strftime("%Y-%m-%dT%H:%M"),
                                             "tag": z.day, "wiederholung": "keine", "erledigt": False, "test": True})
    sp.sichern()
    schau.neu_laden(kalender_=True)
    return sp.oeffentlich(nr.get())


class Auswahl(BaseModel):
    aktiv: list[str]


@app.put("/api/kalender/{kid}")
def kalender_auswahl(kid: str, a: Auswahl):
    for k in _finde(sp.daten["kalender"], kid).get("kalender", []):
        k["aktiv"] = k["url"] in a.aktiv
    sp.sichern()
    schau.neu_laden(kalender_=True)
    return sp.oeffentlich(nr.get())


@app.delete("/api/kalender/{kid}")
def kalender_weg(kid: str):
    k = _finde(sp.daten["kalender"], kid)
    if k["typ"] == "test":
        _test_weg()
    else:
        sp.daten["kalender"].remove(k)
    sp.sichern()
    schau.neu_laden()
    return sp.oeffentlich(nr.get())


# ---------- Zweiter Bildschirm ----------
@app.get("/api/zwei/holen")
async def zwei_holen(stand: int = -1, bild: int = -1, ble: bool = True, fehler: Annotated[str, Field(max_length=120)] = ""):
    """Der ESP32 fragt hier staendig nach. Die Antwort kommt erst, wenn sich etwas aendert."""
    if not sp.daten["zwei"]:
        sp.zwei_anlegen()
        schau.neu_laden()
    kopf, daten = await zwei.holen(stand, bild, ble, fehler)
    return Response(json.dumps({**kopf, "programm": _esp_dateien()}).encode() + b"\n" + daten, media_type="application/octet-stream")


ESP = Path(__file__).parent / "esp32"


def _esp_dateien() -> dict:
    return {n: [len(b := (ESP / n).read_bytes()), binascii.crc32(b)] for n in ("board.py", "idm.py")}


@app.get("/api/zwei/programm/{name}")
def zwei_programm(name: Literal["board.py", "idm.py"]):
    return Response((ESP / name).read_bytes(), media_type="application/octet-stream")


@app.delete("/api/zwei", status_code=204)
def zwei_weg():
    if zwei.verbunden:
        raise HTTPException(409, "Zieh zuerst den Stecker vom ESP32, sonst meldet er sich gleich wieder an.")
    sp.daten["zwei"] = None
    sp.sichern()


@app.get("/api/update")
async def update_pruefen(frisch: bool = False):
    try:
        return await update.pruefen(frisch)
    except update.UpdateFehler as e:
        raise HTTPException(502, str(e))


@app.post("/api/update", status_code=202)
async def update_einspielen(anfrage: Request):
    # Fremde Webseiten koennen diesen Kopf nicht mitschicken
    if anfrage.headers.get("content-type") != "application/json":
        raise HTTPException(400, "Ungültige Anfrage")
    try:
        await update.einspielen()
    except update.UpdateFehler as e:
        raise HTTPException(502, str(e))
    return {}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
