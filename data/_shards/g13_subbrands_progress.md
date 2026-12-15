# G13 Schwestermarken Bosch/Vaillant (Junkers, Nefit, Saunier Duval, Worcester Bosch, Brötje) — Fortschritt

Stand: 2026-12-14

## Erledigt (5/5)

### 1. Junkers Supraeco A SAS 8-2 — junkers-supraeco-a-sas-8-2 ✅
- https://www.bosch-homecomfort.com/web-etk/documents/doc?id=303425 (PL 6 720 818 318, 2019/05, Tab.4 ODU Split 8)
- A7/W35 5,4 kW/1,1 kW/COP 4,80; A2/W35 5,2/1,5/3,48; A-7/W35 7,2/2,8/2,61 (alle P_el abgedruckt). R410A, Split, max VL 55 °C. A7/W55, A2/W50, A-7/W50 nicht tabelliert → null+Flag. Modulation nicht angegeben → Flag.
### 2. Nefit EnviLine A/W Monoblock 7.0 — nefit-enviline-aw-monoblock-7 ✅
- https://nefit-nl-nl-b.boschhc-documents.com/download/pdf/file/6721824770.pdf (Installatie-instructie 6721824770, 2022/03, Kap.9.1)
- A-7/W35 nom. 5,93 kW/COP 2,79 (P_el 2,13 kW abgedruckt); A7/W35 deellast 2,28/5,31; A2/W35 deellast 3,35/4,16 (P_el abgeleitet). Modulation A2/W35 2-6 kW. R410A, Monoblock, max VL 62 °C. A7/W55, A2/W50, A-7/W50 fehlen → Flag.
### 3. Worcester Bosch / Bosch CS2000 AWF 8 R-S — worcester-bosch-cs2000-awf-8-r-s ✅
- https://www.worcester-bosch.co.uk/support/literature/download/6721859133 (Installer Guide 6721859133, 2025/10, Sec.4.3)
- A7/W35 8,40 kW/COP 5,15; A2/W35 7,10/4,10; A-7/W35 7,00/3,20 (P_el abgeleitet). R32, Full-Monoblock, max VL 65 °C. A7/W55, A2/W50, A-7/W50 fehlen; Modulation nicht beziffert → Flags.
### 4. Brötje BLW NEO 8 — broetje-blw-neo-8 ✅
- https://polo.broetje.de/pdf/c0037532ge_ti_blw_neo_ebook_v5_lang.pdf (TI 7701138-05, 07.2020, Tab.1)
- A7/W35 6,87/5,05; A7/W55 6,42/2,50; A2/W35 6,34/4,27; A-7/W35 4,86/3,05; +A10/W35 9,32/5,65, A2/W55 5,47/2,29, A-7/W55 3,20/1,44 (P_el abgeleitet). R410A, Monoblock, max VL 62 °C. A2/W50, A-7/W50 fehlen; Modulation nicht beziffert → Flags.
### 5. Saunier Duval Genia Air Max 5 (baugleich Vaillant aroTHERM plus VWL 55/8.1) — saunier-duval-genia-air-max-5 ✅
- https://www.vaillant.de/api/download/document/de/1429692.pdf (Vaillant-Portal, Ausgabe 10/2025)
- A7/W35 2,67/0,54/4,94 (Teillast); A2/W35 4,20/1,03/4,10; A-7/W35 5,59/2,09/2,67 (P_el abgedruckt). R290, Monoblock, max VL 75 °C. A7/W55, A2/W50, A-7/W50 fehlen; Modulation nicht beziffert → Flags. SD-Kataloge (saunierduval.es) nennen nur COP ohne Leistung → nicht als Punkte genutzt.


## Nachverdichtung 2026-12-15 (Lückenfüllung)
- junkers-supraeco-a-sas-8-2: A7/W55 + Modulation nicht gefunden (EPREL-COPd unplausibel für 55 °C; Modulation nicht beziffert) — lassen, vermerkt.
- nefit-enviline-aw-monoblock-7: A7/W55 nicht gefunden (nur W35-Punkte + ErP-Pdh/COPd) — lassen, vermerkt.
- worcester-bosch-cs2000-awf-8-r-s: A7/W55 gefüllt 7,80 kW/COP 3,12 (Scheda Bosch Italia 8738400410 v2, 06/2024; Max-Output-Punkt, P_el abgeleitet); Modulation nicht im Herstellerdokument — Flag bleibt.
- broetje-blw-neo-8: Modulation gefüllt 3,1–11,1 kW @A2/W35 (Installationshandbuch 7709597, Tab.2); Flag modulation_unvollstaendig entfernt.
- saunier-duval-genia-air-max-5: A7/W55 gefüllt 2,76/0,95/COP 2,92 (vaillant.de aroTHERM plus VWL 55/8.1, ΔT=8K EN 14511, P_el abgedruckt); Modulation nicht im Herstellerdokument — Flag bleibt.
