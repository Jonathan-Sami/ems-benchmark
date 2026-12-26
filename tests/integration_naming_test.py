"""Regressionstest: kanonische Entitaetennamen der nativen Sensoren (v0.19.1).

Die 24 nativen Sensoren sollen exakt die entity_ids der alten MQTT-Sensoren
bekommen: sensor.ems_benchmark_index_tag, sensor.ems_benchmark_sparpotential_*,
sensor.ems_benchmark_real_kosten_*, sensor.ems_benchmark_optimum_kosten_*,
sensor.ems_benchmark_autarkie_*, sensor.ems_benchmark_eigenverbrauch_*.

HA leitet die entity_id aus Geraetename ("EMS Benchmark") plus Uebersetzungs-
name ab. Enthaelt der Uebersetzungsname selbst schon "EMS Benchmark", entsteht
ein Doppel-Prefix (sensor.ems_benchmark_ems_benchmark_*) — das ist real
passiert und war der Ausloeser dieser Karte. unique_id bleibt stabil
(ems_benchmark_<metric>_<period>); nur die entity_id-Leitung wird geprueft.

Der Test prueft statisch (ohne HA-Import):
  * translations/de.json und en.json enthalten genau 24 Sensor-Namen,
  * die Schluessel entsprechen METRICS x PERIODS aus const.py,
  * kein Name beginnt mit dem Geraetenamen (Doppel-Prefix-Guard),
  * die abgeleiteten entity_ids ergeben exakt die kanonischen 24,
  * unique_id-Muster und Geraetename in sensor.py sind unveraendert.

Aufruf:  <venv-python> tests/integration_naming_test.py   (Exit-Code 0 = alles ok)
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
INT = os.path.join(ROOT, "integration", "ems_benchmark")

fails = []


def ok(cond, msg):
    print(f"[{'ok ' if cond else 'FAIL'}] {msg}")
    if not cond:
        fails.append(msg)


def slug(name):
    s = re.sub(r"[^0-9a-z]+", "_", name.lower())
    return s.strip("_")


const_src = open(os.path.join(INT, "const.py"), encoding="utf-8").read()
sensor_src = open(os.path.join(INT, "sensor.py"), encoding="utf-8").read()

_m = re.search(r"METRICS = \[(.*?)\n\]", const_src, re.S)
_p = re.search(r"PERIODS = \[(.*?)\]", const_src, re.S)
ok(bool(_m and _p), "const.py: METRICS/PERIODS gefunden")
assert _m and _p, "METRICS/PERIODS in const.py nicht gefunden"
metrics = re.findall(r'\("(\w+)", "([^"]+)"', _m.group(1))
periods = re.findall(r'\("(\w+)", "([^"]+)"\)', _p.group(1))
ok(len(metrics) == 6 and len(periods) == 4, "const.py: 6 Kennzahlen x 4 Perioden")

# Geraetename und unique_id-Muster (stabil lassen! nur entity_id-Leitung aendern)
ok('name="EMS Benchmark"' in sensor_src,
   "sensor.py: Geraetename ist 'EMS Benchmark'")
ok('f"ems_benchmark_{description.metric}_{description.period}"' in sensor_src,
   "sensor.py: unique_id-Muster ems_benchmark_<metric>_<period> stabil")

# Kanonische Soll-Liste: exakt die alten MQTT-Namen
CANON = {f"sensor.ems_benchmark_{slug(mlabel)}_{slug(plabel)}"
         for _, mlabel in metrics for _, plabel in periods}
ok(len(CANON) == 24, f"Soll-Liste: 24 kanonische entity_ids ({len(CANON)})")
ok("sensor.ems_benchmark_index_tag" in CANON
   and "sensor.ems_benchmark_optimum_kosten_jahr" in CANON,
   "Soll-Liste: Index Tag und Optimum Kosten Jahr enthalten")

for lang in ("de", "en"):
    path = os.path.join(INT, "translations", f"{lang}.json")
    data = json.load(open(path, encoding="utf-8"))
    names = data.get("entity", {}).get("sensor", {})
    ok(len(names) == 24, f"{lang}.json: 24 Sensornamen ({len(names)})")
    keys_expect = {f"{m}_{p}" for m, _ in metrics for p, _ in periods}
    ok(set(names) == keys_expect, f"{lang}.json: Schluessel = METRICS x PERIODS")
    doppel = [k for k, v in names.items()
              if v["name"].lower().startswith("ems benchmark")]
    ok(not doppel, f"{lang}.json: kein Name mit Geraete-Praefix "
                   f"(sonst Doppel-Prefix) {doppel}")
    abgeleitet = {f"sensor.ems_benchmark_{slug(v['name'])}"
                  for v in names.values()}
    ok(abgeleitet == CANON,
       f"{lang}.json: abgeleitete entity_ids = kanonische 24"
       + ("" if abgeleitet == CANON else
          f"  (fehlend: {sorted(CANON - abgeleitet)}, "
          f"zusatzlich: {sorted(abgeleitet - CANON)})"))

print(f"\n{len(fails)} Fehler" if fails else "\nAlle Checks bestanden")
sys.exit(1 if fails else 0)
