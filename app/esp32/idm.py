# Spricht per Bluetooth LE mit einem iDotMatrix-Bildschirm (Name "IDM..."). Fuer MicroPython auf dem ESP32-S3.
import bluetooth, struct, time

SCHREIBEN, MELDEN = bluetooth.UUID(0xFA02), bluetooth.UUID(0xFA03)
DIENST, CCCD = bluetooth.UUID(0x00FA), bluetooth.UUID(0x2902)
GIF, BILD = 1, 2


class Fehler(Exception):
    pass


def _name(adv):
    """Name aus dem Bluetooth-Funkspruch und ob der Bildschirm-Dienst 0x00FA dabei ist."""
    i, name, dienst = 0, "", False
    while i + 1 < len(adv) and adv[i]:
        art, wert = adv[i + 1], adv[i + 2:i + 1 + adv[i]]
        if art in (8, 9):
            try:
                name = bytes(wert).decode()
            except (ValueError, UnicodeError):
                pass
        elif art in (2, 3):
            dienst = dienst or any(bytes(wert[k:k + 2]) == b"\xfa\x00" for k in range(0, len(wert), 2))
        i += 1 + adv[i]
    return name, dienst


class IDM:
    def __init__(self):
        self.ble = bluetooth.BLE()
        self.ble.active(True)
        self.ble.config(mtu=517)
        self.ble.irq(self._irq)
        self.conn, self.mtu, self.gefunden, self.meldungen = None, 23, {}, []
        self.paket = bytearray(4096 + 16)
        self._neu()

    def _neu(self):
        self.fertig, self.bereich, self.schreib, self.melde, self.cccd, self.status = set(), None, None, None, None, 0

    def _irq(self, was, d):
        if was == 5:      # Geraet gefunden
            k = (d[0], bytes(d[1]))
            name, dienst = _name(bytes(d[4]))
            alt = self.gefunden.get(k, ("", False, -127))
            self.gefunden[k] = (name or alt[0], dienst or alt[1], d[3])
        elif was == 7:
            self.conn = d[0]
        elif was == 8:
            self.conn = None
        elif was == 9:
            if d[3] == DIENST:
                self.bereich = (d[1], d[2])
        elif was == 11:
            if d[4] == SCHREIBEN:
                self.schreib = d[2]
            elif d[4] == MELDEN:
                self.melde = d[2]
        elif was == 13:
            if d[2] == CCCD and self.melde is not None and d[1] > self.melde and self.cccd is None:
                self.cccd = d[1]
        elif was == 17:
            self.status = d[2]
        elif was == 18:
            if len(self.meldungen) < 20:
                self.meldungen.append(bytes(d[2]))
        elif was == 21:
            self.mtu = d[1]
        self.fertig.add(was)

    def _warte(self, was, ms, text):
        a = time.ticks_ms()
        while was not in self.fertig:
            if was != 6 and was != 7 and self.conn is None:
                raise Fehler("Verbindung verloren: " + text)
            if time.ticks_diff(time.ticks_ms(), a) > ms:
                raise Fehler("Keine Antwort: " + text)
            time.sleep_ms(1)

    def _tun(self, ende, ms, text, f, *a):
        self.fertig.discard(ende)
        f(*a)
        self._warte(ende, ms, text)

    # ---------- Verbindung ----------
    def suchen(self, ms=10000):
        self.gefunden = {}
        self._tun(6, ms + 3000, "Suche", self.ble.gap_scan, ms, 30000, 30000, True)
        treffer = [(rssi, k, n) for k, (n, dienst, rssi) in self.gefunden.items() if n.upper().startswith("IDM") or dienst]
        return max(treffer) if treffer else None

    def verbinden(self, adresse):
        self._neu()
        self._tun(7, 10000, "Verbinden", self.ble.gap_connect, adresse[0], adresse[1], 8000)
        time.sleep_ms(300)
        try:
            self._tun(21, 3000, "Paketgroesse", self.ble.gattc_exchange_mtu, self.conn)
        except (OSError, Fehler):
            pass          # dann eben kleine Pakete oder schon ausgehandelt
        self._tun(10, 6000, "Dienste", self.ble.gattc_discover_services, self.conn)
        if not self.bereich:
            raise Fehler("Bildschirm-Dienst 0x00FA fehlt")
        self._tun(12, 6000, "Kanaele", self.ble.gattc_discover_characteristics, self.conn, *self.bereich)
        if self.schreib is None or self.melde is None:
            raise Fehler("Schreib- oder Meldekanal fehlt")
        self._tun(14, 6000, "Meldekanal", self.ble.gattc_discover_descriptors, self.conn, self.melde, self.bereich[1])
        if self.cccd is None:
            raise Fehler("Meldungen lassen sich nicht einschalten")
        self._tun(17, 3000, "Meldungen", self.ble.gattc_write, self.conn, self.cccd, b"\x01\x00", 1)

    def trennen(self):
        if self.conn is not None:
            self._tun(8, 3000, "Trennen", self.ble.gap_disconnect, self.conn)

    # ---------- Senden ----------
    def senden(self, daten, bestaetigt=True):
        n = min(self.mtu - 3, 509)
        for i in range(0, len(daten), n):
            stueck = daten[i:i + n]
            if bestaetigt:
                self._tun(17, 3000, "Schreiben", self.ble.gattc_write, self.conn, self.schreib, stueck, 1)
                if self.status:
                    raise Fehler("Schreiben abgelehnt, Status %d" % self.status)
                continue
            for versuch in range(400):      # Funkpuffer voll: kurz warten
                if self.conn is None:
                    raise Fehler("Verbindung verloren: Schreiben")
                try:
                    self.ble.gattc_write(self.conn, self.schreib, stueck, 0)
                    break
                except OSError:
                    time.sleep_ms(5)
            else:
                raise Fehler("Funkpuffer bleibt voll")

    def antwort(self, passt, ms):
        a = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), a) <= ms:
            while self.meldungen:
                m = self.meldungen.pop(0)
                if passt(m):
                    return m
            if self.conn is None:
                raise Fehler("Verbindung verloren: Antwort")
            time.sleep_ms(1)
        return None

    def info(self, t):
        """Stellt die Uhr und bekommt dafuer Angaben zum Geraet."""
        self.meldungen.clear()
        self.senden(bytes((11, 0, 1, 128, t[0] % 100, t[1], t[2], t[6] + 1, t[3], t[4], t[5])))
        return self.antwort(lambda m: len(m) >= 9 and m[2] == 1 and m[3] == 128, 2000)

    def befehl(self, *b):
        """Kurzer Befehl. Die Antwort zeigt nebenbei, dass die Verbindung noch lebt."""
        self.meldungen.clear()
        self.senden(bytes(b))
        self.antwort(lambda m: len(m) >= 4 and m[2] == b[2] and m[3] == b[3], 1000)

    def zeigen(self, lies, laenge, crc, art=GIF):
        """PNG oder GIF mit 64x64 Pixeln sofort anzeigen. lies(puffer) fuellt den Puffer mit dem naechsten Teil,
        damit nie das ganze Bild in den Speicher muss."""
        self.meldungen.clear()
        paket = memoryview(self.paket)
        for i in range(0, laenge, 4096):
            n = min(4096, laenge - i)
            struct.pack_into("<HBBBIIHB", self.paket, 0, n + 16, art, 0, 2 if i else 0, laenge, crc, 5, 13)
            lies(paket[16:16 + n])
            self.senden(paket[:16 + n], laenge < 12000)
            m = self.antwort(lambda m: len(m) >= 5 and m[0] == 5 and m[2] == art and m[3] == 0, 5000)
            if m is None:
                raise Fehler("Bildschirm bestaetigt das Bild nicht")
            if m[4] == 3:
                if i + n < laenge:
                    self.rest(lies, laenge - i - n)
                return
            if m[4] != 1:
                raise Fehler("Bildschirm lehnt das Bild ab (%d)" % m[4])

    def rest(self, lies, n):
        """Der Bildschirm kennt das Bild schon: den Rest nur noch abholen."""
        paket = memoryview(self.paket)
        while n > 0:
            k = min(4096, n)
            lies(paket[16:16 + k])
            n -= k
