# Konzept v2 — die vier großen Bausteine (Stand 22.12.2026)

Dieses Dokument ist die verbindliche Grundlage für die Umsetzung. Jede
Implementierungsrunde (Kanban-Goal-Karte) baut darauf auf. Es erklärt auch die
Begründungen — wer den Benchmark nach außen vertritt, muss sie erklären können.

## Leitprinzip (über allem)

**Konfiguration ist Fehlerquelle.** Alles, was man aus Messdaten bestimmen kann,
wird NICHT abgefragt. Was abgefragt wird (Sensoren, Kapazität, WP-Modell), wird
in der Integrations-Konfiguration geführt (Dropdowns, gefilterte Sensoren).
Wissenschaftliche Qualität entsteht durch Messung + Datenblätter, nicht durch
Eingabemasken.

---

## 1. Speicher-Kennfeld: η aus Messung statt Datenblatt

### Idee
Der Rundenwirkungsgrad η_rt hängt von der Leistung ab (Stromgesetz: hoher
Anteil Wirkleistung an Ladeleistung bei teillast → schlechter). Datenblätter
nennen höchstens einen Rundwert. Wir haben aber jede Minute: AC-Leistung des
Speichers und SOC. Daraus ist η direkt messbar — Coulomb-Bilanz auf der
AC-Seite (das ist genau die Seite, auf der das MILP rechnet, Wechselrichter-
verluste sind damit automatisch enthalten).

### Formel
Für ein zusammenhängendes Ladesegment (P_Batt > 0 über ≥ 5 min):

    η_lade = C · ΔSOC / ∫ P_lade(t) dt        (C = Kapazität, ΔSOC als Anteil)

Entsprechend für Entladesegmente (P_Batt < 0):

    η_entlade = ∫ |P_entlade(t)| dt / (C · |ΔSOC|)

    η_rt = η_lade · η_entlade

### Guards gegen Müll (wichtig — hier sterben solche Kalibrierungen)
- Segment nur werten, wenn |ΔSOC| ≥ 10 Prozentpunkte (SOC-Auflösung 1 % =
  ~48 Wh an unserer Anlage; unter 10 % dominiert Quantisierungsrauschen).
- Segment verwerfen, wenn die Leistung stark schwankt (Std/ Mittel > 0,5):
  dann verschmiert die Mittelung und η wird Scheißhaus-Genauigkeit.
- Ausreißer-η verwerfen: nur 0,50 ≤ η ≤ 1,02 akzeptieren.
- Aggregation: median über alle Segmente der letzten 14 Tage, getrennt nach
  Lade-/Entladeladung und Leistungsband (<25 %, 25–50 %, 50–75 %, >75 % der
  konfigurierten Maximalleistung).

### Einbau ins MILP
η bleibt im Modell konstant pro Tag (Linearität!). Der Tages-η-Wert kommt aus
der Kalibrierung, sobald ≥ 5 Lade- UND 5 Entladesegmente vorhanden sind;
sonst Datenblattwert. Die Leistungsabhängigkeit (Bänder) wird im Dashboard
angezeigt, aber erst in einer späteren Stufe (Binärvariablen-Bins) modelliert.
Dashboard zeigt: „Wirkungsgrad gemessen 91 % (Datenblatt 95 %), 23 Segmente".

### Warum das wissenschaftlich sauber ist
Es ist keine Schätzung, sondern eine Energiebilanzmessung über viele Zyklen.
Systematische Fehler (SOC-Drift des BMS) mitteln sich über Wochen heraus;
deshalb Median + 14-Tage-Fenster + Live-Update statt Einmalkalibrierung.

## 1b. Batteriekapazität messen statt fragen (v0.24.0)

### Das Problem
Die konfigurierte Kapazität ist eine Fehlerquelle — besonders bei Degradation
kennt die Ist-Kapazität niemand auf die Prozent genau. Schlimmer: das BMS
referenziert den SOC auf seine angelernte Ist-Kapazität, nicht auf den
Datenblattwert (auf 144 über die E3DC-Energiezähler gemessen: 4,34 kWh/100 pp
statt 4,8 kWh). Die Kapazität wird deshalb gemessen, die Konfiguration bleibt
Startschätzung und Anker.

### Kernproblem: C und η sind gekoppelt
EOS dokumentiert es wörtlich: *„A single interval cannot independently identify
both capacity and efficiencies."* Der naivste Joint-Ansatz — C-Schätzung mit η
aus der §1-Bandkalibrierung — ist zirkulär: battcalib misst η_c = C_konf·δ/E_ac;
zurückeingesetzt in C = Σ(E·η_c·δ)/Σ(δ²) kürzt alles auf C_konf zusammen
(als Gegenprobe im Test verankert).

### Was ohne C messbar ist — und reicht
δ kommt aus dem BMS-SOC, E_ac ist gemessen. Die gepoolten Regressionen durch
den Ursprung über die Segmente liefern zwei reine Messgrößen:

    Lade-Pool:     E_ac = (C/η_c)·δ   → Steigung a = C/η_c
    Entlade-Pool:  E_ac =  C·η_d·δ    → Steigung b = C·η_d

Das Produkt kürzt die Richtungs-Wirkungsgrade: **C = sqrt(a·b)** (exakt bei
η_c = η_d; bei realistischer Asymmetrik wirkt nur sqrt(η_d/η_c), < 2,5 %).
Das ist dieselbe Invarianz, die η_rt = η_c·η_d kapazitätsunabhängig macht —
hier umgekehrt genutzt. Zweiter Schätzer mit BMS-Attest: **Voll-Ladesegmente**
(Ende ≥ 97 %, das BMS bestätigt SOC=100 %) liefern pro Segment
C_i = E_ac·sqrt(η_rt)/δ; Median über das Fenster.

### Guards und Gültigkeit
- Segmente = exakt der battcalib-Pool (≥5 min, |ΔSOC| ≥ 10 pp, Std/Mittel ≤ 0,5).
- Gültig ab ≥5 Voll-Lade- ODER ≥10 Joint-Segmenten im 90-Tage-Fenster.
- Plausibilität: abgelehnt außerhalb [0,3; 1,2]× des Ankers
  (Anker = konfigurierte Kapazität, sonst letzter gültiger Messwert);
  ohne jeden Anker absolute Schranke 0,5–200 kWh. Ablehnung wird geloggt.

### Einbau
Gültige Messkapazität ersetzt die konfigurierte im MILP (und in der
Gate-Bilanz). Die mit C_konf gerechneten Einweg-η werden konsistent
reskaliert: η_c' = η_c·k, η_d' = η_d/k mit k = C_mess/C_konf — η_rt bleibt
invariant; sonst rechnete das MILP mit zwei Kapazitäten gleichzeitig.
Dashboard zeigt die Zeile „C gemessen: X kWh (n=…, … % unter Nennwert)";
die Integration bekommt Sensoren „Gemessene Kapazität", „Nennkapazität",
„Degradation ggü. Nennwert" (nur wenn die Recherche-Referenz aus Hersteller +
Kapazität matcht — A-Einträge, nutzbare Kapazität) und „Kapazität Status".
Der Config-Flow der Integration fragt die Kapazität nur noch optional
(„Wenn bekannt, sonst messen wir"). EOS-Vergleich: EOS schreibt seinen
manuellen Schätzer bewusst nie in die aktive Kapazität und modelliert
Degradation nirgends — die automatische Übernahme ab Gültigkeit plus
Degradations-Sensor ist unser Mehrwert.

---

## 2. Geräte-Indizes: „Woran hats gelegen" (Shapley)

### Idee
Ein Gesamtpreis-Index sagt nicht, WELCHES Gerät Potential verschenkt. Wir
lösen das Optimum nicht einmal, sondern 8-mal pro Tag: Für jede Teilmenge der
drei Geräte {Wärmepumpe, Speicher, Wallbox} werden die Geräte der Teilmenge
auf ihre GEMESSENE Bahn festgenagelt (Untergrenze = Obergrenze = Messwert),
die übrigen bleiben frei. K(S) = Kosten des Optimums, wenn die Geräte in S
festgenagelt sind. K(∅) = normales Optimum, K({alle}) = Realität (bis auf
κ-Details).

### Zerlegung
Die Lücke G = K_real − K_opt wird mit den Shapley-Werten der drei Geräte
zerlegt: φ_WP + φ_Sp + φ_WB = G EXAKT (Effizienz-Axiom — keine
Restklasse „sonstiges", die jeder anders interpretiert). φ_d = gemittelter
Randbeitrag über alle Reihenfolgen, bei 3 Geräten per Hand aufzählbar
(6 Permutationen, 8 Lö­sungen).

Interpretation: φ_d = „Kostenanteil, den Gerät d gegenüber dem Optimum
verschenkt". Geräte-Anteil = φ_d / G in %. **Euro-Werte bleiben lokal**
(Datenschutz-Entscheidung); die Website bekommt nur die Prozentanteile.

### Ehrliche Grenze (bewusst so kommunizieren)
Die Zerlegung sagt NICHT, ob Prognose oder Steuerung versagt — nur wo
Potential liegt. Das ist ein Feature: herstellerneutral, ohne Einblick in
Firmware. Beispiel für Jonathan: „Wenn die WP-Shapley 70 % der Lücke trägt,
liegt der Großteil des Sparpotentials in der WP-Planung — egal ob der
Hersteller sie selbst optimiert oder ein Fremd-EMS."

### Kosten
8 MILP-Läufe/Tag × 10–35 s ≈ 1,5–5 min in der Nachtschleife. Vertretbar.
Nur für Tage, die das Qualitäts-Gate passieren.

---

## 3. Thermische Trägheit: bewusst NICHT im Modell (erstmal)

### Die entscheidende Einsicht
Der Index vergleicht Realität und Optimum UNTER DEMSELBEN PHYSIKMODELL.
Ohne Trägheits-Modell kann das Optimum nicht vorheizen — es kann also auch
kein Vorheiz-Potential beanspruchen, das die Realität nie hat. Der Index wird
dadurch **konservativ** (unterschätzt Potential eher), aber niemals
aufgeblasen. Das ist die verteidigbare Richtung.

### Warum keine Energieausweis-Abfrage / keine Trägheits-Konfiguration
Jonathans eigene Sorge, und sie ist richtig: Konfigurationsfehler vergiften
jede Kalibrierung. Raumtemperatur-Sensoren: welcher Raum zählt? Unterschiedlich
geheizte Räume, offene Türen, Abwärme von Personen/Geräten (real 0,5–2 kW),
Komfortempfinden — all das steckt unkontrollierbar in einer manuell gesetzten
„Trägheits"-Zahl. Eine falsch konfigurierte Trägheit würde das Optimum
vorheizen lassen, das die Realität nie könnte → Index > 1 → Tag für Tag
Müll. Deshalb: keine Eingabe, kein Modell-Zwang.

### Was wir stattdessen bauen: reine Analyse („Vorheiz-Potential")
Optional, rein informativ, NICHT im Index:
- Ein optionaler Raumtemperatur-Sensor (Dropdown, device_class=temperature).
- RC-Anpassung aus Messdaten: C·dT/dt = Q_th(t) − G·(T_in − T_out),
  Q_th aus WP-Strom × COP(t) des Kennfelds. Least-Squares auf C und G über
  Tage mit Heizbetrieb.
- Nur bei guter Anpassung (R² > 0,7) zeigt das Dashboard: „Vorheiz-Analyse:
  ~X % zusätzliches Potential durch Trägheits-Nutzung (Schätzung)".
- Kein Energieausweis-Feld. Wer will, kann Kapazität/Verlustleistung aus dem
  Ausweis als Plausibilitätscheck gegen die fitted Werte halten — das Add-on
  misst sie besser.

---

## 4. HA-Integration: Konfiguration + Sensoren, Add-on bleibt der Rechenkern

### Arbeitsteilung
- **Integration (custom_components/ems_benchmark):** Einrichtung, Konfiguration,
  native Sensoren. Kein scipy nötig, läuft in HA Core.
- **Add-on (bestehend):** MILP-Solver (scipy/HiGHS), Dashboard, Push. Bleibt.
  Der Rechenkern kann nicht in die Integration, weil HA-Core-Integrationen
  keine schweren nativen Abhängigkeiten (scipy) sauber mitbringen.

### Konfigurations-Bridge
1. Integration hat einen **Schritt-für-Schritt-Config-Flow** (config_flow):
   Begrüßung → Zähler → PV → Speicher → Wärmepumpe → Wallbox → Tarif →
   Fertig. Jeder Sensor-Schritt nutzt `selector: entity` mit Filter
   (device_class: power / temperature / battery), damit nur sinnvolle
   Entitäten erscheinen. Haushalts-ID wird generiert, Teilen-Schalter (DSGVO)
   am Ende.
2. Bei Änderung schreibt die Integration `/config/ems_benchmark/settings.json`
   (versioniertes JSON, gleiches Schema wie die Add-on-Optionen, deutsche Keys).
3. Add-on mappt `map: [homeassistant_config:ro]` (→ /homeassistant) und liest
   die Datei. **Overlay-Reihenfolge: settings.json > Supervisor-Optionen >
   Defaults.** Die Add-on-Optionen bleiben als Fallback (wer keine Integration
   nutzt, konfiguriert weiter wie bisher).
4. Dashboard zeigt oben „Konfiguration: Integration" oder „Konfiguration:
   Add-on-Reiter".

### Native Sensoren statt MQTT
Die Integration pollt das Add-on (http://localhost:8091/api/... vom HA-Core-
Container aus erreichbar, da Host-Network) und setzt 24 Sensoren nativ
(Index/Sparpotential/Kosten/Autarkie/Eigenverbrauch × Tag/Woche/Monat/Jahr) —
gleiche Namen wie die MQTT-Sensoren, damit bestehende Dashboards migrieren
können. MQTT-Publish bleibt als Option bis zwei Versionen nach der
Integrationseinführung, dann aus.
Service `ems_benchmark.run` (yesterday/backfill7) ersetzt den SSH-Notweg.

### Distribution
Integration liegt im Repo unter `integration/ems_benchmark/`, Installation
zunächst manuell (Kopie nach custom_components) + später HACS-Repo-Eintrag.
Deploy auf 144: rsync → Host /tmp → docker cp in homeassistant-Container →
HA-Core-Neustart.

---

## 5. Website & Repo — Konsistenz-Pflicht

- Methodik-Reiter ergänzt: Speicher-η-Messung (ein Absatz + Formel in Worten),
  Geräte-Anteile (Prozentbalken), Trägheits-Absatz mit der
  „warum konservativ"-Begründung.
- README: Architektur-Diagramm Integration ↔ Add-on, Quickstart „Integration
  installieren → Add-on installieren → 5 Minuten".
- Keine Zahl, kein Begriff auf der Website, der dem Add-on-Widerspruch
  widerspricht. Begriffe: Optimum, Index, Sparpotential, Geräte-Anteile.
- Euro-Zerlegung NIE öffentlich (nur Prozentanteile der Lücke).

## Versionsplan
- 0.16.0 Speicher-η-Kalibrierung (Solver + Dashboard)
- 0.17.0 Shapley-Geräte-Anteile (Solver + Dashboard + Push-Feld)
- 0.18.0 RC-Vorheiz-Analyse (optional)
- 0.19.0 Integrations-Bridge + Integration v1
- 0.20.0 Website/README-Relaunch
