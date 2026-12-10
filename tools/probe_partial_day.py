#!/usr/bin/env python3
"""Nachtschicht-Beweis: ein halber Tag besteht das Qualitaets-Gate.

ha.resample() traegt den letzten Messwert bis zum Tagesende fort (hold_last).
Das ist richtig, wenn der Tag fertig ist — aber ein Tag, der VOR Mitternacht
ausgewertet wird, bekommt damit eine vollstaendig gefuellte Kurve, und die
Abdeckung bleibt ~1,0: das Gate merkt den Unterschied nicht. Dieses Skript
rechnet den HEUTIGEN (offenen) Tag ueber denselben Code-Pfad wie das Add-on
und zeigt, dass Gate und Kennzahlen ihn durchlassen.

Nur lesend; schreibt keine Live-Systeme an.
Aufruf: <venv-python> tools/probe_partial_day.py [YYYY-MM-DD]
"""
import datetime as dtm
import json
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def token():
    for line in open(os.path.expanduser("~/.hermes/.env")):
        if line.strip().startswith("HASS_TOKEN="):
            return line.strip().split("=", 1)[1]
    raise SystemExit("kein HASS_TOKEN in ~/.hermes/.env")


def main():
    ha_url = "http://192.168.2.144:8123"
    os.environ["BENCH_HA_URL"] = ha_url          # muss VOR dem Import stehen
    os.environ["SUPERVISOR_TOKEN"] = token()
    sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))
    from benchmark import ha, quality, daemon    # noqa: E402

    tz = ZoneInfo("Europe/Berlin")
    o = daemon.run_opts(json.load(open(os.path.join(ROOT, "results",
                                                    "live_options.json"))))
    res_sec = o["resolution_sec"]
    n = 24 * 3600 // res_sec
    dt_h = res_sec / 3600.0
    day = (dtm.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1
           else dtm.datetime.now(tz).date())
    now = dtm.datetime.now(tz)
    midnight = dtm.datetime.combine(day, dtm.time(), tzinfo=tz)
    start = midnight.astimezone(dtm.timezone.utc)
    end = (midnight + dtm.timedelta(days=1)).astimezone(dtm.timezone.utc)

    ents = [v for v in o["entities"].values() if v]
    units = ha.fetch_units(ha_url, token(), ents)
    hist = ha.fetch_history(ha_url, token(), set(ents), start, end)
    last = max((p[0] for pts in hist.values() for p in pts), default=None)
    tr = ha.build_day_traces(hist, o["entities"], start, n, dt_h, units)

    if o["price_exp_fixed"]:
        tr["price_exp"] = np.full(n, float(o["price_exp_fixed"]))

    batt_net_kwh = 0.0
    soc_tr = tr.get("soc")
    if soc_tr is not None and np.any(np.isfinite(soc_tr)):
        f01 = np.clip(soc_tr[np.isfinite(soc_tr)] / 100.0, 0.0, 1.0)
        d_soc = float(f01[-1] - f01[0])
        cap = float(o["battery"]["capacity_kwh"])
        eta = float(o["battery"].get("eta", 1.0)) or 1.0
        batt_net_kwh = d_soc * cap / eta if d_soc > 0 else d_soc * cap * eta

    ok, flags = quality.quality_check(tr, dt_h, min_coverage=o["min_coverage"],
                                      batt_net_kwh=batt_net_kwh)

    real_slots = sum(1 for i in range(n)
                     if start + dtm.timedelta(hours=dt_h * i) < now.astimezone(
                         dtm.timezone.utc))
    erfunden = n - real_slots
    print(f"Tag {day}  |  jetzt {now.strftime('%H:%M')} Uhr  |  "
          f"letzte echte Messung: "
          f"{last.astimezone(tz).strftime('%H:%M') if last is not None else '—'}")
    print(f"  Slots {n} x {res_sec} s  |  echte Slots {real_slots}  |  "
          f"von hold_last erfundene Slots {erfunden} "
          f"({100 * erfunden / n:.0f} % des Tages)")
    print(f"  quality_check ok = {ok}   (min_coverage {o['min_coverage']})")
    print("  flags:", json.dumps(flags, ensure_ascii=False))
    print(f"  -> Import {flags['import_kwh']} kWh, WP {flags['hp_kwh']} kWh, "
          f"Abdeckung {flags['coverage']} fuer einen Tag, der noch laeuft")
    if ok:
        print("  BEFUND: offener Tag besteht das Gate. ha.resample hold_last "
              "fuellt die Zukunft, nan_mask bleibt leer, coverage ~1,0.")
    else:
        print("  kein Befund: Gate hat abgelehnt.")


if __name__ == "__main__":
    main()
