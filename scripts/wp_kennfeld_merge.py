#!/usr/bin/env python3
"""Führt data/_shards/*.json zu data/wp_kennfelder.json zusammen.
Setzt 'generated' auf heute, prüft doppelte ids, schreibt sortiert.
Aufruf: python3 scripts/wp_kennfeld_merge.py
"""
import json, os, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARDS = os.path.join(ROOT, "data", "_shards")
OUT = os.path.join(ROOT, "data", "wp_kennfelder.json")

modelle, seen, dup = [], set(), []
for fn in sorted(os.listdir(SHARDS)):
    if not fn.endswith(".json"):
        continue
    with open(os.path.join(SHARDS, fn), encoding="utf-8") as f:
        data = json.load(f)
    for m in data.get("modelle", []):
        if m.get("id") in seen:
            dup.append(m.get("id"))
            continue
        seen.add(m.get("id"))
        modelle.append(m)

modelle.sort(key=lambda m: (m.get("hersteller", ""), m.get("typ", ""), m.get("id", "")))
out = {
    "schema_version": "1.0",
    "generated": datetime.date.today().isoformat(),
    "hinweise": ("Kennfelder nach EN 14511/14825 aus Hersteller-Datenblättern, Prüfberichten "
                 "und Community-Messungen. null = Punkt nicht belegbar (nie geschätzt). "
                 "Schema: wp_kennfelder.schema.json. Checks: scripts/wp_kennfeld_check.py. "
                 "Herkunft je Modell: quelle + quality-Feld."),
    "modelle": modelle,
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
    f.write("\n")
print(f"{len(modelle)} Modelle zusammengeführt -> {OUT}")
if dup:
    print("DOPPELTE ids verworfen:", dup)
    sys.exit(1)
