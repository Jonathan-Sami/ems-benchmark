#!/usr/bin/env python3
"""Nachtschicht: Abweichungs-Analyse Real vs. Optimum aus den Tages-Traces.

Liest /api/day-series des Live-Dashboards (nur lesend) und rechnet pro Slot
die Kosten beider Spuren: (imp - exp) * Preis, Export zur Festverguetung.
Aggregiert die Differenz (real - optimum) nach Stunden und findet die
Top-Zeitfenster, in denen Real mehr zahlt als noetig.

Aufruf: python3 scripts/nightshift_deviation_analysis.py [YYYY-MM-DD ...]
Ohne Argumente: 2026-11-28 .. 2026-12-01.
"""
import datetime as dtm
import json
import os
import sys
import urllib.request

DASH = os.environ.get("BENCH_DASH", "http://192.168.2.144:8091")
EXP_PRICE = 0.124  # Fix-Verguetung aus den Live-Optionen


def series(day):
    url = f"{DASH}/api/day-series?date={day}"
    with urllib.request.urlopen(url, timeout=60) as r:
        d = json.loads(r.read().decode())
    return d.get("series", d)


def analyse(day):
    s = series(day)
    res_min = s["res_sec"] / 60.0
    price, real, opt = s["price"], s["real"], s["opt"]
    n = len(price)
    diff_slots = []
    for i in range(n):
        c_r = real["imp"][i] * res_min / 60 * price[i] \
            - real["exp"][i] * res_min / 60 * EXP_PRICE
        c_o = opt["imp"][i] * res_min / 60 * price[i] \
            - opt["exp"][i] * res_min / 60 * EXP_PRICE
        diff_slots.append(c_r - c_o)
    # nach Stunden aggregieren (Slot-Laenge kann 5 min sein)
    slots_per_h = int(round(60 / res_min))
    hourly = [round(sum(diff_slots[h * slots_per_h:(h + 1) * slots_per_h]), 3)
              for h in range(24)]
    # Top-Abweichungs-Slots
    top = sorted(range(n), key=lambda i: -diff_slots[i])[:8]
    top_desc = []
    for i in top:
        if diff_slots[i] <= 0.001:
            break
        t0 = dtm.datetime(2000, 1, 1) + dtm.timedelta(minutes=i * res_min)
        top_desc.append({
            "zeit": t0.strftime("%H:%M"),
            "mehr_eur": round(diff_slots[i], 4),
            "preis": price[i],
            "imp_real_kw": real["imp"][i], "imp_opt_kw": opt["imp"][i],
            "hp_real_kw": real["hp"][i], "hp_opt_kw": opt["hp"][i],
            "soc_real": real["soc"][i], "soc_opt": opt["soc"][i],
        })
    return {
        "day": str(day),
        "delta_total_eur": round(sum(diff_slots), 3),
        "kpi": s["kpi"],
        "hourly_delta": hourly,
        "top_slots": top_desc,
    }


def main():
    days = sys.argv[1:] or ["2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01"]
    out = [analyse(d) for d in days]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "results", f"nightshift_deviations_{dtm.date.today()}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    for r in out:
        print(f"{r['day']}: Real-zahlt-Mehrheit {r['delta_total_eur']:+.3f} € "
              f"(KPI real {r['kpi']['real']['cost']}€ / opt {r['kpi']['opt']['cost']}€)")
        worst = sorted(enumerate(r["hourly_delta"]), key=lambda x: -x[1])[:4]
        print("   teuerste Stunden:",
              ", ".join(f"{h:02d}h {v:+.2f}€" for h, v in worst if v > 0))
    print("ERGEBNIS:", path)


if __name__ == "__main__":
    main()
