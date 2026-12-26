# EMS-Benchmark HA-Integration (`ems_benchmark`)

Konfiguration und native Sensoren für den [EMS-Benchmark](https://github.com/Jonathan-Sami/ems-benchmark).
Der MILP-Solver bleibt im Add-on (scipy); die Integration braucht **keine**
Zusatzabhängigkeiten und läuft direkt im HA-Core.

## Arbeitsteilung (Konzept v2 §4)

| Integration | Add-on |
|---|---|
| Schritt-für-Schritt-Config-Flow | MILP-Optimum, Dashboard, Push |
| schreibt `/config/ems_benchmark/settings.json` | überlagert damit seine Optionen |
| 24 native Sensoren (Index/Kosten/Sparpotential/Autarkie/Eigenverbrauch × Tag/Woche/Monat/Jahr) | MQTT-Publish bleibt als Altweg |
| Service `ems_benchmark.run` (yesterday/backfill7) | führt die Bewertung aus |

Overlay-Priorität im Add-on (v0.19.0+): **settings.json > user_config.json >
Supervisor-Optionen > Defaults**. Das Dashboard zeigt die aktive Quelle im Kopf.

## Installation (manuell, bis HACS)

```bash
# Dateien auf den HA-Host (HAOS: kein scp), dann in den Core-Container:
tar czf - ems_benchmark | ssh hassio@<HA-IP> 'cat > /tmp/i.tgz && cd /tmp && tar xzf i.tgz'
ssh hassio@<HA-IP> 'sudo docker cp /tmp/ems_benchmark homeassistant:/config/custom_components/ems_benchmark'
# HA-Core neu starten, dann in HA: Einstellungen -> Geräte -> Integration hinzufügen -> "EMS Benchmark"
```

## Config-Flow

Begrüßung (Add-on-URL + Auflösung) → Zähler → PV → Speicher → Wärmepumpe →
Wallbox → Tarif → Teilen. Alle Sensorfelder sind Entity-Selector mit
device_class-Filter (power/temperature/battery), das WP-Dropdown zeigt die
Kennfeld-Modelle des Add-ons. Der Options-Flow bearbeitet denselben Stand
vorbefüllt nach; jeder Abschluss schreibt `settings.json` neu.

**Add-on-URL:** Auf HAOS antwortet das Add-on-Dashboard auf `localhost:8091`
im Core-Container **nicht** (Port-Mapping bedient nur externe Adressen) —
hier die LAN-Adresse der HA eintragen, z. B. `http://192.168.2.144:8091`.
Der Flow prüft die Erreichbarkeit, bevor er annimmt.

## Sensoren

`sensor.ems_benchmark_<kennzahl>_<periode>` — identische Namen wie die
MQTT-Discovery-Sensoren, damit Dashboards migrieren. Sind die MQTT-Index-
Sensoren älter, belegen sie die Index-Namen kurzfristig; Aufräumen über die
Entity-Registry (Umbenennen), nicht über Code.

## Service

`ems_benchmark.run` mit Ziel `yesterday` (gestern bewerten) oder `backfill7`
(letzte 7 Tage, nur Lücken). Der Lauf startet im Add-on; die Sensoren
aktualisieren sich automatisch nach Laufende.
