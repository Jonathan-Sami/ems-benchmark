"""Tests auf die Dashboard-Zeitserien: benchmark.series (build_series).

series.py liefert dem Web-Board Real-Verlauf gegen Optimum-Plan. Nichts davon
geht in das MILP ein, aber alles davon sieht Jonathan als Zahl auf dem Screen:
Speicherleistung, Ladezustand, Autarkie, Eigenverbrauch, Kosten. Und die
Speicherleistung wird hier aus der Bilanz REKONSTRUIERT (es gibt keinen Sensor
dafür) — ein Vorzeichenfehler hier zeigt sich als "Speicher lädt beim Entladen".

Getestet werden die Rechenpfade:
  Bilanz-Zerlegung  — net = imp + pv - base - hp - wb - exp, bc/bd-Split
  SOC-Rekonstruktion — Start 5 %, eta asymmetrisch, Beschneidung 0..100
  SOC aus Sensor     — NaN -> 50, all-NaN -> Rekonstruktion
  Downsampling       — 5-Minuten-Mittel, Zeitachse, Rest-Abschneidung
  KPI                — Autarkie, Eigenverbrauch, Division-durch-Null-Grenzen
  Optimum-Seite      — E -> SOC in %, pv/base identisch zu Real
  Robustheit         — capacity 0/None, eta 0, NaN in den Spuren, Rundung

Aufruf:  <venv-python> tests/series_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import datetime as dtm
import json
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import series
from benchmark.model import DayData, DayResult

N = 24
DT = 1.0                      # Stunden-Raster
RES = 3600                    # Aufnahme-Sekunden der Stunden-Szenarien
DAY = dtm.date(2026, 12, 8)
fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def arr(v, n=N):
    return np.full(n, float(v)) if np.isscalar(v) else np.asarray(v, dtype=float)


def mk_tr(imp=0.0, pv=0.0, base=0.0, hp=0.0, wb=0.0, exp=0.0,
          price=0.3, soc=None, n=N):
    """Spuren, wie ha.build_day_traces sie liefert (soc optional)."""
    tr = {"imp": arr(imp, n), "pv": arr(pv, n), "base_load": arr(base, n),
          "hp": arr(hp, n), "wb": arr(wb, n), "exp": arr(exp, n),
          "price_imp": arr(price, n)}
    if soc is not None:
        tr["soc"] = arr(soc, n) if np.isscalar(soc) else np.asarray(soc, float)
    return tr


def mk_dd(tr, dt_h=DT):
    """Echte DayData, damit build_series an den echten Feldern prüft."""
    return DayData(pv=tr["pv"], base_load=tr["base_load"],
                   price_imp=tr["price_imp"], price_exp=tr["price_imp"],
                   hp_energy_kwh=float(np.sum(tr["hp"]) * dt_h),
                   wb_energy_kwh=float(np.sum(tr["wb"]) * dt_h),
                   wb_window=np.ones(len(tr["pv"]), dtype=bool),
                   grid_import=tr["imp"], grid_export=tr["exp"], dt_h=dt_h)


def mk_plan(n=N, **kw):
    """Optimum-Plan mit den Schlusseln, die series.py anfasst."""
    plan = {k: arr(v, n) for k, v in kw.items()}
    for k, v in (("E", 5.0), ("h", 0.0), ("w", 0.0), ("c", 0.0),
                 ("d", 0.0), ("g", 0.0), ("e", 0.0)):
        plan.setdefault(k, arr(v, n))
    return plan


def mk_result(plan=None, optimum_cost=1.0, real_cost=2.0):
    return DayResult(optimum_cost=optimum_cost, real_cost=real_cost,
                     quotient=optimum_cost / real_cost if real_cost else float("nan"),
                     battery_throughput_kwh=0.0, solver_status="ok",
                     relaxed=False, optimum_plan=plan or mk_plan())


def opts(cap=10.0, eta=1.0):
    return {"battery": {"capacity_kwh": cap, "eta": eta}}


def run(tr, dd=None, result=None, o=None, res_sec=RES, day=DAY):
    n = len(tr["pv"])
    return series.build_series(day, res_sec, tr, dd or mk_dd(tr),
                               result or mk_result(plan=mk_plan(n)), o or opts())


def close(a, b, tol=1e-9):
    return abs(float(a) - float(b)) <= tol


def json_ok(payload):
    """Dashboard-JSON darf keine numpy-Typen enthalten (json.dumps wirft sonst)."""
    try:
        json.dumps(payload)
        return True
    except TypeError as exc:
        print(f"    json.dumps: {exc}")
        return False


# ------------------------------------------------------- Bilanz-Zerlegung

print("--- Speicherleistung aus der Leistungsbilanz ---")

# Netzbezug 2 kW, PV 1 kW, Haus 1 kW, WP 1 kW -> 1 kW ueberschuss -> laden
tr = mk_tr(imp=2.0, pv=1.0, base=1.0, hp=1.0)
s = run(tr)
check("S1 Ueberschuss -> bc = imp+pv-base-hp-wb-exp = 1.0",
      all(close(x, 1.0) for x in s["real"]["bc"]), str(s["real"]["bc"][:3]))
check("S2 kein Entladen, wenn die Bilanz positiv ist",
      all(close(x, 0.0) for x in s["real"]["bd"]), str(s["real"]["bd"][:3]))

# PV-Ueberschuss ohne Netzbezug muss ebenfalls als Laden erscheinen
tr = mk_tr(imp=0.0, pv=3.0, base=1.0, hp=1.0)
s = run(tr)
check("S3 PV-Ueberschuss laedt den Speicher (net = +1.0)",
      all(close(x, 1.0) for x in s["real"]["bc"]), str(s["real"]["bc"][:2]))

# Defizit -> Entladen
tr = mk_tr(imp=0.0, pv=0.0, base=2.0)
s = run(tr)
check("S4 Defizit -> bd = 2.0, bc = 0",
      all(close(x, 2.0) for x in s["real"]["bd"])
      and all(close(x, 0.0) for x in s["real"]["bc"]),
      f"bd={s['real']['bd'][:2]}")

# Vorzeichenwechsel ueber den Tag, plus Nullstelle
tr = mk_tr()
tr["imp"] = np.array([2.0, 0.0, 2.0] + [0.0] * (N - 3))
tr["base_load"] = np.array([1.0, 2.0, 2.0] + [0.0] * (N - 3))   # net: +1, -2, 0
s = run(tr)
check("S5 Wechsel der Bilanz: bc folgt nur den positiven Slots",
      close(s["real"]["bc"][0], 1.0) and close(s["real"]["bc"][1], 0.0)
      and close(s["real"]["bc"][2], 0.0), str(s["real"]["bc"][:3]))
check("S6 bd folgt nur den negativen Slots",
      close(s["real"]["bd"][0], 0.0) and close(s["real"]["bd"][1], 2.0)
      and close(s["real"]["bd"][2], 0.0), str(s["real"]["bd"][:3]))
check("S7 bc und bd nie gleichzeitig > 0 (kein Phantom-Wirkbetrieb)",
      all(close(a * b, 0.0) for a, b in zip(s["real"]["bc"], s["real"]["bd"])))
check("S8 ausgeglichene Bilanz ergibt exakt 0 (kein -0.0-Rest)",
      close(s["real"]["bc"][2], 0.0) and close(s["real"]["bd"][2], 0.0))

# Energieerhaltung: Summe(bc - bd) * dt == Summe(net) * dt
tr = mk_tr(imp=1.5, pv=0.5, base=1.0, hp=0.25)
s = run(tr)
net_sum = float(np.sum(tr["imp"] + tr["pv"] - tr["base_load"] - tr["hp"]
                       - tr["wb"] - tr["exp"]) * DT)
bc_sum = float(np.sum(s["real"]["bc"]) * DT) - float(np.sum(s["real"]["bd"]) * DT)
check("S9 Netto-Speicherenergie = Bilanzsumme (Energieerhaltung)",
      close(bc_sum, net_sum, 1e-6), f"{bc_sum} vs {net_sum}")

# Einspeisung darf nicht als Laden erscheinen
tr = mk_tr(imp=0.0, pv=4.0, base=1.0, exp=3.0)
s = run(tr)
check("S10 Einspeisung ist kein Speicher-Laden (net = 0)",
      all(close(x, 0.0) for x in s["real"]["bc"]), str(s["real"]["bc"][:2]))

# ------------------------------------------------------- SOC-Rekonstruktion

print("--- Ladezustand rekonstruiert (kein SOC-Sensor) ---")

# cap 10 kWh, eta 1.0, dt 1 h: 0.2 kW -> 0.2/10 = 2 % pro Stunde
tr = mk_tr(imp=1.0, base=0.8)                          # net = +0.2
s = run(tr)
check("S11 SOC startet bei 50 % plus erster Stunde (52 %)",
      close(s["real"]["soc"][0], 52.0), str(s["real"]["soc"][0]))
check("S12 SOC nach 24 h konstantem Laden = 50 + 24*2 = 98 %",
      close(s["real"]["soc"][-1], 98.0), str(s["real"]["soc"][-1]))
check("S13 SOC-Kurve steigt gleichmaessig (2 %-Schritte)",
      all(close(s["real"]["soc"][i] - s["real"]["soc"][i - 1], 2.0)
          for i in range(1, N)), str(s["real"]["soc"][:4]))

# eta asymmetrisch: Laden mit eta, Entladen durch eta geteilt
tr = mk_tr(imp=1.0, base=0.8)
s = run(tr, o=opts(cap=10.0, eta=0.9))
check("S14 eta 0.9: Laden bringt 0.2*0.9/10 = 1.8 % (SOC 51.8)",
      close(s["real"]["soc"][0], 51.8, 1e-6), str(s["real"]["soc"][0]))
tr_d = mk_tr(base=0.2)                                  # net = -0.2 -> Entladen
s_d = run(tr_d, o=opts(cap=10.0, eta=0.9))
check("S15 eta 0.9: Entladen kostet 0.2/0.9/10 = 2.222 % (SOC 47.778)",
      close(s_d["real"]["soc"][0], 47.778, 1e-3), str(s_d["real"]["soc"][0]))
check("S16 Verlust asymmetrisch: Entladen zieht staerker als Laden bringt",
      abs(s_d["real"]["soc"][0] - 50.0) > abs(s["real"]["soc"][0] - 50.0),
      f"-{50 - s_d['real']['soc'][0]:.3f} vs +{s['real']['soc'][0] - 50:.3f}")

# Beschneidung nach oben
tr = mk_tr(imp=2.0, base=1.0)                          # net = +1.0 -> 10 %/h
s = run(tr)
check("S17 SOC bei 100 % beschneidet (Slot 4 = voll, Slot 5 bleibt voll)",
      close(s["real"]["soc"][3], 90.0) and close(s["real"]["soc"][4], 100.0)
      and close(s["real"]["soc"][5], 100.0), str(s["real"]["soc"][:6]))
check("S18 SOC uebersteigt nie 100", max(s["real"]["soc"]) <= 100.0,
      str(max(s["real"]["soc"])))

# Beschneidung nach unten
tr = mk_tr(base=1.0)                                   # net = -1.0
s = run(tr)
check("S19 SOC bei 0 % beschneidet (Slot 4 = leer, Slot 5 bleibt leer)",
      close(s["real"]["soc"][3], 10.0) and close(s["real"]["soc"][4], 0.0)
      and close(s["real"]["soc"][5], 0.0), str(s["real"]["soc"][:6]))
check("S20 SOC unterhalb 0 gibt es nicht", min(s["real"]["soc"]) >= 0.0,
      str(min(s["real"]["soc"])))

# ------------------------------------------------------- SOC aus Sensor

print("--- Ladezustand aus Sensor ---")

tr = mk_tr(imp=1.0, base=0.8, soc=62.0)
s = run(tr)
check("S21 Sensor-SOC wird unveraendert genommen (kein cumsum)",
      all(close(x, 62.0) for x in s["real"]["soc"]), str(s["real"]["soc"][:2]))

soc = np.full(N, 62.0)
soc[3] = np.nan
tr = mk_tr(imp=1.0, base=0.8, soc=soc)
s = run(tr)
check("S22 Sensor-Luecke wird auf 50 % gesetzt, Rest bleibt",
      close(s["real"]["soc"][3], 50.0) and close(s["real"]["soc"][0], 62.0),
      str(s["real"]["soc"][3]))

tr = mk_tr(imp=1.0, base=0.8, soc=np.full(N, np.nan))
s = run(tr)
check("S23 nur NaN-Sensor: Rekonstruktion ab 50 % statt flacher 50er-Linie",
      close(s["real"]["soc"][0], 52.0) and close(s["real"]["soc"][-1], 98.0),
      str(s["real"]["soc"][:2]))

# ------------------------------------------------------- Downsampling

print("--- Downsampling auf 5-Minuten-Anzeige ---")

n60 = 120                                              # 2 h in Minuten-Schritten
dt60 = 1.0 / 60.0
tr60 = mk_tr(n=n60)
tr60["base_load"] = np.array([1.0] * 60 + [3.0] * 60)
tr60["imp"] = tr60["base_load"].copy()                 # Bilanz 0 -> kein Speicher
dd60 = mk_dd(tr60, dt_h=dt60)
s60 = run(tr60, dd=dd60, res_sec=60)
check("S24 120 Minuten-Slots -> 24 Anzeigepunkte (step 5)",
      len(s60["t"]) == 24 and len(s60["real"]["base"]) == 24,
      f"t={len(s60['t'])} base={len(s60['real']['base'])}")
check("S25 Zeitachse in Minuten mit 5-Minuten-Schritten",
      s60["t"][:3] == [0, 5, 10] and s60["t"][-1] == 115, str(s60["t"][:4]))
check("S26 gemeldete Aufloesung = 60 s * 5 = 300 s", s60["res_sec"] == 300,
      str(s60["res_sec"]))
check("S27 Blockmittel: erste Stunde 1.0, zweite Stunde 3.0",
      all(close(x, 1.0) for x in s60["real"]["base"][:12])
      and all(close(x, 3.0) for x in s60["real"]["base"][12:]),
      str(s60["real"]["base"][10:14]))
check("S28 Mittelwert erhaelt die Energie (Summe*dt unveraendert)",
      close(float(np.sum(s60["real"]["base"])) * 5 / 60.0,
            float(np.sum(tr60["base_load"])) * dt60, 1e-6),
      f"{float(np.sum(s60['real']['base'])) * 5 / 60.0:.4f}")

# Stufenwechsel mitten im Anzeigeblock -> gemittelter Block
tr60b = mk_tr(n=60)
tr60b["base_load"] = np.array([1.0] * 28 + [2.0] * 32)
sb = run(tr60b, dd=mk_dd(tr60b, dt_h=dt60), res_sec=60)
check("S29 Stufe nach 28 min: Block 5 = (1+1+1+2+2)/5 = 1.4",
      close(sb["real"]["base"][5], 1.4, 1e-6), str(sb["real"]["base"][5]))
check("S29b Blocks vor der Stufe bleiben 1.0, danach 2.0",
      close(sb["real"]["base"][4], 1.0) and close(sb["real"]["base"][6], 2.0),
      f"{sb['real']['base'][4]}/{sb['real']['base'][6]}")

# n nicht teilbar durch step: Rest faellt weg
tr60c = mk_tr(n=123, base=1.0, imp=1.0)
sc = run(tr60c, dd=mk_dd(tr60c, dt_h=dt60), res_sec=60)
check("S30 Rest-Slots (123 % 5 = 3) werden abgeschnitten, 24 Punkte",
      len(sc["real"]["base"]) == 24, str(len(sc["real"]["base"])))

# Stunden-Raster: step bleibt 1, nichts wird gemittelt
s_h = run(mk_tr(imp=1.0, base=1.0))
check("S31 Stunden-Daten: step 1, alle 24 Punkte bleiben, res_sec 3600",
      len(s_h["t"]) == 24 and s_h["res_sec"] == 3600, str(s_h["res_sec"]))

# ------------------------------------------------------- KPI

print("--- Kennzahlen Autarkie / Eigenverbrauch / Kosten ---")

# Verbrauch base 1 kW + hp 0.5 kW ueber 24 h = 36 kWh, PV 0.5 kW = 12 kWh
# Import 1 kW = 24 kWh, Einspeisung 0.5 kW = 12 kWh
tr = mk_tr(imp=1.0, pv=0.5, base=1.0, hp=0.5, exp=0.5)
res = mk_result(optimum_cost=4.0, real_cost=6.0)
s = run(tr, result=res)
k = s["kpi"]["real"]
check("S32 Verbrauch = (base+hp+wb)*24 = 36 kWh", close(k["consum_kwh"], 36.0),
      str(k["consum_kwh"]))
check("S33 PV-Ertrag = 12 kWh", close(k["pv_kwh"], 12.0), str(k["pv_kwh"]))
check("S34 Import 24 kWh, Einspeisung 12 kWh",
      close(k["imp_kwh"], 24.0) and close(k["exp_kwh"], 12.0),
      f"{k['imp_kwh']}/{k['exp_kwh']}")
check("S35 Autarkie = 100*(1-24/36) = 33.3 %", close(k["autarky"], 33.3, 1e-9),
      str(k["autarky"]))
check("S36 Eigenverbrauch = 100*(1-12/12) = 0 %", close(k["eigen"], 0.0),
      str(k["eigen"]))
check("S37 Real-Kosten kommen aus result.real_cost", close(k["cost"], 6.0),
      str(k["cost"]))
ko = s["kpi"]["opt"]
check("S38 Optimum-KPI nimmt den Plan (g/e) und optimum_cost",
      close(ko["cost"], 4.0), str(ko["cost"]))

# Optimum-Plan mit 0 Import -> Autarkie 100
plan = mk_plan(g=0.0, e=0.0)
s = run(tr, result=mk_result(plan=plan, optimum_cost=4.0, real_cost=6.0))
check("S39 Optimum ohne Netzbezug = Autarkie 100 %",
      close(s["kpi"]["opt"]["autarky"], 100.0), str(s["kpi"]["opt"]["autarky"]))

# Grenzen: Division durch Null -> None statt crash/inf
tr_null = mk_tr(imp=0.0, pv=0.0, base=0.0, hp=0.0, exp=0.0)
s_null = run(tr_null)
kn = s_null["kpi"]["real"]
check("S40 kein Verbrauch -> autarky None (kein ZeroDivision)",
      kn["autarky"] is None and close(kn["consum_kwh"], 0.0), str(kn["autarky"]))
check("S41 keine PV -> eigen None", kn["eigen"] is None, str(kn["eigen"]))

tr_pv_only = mk_tr(imp=0.0, pv=2.0, base=2.0)
s_pv = run(tr_pv_only)
check("S42 ohne Verbrauchsmix: autarky 100 bei imp 0",
      close(s_pv["kpi"]["real"]["autarky"], 100.0),
      str(s_pv["kpi"]["real"]["autarky"]))

# ------------------------------------------------------- Optimum-Seite

print("--- Optimum-Plan im Diagramm ---")

plan = mk_plan(E=np.array([5.0, 10.0, 20.0] + [0.0] * (N - 3)),
               h=0.5, w=1.0, c=0.3, d=0.1, g=2.0, e=0.4)
tr = mk_tr(imp=1.0, pv=0.5, base=1.0, hp=0.5)
s = run(tr, result=mk_result(plan=plan))
check("S43 Plan-SOC = E/cap*100 (5 kWh von 10 = 50 %)",
      close(s["opt"]["soc"][0], 50.0) and close(s["opt"]["soc"][1], 100.0),
      str(s["opt"]["soc"][:3]))
check("S44 Plan-SOC bei 100 % beschneidet (20 kWh > cap)",
      close(s["opt"]["soc"][2], 100.0), str(s["opt"]["soc"][2]))
check("S45 Optimum zeigt reale PV und Grundlast (identische Listen)",
      s["opt"]["pv"] == s["real"]["pv"]
      and s["opt"]["base"] == s["real"]["base"])
check("S46 Optimum-Laden/-Entladen aus Plan c/d, nicht aus der Bilanz",
      all(close(x, 0.3) for x in s["opt"]["bc"])
      and all(close(x, 0.1) for x in s["opt"]["bd"]),
      f"{s['opt']['bc'][0]}/{s['opt']['bd'][0]}")
check("S47 Optimum-Import/-Einspeisung aus Plan g/e",
      all(close(x, 2.0) for x in s["opt"]["imp"])
      and all(close(x, 0.4) for x in s["opt"]["exp"]))
check("S48 Preisachse kommt aus price_imp",
      all(close(x, 0.3) for x in s["price"]), str(s["price"][:2]))

# ------------------------------------------------------- Robustheit

print("--- Robustheit: Kapazitaet, eta, NaN, Rundung ---")

tr = mk_tr(imp=1.0, base=0.8)
s = run(tr, o=opts(cap=None))
check("S49 Kapazitaet None -> Fallback 1 kWh, kein Crash",
      max(s["real"]["soc"]) <= 100.0 and len(s["real"]["soc"]) == N,
      str(s["real"]["soc"][:2]))
s = run(tr, o={"battery": {}})
check("S50 battery-Block ohne Kapazitaet/eta -> Defaults, kein Crash",
      max(s["real"]["soc"]) <= 100.0, str(s["real"]["soc"][:2]))
s = run(tr, o=opts(cap=0))
check("S51 Kapazitaet 0 -> Fallback 1 kWh (Division-durch-Null-Falle)",
      max(s["real"]["soc"]) <= 100.0, str(s["real"]["soc"][:2]))
s = run(mk_tr(base=0.2), o=opts(cap=10.0, eta=0.0))
check("S52 eta 0 -> Fallback 1.0 (Entladen durch eta = 0 waere unendlich)",
      all(np.isfinite(x) for x in s["real"]["soc"]), str(s["real"]["soc"][:2]))

tr = mk_tr(imp=1.0, base=1.0)
tr["pv"] = np.array([np.nan] + [1.0] * (N - 1))
s = run(tr)
check("S53 NaN in einer Spur wird zu 0 (wird nicht zu NaN im JSON)",
      close(s["real"]["pv"][0], 0.0) and close(s["real"]["pv"][1], 1.0),
      str(s["real"]["pv"][:2]))

tr = mk_tr(imp=1.0, base=1.0)
tr["hp"] = np.array([1.23456] * N)
s = run(tr)
check("S54 Rundung auf drei Nachkommastellen",
      close(s["real"]["hp"][0], 1.235), str(s["real"]["hp"][0]))

# Struktur des Payloads
tr = mk_tr(imp=1.0, base=1.0)
s = run(tr)
check("S55 Payload-Schluessel vollstaendig",
      set(s) == {"date", "res_sec", "t", "price", "real", "opt", "kpi"},
      str(sorted(s)))
check("S56 date ist ISO-String des Tages", s["date"] == str(DAY), s["date"])
check("S57 real und opt haben dieselben neun Spuren",
      set(s["real"]) == set(s["opt"])
      and set(s["real"]) == {"pv", "base", "hp", "wb", "bc", "bd",
                             "imp", "exp", "soc"}, str(sorted(s["real"])))
check("S58 alle Spuren gleich lang wie die Zeitachse",
      all(len(v) == len(s["t"]) for v in s["real"].values())
      and all(len(v) == len(s["t"]) for v in s["opt"].values()))
check("S59 KPI-Paare real/opt mit denselben sechs Feldern",
      set(s["kpi"]) == {"real", "opt"}
      and set(s["kpi"]["real"]) == set(s["kpi"]["opt"])
      and len(s["kpi"]["real"]) == 7, str(sorted(s["kpi"]["real"])))
check("S60 Payload ist JSON-serialisierbar (keine numpy-Typen)",
      json_ok(s))

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE SERIEN-TESTS BESTANDEN")
