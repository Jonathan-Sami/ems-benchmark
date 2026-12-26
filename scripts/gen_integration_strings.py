#!/usr/bin/env python3
"""Aktualisiert den entity-Abschnitt von strings.json und translations/{en,de}.json.

Einzigquelle der Entitaetennamen ist const.py: METRICS x PERIODS (die 24
kanonischen MQTT-Namen) plus EXTRAS/EXTRA_BINARY (v0.23.0). Nach Aenderung
dort neu laufen lassen.

MERGE-Verhalten (seit v0.23.0): nur der Schluessel strings["entity"] wird
ersetzt — config/services-Abschnitte bleiben erhalten, weil die Flow-Texte
(user_adresse, Beschreibungen) pflegter sind als dieser Generator und bei
einem Voll-Neuschreiben verloren gingen. Fehlt strings.json, entsteht ein
Minimalgeruest (nur entity) — Flow-Texte dann manuell ergaenzen.
"""
import ast
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INT = os.path.join(ROOT, "integration", "ems_benchmark")

src = open(os.path.join(INT, "const.py"), encoding="utf-8").read()
_m = re.search(r"METRICS = \[(.*?)\n\]", src, re.S)
_p = re.search(r"PERIODS = \[(.*?)\]", src, re.S)
assert _m and _p, "METRICS/PERIODS in const.py nicht gefunden"
metrics = re.findall(r'\("(\w+)", "([^"]+)"', _m.group(1))
periods = re.findall(r'\("(\w+)", "([^"]+)"\)', _p.group(1))
assert len(metrics) == 6 and len(periods) == 4, (metrics, periods)


def _const_list(name):
    node = re.search(rf"^{name} = (\[.*?^\])", src, re.S | re.M)
    assert node, f"{name} in const.py nicht gefunden"
    return ast.literal_eval(node.group(1))


extras = _const_list("EXTRAS")
extras_binary = _const_list("EXTRA_BINARY")

entity = {
    "sensor": {
        **{f"{m}_{p}": {"name": f"{mlabel} {plabel}"}
           for m, mlabel in metrics for p, plabel in periods},
        **{key: {"name": label} for key, label, *_rest in extras},
    },
    "binary_sensor": {
        key: {"name": label} for key, label, _path in extras_binary
    },
}

os.makedirs(os.path.join(INT, "translations"), exist_ok=True)
paths = [os.path.join(INT, "strings.json")] + [
    os.path.join(INT, "translations", f"{lang}.json") for lang in ("en", "de")]
for path in paths:
    data = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    data["entity"] = entity
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
print(f"{len(entity['sensor'])} Sensor-Namen + "
      f"{len(entity['binary_sensor'])} Binary-Namen gemerged")
