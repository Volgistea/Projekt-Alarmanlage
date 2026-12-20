# Projekt Alarmanlage | Einstellungen und Speicher
# Hilfsmittel: OpenAI ChatGPT und Codex, Speicherverwaltung und Fehlersuche.
import os, json, binascii, gc

TITEL = "Projekt Alarmanlage"
WLAN = True
# Keine zweite LED am gefilmten Aufbau. Erst nach der Verdrahtung den freien GPIO eintragen.
GRUEN_PIN = None
BUZZER_PIN = 26
BUZZER_HZ = 2000  # 2 kHz für den passiven Summer
BUZZER_TEST = False  # True für 1 s Testton beim Start, sonst externen Taster beim Reset halten
BT_RAM_FREIGEBEN = True  # Bluetooth wird für dieses Projekt nicht benötigt.
# Die ersten zwei Kartenplätze haben Adminrechte.
NAMEN = ("Administrator", "Admin 2", "Gast 1", "Gast 2")
ZEICHEN = "abcdefghijklmnopqrstuvwxyz0123456789 ._-"
TASTER_DARF_AUS = True  # Im Schulauftrag ist das Ausschalten per Taster vorgesehen.
WATCHDOG = False  # Beim Debuggen bleibt der Watchdog ausgeschaltet.
PIR_MS = 60000  # Vorlauf ab dem Start der Hauptschleife
KARTENPAUSE_MS = 2000  # Sperrzeit für dieselbe unbekannte Karte
# Ausgangszeit und Eintrittszeit in Sekunden
ZEITEN = ((5, 10, 15, 30, 60), (0, 5, 10, 15, 30))
PHASEN = ("AUS", "AUSGANG", "SCHARF", "EINTRITT", "ALARM", "WIEDERANLAUF")
AUS, GEHEN, SCHARF, EINTRITT, ALARM, ANLAUF = range(6)
MENUE = ("Karte lernen", "Karte entfernen", "Ausgangszeit", "Eintrittszeit",
         "Historie", "PIR testen", "LED testen", "Diagnose", "WLAN-Info",
         "Zaehler nullen", "Zurueck")


def hextext(b):
    return binascii.hexlify(b).decode()

def uhr(sek):
    return "%02d:%02d:%02d" % (sek // 3600, (sek // 60) % 60, sek % 60)


# Karten, Zeiten, WLAN-Schlüssel und die letzten 50 Ereignisse bleiben im Flash.
# technischer Abgleich: NVS | https://docs.micropython.org/en/latest/library/esp32.html
class Speicher:
    def __init__(self):
        self.data = None
        self.fehler = False
        self.modul = None
        self.ap = ""
        self.schritt = "Netzwerk laden"
        from esp32 import NVS
        self.slots = ("stand_a", "stand_b")
        self.nvs = NVS("alarmanlage")
        self.laden()
        if self.data is None:
            # Vorhandene Karten aus dem früheren Speicherbereich übernehmen.
            ziel = self.nvs
            alte_id = bytes((98, 98, 122, 97, 108, 97, 114, 109)).decode()
            self.nvs = NVS(alte_id)
            self.laden()
            self.nvs = ziel
        if self.data is None:
            self.data = dict(v=3, rev=0, boot=0, total=0, arm=0, out=10,
                             cards=["", "", "", ""], log=[], key=hextext(os.urandom(6)))
            self.data["in"] = 0

    # Die höchste gültige Revision gewinnt, unabhängig vom Speicherplatz.
    def laden(self):
        gefunden = False
        for name in self.slots:
            try:
                d = self.lesen(name)
            except OSError as e:
                # Ein fehlender Eintrag ist beim ersten Start normal.
                if not e.args or e.args[0] not in (-4354, 4354, 2, -2):
                    gefunden = True
                continue
            except (ValueError, TypeError):
                gefunden = True
                continue
            gefunden = True
            try:
                # Eine lesbare JSON-Datei kann trotzdem einen falschen Aufbau haben.
                # Dann bleibt der zweite Speicherplatz als Reserve.
                if not isinstance(d, dict) or not isinstance(d["log"], list):
                    continue
                if any(type(d[k]) is not int for k in ("boot", "rev", "total", "arm", "out", "in")):
                    continue
                if not isinstance(d["key"], str) or len(d["log"]) > 50:
                    continue
                if any(not isinstance(e, list) or len(e) != 3 or type(e[0]) is not int
                       or type(e[1]) is not int or not isinstance(e[2], str) for e in d["log"]):
                    continue
                namen = d.get("names", NAMEN)
                if (not isinstance(namen, (tuple, list)) or len(namen) != 4
                        or any(not isinstance(n, str) or not 1 <= len(n) <= 13 for n in namen)):
                    continue
                if (d["v"] != 3 or not isinstance(d["cards"], list) or len(d["cards"]) != 4
                        or any(not isinstance(k, str) or len(k) not in (0,8,14,20) for k in d["cards"])
                        or (not any(d["cards"][:2]) and (d["arm"] or any(d["cards"])))
                        or len(d["key"]) != 12 or d["arm"] not in (0, 1, 2)
                        or d["out"] not in ZEITEN[0] or d["in"] not in ZEITEN[1]
                        or d["boot"] < 0 or d["total"] < 0 or d["rev"] < 0):
                    continue
                if self.data is None or d["rev"] > self.data["rev"]:
                    self.data = d
            except (OSError, ValueError, KeyError, TypeError):
                pass
        if gefunden and self.data is None:
            raise ValueError("E04 Speicher unlesbar. Dateien sichern und pruefen.")

    def lesen(self, name):
        puffer = bytearray(3584)
        n = self.nvs.get_blob(name, puffer)
        return json.loads(bytes(memoryview(puffer)[:n]).decode())

    def sichern(self, pruefen=False):
        d = self.data
        d["rev"] += 1
        # Abwechselnd schreiben, damit beim Abbruch eine Kopie übrig bleibt.
        name = self.slots[d["rev"] % 2]
        try:
            gc.collect()
            inhalt = json.dumps(d).encode()
            if len(inhalt) > 3584:
                raise ValueError("Speicherstand zu gross")
            self.nvs.set_blob(name, inhalt)
            self.nvs.commit()
            del inhalt
            if pruefen and self.lesen(name) != d:
                raise ValueError("Kontrolle fehlgeschlagen")
            self.fehler = False
            return True
        except (OSError, MemoryError, ValueError) as e:
            d["rev"] -= 1
            self.fehler = True
            print("E02 Speichern fehlgeschlagen", e)
            return False
