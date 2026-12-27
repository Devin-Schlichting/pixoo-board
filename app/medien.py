"""Eigene Bilder und GIFs: auf 64x64 bringen und im Datenordner ablegen."""
import io, itertools, warnings
from pathlib import Path
from PIL import Image, ImageOps
from .speicher import neue_id

MAX_BYTES, MAX_PIXEL, MAX_GELESEN = 20 * 1024 * 1024, 50_000_000, 600
MAX_BILDER = 40  # laengere GIFs koennen den Pixoo zum Absturz bringen
FORMATE = ("GIF", "PNG", "JPEG", "WEBP")


class MedienFehler(Exception):
    pass


def _klein(b: Image.Image, ganz: bool) -> Image.Image:
    b = b.convert("RGBA")
    # Pixelgrafik hart skalieren, Fotos weich
    art = Image.Resampling.NEAREST if max(b.size) <= 128 else Image.Resampling.LANCZOS
    b = ImageOps.contain(b, (64, 64), art) if ganz else ImageOps.fit(b, (64, 64), art)
    aus = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    aus.alpha_composite(b, ((64 - b.width) // 2, (64 - b.height) // 2))
    return aus.convert("RGB")


def lesen(roh: bytes, ganz: bool) -> tuple[list, int]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        b = Image.open(io.BytesIO(roh), formats=FORMATE)
    if b.width * b.height > MAX_PIXEL:
        raise MedienFehler("Das Bild ist zu groß")
    if getattr(b, "n_frames", 1) == 1:
        return [_klein(ImageOps.exif_transpose(b), ganz)], 1000
    bilder, dauern = [], []
    for i in range(min(b.n_frames, MAX_GELESEN)):
        b.seek(i)
        bilder.append(_klein(b, ganz))
        d = b.info.get("duration") or 100
        dauern.append(100 if d < 20 else d)  # wie im Browser
    gesamt = sum(dauern)
    # So viele Schritte, dass auch das kuerzeste Einzelbild vorkommt
    n = min(MAX_BILDER, max(len(bilder), round(gesamt / min(dauern))))
    # Gleichmaessig ueber die Zeit abtasten, weil der Pixoo nur ein Tempo kennt
    enden = list(itertools.accumulate(dauern))
    if len(set(dauern)) > 1 or len(bilder) > n:
        aus, j = [], 0
        for k in range(n):
            t = (k + 0.5) * gesamt / n
            while enden[j] < t:
                j += 1
            aus.append(bilder[j])
        bilder = aus
    return bilder, max(30, round(gesamt / len(bilder)))


class Medien:
    def __init__(self, ordner: str):
        self.ordner = Path(ordner) / "bilder"
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.puffer = {}
        for art in ("breit", "hoch"):     # Reste der Leinwand aus 1.8
            for p in self.ordner.glob(f"*-{art}.png"):
                p.unlink(missing_ok=True)

    def neu(self, name: str, roh: bytes, ganz: bool) -> dict:
        try:
            bilder, tempo = lesen(roh, ganz)
        except MedienFehler:
            raise
        except Exception as e:
            raise MedienFehler("Das ist kein Bild, das ich öffnen kann. Es gehen GIF, PNG, JPG und WebP.") from e
        m = {"id": neue_id(), "name": name[:60] or "Bild", "anzahl": len(bilder), "tempo": tempo}
        streifen = Image.new("RGB", (64, 64 * len(bilder)))
        for i, b in enumerate(bilder):
            streifen.paste(b, (0, 64 * i))
        streifen.save(self.ordner / f"{m['id']}.png")
        bilder[0].save(self.ordner / f"{m['id']}.gif", save_all=True, append_images=bilder[1:], duration=tempo, loop=0)
        return m

    def streifen(self, mid: str) -> Image.Image:
        if mid not in self.puffer:
            if len(self.puffer) > 20:
                self.puffer.clear()
            with Image.open(self.ordner / f"{mid}.png") as b:
                self.puffer[mid] = b.convert("RGB")
        return self.puffer[mid]

    def weg(self, mid: str):
        self.puffer.pop(mid, None)
        for e in ("png", "gif"):
            (self.ordner / f"{mid}.{e}").unlink(missing_ok=True)
