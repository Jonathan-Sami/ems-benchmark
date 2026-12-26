<p align="left"><img src="assets/logo/logo.png" width="110" alt="EMS-Benchmark Logo"></p>

# EMS-Benchmark

**Live: [www.ems-benchmark.de](https://www.ems-benchmark.de)** · [MIT-Lizenz](LICENSE)

Unabhängiger Blackbox-Benchmark für Heim-Energiemanagementsysteme (EMS).
Misst **Intelligenz statt Ausstattung**: Bewertet wird nur, wie gut ein EMS
das Potential desselben Hauses ausschöpft — PV-Größe und Speicher skalieren
heraus.

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FJonathan-Sami%2Fems-benchmark)

## Schnellstart

1. Add-on-Repository über obigen Button zu Home Assistant hinzufügen
   (Alternativ: *Einstellungen → Apps → Add-Ons → Repositories → `https://github.com/Jonathan-Sami/ems-benchmark`*)
2. **EMS-Benchmark** Add-on installieren und starten
3. Im Add-on-Dashboard Sensoren zuordnen (Netz, PV, Haus, WP, Wallbox, Batterie, **Ladezustand**, Preis),
   Batterie- und Geräte-Grenzen eintragen
4. Fertig — nachts wird automatisch der Vortag bewertet, das Dashboard zeigt Index,
   Sparpotential und Verwürfe mit Begründung

Voraussetzung: dynamische oder feste Einspeise-/Bezugspreise im Preis-Sensor,
Leistungssensoren mit Historie. Kein Quellcode-Zugang zum EMS nötig.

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

## Architektur

```
┌────────────────── Home Assistant (bei dir) ──────────────────┐
│  Add-on: HA-History → Datenqualitäts-Gate → MILP-Optimum    │
│          → lokales Dashboard (Index, Sparpotential, Tage)   │
│          → optional MQTT (Ergebnisse auf deinem Broker)     │
└──────────────────────────┬───────────────────────────────────┘
                           │  nur Aggregat: Datum + Index + Hersteller
                           ▼  (HTTPS, opt-in, Haushalts-Hash)
              Community-API (server/api.py, stdlib + SQLite)
                           │
                           ▼
              Leaderboard & Methodik: www.ems-benchmark.de
```

## Komponenten

```
addons/ems-benchmark/     Home-Assistant-Add-on (Community-Client)
  config.yaml             Options/Schema: Entitäten, Batterie, Geräte-Grenzen
  benchmark/model.py      Optimum-MILP + reale Kosten + Index (Kern)
  benchmark/ha.py         HA-History-Rest + zeitgewichtete Resampling
  benchmark/quality.py    Tages-Datenqualitäts-Gate (Abdeckung, Residual)
  benchmark/store.py      lokale SQLite + Push-Queue (offline-safe)
  benchmark/push.py       API-Client (nur Aggregat verlässt das Haus!)
  benchmark/daemon.py     nightly Runner (00:40) + Backfill via CLI
  benchmark/rcfit.py      RC-Vorheiz-Analyse: C/G-Fit aus Messdaten (nur Info)
  benchmark/web.py        Add-on-Dashboard (Ingress + Port 8091)
server/api.py             Community-API + Leaderboard-Backend (stdlib)
server/index.html         Community-Website (www.ems-benchmark.de)
server/manufacturers.json gelistete HEMS/Produkte für das Leaderboard
scripts/gen_manufacturers.py Herstellerliste pflegen (Quelle: HEMS-Finder)
tests/synthetic_test.py   End-to-End-Verifikation mit bekanntem Tag
tests/model_test.py       Rechenpfade des MILP (η/κ-Arbitrage, SOC-Fenster, Gates)
tests/ha_data_test.py     Resampling und Trace-Aufbau aus der HA-Historie
tests/mqtt_broker_test.py Broker-Ermittlung (Supervisor-Unix-Socket)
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
tests/version_label_test.py Versions-Label: kein veralteter Fallback-String
tests/rcfit_test.py       RC-Vorheiz-Analyse: Fit bekannter C/G auf <10 %,
                          R²-/Heizstunden-Gates, thermische Gegenrechnung
```

## API

- `POST /api/v1/daily` — ein Tagesergebnis pro Haushalt (Upsert auf
  version+household+date). Pflichtfelder: benchmark_version, household_id,
  date, quotient, devices.ems_product. Index > 1 wird abgelehnt.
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
```

Der Server ist bewusst Python-stdlib + SQLite (kein Framework, kein venv),
deployt als systemd-Dienst hinter Caddy.

## Datenschutz

Das Add-on ist Blackbox-Benchmark, kein Fernwartungswerkzeug. Geteilt wird pro gewertetem Tag genau ein
Aggregat: zufälliger Haushalts-Hash (nicht umkehrbar, lokal erzeugt), Datum, Index (0–1) und die
Herstellerangaben von HEMS, Wechselrichter, Speicher, Wallbox und Wärmepumpe. **Kosten, Preise,
Leistungs-/Zeitreihen und Sensorwerte verlassen den Home Assistant nie** — die komplette Auswertung bleibt
lokal. Teilnahme ist opt-in („Daten teilen“ in der Konfiguration) und jederzeit widerrufbar; Löschung aller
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
