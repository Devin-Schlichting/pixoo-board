"""Einstellungen: eine JSON-Datei im Datenordner."""
import copy, json, os, tempfile, time, uuid
from pathlib import Path


def neue_id() -> str:
    return uuid.uuid4().hex[:10]


BRAKE = {"name": "Brake (Unterweser)", "lat": 53.33, "lon": 8.48}


def standard() -> dict:
    return {
        "pixoo": {"ip": "", "helligkeit": 60, "animation": "sofort", "nacht": {"aktiv": False, "von": "23:00", "bis": "06:30"}},
        "pause": False,
        "popup": {"aktiv": True, "dauer": 30},
        "warnung": {"popup": "schwer"},
        "warn_gezeigt": [],
        "folien": [
            {"id": neue_id(), "typ": "wetter", "aktiv": True, "dauer": 10,
             "ansicht": "jetzt", "ort": dict(BRAKE), "leer_ueberspringen": False},
            {"id": neue_id(), "typ": "kalender", "aktiv": True, "dauer": 10,
             "ansicht": "zwei", "ort": None, "leer_ueberspringen": False},
            {"id": neue_id(), "typ": "erinnerungen", "aktiv": True, "dauer": 10,
             "ansicht": "zwei", "ort": None, "leer_ueberspringen": True},
            {"id": neue_id(), "typ": "uhr", "aktiv": True, "dauer": 10,
             "ansicht": "", "ort": None, "leer_ueberspringen": False},
        ],
        "kalender": [],
        "erinnerungen": [],
        "medien": [],
        "divoom": None,
    }


class Speicher:
    def __init__(self, ordner: str):
        self.pfad = Path(ordner) / "einstellungen.json"
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        self.daten = standard()
        self.stand = int(time.time() * 1000)  # damit offene Seiten Aenderungen anderer Geraete merken
        if self.pfad.exists():
            # Kaputte Datei nicht still ueberschreiben: dann lieber mit Fehler stehen bleiben.
            self.daten.update(json.loads(self.pfad.read_text("utf-8")))
            # Reste der entfernten Bestell-Folie samt geheimem Link loeschen
            if "bestellung" in self.daten or any(f["typ"] == "bestellung" for f in self.daten["folien"]):
                self.daten.pop("bestellung", None)
                self.daten["folien"] = [f for f in self.daten["folien"] if f["typ"] != "bestellung"]
                self.sichern()
        else:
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

    def oeffentlich(self) -> dict:
        """Kopie fuer die Weboberflaeche, ohne Passwoerter und ohne geheime Kalender-Links."""
        d = copy.deepcopy(self.daten)
        d["stand"] = self.stand
        d.pop("warn_gezeigt", None)
        d["divoom"] = {"benutzer": d["divoom"]["benutzer"]} if d["divoom"] else None
        for k in d["kalender"]:
            k.pop("passwort", None)
            if k["typ"] == "ics":
                k.pop("url", None)
        return d
