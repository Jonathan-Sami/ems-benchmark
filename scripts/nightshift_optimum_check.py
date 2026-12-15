#!/usr/bin/env python3
"""Nachtschicht: unabhängiger Re-Run des MILP-Orakels über reale HA-Tage.

Nutzt denselben Code-Pfad wie das Live-Add-on (daemon.run_one_day), aber
direkt gegen die LAN-API statt des Supervisor-Proxys. Die Live-Ergebnisse
kommen vom Dashboard des laufenden Add-ons (/api/days); verglichen wird pro
Tag optimum_cost / real_cost / quotient.

Nur Lesend: HA-History-API + Dashboard-GETs, schreibt ausschliesslich in
den nightshift-Klon. Kein Push, kein Zurückschreiben an Live-Systeme.

Aufruf:  <venv>/bin/python scripts/nightshift_optimum_check.py [YYYY-MM-DD ...]
Ohne Argumente: die letzten 5 Kalendertage (ohne heute).
"""
import datetime as dtm
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))

HA_LAN = os.environ.get("BENCH_HA_URL", "http://192.168.2.144:8123")
DASH = os.environ.get("BENCH_DASH", "http://192.168.2.144:8091")
TZ = ZoneInfo("Europe/Berlin")


def _token():
    if os.environ.get("SUPERVISOR_TOKEN"):
        return os.environ["SUPERVISOR_TOKEN"]
    for line in open(os.path.expanduser("~/.hermes/.env")):
        line = line.strip()
        if line.startswith("HASS_TOKEN="):
            return line.split("=", 1)[1]
    raise SystemExit("kein Token: SUPERVISOR_TOKEN oder ~/.hermes/.env")


def _get(url):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {_token()}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def _settings():
    """Live-Optionen: Dateien-Snapshot (Supervisor options.json, seit v0.7 gibt
    es kein Dashboard-/api/settings mehr), sonst Dashboard-GET.

    FALLSTRICK: der Snapshot wird nicht automatisch frisch geholt. Ein alter
    Snapshot vergleicht ein anderes Modell gegeneinander und sieht nach
    Solver-Abweichung aus, die keine ist (real 15.12.: Snapshot vom 02.12.
    ohne Kennfeld -> Δoptimum -0.053 € gegen einen Live-Lauf mit Kennfeld).
    Frisch halten:
      ssh hassio@192.168.2.144 'sudo docker exec app_local_ems-benchmark \
          cat /data/options.json' > results/live_options.json
    """
    opts_file = os.environ.get("BENCH_OPTS_FILE",
                               os.path.join(ROOT, "results", "live_options.json"))
    if os.path.exists(opts_file):
        age_h = (time.time() - os.path.getmtime(opts_file)) / 3600.0
        with open(opts_file) as f:
            data = json.load(f)
        wp = data.get("Wärmepumpe") or data.get("Waermepumpe") or {}
        kf = wp.get("WP-Modell (Kennfeld)") or wp.get("Kennfeld-Modell (optional)") or "keins"
        print(f"Optionen: Snapshot {opts_file} ({age_h:.0f} h alt) — WP-Kennfeld: {kf}")
        if age_h > 48:
            print("  WARNUNG: Snapshot aelter als 2 Tage. Vor dem Vergleich "
                  "frisch holen (Kommentar in _settings), sonst wird ein "
                  "veraltetes Modell verglichen.")
        return data
    return _get(f"{DASH}/api/settings")["settings"]


def main():
    os.environ["BENCH_HA_URL"] = HA_LAN
    os.environ["SUPERVISOR_TOKEN"] = _token()
    from benchmark import daemon, store  # noqa: E402  (env muss vorher stehen)

    settings = _settings()
    live = {d["d"]: d for d in _get(f"{DASH}/api/days")["days"]}
    opts = daemon.run_opts(settings)
    print(f"Klon-Modellversion: {daemon.BENCHMARK_VERSION}  "
          f"(Live-Version pro Tag steht in bench.db der Add-on-Instanz, nicht im Dashboard)")
    print("Re-Run-Setup:", json.dumps({
        "resolution_sec": opts["resolution_sec"],
        "battery": opts["battery"],
        "hp": opts["hp"], "wallbox": opts["wallbox"],
        "kappa": opts["kappa"],
        "price_exp_fixed": opts["price_exp_fixed"],
        "price_imp_sensor": opts["entities"]["price_imp"],
    }, ensure_ascii=False))

    if len(sys.argv) > 1:
        days = [dtm.date.fromisoformat(a) for a in sys.argv[1:]]
    else:
        today = dtm.datetime.now(TZ).date()
        days = [today - dtm.timedelta(days=i) for i in range(5, 0, -1)]
        days = [d for d in days if d < today]

    con = store.store(os.path.join(ROOT, "results", "nightshift_check.db"))
    rows = []
    for day in days:
        print(f"--- {day} ---", flush=True)
        res = daemon.run_one_day(con, opts, day, TZ)
        key = day.isoformat()
        lv = live.get(key)
        if res is None:
            rows.append({"day": key, "rerun": None, "live": lv})
            continue
        rows.append({
            "day": key,
            "rerun": {"optimum": round(res.optimum_cost, 4),
                      "real": round(res.real_cost, 4),
                      "q": round(res.quotient, 4),
                      "throughput": round(res.battery_throughput_kwh, 3),
                      "relaxed": getattr(res, "relaxed", None)},
            "live": ({"optimum": lv["o"], "real": lv["r"], "q": lv["q"],
                      "throughput": lv["th"]} if lv else None),
        })
        if lv:
            dq = res.quotient - lv["q"]
            do = res.optimum_cost - lv["o"]
            print(f"    Δq={dq:+.4f}  Δoptimum={do:+.4f}€", flush=True)

    out = os.path.join(ROOT, "results",
                       f"nightshift_optimum_check_{dtm.date.today()}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump({"generated": dtm.datetime.now(TZ).isoformat(),
                   "ha": HA_LAN, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("ERGEBNIS:", out)


if __name__ == "__main__":
    main()
