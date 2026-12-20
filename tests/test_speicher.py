"""Tests mit nachgebildetem Flash und Taster, ohne angeschlossenen ESP32."""
# Hilfsmittel: OpenAI ChatGPT und Codex für simulierte Eingaben und Fehlerfälle.
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pa_config import Speicher


class TestSpeicher(unittest.TestCase):
    def setUp(self):
        self.slots = {}
        nvs = Mock()
        nvs.get_blob.side_effect = self.lesen
        esp32 = SimpleNamespace(NVS=lambda name: nvs)
        ersatz = patch.dict(sys.modules, {"esp32": esp32})
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def lesen(self, name, puffer):
        if name not in self.slots:
            raise OSError(-4354)
        daten = self.slots[name]
        puffer[:len(daten)] = daten
        return len(daten)

    def stand(self, rev, **werte):
        # Fiktive Werte, unabhängig vom Schülerversuch.
        daten = dict(v=3, rev=rev, boot=1, total=2, arm=0, out=10,
                     cards=["01020304", "", "", ""], key="0123456789ab", log=[])
        daten["in"] = 0
        daten.update(werte)
        return json.dumps(daten).encode()

    def test_leerer_flash(self):
        daten = Speicher().data
        self.assertEqual((daten["out"], daten["in"], daten["total"]), (10, 0, 0))
        self.assertEqual(daten["cards"], [""] * 4)

    def test_neueste_gueltige_revision(self):
        self.slots.update(stand_a=self.stand(8), stand_b=self.stand(7))
        self.assertEqual(Speicher().data["rev"], 8)
        self.slots["stand_b"] = self.stand(9)
        self.assertEqual(Speicher().data["rev"], 9)

    def test_reserve_bei_defektem_stand(self):
        for defekt in (b'{"v":3,', self.stand(9, out=999), self.stand(9, arm=5)):
            with self.subTest(defekt=defekt):
                self.slots.update(stand_a=self.stand(8), stand_b=defekt)
                self.assertEqual(Speicher().data["rev"], 8)

    def test_beide_staende_defekt(self):
        self.slots.update(stand_a=b"{", stand_b=b"{}")
        with self.assertRaisesRegex(ValueError, "E04"):
            Speicher()


class TestTaster(unittest.TestCase):
    def setUp(self):
        self.pin = Mock()
        self.pin.value.return_value = 1
        machine = SimpleNamespace(Pin=Mock(return_value=self.pin), SPI=Mock())
        with patch.dict(sys.modules, {"machine": machine}), \
             patch.object(time, "ticks_ms", Mock(), create=True), \
             patch.object(time, "ticks_diff", Mock(), create=True), \
             patch.object(time, "sleep_ms", Mock(), create=True), \
             patch.object(time, "sleep_us", Mock(), create=True):
            sys.modules.pop("pa_io", None)
            from pa_io import Taste
            self.taste = Taste()

    def pruefen(self, folge):
        for ms, pegel, erwartet in folge:
            self.pin.value.return_value = pegel
            self.assertEqual(self.taste.lesen(ms), erwartet, "Zeit %d ms" % ms)

    def test_prellen_beim_druecken_und_loslassen(self):
        self.pruefen([(0, 0, 0), (10, 1, 0), (20, 0, 0), (54, 0, 0),
                      (55, 0, 0), (90, 1, 0), (100, 0, 0), (110, 1, 0),
                      (144, 1, 0), (145, 1, 1), (200, 1, 0)])

    def test_impuls_unter_35_ms_ignorieren(self):
        self.pruefen([(0, 0, 0), (34, 1, 0), (69, 1, 0), (150, 1, 0)])

    def test_langer_druck_nur_einmal(self):
        self.pruefen([(0, 0, 0), (35, 0, 0), (1234, 0, 0), (1235, 0, 2),
                      (1800, 0, 0), (1900, 1, 0), (1935, 1, 0)])


if __name__ == "__main__":
    unittest.main()
