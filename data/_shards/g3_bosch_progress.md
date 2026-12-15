# G3 Bosch/Buderus — Fortschritt

Stand: 2026-12-14

## Erledigt (4/4)

### 1. Bosch CS5800i AW 7 — bosch-cs5800i-aw-7 ✅
- Quelle: Planungsunterlage Compress CS5800iAW/CS6800iAW, Dok 6721891866 (2025/04),
  https://bosch-de-de.boschhc-documents.com/download/pdf/file/6721891866.pdf
- Außeneinheit AW 7 OR-S (einphasig); Daten sind in der PL gemeinsam mit CS6800iAW ausgewiesen.
- Punkte: A7/W35 (nominal 2,84 kW / COP 4,85), A2/W35 (nominal 2,87 / 4,06, P_el 0,71 kW abgedruckt),
  A-7/W35 (max 6,71 / 2,36), A7/W55 (max 7,45 / 2,64).
- A2/W50, A-7/W50: in der PL nirgends tabelliert (nur Kennlinien-Diagramme, nicht abgelesen) → null + Flag.
- Modulation 1,8–7,1 kW (A2/W35). Max. Vorlauf 60 °C (Heizbetrieb).

### 2. Bosch CS6800i AW 10 — bosch-cs6800i-aw-10 ✅
- Quelle: dieselbe PL 6721891866 (2025/04), Außeneinheit AW 10 OR-T (dreiphasig).
- Punkte: A7/W35 (nominal 5,58 / 4,84), A2/W35 (nominal 4,59 / 4,48, P_el 1,02 kW abgedruckt),
  A-7/W35 (max 9,57 / 2,47), A7/W55 (max 12,07 / 2,26).
- A2/W50, A-7/W50: nicht tabelliert → null + Flag.
- Modulation 2,1–11,7 kW (A2/W35). Max. Vorlauf 75 °C. R290.
- Hinweis: Produktseite/Broschüre nennen gerundete Nennwerte (5,6 kW / COP 4,8); PL-Werte mit mehr
  Nachkommastellen haben Vorrang.

### 3. Buderus Logatherm WPLS8.2 — buderus-logatherm-wpls8-2 ✅
- Quelle: Buderus Planungsunterlage Logatherm WPLS6.2…13.2 RE/RB/RT/RTS (2019/05),
  https://www.heima24.de/shop/images/products/media/pu-buderus-Waermepumpe-Split-Logatherm-WPLS6-2-13-2-RE-RB-RT-RTS.pdf
- ODU Split 8: A7/W35 5,4 kW / 1,1 kW / COP 4,80; A2/W35 5,2 / 1,5 / 3,48; A-7/W35 7,2 / 2,8 / 2,61
  (alle mit abgedruckter elektr. Leistungsaufnahme → P_el_abgeleitet=false).
- A7/W55, A2/W50, A-7/W50: nur als Diagramm/Fußnote, keine Wertetabelle → null + Flag.
- Modulation 2–8 kW. Max. Vorlauf 55 °C (PL) bzw. WTOL 57 °C (ErP-Datenblatt 6720844005). R410A, Split.
- ErP-Produktdatenblatt (unidomo 6720844005) enthält Teillast-Pdh/COPd, deren Vorlauftemperatur
  (35 vs. 55 °C) aus dem Auszug nicht eindeutig hervorgeht → bewusst NICHT verwendet (Nicht-Raten-Regel).

### 4. Buderus Logatherm WPS 6-1 — buderus-logatherm-wps6-1 ✅
- Quelle: Buderus Planungsunterlage WPS .. K-1 / WPS ..-1 / WSW196i (2019/01),
  https://documents.unidomo.de/de/buderus/6720820777.pdf
- Generation "-1" (verbreitete Baureihe ~2012–2019, Copeland fixed scroll, R410A).
- B0/W35: 5,8 kW / COP 4,4 / P_el 1,32 kW abgedruckt. B0/W45: 5,6 / 3,4 (P_el abgeleitet 1,65).
- B0/W50: nicht ausgewiesen (nur W35/W45) → null + Flag.
- Modulation: Festdrehzahl → null/null + Flag modulation_unvollstaendig. Max. Vorlauf 62 °C.
- WPS ..-VS-Generation: keine greifbare Datenblatt-Tabelle mit B0/W50 gefunden (Suche lieferte nur
  Schweizer WPS 412/618-V2 und ältere R407c-Generationen) → bei Generation -1 geblieben.

## Suche-Log
1. site:bosch-homecomfort.com CS6800i AW Datenblatt → Produktseiten + Broschüre
2. WPLS2 Datenblatt → buderus.lu-Prospekt + heima24-PL (Voll-PDF geladen, pdftotext)
3. CS6800i technische Unterlagen A7/W55 → PL 6721891866 (boschhc-documents, geladen, pdftotext)
4. WPS VS B0/W50 → nichts Passendes; 5. unidomo WPLS Produktdatenblatt → ErP-Teillast (verworfen, s.o.)

## Check
`python3 scripts/wp_kennfeld_check.py --shards data/_shards --csv <scratch>/check.csv` → EXIT=0,
eigene Einträge ohne Strukturfehler (CSV extra nach scratch umgeleitet, um data/wp_kennfelder.csv
nicht zu überschreiben). Erwartete Flags:
- cop_ausserhalb_band: A-7/W35 = 2,36 (CS5800i) bzw. 2,47 (CS6800i) knapp unter Leitplanke 2,5;
  A7/W55 = 2,26 (CS6800i) unter 2,4 — alles abgedruckte Herstellerwerte, nur markiert.
- pth_a7_nicht_groesser_a-7: entsteht, weil Hersteller A7/A2 als Nenn-/Teillastwerte und A-7 als
  Maximalwert ausweisen (EN 14825-Mix), kein Datenfehler.
- cop_faellt_nicht_mit_abstand:W35: Skript-Artefakt (greift bei allen luft/wasser-Shards, auch Fremd-Shards).
- punkt_fehlt:B0/W35 beim WPS: Skript-Artefakt, B0 (0 °C) fällt in die ±2-K-Toleranz von A2 → wird als
  A2/W35 klassifiziert; B0/W35-Datensatz ist vorhanden (betrifft alle sole/wasser-Shards).

## Nachverdichtung 2026-12-15 (Lücken-Nachrecherche, keine Änderungen an g3_bosch.json)
- buderus-logatherm-wpls8-2 — A7/W55: nichts gefunden (4 Suchen: extended Datenblatt/EN 14825, GEG-Kennwerte-PDF, ErP-Datenblatt, Prospekt). GEG-Kennwerte-Tabelle (buderus.de, Produkt-Kennwerte Jahresprimärenergiebedarf) weist WPLS8.2 nur bei −7 °C und +10 °C aus (W55: 6,36 kW/1,55 bei −7 °C; 8,50/2,44 bei +10 °C), 7-°C-Spalte leer → kein A7/W55 abgedruckt → bleibt null + Flag.
- buderus-logatherm-wps6-1 — Modulation + B0/W50: Copeland-Festdrehzahl-Scroll, nirgends Modulationsbereich abgedruckt; GEG-Kennwerte-PDF bestätigt B0 nur W35/W45/W55 (5,7/4,23 · 5,3/3,24 · 5,2/2,7), kein W50 → beide Lücken bleiben null + Flags.
