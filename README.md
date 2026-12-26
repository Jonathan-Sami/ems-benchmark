<p align="left"><img src="assets/logo/logo.png" width="110" alt="EMS-Benchmark Logo"></p>

# EMS-Benchmark

**Live: [www.ems-benchmark.de](https://www.ems-benchmark.de)** · [MIT-Lizenz](LICENSE)

Unabhängiger Blackbox-Benchmark für Heim-Energiemanagementsysteme (EMS).
Misst **Intelligenz statt Ausstattung**: Bewertet wird nur, wie gut ein EMS
das Potential desselben Hauses ausschöpft — PV-Größe und Speicher skalieren
heraus.

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FJonathan-Sami%2Fems-benchmark)

## Schnellstart

1. **Integration installieren:** Ordner `integration/ems_benchmark/` nach
   `config/custom_components/ems_benchmark/` kopieren und Home Assistant neu starten
   (HACS-Installation folgt)
2. **Add-on-Repo hinzufügen** über obigen Button (Alternativ: *Einstellungen → Apps →
   Add-Ons → Repositories → `https://github.com/Jonathan-Sami/ems-benchmark`*),
   dann das **EMS-Benchmark**-Add-on installieren und starten
3. **Config-Flow durchgehen** (Einstellungen → Geräte → Integration hinzufügen →
   EMS-Benchmark): Sensoren zuordnen (Netz, PV, Haus, Wärmepumpe, Wallbox,
   **Ladezustand**, Preis), Speicher- und Geräte-Grenzen, WP-Modell,
   Sharing-Entscheidung — die Konfiguration landet als `settings.json` und wird
   vom Add-on übernommen
4. **Bis morgen früh warten:** nachts (00:05 + Jitter) rechnet das Add-on den
   Vortag — Datenqualitäts-Gate, Optimum, Index, Geräte-Anteile
5. **Dashboard öffnen** (Ingress oder Port 8091): Index, Sparpotential,
   Tagesverlauf, Geräte-Anteile; die 24 nativen Sensoren der Integration zeigen
   die Kennzahlen zusätzlich in Home Assistant

Voraussetzung: dynamische oder feste Einspeise-/Bezugspreise im Preis-Sensor,
Leistungssensoren mit Historie, Ladezustands-Sensor des Speichers (Pflicht —
Tage ohne ihn werden nicht gewertet). Kein Quellcode-Zugang zum EMS nötig.

## Methodik (kurz)

Pro Kalendertag (Experiment, 10-Sekunden- bis 15-Min-Raster, konfigurierbar):

- **Replay-Benchmark:** Die reale Umgebung (PV, Grundlast, dynamische Preise,
  gemessene Wärmepumpen-/Wallbox-Energie mit Fenster) wird aufgezeichnet und
  daraus ein **Optimum-MILP** (HiGHS via `scipy.optimize.milp`) gerechnet:
  kostenoptimale Tagesplanung unter denselben physikalischen Grenzen wie das
  echte EMS (Geräte: 0 oder [p_min, p_max] kW).
- **Realer Ladezustand:** Das Optimum startet und endet auf dem per Sensor
  gemessenen SOC des Speichers (SOC-Sensor ist Pflicht) — jeder Tag ist ein
  in sich geschlossenes, faires Experiment ohne Annahmen.
- **WP-Kennfeld (v0.14/0.15):** Ist das Wärmepumpen-Modell hinterlegt (93
  Kennfelder nach EN 14511), wird COP(t) aus Kennfeld, Vorlauf-Soll und
  Außentemperatur **vor** dem Lösen vorgerechnet — Anker auf der gemessenen
  Wärmemenge, Modulationsgrenzen zeitabhängig. Das MILP bleibt linear.
- **Speicher-η aus Messung (v0.16, vertieft in v0.21):** Coulomb-Bilanz über jede zusammenhängende
  Lade-/Entladesektion (Guards: ≥10 pp SOC-Sprung, Std/Mittel ≤ 0,5,
  Plausibilitätsband); ab je 5 Segmenten ersetzt der 14-Tage-Median das
  Datenblatt-η im Optimum. Das η ist kein einzelner Wert, sondern ein **Band η(P)**: getrennt
  nach Lade-/Entladerichtung und vier Leistungsbandern (<25 %, 25–50 %, 50–75 %, >75 % der
  Maximalleistung) — der Solver bekommt stundengenau das passende η. Weil die Planung vom η
  abhängt und das η an der Planung gemessen wird, löst der Benchmark in einer **Fixpunkt-Iteration**
  (`run_day_band_eta`): rechnen, η nachmessen, neu rechnen, bis die Bahn stationär ist — die
  Linearität des MILP bleibt erhalten. Ist nur der Rundenwirkungsgrad bekannt, steckt je
  Durchgang **√η_rt** an (Einfach-η-Korrektur): aus η_rt = 0,944 wird 0,972 pro Richtung; das
  macht Lade-η > 1 physikalisch unmöglich, statt es nur zu klemmen (Fritzlar: Ladeband-Median
  fiel von 1,056 auf 0,968).
- **Kapazität gemessen statt angenommen (v0.24, `capcalib`):** Speicher degradieren, die
  Nennkapazität ist eine Zahl aus der Vergangenheit. Zwei Schätzer: (a) Voll-Ladesegmente
  (SOC-Ende ≥ 97 %, BMS beglaubigt die 100 %) liefern C direkt aus Energie pro Prozentpunkt;
  (b) die Joint-Schätzung über alle Segmente nutzt a·b = C²·η_d/η_c, also **C = √(a·b)** —
  exakt bei η_c = η_d, sonst nur um √(η_d/η_c) < 2,5 % verfehlt. Guards: Plausibilität
  [0,3; 1,2]× des Ankers (konfigurierte Kapazität bzw. letzter gültiger Messwert), Gültigkeit
  ab 5 Voll-Lade- oder 10 Joint-Segmenten. Eine gültige Messkapazität ersetzt die konfigurierte
  im MILP; die Integration zeigt zusätzlich `degradation_ggu_nennwert`.
- **Geräte-Anteile (v0.17):** Die Lücke zwischen Realität und Optimum wird über
  8 Teil-Optima (Shapley) auf Wärmepumpe, Speicher und Wallbox verteilt —
  Σφ = Lücke exakt. Euro-Werte bleiben lokal, die Community sieht nur
  Prozentanteile.
- **Verschleiß κ:** Durchfluss-Kosten (Default 0,05 €/kWh) verhindern, dass
  der Optimierungsalgorithmus mit sinnlosem Zyklieren die Latte unrealistisch
  hochlegt. Optimum und reale Steuerung zahlen κ auf den jeweiligen eigenen
  Durchsatz.
- **Kennzahl:** `Index = Kosten_Optimum / Kosten_real` (roh). Nahe 1 =
  optimale Steuerung, < 1 = verschenktes Potential. Gewinn-Tage (negative
  Kosten, z. B. Sommer mit hohem PV-Überschuss) sind legitim und werden auf
  dem Server als eigener Bucket geführt.
- **Index > 100 % existiert nicht:** Ist die reale Bahn innerhalb der
  Modellgrenzen nicht darstellbar (z. B. eingestellte Mindestleistung höher
  als real gemessen), wird der Tag im Add-on verworfen und mit
  Konfigurationshinweis angezeigt — er erreicht das Leaderboard nie.
- **Blackbox:** Es werden nur Leistungssensoren gebraucht (PV, Netz, Haus,
  WP, Wallbox, Batterie, SOC, Preis) — kein EMS-Quellcode.
- **Vorheiz-Analyse (v0.18, rein informativ):** Ein RC-Modell
  `C·dT/dt = Q_th − G·(T_in−T_out)` wird aus 14 Tagen Messdaten fitted
  (Raumtemperatur-Sensor nötig; Q_th aus WP-Strom × COP des Kennfelds).
  Bei R² > 0,7 und ≥ 24 Heizstunden zeigt das Dashboard C, G, R² und ein
  simuliertes Vorheiz-Potential als **Schätzung**. Der Index bleibt davon
  unberührt — Trägheit ist bewusst nicht im Optimum (siehe docs/konzept-v2.md §3).
- **HA-Integration (v1.0):** Config-Flow (8 Schritte) statt Form-Qualerei,
  native Sensoren statt MQTT-Zwang, Service `ems_benchmark.run` statt SSH.
  Die Konfiguration schreibt `settings.json`, das Add-on übernimmt sie als
  Overlay (Priorität: settings.json > Dashboard-Overlay > native Optionen).
  Die 24 nativen Sensoren tragen die kanonischen Namen der alten MQTT-Sensoren
  (`sensor.ems_benchmark_index_tag`, `_sparpotential_*`, `_real_kosten_*`,
  `_optimum_kosten_*`, `_autarkie_*`, `_eigenverbrauch_*` × Tag/Woche/Monat/Jahr).
  Solange `settings.json` als Konfig-Quelle aktiv ist, publiziert das Add-on
  kein MQTT mehr (Log: „MQTT: deaktiviert (Integration aktiv)“, v0.19.1) —
  alte MQTT-Sensoren laufen damit leer und können aus der Entitäten-Registry
  entfernt werden; ein Doppel-Update zweier Sensor-Sätze gibt es nicht mehr.

## Datenbanken: WP-Kennfelder, Speicher, Wallboxen — Quellen und Qualitätsklassen

Drei kuratierte Produktdatenbanken stecken die Randbedingungen des Benchmarks
ab. Alle entstehen reproduzierbar aus Skripten unter `scripts/`, nie von Hand
an den JSON-Dateien; die Rohrecherche liegt unter `research/` (Quellen je
Eintrag, Quellenpflicht).

- **WP-Kennfelder** (`benchmark/data/wp_kennfelder.json`, gepflegt mit
  `scripts/wp_kennfeld_check.py` / `wp_kennfeld_merge.py`): 93 Modelle, COP
  nach EN 14511 aus Hersteller-Datenblättern. Grundlage für COP(t) und
  Modulationsgrenzen.
- **Speicher** (`benchmark/data/speicher_kennfelder.json`, Generator
  `scripts/gen_kennfelder_db.py`): ~196 Modelle (E3DC, BYD, Sungrow, Huawei,
  Tesla, LG, Fronius, …) mit Kapazität, Lade-/Entladeleistung, η_rt und
  EMS-Schnittstelle. η-Spalte `eta_gemessen` kommt nur aus B/C-Quellen
  (Community-/Messwerte, z. B. HTW-Messreihen) und trägt immer ihre Quelle —
  keine erfundenen Wirkungsgrade. Die DB speist u. a. die
  Nennwert-Referenz der Kapazitäts-Messung (capcalib, v0.24).
- **Wallboxen** (`benchmark/data/wallbox_kennfelder.json`, gleicher
  Generator): ~60 Modelle mit max. Leistung, Mindeststrom, Phasen und
  Dynamik-Fähigkeit (OCPP/PWM). Nicht-dynamische Wallboxen bekommen einen
  Hinweis auf die Benchmark-Grenze (Optimum setzt 1-min-Taktung voraus).

**Qualitätsklassen:** A = offizielles Datenblatt, B = Fachhandel/Datenbank
mit dokumentierten Werten, C = Community/Forum. Auto-Übernahme im
Konfigurations-Flow (v0.25) erfolgt nur bei A/B ohne Ausreißer-Markierung;
C-Einträge stehen als Hinweis bereit. Ausreißer (2σ + MAD gegen den
Hersteller-Median, mit IQR-Guard für modulare Familien) werden markiert,
nie gelöscht — `warnung` entzieht die Auto-Übernahme bis zur Gegenprüfung.
Duplikate (gleiche Hersteller/Modell-Normform) verschmelzen zur besseren
Klasse.

Im Flow gilt: gewähltes Modell → Datenblattwerte werden gesetzt und im
Prüfschritt mit Quelle angezeigt („Aus Datenblatt übernommen: 8,7 kWh /
4,5 kW / η 0,98 — Quelle: …“); explizite Nutzerzahl schlägt Kennfeld,
Kennfeld schlägt Default.

**Datenblatt vs. Messung — warum das Quellenprinzip sein muss.** Die
Recherche (`research/community-eta.json`, alle Werte Qualitätsklasse B)
zeigt, wie weit Herstellerangabe und Messung auseinanderliegen können:

| Speicher | Datenblatt | Gemessen | Quelle |
|---|---|---|---|
| LG RESU10H | 95 % | **87,9 % (DC)** | TÜV-Prüfung |
| SAX Power | ~95 % | **~95,2 %** | HTW-Labor 2024/25 |
| RCT Power | ~95 % | **~95,5 %** | HTW-Labor 2024/25 |
| Fronius + BYD | ~95 % | **~94,7 %** | HTW-Labor 2024/25 |
| KOSTAL | ~95 % | **~95,1 %** | HTW-Labor 2024/25 |
| VARTA pulse neo | ~95 % | **~86 %** | HTW-Labor 2024/25 |
| AC-Steckdossenspeicher (Reihe) | bis 95 % | **77–85,5 %** | techtest, November-Reihe |
| E3DC S10 E (Fritzlar) | 95 % | **93,7 %** Segment-Messung · **94 %** E3DC-Jahresbilanz | eigene Messung |

Die eigene Segment-Messung liegt damit fast auf Höhe der E3DC-Jahresbilanz —
und beide unter dem Datenblatt. Wer mit 95 % rechnet, optimiert gegen einen
Speicher, den es so nie gab.

## Integration einrichten (Config-Flow Schritt für Schritt)

Der Benchmark läuft als HA-Add-on; die Konfiguration passiert vollständig im
Integrations-Assistenten (`Einstellungen → Geräte & Dienste → Integration
hinzufügen → EMS-Benchmark`), ohne YAML. Acht Schritte:

1. **Grundlagen** — Auflösung (Default 1 Minute).
2. **Zähler** — Netz- und Hausverbrauch-Sensor; optional getrennte Bezugs-/
   Einspeisezähler.
3. **Photovoltaik** — PV-Leistungssensor.
4. **Speicher** — Modell-Dropdown (196 Speicher, v0.25) oder „Eigene Angabe“;
   bei Modellwahl zeigt ein Prüfschritt die übernommenen Werte samt Quelle,
   Nutzerkorrekturen gewinnen. Dazu Kapazität, Lade-/Entladeleistung, η und
   der Pflicht-Sensor Ladezustand.
5. **Wärmepumpe** — Leistungssensor, Außen- und Vorlauf-Soll-Temperatur,
   WP-Modell (93 Kennfelder).
6. **Wallbox** — Sensor, Binärsensor „Auto verbunden“, Mindest-/Höchstleistung,
   Modell-Dropdown (60 Wallboxen) mit Prüfschritt.
7. **Tarif** — Bezugspreis-Sensor (Tibber/aWATTar/EPEX …), Einspeiseart,
   Festvergütung.
8. **Teilen** — opt-in Tages-Index für das Community-Leaderboard, MQTT-Option.

Der Options-Flow (Zahnrad → Konfigurieren) prefillt alles Gespeicherte, auch
die Modell-Vorauswahl; Änderungen wirken ab dem nächsten Benchmark-Tag.

## Was wir bewusst nicht tun

- **Keine Haus-Simulation im Index.** Das Optimum plant ohne thermische
  Trägheit des Gebäudes. Eine falsch konfigurierte Trägheit würde
  Vorheiz-Manöver erlauben, die die Realität nie fahren konnte — der Index wäre
  dann aufgeblasen statt gemessen. So irrt er in die verteidigbare Richtung
  (eher zu klein als zu groß). Die optionale RC-Vorheiz-Analyse (v0.18) bleibt
  eine Dashboard-Schätzung und kommt nie in den Index.
- **Keine Euro-Veröffentlichung.** Das Leaderboard zeigt Index und
  Prozentanteile. Kosten, Preise, Zeitreihen und die Euro-Zerlegung der
  Geräte-Anteile verlassen den Home Assistant nie.
- **Keine Herstellerempfehlung, kein Firmware-Blick.** Blackbox by design:
  Die Geräte-Anteile sagen, *wo* Potential liegt, nicht *wer* schuld ist.
  Alle Produkte messen gegen dasselbe Optimum, der Code ist MIT-lizenziert
  und vollständig nachrechenbar.

## Architektur

```
┌────────────────────── Home Assistant (bei dir) ──────────────────────┐
│                                                                      │
│  Integration ems_benchmark               Add-on ems-benchmark        │
│  · Config-Flow, 8 Schritte ─settings.json─▶ Overlay-Konfiguration   │
│  · Service ems_benchmark.run ──Auslöser──▶  MILP-Optimum (HiGHS)    │
│  · 24 native Sensoren        ◀/api/summary─  Tagesergebnisse         │
│                                            · Dashboard · MQTT · Gate │
└──────────────────────────┬───────────────────────────────────────────┘
                           │  nur Aggregat: Datum + Index + Hersteller
                           ▼  + Geräte-Anteile in % (HTTPS, opt-in, Hash)
              Community-API (server/api.py, stdlib + SQLite)
                           │
                           ▼
              Leaderboard & Methodik: www.ems-benchmark.de
```

Das Add-on bleibt der Rechenkern (braucht scipy/numpy); die Integration ist
Konfiguration und Anzeige. Beide laufen auf jedem HAOS.

## Komponenten

```
addons/ems-benchmark/     Home-Assistant-Add-on (Community-Client)
  config.yaml             Options/Schema: Entitäten, Batterie, Geräte-Grenzen
  benchmark/model.py      Optimum-MILP + reale Kosten + Index + Shapley (Kern)
  benchmark/ha.py         HA-History-Rest + zeitgewichtete Resampling
  benchmark/quality.py    Tages-Datenqualitäts-Gate (Abdeckung, Residual)
  benchmark/kennfeld.py   WP-Kennfelder (93 Modelle, EN 14511): COP(t), Grenzen
  benchmark/battcalib.py  Speicher-η-Kalibrierung aus Messdaten (Konzept §1)
  benchmark/rcfit.py      RC-Vorheiz-Analyse: C/G-Fit aus Messdaten (nur Info)
  benchmark/series.py     Tages-Serien fürs Dashboard (Real/Optimum-Spuren)
  benchmark/store.py      lokale SQLite + Push-Queue (offline-safe)
  benchmark/push.py       API-Client (nur Aggregat verlässt das Haus!)
  benchmark/mqtt.py       optionale MQTT-Ergebnis-Sensoren (Stdlib-Client);
                          inaktiv, sobald settings.json die Konfig-Quelle ist
  benchmark/userconfig.py Config-Schichten: Optionen + Overlay + settings.json
  benchmark/daemon.py     nightly Runner (00:05 + Jitter) + Backfill via CLI
  benchmark/web.py        Add-on-Dashboard (Ingress + Port 8091)
integration/ems_benchmark/ HA-Integration: Config-/Options-Flow, 24 native
                          Sensoren (Coordinator 15 min), Service run
server/api.py             Community-API + Leaderboard-Backend (stdlib)
server/index.html         Community-Website (www.ems-benchmark.de)
server/manufacturers.json gelistete HEMS/Produkte für das Leaderboard
scripts/gen_manufacturers.py Herstellerliste pflegen (Quelle: HEMS-Finder)
docs/konzept-v2.md        Verbindliches Grundsatzdokument (η, Shapley, Trägheit)
tests/synthetic_test.py   End-to-End-Verifikation mit bekanntem Tag
tests/model_test.py       Rechenpfade des MILP (η/κ-Arbitrage, SOC-Fenster, Gates)
tests/mqtt_broker_test.py Broker-Ermittlung (Supervisor-Unix-Socket)
tests/ha_data_test.py     Resampling und Trace-Aufbau aus der HA-Historie
tests/series_test.py      Dashboard-Serien: Speicher-Rekonstruktion, SOC,
                          Downsampling, Autarkie/Eigenverbrauch
tests/store_test.py       Persistenz: SQLite-Tage/Warteschlange + Nutzer-Overlay
tests/quality_test.py     Quality-Gates: Coverage, Residual, Vorzeichen, Sanity
tests/open_day_test.py    Offener-Tag-Guard im Daemon
tests/push_test.py        Push-Warteschlange: Opt-out, Payload, Fehlerpfad
tests/run_opts_test.py    Config-Aufnahme: v6-Menues, Alt-Pfad, Overlay
tests/web_test.py         Dashboard: Escaping, Fallbacks, Sensor-Check, Cache
tests/kennfeld_test.py    Kennfeld: COP-Interpolation nach Handwerten,
                          Waermemengen-Anker im MILP
tests/kennfeld_data_test.py Kennfeld-DATENSATZ: alle 93 Modelle durch die
                          Laufzeit (ausgeartete Punktewolken, Luecken,
                          Monotonie, resolve/Modulation)
tests/kennfeld_bounds_test.py Kennfeld-Modulationsgrenzen im MILP: p_min*y<=p<=
                          p_max*y, Datenblatt-Untergrenze (v0.15.1),
                          Messwert-Obergrenze (v0.15.2), Relax-Fallback
tests/kennfeld_selectable_test.py Jedes Dropdown-Modell loesbar: flache
                          Punktewolken (1-d-Fallback), kein Tag darf verloren gehen
tests/kennfelder_db_test.py Speicher-/Wallbox-Kennfelder (v0.25): Schema und
                          Quellenpflicht aller Eintraege, keine erfundenen η,
                          Dropdown-Teilmenge, Daemon-Prioritaet Zahl>Kennfeld>
                          Default, 2σ-Mechanismus synthetisch
tests/version_label_test.py Versions-Label: kein veralteter Fallback-String
tests/rcfit_test.py       RC-Vorheiz-Analyse: Fit bekannter C/G auf <10 %,
                          R²-/Heizstunden-Gates, thermische Gegenrechnung
tests/battcalib_test.py   η-Kalibrierung: Segment-Erkennung, Guards, Median,
                          End-to-End bis aggregate_rows
tests/pv_hp_shift_test.py Nachlauf-Realfall 16.12.: Optimum verschiebt WP-Waerme
                          aus der Nacht in die PV-Stunden (synthetischer Tag)
tests/settings_overlay_test.py settings.json-Bridge der Integration (32 Checks)
```

## API

- `POST /api/v1/daily` — ein Tagesergebnis pro Haushalt (Upsert auf
  version+household+date). Pflichtfelder: benchmark_version, household_id,
  date, quotient, devices.ems_product. Optional: device_shares
  {hp, batt, wb} als Prozentanteile (0–100, nur Prozent — Euro wird abgelehnt).
  Index > 1 wird abgelehnt.
- `GET  /api/v1/leaderboard` — aggregierter Index je HEMS-Produkt
- `GET  /api/v1/stats` — Mittelwerte pro Produkt/Version (Tage, Haushalte)
- `GET  /api/v1/healthz`

`benchmark_version` ist Pflicht: Modelländerungen machen Zahlen unvergleichbar.

## Entwicklung

```bash
python -m venv .venv && .venv/bin/pip install numpy scipy
.venv/bin/python addons/ems-benchmark/benchmark/daemon.py 2026-11-21  # manueller Backfill
.venv/bin/python tests/synthetic_test.py    # Modell-Test (End-to-End, ~40 s)
.venv/bin/python tests/model_test.py        # MILP-Rechenpfade (~1 s)
.venv/bin/python tests/mqtt_broker_test.py  # MQTT-Broker-Findung
.venv/bin/python tests/ha_data_test.py      # Datenaufnahme HA-Historie
.venv/bin/python tests/series_test.py       # Dashboard-Serien/KPI
.venv/bin/python tests/store_test.py        # SQLite + Overlay
.venv/bin/python tests/quality_test.py      # Quality-Gates
.venv/bin/python tests/open_day_test.py     # Offener-Tag-Guard
.venv/bin/python tests/push_test.py         # Push-Warteschlange
.venv/bin/python tests/run_opts_test.py     # Config-Aufnahme run_opts
.venv/bin/python tests/web_test.py          # Dashboard web.py
.venv/bin/python tests/kennfeld_test.py     # Kennfeld COP-Interpolation
.venv/bin/python tests/kennfeld_data_test.py   # Kennfeld-Datensatz
.venv/bin/python tests/kennfeld_bounds_test.py # Kennfeld-Grenzen im MILP
.venv/bin/python tests/rcfit_test.py        # RC-Vorheiz-Analyse
.venv/bin/python tests/battcalib_test.py    # Speicher-η-Kalibrierung
.venv/bin/python tests/pv_hp_shift_test.py  # WP-Verschiebung in PV-Stunden
.venv/bin/python tests/settings_overlay_test.py # Integrations-Bridge
.venv/bin/python tests/kennfelder_db_test.py    # Speicher-/Wallbox-Kennfelder
```

Der Server ist bewusst Python-stdlib + SQLite (kein Framework, kein venv),
deployt als systemd-Dienst hinter Caddy.

## Datenschutz

Das Add-on ist Blackbox-Benchmark, kein Fernwartungswerkzeug. Geteilt wird pro gewertetem Tag genau ein
Aggregat: zufälliger Haushalts-Hash (nicht umkehrbar, lokal erzeugt), Datum, Index (0–1), die
Prozentanteile der Geräte an der Tageslücke (niemals Euro-Beträge) und die Herstellerangaben von HEMS,
Wechselrichter, Speicher, Wallbox und Wärmepumpe. **Kosten, Preise,
Leistungs-/Zeitreihen und Sensorwerte verlassen den Home Assistant nie** — die komplette Auswertung bleibt
lokal. Teilnahme ist opt-in (Sharing-Schalter, Default AUS) und jederzeit widerrufbar; Löschung aller
Daten eines Haushalts formlos per E-Mail mit dem im Dashboard sichtbaren Haushalts-Identifier.
Ausführlich: Datenschutzerklärung auf der Website (Tab „Datenschutz“).

## Mitwirken

- **Neues HEMS/Produkt im Leaderboard?** Issue aufmachen oder
  `server/manufacturers.json` per PR erweitern (Quelle der Marktübersicht:
  [HEMS-Finder](https://hems-finder.org), Standliste in `data/`).
- **Methodik-Diskussion, Bug, Wunsch:** [Issues](https://github.com/Jonathan-Sami/ems-benchmark/issues)
  sind ausdrücklich erwünscht — die Methodik lebt vom Gegenlesen.
- **Eigener Server:** `server/` ist komplett eigenständig (stdlib, SQLite);
  mit `BENCH_API_URL` im Add-on beliebige Community-Instanzen anbindbar.

## Lizenz

Der gesamte Quellcode dieses Repositories steht unter der **MIT-Lizenz** (siehe [LICENSE](LICENSE)).
Das gilt ausdrücklich auch für den Add-on-Teil. Die veröffentlichten Leaderboard-Daten sind
Aggregatwerte; ihre Übernahme ist mit Quellenangabe „EMS-Benchmark“ gestattet.
