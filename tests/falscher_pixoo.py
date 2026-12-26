"""Simulierter Pixoo 64 zum Testen ohne Geraet: prueft Befehle und merkt sich das letzte Bild."""
import base64, json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class FalscherPixoo:
    def __init__(self, port=80):
        self.befehle, self.bilder, self.letzte_id = [], [], 0
        ich = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                ich.befehle.append(d)
                fehler = 0
                if d["Command"] == "Draw/ResetHttpGifId":
                    ich.letzte_id = 0
                if d["Command"] == "Draw/SendHttpGif":
                    roh = base64.b64decode(d["PicData"])
                    if len(roh) != d["PicWidth"] ** 2 * 3 or (d["PicID"] <= ich.letzte_id if d["PicOffset"] == 0 else d["PicID"] != ich.letzte_id) or d["PicNum"] > 40 or d["PicID"] > 90:
                        fehler = 1
                    ich.letzte_id = d["PicID"]
                    ich.bilder.append(roh)
                a = json.dumps({"error_code": fehler}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(a)))
                self.end_headers()
                self.wfile.write(a)

            def log_message(self, *a):
                pass
        self.s = ThreadingHTTPServer(("127.0.0.1", port), H)
        Thread(target=self.s.serve_forever, daemon=True).start()
