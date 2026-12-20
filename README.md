# Projekt Alarmanlage

Elias Jäggi und Pedro Schwarz · Alarm-Team · BBZ Schaffhausen · INF02 · 20.12.2026

Der ESP32 überwacht einen Raum. Nach der Ausgangszeit löst eine Bewegung sofort oder nach einer einstellbaren Eintrittszeit Alarm aus. Die rote LED blinkt und der Summer ertönt, bis der Taster oder eine bekannte Karte den Alarm quittiert. Über das lokale WLAN lässt sich der Zustand auf dem Handy verfolgen.

## Installation mit Thonny

1. Die vorhandenen Dateien des ESP32 auf dem PC sichern. Für den Aufbau wurde MicroPython v1.29.0 auf dem Keyestudio ESP32 verwendet. Es sind keine externen Treiberpakete nötig.
2. In Thonny **MicroPython (ESP32)** und den USB-Port des Boards wählen. Die laufende Anwendung anhalten.
3. Die vier Dateien mit dem Präfix `pa_` unverändert direkt ins Hauptverzeichnis des ESP32 kopieren. Danach `main.py` am gleichen Ort speichern. Die Dateinamen müssen genau übereinstimmen. Der Datenanhang am Ende von `pa_web.py` gehört dazu.
4. EN drücken. Das LCD zeigt den Start an. Bei einem leeren Speicher eine Karte auflegen, entfernen und innerhalb von 15 Sekunden kurz drücken. Bereits gespeicherte Karten und Zeiten bleiben bei einem normalen Dateiaustausch erhalten.
5. Den PIR-Vorlauf von 60 Sekunden abwarten. Vor dem ersten Versuch die eingestellten Zeiten in Thonny oder im Menü prüfen.

| Datei auf dem Board | Aufgabe |
| --- | --- |
| [main.py](main.py) | Speicher und Access Point starten, Module laden, bei WLAN-Fehler lokal weiterarbeiten |
| [pa_config.py](pa_config.py) | Pin-Optionen, Zeiten und zwei abwechselnd beschriebene Speicherstände |
| [pa_logik.py](pa_logik.py) | Zustände, Fristen, Karten, Menü, Ereignisse und Anzeigen |
| [pa_io.py](pa_io.py) | Taster, PIR, RC522, LCD, LED, PWM und Hauptschleife |
| [pa_web.py](pa_web.py) | HTTP-Server mit lokaler Statusseite, Historie und Benutzerverwaltung |

## Bedienung

- **Kurz drücken** startet oder beendet die Überwachung. Die Werkseinstellung ist 10 s Ausgang und 0 s Eintritt. Während des PIR-Vorlaufs bleibt die Anlage ausgeschaltet.
- **Karte vorhalten** schaltet die aktivierte Anlage aus. Drei gewertete unbekannte Karten innerhalb von 60 s lösen Manipulationsalarm aus. Bei derselben Karte gilt eine Pause von 2 s.
- **In AUS 1,2 s halten** und innerhalb von 10 s eine Admin-Karte zeigen. Kurz blättert weiter, lang bestätigt. Im Menü 09 stehen WLAN-Name, Schlüssel und lokale Adresse. Auf dem Handy im WLAN «Projekt Alarmanlage» [die Statusseite](http://192.168.4.1/) öffnen. Die Web-PIN erscheint nur nach der Admin-Anmeldung und gilt höchstens 60 s.
- **Tontest** bei ausgeschalteter Anlage den externen Taster gedrückt halten, EN drücken und bei «Tontest 1/2» loslassen. Zuerst kommen zwei kurze Töne direkt über GPIO 26, dann ein langer PWM-Ton.

## Anschlüsse

| Bauteil | GPIO |
| --- | --- |
| Taster / PIR | 32 gegen GND mit internem Pull-up / 33 |
| Rote LED | 25 über 220 Ω |
| Passiver Buzzer | 26 über 1 kΩ und S8050, 10 kΩ an der Basis nach Masse, Diode parallel zum Buzzer |
| RC522 | SS 27, RST 4, SCK 18, MOSI 23, MISO 19, Versorgung 3,3 V |
| LCD 1602A | RS 13, E 14, D4 bis D7 an 16, 17, 21, 22 |

Auf Wunsch der Lehrperson haben wir die Anzeige erweitert. Im ursprünglichen Plan war eine grüne LED für den scharfen Zustand vorgesehen. Im vereinbarten Aufbau zeigt das LCD 1602A «SCHARF» an. Es zeigt ausserdem den Countdown, den Alarmgrund und die Anzahl der Alarme. Die rote LED und der Buzzer bleiben die Alarmgeber.

Für den dokumentierten Aufbau gilt `GRUEN_PIN = None`. Der zusätzliche Ausgang ist eine Option für eine zweite Anzeige. Er wird nur im Zustand SCHARF aktiv.

## Diagnose

| Code | Bedeutung und Prüfung |
| --- | --- |
| E01 | RC522 antwortet nicht. Versorgung und SPI-Leitungen prüfen, besonders MISO und GND. |
| E02 | Speichern fehlgeschlagen. Einstellungen kontrollieren und das Protokoll in Thonny lesen. |
| E03 | WLAN oder Webserver ausgefallen. Lokal bedienen, EN drücken und die RAM-Ausgabe vor dem Funkstart prüfen. |
| E04 | Kein gültiger Stand in einem bereits belegten Speicher. Der Start stoppt. Vor einer Reparatur Daten sichern. |

Die Anlage ist ein Schulversuch. Der Taster kann den Alarm ohne Karte beenden. Der Leser vergleicht Kartenkennungen. Die lokale Webseite verwendet HTTP. Der Zugriff auf das WLAN gehört deshalb nur auf die beteiligten Testgeräte.

## Tests am PC

Die Dateien `pruefen.py` und `tests/` bleiben auf dem PC. Mit lokalem Python im Projektordner ausführen.

```sh
python pruefen.py
```

Am 20.12.2026 liefen in Thonny mit Python 3.14.10 alle 29 Tests durch. Die [Testübersicht](TESTS.md) trennt die beobachteten Reaktionen am Aufbau von den Prüfungen mit simulierten Eingängen.

## Quellen

Die verwendeten technischen Unterlagen sind direkt an den betreffenden Programmteilen verlinkt. Die Projektdokumentation enthält das vollständige Verzeichnis. OpenAI ChatGPT und Codex unterstützten die Entwicklung, Fehlersuche, Tests und Dokumentation.
