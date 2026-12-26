"""Richtet den ESP32-S3 fuer den zweiten Bildschirm ein. Wird von START.bat aufgerufen."""
import getpass, json, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
FIRMWARE = "ESP32_GENERIC_S3-20260824-v1.29.0.bin"
URL = "https://micropython.org/resources/firmware/" + FIRMWARE
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def lauf(*a):
    return subprocess.run([sys.executable, "-m", *a]).returncode == 0


def ende(text):
    print("\n" + text)
    sys.exit(1)


BEKANNT = {0x303A: "Espressif", 0x10C4: "CP210x", 0x1A86: "CH34x", 0x0403: "FTDI"}


def windows_sicht():
    """USB-Geräte, die Windows sieht: (Name, VID, Fehlernummer). Fehler 28 = Treiber fehlt."""
    befehl = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_PnPEntity | "
              "Where-Object { $_.DeviceID -like 'USB*VID_*' } | ForEach-Object { \"$($_.ConfigManagerErrorCode)|$($_.DeviceID)|$($_.Name)\" }")
    try:
        roh = subprocess.run(["powershell", "-NoProfile", "-Command", befehl], capture_output=True, timeout=40).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    erg = []
    for z in roh.splitlines():
        t = z.strip().split("|", 2)
        if len(t) == 3 and "VID_" in t[1].upper():
            vid = t[1].upper().split("VID_")[1][:4]
            try:
                erg.append((t[2] or "Unbekanntes Gerät", int(vid, 16), int(t[0] or 0)))
            except ValueError:
                pass
    return erg


def diagnose(ports):
    alle = windows_sicht()
    esp = [g for g in alle if g[1] in BEKANNT]
    print("\n----- WAS DER PC SIEHT -----")
    for p in ports:
        print(f"  Anschluss {p.device}: {p.description}")
    for name, vid, fehler in alle:
        if vid in BEKANNT or fehler:
            print(f"  USB-Gerät: {name} (Kennung {vid:04X}, Fehler {fehler})")
    if not ports and not esp:
        print("  nichts, was nach einem ESP32 aussieht")
    print("----------------------------")
    if any(v == 0x10C4 and f for _, v, f in esp):
        print("Der ESP32 ist da, aber der Treiber CP210x fehlt. Einfachste Lösung: die ANDERE USB-Buchse nehmen (Aufschrift USB).")
    elif any(v == 0x1A86 and f for _, v, f in esp):
        print("Der ESP32 ist da, aber der Treiber CH34x fehlt. Einfachste Lösung: die ANDERE USB-Buchse nehmen (Aufschrift USB).")
    elif esp:
        print("Der PC sieht den ESP32, aber ohne nutzbaren Anschluss. Halte BOOT gedrückt, drück kurz RST, lass BOOT los.")
    else:
        print("Der PC sieht keinen ESP32. Probier der Reihe nach:\n  1. ein anderes USB-Kabel (viele können nur laden)\n"
              "  2. die andere USB-Buchse am ESP32\n  3. direkt an den PC, ohne USB-Hub")


def anschluss():
    from serial.tools import list_ports
    while True:
        alle = list(list_ports.comports())
        da = [p for p in alle if p.vid in BEKANNT]
        if len(da) == 1:
            return da[0].device
        if not da:
            diagnose(alle)
            da = [p for p in alle if p.vid is not None]
        print()
        for i, p in enumerate(da, 1):
            print(f"  {i}: {p.device}  {p.description}")
        w = input("Umgesteckt? Dann Enter. " + ("Oder Nummer vom ESP32 eingeben. " if da else "") + "Beenden mit x: ").strip().lower()
        if w == "x":
            ende("Abgebrochen.")
        if w.isdigit() and 1 <= int(w) <= len(da):
            return da[int(w) - 1].device


def hat_micropython(com) -> bool:
    try:
        r = subprocess.run([sys.executable, "-m", "mpremote", "connect", com, "exec", "import bluetooth,network;print('bereit')"],
                           capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return False
    return "bereit" in r.stdout


def hole(url: str) -> bytes:
    # Im Heimnetz nie ueber einen Proxy
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=10).read()


def board_adresse() -> tuple[str, dict]:
    """Adresse des Boards pruefen und das Programm fuer den ESP32 gleich von dort holen."""
    datei = HIER / "adresse.txt"
    vorschlag = datei.read_text("utf-8").strip() if datei.exists() else ""
    while True:
        w = input(f"Adresse von LED Control{f' (Enter für {vorschlag})' if vorschlag else ', zum Beispiel http://192.168.178.20:8064'}: ").strip() or vorschlag
        w = (w if "://" in w else "http://" + w).rstrip("/")
        try:
            return w, {n: hole(f"{w}/api/zwei/programm/{n}") for n in ("board.py", "idm.py")}
        except (OSError, ValueError) as e:
            if getattr(e, "code", 0) == 404:
                print("LED Control ist dort, aber zu alt. Drück auf der Website zuerst „Einstellungen“ und „Update laden“, danach hier Enter.")
            else:
                print(f"Unter {w} antwortet LED Control nicht ({e}).")


def aufspielen(com):
    print("\nAuf den ESP32 kommt jetzt MicroPython.\nACHTUNG: Alles, was bisher auf dem ESP32 ist, wird dabei gelöscht.")
    if input("Weiter? (j/n) ").strip().lower() not in ("j", "ja"):
        ende("Abgebrochen, nichts geändert.")
    ziel = HIER / FIRMWARE
    if not ziel.exists():
        print("Lade MicroPython von micropython.org ...")
        try:
            daten = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "led-control"}), timeout=60).read()
        except OSError as e:
            ende(f"Laden hat nicht geklappt: {e}")
        if len(daten) < 500_000 or daten[0] != 0xE9:
            ende("Die geladene Datei ist keine ESP32-Firmware.")
        ziel.write_bytes(daten)
    esp = ("esptool", "--chip", "esp32s3", "--port", com)
    if not lauf(*esp, "erase-flash") or not (lauf(*esp, "--baud", "460800", "write-flash", "0", str(ziel)) or lauf(*esp, "write-flash", "0", str(ziel))):
        ende("Aufspielen hat nicht geklappt.\nHalte am ESP32 die Taste BOOT gedrückt, drück kurz RST, lass BOOT los und starte START.bat noch einmal.")
    print("\nDrück jetzt am ESP32 einmal kurz die Taste RST.")
    input("Danach Enter: ")
    time.sleep(4)


def kopieren(com, adresse, programm):
    print("\nDein WLAN (muss 2,4 GHz haben). Das Passwort bleibt auf dem ESP32 und wird beim Tippen nicht angezeigt.")
    while not (ssid := input("Name des WLANs: ").strip()):
        pass
    passwort = getpass.getpass("Passwort: ")
    print("Kopiere das Programm ...")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for n, b in programm.items():
            (t / n).write_bytes(b)
        (t / "main.py").write_bytes((HIER / "main.py").read_bytes())
        (t / "config.json").write_text(json.dumps({"ssid": ssid, "passwort": passwort, "board": adresse}), "utf-8")
        reste = "import os\nfor n in ('test.py','probe.json','schlecht.json'):\n try: os.remove(n)\n except OSError: pass"
        for versuch in range(3):
            if lauf("mpremote", "connect", com, "exec", reste, "+", "fs", "cp", *map(str, sorted(t.iterdir())), ":"):
                return
            time.sleep(3)
    ende("Kopieren hat nicht geklappt. Drück am ESP32 kurz RST und starte START.bat noch einmal.")


def ausprobieren(com) -> str:
    """Startet das Programm auf dem ESP32 und liest mit, bis ein Bild da ist."""
    print("\n----- ESP32 -----")
    p = subprocess.Popen([sys.executable, "-u", "-m", "mpremote", "connect", com, "exec", "import main"], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    ergebnis, fehler = "abbruch", 0
    with open(HIER / "ergebnis.txt", "w", encoding="utf-8") as datei:
        for z in p.stdout:
            z = z.rstrip()
            print(z, flush=True)
            datei.write(z + "\n")
            datei.flush()
            if "Bild angezeigt" in z:
                ergebnis = "gut"
                break
            fehler += z.startswith(("Fehler:", "Bildschirm: "))
            if "WLAN nicht erreichbar" in z:
                ergebnis = "wlan"
                break
            if fehler >= 6:
                ergebnis = "fehler"
                break
    p.kill()
    p.wait()
    print("-----------------")
    return ergebnis


def main():
    com = anschluss()
    print("ESP32 an", com)
    if not hat_micropython(com):
        aufspielen(com)
        com = anschluss()
    adresse, programm = board_adresse()
    while True:
        kopieren(com, adresse, programm)
        e = ausprobieren(com)
        if e == "gut":
            print("\nFERTIG! Der zweite Bildschirm läuft.\nZieh den ESP32 jetzt vom PC ab und steck ihn an ein USB-Netzteil in der Nähe des Bildschirms.\n"
                  "Auf der Website findest du oben jetzt den Umschalter für beide Bildschirme.")
            return
        if e == "wlan":
            print("\nDer ESP32 kommt nicht ins WLAN. Stimmen Name und Passwort, und ist es ein 2,4-GHz-Netz? Versuch es noch einmal.")
            continue
        ende("Das hat noch nicht geklappt. Was genau, steht in ergebnis.txt in diesem Ordner.")


try:
    main()
except KeyboardInterrupt:
    print("\nAbgebrochen.")
