"""Regressionstest: kanonische Entitaetennamen der nativen Sensoren (v0.19.1,
erweitert in v0.23.0 auf die Extras).

Die 24 Basis-Sensoren sollen exakt die entity_ids der alten MQTT-Sensoren
bekommen: sensor.ems_benchmark_index_tag, sensor.ems_benchmark_sparpotential_*,
sensor.ems_benchmark_real_kosten_*, sensor.ems_benchmark_optimum_kosten_*,
sensor.ems_benchmark_autarkie_*, sensor.ems_benchmark_eigenverbrauch_*.

Seit v0.23.0 kommen die EXTRAS dazu (Shapley, η, RC, Qualitaet/Meta) plus ein
Binary-Sensor 'Speicher kalibriert'; seit v0.24.0 auch die Kapazitaets-Sensoren
(Gemessene Kapazitaet, Nennkapazitaet, Degradation, Status) — 51 Namen + 1
Binary. Geproeft werden Doppel-Prefix-Freiheit und Einheiten/device_class
beider Gruppen.

HA leitet die entity_id aus Geraetename ("EMS Benchmark") plus Uebersetzungs-
name ab. Enthaelt der Uebersetzungsname selbst schon "EMS Benchmark", entsteht
ein Doppel-Prefix (sensor.ems_benchmark_ems_benchmark_*) — das ist real
passiert und war der Ausloeser dieser Karte. unique_id bleibt stabil
(ems_benchmark_<key>); nur die entity_id-Leitung wird geprueft.

Der Test prueft statisch (ohne HA-Import):
  * translations/de.json und en.json enthalten alle Sensor- und Binary-Namen,
  * die Schluessel entsprechen METRICS x PERIODS plus EXTRAS aus const.py,
  * kein Name beginnt mit dem Geraetenamen (Doppel-Prefix-Guard),
  * die abgeleiteten entity_ids ergeben exakt die Soll-Liste (HA-Slug: NFKD,
    Umlaute werden zu ASCII — 'Lücke' -> 'lucke'),
  * Einheiten und device_class stimmen (€ -> currency, % -> '%',
    'Letzter Lauf' -> timestamp ohne Einheit),
  * unique_id-Muster und Geraetename in sensor.py sind unveraendert.

Aufruf:  <venv-python> tests/integration_naming_test.py   (Exit-Code 0 = alles ok)
"""
import ast
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
INT = os.path.join(ROOT, "integration", "ems_benchmark")

fails = []


def ok(cond, msg):
    print(f"[{'ok ' if cond else 'FAIL'}] {msg}")
    if not cond:
        fails.append(msg)


def slug(name):
    """So wie HA slugify: NFKD-normalisieren, Nicht-ASCII tilgen (ü -> u)."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^0-9a-z]+", "_", s.lower())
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


def const_list(name):
    node = re.search(rf"^{name} = (\[.*?^\])", const_src, re.S | re.M)
    assert node, f"{name} in const.py nicht gefunden"
    return ast.literal_eval(node.group(1))


extras = const_list("EXTRAS")            # (key, label, unit, dc, sc, prec, pfad, kat)
extras_binary = const_list("EXTRA_BINARY")
ok(len(extras) == 27 and len(extras_binary) == 1,
   f"const.py: 27 Extras + 1 Binary ({len(extras)}/{len(extras_binary)})")

# Geraetename und unique_id-Muster (stabil lassen! nur entity_id-Leitung aendern)
ok('name="EMS Benchmark"' in sensor_src,
   "sensor.py: Geraetename ist 'EMS Benchmark'")
ok('f"ems_benchmark_{description.key}"' in sensor_src,
   "sensor.py: unique_id-Muster ems_benchmark_<key> stabil")
ok('f"ems_benchmark_{key}"' in open(os.path.join(INT, "binary_sensor.py"),
                                    encoding="utf-8").read(),
   "binary_sensor.py: unique_id-Muster ems_benchmark_<key> stabil")

# Kanonische Soll-Liste: die alten MQTT-Namen + die Extras von v0.23.0
CANON = {f"sensor.ems_benchmark_{slug(mlabel)}_{slug(plabel)}"
         for _, mlabel in metrics for _, plabel in periods}
ok(len(CANON) == 24, f"Soll-Liste Basis: 24 kanonische entity_ids ({len(CANON)})")
ok("sensor.ems_benchmark_index_tag" in CANON
   and "sensor.ems_benchmark_optimum_kosten_jahr" in CANON,
   "Soll-Liste: Index Tag und Optimum Kosten Jahr enthalten")
CANON_EXTRA = {f"sensor.ems_benchmark_{slug(label)}"
               for key, label, *_r in extras}
ok(len(CANON_EXTRA) == len(extras),
   f"Soll-Liste Extras: {len(extras)} entity_ids, alle verschieden")
CANON_BIN = {f"binary_sensor.ems_benchmark_{slug(label)}"
             for key, label, _p in extras_binary}

for lang in ("de", "en"):
    path = os.path.join(INT, "translations", f"{lang}.json")
    data = json.load(open(path, encoding="utf-8"))
    names = data.get("entity", {}).get("sensor", {})
    bin_names = data.get("entity", {}).get("binary_sensor", {})
    ok(len(names) == 51, f"{lang}.json: 51 Sensornamen ({len(names)})")
    keys_expect = ({f"{m}_{p}" for m, _ in metrics for p, _ in periods}
                   | {key for key, *_r in extras})
    ok(set(names) == keys_expect, f"{lang}.json: Schluessel = METRICS x PERIODS + EXTRAS")
    ok(set(bin_names) == {key for key, _l, _p in extras_binary},
       f"{lang}.json: Binary-Schluessel = EXTRA_BINARY")
    doppel = [k for k, v in {**names, **bin_names}.items()
              if v["name"].lower().startswith("ems benchmark")]
    ok(not doppel, f"{lang}.json: kein Name mit Geraete-Praefix "
                   f"(sonst Doppel-Prefix) {doppel}")
    abgeleitet = {f"sensor.ems_benchmark_{slug(v['name'])}" for v in names.values()}
    ok(abgeleitet == CANON | CANON_EXTRA,
       f"{lang}.json: abgeleitete entity_ids = Soll-Liste"
       + ("" if abgeleitet == CANON | CANON_EXTRA else
          f"  (fehlend: {sorted((CANON | CANON_EXTRA) - abgeleitet)}, "
          f"zusatzlich: {sorted(abgeleitet - (CANON | CANON_EXTRA))})"))
    abgeleitet_bin = {f"binary_sensor.ems_benchmark_{slug(v['name'])}"
                      for v in bin_names.values()}
    ok(abgeleitet_bin == CANON_BIN, f"{lang}.json: Binary-entity_ids stimmen")

# Einheiten und device_class (v0.23.0): € currency, % '%', timestamp ohne Einheit
metrics_full = const_list("METRICS")
euro = [(m[0], m[3]) for m in metrics_full if m[2] == "€"]
ok(euro and all(dc == "currency" for _m, dc in euro),
   "const.py: alle €-Kennzahlen nutzen device_class currency (nicht deprecated monetary)")
for key, label, unit, dc, sc, prec, pfad, kat in extras:
    if unit == "€":
        ok(dc == "currency", f"EXTRAS {key}: € -> currency")
    elif unit == "%":
        ok(dc is None and unit == "%", f"EXTRAS {key}: Prozent ohne device_class")
    if dc == "timestamp":
        ok(unit is None, f"EXTRAS {key}: timestamp traegt keine Einheit")
    ok(pfad and isinstance(pfad[0], str), f"EXTRAS {key}: Pfad gesetzt")
ok(any(k == "letzter_lauf" and dc == "timestamp"
       for k, _l, _u, dc, *_r in extras),
   "EXTRAS: 'Letzter Lauf' ist timestamp")
ok(sum(1 for *_r, kat in extras if kat == "diagnostic") == 5,
   "EXTRAS: genau 5 Betriebs-Meta-Sensoren sind diagnostic")

print(f"\n{len(fails)} Fehler" if fails else "\nAlle Checks bestanden")
sys.exit(1 if fails else 0)
