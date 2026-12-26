# Laeuft auf dem ESP32: holt fertige Bilder von LED Control (pixoo-board) und gibt sie per Bluetooth an den Bildschirm.
import binascii, gc, json, machine, network, os, select, socket, time
from idm import IDM, Fehler

DATEIEN = ("board.py", "idm.py")


def pruefsumme(name):
    try:
        with open(name, "rb") as f:
            b = f.read()
        return [len(b), binascii.crc32(b)]
    except OSError:
        return None


class Antwort:
    """Kleine HTTP-Abfrage, deren Inhalt stueckweise gelesen wird."""

    def __init__(self, wer, pfad, leben=None):
        self.s = socket.socket()
        try:
            self.s.settimeout(8)
            self.s.connect(socket.getaddrinfo(wer[0], wer[1], 0, socket.SOCK_STREAM)[0][-1])
            self.s.write("GET %s HTTP/1.0\r\nHost: %s\r\n\r\n" % (pfad, wer[0]))
            if leben:                     # das Board antwortet erst, wenn es etwas Neues gibt
                warte, a = select.poll(), time.ticks_ms()
                warte.register(self.s, select.POLLIN)
                while not warte.poll(300):
                    leben()
                    if time.ticks_diff(time.ticks_ms(), a) > 35000:
                        raise OSError("Board antwortet nicht")
            if b" 200 " not in self.s.readline():
                raise OSError("Board meldet einen Fehler")
            while self.s.readline() not in (b"\r\n", b""):
                pass
        except BaseException:
            self.s.close()
            raise

    def fuelle(self, puffer):
        i = 0
        while i < len(puffer):
            n = self.s.readinto(puffer[i:])
            if not n:
                raise OSError("Verbindung zum Board abgebrochen")
            i += n


class Bruecke:
    def __init__(self):
        with open("config.json") as f:
            self.k = json.load(f)
        wer, _, port = self.k["board"].split("//")[-1].strip("/").partition(":")
        self.wer = (wer, int(port or 80))
        self.eigene = {n: pruefsumme(n) for n in DATEIEN}
        self.d = IDM()                    # Bluetooth vor dem WLAN starten, dann reicht der Speicher sicher
        self.wlan = network.WLAN(network.STA_IF)
        self.hund = None
        self.stand, self.bild, self.war, self.fehler = -1, -1, {}, ""
        self.geschafft = False

    def fuettern(self):
        if self.hund:
            self.hund.feed()

    def wlan_an(self):
        if self.wlan.isconnected():
            return
        print("WLAN: verbinde mit", self.k["ssid"])
        self.wlan.active(False)
        self.wlan.active(True)
        self.wlan.connect(self.k["ssid"], self.k["passwort"])
        for _ in range(40):
            self.fuettern()
            if self.wlan.isconnected():
                print("WLAN: verbunden, Adresse", self.wlan.ifconfig()[0])
                return
            time.sleep_ms(500)
        raise OSError("WLAN nicht erreichbar. Name oder Passwort falsch, oder kein 2,4-GHz-Netz?")

    def schirm_an(self):
        if self.d.conn is not None:
            return
        self.stand, self.bild, self.war = -1, -1, {}
        t = self.d.suchen(6000)
        self.fuettern()
        if not t:
            raise Fehler("Der ESP32 findet den Bildschirm nicht. Ist er an und die Handy-App zu?")
        self.d.verbinden(t[1])
        self.fuettern()
        print("Bildschirm verbunden:", t[2] or "ohne Namen")
        self.fehler = ""

    def lebt(self):
        self.fuettern()
        if self.d.conn is None:
            raise Fehler("Bluetooth-Verbindung verloren")

    def abfrage(self, ble):
        text = "".join(c if c.isalpha() and ord(c) < 128 or c.isdigit() else "%%%02X" % ord(c) for c in self.fehler[:110] if ord(c) < 128)
        a = Antwort(self.wer, "/api/zwei/holen?stand=%d&bild=%d&ble=%s&fehler=%s" % (self.stand, self.bild, "true" if ble else "false", text),
                    self.lebt if ble else self.fuettern)
        return a, json.loads(a.s.readline())

    def erneuern(self, programm):
        """Neue Fassung dieses Programms vom Board holen. Startet sie nicht, nimmt main.py wieder die alte."""
        neu = {n: v for n, v in programm.items() if n in DATEIEN and v != self.eigene[n]}
        try:
            with open("schlecht.json") as f:
                if json.load(f) == programm:
                    return
        except (OSError, ValueError):
            pass
        if not neu:
            return
        print("Neue Fassung vom Board:", ", ".join(neu))
        for n, v in neu.items():
            self.fuettern()
            a = Antwort(self.wer, "/api/zwei/programm/" + n)
            b = bytearray(v[0])
            try:
                a.fuelle(memoryview(b))
            finally:
                a.s.close()
            if binascii.crc32(b) != v[1]:
                raise OSError("Neue Fassung kam beschaedigt an")
            with open(n + ".neu", "wb") as f:
                f.write(b)
        for n in DATEIEN:                 # die alte Fassung komplett aufheben
            with open(n, "rb") as f, open(n + ".alt", "wb") as g:
                g.write(f.read())
        with open("probe.json", "w") as f:
            json.dump({"programm": programm, "starts": 0}, f)
        for n in neu:
            os.rename(n + ".neu", n)
        machine.reset()

    def anwenden(self, k, a):
        d = self.d
        if self.war.get("uhr") is None:   # der Bildschirm hat keine eigene Zeit
            d.info((2000 + k["zeit"][0], k["zeit"][1], k["zeit"][2], k["zeit"][4], k["zeit"][5], k["zeit"][6], k["zeit"][3] - 1))
            self.war["uhr"] = True
        if k["an"]:
            if not self.war.get("an"):
                d.befehl(5, 0, 7, 1, 1)
            # Ohne Neuigkeiten kommt die Helligkeit noch einmal, um zu pruefen, ob der Bildschirm noch da ist
            if self.war.get("hell") != k["hell"] or self.stand == k["stand"]:
                d.befehl(5, 0, 4, 128, k["hell"])
                self.war["hell"] = k["hell"]
        if k["art"] == "uhr" and self.war.get("art") != "uhr":
            d.befehl(8, 0, 6, 1, 0x40, 255, 255, 255)
            self.bild = -1
        if k["art"] == "bild" and k["laenge"]:
            def lies(puffer):
                self.fuettern()
                a.fuelle(puffer)
            d.zeigen(lies, k["laenge"], k["bild"])
            self.bild = k["bild"]
            if not self.geschafft:
                print("Bild angezeigt")
        if not k["an"]:                   # ganz zum Schluss, denn andere Befehle wecken ihn wieder auf
            d.befehl(5, 0, 7, 1, 0)
        self.war["an"] = k["an"]
        self.war["art"] = k["art"]
        self.stand = k["stand"]
        self.geschafft = True

    def runde(self):
        self.wlan_an()
        ble = True
        try:
            self.schirm_an()
        except (Fehler, OSError) as e:
            ble, self.fehler = False, str(e)
            print("Bildschirm:", e)
            self.d.trennen()
        a, k = self.abfrage(ble)
        try:
            if "probe.json" in os.listdir():
                os.remove("probe.json")   # die neue Fassung erreicht das Board, also taugt sie
            if ble:
                self.anwenden(k, a)
        finally:
            a.s.close()
        self.erneuern(k["programm"])

    def los(self):
        self.hund = machine.WDT(timeout=60000)
        while True:
            self.fuettern()
            try:
                self.runde()
            except (Fehler, OSError, ValueError, KeyError) as e:
                print("Fehler:", e)
                self.fehler = str(e)
                try:
                    self.d.trennen()
                except (Fehler, OSError):
                    self.d.conn = None
                time.sleep(2)
            gc.collect()


def los():
    Bruecke().los()
