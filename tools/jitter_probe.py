#!/usr/bin/env python3
"""Misst die Lauf-zu-Lauf-Streuung des MILP bei identischen Eingaben.

Ausloeser: das Live-Add-on-Log vom 16.12. hat denselben Tag (15.12.) bei
komplett identischen Messwerten (import 20.359 / hp 9.196 / residual 0.457)
dreimal mit 6.29 / 6.31 / 6.29 EUR geloest. HiGHS laeuft mehrthreaded und mit
Zeitlimit, der gefundene Optimalzweig ist damit nicht reproduzierbar. Diese
Datei beziffert die Streuung, damit Δoptimum-Aussagen (Re-Run gegen Live) eine
Rauschgrenze haben.

Rein lesend gegen HA; schreibt nur in eine eigene SQLite-Datei im Klon.

Aufruf:  <venv-python> tools/jitter_probe.py [YYYY-MM-DD] [wiederholungen]
"""
import datetime as dtm
import json
import os
import statistics
import sys
import time
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))

TZ = ZoneInfo("Europe/Berlin")


def _token():
    if os.environ.get("SUPERVISOR_TOKEN"):
        return os.environ["SUPERVISOR_TOKEN"]
    for line in open(os.path.expanduser("~/.hermes/.env")):
        line = line.strip()
        if line.startswith("HASS_TOKEN="):
            return line.split("=", 1)[1]
    raise SystemExit("kein Token: SUPERVISOR_TOKEN oder ~/.hermes/.env")


def main():
    os.environ["BENCH_HA_URL"] = os.environ.get("BENCH_HA_URL", "http://192.168.2.144:8123")
    os.environ["SUPERVISOR_TOKEN"] = _token()
    from benchmark import daemon, store   # noqa: E402  (env muss vorher stehen)

    day_s = sys.argv[1] if len(sys.argv) > 1 else "2026-12-15"
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    day = dtm.date.fromisoformat(day_s)

    opts = daemon.run_opts(json.load(open(os.path.join(ROOT, "results", "live_options.json"))))
    con = store.store(os.path.join(HERE, "jitter.db"))
    vals = []
    for i in range(runs):
        t0 = time.time()
        r = daemon.run_one_day(con, opts, day, TZ, quiet_empty=True)
        if r is None:
            raise SystemExit(f"{day}: kein Ergebnis (Tag offen oder Daten fehlen)")
        vals.append(r.optimum_cost)
        print(f"  Lauf {i+1}: optimum={r.optimum_cost:.4f} real={r.real_cost:.4f} "
              f"q={r.quotient:.4f} relaxed={r.relaxed} ({time.time()-t0:.1f}s)", flush=True)

    span = max(vals) - min(vals)
    mean = statistics.mean(vals)
    print(f"\n{day_s}: {len(vals)} Laeufe, Optima {min(vals):.4f}-{max(vals):.4f} EUR")
    print(f"Spanne {span:.4f} EUR ({100*span/mean:.2f} % vom Mittel {mean:.4f}), "
          f"sigma={statistics.pstdev(vals):.4f}")
    print(f"Real ist bei allen Laeufen identisch (reine Messgroesse); die Spanne "
          f"ist reine Loeser-Streuung und damit die Rauschgrenze fuer Δoptimum.")


if __name__ == "__main__":
    main()
