# G6 Wolf + Lambda — Fortschritt

Stand: 2026-12-14

## Erledigt (Shard: g6_wolf_lambda.json)

### 1. Wolf CHA-07/400V — erledigt
- Quelle: WOLF Technische Broschüre CHA-07/10, Dok-Nr. 4801289, Stand 202408
  (https://www.glo24.de/mediafiles/PDF/Wolf/4801289_202408.pdf, Distributoren-Spiegel;
  wolf.eu-Downloadcenter liefert PDFs nur hinter Formular).
- Tabelle „Heizleistung/COP — Nennleistung nach EN14511“ (S. 11–13): A2/W35 5,15/4,54 ·
  A7/W35 4,50/5,47 · A10/W35 2,97/5,88 · A-7/W35 5,88/2,73 · A-7/W45 5,78/2,42 ·
  A-7/W55 5,69/2,02 · A-7/W65 5,36/1,41.
- Pflichtpunkte A7/W55, A2/W50, A-7/W50 im Datenblatt NICHT abgedruckt → null-Einträge
  mit Flag punkt_fehlt.
- P_el nirgends abgedruckt → überall abgeleitet (P_th/cop, 2 Nacher).
- Modulation 2,2–7,0 kW (Leistungsbereich A2/W35). Max Vorlauf 70 °C. Kältemittel R290.

### 2. Wolf CHA-10/400V — erledigt
- Gleiches Dokument (4801289), rechte Spalte: A2/W35 5,75/4,65 · A7/W35 4,10/5,72 ·
  A10/W35 3,75/6,05 · A-7/W35 7,95/2,88 · A-7/W45 7,62/2,45 · A-7/W55 7,66/2,06 ·
  A-7/W65 7,68/1,45.
- Modulation 3,0–10,0 kW (A2/W35). Max Vorlauf 70 °C.
- Hinweis: „Max. Leistungsaufnahme Verdichter A2/W35 = 2,3 kW“ ist nur Verdichterwert,
  nicht als P_el verwendet.
- „Warentest-Zweiter“-Label aus Auftrag konnte nicht verifiziert werden (nicht Teil der Daten).

### 3. Wolf CHA-16/20 — erledigt
- Quelle: WOLF Planungsinformation CHA-16/20, Dok-Nr. 4801847, Stand 202311
  (https://www.glo24.de/mediafiles/PDF/Wolf/4801847_202311.pdf), Technische Daten S. 46–48.
- EN14511-Nennleistung: A2/W35 9,9/4,6 · A7/W35 7,3/5,7 · A-7/W35 11,9/3,2.
  Zusätzlich Maxleistung-Punkte A-7/W35 16,7/3,0 · A-7/W45 16,1/2,5 · A-7/W55 15,9/2,1 ·
  A-7/W65 14,3/1,6 (Flag maxleistung_statt_nennleistung).
- A7/W55 existiert nur als EN-14825-Teillastwert (EU-813/2013-Tabelle S. 72: 5,9 kW/COP 5,2),
  nicht als EN-14511-Nennpunkt → Pflichtpunkt null + Flag.
- Modulation 5,1–18,0 kW (A2/W35). Max Vorlauf 70 °C.

## Übersprungen (kein Eintrag)

### 4. Lambda „EU-L 7 LW“ (luft/wasser) — uebersprungen
- 15+ Suchen (inkl. site:lambda.eu, Namensvarianten EU-L 7 / EUL 7 / EU-LW 7 / Eureka).
- lambda.eu ist nicht erreichbar (curl exit 28, Wayback ohne Datenblatt-PDFs).
- Offizielle Herstellerdomain ist lambda-wp.com (LAMBDA Wärmepumpen GmbH, EU-L-Serie „Eureka“):
  aktuelle Modellreihe 2026 = EU10L, EU13L, EU15L, EU20L, EU35L (10–35 kW),
  ausschließlich Luft/Wasser-Monoblock. Ein 7-kW-Modell „EU-L 7 LW“ existiert in keiner
  auffindbaren Lambda-Unterlage (Prospekt 2026: https://www.lambda-wp.com/fileadmin/userdaten/docs/LAMBDA_Prospekt_2026pdf.pdf).
- Regelkonform: nichts Belegbares → kein Eintrag erfunden.

### 5. Lambda „EU-LW 7“ (sole/wasser) — uebersprungen
- Lambda (aktuelle LAMBDA Wärmepumpen GmbH) führt keine Sole/Wasser-Baureihe;
  eine Serie „EU-LW“ existiert nicht (nur EU-L Luft-Serie). Auch historisch (Lambda Heizsysteme,
  lambda.eu, insolvenzbedingt offline) kein Datenblatt „EU-LW 7“ auffindbar.

## Nachfolger-Hinweis für die Projektsteuerung
Falls Lambda-Daten für den Benchmark gebraucht werden: die real existierende EU-L-Serie
(EU10L/EU13L/EU15L) hat im Prospekt 2026 eine vollständige EN-14511-Tabelle
(A7W35, A2W35, A-7W35, A-15W35, A7W45, A7W55, A-7W55), z. B. EU10L:
A7W35 3,6 kW/COP 6,02 · A2W35 5,6/5,21 · A-7W35 9,7/3,68 · A7W55 4,7/3,68 · A-7W55 9,4/2,42.
Diese Modelle waren aber nicht im G6-Auftrag → bewusst nicht aufgenommen.

## Checker
python3 scripts/wp_kennfeld_check.py --shards data/_shards → Ergebnis siehe Abschlussmeldung
(CSV-Export nach scratch umgeleitet, um daten/wp_kennfelder.csv nicht zu überschreiben).
- [x] Lambda Eureka EU10L — Kai-Nachtrag: geplante "EU-L 7 LW" ist Altgerät ohne aktuelle Datenblatt-Quelle; EU10L (TEC-Datenblatt 2026/4) als Nachfolger dokumentiert, Plausi-Flags wegen steigender P_th bei sinkender AT
- [ ] Lambda Sole "EU-LW 7": offen — aktuelle Lambda-Palette luftig, Altdatenblatt nicht auffindbar

## Nachverdichtung A7/W55 (2026-12-15)
- Wolf CHA-07/400V — A7/W55 gefüllt: 7,0 kW / COP 3,0 / P_el 2,3 kW (abgedruckt, P_el_abgeleitet=false); Quelle: Wolf-Kennfeld „Výkonové parametry CHA 07/400V" (wolf.eu Downloadcenter, Stand 11/2020), 100%-Last-Zeile; Flag maxleistung_statt_nennleistung gesetzt (kein EN14511-Nennpunkt abgedruckt); Plausi ok (7,0 > 5,69; COP in Band 2,4–3,5).
- Wolf CHA-10/400V — A7/W55 gefüllt: 10,1 kW / COP 3,0 / P_el 3,3 kW (abgedruckt, P_el_abgeleitet=false); Quelle: Wolf-Kennfeld „Výkonové parametry CHA 10/400V" (wolf.eu Downloadcenter, Stand 11/2020), 100%-Last-Zeile; Flag maxleistung_statt_nennleistung; Plausi ok (10,1 > 7,66; COP in Band).
- Wolf CHA-16/20 — A7/W55 gefüllt: 20,0 kW / COP 2,9 / P_el 6,8 kW (abgedruckt, P_el_abgeleitet=false); Quelle: Wolf-Kennfeld „Výkonové parametry CHA 16/20" (wolf.eu Downloadcenter, Stand 09.11.2022), max-Zeile; Flag maxleistung_statt_nennleistung; Plausi ok (20,0 > 15,9 Max A-7/W55; COP in Band).
