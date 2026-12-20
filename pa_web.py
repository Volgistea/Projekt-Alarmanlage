# Projekt Alarmanlage | Webseite und lokale Benutzerverwaltung
# Hilfsmittel: OpenAI ChatGPT und Codex, Weboberfläche und HTTP-Server.
import os, json, binascii, gc

# Die Webdaten stehen am Dateiende und werden erst auf Anfrage gelesen.
# Pro Block höchstens 384 Byte dekodieren.
HTML_LEN = 6496
BILD_LEN = 9444
ANHANG_LEN = 21396


# Ein offener Dateizeiger reicht für die gesamte Antwort.
class Anhang:
    def __init__(self, bild):
        self.rest = BILD_LEN if bild else HTML_LEN
        marker = b"#@WEBP" if bild else b"#@HTML"
        name = "pa_web.py"
        anfang = max(0, os.stat(name)[6] - ANHANG_LEN - 512)
        self.f = open(name, "rb")
        try:
            self.f.seek(anfang)
            while True:
                zeile = self.f.readline()
                if not zeile:
                    raise ValueError("Anhang fehlt")
                if zeile.strip() == marker:
                    break
        except:
            self.close()
            raise

    def read(self):
        if not self.rest:
            return b""
        zeile = self.f.readline()
        if not zeile.startswith(b"#|"):
            raise ValueError("Anhang unvollstaendig")
        teil = binascii.a2b_base64(zeile[2:].strip())
        if not teil or len(teil) > self.rest:
            raise ValueError("Anhang fehlerhaft")
        self.rest -= len(teil)
        return teil

    def close(self):
        self.f.close()


# GET /status und /log, POST /user für die Kartenverwaltung.
# MicroPython Socket-API: https://docs.micropython.org/en/latest/library/socket.html
class Web:
    def __init__(self):
        self.ap = self.server = self.client = None
        self.paket = None
        self.verbunden = None
        self.pruefzeit = 0
        self.http_ok = False
        self.ip, self.name = "-", ""
        self.datei = None

    def starten(self, ip):
        import socket
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((ip, 80))
        self.server.listen(3)
        self.server.setblocking(False)

    def verbindung(self, t):
        if t < self.pruefzeit:
            return
        self.pruefzeit = t + 400
        try:
            aktiv = self.ap.isconnected()
        except (AttributeError, OSError, RuntimeError, MemoryError):
            return
        if aktiv != self.verbunden:
            if aktiv:
                print("[2/3] Geraet verbunden. Jetzt die Adresse im Browser oeffnen.")
            elif self.verbunden:
                print("[1/3] Verbindung getrennt. WLAN bleibt aktiv.")
                self.http_ok = False
            self.verbunden = aktiv

    def ende(self):
        # Ein Verbindungsabbruch darf die lokale Alarmfunktion nicht stoppen.
        for quelle in (self.datei, self.client):
            if quelle is not None:
                try:
                    quelle.close()
                except OSError:
                    pass
        self.datei = None
        self.client = self.paket = None
        self.anfrage = b""

    def stop(self):
        self.ende()
        if self.server:
            try:
                self.server.close()
            except OSError:
                pass
            self.server = None
        if self.ap is not None:
            try:
                self.ap.active(False)
            except (OSError, RuntimeError):
                print("WLAN-Stopp fehlgeschlagen. ESP32 neu starten.")
            self.ap = None

    def auftrag(self, z):
        # Nur ein Auftrag pro POST. Die PIN gehört nicht in die URL.
        kopf = self.anfrage.split(b"\r\n\r\n", 1)[0]
        felder = [h[6:].strip() for h in kopf.split(b"\r\n") if h[:6].lower() == b"x-usr:"]
        if len(felder) != 1 or len(felder[0]) > 48 or any(c > 126 or c < 32 for c in felder[0]):
            return "format"
        teile = felder[0].decode().split(" ", 3)
        if len(teile) < 3 or teile[1] not in ("0", "1", "2", "3"):
            return "format"
        return z.verwalten(teile[0], int(teile[1]), teile[2], teile[3] if len(teile)==4 else "")

    def antwort(self, pfad, z, post=False):
        art = b"application/json"
        status = b"200 OK"
        if post and pfad == b"/user":
            daten = json.dumps(self.auftrag(z)).encode()
        elif post:
            status, daten = b"404 Not Found", b"{}"
        elif pfad in (b"/", b"/index.html", b"/aufsicht.webp"):
            bild = pfad == b"/aufsicht.webp"
            try:
                self.datei = Anhang(bild)
                laenge = self.datei.rest
                art = b"image/webp" if bild else b"text/html; charset=utf-8\r\nContent-Encoding: gzip"
                daten = None
            except (OSError, ValueError):
                status = b"503 Service Unavailable"
                art = b"text/plain"
                daten = b"pa_web.py vollstaendig auf den ESP32 kopieren und EN druecken."
        elif pfad == b"/status":
            daten = json.dumps(z.daten()).encode()
            if not self.http_ok:
                print("[3/3] Browser hat den Live-Status angefordert.")
                self.http_ok = True
        elif pfad == b"/log":
            daten = json.dumps(z.d["log"]).encode()
        else:
            status, daten = b"404 Not Found", b"{}"
        if daten is not None:
            laenge = len(daten)
        kopf = (b"HTTP/1.1 " + status + b"\r\nConnection: close\r\nCache-Control: no-store\r\n"
                b"Content-Type: " + art + b"\r\nContent-Length: " + str(laenge).encode() + b"\r\n\r\n")
        self.paket = [kopf] if daten is None else [kopf, daten]
        self.pos = 0
        self.anfrage = b""

    def tick(self, z):
        self.verbindung(z.t)
        try:
            if self.client is None:
                self.client, addr = self.server.accept()
                self.client.setblocking(False)
                self.anfrage = b""
                self.limit = z.t + 1300
            if z.t >= self.limit:
                self.ende()
            elif self.paket is None:
                teil = self.client.recv(512)
                if teil == b"" or len(self.anfrage) > 3000:
                    self.ende()
                elif teil:
                    self.anfrage += teil
                    if b"\r\n\r\n" in self.anfrage:
                        erste = self.anfrage.split(b"\r\n",1)[0].split()
                        if len(erste) == 3 and erste[0] in (b"GET", b"POST"):
                            self.antwort(erste[1], z, erste[0] == b"POST")
                        else:
                            self.ende()
            else:
                block = self.paket[0]
                n = self.client.write(block[self.pos:self.pos+512])
                if n:
                    self.limit = z.t + 1300
                    self.pos += n
                    if self.pos == len(block):
                        self.paket.pop(0)
                        self.pos = 0
                        if not self.paket and self.datei is not None:
                            teil = self.datei.read()
                            if teil:
                                self.paket.append(teil)
                        if not self.paket:
                            self.ende()
        except OSError as e:
            if not e.args or e.args[0] not in (11, 35, 10035):
                self.ende()
        except (ValueError, MemoryError):
            self.ende()
            gc.collect()


# Bild aus dem bereitgestellten Projektmaterial
# Die folgenden Datenblöcke gehören zur Weboberfläche. Beim Kopieren vollständig übernehmen.
#@HTML
#|H4sIAAAAAAACA6Vb3XLbRpa+11O06cQgJyDEf0mgKK9syx7P+Cdl2clWNJopEGiQsECAAUDJMqWqXEztC8zW7E1q5ya1j5C98dXqTfIk+53TjT9KzszsViUC0Og+ff7Pdxr0/j0vdrPLpRTzbBEebO3TRYRONJs0PNl+/NsGxhYyc4Q7d5JUZpPGKvPbu8Vw5CzkpHEeyItlnGQN4cZRJiNMuwi8bD7x5HngyjY/mEEUZIETtlPXCeWkSzSyIAvlwddJ/F6eZeIwdJKFE4XOTO5vq1db+2l2SdffrKfxh3YafAyimT2NE08mbYxcb01j73LtY1u7O1p+2O5ag6E4TLCPmTpR2k5lEvjjhZPMgsjujGli+9zBe1yj1QJvXTtzpitsTc/p9dbCCaI1c2zvdb/Ml/ZAXDirLL7emksHu5t+HGe4pNLNgjgyvVB4wblpZXEcpmsvSJehc2n7ofwwdsJgFrWDTC5Se+qkMgwiOX6/SrPAv2xrjdnp0oGmpjK7
#|kDIa07r2ReIsbfqDPbvmvGcusYvpeetcHBpn2Ukx0u51lx+u573KSHcHI1vpwgnDnF8vM+9HMqtOGiw/jN04jBP7/nA66o92sURJtVbDUFiz3Q6is9b11v00czK5JhnacxnM5lC81R2HMgP1NklBFmoTK1v3swAarnLY4eFEOmmcK7nb6XyJMZkkcaL3u+8MeqOum+u+24PuIawXFnqdJYE3pj9taBUjmYQiw9UiSu2unwj8f72lTaGIwFmyLF7Yu8u6PVzoXmLydIXXkXKkIJrDL7Lx1HHPZkm8ijw7S+BMSyfB7LG7SlIwuYwDWjpWzkjGUDTseXwOoSuL78uh3JN711twtFCutfeC39BZptLOb8alPsYV6wzBcSY/ZG1m2w6ln4HS3My89dLxPNJ2F2oVJFkRGCwrbCDSOAw8cd8beVPPoXVVw/dpSZVPV0o5VZtfKNtGMUIyxELP9oMkzdruPAg9E3xWHgtLfskTo2yuxpu9Fs2sPuupvd7tqYoz
#|31kE4aW9iKOYQwLTEuvCSSKB6aFTbFn3lCrL0zj0YP3UTaBYmP9D7qf9AemSrOOH8YWtohkaWcZpQN5uIyLds8txFi/JnCpg8mCjKBEd0Rt8zoEoD1WV6Xf9gT/KA6u709vr98ccRfb93miIJIKn6QxaH0jf98dV6dvOchnKdnqZYg/zEYLt7KXjHvPjU8wzG8dyFkvx7nnD3Ex2OoOR3ErXu/1O3c4Xc7Ce+23VSfZkRw5zJ0ocL1ilyv8Knc0Dz5NRngNr8nYHPTnoannVFoV/7mETyqBFsNypQiSzz+ZNNedWmrGIu6rxR50O7Ldy522HM5iNghIskd7pYbxKabEMkd3g2cjCWDY9C7L25gskpIsg+1hG2EYUanZq9h76O76jF4pgMcujYoD0NdYuSD63oeBdTom8aJk720AXm3Fpxf6gc1tUJOrzfB/K/vk2fO8HYaikTLMkPkOiWSWUwB6ThfSYJt61dvIBSuzvkdpsFqs66qIaqUF4AyIFpVwp
#|YwGnCCXZTxA7OuEmzMlOWVv2Ru4e/FxzO6xwO2QVUFXSU/2Rv+tPx/VUpabYU+nHiVzndbPRGOdOE0RclaZh7J7VTLPb93anfb3zTrnxTpkytTGGnbzil/xfb514Tua0ufBNXj99eiqqjFQ32ps6w2m3vuDwxeGbl6drHflOv9/tSR35vi+ncqc+/fjxbw/fPC3md6ajncE0zxQdfyi9DfLvjp8dvnp2alYHj56/evvm+du39dFHR8dvD4/ePn929KqgvzscdhAyOT9+1xvdol+nQgrIV/edIVJZzp3n9/xRiR0K0FXRkEIS01mryA1kfJUb7koJGm2UjuCGzmLZpPnm8PzC7OOmVQca1ejIkcZGOdUWpjw/Kv2zj/owhPHuL5N4lsg0XWs3oSWV2lwRJ5lNneZwaI72zJ2RaXX7rSptAqSbqXPD33rs1vmGhCDzTTe3KjHYmMGIqljMlrD6w1RAUkkYSUNQUxfAHPdpgKXZIxTBmLbu7TTCOKvIe32q
#|er+KK3yUDIW92jNkiH5HkWBZagClU4FKXhHq0PnuaEAjnDz06Kiz4+/t1pnjRAn0u2HMW0av4z42BC/VEG8j4HMKJSLSLPR2hu5eHQwhVAq/rZA8oX6ivSQLSm+SJSt5Wod/u37Hdwq6o+HenqOKiSfdOOHSpKsO0Eiul13ooFuHZxIBNiTcZBJqqeh2A6wUhurdkg4aRN8WFPqxO9XC/FkLI6pXC6y4LLcdsUk3wPBmKc5l7vQ9Ci1NRKB+IyjD2Mlstu1nTDBEL7KzVyM64LCey3CJNgYim5abSC/4XD8zGKEq9/SKCiYa7rLWLD+QoZf+Q22FNVSNhbB2dvxkTL7O+q3jwy5HdOhMZbi+WyidMzf9agGzKd4gYBAtV5mp8EjBnKprtQ6lskMlkWmsWUlZFaetJqhBicgqFp/uuDveYCNRje6CkDpVDXQWA+rcwGfqBYHZSxO5eIFkuGmoWorgkdtZnAmsq8iyGha97nB3V3Ky5w3yzkBV2mrCG5Ux
#|a0Or1I2hkVAe7EnfWYXZOCbWs0vbGhLegIcVDUBHGbii6F5nIHf7ep4Nj8kuq2mHcpH2Tq1MTka3smc9EguFaIcim9Vg8a+fHJBf0koV+7VjhFupwMl11RsOvb2eyknQqUwYSMW+nwLn8NR/WUAOp1lG0GgIfbTWW0LnkyIQC2nU4YPIY+xzYdXP+/V8puDoqfWXvFYtsbvbbWQSseFV9Wwo7sgK7IuicrrDkVGClLwzqfu9CsyyJp/PQQQF8rNnD3hdO5RRgIUqlTmwRoAs1Ay1roXuoMhc7JZ6ID9PKgXiQiP+mbpOiq+XTm2Kjaq8o45VxB0oacDzb53fdIdKu7crrFpQr0zU9Q3uqECicthSNc711v62Pu7bJzvReSQr5WB/3j3YBzwQdNL4KP4waXS4F8d/jYP9pQMM5E0aLweIznl39HKE63l76IzESNDELqJBdM6HmNDr0AQ8ds+7L3tiGOJu0d1td9u4ebmHieft7vcdPPXa/cb2ATg6n919
#|Qsk8oZCJAHujIWgcfCOTaYDwEb/88F9YiHdYr0XY2teWFYwWwuBcThpL5IFMQoR5j6kw2m0cHGdOkmFlr7IBm6JxkJNd8qAyHI0uD/ZhWh7M0WRDKMhZvpk6TAGPxV/NFNhz0gCcqyU8m1rSxsGW2Ecvq5YjFBvCCbNJ4yiIxMeVnwQSs2UqniVBlMqIpy8PnqcUwcJPnFlmingqLoIE/awLK4H2UzkPgYmdMBQzmck0k5mYY0FkkRhM4FvM5yHhOYsgE040Q3rGn2KOciFm6+MKGnPnYUD4K9rfVq8g0TaLhBulLA6UUilEZ98LiRirwst+xcXcIHFDKVwMd3sN4V6qazJp9MhJCg/cFTvft4diSE7Xedkd4bF4GorB9+1dsctF5GV3D4/5U+Foj+SFnK2iWbpAJpQJrASuPE/ZNYD1fvnhLxj0tP3+Id4TmFhgrN8Ql/w3UQ/qiL7R3YVOOL/xfVWaHY6nDsJiL0QMiUF7UHD6e7iojEKZbnCZ+P8v
#|JnvM5FAx2SuY7HUqTA5qTCJuO/Neh4J+OC/5eyGzj5kUs5tPYRbMpGB+a5zSmc//iddia6SRvuhRTul1XtDDdzS0dz5YdET/3Crzx+Eqncnw5mf4usohdU5cAJnsFiu40CcZXV95InIPUg9HmYbSlQyRhnGWFhnikYxW2UeZCPSfF4hZiox8DcUYLyFU3Dj4brUQj6STTCWSEUIuAJOc4xCzaerOebXJsfvWgQio12ZPHMszggqRUO8FHtRSjyomqxvrgUAoasUTvPn6+StxHi/Ei8dPxCwIMzHqlFT8m0+JkIAd4ubPhEAQBHmsU/pCGU3TSUMhBFKA2GeYoP2QyvDHfQWYC2WwLngIN2p2ue6Vs2D+IBZztM+Ym9fyhAagwodQRjOOEYQLnce5MQo+ctakAWzUQBsjw9CdS/cMnDlhSpn81kbfymkbklfoAyg3BH11wy2kugDgaAh+vYg9DOrvUnduWWFq1BAQ25XzmFIFnsV3ge/LJKpyUbh1JWEy
#|cmqIHAEfHC9lACmSMndWZyuAVeRNZVjyZSypZNvcpQgKI3rjUKpytkobOtdua08mny4tylCCKyBV2Sw+A7ZRpe8OxkOYpdZsN6jbbhwchqGsslJZM3W8zTXaVCoQ2W9VSaqWjrJG1rhV2Avs8qcc+oJJ5R2PwCjZPC/cuKOnF3Cvj4ipYuAoQQqLglQNbNOibUUAhOgDgqpT50D1rDUeoytvlrOjgF8l8FdLAgclNqhILz/wd9mDx8ffkLdumnlb06rJqKBzQ21w8LX0kligvl44yUfxAGB2LI7CwEnF725+ms2CfFNHzBPpI6Vk2TK1t7eXtC5Vyyx3vg2PB1ykL8h/moZOdAYfkSG5S7wEgkhEFGM5SjRysuBvv5PGzV99H7hKEAJ4TscLeDhXEAvZoXGwsYX45d/+AzU/1xOMqEEkjBYss4MtNExpJr6YQDEHXuwiyqLMAktHoaTbR5fPvWbgtcZbiDfwsFymk44Zch1J3uJx0hlrGmAQzBc0vl/J
#|5PKYM02cNI151wARnmPFkRsGyA/N1uQAzZJa/p5oTp4A61lRfNHEZL0dv2hXtjxAy9F52LX59VddTKzyw9MxFvhNtX4yGVJLljOPV+KLpkG4zWhZaeJOjG34ZAo3yKwLOV0aegZBPcxQIT7h+MAbIPLxFt5+XOFdVZBbKygKc93QrwSgRvPcCVeSJ0OnFrWWj/WPA/hNPt2lU41JOjk4eYmyavlhDBWm2310/i2zNjTqtL4cdcwUf06thbNsRhMEHIDnrBm1LDQdHH3Nnml0jFbLoo8YTcMmU6id6LcK6WR99PzVm+ePf/v26JVtHCVcznihYVbOx21D5TmZnDlRhHeH745tA2XcMNUBvW0c008ifLyh8328o2zC8+g4Hs9nWQD0QHXMMPPzeOwYRGA5A8Vvnx89OXpz+OrF4TtQ+5aQdEKtxco3rnOWL+aXdzBcL7ERF+YXBMR0KbY2RKH6XuT4ahl3FuKZTG5+ysTZCsHtJTef3DNez+JSzb75cUr4
#|wZ1DDhGAJYegjAYFmVWq4wnobaBXcfNJL8541zfOamFVVPREjxFEodTDO5eq0kzWWBMx0VWSn8dJIW9dmXfxkpKNieNrFd8JHb166eTk1OTGIH0dhZfK9U3wk6IpmrS7hVMDTkzg9nQ1WiZXV3rmGwygpNMjLobOH4Qumfp0leZ00a55+f2FE2RwXWQY/buYiWHku83hJPDULRGf2UYBh9At5SmcFJ+6TmQbr+RKY1sgCORRaGQKzUQAwyW2KmCYYW4J8GgbBMVSVI0FwoKzgXgEp5TkEYTOllC3z/MpOqVnG0+pdEFY4UyBZEGQQN0RMjIwTelGTsTaVhtRvNlGV0yDVHT74jtmnVdh/RQ6RR4Xj9AVwjTU6sVzgL93C7zMpCm+c1CSgTpfSJl8VEtN8fUqOkNH2eai/SfexVstkZeQSpXZGdaRn8JFoQVYcianud8UGBMqIaXi+jUBRzgDrEXRmjFN+pmBIqeyrQo4sQAaFqjEwZQl9OmnEZnOFAqB
#|5opj/qTSDjnTiiUn0uxrSB7akGTWUn356uZRp9fCdNQ7gEP4wO8ZGB9G9AhbfRMnDFujm59Ie1jxjdqEw+wOfiyDUrm/itQJhCr/abNVVKRgQp5tKbQsvefQzgdzRWiJ/fgkOH3wIL876Z6O83XKPSbk41dX99i/r66Cfao8CAcGmqgSOdKcqOnqpcKVf/etrjD3iJmrq2aw33vw4J5ipdtmZqh8oujk2zHbDw12hALyGEVCD9CzwjAcp9elSuAtcSpZI6imt5Wx32klMlslEZVgCnqLq5hWz+35pyed05wvgsSGadCOpeppd16Gwjqno42JYqFiJtXtNdPSTGfycvK749evrJTrXuBfNlOLWWgpGIAJ9yYTnVEYCuT25VKK7qGJCnqLW1ot8jwEGvSoEpgmTwO8rFrHDaOYZyEYjpDom80TCnu2wan5HuWfVzme14zkhXi9JMGazfdfdVtfGeJ//lsYXzXf7/ceGhxhsNIzhJ5B73754d/pJRtTZRIf
#|KQip9n2r1SrYqUkxCWj8tnUCbYzrLaEyMISKyNkOOg8epNZy7qQS0MlAYTJoIOETO6VQ5dMtJE1NkoVWSi3jw/LRzsqkuZocrMgjLdWj5Q7Anbmh0v9Dzr0sec4GpE0NO8UiJ4keGvXW2bBpG0zZFgMByeQsM7SxdQlBPOi1uFPskuErrqfUoKe3uxQ0+Ta1mpInmtuvdHnQKY0swWnVYlZEUcuUkms+7qSXkSsqcUa+3oyXv557qsq/ulLpJajGoLYAV4vJ+uYn23Ag6M3PthHT9ZNtrOj6ZwAxuv7VNl7T9UfbeEfXv9lGmhIUECU2nFQ8x0J8LZotuAK32M3tk5ufbn6++XTz55u/3vx487fT7Znpwti8/4l7qi1yb/uPJ5323ul6dP3FtkVnm83Cc1qtdTUbPAumfFySSqTwvHMvjkdgBtItLfbRZZAulejXvE+8RJQbnqSDAbgsbeu0Px62v8PmwvpT+3TdNbv9ggeSrr49IwyLxzcIT2qEoR0/
#|SBZNI4dcEfy2ElXwy4sgOUMFnhdnAg+Bvgs7MfpR7UHVL2qJ8dsg8eBtXKsyOjtnr9LtQbxAGvQmJ4UezcCMl2aN0YeGYZMspxr0C9QNZcAx451q6GbJZZkWUfdXYTZxyIHpMLppbJNwhrleyGweA/d8/fr4LdTFGSG118a/tt+liWFrtq6vVeb0m5oSeCJcZrTykAi4aaMZJ0Z8BmH5tWmoWocbBgTGqRWgv1p5MtWUSIUFWBzXw5mNd6LmnV5dKVsqNELsXAMNIRPLuwyuAAXZvCAOw/tB5ITh5bqEquPCVvRZplLKq22gjuXPl0BKMwBZsAxSC2oA2bVa2+8glpu0VamDIAHtN1OTPppQ3igKI6QtmnA6K7Hod0qQ2lI/VdK5vXA3ibaLaDw06EsNY2Mwdhws9O8DjcIzeT0AGLWMJ5rMaemVVAUnRcL+HYFEDuaoROMl5rbzPP/Q0GeBOcwm2JNqtLiiAw44/3/ePrj95YcfKSHojAtykHf10Hgp
#|o5tPFfQ4kzc/84EJz4F7ZLeq28Nfb41s9JuFtLkq1Dcmw7yXF8Ya1bI5NXRJUd8ESuQJXlw0jfLqirRWaJi/Z6GLYUYB12JkECqJ9JgXxJJ36rGNh3xWAMQD47dso5IlsjgDcFlXu97usGg0U0t+CLKrq26n7C4xhkYcVWV4XUh8dTXSwDX/hFbBn4oz9XrqJHSeQp8qLfWBotntdH6jpmwzM4AwXxq5rMuAJcXloZErH473ZjWXpcvRWUKuYpqGGpth0mvfp4/x5TyVoBQuI920SfFUttnRMFjM5M8KNJVvSgJ8XIjUw8cerPRpHGc5HsuVjMLEQAvyqhxV1YVqmXOK6r15ko+Xycw46nSN1kO6EPWqg8RaMBjSvHNhTy3s0cLy+MKX85APIOgDBYUvcqdGX4/iGBEZ5Uc/QExGq47yw3hW7XrmccpdvTpxZRXT0G2Qi+TaVEtOSFX0kd6kSaeQQpxYlqVPE05xQ/0eGokK+J463mTbofOhq+qvka/+
#|eNS54nZazqNsO1C1Og8SKhnlwQRKMai06CcfQcTFNK9g8cWEeabvr0n2Rh8n0mpagNcWH+tSOzQx6Hf0DNpLgbg0shgsmbY+bK8EZAqK9mMZhs07T/KEAg/3mBH+xQZStsbAFT24IHCL2Rpxlgt38NjweOlEk34xUrOJgqlLPjOilpdP1W5+mklDHVtulfIFHgtnoMDB5aET47SljiQ3jmYrp0CBR4FFc3Ufi7WId5kdZoAVKI2oU9VPCkiO5epWniO8v7OmvkS55lgfuapze6N19/mxm55PjD+snh49fcoxPM6/NIzzLwx/SP4QGV9pr+TD0ubJ1MzMxSnoTL8yxnmcZ0hU44bx1aKEug1gW6PRoC4Mf3QwMcEy4dK/SCjPv11krUzqY3SIyRNpisXfBN69eaGnvJ6+Bz7AM3eDj8J42jyBMKfmmj6H2QYZeRsD4/yfm/G/NjOuWwVBL75ALUVAfaHqed0fYbVKNacsGqTLAKAeNA19RrvMvzLxYE6X
#|tZwj07fIj/Eqa5LSiXkEdXxWYb4QrWX2O52OstpGo0Nokj4UA6nSczpZX5eJx52Q/IdT2JhYp29KyF8tE463sb1rOTQL73oj3ukWgNXo1ZcE+njHNRKS3tVM4Q5OaLuWujFdNOlQdBS30yxOpFEAWPRaqRWftbI5Il4ckW+qeFRQXqhdaNJ7wAF+dZ3jRpeAUM41Quv6dt8HZWHtnJNvTYK0hr7VF0NDb6xhH7UPOZtUIc/R/Ogj2tY6P8etUkEsgUR+istLxiq+rqvwmPcoQXatUSh7lWoHX6vGvwo9jddPnxolbifkaTyTGWSKqH+vgswK0RrgMr59cfiqwFHiiZOK4gupQLTP1Km6OqKM6CNG5OmG/HbN1i3Y3eAmf1lmzTOVNBm4MDLJwYSGHyWIUDjutEWsn5nGLz/8hVm4rgWStr65q4Jlq/CGMf3kS32e299W/wb1fwHdGsN2lDoAAA==
#@WEBP
#|UklGRtwkAABXRUJQVlA4WAoAAAAgAAAAfQEAfQEASUNDUMgBAAAAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA
#|9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADZWUDgg7iIAABAIAZ0BKn4BfgE+bTKTRyQrIaUrEyqxYA2JZ22TYRqmd5cyAeA70HYr/zNvO1FPxxAUtDd3V8yxZ7MzvRw/9xmZGf+ole+3ObGYRB6/1vzD/4Xn2u3nCfc/1augknii+Ema0n9S5WXf/8l7qEuxSCqyyB1JiTc5Mn9y5sxCx5J9SStk07GQJyW2bm4Vtzvuqe64Bdrz2PJuT3njLm0T1tBcyCZ7Wh/a4x55Bvd13uJ3sFXDN8C7rA0Vef4NSPrb/Mh2GcrAwbFx1ssC7UVKOrwxj5oxH2LL0weL5RtKFtx+xrwKoWwuwFW9PGLb+b/XYmFzFbPY80GSQ9agSI70HSAtTh68pA3hthB2
#|GEjnJ+hjvMJt3jCrP/LuBWUPSTc9lHpxhgyFIJvsQNi261nzwvfoYUKnEL4yCCXjZeM30VTDEgrInCY+oRSxH+3eCuy4BEzttQ38XhwLlRykQMtB5eheBOYhq1217+wioW7EG6kytgwqhpo3hcFE0VUBqPgh0R+tup5a0URtaxVNwdes6jtdSzKyhtn6Jaqb1ZZA+4/mhbi+6B/tOamZKbBIm8V/ii+l5kjxPdxj6Mxe22MOHZ7Zk8AvL0PcJCkEf32Lw3tlgQvCA7bOWIjGoEb1DDOIhJIZuK6FcR7ZzdsYuxbdBZ2ESBe+U48/RtcLN7tqBM+ignELW5Pbd8CUN3Q1U6TBC2EWtd2GI5er2ZEHpGPKNjseg/qyBBG5i5n8xi4/z15gyq+q2DSLbQEk5ZOF+ufp9gFMRpieW3/lwqrOADNHKwqiGypcjTIns+MsSdCx9WxufsLHqc7u30mgZHieJE4W9tgvxxWvbuQqkryT7cJrVBHSzIaxA1Rityss
#|1W6DEBbKye/XfEFmbPDp5zKrtoXnj8cE0x/P6Wf7MtMJ/NgcqGmvybDyCSPBqIsi+A75u6bpDEDj2nSgxbFQLZjXEnj3v4okPw+wQxBj2HFKr5SpVrC8SzxO1Ml1WF7NHLIi2k0OhWJp4rPJndr5P5SSZwQ9lj47iwSkC5gsgUWpB2h5+n59OjOynsmS2ZlZ7TjwOGmMExgUmXHPHrrS+qEorNwDElowgrl0OIaGthlq9XQY7ZTwN+AOvMw/TLpqbA27gBMnRA2u/JPVXuMkFvPJ1OMVcWnSLb/cRYKfgd7zoh8ZHjwDRb3N+zu6QekvdWPt5jdns/bkCgHh83mV5ZeYm4NCvIqBfKM2wDhh0sFFUV2E3QIbTtn67am5Nfiw1zQOliX/ZEKtYbeCkqZJ8G66yNaKQPVHdrjHPcwsrZHlIpkiT4SHe32sq3QvixRrqvduEI3EC+Uc23KyPLQ7EpJq1Z3wksQJv+zUeUQ6z5yeG7VZ8Kd5yLxYz28pYvi8
#|/vwjjoX5Tkrwm230gOr1AHxNLj4bK0m0zdtL9TKcjLlP5F9tmy3eCZVgKoBU3NTsaTzRf7jSXHyTbO5xt6aRsuVAZvb3RaWgZZ66xKX15jN8irsvC3hvUH81ipzHm1zLK2pPb+4TGX1d0JSdK2871bO2k24LriU8//pd8d//l3uaH2C/skVenNlqW0Ytq8KVrMig6bD1A+DYWzb5SMQVxhimvvS8k0Pcz1qau7GwaNh0KIz4Rml3hcnVnUCj5gHw998DqUFFiBR+Q93v3CZVNoMpc2fkJMTLriXhya8S+Gduy3Ly/Wj1tCUhfSf7lqU6SKNXuerZnTcACBCjP/9j0nR4HyCzgKGIXVGgAQ7J2A50PHdJWYx1FQ1QwI1Xh2Mpiyu1IIXcz8DqC6tG3SdGML+eHrbc8QFVIzX1aWf5TqnD0ZBnHywvd3P8ZyVbfq77NnzrvA7VHbrQPRCTGFzLiz+HSgIdhER8BySfpbLqznJJ4DpyjigEHDrREW5zQLHa
#|qRwjAXMHFbD8ucpUt6zFlaD/o7W7VJhkNKeLayDOMrJgU1Yp++onCnHLC1qSvm5a0hkqnsdv+ww0f3dE/3Xwb074SjxRacjQY4JmG8pQ6WezmR63noK5uOdt61G1+HidMT/je5uLvHZ1NxCy6BblBFHkIXZPk/gNol78ojIJc+9BJ+07uko0MmzkvcThk4NK7LF+BDMWR7BJzl/82ixOL3e1UXCTASZ0x7RLcGek1XM0auwgmVhZg9lUe4w9PHM7xy+ww6+LDdh/9jNqm9U7UbzcA7ndNpT4uGWjFzZYvZtnyeardZg+Yb82WoK5gwjXjFDyM8wcZj0PODYW+FNmO9ZzYYpxfc/f8lngaW48N0msLlwJP/fDCuC1NB0FnuQXs4/nQmQUgbxYWVb/pDknAOxXPlIJkoMn7xalwpMG31eQUTDTPafJPT/vOAQA2P8eYhmf8K+l3a9a+WEF8NufCywvipm4tgfsmdbwMpOQIRsns9qEinXkBAKDNBCp5H22
#|QO/YgO6quYFlApPNhPyqTr6mk5ub0Xg9bRIPCT6YWUbcHgi7d9xHQztPuJ2RW2zJ6KV/yk323LJ/HgB4y7Zt/B5Ga2I3v0c82sEHtcJtsOIAGiFvBhaL8yFghoXoO6g8FU9CHk6aE0KxAVZ/JOZ5ht3Bbvqtxv9nEdcGGgfwHIK5VNKFYrgEqZbkMKk3vD+IPS8U77HKOgN6MkZmjkNAQ1R4VtMITUU8Cg8tlk++DqmkFTsdjp3RB/VKYW6DORcnVDhB9IrhBhI2VeuAtHpIFsKT8YVfG1gfX1UN5f4R0B3YZl8/L3Dry0YtvMtIs1oDSmYmV5vdlgAysPM8bdQZTbpy7XB5LgkBm6ebN4KuluZMRS1lm1GyLooKLWrRL1uilQoCgUZ1pNlE0Bn7raHcX8vGneUzomIL0aBdzz8KcAD+/cQS2dVRqmTEReR830yb4WMXVj3gKvA/Mc8Ua+doPG9w7JLnYPBiPolvp11bMGgxibNhpLxwjpiEGPmoEEQs
#|Qiozm3rBJdJK0DJpUpNZD8mSm9FAa82rzyG8IeFvLO5hvCgqcMAIM4ayp8wUjBfmh40vTNCZBrTCvGD3Aq+NTzl8RZvUfMUyy3aCOe+2qnz8CebOfR1Sd7QdpyA4pTSfPKB5r2CdtnECA/R9NAO3sM8I/oMNi09iWlv1+myvH+1bGZlSgx0pYVzrZgdVX4Q47z1Dz2wRb3L5HFZhPSLk1Fat2QBmvPBoQmVCxuMK5gybdYdfems3w1D71peb/c0vtjwsB9HD7VxuMRleBSzTklLwDbd+SnlM0MxggEzED9ZEmGrLy/MM/PGU0rYayXJxZ6GfMzapJFDrlXW0dMCa03WQXup+nQx9w3pjQnFyYnYDMDdcLSiL7xLabdrqhdZagrHf9U9NbCRwHKXSVhbncklz3rr0dHoCsza15LItNbhw6u58GdCnz8b6LczV83OK8zb2/nd7QhaQZBSSjEP3B17I7hQwyr1ft2JktOlDvAcZoSSiS+AClngFVT/epsqC
#|MMp7SZDi53wk7gwCVis9PLED7hJoiGc6OmypwD0YILGSPo9ETc/ioktOyjWH/53WerDSkieb8lErah67wSv4YfKHeLcrtGX4M4i4Xfn8vcc7+s/AqoyXa/cu/L6MkCwkwzkTyfgDtOBpQQB4JJQ5V39HV/P+qYF5R63icg9zlAzVceLazuT0waeUZcwoMeZz8FawwrB3eIYN/kK5CllwVxXaQgTt0IGRByeuDok4RMcnCMYwh5vlJl6jj4KUi14Nlc4Em2UQuKw91d+n73K9v7JA/Hh7PbpoD8RbRLBPvII1sBITKdq0sslHnr2F+IcsuNrU/5qsIb8QUDy6m/JM9fuEm9u/r8ueNkjHP/2hgdRVlYWTpVgS9+jkQbSDZVuSyKTEilT8+bnjXdJXflVkPiWGkg+KWMYdavzF5lEsaQNADHASQ46+PBtc0JLoqhkHWU1iBYiFphLktGwi4Vol1wq5+3KirFsaRJuG55cVRkbN3lLNXnfHmYNH+cHdEN+L
#|Hdj23slqAZND22ZA+/y/l2z5nnv95HoDgJi/6dnuT0FjNfztrWAtcInisb4DsJl8fhPLO2O/ZzW/89Ph9KiY2b7mF/oZIl/vQaYXiCypW6RIXpJQYK1HJtPlMwkGrVAJDHcvK+y1G+uYqJC7phDgpCdzTQzDqk8BdzGIhsY2PTq3FVRPw8O0ESTLu/mV6EfGLZyWH+kVuINzz3naN5f4BkB3fed7aAL+BAOYgT79ZCioyd5n0ccxcLvWH+eMuYDaf+2evsb6e9F/4WKINYkjAJ4JqkbOvRaV2emNw+dvbgs/hBV+cDax1vZ0kqlIBnLGvpZ9gWeZCg+TWpwe9SIZ7X6Yza3FJziM+34dypIScDakmF9ROXMd4NqjqZNAl/28dMN8U3H1hFx+PLcJcBfWXlzui6vs868k23tALAsKugDaF7em9D9ZvsLkvG8uHOgH7/w63gg7pdIitKYAppJllFtdEB4CJbQJ+uUOEgMJLFNxQO2cq5xm7s/rqJrcQmKg
#|IJZjtPGZGwM/+AlcJWHGqjZS4HfURO4kdvdfI+XR5GLrgfAAdnB11QEe2nPY66Um3gFBUE1a5YQIuX/DMSpOeKRTTvlyJ+Pswgyg0hBcBvsv7RKIqUzTxx8n9H+v1kv1SP87PxVwBPzefqjSEmwsaPb96xHsRAjkYRnmjW+nVw5RpwFokQrZC4N/R8lI5X41oR6Cp8ThfXIwmE60ywfMUvJqBlE05HkE9JLOI9fLiy8XPiU1rP9yyFkJIPOol1tDEwZai6j4AwQl/EpPIS33RTpH2FNoDNzlaC2iCz+5Ennm998nX2E6B6t4psWwY5JvMgTYQmsEx3+sb85dnh6aWba8cNamFaYU8LIbzigBNfoRdeBI9Z0f/8tMO4rCzOoQXYh7m3qMoP6gX1SytGqAMMwzp3H+g7y6VPINBS55s/qwaPtM1w7B84dSSy+Qpe7LCJcDjiyquE1FGccNwbbQ4BJBZq0mLEuX9RucJRgYztDobu0aM4xJtXGVFRBocsEs
#|AsegfSQvwQ1nhfTy5z6PwdGDgQOAwGyoHDrJD7oVWnXXZhIaVky0i1CxNcgC4wDBcVsc4G5NcN6uKQFxreyn73GJrczLBbKcDo8zF2QfUUHBshghYmLplPA3NCMN52q0TpNL5Rgr7QHelDvVcAZOhfxLNyxwxzNIOmHnAqgZGe1Z3j8XGrqESjbS8K/wMOH30f5CKJbSK5Fqe/vnBiDtp4UOn9jhaxlIq9z0b6jceRrtZFy0yxfs5Azzpwt1q0cYIxIZMbFKDg+xcG6rIHVmlCm17gj99gOQUGVCzi/iAD6fq0UOFPNLNzUrmJdeS0uTCqBeQFShON2RCNrc1/escB/isxej4QAAFpmzUIb/yVd0JnZWCBl+Y857QGQtZzFwTMfB06okT5u1xjqYmvqiQesG9HdAHcbir/xrU/EHqG6F7p3rBYtPznoEN8qptX0Rbs+G7xUMhTMb8RFRT4tw5BZaAQiwQlvBaoJqkKJsD/ahSSISWQhqIarDD/hs+tHH
#|8AxBSPvjHjZ3soMr+1fHyK8zAs+N+o7aAgnwYK3lFsIdSi9hxYePWTH/CGZegi1fEb5dPnm6Qkdn9TMPTEs9c1vNiMAiZ/6vgmEdBxbMXwSr31s6ptL4qnpb8DSG67wddleKY1ytw7g/y8WnNAUIS6z+6FgBXnm02wt30M/rb7zxfPiNwInKhIqTySaX0Am9QjcUxYwHnasvSiVeNeU77j5sd7IPUk38YZ0jXziywnEA6dKk/WW565CkF6I1a+b23OZ6Y5wwVCzJtZSU7bk46pLRHcyu1wNG38b/KIqNRDb/Qcs00c+nQ4OoBqpwvxoydZ1vv2ThIhjaqw3JbR2K5SJMG2eBc7JWzpjA5F3fg02MyhLu5RtMi7rpm3M49hpAIN9wAwYzouYg4mmsKfjoIRR9IZSRA8ZYFD37vAJZvwvvbAtEezkbq2Z2kBmkNs19TabmlxWEGnB7BRrXGnH5wmxUHTEnvhcEchgn5WiY7QWeSToQN6sYgbZMHWkMgh0T
#|5rMJP4cV1SUILRb6mBLSXYf/YT99OJmrPJkJJKgIFnIW5acmFKyMA204kGzmHHP8xzRiQeVpSkYWbxs3WpXvHYtSO1NkPMZznJHV/WbULBVTvfgrSBlmEBfRxCsDVYnHlNdJnJ/WnE94X8IgEEcJIPctr5OZF+ijiFUbq4KzoaTIvm5L6rYikpHPeEvLJ2mhAoXB1tn262zOl8YzlL04AZ0b9gFk0iD8lbOJQWFpinIzf640jzbmQeI3CeeONRnyPXpX8bewaMeSSJVgtMznO5/4kALNgM8RWGrFF4o7qa3I7EBbK36eRAuMxIMEtBdwGrHY9YInoV3EZOr3m6HNHhXjwzzNFXfnrXeuuuAtHrf5j9Ut+Uoj+tPHYEqaWAIAs272IMJuHXz8GSLQRlPxTcGMKBOkctIJX71tw53WOQTd4BIH3D9XJblmhVfXTyDpGwfqOeuxqg3KqdRCACJyZ9+KEvDWKUaaVG2EHVg0AzBdng+xhuWmwyoa8sop5P0K
#|fqiK+TAYvXqM4zi8GHdTjEiC7WKydCLlztvlvBf3hlegAcoaTAa5w4be2BNLYLpNrsU6BwDQHJxZA+4N016j9YZ4eHLXtZMviQuZ/4q6E/IgOcvooZBlXqK5l+A8d0dLkMlsasMyTEkH/nxM20PLPYE0Fqar2wmLqvBm2TQZ34G1ZXFx0fyXKSMhVBUY6OXDGFAMsKMWLvgQw3w/7QextHbGkl2/kq5HPPnDzRAMBX6aqVenhCEnxX+53Mto7c2XAkwupLs1t7nQmu3wpYRpy9aWG75Ql0N79DemVn/XYBG+mD1poFJiddrhNZrXI5ZM9eJf2ja6QLn0PY9oiBWD9uisZAW1PXH0Wlq9/s8IvNUN8Rbph2GcBL7aQzYKyzcYFD90Wu7WzFvithyHgAw5Nh6AVCVmqXFag49wpi8cwOMJjehgtvp1hEkKvSk9NbY/k0twAEK+YTZ4CDAvg7n4tsSGXByA7ufTdKSWJZett6x6kmU9NhqIdQ+0L7v8qrfb
#|t42OO6CzMsCxZG4ZCiM8ydCslC1vnhG4vcYMsQzMRQSiAWwRkUSxiAqp+s4EhF37W5AmG7ITYnYJ5vRqxgoaozGctee8f4hMc9LTCuIIuAHuqp0GyRw0gVUvOmXZqJsa2AZsEy+rkjv8O77OM8J7+7ZnYtrZjzvhd5Mk4Wmfj7PQncIuzYbxpsj3IcHSvZ0ONR+HNj8ZHZ2kAgcYKMROeJZzQnynHDGKO9Y4tAJFvAAsOhiJfWPwaRhrmq29aMJOeTvsCaLZI2qeBp41r+W1+1MyEhjR8w4yE/RHWIA97gyqM8I3gS3RpycFExja98rhNcHiTHO5YXWDJuSXWAbPqHat2S/n4KcMI3RlgIEBPjCfqJonybyjYjexQOkthLRW0ZfoLv9DdRtN9XchrbQg9fZ8D0xboVDqCDWlSndgl252iThYaNFbtaPThhU31otJgB7+RzHXlMWITKdv+OXhLBj99gpoUOsXbTDZ/Ycjf2lvTuMcZuef4cnZZVLgjj9m
#|huP/x+LvxYpbwFCh3Qoo+iPNyRxaaV0DYUfFjT77xSN3Z6FVxkevU7EZeQ7PV2eBzZbcvT4Ny86JXKvXRxtM9lh8hSMPrIn5S0srYcWoSwp9yV7l8t/l+1pgYwAAtMBTiQAEBy5qFBBC9G4lk25S+IXa8BiYeIB1iN8zAiLitCyUjS6y7zSH7T9Qwc0v+XDmIh/teMsQskbZH2dYBH1CSDpvRk6qVe3N934wz54JMcre0Y7M+11hjOFQrcsrUfaGwBSkKdzLjfPnqPnAJY/l8v8yPiORA4CRGuysMK4iURgaSlW+GFPJCYRdlaZ2Ae4CyJe9zVIL7ase65Rvz0Ft3/c9Q1O8K5B0LzcBmsVfGoJGH6IrtlEd+uwr12zZvKfbjjr+NZnboRBV2aKdjpckfc2obr/C0fhkrz++AxhX92AorUg2sdfLK43oUw4k360x5RUpQgBpEks2/pfYqJaCA3PXRJ2cCUEriC+AghFuWB/klQUNvIne3jdKsiaHN9GW
#|lGBTJpMp+J+AAHZsOrrrmm38Hb1jZ3xV6Yu+h1ba5h35twZHsWVnfCiuzU8ci7SHAErwq9QXNs8N1G9a42nH6Ci4ZEedv2jMm8KDdlKBkPW4J6tktM/ZNBq8W41LuOmjkc2ylHIZdDNJh2W6dHpTlw9YK4Ug6lOlPk69xV2BjLo8A3FAo65JF6LwVylYKGFzDHNX3nuPjF9RiJp24yfy+FgNJsxWgu/Vr+zh6XTveEQEUwy2kPq4a6ytjHr0B1vDqzmJqB7nk4mpvPtXRsf5xRpx/EZN6J62RRs8HcezBr6OlXy3f4KUylhJcIQaXaIO4C7znMhz02BKRpPjBSRP2EgiSzC36uQUECsIR9MJc5cRiA4TXIyNgJYouVk27VrLcTaEorUNwn/liQpIjj/5K0tOhsSNVoEcnWQukWlxlimim9jzgl1EGdGqbzvVeOExAIxreJLbt24UEvTyG8jmhL/ZuT7eeLXZjh+fVuq0KW2hd1Wg746tgBvuYr11Z/LC
#|jkLnUEoImMB9EDV8cmR7gLaLUvD1XW6ym7jfAemOz3XPTTwSE1gagAMIx9f82nHtq/f+I9EulyMKWsumq+r5qzK1JNQdAMj7nbA3K3Qf/VqEFhL3hgBlSGCV9mJ2CqZDl5cgw0bBRnqmHrhcA2h2Gu0otET8jG73dAcWCLMGrPU042f/ZYH9cUV5RF+flvkzmBXXfekRzb1Eh/i+h17IceqlRAdtFRML8bmqsRmRhCdgpnvb1fjMwq4lDsaHRDPR9pGpqy89lgq+yoFYl70LgOe3IKKVl2WEtp5u3eR8DWR3pfHrfFekB4RZYDV+YHUYe1OBB5j/VwjwS6+JZ/4Qt1EANa9hulKQbG5LyPuElcM4bAII1qSVURxclkmS6YaOUb/7yb9KrOoAJ+agAQNW99GM0ZbTTCD613ZQNPkfQOcLe4FoD+J7etGSFauCXl7CCV0hn2O/+azmK0RSMS8isPhRVMgl2DzKwGOIMlNRSe+tWkY8TqWX1FY8uQjkDWAX
#|Id/erKUIvy/UCJX24cJKx8O5KtWgRMRKxk94QPkGg9Xt/0FmRJDrmPiU61FGHX97jsYW6YekPjqSGJI5chtPmv4An+uCmBUfR2wqD8HAFNwwtZkHBV5y3vx/ggUUFnGBe+pCxMpqUmiLk/n1lxcA0wsyDF+3bTVxal4etJy9J/OdQQqSRF4BA1vwlyMY780iTIx8O/GCAAHoVNB74J2ydtjzrWXAvcFBXfgyA1FkgyT8Z+ZPlkXfwT3y5ruOdmJ5MKLxCtT6yDNn3ou1xeDLLNSDwl3p3tBbN3nrEG/YG3ztH+v63b8iMMvKPuWgMfnXN+iv/NfM3ibdUbGlS8cJx6XPSNsZavE+huyUheKtXZVUpszQNOSd7lYqWoV6J8RLqwnl49+fUIbc0m4mylJlwRP34PaM0RqdQJUq5LJAmUDVEknbiyJJ8fPasIP4pdvLqf329H3BahDbutWGQfH8M0lI47E7aEKLW0mmuDDADBoMmKjtjCHtJAMmEf3WIvjg
#|Jlz5Wefslt79jeX5x/AXajr1G0CNobUlEUhlAKvI5mqXW7MZH5d3WEQMrW09N7Ot3aT0vTQlb2itW5z4t4ubyLlVDA5CXj3duZMBpqfXTCOYwrKQyNPa7owgz9IfVkVmx65oERzPeIzM1QXJXtRRh5fV3inN05U8CI09TvLQt+iijOjEc1388ZbLIlbxFLKOYxE3wRtyM7sMWQIyx88AnnACOKzpVpUfGh2iRARqA8WrCGNrEiETmCQHsiYZOrAP0LzvmBptohRHxbesdJeW4bZJCZsRfQBX4DQus0J6dL1UbhLsX+z6bsz34bTuXux3Yr3GuGxT0C4DW8xGzRp+gT10NrKrIRD2c4JqNZkbgKLX86aVVTdrNGyIg9WrU/gcoHtOTuRLjChYC1PBrETmW8RVDRVRJHJMrY8HHLdCi6L1I4rp2oi43lLTmHc+wvgxFjpIOuqtbB0Z/a47qWJlTJ71Ud4cDZp+iHxlUZ89v58MYX/m9/VJVk5yYF1YqWyV
#|y6oJOJiHMGn1lzCBKai4E2yLkWjRhRWz5yEzSEIUGGjuPbLpZ1sYbOm6hSmFZ9ct1HyQSN/Cj3Ejh37CM7eDCISL8+N8/j01hSAz5hXzI3pnfrVrDwGvrDTV9ziPESqgh739dIRAOV5qYCyAoVc/MsKR7xC5xEQA9rozpi7TRuT8ZLR+DdzqWKUf9tN2mh7jOIcJ5EoeUEX34t/fVq90fwxLmbK/bcLpULGcol59vgP2ollde7E4UbLH+ELFgkHYPeKqHWPE6DAxvSMmI6d0LgHTTVFpN9xHGgyc/MMk04vkR4pz+dduZaTHqoeRmqlb+G7jQ2jrLWg7Jg9ELFFEKvmj6Y8HdAN4Gdu4By+5cmOdqNfNdnRYyhCV46+HHQT41Gv8bB+7aNpUNZQxJi7Dafxnmji5t1eQh1nENllHbUUVaObpr7bhnY9jJaJQiXmhzpZYLonLRm8agG0pg8FoR3UaXGA5kShD6+ltDEo2Yh5Slqi4rw7kVWqlKLQF9KEv
#|5yqoKtRcUV1IIF/x+4hIw2gF+TX03yzMixYpl3G1KjYOPyK000IT/EewGh8rm3lxh/WkvRGia5NSqNFAIqt/jkyfGN7V4cpCLFrHt5yfziUQQPuBgERUznMa/bZpiVgeeXbyPkX0OdQIzFZyIe3/JYEP1sZJTmW/bfFtddWhxVP1eFwhUxOxd/v+pUxht10CEr6im6huEDVU9mf486ZpE/rABCl/82KaLmaUXCmJyuWmezWVReF7d440e4JnWiWQsUOffmoOrgMpOkarrB9q+6NcQfdxqXrTfxXpFDVEnaUK7t+1bBOUJNVlFDVuFbDBx8tWez+wof4659nYlJIdhur7NJAG0Y95LBTx2PSAmfwP8KUFqUoxTnihneHGPWOZLyEDks3ZUzL3bVmDJybJiCMBUuURq5vC5Rb+Cv93vrXHQcGmUcT7D/+ADIs+njzm132lOSXkERoss2oFUdCU9le60TJKl5GifgcC1hMUo6yVtlUzXRseOs6ZDgIa0wtX
#|n21/5zYklg14Hk9YK7vBznOd2NriBUJ/R9/ioehPYNiw1tqULUUDE77VyQJLGAs4VryDUOY1/oq4r7CU1492Zkydnh1gXqMUAfEHBGoefz5kMGM0Rnr7Ct6XrEoNz7UYGseRrwFeYrOJj85U7oeQKpfvjHDV6nukkaQQ0TePrFmGxtXpzSP/qDYG5/+hssKhW/LUdSzXX+ecXAE3F5sdV+w73XaKt/H7nWIN3uPzvl7zEVB1a4jQMNkBJXq5FdbWtE4/SpLEjyhOwx+bZSJuMPpTTkQ9Q34uakQpKSmoM97PHIqE+Hp9usesPYBbhyZN3HvVGSBd23uS7JlqnAdqNkHY0FW3GDeW6F/esc35+t5acpSwKOuoWVPmgf5ioVWYG9fTory607NxC8DPaH5HNR3Z7mMZ0jeZSZm/7ER+c7+dEGa71UTa84E178XE4LDn8/jcYaQMlEZoUcViN7bD0DrCMHsXrJLusDeWfAELM7CBnZ8votkdfqU9at1GCM/Y
#|VQFn9IkBZn85VHGUejqJdt4MQOja/tx5PPcL8+Rp+n/0ClMlCmVfSWUqwjpnCMRylwnzYO849tg26YUpo2lS0PmTzJVHUVDu9fvtZxTl3Kpqpj217E5D7fDWN39C7Fe20pUYqN2ZX9ZajlW6hVPosLVjvKlymrw5C+WCxn/L6qXidtSkP46l5jlLGGXnkWdpYvczEVkWJoKcY1PCHMAh6vEVQrjkKUeAvVyoO6GAd3RikhivpdMnes3DiXzuFU3Eh7IYF4QPNHslkXns03aCPV5CVFl1oqgJmOmBVuyikPXUtrAA
