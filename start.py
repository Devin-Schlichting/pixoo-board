"""Startet das Board im Container und tauscht nach einem Update das Programm aus.

Das Update legt die neue Version nach DATEN/programm/<name> und beendet das Board. Hier wird sie
gestartet und geprueft. Kommt sie nicht hoch, laeuft wieder die Version davor.
"""
import json, os, signal, subprocess, sys, time, urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
PROGRAMM = Path(os.environ.get("DATEN", "/data")) / "programm"
PORT = os.environ.get("BOARD_PORT", "8064")
WARTEN = int(os.environ.get("START_WARTEN", "60"))
kind = None


def nummer(ordner: Path) -> tuple:
    try:
        return tuple(int(x) for x in (ordner / "app" / "VERSION").read_text().strip().split("."))
    except (OSError, ValueError):
        return ()


def lies(name: str):
    try:
        return json.loads((PROGRAMM / name).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def schreibe(name: str, wert):
    PROGRAMM.mkdir(parents=True, exist_ok=True)
    neu = PROGRAMM / (name + ".neu")
    neu.write_text(json.dumps(wert, ensure_ascii=False), "utf-8")
    os.replace(neu, PROGRAMM / name)


def auswahl() -> list[Path]:
    """Versionen in der Reihenfolge, in der sie versucht werden. Die aus dem Docker-Image geht immer."""
    kaputt, liste = lies("kaputt.json") or [], []
    if PROGRAMM.is_dir():
        for o in PROGRAMM.iterdir():
            if o.is_dir() and not o.name.startswith(".") and o.name not in kaputt and nummer(o) > nummer(HIER):
                liste.append(o)
    return sorted(liste, key=nummer, reverse=True) + [HIER]


def starte(ordner: Path) -> subprocess.Popen:
    pfad = [str(ordner / "pakete")] if (ordner / "pakete").is_dir() else []
    umgebung = {**os.environ, "BOARD_START": "1", "PYTHONPATH": os.pathsep.join(pfad)}
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", PORT,
                             "--no-access-log", "--timeout-graceful-shutdown", "3"], cwd=ordner, env=umgebung)


def laeuft(p: subprocess.Popen) -> bool:
    ende = time.monotonic() + WARTEN
    while time.monotonic() < ende and p.poll() is None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/status", timeout=3) as r:
                if r.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def beenden(*_):
    if kind and kind.poll() is None:
        kind.terminate()
        try:
            kind.wait(8)
        except subprocess.TimeoutExpired:
            kind.kill()
    sys.exit(0)


def main():
    global kind
    signal.signal(signal.SIGTERM, beenden)
    signal.signal(signal.SIGINT, beenden)
    while True:
        (PROGRAMM / "neustart").unlink(missing_ok=True)
        ordner = auswahl()[0]
        print(f"Pixoo-Board {'.'.join(map(str, nummer(ordner)))} startet", flush=True)
        kind = starte(ordner)
        if ordner != HIER and not laeuft(kind):
            print("Diese Version startet nicht, nehme die davor", flush=True)
            kind.kill()
            kind.wait()
            schreibe("kaputt.json", (lies("kaputt.json") or []) + [ordner.name])
            schreibe("meldung.json", f"Version {'.'.join(map(str, nummer(ordner)))} ist nicht gestartet. Das Board läuft mit der Version davor weiter.")
            continue
        code = kind.wait()
        if not (PROGRAMM / "neustart").exists():
            sys.exit(code or 1)  # Docker startet den Container dann neu


if __name__ == "__main__":
    main()
