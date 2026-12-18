# EMS-Benchmark Add-on

Blackbox-Benchmark für dein Heim-EMS: Misst **Intelligenz statt Ausstattung** —
wie gut dein Energiemanagement das Potential *deines* Hauses ausschöpft.
PV-Größe und Speicher skalieren dabei heraus.

## Wie es funktioniert

Jede Nacht wird der Vortag als Experiment wiederholt: Aus den gemessenen Daten
(PV, Last, Preise, WP-/Ladeenergie) rechnet ein Optimum-Verfahren (MILP) die
kostenbeste Tagesplanung unter denselben Geräte-Grenzen wie dein EMS.

**Index = Optimum-Kosten ÷ Real-Kosten** — nahe 100 % = fast optimal geschaltet.
Verschleiß (κ) und reale Speicher-Grenzen machen das Optimum fair.

## Voraussetzungen

- Home Assistant OS/Supervised mit Add-on-Support
- Leistungssensoren mit Historie: Netz (Bezug +/Einspeisung −), PV, Haus,
  Wärmepumpe, Wallbox, Batterie-Ladezustand (SOC, Pflicht)
- Preis-Sensor (dynamisch oder fest)

## Einrichtung

1. Add-on starten → Dashboard öffnen
2. Sensoren zuordnen, Batterie- und Geräte-Grenzen eintragen
   (echte Mindest-/Höchstleistungen — die häufigste Fehlerquelle!)
3. Optional „Daten teilen“ aktivieren: dann erscheint dein Index anonymisiert
   im Community-Leaderboard auf [www.ems-benchmark.de](https://www.ems-benchmark.de)

Ergebnis: nächtliche Bewertung des Vortags, lokales Dashboard mit Index,
Sparpotential und Tagesdetails. Verworfene Tage zeigen den genauen Grund
(Sensorlücken, fehlender SOC, Konfigurationsprobleme).

## WP-Kennfeld: Modelle mit nur einer COP-Kurve

Die meisten WP-Modelle werden mit vollständigem Kennfeld gerechnet
(COP über Außen- **und** Vorlauftemperatur aus EN-14511-Testpunkten). Einige
Datenblätter führen Testpunkte nur auf **einer** Vorlaufstufe — für diese
Modelle rechnet das Add-on eine **1-d-COP-Kurve über der Außentemperatur**;
die einzige veröffentlichte Vorlaufstufe (meist W35) gilt dann für alle
Vorlauftemperaturen, ohne Extrapolation über die Messpunkte hinaus.

Betroffen im Dropdown: **Dimplex LA 1118CP** und **Kermi x-change dynamic
pro M**. Läuft die Heizung real wärmer als W35, überschätzt die Kurve den
COP leicht — der Index wird dann minimal schöner, nicht wahrer. Ein
Regressionstest (`tests/kennfeld_selectable_test.py`) stellt sicher, dass
jedes angebotene Modell rechenbar bleibt.

## Datenschutz

Ohne Opt-in verlässt nichts das Haus. Mit Opt-in pro Tag genau ein Aggregat:
zufälliger Haushalts-Hash, Datum, Index, Herstellerangaben. Keine Kosten,
Preise, Zeitreihen oder Sensorwerte. Löschung formlos per E-Mail.

## Hilfe

- Doku-Reiter im Add-on-Dashboard (Index-Deutung, Sensor-Leitfaden, Fehlerbilder)
- [www.ems-benchmark.de](https://www.ems-benchmark.de) — Methodik & Leaderboard
- [GitHub](https://github.com/Jonathan-Sami/ems-benchmark) — Issues & Quellcode (MIT)
