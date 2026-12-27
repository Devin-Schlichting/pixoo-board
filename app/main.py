import asyncio, binascii, io, ipaddress, json, logging, os, re
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated, Literal
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from . import bild, divoom, himmel, idm_galerie, kalender, pixoo, symbole, update, warnkarte, wetter
from .medien import MAX_BYTES, MedienFehler
from .pixoo import GALERIE
from .schau import PEGEL, Schau, in_nacht, jetzt, mit_wetter
from .speicher import Speicher, neue_id, nur_pixoo
from .zusammen import Zusammen
from .zwei import Zwei, gif

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
sp = Speicher(os.environ.get("DATEN", "/data"))
schau: Schau = None
zwei: Zwei = None
beide: Zusammen = None
nr = ContextVar("bildschirm", default=1)   # welchen Bildschirm die Anfrage meint


async def _bildschirm(schirm: Annotated[int, Field(ge=1, le=3)] = 1):
    if schirm > 1 and not sp.daten["zwei"]:
        raise HTTPException(404, "Der zweite Bildschirm ist nicht eingerichtet. Lade die Seite neu.")
    nr.set(schirm)


def D():
    """Einstellungen des gewaehlten Bildschirms"""
    return sp.sicht(nr.get())


def S() -> Schau:
    return {1: schau, 2: zwei, 3: beide}[nr.get()]


def _hafen():
    """Mitgeliefertes Bild fuer die Leinwand. Kommt genau einmal dazu, wer es loescht, ist es los."""
    if not sp.daten["zwei"] or sp.daten.get("hafen"):
        return
    try:
        m = schau.medien.neu("Hafen", (Path(__file__).parent / "bilder" / "hafen.gif").read_bytes(), False)
    except (OSError, MedienFehler) as e:
        logging.warning("Hafenbild nicht eingefuegt: %r", e)
        return
    # Aus Version 1.8 liegt es vielleicht noch ohne breite Fassung da: durch das neue ersetzen
    # Nur bei genau gleichem Inhalt, ein eigenes Bild mit dem Namen bleibt unberuehrt.
    neu = schau.medien.streifen(m["id"]).tobytes()
    alt = {x["id"] for x in sp.daten["medien"] if x["name"] == "Hafen" and schau.medien.streifen(x["id"]).tobytes() == neu}
    sp.daten["medien"] = [x for x in sp.daten["medien"] if x["id"] not in alt] + [m]
    for wo in sp.alle_folien():
        for f in wo["folien"]:
            if f["typ"] == "bild" and f["ansicht"] in alt:
                f["ansicht"] = m["id"]
    for a in alt:
        schau.medien.weg(a)
    z = sp.daten["zusammen"]["folien"]
    if z is not None and not any(f["ansicht"] == m["id"] for f in z):
        z.append(Folie(id=neue_id(), typ="bild", dauer=20, ansicht=m["id"], ueber_beide=True).model_dump())
    sp.daten["hafen"] = m["id"]
    sp.sichern()


def _gemeinsame_folien():
    """Der Bereich Zusammen hat eigene Folien. Sie beginnen als Kopie der Folien des ersten."""
    z = sp.daten["zusammen"]
    if not sp.daten["zwei"] or z["folien"] is not None:
        return
    z["folien"] = [{**f, "id": neue_id(), "ueber_beide": f["typ"] == "bild"} for f in sp.daten["folien"] if not nur_pixoo(f)]
    h = sp.daten.get("hafen")
    if any(m["id"] == h for m in sp.daten["medien"]) and not any(f["ansicht"] == h for f in z["folien"]):
        z["folien"].append(Folie(id=neue_id(), typ="bild", dauer=20, ansicht=h, ueber_beide=True).model_dump())
    sp.sichern()


@asynccontextmanager
async def leben(_):
    global schau, zwei, beide
    schau = Schau(sp)
    _hafen()
    _gemeinsame_folien()
    zwei = Zwei(schau)
    schau.weitere.append(zwei)
    beide = schau.beide = zwei.beide = Zusammen(schau, zwei)
    aufgaben = [asyncio.create_task(schau.schleife()), asyncio.create_task(zwei.schleife()), asyncio.create_task(beide.schleife()), asyncio.create_task(schau.daten_schleife())]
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


FARBE = "^(" + "|".join(bild.PALETTE) + ")?$"


class Folie(BaseModel):
    id: str = ""
    typ: Literal["wetter", "kalender", "uhr", "bild", "divoom", "warnung", "pegel", "himmel", "countdown", "jahr"]
    aktiv: bool = True
    dauer: int = Field(10, ge=3, le=3600)
    ansicht: str = Field("", max_length=300)
    name: str = Field("", max_length=60)
    ort: Ort | None = None
    leer_ueberspringen: bool = False
    ort_zeigen: bool = True
    farbe_zahl: str = Field("", pattern=FARBE)
    farbe_text: str = Field("", pattern=FARBE)
    datum: str = Field("", pattern=r"^(\d{4}-\d\d-\d\d)?$")      # eigener Countdown
    jaehrlich: bool = False
    ueber_beide: bool = False      # Bilder auf der Leinwand ueber beide Bildschirme ziehen


ANSICHTEN = {"pegel": ("brake", "countdown", "latte"), "warnung": warnkarte.ANSICHTEN, "wetter": ("jetzt", "tage", "stunden", "wind"), "uhr": ("", "zeiger", "worte", "wetter", "gross"),
             "kalender": ("heute", "morgen", "zwei", "woche", "naechster", "monat"), "himmel": ("sonne", "mond"), "countdown": tuple(himmel.ZIELE), "jahr": ("",)}
MIT_ORT = ("wetter", "warnung", "uhr", "himmel")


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
        if f["typ"] == "pegel" and (p := (schau.pegel.get(PEGEL) or {}).get("daten")):
            erg[f["id"]] = (f"Lage an der Nordsee: {p['lage']}. " if p["lage"] else "") + p["text"] + \
                " Höhen über Pegelnull. Messwert: PEGELONLINE (WSV), Vorhersage: BSH."
    return erg


@app.get("/api/status")
def status():
    d, schau = D(), S()
    quellen = {k: {"fehler": e["fehler"], "um": e["um"]} for k, e in schau.termine.items()}
    orte = {f["id"]: (schau.wetter.get((f["ort"]["lat"], f["ort"]["lon"])) or {}).get("fehler", "")
            for f in d["folien"] if mit_wetter(f)}
    orte |= {f["id"]: next((e["fehler"] for wo in ((schau.warnungen, schau.karten) if f["ansicht"] or nr.get() == 3 else (schau.warnungen,))
                               if (e := wo.get((f["ort"]["lat"], f["ort"]["lon"]))) and e["fehler"]), "")
             for f in d["folien"] if f["typ"] == "warnung" and f["ort"]}
    orte |= {f["id"]: (schau.pegel.get(PEGEL) or {}).get("fehler", "") for f in d["folien"] if f["typ"] == "pegel"}
    return {"stand": sp.stand, "bilder": schau.bild.height // 64, "tempo": schau.tempo, "ladezeit": schau.ladezeit, "version": schau.version, "folie": schau.folie_id, "seite": schau.seite, "seiten": schau.seiten,
            "pause": d["pause"],
            "nacht": d["pixoo"]["nacht"].get("art", "aus") if in_nacht(d["pixoo"]["nacht"], jetzt()) else "",
            "ip": d["pixoo"]["ip"], "schirm": nr.get(), "schirme": 2 if sp.daten["zwei"] else 1, "verbunden": schau.verbunden, "fehler": schau.fehler,
            "kalender": quellen, "wetter": orte,
            "abgleich": list(beide.gemessen) if nr.get() == 3 else None,
            "wetterquelle": _quellen(d["folien"]), "programm": update.VERSION, "zeit": jetzt().strftime("%Y-%m-%dT%H:%M")}


@app.get("/api/bild.png")
def aktuelles_bild():
    if nr.get() == 3:
        return _png(beide.ansicht(beide.bild))
    return _png(S().bild)


@app.get("/api/folien/{fid}/bild.png")
def folien_bild(fid: str):
    f = _finde(D()["folien"], fid)
    seite = S().bauen(f)[0][0]
    # Bei bewegten Symbolen die Phase nehmen, die als Standbild am besten aussieht
    y = 64 * symbole.STAND if f["typ"] not in ("bild", "divoom") and seite.height > 64 else 0
    seite = seite.crop((0, y, seite.width, y + 64))
    return _png(beide.ansicht(seite) if nr.get() == 3 else seite)


_ablaeufe = {}   # Pruefsumme -> fertiges GIF


@app.get("/api/folien/{fid}/bild.gif")
def folien_ablauf(fid: str, anfrage: Request):
    """Bewegte Vorschau. Die Website fragt oft nach, neu gebaut wird nur, wenn sich etwas geaendert hat."""
    streifen, dauern = S().ablauf(_finde(D()["folien"], fid))
    marke = f'"{binascii.crc32(streifen.tobytes()):08x}{binascii.crc32(repr(dauern).encode()):08x}"'
    kopf = {"ETag": marke, "Cache-Control": "no-cache"}
    if anfrage.headers.get("if-none-match") == marke:
        return Response(status_code=304, headers=kopf)
    if marke not in _ablaeufe:
        if len(_ablaeufe) > 80:
            _ablaeufe.clear()
        _ablaeufe[marke] = gif(streifen, dauern, hoehe=streifen.height // len(dauern))
    return Response(_ablaeufe[marke], media_type="image/gif", headers=kopf)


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
            if a not in GALERIE and not (a[:6] == "datei:" and (divoom.DATEI.match(a[6:]) or idm_galerie.DATEI.match(a[6:]))) and not re.match(r"^uhr:\d{1,7}$", a):
                raise HTTPException(422, "Unbekanntes Divoom-Bild")
            if nr.get() > 1 and nur_pixoo(e):
                raise HTTPException(422, "Das kann nur der Divoom anzeigen")
        elif e["ansicht"] not in ANSICHTEN[f.typ]:
            e["ansicht"] = ANSICHTEN[f.typ][0]
        if f.typ in MIT_ORT and not e["ort"]:
            e["ort"] = dict(sp.daten["ort"])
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


@app.put("/api/ort")
def ort_setzen(o: Ort):
    """Ein Ort fuer alle Wetter- und Warnfolien auf beiden Bildschirmen"""
    sp.daten["ort"] = o.model_dump()
    for wo in sp.alle_folien():
        for f in wo["folien"]:
            if f["typ"] in MIT_ORT:
                f["ort"] = dict(sp.daten["ort"])
    sp.sichern()
    schau.neu_laden(wetter_=True)
    return sp.oeffentlich(nr.get())


@app.get("/api/termine")
def termine():
    """Die naechsten sieben Tage fuer die Website"""
    return [{"datum": tag.isoformat(), "liste": [{**e, "farbe": "#%02x%02x%02x" % tuple(e["farbe"])} for e in liste]}
            for tag, liste in schau._kalender_tage("woche", jetzt())]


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
    for wo in sp.alle_folien():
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
    return {"divoom": [{"id": i, "name": n} for i, n in divoom.KATEGORIEN.items()],
            "idm": [{"id": k, "name": n} for k, (_, n) in idm_galerie.KATEGORIEN.items()]}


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


@app.get("/api/idm/galerie")
async def idm_bilder(kategorie: str = "alltag", seite: Annotated[int, Field(ge=1, le=500)] = 1):
    if kategorie not in idm_galerie.KATEGORIEN:
        raise HTTPException(422, "Diese Kategorie gibt es nicht")
    try:
        return await idm_galerie.galerie(kategorie, seite)
    except idm_galerie.IdmFehler as e:
        raise HTTPException(502, str(e)) from e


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


@app.post("/api/testeintraege", status_code=201)
def testeintraege():
    """Beispiel-Termine zum Ansehen. Verschwinden, sobald iCloud verbunden ist."""
    _test_weg()
    sp.daten["kalender"].append({"id": neue_id(), "typ": "test", "name": "Testeinträge"})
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
        _gemeinsame_folien()
        schau.neu_laden()
    kopf, daten = await zwei.holen(stand, bild, ble, fehler)
    return Response(json.dumps({**kopf, "programm": _esp_dateien()}).encode() + b"\n" + daten, media_type="application/octet-stream")


ESP = Path(__file__).parent / "esp32"


def _esp_dateien() -> dict:
    return {n: [len(b := (ESP / n).read_bytes()), binascii.crc32(b)] for n in ("board.py", "idm.py")}


@app.get("/api/zwei/programm/{name}")
def zwei_programm(name: Literal["board.py", "idm.py"]):
    return Response((ESP / name).read_bytes(), media_type="application/octet-stream")


class Zusammenspiel(BaseModel):
    modus: Literal["getrennt", "gleich", "leinwand"]
    anordnung: Literal["rechts", "links", "oben", "unten"]
    art: Literal["gleich", "leinwand"] | None = None    # was beim Einschalten kommt


@app.put("/api/zusammen")
def zusammen_setzen(z: Zusammenspiel):
    if not sp.daten["zwei"]:
        raise HTTPException(409, "Dafür braucht es zwei Bildschirme")
    neu = sp.daten["zusammen"]
    neu.update({k: v for k, v in z.model_dump().items() if v})
    if z.modus != "getrennt":
        neu["art"] = z.modus
    _gemeinsame_folien()
    sp.sichern()
    schau.neu_laden()
    return sp.oeffentlich(nr.get())


@app.delete("/api/zwei", status_code=204)
def zwei_weg():
    if zwei.verbunden:
        raise HTTPException(409, "Zieh zuerst den Stecker vom ESP32, sonst meldet er sich gleich wieder an.")
    sp.daten["zwei"] = None
    sp.daten["zusammen"]["modus"] = "getrennt"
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


class Website(StaticFiles):
    """Browser sollen immer nachfragen, ob es etwas Neues gibt. Sonst laeuft nach einem Update die alte Website weiter."""
    def file_response(self, *a, **k):
        r = super().file_response(*a, **k)
        r.headers["Cache-Control"] = "no-cache"
        return r


STATISCH = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def startseite():
    """Mit der Versionsnummer in den Adressen holt sich auch ein Browser mit alten Dateien die neuen."""
    seite = (STATISCH / "index.html").read_text(encoding="utf-8")
    for n in ("stil.css", "app.js"):
        seite = seite.replace(f'"{n}"', f'"{n}?v={update.VERSION}"')
    return Response(seite, media_type="text/html", headers={"Cache-Control": "no-cache"})


app.mount("/", Website(directory=STATISCH, html=True))
