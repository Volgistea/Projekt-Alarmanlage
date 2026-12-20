"""Hauptschleife mit simulierten Pins. Nur für den lokalen Python-Interpreter."""
# Testentwurf mit OpenAI ChatGPT und Codex.
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __package__:
    from .test_logik import ADMIN, TestSpeicher
else:
    from test_logik import ADMIN, TestSpeicher

import pa_config as cfg


class TestAusgaenge(unittest.TestCase):
    def test_mit_und_ohne_gruene_led(self):
        # 5 ist nur eine Nummer im Pin-Modell, keine Verdrahtungsempfehlung.
        for gruen in (None, 5):
            with self.subTest(gruen=gruen):
                self.pruefen(gruen)

    def pruefen(self, gruen):
        pins, messung = {}, []
        zeiten = iter((0, 60000, 70000, 70100, 70250, 70500, 70700, 80700))
        t = next(zeiten)

        class Ende(Exception):
            pass

        class Pin:
            IN, OUT, PULL_DOWN, PULL_UP = range(4)

            def __init__(self, nr, *args, value=0, **kwargs):
                self.nr = nr
                pins[nr] = value

            def value(self, wert=None):
                if wert is not None:
                    pins[self.nr] = wert
                if self.nr == 33:
                    return int(t in (70100, 80700))
                return pins[self.nr]

            def on(self):
                self.value(1)

            def off(self):
                self.value(0)

        summer = Mock(aktiv=False, retry=0)
        summer.setzen.side_effect = lambda ein, *a: setattr(summer, "aktiv", ein)
        summer.aus.side_effect = lambda: setattr(summer, "aktiv", False)
        taste = Mock(roh=1)
        taste.lesen.side_effect = lambda ms: int(ms in (60000, 70700))
        leser = Mock(online=True, version=0x18)
        leser.lesen.return_value = 0x18
        leser.karte.side_effect = lambda: ADMIN if t == 70500 else None
        lcd = Mock()

        def warten(ms):
            nonlocal t
            if ms != 5:
                return
            messung.append((t, pins[25], pins.get(5), summer.aktiv))
            t = next(zeiten, None)
            if t is None:
                raise Ende

        machine = SimpleNamespace(Pin=Pin, SPI=Mock())
        with patch.dict(sys.modules, {"machine": machine}), \
             patch.object(cfg, "GRUEN_PIN", gruen), \
             patch.object(time, "ticks_ms", lambda: t, create=True), \
             patch.object(time, "ticks_diff", lambda a, b: a - b, create=True), \
             patch.object(time, "sleep_ms", warten, create=True), \
             patch.object(time, "sleep_us", Mock(), create=True):
            sys.modules.pop("pa_io", None)
            import pa_io
            with patch.multiple(pa_io, Anzeige=lambda: lcd, RC522=lambda: leser,
                                Taste=lambda: taste, Summer=lambda: summer,
                                WATCHDOG=False, BUZZER_TEST=False):
                with self.assertRaises(Ende):
                    pa_io.laufen(TestSpeicher(), SimpleNamespace(ip="-", name=""))

        aus, an = (None, None) if gruen is None else (0, 1)
        self.assertEqual(messung, [
            (0, 0, aus, False),
            (60000, 1, aus, True),
            (70000, 1, an, False),
            (70100, 1, aus, True),
            (70250, 0, aus, True),
            (70500, 0, aus, False),
            (70700, 1, aus, True),
            (80700, 1, aus, True),
        ])
        self.assertEqual(pins[25], 0)
        self.assertEqual(pins.get(5), aus)
        self.assertFalse(summer.aktiv)
        summer.aus.assert_called_once()
        leser.spi.deinit.assert_called_once()
        self.assertTrue(lcd.text.called)


if __name__ == "__main__":
    unittest.main()
