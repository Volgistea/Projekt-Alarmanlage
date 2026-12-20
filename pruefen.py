"""Startet die Tests mit lokalem Python, ohne Verbindung zum ESP32."""
# Hilfsmittel: OpenAI ChatGPT und Codex für den Testablauf.
from pathlib import Path
import unittest

if __name__ == "__main__":
    ordner = Path(__file__).resolve().parent / "tests"
    suite = unittest.defaultTestLoader.discover(str(ordner))
    result = unittest.TextTestRunner(verbosity=1, buffer=True).run(suite)
    print("Tests:", result.testsRun, "Fehler:", len(result.errors),
          "Abweichungen:", len(result.failures), "Übersprungen:", len(result.skipped))
    if not result.wasSuccessful():
        raise SystemExit(1)
