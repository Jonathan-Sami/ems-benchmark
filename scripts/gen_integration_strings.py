#!/usr/bin/env python3
"""Erzeugt strings.json und translations/{en,de}.json der Integration.

Die 24 Entitaetennamen leiten sich aus METRICS x PERIODS in const.py ab —
identisch zu den MQTT-Namen des Add-ons. Nach Aenderung dort neu laufen lassen.
"""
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

STEP_TITLES = {
    "user": "EMS Benchmark einrichten",
    "init": "EMS Benchmark konfigurieren",
    "zaehler": "Zähler",
    "pv": "Photovoltaik",
    "speicher": "Speicher",
    "waermepumpe": "Wärmepumpe",
    "wallbox": "Wallbox",
    "tarif": "Tarif",
    "teilen": "Datenteilung",
}

strings = {
    "config": {
        "step": {
            s: {"title": t} for s, t in STEP_TITLES.items()
        },
        "error": {
            "addon_unreachable":
                "Das EMS-Benchmark-Add-on ist unter dieser URL nicht erreichbar. "
                "Port und Adresse des Dashboards prüfen (Standard: 8091).",
        },
        "abort": {
            "already_configured": "EMS Benchmark ist bereits eingerichtet.",
        },
    },
    "entity": {
        "sensor": {
            f"{m}_{p}": {"name": f"{mlabel} {plabel}"}
            for m, mlabel in metrics
            for p, plabel in periods
        }
    },
    "services": {
        "run": {
            "name": "Bewertung starten",
            "description": "Startet einen Bewertungslauf im EMS-Benchmark-Add-on.",
            "fields": {
                "ziel": {"name": "Ziel",
                         "description": "yesterday = gestern, backfill7 = letzte 7 Tage."},
            },
        }
    },
}

# base_url braucht ein lesbares Label (der Key ist englisch)
for step in ("user", "init"):
    strings["config"]["step"][step]["data"] = {
        "base_url": "Add-on-URL (Dashboard)",
        "Auflösung": "Auflösung",
    }

os.makedirs(os.path.join(INT, "translations"), exist_ok=True)
with open(os.path.join(INT, "strings.json"), "w", encoding="utf-8") as f:
    json.dump(strings, f, ensure_ascii=False, indent=2)
    f.write("\n")
for lang in ("en", "de"):
    with open(os.path.join(INT, "translations", f"{lang}.json"), "w",
              encoding="utf-8") as f:
        json.dump(strings, f, ensure_ascii=False, indent=2)
        f.write("\n")
print(f"{len(strings['entity']['sensor'])} Entitaetennamen, "
      f"{len(STEP_TITLES)} Schritt-Titel geschrieben")
