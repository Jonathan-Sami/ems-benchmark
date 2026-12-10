#!/usr/bin/env python3
"""Nachtschicht: unabhängige Gegenrechnung der Benchmark-Tage aus InfluxDB.

Der Benchmark zieht seine Spuren über die HA-History-API aus den E3DC-Sensoren
`sensor.s10_451517000332_*`. Diese Rechnung zieht dieselbe Anlage über
InfluxDB aus der ZWEITEN Messreihe — `technikraum_e3_dc_s10_e_aio_*` und
`luxtronik_0_00_*` (Messung heisst nach der Einheit, entity_id ohne
`sensor.`-Präfix). Zwei unabhängige Wege, dieselbe Physik: weichen die Tages-
kWh voneinander ab, liegt es an der Datenaufnahme, nicht am Optimierer.

Verglichen wird mit den quality_flags, die das Live-Add-on selbst geloggt hat.

Nur lesend. Aufruf: python3 tools/influx_crosscheck.py [YYYY-MM-DD ...]
"""
import base64
import datetime as dtm
import json
import re
import sys
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

INFLUX = "http://192.168.2.144:8086/query"
TZ = ZoneInfo("Europe/Berlin")

# zweite Messreihe: entity_id in Influx OHNE "sensor."-Präfix, Messung = Einheit
ENT = {
    "grid": ("W", "technikraum_e3_dc_s10_e_aio_netzleistung"),
    "home": ("W", "technikraum_e3_dc_s10_e_aio_hausleistung"),
    "pv": ("W", "technikraum_e3_dc_s10_e_aio_pv_leistung"),
    "batt": ("W", "technikraum_e3_dc_s10_e_aio_akku_leistung"),
    "hp": ("W", "luxtronik_0_00_current_power_consumption"),
}

# quality_flags aus dem Live-Add-on-Log (10.12. ausgelesen)
LIVE = {
    "2026-12-05": {"import_kwh": 39.134, "export_kwh": 0.086, "hp_kwh": 33.619,
                   "batt_net_kwh": 0.202, "real_cost": 18.1527, "optimum_cost": 17.2438},
    "2026-12-06": {"import_kwh": 36.055, "export_kwh": 0.017, "hp_kwh": 20.071,
                   "batt_net_kwh": -0.182, "real_cost": 16.3296, "optimum_cost": 15.2982},
    "2026-12-07": {"import_kwh": 27.433, "export_kwh": 0.029, "hp_kwh": 19.129,
                   "batt_net_kwh": 0.0, "real_cost": 13.4515, "optimum_cost": 11.646},
    "2026-12-08": {"import_kwh": 30.944, "export_kwh": 0.151, "hp_kwh": 17.678,
                   "batt_net_kwh": 3.688, "real_cost": 12.364, "optimum_cost": 11.121},
    "2026-12-09": {"import_kwh": 18.807, "export_kwh": 0.614, "hp_kwh": 11.362,
                   "batt_net_kwh": -1.277, "real_cost": 6.761, "optimum_cost": 5.772},
}


def influx_password():
    txt = open("/home/kai/nightshift/ha-live/configuration.yaml").read()
    m = re.search(r"^influxdb:\s*\n(?:^[ \t].*\n)*?^[ \t]+password:[ \t]*(\S+)",
                  txt, re.M)
    if not m:
        raise SystemExit("kein Influx-Passwort in configuration.yaml gefunden")
    return m.group(1).strip().strip('"').strip("'")


AUTH = "Basic " + base64.b64encode(
    f"ha_influxdb:{influx_password()}".encode()).decode()


def q(statement):
    url = INFLUX + "?" + urllib.parse.urlencode({"db": "home_assistant",
                                                 "q": statement})
    req = urllib.request.Request(url, headers={"Authorization": AUTH})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode())["results"][0]
    if "error" in res:
        raise SystemExit(f"influx: {res['error']}")
    return res


def minutes(meas, entity, lo, hi):
    """{Minute: kW} auf vollem Tagesraster.

    Influx schreibt nur bei Zustandswechsel — eine Minute ohne Punkt heisst
    "Wert unveraendert", nicht "Wert 0". Also vorwaerts fuellen (hold_last,
    dieselbe Annahme wie der Benchmark) und erst ab der ersten Messung.
    Minuten vor der ersten Messung bleiben None und zaehlen als Luecke.
    """
    stmt = (f'SELECT mean("value") AS v FROM "{meas}" WHERE "entity_id" = '
            f"\'{entity}\' AND time >= '{lo}' AND time < '{hi}' "
            f"GROUP BY time(1m) fill(none)")
    res = q(stmt)
    grid = [None] * 1440
    if not res.get("series"):
        return grid
    s = res["series"][0]
    vi = s["columns"].index("v")
    base = dtm.datetime.strptime(lo, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=dtm.timezone.utc)
    for row in s["values"]:
        if row[vi] is None:
            continue
        t = dtm.datetime.strptime(row[0][:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=dtm.timezone.utc)
        i = int((t - base).total_seconds() // 60)
        if 0 <= i < 1440:
            grid[i] = row[vi] / 1000.0               # W -> kW
    last = None
    for i in range(1440):
        if grid[i] is None:
            grid[i] = last
        else:
            last = grid[i]
    return grid


def day_bounds(day):
    a = dtm.datetime.combine(day, dtm.time(), TZ)
    f = lambda t: t.astimezone(dtm.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f(a), f(a + dtm.timedelta(days=1))


def energy(day):
    lo, hi = day_bounds(day)
    tr = {k: minutes(m, e, lo, hi) for k, (m, e) in ENT.items()}
    imp = exp = home = hp = pv = batt = 0.0
    luecken = {k: 0 for k in ENT}
    mins = 0
    for i in range(1440):
        v = {}
        for k, series in tr.items():
            v[k] = series[i]
            if series[i] is None:
                luecken[k] += 1
        if v["grid"] is None and v["home"] is None:
            continue
        mins += 1
        g = v["grid"] or 0.0
        imp += max(g, 0) / 60.0
        exp += max(-g, 0) / 60.0
        home += (v["home"] or 0) / 60.0
        hp += (v["hp"] or 0) / 60.0
        pv += (v["pv"] or 0) / 60.0
        batt += (v["batt"] or 0) / 60.0
    return {"tag": str(day), "minuten": mins,
            "import_kwh": round(imp, 3), "export_kwh": round(exp, 3),
            "home_kwh": round(home, 3), "hp_kwh": round(hp, 3),
            "pv_kwh": round(pv, 3), "akku_kwh_vorzeichenroh": round(batt, 3),
            "luecken_min": luecken}


days = ([dtm.date.fromisoformat(a) for a in sys.argv[1:]]
        or [dtm.date(2026, 12, d) for d in range(5, 10)])

out = []
for d in days:
    e = energy(d)
    lv = LIVE.get(str(d), {})
    row = dict(e)
    for k in ("import_kwh", "export_kwh", "hp_kwh"):
        if k in lv:
            row[f"delta_{k}"] = round(e[k] - lv[k], 3)
            row[f"delta_{k}_prozent"] = round(
                100 * (e[k] - lv[k]) / lv[k], 1) if lv[k] else None
    out.append(row)
    print(json.dumps(row, ensure_ascii=False))

path = ("/home/kai/nightshift/ems-benchmark/results/"
        f"influx_crosscheck_{dtm.date.today()}.json")
with open(path, "w") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print("ERGEBNIS:", path)
