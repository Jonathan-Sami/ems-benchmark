# Wärmepumpen-Modelliste für die Kennfeld-Recherche

Stand: 14.12.2026. Auswahl: meistverkaufte Heizungswärmepumpen in Deutschland,
Luft/Wasser zuerst, dann Sole/Wasser. Alpha Innotec Hybrox 8 ist Pflicht (eigene Anlage).
Zugeordnete Recherche-Gruppe (G1–G10) = Shard-Datei in `data/_shards/`.

## Marktlage (Quellen)

- **BDH/BWP-Absatzstatistik:** 2024 = 193.000 Heizungswärmepumpen (Luft 178.000 = 92 %,
  davon Monoblock 147.000 / Split 31.000; Sole 13.000; Grundwasser/Sonstige 2.000).
  2023 = 356.000 (Rekord), 2025 = 299.000 (+55 %, Luft-Anteil 95 %).
  Quellen: waermepumpe.de/presse/zahlen-daten/absatzzahlen/ ; BDH-PM 21.01.2025;
  BWP Branchenstudie 2025 und 2026 (waermepumpe.de, PDF).
- **Hersteller-Marktanteile 2025 (Stück, Euromonitor "Heat Pumps in Germany", Feb 2026):**
  Viessmann 17 %, Bosch 13 %, Stiebel Eltron 10 %, Vaillant 7 %.
- **Umsatzanteile 2025 (GM Insights, Nov 2026):** Viessmann 20 %, Vaillant 15 %,
  Stiebel Eltron 12 %; Top-5 (Viessmann, Vaillant, Stiebel, NIBE, Daikin) ≈ 60 %.
  Mordor Intelligence: Viessmann+Vaillant+Bosch+Daikin+Stiebel ≈ 60 % der Einheiten 2025.
- **Stiftung Warentest test 10/2023** (6 Luft-WP, alle aufgenommen): Vitocal 250-A
  (Testsieger 2,1), Wolf CHA-10/400V (2,3), Stiebel WPL-A 07 HK Premium (2,4),
  Vaillant aroTHERM plus VWL 105/6 A S2 (2,5), Daikin Altherma 3 H MT (2,6),
  Mitsubishi PUZ-WM85YAA+ERPY (2,9).
- **haustec Marktübersicht 06/2024:** Modellgenerationen und R290-Trend.
- Einordnung: BAFA-/KfW-Förderlisten sind nicht modell-aggregiert öffentlich;
  VWP-Marktreport bringt Quartalszahlen ohne Hersteller-Aufschlüsselung. Auswahl daher
  über Marktanteile + Warentest + Marktübersichten + Fachhandels-Sichtbarkeit.
  Die Marktvolumen-Schätzung pro Marke unten ist eine grobe Arbeitsgrundlage (Quelle je Zeile),
  keine Messung.

## Modelliste

| # | Hersteller | Modell / Baureihe | Typ | Leistungsklasse ca. kW | Begründung der Aufnahme | Gr. |
|---|---|---|---|---|---|---|
| 1 | Viessmann | Vitocal 250-A (AWM-A 250.A.12) | luft/wasser | 12 | Marktführer-Flaggschiff, Warentest-Sieger 10/2023 | G1 |
| 2 | Viessmann | Vitocal 252-A (AWM-A 252.A.12) | luft/wasser | 12 | meistgebaute Speicher-Variante der 250-Plattform | G1 |
| 3 | Viessmann | Vitocal 200-S (AWC 200.S.08) | luft/wasser | 8 | Bestands-Bestseller Split (bis 2023 Top-Verkäufer) | G1 |
| 4 | Viessmann | Vitocal 151-A (AWO-E 151.A.06) | luft/wasser | 6 | Einstiegsbaureihe 2024, hohes Volumen | G1 |
| 5 | Viessmann | Vitocal 300-B (BWC 302.B.10) | sole/wasser | 10 | Standard-Sole-Maschine des Marktführers | G1 |
| 6 | Vaillant | aroTHERM plus (VWL 70/6 A) | luft/wasser | 7 | langjähriger Beststeller, R290-Monoblock | G2 |
| 7 | Vaillant | aroTHERM plus (VWL 105/6 A S2) | luft/wasser | 10 | Warentest-Modell 10/2023 | G2 |
| 8 | Vaillant | aroTHERM (VWL 5/6) | luft/wasser | 5 | meistverkauftes Split-Altgerät | G2 |
| 9 | Vaillant | flexTHERM plus (VWF 7/6 A) | luft/wasser | 7 | aktuelle Mittelklasse | G2 |
| 10 | Vaillant | geoTHERM flexTHERM (VWL 8/6) | sole/wasser | 8 | Vaillant-Sole-Standard | G2 |
| 11 | Bosch | CS5800i AW | luft/wasser | 7 | Bosch-Volumenbaureihe (Bosch = Nr. 2 Marktanteil) | G3 |
| 12 | Bosch | CS6800i AW | luft/wasser | 10 | aktuelles R290-Flaggschiff | G3 |
| 13 | Buderus | Logatherm WPLS2 | luft/wasser | 8 | Bestands-Bestseller Split | G3 |
| 14 | Buderus | Logatherm WPS | sole/wasser | 8 | Buderus-Sole-Klassiker | G3 |
| 15 | Daikin | Altherma 3 H MT | luft/wasser | 8 | Warentest-Modell, meistverkaufte Daikin-Baureihe DE | G4 |
| 16 | Daikin | Altherma 3 W | luft/wasser | 8 | Split-Pendant, viel verbaut | G4 |
| 17 | Daikin | Altherma 3 H HT | luft/wasser | 8 | Hochtemperatur-Variante (Bestand) | G4 |
| 18 | Rotex | RWD / HZAH-Baureihe (Daikin Rotex) | luft/wasser | 7 | Bestandsmarke im Bosch/Daikin-Umfeld | G4 |
| 19 | Stiebel Eltron | WPL-A 07 Premium 230 | luft/wasser | 7 | Warentest-Modell 10/2023 | G5 |
| 20 | Stiebel Eltron | aktuelle LWWP-A/BLW-Monoblock-Baureihe (R290) | luft/wasser | 8 | aktuelle Volumenbaureihe | G5 |
| 21 | Stiebel Eltron | Sole/Wasser-Baureihe (aktuell) | sole/wasser | 8 | Stiebel-Sole-Standard | G5 |
| 22 | Wolf | CHA-07/400V | luft/wasser | 7 | CHA-Monoblock, meistverbaute Wolf-WP | G6 |
| 23 | Wolf | CHA-10/400V | luft/wasser | 10 | Warentest-Zweiter 10/2023 | G6 |
| 24 | Wolf | CHA-16/20 | luft/wasser | 16 | neue große Ausbaustufe 2024 | G6 |
| 25 | Lambda | EU-L 7 LW | luft/wasser | 7 | Lambda Top-Verkäufer Luft | G6 |
| 26 | Lambda | EU-LW 7 | sole/wasser | 7 | Lambda Top-Verkäufer Sole | G6 |
| 27 | Panasonic | Aquarea H-Serie Monobloc (WH-MDC07F3E5) | luft/wasser | 7 | meistverkaufte Panasonic-Baureihe | G7 |
| 28 | Panasonic | Aquarea neue R290-Generation (WH-Mono …) | luft/wasser | 9 | aktuelle Generation | G7 |
| 29 | Mitsubishi | Ecodan PUHZ-SHW + Hydrobox | luft/wasser | 8 | Warentest-Umfeld, Split-Bestseller | G7 |
| 30 | Mitsubishi | Ecodan Monobloc RTHW | luft/wasser | 8 | aktuelle Monoblock-Baureihe | G7 |
| 31 | LG | Therma V R32 Monobloc (HM161) | luft/wasser | 16 | LG-Standard in DE | G8 |
| 32 | Samsung | EHS Mono (RT…) | luft/wasser | 8 | Samsung-Standard-Monoblock | G8 |
| 33 | Toshiba | Estia Monoblock | luft/wasser | 8 | Toshiba-Standard | G8 |
| 34 | Hitachi | Yutampo Monobloc (RWD) | luft/wasser | 8 | Hitachi-Standard | G8 |
| 35 | Nibe | F2120 (z. B. F2120-12) | luft/wasser | 12 | NIBE = Top-5-Gruppe, F2120 Flaggschiff | G9 |
| 36 | Nibe | S2125 (z. B. S2125-12) | sole/wasser | 12 | NIBE Sole-Flaggschiff | G9 |
| 37 | Ochsner | GMSW-12 Pro | sole/wasser | 12 | Ochsner meistverbaute Baureihe | G9 |
| 38 | Ochsner | Luft/Wasser-Baureihe (aktuell) | luft/wasser | 11 | Ochsner Luft-Programm | G9 |
| 39 | Alpha Innotec | Hybrox 8 | luft/wasser | 8 | PFLICHT — eigene Anlage | G9 |
| 40 | Alpha Innotec | Hybrox 16 | luft/wasser | 16 | größere Hybrox-Ausbaustufe | G9 |
| 41 | Kermi | x-change dynamic pro M | luft/wasser | 8 | Marktübersicht 2024, R290-Neuheit | G10 |
| 42 | Dimplex | Luft/Wasser-Baureihe (aktuell) | luft/wasser | 11 | Glen Dimplex = großer Volumenhersteller | G10 |
| 43 | Dimplex | Sole/Wasser-Baureihe (LD/LDS) | sole/wasser | 11 | Dimplex Sole-Standard | G10 |
| 44 | Yuma | G3 air | luft/wasser | 9 | Viessmann-Zweitmarke, Online-Volumen | G10 |
| 45 | Waterkotte | EcoTouch AI | sole/wasser | 7 | bekannte Sole-Marke | G10 |
| 46 | IDM | WPM-Baureihe | sole/wasser | 9 | relevantes Sole-Segment | G10 |
| 47 | KWT | T-Soul | sole/wasser | 9 | relevantest Sole-Segment | G10 |

## Offene Punkte / Marktvolumen-Abdeckung

- Pro Marke wird eine Marktvolumen-Schätzung (Anteil %) geführt, sobald die Daten stehen
  (Kurzbericht am Ende). Euromonitor/GM-Insights-Anteile sind kostenpflichtig und hier nur
  als Zitat aus Pressezitaten belegt.
- Split-Altgeräte (Vitocal 200-S, aroTHERM VWL 5/6, WPLS2): Kennfelder teils nur in
  Archiv-PDFs oder über Community (Akkudoktor/Wiki) belegbar → quality-Flag beachten.
- Modulationsgrenzen: manche Hersteller nennen min/max nur in App/Unterlagen —
  Vorgehen: null + flag, nie schätzen.
