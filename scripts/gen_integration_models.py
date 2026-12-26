#!/usr/bin/env python3
"""Erzeugt integration/ems_benchmark/wp_modelle.json aus addons/ems-benchmark/config.yaml.

Das WP-Modell-Dropdown des Config-Flows muss exakt die Labels des Add-on-Schemas
zeigen (list(...) in config.yaml, Kennfeld-Modelle mit >=3 COP-Punkten).
Nach jeder Aenderung an config.yaml oder wp_kennfelder.json neu laufen lassen:

    .venv/bin/python scripts/gen_integration_models.py
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "addons", "ems-benchmark", "config.yaml")
OUT = os.path.join(ROOT, "integration", "ems_benchmark", "wp_modelle.json")


def main():
    cfg = open(CFG, encoding="utf-8").read()
    m = re.search(r"WP-Modell \(Kennfeld\): list\((.*?)\)\n", cfg, re.S)
    if not m:
        raise SystemExit("WP-Modell-Liste in config.yaml nicht gefunden")
    labels = [x.strip() for x in m.group(1).split("|") if x.strip()]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(labels, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(labels)} Modelle -> {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    main()
