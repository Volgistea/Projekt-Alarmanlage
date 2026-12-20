"""Logiktests am PC. Das Board bleibt für diese Tests getrennt."""
# Hilfsmittel: OpenAI ChatGPT und Codex für Testfälle und Grenzwerte.
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa_config import ALARM, ANLAUF, AUS, EINTRITT, GEHEN, PIR_MS, SCHARF
from pa_logik import Zentrale

# Frei gewählte Testwerte ohne Bezug zu den Karten am Aufbau.
ADMIN = bytes.fromhex("01020304")
FREMD = bytes.fromhex("05060708")


class TestSpeicher:
    """Ersetzt nur den Flash. Zeit und Eingaben werden an tick() übergeben."""

    def __init__(self):
        self.fehler = False
        self.data = dict(boot=0, rev=0, arm=0, total=0, out=10, log=[],
                         cards=[ADMIN.hex(), "", "", ""])
        self.data["in"] = 0

    def sichern(self, pruefen=False):
        self.data["rev"] += 1
        return True


class TestAnlage(unittest.TestCase):
    def setUp(self):
        self.sp = TestSpeicher()
        self.z = Zentrale(self.sp)
        self.d = self.sp.data
        self.ende = PIR_MS + 10000

    def starten(self, eintritt=0):
        self.d["in"] = eintritt
        self.z.tick(PIR_MS, key=1)
        self.assertEqual(self.z.phase, GEHEN)

    def test_pir_vorlauf(self):
        self.z.tick(PIR_MS - 1, key=1)
        self.assertEqual(self.z.phase, AUS)
        self.starten()

    def test_zehn_pieptoene(self):
        self.starten()
        for i in range(10):
            t = PIR_MS + i * 1000
            self.z.tick(t)
            self.assertEqual(self.z.rest(), 10 - i)
            self.assertTrue(self.z.ton())
            self.z.tick(t + 149)
            self.assertTrue(self.z.ton())
            self.z.tick(t + 150)
            self.assertFalse(self.z.ton())
            self.z.tick(t + 999)
            self.assertFalse(self.z.ton())

    def test_ausgangsfrist(self):
        self.starten()
        self.z.tick(self.ende - 1, pir=True)
        self.assertEqual(self.z.phase, GEHEN)
        self.z.tick(self.ende)
        self.assertEqual(self.z.phase, SCHARF)
        self.assertFalse(self.z.ton())

    def test_sofortalarm_bleibt_bestehen(self):
        self.starten()
        self.z.tick(self.ende, pir=True)
        self.assertEqual(self.z.phase, ALARM)
        self.assertTrue(self.z.led())
        self.z.tick(self.ende + 150)
        self.assertFalse(self.z.led())
        self.z.tick(self.ende + 5000, pir=False)
        self.assertEqual(self.z.phase, ALARM)
        self.assertTrue(self.z.ton())
        self.assertEqual(self.d["total"], 1)

    def test_eintritt_fuenf_sekunden(self):
        self.starten(5)
        self.z.tick(self.ende, pir=True)
        self.z.tick(self.ende + 4999)
        self.assertEqual(self.z.phase, EINTRITT)
        self.assertFalse(self.z.ton())
        self.z.tick(self.ende + 5000)
        self.assertEqual(self.z.phase, ALARM)
        self.assertTrue(self.z.ton())

    def test_karte_genau_am_fristende(self):
        self.starten(5)
        self.z.tick(self.ende, pir=True)
        self.z.tick(self.ende + 5000, uid=ADMIN)
        self.assertEqual(self.z.phase, AUS)
        self.assertEqual(self.d["total"], 0)

    def test_taster_bricht_piepton_ab(self):
        self.starten()
        self.z.tick(PIR_MS + 50, key=1)
        self.assertFalse(self.z.ton())
        self.z.tick(self.ende, pir=True)
        self.assertEqual(self.z.phase, AUS)

    def test_zwei_alarme_quittieren(self):
        for t, eingabe in [(PIR_MS, dict(key=1)), (PIR_MS + 20000, dict(uid=ADMIN))]:
            self.z.tick(t, key=1)
            self.z.tick(t + 10000, pir=True)
            self.assertEqual(self.z.phase, ALARM)
            self.z.tick(t + 11000, **eingabe)
            self.assertEqual(self.z.phase, AUS)
            self.assertFalse(self.z.ton())
            self.assertFalse(self.z.led())
        self.assertEqual(self.d["total"], 2)

    def test_kartenpause_und_manipulation(self):
        for t in (0, 1999, 2000):
            self.z.tick(t, uid=FREMD)
        self.assertEqual(self.z.phase, AUS)
        self.z.tick(4000, uid=FREMD)
        self.assertEqual(self.z.phase, ALARM)
        self.assertEqual(self.z.grund, "Manipulation")

    def test_fehlversuch_verfaellt_nach_minute(self):
        for t in (0, 2000, 60000):
            self.z.tick(t, uid=FREMD)
        self.assertEqual(self.z.phase, AUS)

    def test_admin_und_eintrittszeit(self):
        self.z.tick(0, key=2)
        self.z.tick(100, uid=ADMIN)
        self.assertEqual(self.z.ui, "menue")
        for i, key in enumerate((1, 1, 1, 2, 1, 2)):
            self.z.tick(2000 + i * 2000, key=key)
        self.assertEqual(self.d["in"], 5)
        self.assertEqual(self.z.phase, AUS)

    def test_letzten_admin_schuetzen(self):
        self.assertEqual(self.z.entfernen(0), "last")
        self.assertEqual(self.d["cards"][0], ADMIN.hex())

    def test_wiederanlauf_scharf(self):
        self.starten()
        self.z.tick(self.ende)
        neu = Zentrale(self.sp)
        neu.tick(PIR_MS - 1)
        self.assertEqual(neu.phase, ANLAUF)
        neu.tick(PIR_MS)
        self.assertEqual(neu.phase, SCHARF)

    def test_wiederanlauf_alarm(self):
        self.starten()
        self.z.tick(self.ende, pir=True)
        neu = Zentrale(self.sp)
        self.assertEqual(neu.phase, ALARM)
        self.assertTrue(neu.ton())
        self.assertEqual(self.d["total"], 1)

    def test_gruene_statusanzeige(self):
        self.assertFalse(self.z.gruen())
        self.starten()
        self.assertFalse(self.z.gruen())
        self.z.tick(self.ende)
        self.assertTrue(self.z.gruen())
        self.z.tick(self.ende + 1, pir=True)
        self.assertFalse(self.z.gruen())
        self.z.tick(self.ende + 100, key=1)
        self.assertFalse(self.z.gruen())

    def test_wlan_offline(self):
        self.z.ui = "wlan"
        for i in range(3):
            self.z.wahl = i
            self.assertEqual(self.z.anzeige(), ("WLAN", "Offline"))

    def test_einlernen_mit_bestaetigung(self):
        self.d["cards"][0] = ""
        self.z.tick(10, uid=ADMIN)
        self.assertEqual(self.d["cards"][0], "")
        self.z.tick(200, key=1)
        self.assertEqual(self.d["cards"][0], ADMIN.hex())

    def test_protokoll_begrenzt(self):
        for i in range(55):
            self.z.log("Eintrag %d" % i)
        self.assertEqual(len(self.d["log"]), 50)
        self.assertEqual(self.d["log"][0][-1], "Eintrag 5")

    def test_webdaten_ohne_zugangsdaten(self):
        self.d["key"] = "nur-fuer-den-test"
        self.z.pin = "123456"
        daten = str(self.z.daten())
        for wert in (self.d["key"], self.z.pin, ADMIN.hex()):
            self.assertNotIn(wert, daten)

    def test_syntax_aller_geraetedateien(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("main.py", "pa_config.py", "pa_logik.py", "pa_io.py", "pa_web.py"):
            compile((root / name).read_bytes(), name, "exec")

    def test_webdaten_vollstaendig(self):
        import gzip
        import base64
        from pa_web import HTML_LEN, BILD_LEN
        text = (Path(__file__).resolve().parents[1] / "pa_web.py").read_text(encoding="utf-8")
        html, webp = text.split("\n#@HTML\n")[1].split("\n#@WEBP\n")
        def lade(block):
            return b"".join(base64.b64decode(s[2:], validate=True)
                            for s in block.splitlines() if s.startswith("#|"))
        self.assertEqual(len(lade(html)), HTML_LEN)
        self.assertIn(b"/status", gzip.decompress(lade(html)))
        self.assertEqual(len(lade(webp)), BILD_LEN)
        self.assertEqual(lade(webp)[8:12], b"WEBP")


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
