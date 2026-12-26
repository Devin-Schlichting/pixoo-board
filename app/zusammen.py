"""Eine Diashow fuer beide Bildschirme: dasselbe auf beiden oder ein grosses Bild ueber beide."""
import asyncio, time
from PIL import Image
from . import breit, pegel
from .schau import WETTER_MAX_ALT, Schau, jetzt

VORLAUF = 0.9 # so lange braucht der Divoom selbst fuer ein neues Bild, deshalb faengt er frueher an
KLEIN = 12000 # bis zu so vielen Bytes laden beide gleichzeitig los
GEDULD = 12   # so lange wartet der Divoom hoechstens, bis das Bild per Bluetooth beim anderen ist


class Zusammen(Schau):
    def __init__(self, eins: Schau, zwei: Schau):
        super().__init__(eins.sp, eins)
        self.eins, self.zwei = eins, zwei
        self.alt = None       # was der erste noch zeigt, bis der zweite so weit ist
        self.wartet = 0.0     # seit wann
        self.neue_folie = False
        self.frisch = True    # gerade erst eingeschaltet

    @property
    def d(self):
        return self.sp.sicht(3)

    @property
    def modus(self) -> str:
        return self.sp.zusammen()

    @property
    def da(self) -> bool:
        return self.modus != "getrennt"

    @property
    def leinwand(self) -> bool:
        return self.modus == "leinwand"

    @property
    def anordnung(self) -> str:
        return self.sp.daten["zusammen"]["anordnung"]

    @property
    def hoch(self) -> bool:
        return self.anordnung in ("oben", "unten")

    # ---------- Folien ----------
    def _ohne_folie(self, t):
        return [breit.uhr(t)] if self.leinwand else super()._ohne_folie(t)

    def bauen(self, f: dict) -> tuple[list, bool]:
        if not self.leinwand:
            return super().bauen(f)
        t, typ = jetzt(), f["typ"]
        if typ == "uhr":
            return [breit.uhr(t)], False
        if typ == "wetter" and f["ort"]:
            e = self.wetter.get((f["ort"]["lat"], f["ort"]["lon"]))
            if e and e["daten"] and time.time() - e["um"] < WETTER_MAX_ALT:
                name = f["ort"]["name"] if f.get("ort_zeigen", True) else ""
                return self._bewegt(f["id"], ("breit", e["um"], name, f["ansicht"], t.date()),
                                    lambda **p: [breit.wetter(e["daten"], name, f["ansicht"], t.date(), **p)]), False
        if typ == "pegel":
            e = self.pegel.get(f["ansicht"])
            if e and e["daten"] and time.time() - e["um"] < WETTER_MAX_ALT:
                return self._bewegt(f["id"], ("breit", self.hoch, e["um"], t.replace(second=0, microsecond=0)),
                                    lambda **p: [breit.pegel(e["daten"], pegel.PEGEL[f["ansicht"]]["name"], t, self.hoch, **p)]), False
        if typ == "kalender" and self.d["kalender"] and not self._laedt(f):
            teile = {"zwei": ("heute", "morgen"), "woche": ("woche", "heute")}.get(f["ansicht"], (f["ansicht"],))
            fertig = [super(Zusammen, self).bauen({**f, "ansicht": a, "id": f["id"] + a}) for a in teile]
            return breit.seiten([s for s, _ in fertig], self._tage(teile[0], t.date())[0]), all(leer for _, leer in fertig)
        seiten, leer = super().bauen(f)
        if typ == "bild" and f.get("ueber_beide") and (m := self.medium(f)):
            return [self.medien.streifen(m["id"], "hoch" if self.hoch else "breit")], leer
        if typ == "divoom" and f.get("ueber_beide") and f["ansicht"].startswith("datei:") and self.vorschau.fertig(f["ansicht"][6:]):
            return [breit.strecken(seiten[0], self.hoch)], leer
        if typ == "warnung" and len(seiten) > 1:
            return [breit.paar(seiten[i], seiten[min(i + 1, len(seiten) - 1)]) for i in range(0, len(seiten), 2)], leer
        return [breit.paar(s, s) for s in seiten], leer

    # ---------- Ablauf ----------
    async def schritt(self):
        t, uhr = jetzt(), time.monotonic()
        if self.wartet and (self.zwei.angekommen(self.version) or self.zwei.gleich_da(self.version, VORLAUF, KLEIN) or uhr - self.wartet > GEDULD):
            if self.neue_folie:
                self.bis += uhr - self.wartet   # Uebertragung geht nicht von der Anzeigedauer ab
            self.wartet = 0.0
        vorher = (self.folie_id, self.seite)
        neu, art, tempo = self._aus_folien(t, 0 if self.wartet else uhr)
        if art[0] == "divoom":     # Bild ist noch nicht geladen, solange der Name
            art = ("bild",)
        if art != self.art or neu.size != self.bild.size or neu.tobytes() != self.bild.tobytes():
            if not self.wartet:
                self.alt = None if self.frisch else (self.bild, self.art, self.tempo)
                self.neue_folie = vorher != (self.folie_id, self.seite)
            self.bild, self.art, self.tempo = neu, art, tempo
            self.version += 1
            self.wartet = self.wartet or uhr
        self.frisch = False
        self.verbunden = self.eins.verbunden and self.zwei.verbunden

    def teil(self, wer: Schau) -> tuple:
        """Was ein Bildschirm gerade zeigen soll"""
        b, art, tempo = self.bild, self.art, self.tempo
        if wer is self.zwei:
            wer.uebernommen = self.version
        elif self.wartet and self.alt:
            b, art, tempo = self.alt
        if b.width > 64:
            erster = (wer is self.eins) == (self.anordnung in ("rechts", "unten"))
            b = b.crop((0, 0, 64, b.height) if erster else (64, 0, 128, b.height))
        return b, art, tempo

    def ansicht(self, b: Image.Image) -> Image.Image:
        """Fuer die Website so hinlegen, wie die Bildschirme stehen"""
        if b.width == 64 or not self.hoch:
            return b
        b = b.crop((0, 0, 128, 64))
        aus = Image.new("RGB", (64, 128))
        aus.paste(b.crop((0, 0, 64, 64)), (0, 0))
        aus.paste(b.crop((64, 0, 128, 64)), (0, 64))
        return aus

    async def _runde(self):
        if self.da:
            await super()._runde()
        else:
            self.wartet, self.frisch, self.folie_id = 0.0, True, None

    async def schleife(self):
        while True:
            await self._runde()
            await asyncio.sleep(0.05 if self.wartet else 0.5)
