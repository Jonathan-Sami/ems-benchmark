# Fortschritt Kennfeld-Recherche (wp_kennfelder)

Stand: 15.12.2026, Abschluss Durchgang 2 (Herstellerlisten-Vollabdeckung).
Datensatz: **93 Modelle / 70 Hersteller** in `data/wp_kennfelder.json`
(Merge aus `data/_shards/`, je Gruppe eigene `g<N>_*_progress.md` als Audit-Spur).
Modelliste Durchgang 1: `data/wp_modelle.md`; Quelle der Erweiterung:
`data/EMS-Benchmark_Herstellerlisten.md` Abschnitt 4 (88 WP-Hersteller).

## Durchgang 1 (14.12.): Bestseller G1–G10, 44 Modelle / 22 Hersteller

| Gruppe | Hersteller | Modelle |
|---|---|---|
| G1 | Viessmann | Vitocal 250-A, 252-A, 200-S, 151-A |
| G2 | Vaillant | aroTHERM plus 75/6 + 105/6, aroTHERM Split 105/5, flexoTHERM exclusive 87/4 |
| G3 | Bosch/Buderus | CS5800i AW, CS6800i AW, Logatherm WPLS8-2, WPS6-1 |
| G4 | Daikin/Rotex | Altherma 3 H MT, 3 W, 3 H HT, Rotex HPSU compact classic |
| G5 | Stiebel Eltron | WPL-A 07 HK Premium, WPL-A 07-2 W Plus, WPE-i 12-1 Plus, WPE-i 12 HKW |
| G6 | Wolf/Lambda | CHA-07/400V, CHA-10/400V, CHA-16-20, Eureka EU10L |
| G7 | Panasonic/Mitsubishi | Aquarea H WH-MDC07H3E5, J WH-MDC07J3E5, L WH-WDG07LE5, Ecodan PUHZ-SHW80, PUZ-WM85YAA |
| G8 | LG/Samsung/Toshiba/Hitachi | Therma V S HM161MR, EHS Mono AE080, Estia BiBloc HWP-801, Yutaki S Combi |
| G9 | Nibe/Ochsner/Alpha Innotec | F2120, S2125, GMSW-12, AIR 11, **Hybrox 8**, Hybrox 16 |
| G10 | Sonstige | Kermi x-change dynamic pro M, Dimplex LA 1118CP + SI 11TU, Waterkotte EcoTouch 5014, iDM Terra SWM |

## Durchgang 2 (15.12.): Restliche Hersteller der Liste, +49 Modelle / +48 Hersteller

Pro Hersteller das aktuelle Volumenmodell (L/W bevorzugt), je ein Shard g11–g23.

| Gruppe | Hersteller (Modelle) |
|---|---|
| G11 DACH | tecalor TTL 7.1, Roth ThermoAura FR 11, SolvisLea 7 Pro, M-TEC WPLK 412 |
| G12 Premium | Hoval Belaria pro 24, Weishaupt Evoblock WEB 7/10, MHG ecoWP 2Xe 8, REMKO WKF 130 |
| G13 Schwestermarken | Junkers Supraeco A SAS 8-2, Nefit EnviLine 7.0, Worcester CS2000 AWF 8, Brötje BLW NEO 8, Saunier Duval Genia Air Max 5 |
| G14 EU | Remeha Mercuria Ace E 6, Atlantic Alféa Extensa 8, CTC EcoAir 510M, Thermia iTec XTR M, Aira HPO-AW-8 |
| G15 AT/CH | Heliotherm S12L-M-CC, Oertli Aero 6-15a, emcal LWA 16, Ygnis AirCalor 17-HT, Kronoterm ADAPT 2 M |
| G16 Asien | Midea M-Thermal MHC V8WD2N7, Hisense Hi-Therma 120, Haier Super Aqua 122, Newntide Hi-Master V, Gorenje Aerogor 13 |
| G17 Nische DE | ratiotherm Max-AirMono F17, Novelan LAVS 12.2R3, SmartHeat bravour 008 BWi (S/W) |
| G18 Gebäude | Nilan AIR9, Kampmann KaClima S 5.1, ELCO AEROTOP EVO PLUS 24, Drexel+Weiss x² S5 (S/W), CTA AH CV 12a |
| G19 HVAC | Carrier AquaSnap 30AWH008, Systemair SYSHP MINI 07, Stulz S-Klima SAS70RN2 |
| G20 Nischentechnik | Thermotion TMHP 9-290, heatrex Eco9-lw, Ecoforest ecoAIR 3-18 PRO, HIDROS WZT 252 |
| G21 Kessel/Asien | Austria Email LWPM 8 PRO, Yanmar AerYa 45 kW, Beglau DIVDIK-R290 54 (S/W, BAFA-Liste) |
| G22 Rest | KNV Topline S2125-16 (NIBE-Konzern), Michl Technik SMP1/V2 |
| G23 | SOLARFOCUS vampair ECO 08/1 |

## Ohne Kennfeld-Quelle (18 Hersteller, nur Progress-Eintrag im Shard)

Kein EN-14511-Datenblatt im DE/EU-Programm auffindbar (Begründung je Gruppe in
`data/_shards/*_progress.md`): SONNENKRAFT (nur Legacy), AEG Haustechnik (nur
Warmwasser-WP EN 16147), PEGO, Phnix (nur Bereichsangaben), Andivi (nur Sensorik),
1 Eco Design (nur Brauchwasser-WP), S+W (COP ohne P_th belegt), Siemens (nur
Climatix-Regler), Schneider Electric (nur HEMS), Trane (nur US/Gewerbe),
FläktGroup (nur Gewerbe), aqotec (kein WP-Portfolio mehr), Akvaterm
(Speicher-Marke), Acalor (Gasmotor-WP), TEDOM (BHKW), AISIN, Consolar
(PVT/Direktverdampfer), Dürr thermea (WP-Geschäft 2017 eingestellt).

## Kennzahlen gesamt (93 Modelle)

- Testpunkte: 649 erfasst, COP belegt 447× (davon P_el abgeleitet 224×, markiert)
- Reduzierte Luft-Pflichtliste (A7/W35, A7/W55, A2/W35, A-7/W35): 50/93 komplett
- Vollständige 6er-Liste inkl. W50: 8/93 — A2/W50 und A-7/W50 publiziert praktisch kein Hersteller
- Modulation beziffert: 64/93
- Typ: 82× luft/wasser, 11× sole/wasser; Qualität: 89× datenblatt, 4× prüfbericht
- dokumenttyp-Enum erweitert um katalog/prospekt/förderliste (MHG, Newntide, Beglau)

## Nachverdichtung (15.12., 4 Wellen)

Lückenpass über alle Shards: nur null-Werte gefüllt, nie bestehende Werte überschrieben,
nur abgedruckte Herstellerwerte. Ergebnis: +23 COP-Punkte (v. a. A7/W55 aus
Planungsanleitungen/Kennfeldtabellen: Viessmann 4/4, Wolf 3/3, tecalor, Roth, Solvis,
Hoval, MHG, Worcester, Saunier Duval, Mitsubishi, Thermia, Ecoforest), +8 Modulations-
bereiche (u. a. Stiebel WPL-A, Daikin, Vaillant-Split, Brötje, Samsung, Kronoterm,
Dimplex LA, Nilan). Viele Nichtfüllbar-Fälle sind jetzt dokumentiert (Vermerk je Modell
in quelle.hinweis + *_progress.md): NIBE/Ochsner drucken kein A7/W55 bzw. keine
Modulation (On/Off), Aquarea min/max nirgends publiziert, ErP-Pdh/COPd-Tabellen
(Junkers/Nefit/Remeha/Thermia) sind versteckte W35-Werte und wurden bewusst NICHT als
W55 übernommen.

## Erkenntnisse (unverändert aus D1 + neu)

- Pflichtpunkte Empfehlung: Reduktion auf A7/W35, A7/W55, A2/W35, A-7/W35 (+B0/W35).
- Plausi-Band COP A7/W35 ≤5.5 für R290-Generation zu eng (Wolf 5.7, Lambda 6.0,
  Austria Email 5.92, CTC 5.7) — als Flag markiert, nicht gelöscht.
- P_th(A7) < P_th(A-7) ist bei R290-Invertern verbreitet (Volllast- vs.
  Teillast-Nennpunkt) — D1-Liste (Viessmann/Wolf/Lambda) gilt jetzt auch für
  Tecalor, Hoval, emcal, Carrier, Systemair, Austria Email, KNV u. a.
- Asien-OEMs (Midea, Newntide, Hisense) liefern teils bessere Datenblätter als
  deutsche Nischenanbieter; Newntide über SCDI-Zertifikat mit A2/W35 + A-7/W55.
- HVAC-Konzerne (Trane, Carrier, Fläkt, Stulz, Systemair) sind für den
  Wohnbau-Benchmark nur teils relevant: nur 3 von 7 haben EU-Wohnbau-Datenblätter.

## Prüfen

`python3 scripts/wp_kennfeld_merge.py && python3 scripts/wp_kennfeld_check.py --csv data/wp_kennfelder.csv`
→ 93 Modelle: 0 Strukturfehler, Flags wie oben (Ausreißer markiert, nie gelöscht).
