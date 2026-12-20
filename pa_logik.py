# Projekt Alarmanlage | Zustände, Zeiten und Karten
# Hilfsmittel: OpenAI ChatGPT und Codex, Zustandslogik und Testfälle.
import os
from pa_config import (ALARM, ANLAUF, AUS, EINTRITT, GEHEN, SCHARF,
                       KARTENPAUSE_MS, MENUE, NAMEN, PHASEN, PIR_MS, WLAN,
                       TASTER_DARF_AUS, ZEICHEN, ZEITEN, hextext, uhr)

# Bei Eintrittszeit 0 wechselt die Anlage bei Bewegung direkt von SCHARF zu ALARM.
class Zentrale:
    def __init__(self, speicher):
        self.store = speicher
        self.d = d = speicher.data
        self.karten = d["cards"]
        # Ältere Speicherstände enthalten noch keine Namen.
        self.namen = d.setdefault("names", list(NAMEN))
        self.pin = ""
        self.versuche = 0
        self.neuer_name = ""
        d["boot"] += 1
        self.t = self.seit = self.bis = self.hinweis_bis = self.rot_bis = 0
        # Gespeicherter Zustand vor dem Neustart: aus (0), aktiv (1) oder Alarm (2).
        self.phase = (AUS, ANLAUF, ALARM)[d["arm"]]
        self.grund = "Neustart" if self.phase == ALARM else ""
        self.letzter = "-"
        self.falsch = []  # Zeit und UID der Fehlversuche bleiben im RAM.
        self.pir = False
        self.rfid = True
        self.ip = "-"
        self.ap = ""
        self.wdt = False
        self.ui = ""
        self.vorschlag = None
        self.frist = 0
        self.index = self.wahl = self.ablauf = 0
        self.meldung = ("", "")
        self.log("Start / " + PHASEN[self.phase])
        if not any(self.karten[:2]):
            print("Erster Start: Admin-Karte auflegen und Taster kurz druecken.")

    def einrichten(self, uid, key):
        # Erste Karte erst nach der Bestätigung speichern.
        if not self.rfid or self.t >= self.frist or key == 2:
            self.vorschlag = None
        if not self.rfid or key == 2:
            return
        if uid:
            if self.vorschlag and self.vorschlag != uid:
                self.vorschlag = None
                self.info("Andere Karte", "Neu auflegen")
                return
            self.hinweis_bis = 0
            self.vorschlag = uid
            self.frist = self.t + 15000  # 15 Sekunden zum Bestätigen
            return
        if key != 1 or not self.vorschlag:
            return
        self.karten[0] = hextext(self.vorschlag)
        self.vorschlag = None
        if not self.store.sichern(pruefen=True):
            self.karten[0] = ""
            self.info("E02 Speicher", "Neu auflegen", 3000)
            return
        self.letzter = self.namen[0]
        # Zweite Kopie mit dem Logeintrag aktualisieren
        self.log("Administrator angelegt")
        self.info(self.namen[0], "Gespeichert", 2200)

    # Die Laufzeit beginnt bei jedem Neustart wieder bei null.
    def log(self, text):
        print(uhr(self.t // 1000), text)
        log = self.d["log"]
        log.append([self.d["boot"], self.t // 1000, text])
        if len(log) > 50:
            log.pop(0)
        self.store.sichern()

    def info(self, a, b="", dauer=1500):
        self.meldung = (a, b)
        self.hinweis_bis = self.t + dauer

    # Nur den Wechsel in ALARM zählen, auch wenn der PIR länger aktiv bleibt.
    def status(self, p, text, dauer=0):
        self.phase, self.seit = p, self.t
        self.bis = self.t + dauer
        self.seite("")
        self.d["arm"] = 2 if p == ALARM else int(p != AUS)
        if p == ALARM:
            self.d["total"] += 1
            self.grund = text
        elif p == AUS:
            self.rot_bis = 0  # Beim Ausschalten das Fehlerblinken beenden.
            self.grund = ""
        self.log(text)

    def ablehnen(self, uid):
        # Die gleiche Karte kann beim Vorhalten mehrmals gelesen werden.
        if self.phase == ALARM:
            return
        # Andere Karten bleiben während der Pause lesbar.
        for zeit, karte in self.falsch:
            if uid == karte and self.t - zeit < KARTENPAUSE_MS:
                return
        # Drei Fehlversuche in 60 Sekunden lösen auch in AUS einen Alarm aus.
        self.falsch = [eintrag for eintrag in self.falsch if self.t - eintrag[0] < 60000]
        self.falsch.append((self.t, uid))
        self.rot_bis = self.t + 720
        if len(self.falsch) >= 3:
            self.status(ALARM, "Manipulation")
            self.falsch = []
        else:
            self.log("Karte abgelehnt")
            self.info("Karte unbekannt", dauer=KARTENPAUSE_MS)

    def seite(self, name, dauer=30000):
        self.pin = self.neuer_name = ""
        self.ui = name
        self.ablauf = self.t + dauer
        self.hinweis_bis = 0

    def fertig(self, text):
        self.seite("")
        self.log(text)
        self.info(text[:16], "Gespeichert" if not self.store.fehler else "E02 Speicher")

    def aendern(self, platz, karte, name, text):
        # Bei einem Schreibfehler werden Name und Kennung zurückgesetzt.
        alt = self.karten[platz], self.namen[platz]
        self.karten[platz], self.namen[platz] = karte, name
        self.seite("")
        if not self.store.sichern(pruefen=True):
            self.karten[platz], self.namen[platz] = alt
            self.info("E02 Speicher", "Bitte pruefen")
            return "error"
        if alt[0] and self.letzter == alt[1]:
            self.letzter = name if karte else "-"
        self.fertig(text)
        return "error" if self.store.fehler else "ok"

    def entfernen(self, i):
        # Mindestens eine Admin-Karte muss erhalten bleiben.
        if i < 2 and not self.karten[1-i]:
            return "last"
        return self.aendern(i, "", NAMEN[i], "Entfernt " + self.namen[i])

    # Die Rechte hängen vom Kartenplatz ab. Umbenennen ändert sie nicht.
    def verwalten(self, pin, i, aktion, name):
        # Freigabe nur im ersten Menübild nach der Admin Karte.
        if (self.phase != AUS or self.ui != "menue" or not self.rfid
                or self.t >= self.ablauf or not self.pin):
            return "locked"
        if pin != self.pin:
            self.versuche += 1
            if self.versuche >= 3:  # 3x falsche PIN, neu anmelden
                self.seite("")
                self.info("Web gesperrt", "Neu anmelden")
                return "locked"
            return "pin"
        karte = self.karten[i]
        if karte and aktion == "delete":
            return self.entfernen(i)
        name = name.strip()
        if not name or len(name) > 13 or any(c not in ZEICHEN for c in name.lower()):
            return "name"
        for j in range(4):
            if i != j and name.lower() in (self.namen[j].lower(), NAMEN[j].lower()):
                return "duplicate"
        if karte and aktion == "rename":
            return self.aendern(i, karte, name, "Platz %d / " % (i+1) + name)
        if not karte and aktion == "add":
            self.wahl = i
            self.seite("lernen", 15000)
            self.neuer_name = name
            return "scan"
        return "format"

    # Die UID identifiziert eine Karte. Eine Kopie mit derselben UID wäre ebenfalls gültig.
    def benutzer(self, uid):
        if self.ui == "lernen":
            if uid in self.karten:
                self.info("Schon bekannt", self.namen[self.karten.index(uid)])
                return
            if self.karten[self.wahl]:
                self.seite("")
                return
            name = self.neuer_name or self.namen[self.wahl]
            self.aendern(self.wahl, uid, name, "Gelernt " + name)
            return
        if uid not in self.karten:
            self.ablehnen(uid)
            return
        i = self.karten.index(uid)
        name = self.namen[i]
        self.letzter = name
        if self.phase != AUS:
            self.status(AUS, "Aus / " + name)
            self.info("Anlage aus", name)
        elif self.ui == "login":
            if i < 2:
                self.index = 0
                self.seite("menue", 60000)  # Web-PIN für maximal 60 Sekunden
                if self.ip != "-":
                    self.versuche = 0
                    self.pin = "%06d" % (int(hextext(os.urandom(3)), 16) % 1000000)
                self.log("Admin / " + name)
            else:
                self.info("Nur fuer Admin", name)
        elif not self.ui:
            self.info("Karte erkannt", name)
            self.log("Karte / " + name)

    def menue(self, key):
        self.pin = ""
        self.ablauf = self.t + 30000
        if self.ui == "menue":
            if key == 1:
                self.index = (self.index + 1) % len(MENUE)
                return
            self.wahl = 0
            i = self.index
            if i in (2, 3):
                self.wahl = ZEITEN[i-2].index(self.d[("out", "in")[i-2]])
            self.seite(("neu", "loeschen", "zeit", "zeit", "log", "pir",
                        "led", "diag", "wlan", "null", "")[i])
        elif self.ui in ("neu", "loeschen"):
            if key == 1:
                self.wahl = (self.wahl + 1) % 5
            elif self.wahl == 4:
                self.seite("menue")
            elif self.ui == "neu":
                if self.karten[self.wahl]:
                    self.info("Platz belegt", "Anderen waehlen")
                else:
                    self.seite("lernen", 15000)
            elif not self.karten[self.wahl]:
                self.info("Platz ist leer")
            # Letzte Admin-Karte schützen.
            elif self.wahl < 2 and not self.karten[1-self.wahl]:
                self.info("Letzter Admin", "Geschuetzt")
            else:
                self.seite("sicher")
        elif self.ui in ("sicher", "null"):
            if key == 1:
                self.seite("menue")
            elif self.ui == "null":
                self.d["total"] = 0
                self.fertig("Zaehler auf 0")
            else:
                self.entfernen(self.wahl)
        elif self.ui == "zeit":
            werte = ZEITEN[self.index-2]
            if key == 1:
                self.wahl = (self.wahl+1) % len(werte)
            else:
                feld = ("out", "in")[self.index-2]
                self.d[feld] = werte[self.wahl]
                self.fertig(("Ausgang " if feld == "out" else "Eintritt ") + str(werte[self.wahl])+" s")
        elif self.ui == "log" and key == 1:
            self.wahl = (self.wahl+1) % len(self.d["log"])
        elif self.ui == "wlan" and key == 1:
            self.wahl = (self.wahl+1) % 3
        else:
            self.seite("menue" if self.ui not in ("login", "lernen") else "")

    def tick(self, t, pir=False, key=0, uid=None, online=True):
        # t in ms, key 0 = kein Ereignis, 1 = kurz, 2 = lang
        self.t, self.pir = t, bool(pir)
        if online != self.rfid:
            self.rfid = online
            if not online:
                self.seite("")
            self.log("RFID bereit" if online else "E01 RFID offline")
        if not any(self.karten[:2]):
            self.einrichten(uid, key)
            return
        if self.ui and t >= self.ablauf:
            self.seite("")
        if uid and online:
            self.benutzer(hextext(uid))
        elif key:
            if self.phase != AUS:
                if TASTER_DARF_AUS and key == 1:
                    self.status(AUS, "Aus / Taster")
                    self.info("Anlage aus", "per Taster", 2000)
            elif self.ui:
                self.menue(key)
            elif key == 2:
                self.seite("login", 10000)
            elif t < PIR_MS:
                self.info("Bitte warten", "PIR startet")
            elif TASTER_DARF_AUS or online:
                self.status(GEHEN, "Ausgang gestartet", self.d["out"]*1000)
        if self.phase == ANLAUF and t >= PIR_MS:
            self.status(SCHARF, "Scharf nach Reset")
        elif self.phase == GEHEN and t >= self.bis:
            self.status(SCHARF, "Scharf")
        # Ein fallender PIR-Pegel quittiert keinen Alarm.
        if self.phase == SCHARF and pir:
            if self.d["in"]:  # Ohne Eintrittszeit sofort auslösen.
                self.status(EINTRITT, "Bewegung / Eintritt", self.d["in"]*1000)
            else:
                self.status(ALARM, "Bewegungsalarm")
        elif self.phase == EINTRITT and t >= self.bis:
            self.status(ALARM, "Bewegungsalarm")

    # Aufrunden, damit die letzte Sekunde als 1 angezeigt wird.
    def rest(self):
        ende = self.bis if self.phase in (GEHEN, EINTRITT) else PIR_MS
        return max(0, (ende-self.t+999)//1000)

    def ton(self):
        if self.phase == GEHEN:
            # 150 ms piepsen, 850 ms ruhe. Sonst rennt man schon beim Rausgehen.
            return self.t < self.bis and (self.t - self.seit) % 1000 < 150
        return self.phase == ALARM

    def gruen(self):
        # Optionale Betriebsanzeige. Im Alarm leuchtet nur die rote LED.
        return self.phase == SCHARF

    def led(self):
        dt = self.t-self.seit
        if self.phase == ALARM:
            return dt % 1000 < 125 or 235 <= dt % 1000 < 365
        if self.t < self.rot_bis:
            return (self.rot_bis-self.t) % 240 > 120
        if self.ui == "led":
            return self.t % 600 < 300
        if not self.rfid or self.store.fehler:
            return self.t % 2600 < 800 and self.t % 200 < 100
        if self.phase in (GEHEN, EINTRITT):
            p = 250 if self.rest() <= 3 or self.phase == EINTRITT else 900
            return dt % p < p//2
        return self.phase == SCHARF and dt % 5000 < 100

    # E01 Leser, E02 Speichern, E03 WLAN. E04 wird schon beim Start abgefangen.
    def fehler(self):
        return ("" if self.rfid else "E01 ") + ("E02 " if self.store.fehler else "") + ("E03" if WLAN and self.ip == "-" else "")

    def anzeige(self):
        t, u, j = self.t, self.ui, self.wahl
        if self.phase == ALARM:
            return ("Alarm", self.grund if (t//2100)%2 == 0 else "Zeit "+uhr((t-self.seit)//1000))
        if self.phase in (GEHEN, EINTRITT):
            n = min(16, 16*(t-self.seit)//max(1,self.bis-self.seit))
            return ("%s %2ds" % (PHASEN[self.phase], self.rest()), chr(255)*n+"."*(16-n))
        if not any(self.karten[:2]):
            if not self.rfid:
                return ("E01 Kartenleser", "RC522 pruefen")
            if self.vorschlag:
                return ("Karte erkannt", "Taste kurz %2ds" % ((self.frist-t+999)//1000))
            if t >= self.hinweis_bis:
                return ("Admin einrichten", "Karte auflegen")
        if t < self.hinweis_bis:
            if self.meldung[0] == "Karte unbekannt":
                pause = (self.hinweis_bis - t + 999) // 1000
                return (self.meldung[0], "%d/3  Pause %d s" % (len(self.falsch), pause))
            return self.meldung
        if u == "login":
            return ("Admin-Zugang", "Admin auflegen")
        if u == "menue":
            if self.pin:
                return ("Web-PIN " + self.pin, "01 " + MENUE[self.index])
            return ("ADMIN   %02d / %d" % (self.index+1, len(MENUE)), MENUE[self.index])
        if u in ("neu", "loeschen"):
            return (MENUE[self.index], "Zurueck" if j==4 else self.namen[j]+("[X]" if self.karten[j] else "[-]"))
        if u == "lernen":
            return (self.neuer_name or self.namen[j], "Karte auflegen")
        if u in ("sicher", "null"):
            return (self.namen[j], "Loeschen? Lang") if u=="sicher" else ("Zaehler nullen?", "Lang = Ja")
        if u == "zeit":
            return (MENUE[self.index], "%d s / lang: OK" % ZEITEN[self.index-2][j])
        if u == "log":
            b,s,txt = self.d["log"][-1-j]
            lauf = txt + "   "
            start = (t//420) % len(lauf) if len(txt) > 16 else 0
            return ("B%d %s"%(b,uhr(s)), (lauf+lauf)[start:start+16])
        if u == "wlan":
            if not self.ap or self.ip == "-":
                return ("WLAN", "Offline")
            return (("WLAN / Projekt", "Alarmanlage"), ("WLAN Passwort", self.d["key"]),
                    ("Browser / http", self.ip))[j]
        if u == "pir":
            return ("PIR / GPIO 33", "Bewegung" if self.pir else "Ruhe")
        if u == "led":
            return ("LED / GPIO 25", "Blinktest")
        if u == "diag":
            return ("Diagnose", self.fehler() or "Keine Fehler")
        if not self.rfid:
            return (PHASEN[self.phase], "E01 RC522 fehlt")
        if self.store.fehler:
            return (PHASEN[self.phase], "E02 Speicher")
        if t < PIR_MS:
            return ("PIR startet", "Noch %2d s" % self.rest())
        return (PHASEN[self.phase], "Alarme %03d" % self.d["total"])

    # Die Webansicht erhält keine UIDs, keine PIN und keinen WLAN-Schlüssel.
    def daten(self):
        phase = PHASEN[self.phase]
        rest = self.rest() if self.phase != ALARM else 0
        if not any(self.karten[:2]):
            phase = "BESTAETIGEN" if self.vorschlag else "EINRICHTEN"
            rest = (self.frist-self.t+999)//1000 if self.vorschlag else 0
        return dict(phase=phase, rest=rest, sec=self.t//1000,
                    age=(self.t-self.seit)//1000, count=self.d["total"], user=self.letzter,
                    pir=self.pir, reader=self.rfid, cause=self.grund, errors=self.fehler(),
                    boot=self.d["boot"], entry=self.d["in"], exit=self.d["out"],
                    users=[[self.namen[i], bool(self.karten[i])] for i in range(4)],
                    unlock=max(0, (self.ablauf-self.t+999)//1000) if self.pin else 0,
                    learn=self.wahl+1 if self.ui == "lernen" else 0,
                    menu=bool(self.ui), wdt=self.wdt, rev=self.d["rev"])
