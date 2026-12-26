"""Erzeugt benchmark/data/speicher_kennfelder.json aus research/speicher/.

Kompaktliste der Speicher-Modelle mit Nenn-/Nutzkapazität — Grundlage für den
Degradations-Vergleich (v0.24.0, Kapazitäts-Messung). Nur Einträge mit einer
bekannten Kapazität; Datenqualität A/B/C wird mitgenommen, die Auswertung
(capcalib.nennwert) nutzt für Referenzwerte ausschließlich A-Einträge.

Aufruf:  python3 scripts/gen_speicher_kennfelder.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "research", "speicher")
DST = os.path.join(ROOT, "addons", "ems-benchmark", "benchmark", "data",
                   "speicher_kennfelder.json")

FIELDS = ("hersteller", "modell", "kapazitaet_nominal_kwh",
          "kapazitaet_nutzbar_kwh", "leistung_max_kw", "eta_rt_datenblatt",
          "datenqualitaet")


def main():
    out = []
    for fn in sorted(os.listdir(SRC)):
        if not fn.endswith(".json"):
            continue
        for m in json.load(open(os.path.join(SRC, fn), encoding="utf-8")):
            nom = m.get("kapazitaet_nominal_kwh")
            nutz = m.get("kapazitaet_nutzbar_kwh")
            if not nom and not nutz:
                continue
            rec = {"datei": fn[:-5]}
            for k in FIELDS:
                rec[k] = m.get(k)
            out.append(rec)
    with open(DST, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(out)} Modelle → {os.path.relpath(DST, ROOT)}")


if __name__ == "__main__":
    main()
