# G8 Korea/Japan — Kennfeld-Recherche Fortschritt

Stand: 2026-12-14. Shard: `g8_korea_japan.json` (4 Modelle).

## 1) LG Therma V R32 Monobloc — ERLEDIGT
- Modell: THERMA V R32 Monobloc S **HM161MR U34** (16 kW, R32, Monoblock).
- Quelle: offizielles LG-Leaflet „THERMA V (AWHP) R32 Monobloc S" (lg.com/rs, 2024-03), Technical Data Table.
- Punkte: A7/W35 16,0/4,70 · A2/W35 13,8/3,60 · A7/W55 12,0/2,80. P_el nirgends abgedruckt → abgeleitet (P_th/COP).
- Fehlende Pflichtpunkte (null-Einträge + Flag): A2/W50, A-7/W35, A-7/W50 — Leaflet nennt keine A-7-Werte.
- Modulation nicht abgedruckt → null/null + Flag. Max Vorlauf 65 °C.
- Cross-Check: UK-Produktseite HM161MRS zeigt identische Nennwerte (A2/W35 dort COP 3,50 — S-II-Generation; übernommen wurde das R32-S-Leaflet).

## 2) Samsung EHS Mono — ERLEDIGT
- Modell: **EHS Mono R290 AE080CXYDEK/EU** (8 kW, R290, Monoblock).
- Quelle: Samsung „EHS Mono for Europe (R32, R290, 50Hz, HP)" Technical Data Book Ver.1.2 (22.05.2025) — Spec 2-1 + Kapazitätstabelle 2-9 (Peak, EN14511, ohne Abtauung). URL: climamarket.bg-Spiegel (Original-TDB auf samsung.com nicht direkt verlinkt auffindbar).
- Alle 6 Pflichtpunkte + A7/W45, A7/W50, A-7/W55. HC/PI überall abgedruckt; COP bei W50/W55(A-7) aus HC/PI berechnet.
- A-7-Leistung = Nenn 8 kW (Peak-Tabelle, R290 hält 8 kW bis −7 °C) → Checker-Flag pth_a7_nicht_groesser_a-7 ist erwartet, kein Datenfehler.
- Abweichung: Task-Hint „RT-Baureihe (RT6M/RT8M)" = 2022er-Generation AE080BNYDRTG; dafür existiert kein öffentliches TDB (Suche ergebnislos). Dokumentiert wurde die aktuelle C-Generation (Nachfolger, Version C=2023).
- Modulation min nicht im TDB → null/null + Flag. Max Vorlauf 75 °C.

## 3) Toshiba Estia — ERLEDIGT (mit Modellabweichung)
- Modellvorgabe **„WWK-V08D3E8E" existiert nicht** (Exakt-Suche „WWK-V08D3E8E"/„WWK-V08" → keine Treffer; toshiba-tis.eu hat kein Estia-Monobloc-Datenblatt). Toshibas einziges „Monobloc" ist die DHW-Mono (EN16147, kein Heiz-Kennfeld).
- Ersetzt durch: **Estia BiBloc R290 Hydrobox, AU HWP-801HW-E** (8-kW-Klasse, R290) — aktuelles Produkt, von Toshiba/Presse als „Monobloc A2W" vermarktet; bauform redlich als „split" (AU + Hydrobox mit Kältemittelverbindung) erfasst.
- Quellen: Toshiba-Datenblatt data.toshiba-klima.at SET157 (A7/W35 nom 5,60 kW/1,19 kW/COP 4,70; Heizbereich 2,10–8,00 kW; max VL 70 °C) + Techn. Bulletin BT-03/2026 (toshibaclima.it): A-7/W35 nom 6,5/COP 2,7; A-15/W35 nom 5,2/COP 2,3. P_el dort nicht abgedruckt → abgeleitet.
- Fehlende Pflichtpunkte (null + Flag): A7/W55 (nur Max-Kapazität 8,4 kW ohne COP), A2/W35, A2/W50, A-7/W50.
- Datenkonflikt: DE-Datenblatt druckt „A+2/W+35 (max.) 4,00 kW/1,08 kW/COP 3,70" — unplausibel (A2-Max < A7-Nom, widerspricht BT-03/2026) → bewusst NICHT übernommen, in kommentar dokumentiert.

## 4) Hitachi — ERLEDIGT (mit Modellabweichung)
- Task-Hint „Yutampo RWD (RWD008/012)" ist irreführend: **Yutampo = Brauchwasser-WP** (TAW-…RHC + RAW-35RHC, EN16147, kein EN14511-Kennfeld); „RWD008/012" existiert nicht. Die RWD-Baureihe = **Yutaki S Combi Monobloc** (RWD-…NW1E/RW3E).
- Erfasst: **Yutaki S Combi RWD-4.0NW1E** (Nenn 11 kW A7/W35, R410A, Monoblock mit DHW-Speicher).
- Quelle: Hitachi Yutaki Technical Catalogue 2016 (library.e.abb.com), Kapazitätstabelle YUTAKI S COMBI: COP(nom) bei A7/W35 5,00 · A7/W45 3,98 · A7/W55 3,00 · A2/W35 3,61 · A-7/W35 2,74 · A-7/W45 2,45 · A-7/W55 1,78; P_el abgeleitet. Modulation 4,3–15,2 kW (A7/W35 min/max). Max VL 60 °C.
- Fehlender Pflichtpunkt: A2/W50 (null + Flag).
- Neuere RWD-Generation (airH2O 600 S Combi, RWD-…RW3E, R32): Broschüren/Tarifas nennen nur COP A7/W35 + A-7-Kapazitäten ohne COP → kein vollständigeres Kennfeld belegt; bei Gelegenheit nach offiziellem EU-Datenblatt zu airH2O 600 S Combi suchen.

## Checker-Lauf (2026-12-14)
`wp_kennfeld_check.py --shards data/_shards --csv <scratch>/g8_check.csv` → Exit 0, **0 Strukturfehler** über alle 17 Modelle (Fremd-Shards vorhanden: Kermi, Dimplex, Waterkotte, IDM, Bosch, Buderus, Stiebel). Die 4 G8-Modelle liefern nur erwartete Plausi-/Fehlpunkt-Flags. CSV nach Scratch umgeleitet, da `data/wp_kennfelder.csv` nicht zu meinen Dateien gehört.

## Checker-Hinweis (Skript nicht geändert)
`wp_kennfeld_check.py` prüft die Amb-Monotonie invertiert (`b.cop > a.cop*1.02` auf aufsteigend nach T_amb sortierter Liste) → erzeugt bei physikalisch korrekten Daten Schein-Flags `cop_faellt_nicht_mit_abstand:W… A-7->A2->A7`. Daten bewusst nicht verbogen; Flag ist Markierung, kein Strukturfehler.

## Nachverdichtung 2026-12-15 (Restmenge: LG Modulation+A-7/W35, Samsung Modulation)
- **Samsung AE080CXYDEK — Modulation GEFÜLLT:** p_min 2,07 / p_max 10,4 kW (A7/W35). Quelle: MTF-Sortimentsprospekt „Mono HT R290" 2025 (Update 09.12.2025), „Kapazität Heizen A7/W35/A7/W55: 8.000 (2.070-10.400)/8.000 W", Spalte 1-phasig 220–240 V = AE080CXYDEK. MTF = exklusiver Samsung-EHS-Vertriebspartner DACH; Samsung-eigene Dokumente (TDB, IM AE***CXYD**, IRG, EU-Spec-Sheet) nennen min/max nicht. Flag `modulation_unvollstaendig` entfernt. https://mtf-online.net/wp-content/uploads/2025/02/Prospekt_MONO_HT-R290_2025.pdf
- **LG HM161MR.U34 — A-7/W35 + Modulation NICHT GEFÜLLT (nichts abgedruckt, nicht geschätzt):** offizielles IM MFL68026705 (07/2026, Download gscs-b2c.lge.com/open/downloadFile?fileId=b0pz0TI1wqCSr7tZIPXRg) ohne Kapazitätstabelle; Monobloc-S-Leaflet (2024-03) nur Nennpunkte; LG Therma V Katalog 2024 (DE) hat TC-Kennfeldtabellen nur für S II (HM163MR.U34); Application-Guide/MCS-Suche ergebnislos. Flags bleiben, Kommentar ergänzt.
- JSON validiert; keine Nicht-null-Werte überschrieben; Toshiba/Hitachi nicht angefasst.
