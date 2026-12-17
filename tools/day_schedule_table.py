#!/usr/bin/env python3
"""Stunden-Tabelle Real vs. Optimum eines Tages aus dem Live-Dashboard.

Zeigt pro Stunde: Preis, Netzbezug, Einspeisung, WP-Leistung, SOC — jeweils
real und optimal. Genau die Sicht, die am 16.12. den Ausschlag gegeben hat
(WP laeuft real 01-05 h bei 0,25 EUR/kWh, Optimum haette sie in die PV-Zeit
09-14 h gelegt). Reines Lesewerkzeug: GET /api/day-series, schreibt nichts.

Aufruf:  python3 tools/day_schedule_table.py 2026-12-16
"""
import json
import sys
import urllib.request

DASH = "http://192.168.2.144:8091"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    day = sys.argv[1]
    with urllib.request.urlopen(f"{DASH}/api/day-series?date={day}",
                                timeout=60) as r:
        s = json.loads(r.read().decode())
    s = s.get("series", s)
    res = s["res_sec"] / 60.0
    sph = int(round(60 / res))
    price, real, opt = s["price"], s["real"], s["opt"]

    def avg(x):
        v = [i for i in x if i is not None]
        return sum(v) / len(v) if v else 0.0

    print(f"Tag {day}  (Aufloesung {res:g} min, {len(price)} Slots)")
    hdr = (f"{'h':>3} {'preis':>6} | {'imp_r':>6} {'imp_o':>6} "
           f"{'exp_r':>6} {'exp_o':>6} {'hp_r':>6} {'hp_o':>6} "
           f"{'soc_r':>6} {'soc_o':>6}")
    print(hdr)
    print("-" * len(hdr))
    for h in range(24):
        sl = slice(h * sph, (h + 1) * sph)
        row = [avg(price[sl]), avg(real["imp"][sl]), avg(opt["imp"][sl]),
               avg(real["exp"][sl]), avg(opt["exp"][sl]),
               avg(real["hp"][sl]), avg(opt["hp"][sl]),
               avg(real["soc"][sl]), avg(opt["soc"][sl])]
        print(f"{h:>3} {row[0]:>6.3f} | " + " ".join(f"{v:>6.2f}" for v in row[1:]))
    k = s.get("kpi", {})
    if k:
        print(f"\nreal: {k.get('real', {})}\nopt:  {k.get('opt', {})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
