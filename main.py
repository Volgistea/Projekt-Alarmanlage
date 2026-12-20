# Projekt Alarmanlage | Pedro Schwarz und Elias Jäggi
# Hilfsmittel: OpenAI ChatGPT und Codex, Startreihenfolge und WLAN-Diagnose.
# Erststart: Karte vorhalten und mit dem Taster bestätigen.
# Isabel, die zuesatzaufgab isch diesmal für dich. 5x auf «Alarmanlage» tippe / clicke

# Die vier pa_*.py zuerst auf den ESP kopieren, main.py zuletzt. Dann EN drücken.
# Im lokalen WLAN im Browser http://192.168.4.1/ öffnen.

# Kurz drücken zum Einschalten. Nochmals kurz drücken oder Karte zeigen zum Ausschalten.
# Admin-Menü in AUS: 1,2 s gedrückt halten und Admin-Karte vorhalten.
# kurz = weiter, lang = bestätigen


import gc, sys
from machine import unique_id
from time import sleep_ms
from pa_config import (TITEL, WLAN, BT_RAM_FREIGEBEN, BUZZER_PIN, BUZZER_HZ,
                       hextext, Speicher)

# Neben dem freien RAM ist der grösste zusammenhängende Block für das WLAN wichtig.
def ram(phase):
    gc.collect()
    try:
        import esp32
        teile = esp32.idf_heap_info(esp32.HEAP_DATA)
        print("RAM", phase, "| IDF frei:", sum(h[1] for h in teile),
              "| groesster Block:", max(h[2] for h in teile))
    except (ImportError, AttributeError, ValueError, OSError, MemoryError):
        pass
    gc.collect()


def vorbereiten():
    if BT_RAM_FREIGEBEN:
        try:
            import esp32
            if hasattr(esp32, "bt_controller_mem_release"):
                esp32.bt_controller_mem_release()
                print("Bluetooth-RAM freigegeben")
        except (ImportError, OSError, RuntimeError, ValueError, MemoryError):
            pass



# technischer Abgleich: WLAN | https://docs.micropython.org/en/latest/library/network.WLAN.html
def funk(z):
    import network
    wlan = network.WLAN
    z.schritt = "Access Point starten"
    ram("vor WLAN")
    z.modul = ap = wlan(wlan.IF_AP if hasattr(wlan, "IF_AP") else network.AP_IF)
    # Eine bestehende WLAN-Sitzung vor dem Start sauber beenden.
    if ap.active():
        ap.active(False)
        sleep_ms(300)
    z.ap = TITEL
    auth = getattr(wlan, "SEC_WPA2", getattr(network, "AUTH_WPA2_PSK", 3))
    z.schritt = "WLAN einrichten"
    fehler = (TypeError, ValueError, OSError, RuntimeError)
    # WPA2 anfordern
    # Je nach MicroPython-Version heisst der Parameter essid oder ssid.
    def konfigurieren():
        try:
            ap.config(essid=z.ap, authmode=auth, password=z.data["key"], channel=6)
        except fehler:
            ap.config(ssid=z.ap, security=auth, key=z.data["key"], channel=6)
    try:
        konfigurieren()
    except fehler:
        ap.active(True)
        konfigurieren()
    if not ap.active():
        ap.active(True)
    z.schritt = "WLAN-Schutz pruefen"
    try:
        sicher = ap.config("security")
    except fehler:
        sicher = ap.config("authmode")
    if sicher not in (3, 7, auth):
        raise ValueError("WLAN-Schutz nicht bestaetigt")
    z.schritt = "IP-Adresse abwarten"
    for _ in range(30):
        sleep_ms(100)
        ip = ap.ifconfig()[0]
        if ap.active() and ip and ip != "0.0.0.0":
            break
    else:
        raise OSError("Keine lokale IP")

    print("WLAN:", z.ap, "| Modus:", sicher)
    print("WLAN-Schluessel am LCD unter Admin / WLAN-Info")
    print("Adresse: http://" + ip + "/")
    return ip


def abschalten(s):
    if s.modul is not None:
        try:
            s.modul.active(False)
        except (RuntimeError, OSError):
            print("WLAN-Stopp fehlgeschlagen. Bitte EN druecken.")


# Wenn das WLAN streikt, bleiben Taster und Karte brauchbar.
class Offline:
    ip, name = "-", ""


def starten():
    print(TITEL)
    print("WLAN V3 | GPIO", BUZZER_PIN, "|", BUZZER_HZ, "Hz")
    print("MicroPython:", sys.version)
    if WLAN:
        vorbereiten()
    try:
        s = Speicher()
    except (ValueError, OSError) as e:
        print("E04", e)
        from pa_io import Anzeige
        Anzeige().text("E04 Speicher", "Thonny pruefen")
        raise
    print("Board:", hextext(unique_id()[-2:]).upper(), "| Karten:", sum(1 for k in s.data["cards"] if k))
    web = None
    ip = "-"
    try:
        if WLAN:
            try:
                gc.collect()
                ip = funk(s)
                ram("nach WLAN")
            except Exception as e:
                print("E03", s.schritt, repr(e))
                abschalten(s)
                ram("nach E03")

        # Erst jetzt die grösseren Module übersetzen. Der Funk braucht seinen RAM zuerst.
        # https://docs.micropython.org/en/latest/reference/constrained.html
        gc.collect()
        try:
            import pa_logik
            gc.collect()
            import pa_io
        except MemoryError:
            if ip == "-":
                raise
            print("E03 RAM knapp, zweiter Versuch ohne WLAN")
            abschalten(s)
            ip = "-"
            gc.collect()
            import pa_logik
            gc.collect()
            import pa_io

        if ip != "-":
            try:
                gc.collect()
                from pa_web import Web
                web = Web()
                web.ap = s.modul
                web.starten(ip)
                web.ip, web.name = ip, s.ap
                print("[1/3] WLAN bereit. Auf Verbindung warten.")
            except Exception as e:
                print("E03 Webserver", repr(e))
                if web is not None:
                    web.stop()
                abschalten(s)
                web = None
        gc.collect()
        pa_io.laufen(s, web if web is not None else Offline())
    finally:
        if web is not None:
            web.stop()
        else:
            abschalten(s)


if __name__ == "__main__":
    starten()
