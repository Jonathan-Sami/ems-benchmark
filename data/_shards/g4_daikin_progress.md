# G4 Daikin/Rotex — Kennfeld-Recherche (Fortschritt)

Stand: 2026-12-14, Shard: `g4_daikin.json` (4 Modelle, alle mit offiziellen Quellen)

## Modelle & Quellen

### 1. Daikin Altherma 3 H MT — EPRA08EW1 ✅
- **Quelle:** Certification Document 4D133543C (daikin.eu MDM), Tabelle „Rated data for certification programmes – heating mode", Spalte EPRA08EAW1; bestätigt durch deutsches Produktdatenblatt (badosan, EPRA08EW1: A7/W35 6,17 kW / COP 5,1; max. Vorlauf 65 °C).
- Punkte: A7/W35, A7/W45, A7/W55, A2/W35, A-2/W45, A-7/W35, A-7/W55.
- **A2/W50 / A-7/W50 fehlen**: Daikin publiziert nur W35/W45/W55-Raster.
- Hinweis Task-Vorgabe: „ERLA08BA6V3" existiert nicht als Typ — ERLA = Altherma 3 R F (Split); Monoblock MT8 = EPRA08EW1/EAV3.
- Modulation: kein abgedruckter Min/Max-Wert im Datenbuch → null + Flag.

### 2. Daikin Altherma 3 W / 3 R W — ERGA08EAV3 ✅
- **Quelle:** Certification Document 3D130964E (daikin.es MDM, Revision _E_1) + Technical Data Book EEDEN20 (11/2020), Spalte ERGA08EAV3. P_el A7/W35=1,63 kW und A7/W45=2,23 kW abgedruckt (System inkl. Innengerät).
- Punkte: A10/W35, A7/W35, A7/W45, A7/W55, A2/W35, A2/W45, A-7/W35, A-7/W45, A-7/W55.
- **A2/W50 / A-7/W50 fehlen** (nur W35/W45/W55).
- Stolperstein: Revision _E_2 des Certification-PDF enthält nur eine UNI/TS-11300-Tabelle (LWC 34/30/27/24/…) — die EN-14511-Tabelle steckt in _E_1/EEDEN20.
- Max. Vorlauf 65 °C (Operationsbereich EEDEN20).

### 3. Daikin Altherma 3 H HT — EPRA16DAV37 ✅
- **Quelle:** Technical Data Book EEDEN22A (06/2022), Certification-Tabelle 4D126945F + Spezifikationstabelle (ETBH16E6V7+EPRA16DV37: Nom. 9,00 kW / COP 5,00 / P_el 1,80 kW; Min 3,96 / Max 10,91 kW bei A7).
- Punkte: A7/W35, A7/W45, A7/W55, A2/W35, A-7/W35, A-7/W55.
- **A2/W50 / A-7/W50 fehlen.** A7/W60 existiert nicht als Nennpunkt — nur Maximalleistungs-Diagramme bei 55/65/70 °C (~-Werte ohne COP), daher nicht übernommen (Regel: keine Diagramm-Ablesung).
- Extraktion-Artus: A7/W35-Heizleistungszelle der Certification-Tabelle wurde im PDF-Textexport als „9,09" geparst; korrekter Wert 9,00 kW durch Spezifikationstabelle + daikin.eu-Produkttabelle belegt.
- Modulation 3,96–10,91 kW (A7, ΔT 3–8 K) abgedruckt → übernommen.

### 4. Rotex HPSU compact classic 6 — RRLQ006CAV3 ✅
- **Quelle:** ROTEX HPSU compact V5.2 Installations- und Wartungsanleitung (07/2017, daikin.eu), Kap. 10: Nenn-/Max-Werte nach EN 14511.
- Punkte: A10/W35, A7/W35, A2/W35, A-7/W35.
- **A7/W55 / A2/W50 / A-7/W50 fehlen**: Handbuch und Prospekte (02/2015) nennen nur W35-Punkte; Vorlauf max 55 °C.
- Wertekonflikt: Prospekt 02/2015 (6,22 kW / COP 4,88) vs. Handbuch 07/2017 (6,06 kW / COP 4,65) → neueres offizielles Dokument verwendet.
- tschechisches „tech data"-PDF (rotex.esel.cz) nennt abweichende Eurovent-basierte Werte (A-7/W35 4,2 kW) — nicht verwendet (andere Messbasis, ältere Generation).
- Modulation: nur Max Heizleistung A7/W35 (8,4 kW) abgedruckt, kein Min → p_min null + Flag.

## Offene Punkte / Hinweise
- Alle drei Daikin-Baureihen publizieren das EN-14511-Raster W35/W45/W55 — die Pflichtpunkte W50 sind in offiziellen Quellen nicht verfügbar (kein Raten; Einträge mit null + Flag).
- P_el überwiegend abgeleitet (P_th/COP, 2 Nachkommastellen, `P_el_abgeleitet=true`); nur HT A7/W35 (1,80 kW) und ERGA A7/W35/A7/W45 (1,63/2,23 kW) abgedruckt.
- Prüfskript: `cop_faellt_nicht_mit_abstand`-Flag bei W35-Serien scheint invertiert (markiert physikalisch korrekte Zunahme des COP mit steigender Außentemperatur) — Daten nicht verbogen, Flag hingenommen.
- Keine git-Aktionen, nur `g4_daikin.json` + diese Datei geändert.

## Nachverdichtung 2026-12-15
- **EPRA08EW1**: Modulation gefüllt 3,44–7,95 kW (A7, EN 14511 ΔT 3–8 K) aus offizieller Daikin Spec-Table daikin.co.uk (ETBH12E9W/EPRA08-12EW), deckungsgleich daikin.dk-Prospekt 2025/1 → Flag `modulation_unvollständig` entfernt; Plausi neu: `pth_a7_nicht_groesser_a-7` gesetzt (6,17 ≤ 7,49 wie abgedruckt).
- **ERGA08EAV3**: Modulation auch in EEDEN20-Volltext (Spezifikationen + Certification-Tabelle), EEDEN23 (EVA-Rev.) und Produktbroschüren nur als Nominalwert abgedruckt, kein Min/Max → null gelassen + Flag behalten (3 Suchversuche).
- **Rotex HPSU compact 6**: A7/W55 gefüllt 7,1 kW / P_el 2,5 kW (abgedruckt, `P_el_abgeleitet=false`) / COP 2.84 aus ROTEX Planungshandbuch 10/2016 Kap. 5.4.1 (einziger dokumentierter W55-Wert: HC max bei maximaler Betriebsfrequenz) → Flag `punkt_fehlt:A7/W55` entfernt; Modulations-Minimum in Handbuch 07/2017, Planungshandbuch 10/2016, Prospekten und RRLQ-Bi-Bloc-Guide nirgends abgedruckt → `modulation_unvollständig` behalten.
