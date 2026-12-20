# Testprotokoll vom 20. Dezember 2026

## Aufbau mit WLAN V3

Nach dem Einschalten den PIR-Vorlauf von 60 s abwarten. Nur eine Änderung auf einmal vornehmen. Das LCD und die Thonny-Ausgabe gemeinsam beobachten. Die Zeitangaben beziehen sich auf Alarmanlage_Schwarz_Jaeggi.mp4, einzelne Wartezeiten sind im Film gekürzt.

| Ziel | Prüfung | Beobachtung |
| --- | --- | --- |
| M1, M2, W1, W2 | In AUS kurz drücken, Ausgangszeit 10 s | Ein Countdown, zehn kurze Töne, danach SCHARF. Der Film zeigt den ersten Durchlauf ab 00:16. |
| M3, M4, W3 | Vor dem PIR bewegen, Eintrittszeit 5 s verstreichen lassen, dann mit der Karte ausschalten | EINTRITT, ALARM, rotes Blinken und Dauerton. Nach Quittierung 019 statt 018. Die vorgesehene grüne LED fehlt. |
| M5 | Im Eintritt kurz drücken, im weiteren Versuch einen Manipulationsalarm per Taster beenden | In beiden Fällen AUS. Rote LED und Summer aus. Die separate grüne LED ist am Aufbau nicht prüfbar. |
| W3 | Zwei weitere Durchläufe im separaten Hörtest | Je ein Alarm, Zähler von 12 über 13 auf 14. |
| RFID | Eine unbekannte Karte dreimal mit Abstand vorlegen | Nach zwei Ablehnungen Manipulationsalarm, Stand 020. |
| WLAN | Mit dem Handy die lokale Seite aufrufen | Status und Ereignisse sichtbar. |
| Menü | Admin 2 anlernen, PIR prüfen, Zeiten ändern | Zweite Karte erfasst. Später zeigt die Anlage 15 s Ausgang und 10 s Eintritt. |
| Tonausgabe | Beim Start in AUS externen Taster halten | Zwei kurze Töne und ein langer Ton hörbar. |

## Abgabecode am PC

Thonny, Local Python 3.14.10, Aufruf von `pruefen.py`. Der Lauf ist mit der Standardbibliothek wiederholbar. Die eingesetzten Kartennummern und Schlüssel sind frei erfundene Testdaten.

```text
Ran 29 tests in 0.043s
OK
Tests: 29 Fehler: 0 Abweichungen: 0 Übersprungen: 0
```

| Datei | Fälle | Prüfschwerpunkt |
| --- | ---: | --- |
| [test_logik.py](tests/test_logik.py) | 21 | Vorlauf, Töne, Ausgang und Eintritt, Abschalten, Karten, Menü, Wiederanlauf, Log, Offline-Anzeige, Webdaten, Syntax |
| [test_ausgaenge.py](tests/test_ausgaenge.py) | 1 | Zwei Durchläufe durch die Hauptschleife mit nachgebildeten GPIOs, einmal mit und einmal ohne grüne LED |
| [test_speicher.py](tests/test_speicher.py) | 7 | Leerer Flash, Auswahl und Rückgriff auf gültige Revision, E04, Prellen, kurzer Störimpuls, langer Tastendruck |

Die grüne LED ist im Abgabecode optional. Die Anzeige «Offline» bei fehlendem WLAN und der zusätzliche Ausgang wurden am PC geprüft. Der gefilmte Aufbau lief mit der bisherigen Version. Eine Simulation liefert keine Aussage über Lautstärke, Funkreichweite oder Verdrahtung.

Hilfsmittel für Testentwurf und Auswertung waren OpenAI ChatGPT und Codex.
