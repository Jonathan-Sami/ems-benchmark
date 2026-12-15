# Fortschritt Kennfeld-Recherche (wp_kennfelder)

Stand: 14.12.2026, Abschluss Durchgang 1. Modelliste: `data/wp_modelle.md` (47 geplant, Gruppen G1–G10).
Datensatz: **44 Modelle** in `data/wp_kennfelder.json` (Merge aus `data/_shards/`, je Gruppe mit
eigener `g<N>_*_progress.md` als Audit-Spur).

## Erledigt (44 Modelle, 22 Hersteller)

| Gruppe | Hersteller | Modelle |
|---|---|---|
| G1 | Viessmann | Vitocal 250-A, 252-A, 200-S, 151-A |
| G2 | Vaillant | aroTHERM plus 75/6 + 105/6, aroTHERM Split 105/5, flexoTHERM exclusive 87/4 |
| G3 | Bosch/Buderus | CS5800i AW, CS6800i AW, Logatherm WPLS8-2, WPS6-1 |
| G4 | Daikin/Rotex | Altherma 3 H MT, 3 W, 3 H HT, Rotex HPSU compact classic |
| G5 | Stiebel Eltron | WPL-A 07 HK Premium, WPL-A 07-2 W Plus, WPE-i 12-1 Plus, WPE-i 12 HKW |
| G6 | Wolf/Lambda | CHA-07/400V, CHA-10/400V, CHA-16/20, Eureka EU10L |
| G7 | Panasonic/Mitsubishi | Aquarea H WH-MDC07H3E5, Aquarea J WH-MDC07J3E5, Aquarea L (R290) WH-WDG07LE5, Ecodan PUHZ-SHW80, Ecodan PUZ-WM85YAA |
| G8 | LG/Samsung/Toshiba/Hitachi | Therma V S HM161MR, EHS Mono AE080, Estia BiBloc HWP-801, Yutaki S Combi |
| G9 | Nibe/Ochsner/Alpha Innotec | F2120, S2125, GMSW-12, AIR 11, **Hybrox 8**, Hybrox 16 |
| G10 | Sonstige | Kermi x-change dynamic pro M, Dimplex LA 1118CP + SI 11TU, Waterkotte EcoTouch 5014, iDM Terra SWM |

Qualität: 41× datenblatt, 3× prüfbericht. Typ: 36× luft/wasser, 8× sole/wasser.
Testpunkte: 313 erfasst, P_el 220× belegt (104 abgedruckt, 116 abgeleitet, als solches markiert).
Modulationsgrenzen: 27/44 Modelle.

## Abweichungen & Offen

- **Vaillant „flexTHERM plus“** — Produkt existiert nicht unter diesem Namen (Verwechslung mit
  flexoTHERM exclusive); aus Liste gestrichen, durch flexoTHERM exclusive VWF 87/4 (Sole) ersetzt.
- **Panasonic WH-MDC07F3E5** — F-Generation hatte kein 7-kW-Datenblatt (Modellseite 404);
  stattdessen Nachfolger H-Gen WH-MDC07H3E5 dokumentiert. Zusätzlich aufgenommen: J-Gen
  WH-MDC07J3E5 und R290-L-Serie WH-WDG07LE5 (Katalog 2025/26, 6 Pflichtpunkte, max VL 75 °C).
- **Offen: Lambda „EU-LW 7“ (Sole)** — aktuelle Lambda-Palette ist luftig (Eureka EU-L);
  Altdatenblatt des Sole-Altgeräts nicht auffindbar.

## Problematisch / Erkenntnisse

- **Pflichtpunkte A2/W50 und A-7/W50 publiziert praktisch kein Hersteller.** Nur 4/44 Modelle
  haben alle sechs Luft-Pflichtpunkte. Empfehlung: Schema lockern (W50-Punkte optional,
  W45/W55-Interpolation im Auswerter) oder Pflichtliste auf die real verbreiteten Punkte
  A7/W35, A7/W55, A2/W35, A-7/W35 (+ B0/W35) reduzieren.
- **Steigende P_th bei sinkender Außentemperatur** (Viessmann, Wolf, Lambda, Vaillant-Split):
  Datenblätter weisen je Punkt unterschiedliche Modulationsstufen aus, nicht den Nennpunkt.
  Als Flag `pth_a7_nicht_groesser_a-7` markiert, nicht gelöscht. Für die Exogen-Vorrechnung
  ggf. nur W35-Spalte verwenden.
- **COP A7/W35 > 5.5** bei neuen R290-Geräten (Wolf CHA 5.7, Lambda 6.0): Plausi-Band aus dem
  Auftrag ist für die R290-Generation zu eng — Anpassung nach oben nötig (Entscheidung offen).
- **Modulation fehlt bei 17/44** (v. a. Vaillant, Panasonic, Dimplex) — Hersteller nennen
  min/max meist nur in Installationsanleitungen/App. Siehe README, Offene Frage 1.
- Zwei Recherche-Runner (Vaillant, Daikin-Nachläufer) sind in Endlosschleifen gestorben;
  Rest wurde händisch übernommen und gegen Original-PDFs/Produktseiten geprüft.

## Prüfen

`python3 scripts/wp_kennfeld_check.py --csv data/wp_kennfelder.csv`
→ 44 Modelle: 0 Strukturfehler, Flags wie oben (Ausreißer markiert, nie gelöscht).
