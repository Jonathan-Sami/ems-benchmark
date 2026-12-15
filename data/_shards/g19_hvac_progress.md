# G19 HVAC — Fortschritt (abgeschlossen 2026-12-15)

- [x] Carrier: AquaSnap 30AWH008H1--NG (Wohnbau-Monoblock R290) → JSON-Eintrag; Datenblatt 6245227 DE 03/2026: https://www.emax-haustechnik.de/shop/images/products/media/VZC00129_Technisches_Datenblatt__dat-de.pdf
- [x] Systemair: SYSHP MINI DCI M.HP07 (Wohnbau-Monoblock R32) → JSON-Eintrag; EDM (Code 371148) Tab. 2-5.3: https://www.manualshelf.com/manual/systemair/371148/edm-syshp-mini-dci-english/page-37.html ("Alpha Cool" existiert nicht; SysHP MINI DCI ist die Wohnbau-Linie)
- [x] Stulz: S-Klima SAS70RN2 (Wohnbau-Monoblock R32, Geschäftsbereich S-Klima) → JSON-Eintrag; Tech. Handbuch Planung 20007002 Abschn. 5.4: https://www.breeze24.com/mediafiles/media/pdf/Technisches-Handbuch-S-Klima-Kaltwasser-SAS-RN2.pdf
- [ ] Siemens: kein Datenblatt — Siemens vertreibt keine eigenen Wohnbau-WP (nur Climatix-Regler für OEM-WP); Produkt "brehoWAVE" nicht auffindbar/nicht existent
- [ ] Schneider Electric: kein Datenblatt — keine eigenen WP; "Schneider Home"/HEMSlogic integriert nur WP von Drittherstellern
- [ ] Trane: kein Wohnbau-Datenblatt — "Axiom" = US-Wasser/Wasser-Luft-Unit (ANSI/AHRI/ASHRAE ISO13256, kein EN 14511); EU-Luft/Wasser (CXAX, Flex II) nur Gewerbe 40-155 kW
- [ ] FläktGroup: kein Wohnbau-Datenblatt — nur Gewerbe-Luft/Wasser-WP FGAH 2020-2081 (53-223 kW, Büro/Hotel), EN-14511-Werte nur A7/W45-Punkt (Datenblatt PR-2019-1343)
- [x] Nachverdichtung Carrier AquaSnap 30AWH008H1-NG: A7/W55 im Datenblatt 6245227 nicht abgedruckt (nur A2/W35, A7/W35, A-7/W35, A-7/W55) — Punkt bleibt leer
- [x] Nachverdichtung Systemair SYSHP MINI DCI M.HP07: Modulationsbereich in EDM/IOM/Prospekt nicht tabelliert — Modulation bleibt leer
- [x] Nachverdichtung Stulz S-Klima SAS70RN2: Prospekt-Spanne 4,2-6,35 kW = Nennleistung SAS47/SAS70 (Handbuch 5.4), kein Modulationsbereich — Modulation bleibt leer
