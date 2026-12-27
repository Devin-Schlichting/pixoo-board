"""Einstellungen: eine JSON-Datei im Datenordner."""
import copy, json, os, tempfile, time, uuid
from pathlib import Path


def neue_id() -> str:
    return uuid.uuid4().hex[:10]


BRAKE = {"name": "Brake (Unterweser)", "lat": 53.33, "lon": 8.48}


def nur_pixoo(f: dict) -> bool:
    """Zifferblaetter und Zufallsbilder stellt der Pixoo selbst zusammen."""
    return f["typ"] == "divoom" and not f["ansicht"].startswith("datei:")


def warnwahl(unwetter: bool, leicht: bool, flut: bool) -> dict:
    """Welche Meldungen gross erscheinen. "popup" steht nur noch fuer Versionen bis 1.6 dabei,
    falls das Board nach einem Update zurueckfaellt."""
    return {"unwetter": unwetter, "leicht": leicht, "flut": flut, "popup": "alle" if leicht else "schwer" if unwetter or flut else "aus"}


def standard() -> dict:
    return {
        "pixoo": {"ip": "", "helligkeit": 60, "animation": "sofort", "nacht": {"aktiv": False, "von": "23:00", "bis": "06:30"}},
        "pause": False,
        "popup": {"aktiv": True, "dauer": 30},
        "warnung": warnwahl(True, False, False),
        "ort": {**BRAKE, "hoehe": 0},
        "warn_gezeigt": [],
        "folien": [
            {"id": neue_id(), "typ": "wetter", "aktiv": True, "dauer": 10,
             "ansicht": "jetzt", "ort": dict(BRAKE), "leer_ueberspringen": False},
            {"id": neue_id(), "typ": "kalender", "aktiv": True, "dauer": 10,
             "ansicht": "zwei", "ort": None, "leer_ueberspringen": False},
            {"id": neue_id(), "typ": "uhr", "aktiv": True, "dauer": 10,
             "ansicht": "", "ort": None, "leer_ueberspringen": False},
        ],
        "kalender": [],
        "medien": [],
        "divoom": None,
        # Beide Bildschirme gemeinsam. anordnung: wo der zweite steht, vom ersten aus gesehen
        "zusammen": {"modus": "getrennt", "anordnung": "rechts", "folien": None},
        "zwei": None,          # zweiter Bildschirm, entsteht, sobald sich sein ESP32 meldet
    }


class Beide:
    """Einstellungen, solange beide Bildschirme zusammen laufen: eine gemeinsame Diashow,
    alles andere wie beim ersten."""

    def __init__(self, daten: dict):
        self.daten = daten

    def __getitem__(self, k):
        return self.daten["zusammen"]["folien"] or [] if k == "folien" else self.daten[k]

    def __setitem__(self, k, wert):
        (self.daten["zusammen"] if k == "folien" else self.daten)[k] = wert


class Sicht:
    """Einstellungen des zweiten Bildschirms: Folien, Helligkeit usw. sind seine eigenen,
    Kalender und Bilder gehoeren beiden."""
    EIGEN = ("pixoo", "pause", "popup", "warnung", "warn_gezeigt", "folien")

    def __init__(self, daten: dict):
        self.daten = daten

    def _wo(self, k):
        return self.daten["zwei"] if k in self.EIGEN else self.daten

    def __getitem__(self, k):
        return self._wo(k)[k]

    def __setitem__(self, k, wert):
        self._wo(k)[k] = wert


class Speicher:
    def __init__(self, ordner: str):
        self.pfad = Path(ordner) / "einstellungen.json"
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        self.daten = standard()
        self.stand = int(time.time() * 1000)  # damit offene Seiten Aenderungen anderer Geraete merken
        if self.pfad.exists():
            # Kaputte Datei nicht still ueberschreiben: dann lieber mit Fehler stehen bleiben.
            self.gelesen = json.loads(self.pfad.read_text("utf-8"))
            self.daten.update(self.gelesen)
            self._umstellen()
            # Reste der entfernten Bestell-Folie samt geheimem Link loeschen
            if "bestellung" in self.daten or any(f["typ"] == "bestellung" for f in self.daten["folien"]):
                self.daten.pop("bestellung", None)
                self.daten["folien"] = [f for f in self.daten["folien"] if f["typ"] != "bestellung"]
                self.sichern()
        else:
            self.sichern()

    def _umstellen(self):
        """Einstellungen aus Versionen bis 1.6 uebernehmen."""
        neu = False
        for d in (self.daten, self.daten["zwei"]):
            if not d:
                continue
            if any(f["typ"] == "erinnerungen" for f in d["folien"]):   # Erinnerungen gibt es nicht mehr
                d["folien"], neu = [f for f in d["folien"] if f["typ"] != "erinnerungen"], True
            if "unwetter" not in d["warnung"]:
                ab, hat = d["warnung"]["popup"], {f["typ"] for f in d["folien"] if f["aktiv"]}
                d["warnung"] = warnwahl(ab != "aus" and "warnung" in hat, ab == "alle" and "warnung" in hat, ab != "aus" and "pegel" in hat)
                neu = True
        if "ort" not in self.gelesen:
            orte = [f["ort"] for f in self.daten["folien"] if f["typ"] in ("wetter", "warnung") and f["ort"]]
            self.daten["ort"], neu = dict(orte[0]) if orte else self.daten["ort"], True
        if neu:
            self.sichern()

    def sichern(self):
        # mkstemp legt die Datei mit Rechten 600 an (darin steht das App-Passwort)
        fd, tmp = tempfile.mkstemp(dir=self.pfad.parent, prefix=".einst")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.daten, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.pfad)
        self.stand += 1

    def zwei_anlegen(self):
        """Der zweite Bildschirm startet mit denselben Folien wie der erste."""
        d = self.daten
        d["zwei"] = {"pixoo": {**copy.deepcopy(d["pixoo"]), "ip": "", "name": ""}, "pause": False, "popup": dict(d["popup"]),
                     "warnung": dict(d["warnung"]), "warn_gezeigt": list(d["warn_gezeigt"]),
                     "folien": [{**copy.deepcopy(f), "id": neue_id()} for f in d["folien"] if not nur_pixoo(f)]}
        self.sichern()

    def sicht(self, nr: int):
        return {2: Sicht, 3: Beide}[nr](self.daten) if nr > 1 else self.daten

    def zusammen(self) -> str:
        """getrennt, gleich oder leinwand"""
        return self.daten["zusammen"]["modus"] if self.daten["zwei"] else "getrennt"

    def alle_folien(self):
        """Die Stellen, an denen Folienlisten liegen"""
        return [wo for wo in (self.daten, self.daten["zwei"], self.daten["zusammen"]) if wo and wo["folien"] is not None]

    def oeffentlich(self, nr: int = 1) -> dict:
        """Kopie fuer die Weboberflaeche, ohne Passwoerter und ohne geheime Kalender-Links."""
        d = copy.deepcopy(self.daten)
        d["schirm"], d["schirme"] = nr, [d["pixoo"].get("name", "")] + ([d["zwei"]["pixoo"].get("name", "")] if d["zwei"] else [])
        if nr == 2:
            d.update(d["zwei"])
        d.pop("zwei", None)
        z = d["zusammen"]
        if nr == 3:
            d["folien"] = z["folien"] or []
        d["zusammen"] = {"modus": self.zusammen(), "anordnung": z["anordnung"]}
        d["stand"] = self.stand
        for k in ("warn_gezeigt", "erinnerungen", "popup", "hafen"):
            d.pop(k, None)
        d["divoom"] = {"benutzer": d["divoom"]["benutzer"]} if d["divoom"] else None
        for k in d["kalender"]:
            k.pop("passwort", None)
            if k["typ"] == "ics":
                k.pop("url", None)
        return d
