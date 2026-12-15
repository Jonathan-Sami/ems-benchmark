# G9 — Nibe / Ochsner / Alpha Innotec — Fortschritt

Stand: 2026-12-14. Shard: `g9_nibe_ochsner_alpha.json` (6 Modelle, 0 Strukturfehler im Check).

## Modelle

### 1. nibe-f2120-16 — erledigt (datenblatt)
- Quelle: Technisches Handbuch F2120/S2125 (Schmid AG, V01/24), Abschnitt F2120-16 — vollständige EN14511-Tabelle (7 Punkte inkl. A2/W55, A-7/W55, Nacht-/Volllast).
- **Abweichung vom Auftrag**: vorgeschlagen war F2120-12; dessen öffentliche Datenblätter (DE-Datenblatt, poln. Karta katalogowa) enthalten keine EN14511-COP-Tabelle für W55/A-7-Punkte (nur A7/A2-W35). F2120-16 hat die vollständige Handtabelle → -16 erfasst.
- P_el nirgends abgedruckt → abgeleitet (P_th/COP, 2 Nacherkommastellen).
- Max VLT 65 °C (Nibe-DE-Datenblatt dbf2120.pdf), R410A.
- Fehlende Pflichtpunkte (null-Einträge): A7/W55, A2/W50, A-7/W50.

### 2. nibe-s2125-12 — erledigt (datenblatt)
- Quelle: gleiches Schmid-Handbuch, Abschnitt S2125-12 (7 Punkte); Gegencheck nibe.at-Datenblatt (geringfügige Versionsabweichungen, Handbuchwerte verwendet).
- **Wichtige Korrektur zum Auftrag**: Die aktuelle Nibe S2125 ist laut nibe.eu und Handbuch eine **Luft/Wasser**-Außeneinheit (R290), keine Sole/Wasser-WP. Nibes Sole-Linie heißt S1155/S1255. Datenblatt einer „Sole-S2125" war nicht auffindbar (3+ Suchen) → Typ aus Datenblatt übernommen: luft/wasser.
- Datenqualitätshinweis: Handbuch druckt P_el=3.38 kW für A-7/W55 Volllast, widerspricht COP 2.19×8.18 kW (erwartet 3.74) → abgedruckter Wert behalten, Flag `pel_datenblatt_widerspricht_cop` + Checker-Flag `pel_inkonsistent`.
- Fehlende Pflichtpunkte: A7/W55, A2/W50, A-7/W50.

### 3. ochsner-gmsw-12-hk-plus — erledigt (datenblatt)
- **Auftrag nannte „GMSW-12 Pro"**: dieses Modell existiert nicht (weder aktuelle Ochsner-Linie TERRA/TERRA FOX noch Altsortiment; 3 Suchen). Das 12-kW-Sole-Modell der GMSW-Linie ist **GMSW 12 HK plus** → erfasst. Typ sole/wasser durch Datenblatt bestätigt (GMS* = Sole-Linie, wie im Hint vermutet).
- Quelle: OCHSNER-Datenblatt Best.-Nr. 264658 (Spiegel c-o-k.ru; Kernwerte deckungsgleich mit ochsner.com-Broschüre High-Tech 2016). Punkte B0/W35 12.1/4.50, B0/W50 10.5/3.20, B0/W60 10.1/2.50, P_el überall abgedruckt.
- Festdrehzahl-Scroll → modulation null/null + Flag.
- Checker-Artefakt: `punkt_fehlt:B0/W35` — klassifiziere() im Prüfskript ordnet T_amb=0/W35 wegen ±2-K-Toleranz und Band-Reihenfolge dem A2/W35-Band zu (trifft alle Sole-Shards, z. B. auch buderus). Punkt ist vorhanden, nicht löschen.

### 4. ochsner-air-11-c11a — erledigt (datenblatt) — Zusatzmodell
- Zusatzauftrag erfüllt: verbreitete Ochsner-Luft/Wasser-Baureihe „AIR" (Horizontal-Split). Datenblatt Best.-Nr. 287020 (Spiegel c-o-k.ru, Vollversion mit L10/L-10/L2-W50; Kernwerte identisch zup24.de/muropo.ch).
- 7 Punkte inkl. A2/W50 (Pflichtpunkt abgedruckt!), alle P_el abgedruckt. R407C, Split, Festdrehzahl → modulation null/null.
- Fehlende Pflichtpunkte: A7/W55, A-7/W50.

### 5. alpha-innotec-hybrox-8 — erledigt (datenblatt) — PFLICHT, vorhanden
- Quelle: offizielles TD-Blatt alpha-innotec.ch (2024-08) + „Technische Zusatzinformation Hybrox 5/8" (homeperfect.de) für A7/W55 (2.72/3.05) und A10/W35.
- **Kältemittel R290** (nicht R454C wie im Schema-Beispiel) — Datenblatt 1.30 kg R290.
- P_el A7/W35 Teillast 0.58 kW abgedruckt; übrige abgeleitet. A-7/W35 Nachtbetrieb 3.62 kW ohne COP (cop_null-Flag).
- Max VLT 70 °C (bei A > −7). Modulation 3.14–8.0 kW (A7/W35 min/max).
- Fehlende Pflichtpunkte: A2/W50, A-7/W50.

### 6. alpha-innotec-hybrox-16 — erledigt (datenblatt)
- Quelle: TD-Blatt alpha-innotec.ch (2024-07) + Zusatzinformation Hybrox 11/16 für A7/W55 (4.94/3.29) und A10/W35.
- COP A7/W35 = 5.55 → knapp außerhalb Plausi-Band 3.5–5.5 (Flag markiert, Wert so abgedruckt; Zusatzinfo-Altversion nennt 5.48/5.68 — Versionsdifferenz, TD-PDF verwendet).
- Max VLT 78 °C (bei A > 0). Modulation 5.47–13.0 kW.
- Fehlende Pflichtpunkte: A2/W50, A-7/W50.

## Checker-Befund (wp_kennfeld_check.py --shards)
- 0 FEHLER für alle 6 G9-Modelle. Verbleibende Flags sind dokumentiert: punkt_fehlt (nicht abgedruckte Pflichtpunkte), pth_a7_nicht_groesser_a-7 (EN-14511-Konvention Teillast@A7 vs Volllast@A-7 — Artefakt), cop_faellt_nicht_mit_abstand (Prüfskript-Logik kehrt Vorzeichen der Physik um: COP *steigt* legitimerweise mit T_amb — Skript-Bug, nicht Datenproblem), cop_null (Nachtbetrieb ohne COP), pel_inkonsistent (S2125, s. o.), cop_ausserhalb_band (Hybrox 16, s. o.), modulation_unvollstaendig (Ochsner Festdrehzahl).

## Nicht geschafft / offen
- Kein Modell „GMSW-12 Pro" (existiert nicht) — nächstbestes 12-kW-Sole-Modell GMSW 12 HK plus dokumentiert.
- Sole-S2125 (Altgeneration) ohne Datenblatt-Auffindbarkeit; aktuelle S2125 = luft/wasser.

## Nachverdichtung 2026-12-15 (Lücken-Füllung, Shard unverändert — nichts abgedruckt auffindbar)
- nibe-f2120-16: A7/W35/A2/W35/A-7/W35 waren bereits durch Schmid-Handbuch belegt; A7/W55 auch im nibe.de-Produktdatenblatt NICHT abgedruckt (NIBE führt 7/45 statt 7/55: EN14511-Punkte 7/35, 7/45, 2/35, 2/45 laut PBD DE 1703-2/CIL DE 2012-4, nibe.de-Blatt assetstore 22382; Flyer nur A-7/W55) → bleibt null, Flag bleibt.
- nibe-s2125-12: A7/W55 in keinem offiziellen Blatt (nibe.at-Datenblatt, NAU-TD-Blatt V01/22, Schmid-Handbuch V01/24 — alle exakt 7 Punkte ohne A7/W55) → bleibt null, Flag bleibt.
- ochsner-air-11-c11a: A7/W55 nirgends abgedruckt (Datenblatt 287020: nur L2/W50+W60; MDB 287020V: A2/W60; BIA AIR M2/M4-Datentabelle: A7/W55 nur für AIR 23/29/41); Modulation nicht möglich — ochsner.com sagt explizit „On/Off compressor", Datenblatt „Leistungsstufen 1, 2900 UpM" → beides bleibt null, Flag bleibt.
- ochsner-gmsw-12-hk-plus: Modulation nicht abgedruckt und physikalisch nicht vorhanden (Festdrehzahl-Scroll, Leistungsstufen 1; Datenblatt + High-Tech-2016-Broschüre ochsner.com nennen nur S0-Punkte) → bleibt null, Flag bleibt.
- alpha-innotec-hybrox-8: alle Auftragspunkte bereits belegt; Betriebsanleitung Hybrox 5/8 (alpha-innotec.com) als zusätzliches Planungsdokument geprüft — bestätigt nur vorhandene Punkte (A7/W55 2.72/3.05, A2/W35 4.61/4.20, A-7/W35 Volllast 7.33/3.00), keine W50-Punkte → keine Änderung.
- alpha-innotec-hybrox-16: wie Hybrox 8 — BA Hybrox 11/16 und Produktseite zeigen keine über die vorhandenen TD/Zusatzinfo-Punkte hinausgehenden Nennpunkte → keine Änderung.
