"""Neue Versionen von GitHub holen. Eingebaut werden sie von start.py."""
import asyncio, io, json, os, re, shutil, signal, sys, tarfile, time
from pathlib import Path
import httpx

REPO = "Devin-Schlichting/pixoo-board"
WURZEL = Path(__file__).resolve().parent.parent
PROGRAMM = Path(os.environ.get("DATEN", "/data")) / "programm"
MAX_PAKET, MAX_ENTPACKT = 20 * 1024 * 1024, 60 * 1024 * 1024
KOPF = {"User-Agent": "pixoo-board", "Accept": "application/vnd.github+json"}


class UpdateFehler(Exception):
    pass


def nummer(text: str) -> tuple:
    t = text.strip()
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", t):
        raise UpdateFehler("Auf GitHub liegt keine gültige Version")
    return tuple(int(x) for x in t.split("."))


VERSION = (WURZEL / "app" / "VERSION").read_text().strip()
_stand = {"um": 0.0, "neu": None}
_schloss = asyncio.Lock()


def _kaputt() -> list:
    try:
        return json.loads((PROGRAMM / "kaputt.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []


def meldung() -> str:
    try:
        return json.loads((PROGRAMM / "meldung.json").read_text("utf-8"))
    except (OSError, ValueError):
        return ""


async def pruefen(frisch: bool = False) -> dict:
    """Gibt es auf GitHub eine neuere Version? Die Antwort gilt eine Stunde, der Knopf fragt sofort."""
    if time.time() - _stand["um"] > (10 if frisch else 3600):
        try:
            async with httpx.AsyncClient(timeout=20, headers=KOPF, follow_redirects=True) as c:
                r = await c.get(f"https://api.github.com/repos/{REPO}/commits/main")
                r.raise_for_status()
                sha, text = r.json()["sha"], r.json()["commit"]["message"]
                if not re.fullmatch(r"[0-9a-f]{40}", sha):
                    raise ValueError(sha)
                r = await c.get(f"https://raw.githubusercontent.com/{REPO}/{sha}/app/VERSION")
                r.raise_for_status()
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise UpdateFehler("GitHub ist gerade nicht erreichbar. Versuch es später noch mal.") from e
        n = nummer(r.text)
        _stand.update(um=time.time(), neu={"version": r.text.strip(), "sha": sha, "text": text.strip()[:1000]} if n > nummer(VERSION) else None)
    neu = _stand["neu"]
    return {"version": VERSION, "neu": neu and {"version": neu["version"], "text": neu["text"]},
            "moeglich": bool(os.environ.get("BOARD_START")), "meldung": meldung()}


def entpacken(roh: bytes, ziel: Path):
    """Nur app/ und requirements.txt uebernehmen, nichts ausserhalb des Zielordners."""
    summe = 0
    with tarfile.open(fileobj=io.BytesIO(roh), mode="r:gz") as t:
        for m in t:
            teile = m.name.split("/")[1:]  # erster Teil ist der Ordnername von GitHub
            if not m.isfile() or not teile or ".." in teile or not (teile[0] == "app" or teile == ["requirements.txt"]):
                continue
            summe += m.size
            if summe > MAX_ENTPACKT:
                raise UpdateFehler("Das Update ist unerwartet groß")
            datei = ziel.joinpath(*teile)
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(t.extractfile(m).read())


async def _lauf(*befehl) -> bool:
    p = await asyncio.create_subprocess_exec(*befehl, stdout=asyncio.subprocess.DEVNULL)
    try:
        return await asyncio.wait_for(p.wait(), 600) == 0
    except asyncio.TimeoutError:
        p.kill()
        return False


async def einspielen():
    if not os.environ.get("BOARD_START"):
        raise UpdateFehler("Das geht nur im Docker-Container")
    if _schloss.locked():
        raise UpdateFehler("Das Update läuft schon")
    async with _schloss:
        await pruefen(True)
        neu = _stand["neu"]
        if not neu:
            raise UpdateFehler("Du hast schon die neueste Version")
        name = f"{neu['version']}-{neu['sha'][:12]}"
        tmp, ziel = PROGRAMM / f".{name}", PROGRAMM / name
        try:
            async with httpx.AsyncClient(timeout=60, headers=KOPF, follow_redirects=True) as c:
                async with c.stream("GET", f"https://codeload.github.com/{REPO}/tar.gz/{neu['sha']}") as r:
                    r.raise_for_status()
                    roh = b""
                    async for teil in r.aiter_bytes():
                        roh += teil
                        if len(roh) > MAX_PAKET:
                            raise UpdateFehler("Das Update ist unerwartet groß")
            shutil.rmtree(tmp, ignore_errors=True)
            await asyncio.to_thread(entpacken, roh, tmp)
            if (tmp / "app" / "VERSION").read_text().strip() != neu["version"] or not (tmp / "app" / "main.py").exists():
                raise UpdateFehler("Das Update ist unvollständig")
            if not await _lauf(sys.executable, "-m", "compileall", "-q", str(tmp / "app")):
                raise UpdateFehler("Das Update ist fehlerhaft und wurde nicht eingebaut")
            basis = Path(os.environ.get("BOARD_BASIS", "/srv")) / "requirements.txt"
            if (tmp / "requirements.txt").read_text() != (basis.read_text() if basis.exists() else ""):
                if not await _lauf(sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", "--only-binary=:all:",
                                   "--target", str(tmp / "pakete"), "-r", str(tmp / "requirements.txt")):
                    raise UpdateFehler("Neue Pakete ließen sich nicht installieren")
            shutil.rmtree(ziel, ignore_errors=True)
            os.replace(tmp, ziel)
        except UpdateFehler:
            raise
        except (httpx.HTTPError, OSError, tarfile.TarError) as e:
            raise UpdateFehler("Das Update ließ sich nicht laden. Das Board läuft unverändert weiter.") from e
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        # Behalten: die neue und die laufende Version
        for o in PROGRAMM.iterdir():
            if o.is_dir() and o not in (ziel, WURZEL):
                shutil.rmtree(o, ignore_errors=True)
        (PROGRAMM / "kaputt.json").write_text(json.dumps([k for k in _kaputt() if k != name]), "utf-8")
        (PROGRAMM / "meldung.json").unlink(missing_ok=True)
        (PROGRAMM / "neustart").touch()
        asyncio.get_running_loop().call_later(1, os.kill, os.getpid(), signal.SIGTERM)
