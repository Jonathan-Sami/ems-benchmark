# G10 (sonstige) — Progress

Stand: 2026-12-14. Shard: `g10_sonstige.json` (5 Modelle).

## Erledigt

### 1. Kermi x-change dynamic pro M — erledigt
- Quelle: Kermi „Hardfacts"-Datenblatt-Flyer `Flyer_Hardfacts_Waermepumpe_dynamic_pro.pdf` (denk-energy.de-Spiegel, DE/8158878/01.26); identische Werte im Kermi-Prospekt auf buderus.com (o601219) und bei denk-energy/unidomo.
- Punkte: A7/W35 3,90 kW/5,90 · A2/W35 4,97/4,95 · A-7/W35 8,91/3,37 (alle 5 K, P_el abgedruckt).
- A7/W55, A2/W50, A-7/W50: im öffentlichen Datenblatt nicht tabelliert → null-Einträge + Flags.
- Auffällig: „Nennwärmeleistung" bei 5 K = Untergrenze des Heizleistungsbereichs (3,9–9,4 kW bei A7/W35) → COP A7/W35 5,90 außerhalb Plausi-Band, P_th(A7)<P_th(A-7) → Flags markiert, Werte wie abgedruckt übernommen.

### 2. Dimplex LA 1118CP (Luft/Wasser, aktuelle R290-Monoblock-Linie, ~11 kW) — erledigt
- Quelle: Dimplex-Factsheet `Dimplex_LA1118CP_Factsheet_fd0506_de.pdf` (dimplex.eu, 06/25).
- Punkte: A7/W35 5,4 kW/COP 5,6 · A2/W35 5,6/4,3 („optimiert") · A-7/W35 11,2/2,9. P_el nirgends abgedruckt → abgeleitet.
- Keine W50/W55-Punkte, keine Modulationsgrenzen im Factsheet → null-Einträge + Flags.
- Hinweis: ältere LA-Baureihe (LA 9/11/16 TU) hat vollständige Kennwerttabellen, ist aber nicht die aktuelle R290-Linie → nicht verwendet.

### 3. Dimplex SI 11TU (Sole/Wasser) — erledigt (statt „LD/LDS … TW")
- Auftrag nannte LD/LDS … TW: keine öffentlichen Datenblätter dieser abgekündigten Reihe auffindbar (Suchen: „LD 11 TW" etc.).
- Ersatz: aktuelle Sole/Wasser-Baureihe SI …TU, Produktdatenblatt SI 11TU (HSB-Spiegel des offiziellen Dimplex-Dokuments).
- Punkte: B0/W35 10,9 kW/COP 4,9 (Nennaufnahme 2,22 kW abgedruckt) · B0/W45 10,4/3,7 · B0/W55 10,0/2,9 · B-5/W45 9,1/3,2. B0/W50 nicht tabelliert → null + Flag.
- Modulation: nur Leistungsaufnahme min/max (2,22/4,30 kW), keine Heizleistungsgrenzen → modulation null + Flag.

### 4. Waterkotte EcoTouch 5014.5 Ai (Sole/Wasser) — erledigt
- Quelle: offizielles Datenblatt Z23945 (EcoTouch 5029 Ai, 03/2024) auf content.waterkotte.eu; Werteendeckung mit waterkotte.ch-Download.
- Punkte: B0/W35 10,4 kW/5,1 (Aufnahme 2,1 kW abgedruckt) · Zusatz W10/W35 14,0/6,4 (Grundwasser). B0/W50 nicht tabelliert → null + Flag.
- Modulation nicht angegeben (Festlauf-Scroll) → null + Flag. Max VL 63 °C (Einsatzgrenze B0/W63).

### 5. iDM TERRA SWM 3-13 (Sole/Wasser) — erledigt (statt „WPM")
- Auftrag nannte „WPM-Baureihe": iDM Energiesysteme (idm-energie.at) führt keine Baureihe „WPM" (4 Suchen, u. a. iPump/TERRA-Übersichten). TERRA SWM ist die Sole/Wasser-Reihe mit richtiger Kennfeld-Tabelle.
- Quelle: Produktunterlage TERRA SWM 3-13/6-17 (siblik.com-Spiegel, Dokument IDM191162), Abschnitt 2.9 „Leistungsdaten … Sole nach EN14511"; B0/W35-Werte deckungsgleich mit iDM-Produktblatt.
- Punkte (Nennreihe, Sole 0 °C): B0/W35 6,60 kW/5,01 · B0/W45 6,14/3,80 · B0/W55 5,76/3,00 · B0/W62 5,40/2,47 (alle P_el abgedruckt). B0/W50 nicht in der Tabelle (W45/W55 stattdessen) → null + Flag.
- Modulation 3–13 kW laut Produktblatt.

## Übersprungen

### 6. Yuma G3 air — übersprungen: Produkt nicht auffindbar
- 4 echte Suchen („Yuma G3 air Datenblatt", „Yuma G3 air Wärmepumpe", „Yuma Energy G3 R290", „support.yuma.de Wärmepumpe").
- yuma.de/support.yuma.de = Balkonkraftwerk-/PV-Anbieter (Yuma Flat/Roof), kein Wärmepumpen-Sortiment, kein „G3 air". Treffer „G3 air" gehören zu Midea M-Thermal G3 (fremder Hersteller, nicht über Yuma belegbar). Kein Eintrag.

### 7. KWT T-Soul — übersprungen: kein öffentliches Datenblatt
- 3 echte Suchen („KWT T-Soul", „T-Soul Wärmepumpe", „KWT Kälte Wärmetechnik T-Soul").
- KWT Kälte-Wärmetechnik AG (Worb/CH, Viessmann-Gruppe) baut Gross-WP (15–2000 kW) nach Kundenspezifikation, keine Produktseite/PDF mit „T-Soul" und keiner Kennfeld-Tabelle gefunden. Kein Eintrag.

## Check
- `python3 scripts/wp_kennfeld_check.py --shards data/_shards` → Exit 0, **0 Strukturfehler** über alle Shards; G10-Einträge fehlerfrei, nur Plausi-Flags.
- Systematik im Check-Script (nicht änderbar, da fremde Datei): `klassifiziere()` prüft A2/W35 (Toleranz ±2 K, umfasst damit auch 0 °C) VOR B0/W35 → jeder Sole-Eintrag mit korrektem T_amb_C=0 wird als A2/W35 klassifiziert und meldet `punkt_fehlt:B0/W35` + `cop_ausserhalb_band:A2/W35` als Fehlalarm (betrifft auch Fremd-Shards, z. B. buderus-logatherm-wps6-1). Daten bleiben korrekt bei 0 °C (Sole-Eintritt wie abgedruckt).
- Ebenso meldet der Check `cop_faellt_nicht_mit_abstand` bei steigender T_amb bei gleicher T_flow — bei Sole/Grundwasser physikalisch falsch (wärmere Quelle → besserer COP); bei Luft-WP markiert der Check reguläres Verhalten (Prüflogik scheint dort invertiert). Keine Datenänderung deshalb.

## Nachverdichtung 2026-12-15 (Lücken-Nachrecherche)
- kermi-x-change-dynamic-pro-m — A7/W55: nicht gefunden (R290-Technik-Datenblatt Kermi.com KIPP_Prospekt 2025 + Datenblatt pro ac AW E: kein A7/W55-Punkt, nur Heizleistungsbereich A-7/W55 4,0–12,0 kW) → bleibt null + Flag.
- dimplex-la-1118cp — Modulation: GEFÜLLT 4,65–10,45 kW (Dimplex Projektierungshandbuch online, Kennlinientabelle Heizwasseraustritt W35, Qh min/max bei Luft +7 °C; A-7-Max 11,20/2,90 deckungsgleich mit Geräteinformation → Tabelle ist W35). Flag modulation_unvollständig entfernt. Randnotiz außerhalb des Auftrags: dieselbe Wiki-Seite nennt A7/W55 = 4,0 kW/COP 3,2 (punkt_fehlt:A7/W55 könnte damit gefüllt werden).
- dimplex-si-11tu — Modulation + B0/W50: Montageanweisung FD 0507 (SI 6–18TU) belegt Leistungsstufen=1, ErP-Tabelle „Leistungssteuerung: fest" → kein Modulationsbereich abgedruckt; B0/W50 nicht tabelliert (B0/W35/45/55, B-5/W45) → bleibt null + Flags.
- waterkotte-ecotouch-ai-5014-5 — Modulation: Festlauf-Scroll; Inverter ist eigenes Modell (Serie „…AI Omvormer", nl-Installationsanleitung), keine min/max-Heizleistung abgedruckt → bleibt null + Flag.
- idm-terra-swm-3-13 — B0/W50: iDM Produktkatalog 2025 (oeko-therm-systems.at) nennt nur S0/W35 (Max 13,28 / Nenn 6,60 kW); Kennfeld-Reihe W35/45/55/62 → B0/W50 nicht abgedruckt → bleibt null + Flag.
