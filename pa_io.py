# Projekt Alarmanlage | Bauteile und Hauptschleife
# Hilfsmittel: OpenAI ChatGPT und Codex, Treiber, Tontest und Fehlersuche.
# Taster an GPIO 32 gegen Masse, PIR an 33, rote LED mit Vorwiderstand an 25.
# GPIO 26 über 1 kΩ an die Basis des S8050, kein Summer direkt am Pin.
# Keyestudio Projekt 13, bei uns GPIO 26 statt 15, zusätzlich Pulldown und Diode
# https://docs.keyestudio.com/projects/KS5012/en/latest/docs/4-Python-Tutorial.html
# LCD RS 13, E 14, D4-D7 auf 16, 17, 21, 22
# RC522 SDA 27, RST 4, SCK 18, MOSI 23, MISO 19, 3.3V

# technischer Abgleich: MicroPython ESP32, Pins und SPI | https://docs.micropython.org/en/latest/esp32/quickref.html
from machine import Pin, SPI
from time import ticks_ms, ticks_diff, sleep_ms, sleep_us


from pa_config import (AUS, TITEL, WLAN, WATCHDOG, GRUEN_PIN, BUZZER_PIN, BUZZER_HZ, BUZZER_TEST)
from pa_logik import Zentrale

# technischer Abgleich: HD44780U, 4-Bit-Betrieb | https://www.sparkfun.com/datasheets/LCD/HD44780.pdf
class Anzeige:
    # LCD im 4-Bit-Modus, RW an GND
    def __init__(self):
        self.rs = Pin(13, Pin.OUT, value=0)
        self.en = Pin(14, Pin.OUT, value=0)
        self.daten = [Pin(n, Pin.OUT, value=0) for n in (16, 17, 21, 22)]
        self.alt = [None, None]
        sleep_ms(55)
        for n in (3, 3, 3, 2):
            self.halbbyte(n)
            sleep_ms(5)
        for befehl in (0x28, 0x08, 0x01, 0x06, 0x0C):
            self.senden(befehl, 0)
            sleep_ms(3)

    def halbbyte(self, wert):
        for i, pin in enumerate(self.daten):
            pin.value((wert >> i) & 1)
        sleep_us(2)
        self.en.on()
        sleep_us(2)
        self.en.off()
        sleep_us(2)

    # RS unterscheidet Befehle (0) und Zeichen (1).
    def senden(self, wert, rs):
        self.rs.value(rs)
        self.halbbyte(wert >> 4)
        self.halbbyte(wert & 15)
        sleep_us(60)

    def text(self, oben, unten):
        for i, zeile in enumerate((oben, unten)):
            # Kürzere Texte mit Leerzeichen auffüllen, damit keine alten Zeichen stehen bleiben.
            zeile = (zeile + " " * 16)[:16]
            # Nur geänderte Zeilen schreiben
            if zeile != self.alt[i]:
                self.senden(0x80 if i == 0 else 0xC0, 0)
                for zeichen in zeile:
                    self.senden(ord(zeichen), 1)
                self.alt[i] = zeile


# technischer Abgleich: Register und SPI | NXP https://www.nxp.com/docs/en/data-sheet/MFRC522.pdf
class RC522:
    # ISO 14443A, UID mit 4, 7 oder 10 Bytes
    def __init__(self):
        self.cs = Pin(27, Pin.OUT, value=1)
        self.rst = Pin(4, Pin.OUT, value=0)
        # Bei 0x00 zuerst MISO und GND prüfen. Am ersten Aufbau waren sie vertauscht.
        self.spi = SPI(2, baudrate=1000000, polarity=0, phase=0,
                       sck=Pin(18), mosi=Pin(23), miso=Pin(19))
        sleep_ms(5)
        self.rst.on()
        sleep_ms(60)
        self.version = self.lesen(0x37)
        self.online = self.version not in (0, 255)
        if not self.online:
            return
        # Empfangstimer auf ca. 25 ms setzen, antenne einschalten
        for reg, wert in ((0x2A, 0x80), (0x2B, 0xA9), (0x2C, 3),
                          (0x2D, 0xE8), (0x15, 0x40), (0x11, 0x3D)):
            self.schreiben(reg, wert)
        self.schreiben(0x14, self.lesen(0x14) | 3)
        sleep_ms(10)

    # Beim Lesen wird Bit 7 der Registeradresse gesetzt.
    def schreiben(self, reg, wert):
        self.cs.off()
        try:
            self.spi.write(bytes((reg << 1, wert)))
        finally:
            self.cs.on()

    def lesen(self, reg):
        self.cs.off()
        try:
            self.spi.write(bytes((0x80 | (reg << 1),)))
            return self.spi.read(1, 0)[0]
        finally:
            self.cs.on()

    def austausch(self, befehl, letzte_bits=0):
        self.schreiben(0x01, 0)        # Idle
        self.schreiben(0x04, 0x7F)     # IRQ-Flags löschen
        self.schreiben(0x0A, 0x80)     # FIFO leeren
        for b in befehl:
            self.schreiben(0x09, b)
        self.schreiben(0x0D, letzte_bits)
        self.schreiben(0x01, 0x0C)     # Transceive
        self.schreiben(0x0D, 0x80 | letzte_bits)
        start = ticks_ms()
        while ticks_diff(ticks_ms(), start) < 40:
            irq = self.lesen(0x04)
            if irq & 0x30:
                break
            if irq & 1:
                return None
            sleep_us(170)
        else:
            return None
        if self.lesen(0x06) & 0x1F:
            return None
        anzahl = self.lesen(0x0A)
        if not 1 <= anzahl <= 64 or self.lesen(0x0C) & 7:
            return None
        return bytes([self.lesen(0x09) for _ in range(anzahl)])

    @staticmethod
    def mit_crc(daten):
        # CRC_A, Low-Byte zuerst
        crc = 0x6363
        for b in daten:
            crc ^= b
            for _ in range(8):
                crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
        return daten + bytes((crc & 255, crc >> 8))

    # bei längeren UIDs kommen noch weitere blöcke
    def karte(self):
        antwort = self.austausch(b"\x26", 7)  # REQA
        if not antwort or len(antwort) != 2:
            return None
        uid = b""
        for stufe in (0x93, 0x95, 0x97):
            block = self.austausch(bytes((stufe, 0x20)))
            if not block or len(block) != 5:
                return None
            if block[4] != (block[0] ^ block[1] ^ block[2] ^ block[3]):
                return None
            auswahl = self.mit_crc(bytes((stufe, 0x70)) + block)
            sak = self.austausch(auswahl)
            if not sak or len(sak) != 3 or self.mit_crc(sak[:1]) != sak:
                return None
            if sak[0] & 4:
                if block[0] != 0x88:
                    return None
                uid += block[1:4]
            else:
                uid += block[:4]
                # karte pro Auflegen nur einmal zählen
                self.austausch(self.mit_crc(b"\x50\x00"))
                return uid
        return None


# pullup, gedrückt = 0
class Taste:
    def __init__(self):
        self.pin = Pin(32, Pin.IN, Pin.PULL_UP)
        self.stabil = self.roh = self.pin.value()
        self.seit = self.flanke = 0
        self.lang = not self.roh

    # Den kurzen Druck erst beim Loslassen melden. Sonst würde der Menüaufruf scharfschalten.
    def lesen(self, t):
        wert = self.pin.value()
        if wert != self.roh:
            self.roh, self.flanke = wert, t
        # Den Pegel erst nach 35 ms übernehmen.
        if self.stabil != wert and t-self.flanke >= 35:
            self.stabil = wert
            if not wert:
                self.seit, self.lang = t, False
            elif not self.lang:
                return 1
        # Ein langer Druck erzeugt nur ein Ereignis.
        if not self.stabil and not self.lang and t-self.seit >= 1200:
            self.lang = True
            return 2
        return 0


# Passiver Summer, GPIO 26. De ESP macht diesmal selber Musik.
# https://docs.micropython.org/en/latest/library/machine.PWM.html
# https://docs.micropython.org/en/latest/library/machine.Pin.html
class Summer:
    def __init__(self):
        self.pwm = self.tastgrad = None
        self.aktiv = False
        self.retry = 0
        self.aus()

    def starten(self):
        from machine import PWM
        pin = Pin(BUZZER_PIN, Pin.OUT, value=0)
        try:
            self.pwm = PWM(pin, freq=BUZZER_HZ, duty_u16=0)
        except (TypeError, ValueError):
            # ältere MicroPython-Versionen haben nur duty()
            self.pwm = PWM(pin, freq=BUZZER_HZ, duty=0)
        if hasattr(self.pwm, "duty_u16"):
            self.tastgrad, self.halb = self.pwm.duty_u16, 32768
        else:
            self.tastgrad, self.halb = self.pwm.duty, 512

    def setzen(self, ein, t=0):
        if not ein:
            self.retry = 0
        if self.aktiv == ein or t < self.retry:
            return
        try:
            neu = self.pwm is None
            if neu:
                self.starten()
            # in den Pausen nur stummschalten. PWM bleibt eingerichtet.
            self.tastgrad(self.halb if ein else 0)
            self.aktiv = ein
            if neu:
                print("PWM bereit | GPIO", BUZZER_PIN, "|", BUZZER_HZ, "Hz")
        except Exception as e:
            self.aus()
            self.retry = t + 1000
            print("PWM Fehler:", repr(e))

    def aus(self):
        # erst bei Stop oder Fehler den Kanal ganz freigeben
        self.aktiv = False
        if self.pwm is not None:
            try:
                self.tastgrad(0)
            except Exception as e:
                print("Summer aus:", e)
            try:
                self.pwm.deinit()
            except Exception as e:
                print("PWM stoppen:", e)
            self.pwm = self.tastgrad = None
        try:
            Pin(BUZZER_PIN, Pin.OUT, value=0)
        except Exception as e:
            print("Summer GPIO:", e)


def tontest(buzzer, lcd):
    # Nur beim Start mit gedrücktem Taster. Erst von Hand takten, dann mit PWM.
    print("Tontest 1/2 | zwei kurze Toene ohne PWM")
    lcd.text("Tontest 1/2", "2x kurz / GPIO")
    pin = Pin(BUZZER_PIN, Pin.OUT, value=0)
    try:
        for _ in range(2):
            for _ in range(300):
                pin.on()
                sleep_us(250)
                pin.off()
                sleep_us(250)
            sleep_ms(250)
    finally:
        pin.off()
    print("Tontest 2/2 | ein langer Ton mit PWM")
    lcd.text("Tontest 2/2", "1x lang / PWM")
    buzzer.setzen(True)
    sleep_ms(1000)
    buzzer.setzen(False)
    print("Tontest beendet")


# technischer Abgleich: ticks_ms und ticks_diff | https://docs.micropython.org/en/latest/library/time.html
def laufen(speicher, web):
    buzzer = Summer()
    lcd = Anzeige()
    lcd.text(*TITEL.split(" ", 1))
    led = Pin(25, Pin.OUT, value=1)
    gruen = Pin(GRUEN_PIN, Pin.OUT, value=0) if GRUEN_PIN is not None else None
    pir = Pin(33, Pin.IN, Pin.PULL_DOWN)
    taste = Taste()
    sleep_ms(300)
    led.off()
    z = Zentrale(speicher)
    z.ip, z.ap = web.ip, web.name
    if WLAN and z.ip == "-":
        z.log("E03 WLAN offline")
    r = RC522()
    print("RC522 Version: 0x%02X" % r.version)
    lcd.text("RC522 %02X / PIR" % r.version, "WLAN bereit" if z.ip != "-" else "Lokal")
    wdt = None
    if WATCHDOG:
        from machine import WDT
        wdt = WDT(timeout=10000)
        z.wdt = True
    print("Zeiten | Ausgang", z.d["out"], "s | Eintritt", z.d["in"], "s")
    print("Kartenplaetze:", sum(1 for k in z.karten if k), "| Startzeit PIR: 60 s")
    t, poll, pruefen, fehler, display = 0, 0, 1000, 0, 0
    letzte_karte = None
    gelesen = -1000
    try:
        if z.phase == AUS and taste.roh == 0:
            try:
                tontest(buzzer, lcd)
            except Exception as e:
                buzzer.aus()
                print("Tontest abgebrochen:", repr(e))
        elif z.phase == AUS and BUZZER_TEST:
            print("Testton", BUZZER_HZ, "Hz")
            buzzer.setzen(True)
            sleep_ms(1000)
            buzzer.setzen(False)
        vorher = ticks_ms()
        # wenn vor dem reset schon alarm war, direkt wieder ein
        buzzer.setzen(z.ton())
        while True:
            jetzt = ticks_ms()
            # falls ticks_ms wieder bei 0 anfängt
            t += ticks_diff(jetzt, vorher)
            vorher = jetzt
            # Watchdog zurücksetzen
            if wdt:
                wdt.feed()
            uid = None
            try:
                # Leser alle 1,5 s prüfen
                if t >= pruefen:
                    pruefen = t+1500
                    if not r.online:
                        r.spi.deinit()
                        r = RC522()
                        fehler = 0
                    else:
                        v = r.lesen(0x37)
                        fehler = fehler+1 if v in (0,255) or v != r.version else 0
                        if fehler >= 2:
                            r.online = False
                if r.online and t >= poll:
                    poll = t+90
                    neu = r.karte()
                    if neu:
                        # Dieselbe Karte beim Vorhalten nur einmal melden.
                        if neu != letzte_karte or t-gelesen > 800:
                            uid = neu
                        letzte_karte, gelesen = neu, t
            except OSError:
                r.online = False
            # Eingänge auswerten und Ausgänge setzen
            bewegung = pir.value()
            if bewegung != z.pir:
                print("PIR:", bewegung)
            z.tick(t, bewegung, taste.lesen(t), uid, r.online)
            ton = z.ton()
            if ton and not buzzer.aktiv and t >= buzzer.retry:
                display = t  # LCD und Ton im selben Durchlauf aktualisieren.
            buzzer.setzen(ton, t)
            led.value(int(z.led()))
            if gruen is not None:
                gruen.value(int(z.gruen()))
            if t >= display:
                lcd.text(*z.anzeige())
                display = t+80
            if z.ip != "-":
                web.tick(z)
            sleep_ms(5)
    finally:
        buzzer.aus()  # Auch bei Ctrl+C muss der Ton enden.
        led.off()
        if gruen is not None:
            gruen.off()
        r.spi.deinit()
