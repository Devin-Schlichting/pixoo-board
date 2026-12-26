"""Letzte Lieferando-Bestellung ueber ein kleines Skript im Google-Konto (static/lieferando-skript.txt).
Das Skript liest die Bestellmail und gibt nur Restaurant und Uhrzeit weiter."""
import html, re
import httpx

LINK = re.compile(r"^https://script\.google\.com/macros/s/[A-Za-z0-9_-]{20,200}/exec$")
DAUER = 90 * 60   # so lange bleibt die Folie zu sehen
MAX = 64 * 1024


class BestellFehler(Exception):
    pass


async def laden(link: str) -> dict | None:
    if not LINK.match(link):
        raise BestellFehler("Das ist nicht der Link zur Web-App. Er endet auf /exec.")
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
            r = await c.get(link)
    except httpx.HTTPError as e:
        raise BestellFehler("Google ist gerade nicht erreichbar") from e
    try:
        if r.status_code != 200 or len(r.content) > MAX:
            raise ValueError(r.status_code)
        d = r.json()
        if d["pixoo"] != 1:
            raise ValueError("fremde Antwort")
        b = d["bestellung"]
        return {"zeit": float(b["zeit"]) / 1000, "restaurant": " ".join(html.unescape(str(b["restaurant"])).split())[:60]} if b else None
    except (ValueError, KeyError, TypeError) as e:
        raise BestellFehler("Das Google-Skript antwortet nicht richtig. Prüfe, ob bei „Zugriff“ wirklich „Jeder“ steht.") from e


def aktiv(b: dict | None, jetzt: float) -> bool:
    return bool(b) and -300 <= jetzt - b["zeit"] < DAUER
