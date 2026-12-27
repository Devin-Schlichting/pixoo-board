"""Die Diashow: Daten holen, Folien bauen, Bilder zum Pixoo schicken."""
import asyncio, json, logging, os, time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from PIL import Image
from . import bild, breit, divoom, himmel, kalender, pegel, symbole, tafeln, warnkarte, wetter
from .medien import Medien
from .pixoo import Pixoo, PixooFehler, verkleinern

GALERIE_NAMEN = {"empfohlen": "Empfohlene Bilder", "favoriten": "Meine Favoriten", "abos": "Meine Abos", "album": "Mein Album"}
log = logging.getLogger("pixoo-board")
ZONE = ZoneInfo(os.environ.get("TZ") or "Europe/Berlin")
WETTER_ALLE, KALENDER_ALLE, WARNUNG_ALLE = 15 * 60, 5 * 60, 5 * 60
WETTER_MAX_ALT = 3 * 3600
PEGEL_ALLE = 3 * 60
PEGEL = "brake"


def jetzt() -> datetime:
    return datetime.now(ZONE)


def in_nacht(n: dict, t: datetime) -> bool:
    if not n["aktiv"] or n["von"] == n["bis"]:
        return False
    u = t.strftime("%H:%M")
    return n["von"] <= u < n["bis"] if n["von"] < n["bis"] else u >= n["von"] or u < n["bis"]


def mit_wetter(f: dict) -> bool:
    return bool(f["ort"]) and (f["typ"] == "wetter" or f["typ"] == "uhr" and f["ansicht"] == "wetter")


class Schau:
    def __init__(self, speicher, haupt=None):
        """haupt: Diashow des ersten Bildschirms, von der die zweite Bilder und Daten mitbenutzt."""
        self.medien = haupt.medien if haupt else Medien(speicher.pfad.parent)
        self.vorschau = haupt.vorschau if haupt else divoom.Vorschau(speicher.pfad.parent)
        self.vorschau_versuch = {}
        self.weitere = []     # Diashows weiterer Bildschirme
        self.beide = None     # gemeinsame Diashow, die beide Bildschirme uebernehmen kann
        self.runde = {}       # Folien-ID -> wievieltes eigenes Bild (Ansicht "alle")
        self.art, self.tempo = ("bild",), 0
        self.gezeichnet = {}  # Folien-ID -> (Stand, Seiten mit bewegten Symbolen)
        self.sp = speicher
        self.pixoo = Pixoo()
        self.index, self.seite, self.bis = -1, 0, 0.0
        self.folie_id = None
        self.seiten = 1
        self.bild = bild.uhr(jetzt())[0]
        self.version = 0
        self.gesendet, self.gesendet_um = None, 0.0
        self.ladezeit = None
        self.live = None      # laufende Animation, die Bild fuer Bild gesendet wird
        self.fehler, self.pause_bis = "", 0.0
        self.verbunden = False
        self.schirm_an = None
        self.hell = None
        self.war_pause = False
        self.warnungen = {}   # (lat, lon) -> {liste, um, fehler, versuch}
        self.wetter = {}      # (lat, lon) -> {daten, um, fehler, versuch}
        self.karten = {}      # (lat, lon) -> {daten, um, fehler, versuch}, Warnkarte des DWD
        self.pegel = {}       # Pegel -> {daten, um, fehler, versuch}
        self.termine = {}     # Quellen-ID -> {liste, um, fehler, versuch}
        self.wecken = asyncio.Event()
        self.merkdatei = speicher.pfad.parent / "wetter.json"
        if haupt:
            self.karten = haupt.karten
            self.warnungen, self.wetter, self.pegel, self.termine, self.wecken = haupt.warnungen, haupt.wetter, haupt.pegel, haupt.termine, haupt.wecken
        else:
            self._wetter_erinnern()

    @property
    def d(self):
        return self.sp.daten

    @property
    def da(self) -> bool:
        return True

    def _alle_folien(self) -> list[dict]:
        """Folien aller Bildschirme, damit Daten nur einmal geladen werden."""
        return [f for s in (self, *self.weitere, self.beide) if s and (s.da or s is self.beide) for f in s.d["folien"]]

    # ---------- Daten ----------
    def _wetter_merken(self):
        """Letzten Stand ablegen, damit nach einem Neustart sofort Wetter da ist."""
        fest = lambda w: {k: v.isoformat() if isinstance(v, datetime) else v for k, v in w.items()}
        daten = {"wetter": [[*o, e["um"], e["daten"]] for o, e in self.wetter.items() if e["daten"]],
                 "warnungen": [[*o, e["um"], [fest(w) for w in e["liste"]]] for o, e in self.warnungen.items() if e["um"]],
                 "pegel": {k: [e["um"], e["daten"]] for k, e in self.pegel.items() if e["daten"]}}
        try:
            neu = self.merkdatei.with_suffix(".neu")
            neu.write_text(json.dumps(daten, ensure_ascii=False), "utf-8")
            os.replace(neu, self.merkdatei)
        except OSError as x:
            log.warning("Wetterstand nicht gespeichert: %r", x)

    def _wetter_erinnern(self):
        # versuch 0: im Hintergrund wird trotzdem gleich neu geladen
        try:
            daten = json.loads(self.merkdatei.read_text("utf-8"))
            alt = time.time() - WETTER_MAX_ALT
            wetter_ = {(a, b): {"daten": d, "um": um, "fehler": "", "versuch": 0} for a, b, um, d in daten["wetter"] if um > alt}
            zeit = lambda w: {**w, **{k: datetime.fromisoformat(w[k]) for k in ("von", "bis") if w.get(k)}}
            warn = {(a, b): {"liste": [zeit(w) for w in l], "um": um, "fehler": "", "versuch": 0} for a, b, um, l in daten["warnungen"] if um > alt}
            stand = {k: {"daten": d, "um": um, "fehler": "", "versuch": 0} for k, (um, d) in daten.get("pegel", {}).items() if um > alt}
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as x:
            log.warning("Alter Wetterstand nicht lesbar: %r", x)
            return
        self.wetter, self.warnungen, self.pegel = wetter_, warn, stand

    async def _wetter_holen(self):
        orte = {(f["ort"]["lat"], f["ort"]["lon"]) for f in self._alle_folien() if mit_wetter(f)}
        for alt in set(self.wetter) - orte:
            del self.wetter[alt]
        for ort in orte:
            e = self.wetter.setdefault(ort, {"daten": None, "um": 0, "fehler": "", "versuch": 0})
            warte = 120 if e["fehler"] else WETTER_ALLE
            if time.time() - e["versuch"] < warte:
                continue
            e["versuch"] = time.time()
            try:
                e["daten"], e["um"], e["fehler"] = await wetter.laden(*ort, ZONE), time.time(), ""
                self._wetter_merken()
            except wetter.WetterFehler as x:
                e["fehler"] = str(x)

    async def _pegel_holen(self):
        gebraucht = {PEGEL for f in self._alle_folien() if f["typ"] == "pegel"}
        for alt in set(self.pegel) - gebraucht:
            del self.pegel[alt]
        for k in gebraucht:
            e = self.pegel.setdefault(k, {"daten": None, "um": 0, "fehler": "", "versuch": 0})
            if time.time() - e["versuch"] < PEGEL_ALLE:
                continue
            e["versuch"] = time.time()
            try:
                e["daten"], e["um"], e["fehler"] = await pegel.laden(k, e["daten"]), time.time(), ""
                self._wetter_merken()
            except pegel.PegelFehler as x:
                e["fehler"] = str(x)

    async def _warnungen_holen(self):
        orte = {(f["ort"]["lat"], f["ort"]["lon"]): f["ort"].get("hoehe") or 0
                for f in self._alle_folien() if f["typ"] == "warnung" and f["aktiv"] and f["ort"]}
        for alt in set(self.warnungen) - set(orte):
            del self.warnungen[alt]
        for ort, hoehe in orte.items():
            e = self.warnungen.setdefault(ort, {"liste": [], "um": 0, "fehler": "", "versuch": 0})
            if time.time() - e["versuch"] < (120 if e["fehler"] else WARNUNG_ALLE):
                continue
            e["versuch"] = time.time()
            try:
                e["liste"] = await wetter.warnungen(*ort, hoehe, ZONE)
                e["um"], e["fehler"] = time.time(), ""
                self._wetter_merken()
            except wetter.WetterFehler as x:
                e["fehler"] = str(x)

    async def _karten_holen(self):
        orte = {(f["ort"]["lat"], f["ort"]["lon"]) for f in self._alle_folien() if f["typ"] == "warnung" and f["aktiv"] and f["ort"]}
        for alt in set(self.karten) - orte:
            del self.karten[alt]
        for ort in orte:
            e = self.karten.setdefault(ort, {"daten": None, "um": 0, "fehler": "", "versuch": 0})
            if time.time() - e["versuch"] < (120 if e["fehler"] else WARNUNG_ALLE):
                continue
            e["versuch"] = time.time()
            try:
                e["daten"] = await warnkarte.laden(*ort)
                e["um"], e["fehler"] = time.time(), ""
            except warnkarte.KartenFehler as x:
                e["fehler"] = str(x)

    def _gueltig(self, ort: tuple) -> list[dict]:
        e, t = self.warnungen.get(ort), jetzt()
        return [w for w in e["liste"] if not w["bis"] or w["bis"] > t] if e else []

    async def _termine_holen(self):
        ids = {k["id"] for k in self.d["kalender"]}
        for alt in set(self.termine) - ids:
            del self.termine[alt]
        heute = jetzt().date()
        for q in list(self.d["kalender"]):
            e = self.termine.setdefault(q["id"], {"liste": [], "um": 0, "fehler": "", "versuch": 0})
            if time.time() - e["versuch"] < KALENDER_ALLE:
                continue
            e["versuch"] = time.time()
            try:
                e["liste"] = await asyncio.to_thread(kalender.laden, q, heute, heute + timedelta(days=32), ZONE)
                e["um"], e["fehler"] = time.time(), ""
            except kalender.KalenderFehler as x:
                e["fehler"] = str(x)

    async def _vorschau_holen(self):
        for f in self._alle_folien():
            datei = f["ansicht"][6:] if f["typ"] == "divoom" and f["ansicht"].startswith("datei:") else None
            if datei and time.time() - self.vorschau_versuch.get(datei, 0) > 3600:
                self.vorschau_versuch[datei] = time.time()
                try:
                    await self.vorschau.gif(datei)
                except divoom.DivoomFehler as e:
                    log.info("Keine Vorschau fuer %s: %s", datei, e)

    def neu_laden(self, wetter_=False, kalender_=False):
        for speicher, ja in ((self.wetter, wetter_), (self.warnungen, wetter_), (self.termine, kalender_)):
            if ja:
                for e in speicher.values():
                    e["versuch"] = 0
        self.wecken.set()

    async def daten_schleife(self):
        while True:
            for holen in (self._wetter_holen, self._pegel_holen, self._warnungen_holen, self._karten_holen, self._termine_holen, self._vorschau_holen):
                try:
                    await holen()
                except Exception:
                    log.exception("Fehler beim Laden der Daten")
            try:
                await asyncio.wait_for(self.wecken.wait(), 20)
            except TimeoutError:
                pass
            self.wecken.clear()

    # ---------- Folien ----------
    def _tage(self, ansicht: str, heute: date) -> list[date]:
        von, n = {"heute": (0, 1), "morgen": (1, 1), "zwei": (0, 2), "woche": (0, 7), "monat": (0, 32)}[ansicht]
        return [heute + timedelta(days=von + i) for i in range(n)]

    def _kalender_tage(self, ansicht, t):
        alle = sorted((x for e in self.termine.values() for x in e["liste"]),
                      key=lambda x: (not x["ganztag"], x["start"], x["titel"]))
        erg = []
        for tag in self._tage(ansicht, t.date()):
            a = datetime(tag.year, tag.month, tag.day, tzinfo=ZONE)
            b = a + timedelta(days=1)
            eintraege = []
            for x in alle:
                punkt = x["start"] == x["ende"]
                if not (x["start"] < b and (x["ende"] > a or (punkt and x["start"] >= a))):
                    continue
                if x["ende"] <= t and not punkt or punkt and x["start"] < t:
                    continue  # schon vorbei
                if x["ganztag"] or (x["start"] <= a and x["ende"] >= b):
                    zeit = ""
                elif x["start"] < a:
                    zeit = f"bis {x['ende']:%H:%M}"
                elif punkt or x["ende"] > b:
                    zeit = f"{x['start']:%H:%M}"
                else:
                    zeit = f"{x['start']:%H:%M}-{x['ende']:%H:%M}"
                eintraege.append({"zeit": zeit, "titel": x["titel"], "farbe": bild.hell(x["farbe"])})
            erg.append((tag, eintraege))
        return erg

    def bauen(self, f: dict) -> tuple[list, bool]:
        """Seiten einer Folie und ob sie leer ist."""
        marke = bild.WAHL.set((bild.PALETTE.get(f.get("farbe_zahl")), bild.PALETTE.get(f.get("farbe_text"))) if f["typ"] != "warnung" else (None, None))
        try:
            return self._bauen(f)
        finally:
            bild.WAHL.reset(marke)

    def ablauf(self, f: dict) -> tuple[Image.Image, list[int]]:
        """Alles, was die Folie nacheinander zeigt, als Streifen mit der Dauer jedes Bildes"""
        seiten, dauern = self.bauen(f)[0][:8], []
        if f["typ"] == "bild" and (m := self.medium(f)):
            tempo = m["tempo"]
        elif f["ansicht"].startswith("datei:") and (v := self.vorschau.fertig(f["ansicht"][6:])):
            tempo = v[1]
        else:
            tempo = symbole.TEMPO
        for s in seiten:
            n = s.height // 64
            dauern += [max(20, tempo)] * n if n > 1 else [2500]
        aus = Image.new("RGB", (seiten[0].width, 64 * len(dauern)))
        y = 0
        for s in seiten:
            aus.paste(s, (0, y))
            y += s.height
        return aus, dauern

    def _naechster(self, t) -> dict | None:
        """Der naechste Termin, der noch nicht angefangen hat"""
        return min((x for e in self.termine.values() for x in e["liste"] if x["start"] > t), key=lambda x: (x["start"], x["ganztag"], x["titel"]), default=None)

    def _bauen(self, f: dict) -> tuple[list, bool]:
        t = jetzt()
        minute = t.replace(second=0, microsecond=0)
        if f["typ"] == "uhr":
            if f["ansicht"] == "wetter":
                e = self.wetter.get((f["ort"]["lat"], f["ort"]["lon"])) if f["ort"] else None
                daten = e["daten"] if e and time.time() - e["um"] < WETTER_MAX_ALT else None
                return self._bewegt(f["id"], (minute, e and e["um"]), lambda **p: [tafeln.uhr_wetter(t, daten, **p)]), False
            uhr = {"zeiger": tafeln.uhr_zeiger, "worte": tafeln.uhr_worte, "gross": tafeln.uhr_gross}.get(f["ansicht"])
            return [uhr(t)] if uhr else bild.uhr(t), False
        if f["typ"] == "himmel":
            if f["ansicht"] == "mond":
                return [tafeln.mond(*himmel.mond(t), himmel.vollmond(t.date(), ZONE))], False
            o = f["ort"] or self.d["ort"]
            return [tafeln.sonne(*himmel.sonne(t.date(), o["lat"], o["lon"], ZONE), t)], False
        if f["typ"] == "jahr":
            return [tafeln.jahr(t.date())], False
        if f["typ"] == "countdown":
            z = himmel.ziel(f["ansicht"], t.date(), f.get("name", ""), f.get("datum", ""), f.get("jaehrlich", False))
            if not z:
                return bild.hinweis("Countdown", "Schon vorbei" if f.get("datum") else "Bitte ein Datum wählen"), True
            return self._bewegt(f["id"], (z, t.date()), lambda **p: [tafeln.countdown(*z, t.date(), **p)]), False
        if f["typ"] == "warnung":
            return self._warnseiten(f, False)
        if f["typ"] == "bild":
            m = self.medium(f)
            return ([self.medien.streifen(m["id"])], False) if m else (bild.hinweis("Bilder", "Noch keine Bilder"), True)
        if f["typ"] == "divoom":
            if f["ansicht"].startswith("datei:") and (v := self.vorschau.fertig(f["ansicht"][6:])):
                return [v[0]], False
            return bild.divoom(GALERIE_NAMEN.get(f["ansicht"]) or f.get("name", "")), False
        if f["typ"] == "wetter":
            if not f["ort"]:
                return bild.hinweis("Wetter", "Bitte einen Ort wählen"), False
            e = self.wetter.get((f["ort"]["lat"], f["ort"]["lon"]))
            if e and e["daten"] and time.time() - e["um"] < WETTER_MAX_ALT:
                if f["ansicht"] == "stunden":
                    return [tafeln.stunden(e["daten"], t)], False
                if f["ansicht"] == "wind":
                    return [tafeln.wind(e["daten"])], False
                name = f["ort"]["name"] if f.get("ort_zeigen", True) else ""
                return self._bewegt(f["id"], (e["um"], name, f["ansicht"], t.date()),
                                    lambda **p: bild.wetter(e["daten"], name, f["ansicht"], t.date(), **p)), False
            return bild.hinweis("Wetter", e["fehler"] if e and e["fehler"] else "Wird geladen"), False
        if f["typ"] == "pegel":
            e = self.pegel.get(PEGEL)
            if e and e["daten"] and time.time() - e["um"] < WETTER_MAX_ALT:
                male = {"countdown": lambda **p: [tafeln.weser_countdown(e["daten"], t, **p)], "latte": lambda **p: [tafeln.latte(e["daten"], t, **p)]}.get(
                    f["ansicht"], lambda **p: bild.pegel(e["daten"], pegel.PEGEL[PEGEL]["name"], t, **p))
                return self._bewegt(f["id"], (f["ansicht"], e["um"], minute), male), False
            return bild.hinweis("Weser", e["fehler"] if e and e["fehler"] else "Wird geladen"), False
        if f["ansicht"] == "monat" and not self.d["kalender"]:
            return [tafeln.monat(t.date(), set())], False
        if not self.d["kalender"]:
            return bild.hinweis("Kalender", "Noch nicht verbunden"), True
        stand = [self.termine.get(k["id"]) for k in self.d["kalender"]]
        if not any(s and s["um"] for s in stand):
            kaputt = any(s and s["fehler"] for s in stand)
            return bild.hinweis("Kalender", "Nicht erreichbar" if kaputt else "Wird geladen"), False
        if f["ansicht"] == "monat":
            belegt = {tag for tag, l in self._kalender_tage("monat", t) if l}
            return [tafeln.monat(t.date(), belegt)], False
        if f["ansicht"] == "naechster":
            x = self._naechster(t)
            return ([tafeln.naechster(x, t)], False) if x else (bild.hinweis("Kalender", "Keine Termine"), True)
        tage = self._kalender_tage(f["ansicht"], t)
        ist_leer = not any(e for _, e in tage)
        if f["ansicht"] == "woche":
            return bild.woche(tage, t.date(), bild.akzent()), ist_leer
        return self._bewegt(f["id"], (repr(tage), t.date()),
                            lambda **p: bild.liste(tage, t.date(), bild.akzent(), "Keine Termine", "kalender", **p)), ist_leer

    def _warnseiten(self, f: dict, beide: bool) -> tuple[list, bool]:
        """Unwetter-Folie, bei beide=True als Paare (links, rechts)"""
        doppelt = lambda s: [breit.paar(x, x) for x in s] if beide else s
        if not f["ort"]:
            return doppelt(bild.hinweis("Warnungen", "Bitte einen Ort wählen")), False
        t, ort = jetzt(), (f["ort"]["lat"], f["ort"]["lon"])
        e, liste = self.warnungen.get(ort), self._gueltig(ort)
        if not liste and (not e or time.time() - e["um"] > 3600):
            # Lieber sagen, dass nichts bekannt ist, als faelschlich Entwarnung geben
            return doppelt(bild.hinweis("Warnungen", "Nicht abrufbar" if e and e["fehler"] else "Wird geladen")), not (e and e["fehler"])
        k = self.karten.get(ort)
        karte = k["daten"] if k and k["daten"] and time.time() - k["um"] < 3600 else None
        a, ladend = f["ansicht"] if f["ansicht"] in warnkarte.ANSICHTEN else "", "Nicht abrufbar" if k and k["fehler"] else "Wird geladen"
        zeichne = lambda **p: warnkarte.seiten(a, liste, f["ort"]["name"], t, karte, ladend, beide, **p)
        if beide:
            einzeln = zeichne
            zeichne = lambda **p: [breit.paar(*x) for x in einzeln(**p)]
        return self._bewegt(f["id"], (repr(liste), a, beide, f["ort"]["name"], bool(karte) and k["um"], ladend, t.replace(second=0, microsecond=0)), zeichne), not liste

    def _bewegt(self, wer: str, stand, zeichne) -> list:
        """Seiten mit bewegten Symbolen. Alle Phasen zu zeichnen dauert, deshalb nur bei neuem Stand."""
        if not self.d["pixoo"].get("wetter_bewegt", True):
            return zeichne()
        stand = (stand, bild.WAHL.get())
        if self.gezeichnet.get(wer, (None,))[0] != stand:
            self.gezeichnet[wer] = (stand, bild.bewegt(lambda p: zeichne(phase=p)))
        return self.gezeichnet[wer][1]

    def medium(self, f: dict) -> dict | None:
        alle = self.d["medien"]
        if f["ansicht"] == "alle":
            return alle[self.runde.get(f["id"], 0) % len(alle)] if alle else None
        return next((m for m in alle if m["id"] == f["ansicht"]), None)

    def _laedt(self, f: dict) -> bool:
        """Noch keine Daten, aber auch kein Fehler: Die Folie wartet, bis sie etwas zu zeigen hat."""
        if f["typ"] == "wetter" and f["ort"]:
            e = self.wetter.get((f["ort"]["lat"], f["ort"]["lon"]))
            return not e or not e["fehler"] and (not e["daten"] or time.time() - e["um"] >= WETTER_MAX_ALT)
        if f["typ"] == "pegel":
            e = self.pegel.get(PEGEL)
            return not e or not e["fehler"] and (not e["daten"] or time.time() - e["um"] >= WETTER_MAX_ALT)
        if f["typ"] == "kalender" and self.d["kalender"]:
            stand = [self.termine.get(k["id"]) for k in self.d["kalender"]]
            return not any(s and (s["um"] or s["fehler"]) for s in stand)
        return False

    def _aktive(self) -> list[int]:
        erg = []
        for i, f in enumerate(self.d["folien"]):
            if f["aktiv"] and not self._laedt(f) and not (f["leer_ueberspringen"] and self.bauen(f)[1]):
                erg.append(i)
        return erg

    def weiter(self):
        """Naechste Seite oder naechste Folie."""
        folien = self.d["folien"]
        if self.folie_id and self.seite + 1 < self.seiten and self._folie():
            self.seite += 1
        else:
            aktiv = self._aktive()
            self.seite = 0
            if not aktiv:
                self.folie_id = None
            else:
                nr = self._folie_nr()
                pos = self.index if nr is None else nr
                n = next((i for i in aktiv if i > pos), aktiv[0])
                self.index, self.folie_id = n, folien[n]["id"]
                if folien[n]["typ"] == "bild" and folien[n]["ansicht"] == "alle":
                    self.runde[self.folie_id] = self.runde.get(self.folie_id, -1) + 1
        f = self._folie()
        self.bis = time.monotonic() + (f["dauer"] if f else 10)

    def zeigen(self, folien_id: str):
        self.folie_id, self.seite = folien_id, 0
        self.index = self._folie_nr()
        self.bis = time.monotonic() + self._folie()["dauer"]

    def _folie_nr(self):
        return next((i for i, f in enumerate(self.d["folien"]) if f["id"] == self.folie_id), None)

    def _folie(self):
        nr = self._folie_nr()
        return None if nr is None else self.d["folien"][nr]

    # ---------- Hauptschleife ----------
    async def schritt(self):
        t, uhr = jetzt(), time.monotonic()
        neu, art, tempo = self.beide.teil(self) if self.beide and self.beide.da else self._aus_folien(t, uhr)
        if art != self.art or neu.size != self.bild.size or neu.tobytes() != self.bild.tobytes():
            self.bild, self.art, self.tempo = neu, art, tempo
            self.version += 1
        await self._ausgeben(t, uhr)

    def _aus_folien(self, t, uhr) -> tuple:
        """Bild der laufenden Folie, wie es gesendet wird und wie schnell es sich bewegt"""
        art, tempo = ("bild",), 0
        f = self._folie()
        if uhr >= self.bis or f is None or not f["aktiv"] and uhr >= self.bis:
            self.weiter()
            f = self._folie()
        seiten = self.bauen(f)[0] if f else self._ohne_folie(t)
        self.seiten = len(seiten)
        self.seite = min(self.seite, self.seiten - 1)
        neu = seiten[self.seite]
        if f and f["typ"] == "divoom":
            # Bilder aus der iDotMatrix-Galerie kann der Pixoo nicht selbst holen: bis zum Laden steht der Name da
            art = ("bild",) if f["ansicht"].startswith("datei:idm/") else ("divoom", f["ansicht"])
            # Liegt das Bild schon hier, schickt es das Board selbst. Das ist schneller,
            # als wenn der Pixoo es jedes Mal bei Divoom holt.
            if f["ansicht"].startswith("datei:") and (v := self.vorschau.fertig(f["ansicht"][6:])):
                neu, tempo = v
                art = ("medium", f["ansicht"])
        elif f and f["typ"] == "bild" and (m := self.medium(f)):
            art, tempo = ("medium", m["id"]), m["tempo"]
        elif f and f["typ"] not in ("bild", "divoom") and neu.height > 64:
            art, tempo = ("medium", "symbol"), symbole.TEMPO
        return neu, art, tempo

    def _ohne_folie(self, t) -> list:
        return bild.uhr(t)

    def _licht(self, t) -> tuple[bool, int]:
        """Nachts aus oder nur dunkel."""
        p = self.d["pixoo"]
        nacht = in_nacht(p["nacht"], t)
        dunkel = nacht and p["nacht"].get("art") == "dunkel"
        return not nacht or dunkel, min(p["helligkeit"], p["nacht"].get("helligkeit", 1)) if dunkel else p["helligkeit"]

    async def _ausgeben(self, t, uhr):
        p = self.d["pixoo"]
        if p["ip"] != self.pixoo.ip:
            self.pixoo.setze_ip(p["ip"])
            self.vergessen()
            self.pause_bis = 0
        if not p["ip"]:
            self.verbunden, self.fehler = False, ""
            return
        if uhr < self.pause_bis:
            return
        try:
            if self.d["pause"]:
                self.live = None
                if not self.war_pause:
                    if self.schirm_an is False:
                        await self.pixoo.anzeige(True)
                    await self.pixoo.uhr_kanal()
                    self.war_pause = True
                    self.vergessen()
                    self.verbunden, self.fehler = True, ""
                return
            self.war_pause = False
            an, hell = self._licht(t)
            if not an:
                self.live = None
            if an != self.schirm_an:
                await self.pixoo.anzeige(an)
                self.schirm_an = an
            if self.hell != hell:
                await self.pixoo.helligkeit(hell)
                self.hell = hell
            roh = self.bild.tobytes()
            neu = (self.art, b"" if self.art[0] == "divoom" else roh)
            # Jede Minute auffrischen, falls der Pixoo neu gestartet oder umgeschaltet wurde.
            # Bewegte und Divoom-Bilder seltener, weil sie dabei sichtbar neu laden.
            if an and self.art[0] == "medium" and self._live_noetig(neu, p):
                await self._live_bild(neu, uhr)
                self.verbunden, self.fehler = True, ""
                return
            self.live = None
            alle = 60 if self.art[0] != "divoom" and self.bild.height == 64 else 600
            if an and (neu != self.gesendet or uhr - self.gesendet_um > alle):
                wechsel = neu != self.gesendet
                if self.art[0] == "divoom":
                    await self.pixoo.divoom(self.art[1])
                else:
                    n = 64 * 64 * 3
                    await self.pixoo.animation([roh[i:i + n] for i in range(0, len(roh), n)], self.tempo or 1000)
                fertig = time.monotonic()
                if wechsel:
                    self._neu_da()
                self.ladezeit = {"was": self.art[1] if len(self.art) > 1 else "", "bilder": self.bild.height // 64,
                                 "sekunden": round(fertig - uhr, 2)}
                if wechsel:
                    self.bis += fertig - uhr  # Ladezeit eines GIFs geht nicht von der Anzeigedauer ab
                self.gesendet, self.gesendet_um = neu, fertig
            self.verbunden, self.fehler = True, ""
        except PixooFehler as e:
            self.verbunden, self.fehler = False, str(e)
            self.vergessen()
            self.pause_bis = time.monotonic() + 10

    def _live_noetig(self, neu, p) -> bool:
        """Lohnt es sich, die Animation Bild fuer Bild zu zeigen, statt sie erst ganz zu laden?"""
        # Symbole immer scharf und ohne Ladezeit, egal was fuer GIFs eingestellt ist
        modus, n = "sofort" if self.art[1] == "symbol" else p.get("animation", "sofort"), self.bild.height // 64
        if n < 2 or modus == "fluessig":
            return False
        if self.live and self.live["was"] == neu and self.live["modus"] == modus:
            return True
        m = 64 * 64 * 3
        bilder = [neu[1][i:i + m] for i in range(0, len(neu[1]), m)]
        if n * {64: 0.3, 32: 0.1, 16: 0.02}[verkleinern(bilder)[0]] < 1:
            return False
        if modus == "grob":  # halbe Aufloesung: gut dreimal so viele Bilder pro Sekunde
            bilder = [Image.frombytes("RGB", (64, 64), b).resize((32, 32), Image.Resampling.BOX)
                      .resize((64, 64), Image.Resampling.NEAREST).tobytes() for b in bilder]
        self.live = {"was": neu, "modus": modus, "bilder": bilder, "start": time.monotonic(), "nr": -1, "dauer": 0.3}
        self.pixoo.zaehler = 0  # am Anfang zuruecksetzen, damit es mittendrin nicht noetig ist
        return True

    async def _live_bild(self, neu, uhr):
        l, tempo = self.live, (self.tempo or 100) / 1000
        # Immer in Originalgeschwindigkeit. Kommt der Pixoo nicht mit, fallen Einzelbilder aus.
        nr = int((time.monotonic() - l["start"]) / tempo) % len(l["bilder"])
        if nr == l["nr"]:
            return
        a = time.monotonic()
        await self.pixoo.animation([l["bilder"][nr]], 1000, 90)
        dauer = time.monotonic() - a
        if l["nr"] < 0:
            self._neu_da()
            l["start"] = time.monotonic()
            self.ladezeit = {"was": self.art[1], "bilder": 1, "sekunden": round(dauer, 2)}
        else:
            l["dauer"] = 0.8 * l["dauer"] + 0.2 * dauer
            self.ladezeit["live"] = round(l["dauer"], 2)
        l["nr"] = nr
        self.gesendet, self.gesendet_um = neu, time.monotonic()

    def _neu_da(self):
        """Ein neues Bild ist auf dem Geraet: fuer den Abgleich beider Bildschirme merken"""
        if self.beide and self.beide.da:
            self.beide.ist_da(self)

    def vergessen(self):
        """Nichts mehr ueber den Zustand des Geraets annehmen, alles neu senden."""
        self.gesendet = self.schirm_an = self.hell = self.live = None

    async def _runde(self):
        try:
            await self.schritt()
        except Exception:
            log.exception("Fehler in der Diashow")
            await asyncio.sleep(3)

    async def schleife(self):
        while True:
            await self._runde()
            await asyncio.sleep(0.03 if self.live else 0.1 if self.beide and self.beide.wartet else 0.5)
