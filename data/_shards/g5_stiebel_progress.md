# G5 Stiebel Eltron — Fortschritt

Stand: 2026-12-14. Shard: `data/_shards/g5_stiebel.json` (4 Einträge).

## Modell 1: WPL-A 07 HK 230 Premium (Best.-Nr. 200123) — ERLEDIGT
- Quelle: https://www.stiebel-eltron.de/de/produkte/200123.techdata.pdf (Technisches Datenblatt, per pdftotext -layout spaltensicher extrahiert).
- Punkte: A7/W35 3,31 kW/COP 5,42 · A2/W35 4,30 kW/COP 4,30 · A-7/W35 6,87 kW/COP 2,93. Alle W35; W55/W50-Punkte im Datenblatt NICHT abgedruckt → null + punkt_fehlt-Flags.
- P_el nirgends abgedruckt → abgeleitet (0,61 / 1,00 / 2,34 kW).
- Modulation: keine min/max-Angabe im Datenblatt → null/null + Flag modulation_unvollstaendig.
- max VL 75 °C (Einsatzgrenze heizungsseitig max). Kältemittel R454C. Warentest-10/2023-Modell (Split mit Hydrobox).
- Auffälligkeit: A7/W35 P_th (3,31) < A-7/W35 P_th (6,87) — so abgedruckt, übernommen + geflaggt.

## Modell 2: WPL-A 07.2 W Plus HK 230 (Best.-Nr. 208427) — ERLEDIGT
- Aktuelle R290-Luft/Wasser-Monoblock-Linie = "wpnext" WPL-A xx.2 Trend/Plus (5/7/10/13/17 kW bei A-7/W35). Recherchiert über Stiebel-Presse (stiebel-eltron.ch wpnext, stiebel-eltron.de Produktneuheit 260223) — die im Task-Hint vermuteten Namen "LWWP-A … pro"/"BLW-MC … pro" existieren bei Stiebel nicht.
- Gewählt: 208427 (weiße Plus-Variante) — Techdata mit vollständigster Tabelle (W55-Punkte + Leistungsaufnahmen + min/max). Anthrazit-Pendant 206122 hat identische W35-Werte.
- Quelle: https://www.stiebel-eltron.de/de/fachkunden/produkte/208427.techdata.pdf
- Punkte: A7/W35 3,05/5,50/0,56 · A7/W55 2,65/3,19/0,83 · A2/W35 3,29/4,57/0,72 · A2/W55 4,43/2,84/1,56 · A-7/W35 7,09/3,25/2,18 · A-7/W55 7,09/2,58/2,74 · A-7/W65 6,71/1,99/3,37 · A-7/W75 5,64/1,58/3,57 (alle P_el abgedruckt). A2/W50, A-7/W50 nicht abgedruckt → null + Flags.
- Modulation 1,71–8,47 kW (min/max-Zeilen). max VL 75 °C. COP A2/W35 4,57 knapp über Band 3,0–4,5 (wie abgedruckt).

## Modell 3: WPE-I 12.1 Plus H 400 (Best.-Nr. 207178) — ERLEDIGT
- Aktuelle Sole/Wasser-Linie = "wpnext" WPE-I x.1 Plus (R290, 7/12/17 kW).
- Quelle: https://www.stiebel-eltron.de/de/produkte/207178.techdata.pdf
- Punkte: B0/W35 6,20 kW/COP 4,87 (P_el abgeleitet 1,27). B0/W50 nicht abgedruckt → null + Flag. Techdata der Plus-Serie ist sehr dünn (nur B0/W35).
- Modulation 2,7–11,6 kW. max VL 70 °C (Produktbroschüre; Techdata ohne Einsatzgrenzen).

## Modell 4 (Zusatz): WPE-I 12 HKW 230 Premium (Best.-Nr. 202480) — ERLEDIGT
- Parallel aktuelle R454C-Sole/Wasser-Linie (Kompakt mit WW-Speicher), deutlich Datenblatt-reicher als die Plus-Linie.
- Quelle: https://www.stiebel-eltron.de/de/fachkunden/produkte/202480.techdata.pdf (Achtung: /de/produkte/-Version enthält KEINE B0/W55-Zeile, /de/fachkunden/-Version schon!)
- Punkte: B0/W35 4,19/5,01/0,84 · B0/W55 4,20/3,13/1,34 (P_el abgedruckt). B0/W50 fehlt → null + Flag.
- Modulation 2,1–12,7 kW. max VL 75 °C.

## Hinweise
- Stiebel-Techdata-PDFs mit `pdftotext -layout` prüfen: web_extract verschiebt bei Zweispalter-Tabellen gelegentlich Werte; pdftotext -layout bestätigt (z. B. WPL-A 07: A7/W35=3,31 kW wirklich so abgedruckt).
- Checkskript-Hinweis für Parent: `wp_kennfeld_check.py` prüft "cop_faellt_nicht_mit_abstand" über gleiche T_flow mit aufsteigender T_amb — die Flag-Logik scheint invertiert (sie feuert bei physikalisch normalem COP-Anstieg mit steigender Außentemperatur). Nur Flag, kein Fehler; Daten nicht daran angepasst.
- Erwartete Skript-Flags (beabsichtigt, Datenblatt-Realität): punkt_fehlt:*, modulation_unvollstaendig (Modell 1), pth_a7_nicht_groesser_a-7 (Modelle 1+2, da Stiebel A7-Werte gedrosselt angibt), cop_ausserhalb_band A2/W35=4,57 (Modell 2), cop_faellt_nicht_mit_abstand (Skript-Logik, s. o.).
- Skript-Lauf 14.12.: 17 Modelle (alle Shards), 0 Strukturfehler — G5-Einträge fehlerfrei.
- Weiterer Skript-Artefakt: COP_BANDER prüft A2/W35 (±2 K) VOR B0/W50/B0/W35 → jeder korrekte B0/W35-Punkt (T_amb=0) wird als "A2/W35" klassifiziert (Flag cop_ausserhalb_band) und B0/W35 gilt als fehlend (punkt_fehlt:B0/W35). Betrifft alle Sole-Shards (auch waterkotte/idm), nicht datenseitig behebbar.


## Nachverdichtung 15.12.2026 (Lücken: WPL-A 07 Modulation+A7/W55, WPE-i B0/W50)
- WPL-A 07 HK 230 Premium: GEFÜLLT — Fachkunden-Fassung von Techdata 200123 (/de/fachkunden/produkte/, 8 S.) enthält volle Messtabelle: A7/W55 2,70 kW/COP 3,29/P_el 0,82 kW (alles abgedruckt → P_el_abgeleitet=false); Modulation 2,05–10,75 kW (min/max-Zeilen A-7/W35/A7/W35); Flag modulation_unvollstaendig entfernt, pth_a7_nicht_groesser_a-7 gesetzt (3,31≤6,87). Achtung: Prod-Fassung (5 S.) war die dünne Variante — Fachkunden-URL ist die vollständige.
- WPE-I 12.1 Plus H 400: B0/W50 NICHT GEFUNDEN (3+ Quellen: Fachkunden-Techdata, dt. Installationsanleitung DM0000121176 mit Datentabelle [dort B0/W55 5,33/1,78/3,00 + B10/W35 7,9/1,26/6,25 abgedruckt, aber kein B0/W50], CH-Leistungszusammenstellung [nur Stufenleistung, kein COP/P_el je Spalte]) → null + Flag belassen. Nebenfund: Installationsanleitung druckt P_el B0/W35 1,27 kW (identisch zum abgeleiteten Wert; P_el_abgeleitet=true gemäß Nicht-überschreiben-Regel belassen) und B0/W55-Punkt (5,33/3,00/1,78) — als neuer Testpunkt außerhalb des Auftragsumfangs, ggf. Parent-Entscheidung.
- WPE-I 12 HKW 230 Premium: B0/W50 NICHT GEFUNDEN (3+ Quellen: Fachkunden-Techdata, dt. Planungshandbuch WPE-I 04-15 Premium, Installationsanleitung sima_doc-00082612 Datentabelle — alle nur B0/W35/B0/W55; CH-Leistungszusammenstellung nennt B0/W50=10,8 kW nur als Stufenleistung max ohne COP/P_el und am falschen Bezugspunkt [B0/W35 max 12,6 kW ≠ EN-14511-Nennwert 4,19 kW]) → null + Flag belassen.
- Genereller Befund: Stiebel druckt bei Sole-Geräten grundsätzlich nur W35/W55 (Plus-Serie teils nur W35); B0/W50 existiert in keinem DE-Dokument. CH-Matrix (stiebel-eltron.ch Technische Zusatzdokumentation, 18.11.2026) ist zwar dokumentiert, aber stufenbasiert ohne COP/P_el je VL-Temperatur — als Quelle für B0/W50 unbrauchbar.

