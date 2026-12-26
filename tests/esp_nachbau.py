"""Laesst das ESP32-Programm auf dem PC laufen: nachgebautes Bluetooth, WLAN und MicroPython-Eigenheiten."""
import binascii, io, os, socket as _s, struct, sys, threading, time, types


class Reset(BaseException):
    pass


class Schirm:
    """Der iDotMatrix-Bildschirm, wie er sich am echten Geraet verhalten hat."""

    def __init__(self):
        self.bilder, self.befehle, self.da, self.verbunden, self.an = [], [], True, False, True


class UUID:
    def __init__(self, v): self.v = v
    def __eq__(self, o): return self.v == o.v
    def __hash__(self): return hash(self.v)


def _ble(schirm):
    class BLE:
        def active(self, a=None): return True
        def config(self, **k):
            if set(k) - {"mtu", "gap_name", "addr_mode"}: raise ValueError("unknown config param")
        def irq(self, f): self.f, self.puffer, self.an, self.daten = f, b"", False, b""
        def gap_scan(self, *a):
            if schirm.da: self.f(5, (0, memoryview(b"ABCDEF"), 4, -55, memoryview(b"\x0b\x09IDM-ABCDEF")))
            self.f(6, ())
        def gap_connect(self, t, a, ms): schirm.verbunden = True; self.puffer = b""; schirm.trenne = lambda: self.weg(); self.f(7, (1, t, a))
        def weg(self): schirm.verbunden = False; self.f(8, (1, 0, b""))
        def gap_disconnect(self, c): self.weg(); return True
        def gattc_exchange_mtu(self, c): self.f(21, (1, 517))
        def gattc_discover_services(self, c): self.f(9, (1, 4, 9, UUID(0xFA))); self.f(10, (1, 0))
        def gattc_discover_characteristics(self, c, a, b): self.f(11, (1, 6, 6, 12, UUID(0xFA02))); self.f(11, (1, 9, 8, 16, UUID(0xFA03))); self.f(12, (1, 0))
        def gattc_discover_descriptors(self, c, a, b): self.f(13, (1, 9, UUID(0x2902))); self.f(14, (1, 0))
        def gattc_write(self, c, h, d, modus):
            assert schirm.verbunden and len(d) <= 514
            if h == 9:
                self.an = True
            else:
                assert h == 6 and self.an
                self.puffer += bytes(d)
                if len(self.puffer) >= 2 and len(self.puffer) == struct.unpack("<H", self.puffer[:2])[0]:
                    p, self.puffer = self.puffer, b""
                    self.paket(p)
            if modus and schirm.verbunden: self.f(17, (1, h, 0))
        def paket(self, p):
            sag = lambda *b: self.f(18, (1, 8, memoryview(bytes(b))))
            if p[2:4] == b"\x01\x80":
                schirm.befehle.append(bytes(p)); return sag(9, 0, 1, 128, 5, 9, 0, 4, 0)
            if len(p) < 16:
                schirm.befehle.append(bytes(p))
                schirm.an = p[4] == 1 if p[2:4] == b"\x07\x01" else True      # jeder andere Befehl weckt ihn
                return sag(5, 0, p[2], p[3], 1)
            _, art, _, folge, ges, crc, _, platz = struct.unpack("<HBBBIIHB", p[:16])
            self.daten = (self.daten if folge else b"") + p[16:]
            fertig = len(self.daten) == ges
            if fertig:
                assert platz == 13 and binascii.crc32(self.daten) == crc
                schirm.bilder.append(self.daten); schirm.an = True
            sag(5, 0, art, 0, 3 if fertig else 1)
    return BLE


def umgebung(schirm, wlan_an=lambda: True):
    m = {}
    m["bluetooth"] = types.SimpleNamespace(UUID=UUID, BLE=_ble(schirm))
    class WDT:
        def __init__(self, timeout): pass
        def feed(self): pass
    def reset(): raise Reset()
    m["machine"] = types.SimpleNamespace(WDT=WDT, reset=reset)
    class WLAN:
        def __init__(self, a): self.c = False
        def active(self, a): pass
        def isconnected(self): return self.c
        def connect(self, a, b): self.c = wlan_an()
        def ifconfig(self): return ("10.0.0.5",)
    m["network"] = types.SimpleNamespace(WLAN=WLAN, STA_IF=0)
    zeit = types.ModuleType("time"); zeit.__dict__.update(time.__dict__)
    zeit.ticks_ms, zeit.ticks_diff, zeit.sleep_ms = lambda: int(time.monotonic() * 1000), lambda a, b: a - b, lambda n: time.sleep(n / 1000)
    zeit.sleep = lambda n: time.sleep(min(n, 0.05))
    m["time"] = zeit
    class Sock:
        def __init__(self): self.s, self.f = _s.socket(), None
        def settimeout(self, t): self.s.settimeout(t)
        def connect(self, a): self.s.connect(a); self.f = self.s.makefile("rb")
        def write(self, t): self.s.sendall(t.encode() if isinstance(t, str) else t)
        def readline(self): return self.f.readline()
        def readinto(self, p): return self.f.readinto(p)
        def close(self): self.f and self.f.close(); self.s.close()
        def fileno(self): return self.s.fileno()
    m["socket"] = types.SimpleNamespace(socket=Sock, SOCK_STREAM=_s.SOCK_STREAM, getaddrinfo=lambda h, p, a, b: _s.getaddrinfo(h, p, _s.AF_INET, b))
    return m


def lade(ordner, schirm, **k):
    """board.py und idm.py aus dem Ordner laden, wie es main.py auf dem ESP32 tut."""
    m = umgebung(schirm, **k)
    alt = {n: sys.modules.get(n) for n in (*m, "idm", "board")}
    sys.modules.update(m)
    try:
        for n in ("idm", "board"):
            mod = types.ModuleType(n)
            sys.modules[n] = mod
            exec(compile(open(os.path.join(ordner, n + ".py"), encoding="utf-8").read(), n + ".py", "exec"), mod.__dict__)
        return sys.modules["board"], sys.modules["idm"]
    finally:
        for n, v in alt.items():
            if v is None: sys.modules.pop(n, None)
            else: sys.modules[n] = v
