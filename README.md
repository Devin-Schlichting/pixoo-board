# LED Control

Web-App für den Divoom Pixoo 64 und auf Wunsch einen zweiten Bildschirm (iDotMatrix 64×64): Wetter (DWD), Gezeiten der Weser, Apple Kalender, Uhren, Sonne und Mond, Countdown, eigene Bilder und GIFs als Diashow.

## Installieren

Auf einem Rechner mit Docker, im selben Netz wie der Pixoo:

```
git clone https://github.com/Devin-Schlichting/pixoo-board.git
cd pixoo-board
echo "ADRESSE=0.0.0.0" > .env
docker compose up -d --build
```

Danach: `http://IP-DES-RECHNERS:8064`. Ohne die Datei `.env` geht die Seite nur auf dem Rechner selbst.
Unter Windows geht auch ein Doppelklick auf `start.bat`.

Nimm die IP-Adresse, keinen Namen mit der Endung `.app` oder `.dev`: Dafür verlangen Browser immer HTTPS, und das kann nur
ein vorgeschalteter Reverse Proxy (Ziel: Port 8064). Das Board hat keine Anmeldung, also nur im Heimnetz freigeben.

## Updates

Unter „Einstellungen“ auf „Update laden“ drücken. Das Board holt die neueste Version vom Zweig `main`, prüft, ob sie startet,
und läuft sonst mit der Version davor weiter. Einstellungen bleiben erhalten. Zugriff auf Docker braucht es dafür nicht.

Eine neue Version erkennt das Board nur an einer höheren Nummer in `app/VERSION`. Ändern sich `Dockerfile`, `start.py`
oder `docker-compose.yml`, muss man einmal von Hand `git pull` und `docker compose up -d --build` ausführen.

## Einrichten

1. **Gerät:** IP-Adresse des Pixoo eintragen oder „Suchen“ drücken. Gib ihm im DHCP am besten eine feste IP.
2. **Kalender:** Auf <https://account.apple.com> unter „Anmelden und Sicherheit“ ein app-spezifisches Passwort erstellen und eintragen.
3. **Diashow:** Folien, Reihenfolge, Dauer, Ansicht und Wetterort einstellen.

## Zweiter Bildschirm (iDotMatrix)

Bildschirme mit dem Bluetooth-Namen `IDM-…` und 64×64 Pixeln haben kein WLAN. Ein ESP32-S3 in der Nähe holt die Bilder
beim Board ab und schickt sie per Bluetooth weiter. Einrichten: ESP32 an einen Windows-PC mit Python stecken und
`esp32/START.bat` starten. Sobald er sich meldet, erscheint auf der Website der Umschalter für beide Bildschirme.
Das Programm auf dem ESP32 (`app/esp32`) erneuert sich danach selbst über das Board. Das WLAN muss 2,4 GHz haben.

Das Bluetooth-Protokoll ist nicht offiziell dokumentiert. Grundlage waren die Beschreibungen von
[python3-idotmatrix-library](https://github.com/derkalle4/python3-idotmatrix-library),
[idotmatrix-api-client](https://github.com/markusressel/idotmatrix-api-client) und
[homeyidotmatrix](https://github.com/fbnlrz/homeyidotmatrix).

## Gut zu wissen

- Passt ein Tag nicht auf eine Seite, gibt es mehrere Seiten. Jede bleibt so lange stehen wie eingestellt.
- Wetter wird alle 15 Minuten geladen, Kalender, Unwetterwarnungen und die Warnkarte alle 5 Minuten.
- Wetter, Vorhersage, Warnungen und die Ortsliste kommen nur vom Deutschen Wetterdienst. Gemessen wird an der nächsten Station,
  die den Wert liefert. Das kann für Temperatur und Wind eine andere sein.
- Die Symbole bewegen sich mit etwa drei Bildern pro Sekunde, mehr schafft der Pixoo nicht. Mit „Symbole bewegen“ lässt sich das ausschalten.
- Weser: Wasserstand am Pegel Brake von PEGELONLINE (WSV), Hoch- und Niedrigwasser und Sturmfluten aus der amtlichen
  Wasserstandsvorhersage des BSH ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de), eigene Darstellung).
  Höhen über Pegelnull. Nicht für die Navigation und nicht als einzige Warnung benutzen.
- „Anhalten“ gibt den Pixoo wieder für die Divoom-App frei. Solange kommen auch keine Warnungen.
- Die Datei `.env` mit `ADRESSE=0.0.0.0` gibt die Seite fürs Heimnetz frei (Handy). Ohne sie geht es nur an diesem PC.
  Es gibt keine Anmeldung, also nicht ins Internet freigeben. `start.bat` zeigt die Adresse fürs Handy an.
- Divoom-Bilder werden einmal geladen und dann aus dem eigenen Speicher geschickt (Zufallsbilder und Zifferblätter nicht).
- Die Online-Galerie von iDotMatrix ist ebenfalls keine offizielle Schnittstelle. Ablauf nach markusressel/idotmatrix-api-client.
  Ihre Bilder haben keine Namen, deshalb gibt es dort nur Kategorien und keine Suche.
- Die Divoom-Galerie ist keine offizielle Schnittstelle und kann ausfallen. Format und Adressen nach redphx/apixoo (MIT)
  und tidyhf/Pixoo64-Advanced-Tools. Vom Divoom-Passwort wird nur der MD5-Wert gespeichert. Der reicht aber zum Anmelden,
  also ein Passwort nehmen, das du sonst nirgends benutzt.
- Einstellungen liegen im Docker-Volume `pixoo-board_pixoo-daten`, samt App-Passwort im Klartext.

## Umzug auf einen Raspberry Pi (oder anderes Linux)

Der Pi braucht ein 64-Bit-System (`uname -m` zeigt `aarch64`), Docker mit Compose und muss im selben Netz wie der Pixoo sein.

1. Auf dem PC in PowerShell im Projektordner die Einstellungen sichern und das Board beenden. Beide gleichzeitig
   würden sich um den Pixoo streiten:

   ```
   docker compose down
   docker run --rm -v pixoo-board_pixoo-daten:/data -v "${PWD}:/ziel" alpine tar czf /ziel/pixoo-daten.tgz -C /data .
   ```

   Nie `down -v` benutzen, das löscht die Einstellungen.
2. Den ganzen Ordner auf den Pi kopieren, auch die Datei `.env`. Sie gibt die Seite fürs Heimnetz frei.
3. Auf dem Pi im Ordner:

   ```
   docker compose up -d --build
   docker compose stop
   docker run --rm -v pixoo-board_pixoo-daten:/data -v "$PWD:/quelle" alpine tar xzf /quelle/pixoo-daten.tgz -C /data
   docker compose start
   ```

4. Die Seite ist dann unter `http://IP-DES-PI:8064` erreichbar. Danach `pixoo-daten.tgz` auf beiden Geräten löschen,
   darin stehen Passwörter.

`start.bat` ist nur für Windows. Auf dem Pi startet das Board nach einem Neustart von selbst.

## Tests

```
pip install -r requirements.txt pytest
python -m pytest tests     # braucht Port 80 für den simulierten Pixoo
```

## Beide Bildschirme zusammen

Mit zwei Bildschirmen gibt es den Bereich „Zusammen“ mit eigenen Folien. Eingeschaltet zeigen sie **Beide gleich** oder eine **Große Leinwand** (ein Bild mit 128x64 Pixeln über beide, übereinander 64x128), ausgeschaltet laufen wieder die Folien der einzelnen Bildschirme. Wie sie stehen, ziehst du dort unter „Anordnung“ zurecht. Der Divoom wartet beim Wechsel, bis das Bild per Bluetooth beim iDotMatrix angekommen ist.
