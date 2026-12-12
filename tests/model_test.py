"""Gezielte Tests auf die Rechenpfade von benchmark.model und benchmark.quality.

Kleine MILPs (24 Slots à 1 h), damit die Datei in Sekunden läuft.
Jeder Test prüft eine Formel aus model.py/quality.py gegen eine
analytisch vorrechnete Erwartung — nicht nur "Solver lief durch".

Aufruf:  <venv-python> tests/model_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark.model import run_day, DayData, BenchConfig, BatteryConfig, DeviceLimits
from benchmark.quality import quality_check

N = 24
DT = 1.0
fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def make_day(price_imp, price_exp=None, base=1.0, pv=0.0,
             real_import=None, real_export=None, real_thr=-1.0,
             wb_energy=0.0, wb_window=None, hp_energy=0.0):
    price_imp = np.asarray(price_imp, dtype=float)
    price_exp = np.full(N, 0.0) if price_exp is None else np.asarray(price_exp, dtype=float)
    return DayData(
        pv=np.full(N, float(pv)), base_load=np.full(N, float(base)),
        price_imp=price_imp, price_exp=price_exp,
        hp_energy_kwh=hp_energy, wb_energy_kwh=wb_energy,
        wb_window=np.zeros(N, bool) if wb_window is None else wb_window,
        grid_import=np.full(N, base) if real_import is None else np.asarray(real_import, float),
        grid_export=np.zeros(N) if real_export is None else np.asarray(real_export, float),
        dt_h=DT, real_battery_throughput_kwh=real_thr)


def cfg(battery=None, hp=None, wb=None, kappa=0.05):
    return BenchConfig(
        battery=battery or BatteryConfig(capacity_kwh=10, p_charge_max=5, p_discharge_max=5),
        hp=hp or DeviceLimits(p_min=0.0, p_max=2.0),
        wb=wb or DeviceLimits(p_min=0.0, p_max=11.0),
        kappa=kappa)


# Preisprofil: 0-5 h billig (0.10), 17-20 h teuer (0.50), sonst 0.30
P = np.full(N, 0.30); P[:6] = 0.10; P[17:20] = 0.50
# Real-Kosten ohne Speicher: sum(price*1 kW*1h) = 6*0.10 + 3*0.50 + 15*0.30 = 6.60
REAL_EXPECT = 6 * 0.10 + 3 * 0.50 + 15 * 0.30

# --- 1) η-Arbitrage exakt vorgerechnet (2 Slots, price_exp = price_imp) ---
# Slot0 Preis 0.10, Slot1 0.50, je 1 kW Last. Batterie 10 kWh, ±5 kW, η=0.9.
# Optimal: c=5 (SOC 5->9.5), d=η²·5=4.05 (SOC zurück 5), Überschuss 3.05 kW Feed-in.
# Kosten: 0.10*(1+5) − 0.50*3.05 + 0.02*(5+4.05) = 0.60 − 1.525 + 0.181 = −0.744
eta = 0.9
dd2 = DayData(pv=np.zeros(2), base_load=np.ones(2),
              price_imp=np.array([0.10, 0.50]), price_exp=np.array([0.10, 0.50]),
              hp_energy_kwh=0, wb_energy_kwh=0, wb_window=np.zeros(2, bool),
              grid_import=np.ones(2), grid_export=np.zeros(2), dt_h=1.0)
r2 = run_day(dd2, cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=eta), kappa=0.02))
check("1a 2-Slot-Arbitrage = exakt −0.744 EUR", abs(r2.optimum_cost - (-0.744)) < 1e-3,
      f"{r2.optimum_cost}")
check("1b Durchsatz = 5+4.05 kWh", abs(r2.battery_throughput_kwh - 9.05) < 1e-2,
      f"{r2.battery_throughput_kwh}")
check("1c real_cost = 0.60 EUR", abs(r2.real_cost - 0.60) < 1e-6)

# --- 1B) 24-Slot-Strukturtest: Verschiebung billiger Bezug in teure Zeit ---
r = run_day(make_day(P), cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=eta), kappa=0.02))
check("1d Arbitrage profitabel -> optimum < real",
      r.optimum_cost < r.real_cost - 1e-6, f"{r.optimum_cost} < {r.real_cost}")
check("1e Durchsatz > 0", r.battery_throughput_kwh > 0, f"{r.battery_throughput_kwh} kWh")
check("1f real_cost = reine Trace-Summe (6.60)", abs(r.real_cost - REAL_EXPECT) < 1e-6)

# --- 2) κ prohibitive (2.0 €/kWh): kein Speicherbetrieb, optimum == real ---
r = run_day(make_day(P), cfg(kappa=2.0))
check("2a κ=2 -> Durchsatz 0", r.battery_throughput_kwh == 0.0, f"{r.battery_throughput_kwh}")
check("2b κ=2 -> optimum == real == 6.60",
      abs(r.optimum_cost - REAL_EXPECT) < 1e-4 and abs(r.real_cost - REAL_EXPECT) < 1e-4,
      f"opt={r.optimum_cost} real={r.real_cost}")
check("2c Quotient 1.0", abs(r.quotient - 1.0) < 1e-6)

# --- 3) η=0.5 killt Arbitrage bei flacheren Preisen, η=1.0 nicht ---
P2 = np.full(N, 0.30); P2[:6] = 0.30; P2[17:20] = 0.50  # billig 0.30, teuer 0.50
r_lo = run_day(make_day(P2), cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=0.5), kappa=0.0))
# 0.50*0.25 = 0.125 < 0.30 Bezug -> Verschiebung verliert Energie, kein Betrieb
check("3a η=0.5, Spread 0.20 -> kein Durchsatz", r_lo.battery_throughput_kwh == 0.0,
      f"{r_lo.battery_throughput_kwh}")
r_hi = run_day(make_day(P2), cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=1.0), kappa=0.0))
check("3b η=1.0, gleicher Spread -> Durchsatz > 0", r_hi.battery_throughput_kwh > 0,
      f"{r_hi.battery_throughput_kwh}")

# --- 4) SOC-Fenster: E[0]=E[N]=Start, E immer in [min,max]*C ---
res = run_day(make_day(P), cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=0.95,
    soc_start_frac=0.5, soc_end_frac=0.5, soc_min_frac=0.2, soc_max_frac=0.8), kappa=0.0))
E = res.optimum_plan["E"]
check("4a E[0]==E[N]==5 kWh", abs(E[0] - 5) < 1e-6 and abs(E[-1] - 5) < 1e-6,
      f"E0={E[0]} EN={E[-1]}")
check("4b E in [2, 8]", E.min() >= 2 - 1e-6 and E.max() <= 8 + 1e-6,
      f"[{E.min()}, {E.max()}]")

# --- 5) real_cost mit gemessenem Speicher-Durchsatz: + κ·thr ---
# real: 1 kW Import durchgehend, dazu 10 kWh Batteriedurchsatz, κ=0.05 -> +0.50
r = run_day(make_day(P, real_thr=10.0), cfg(kappa=0.05))
check("5a real_cost = 6.60 + 0.05*10", abs(r.real_cost - (REAL_EXPECT + 0.5)) < 1e-6,
      f"{r.real_cost}")
r = run_day(make_day(P, real_thr=-1.0), cfg(kappa=0.05))
check("5b thr=-1 (unbekannt) -> kein κ-Aufschlag", abs(r.real_cost - REAL_EXPECT) < 1e-6)

# --- 6) Wallbox: Energie muss ins Fenster, sonst Fehler ---
win = np.zeros(N, bool); win[19] = True          # nur Stunde 19, p_max 11 -> max 11 kWh
r = run_day(make_day(P, wb_energy=11.0, wb_window=win), cfg())
w = r.optimum_plan["w"]
check("6a w außerhalb Fenster 0", float(np.sum(w[~win])) == 0.0)
check("6b w sum = 11 kWh", abs(float(np.sum(w)) * DT - 11.0) < 1e-3)
try:
    run_day(make_day(P, wb_energy=22.0, wb_window=win), cfg())
    check("6c wb_energy > Fensterkapazität -> RuntimeError", False, "kein Fehler geworfen")
except RuntimeError:
    check("6c wb_energy > Fensterkapazität -> RuntimeError", True)

# --- 7) Relaxierungs-Fallback: hp-Energie unter p_min -> relaxed=True ---
r = run_day(make_day(P, hp_energy=0.05),
            cfg(hp=DeviceLimits(p_min=0.5, p_max=2.5)))
check("7a min-Laufleistung unerfüllbar -> relaxed", r.relaxed is True, r.solver_status)
check("7b trotzdem optimale Lösung", "Optimal" in r.solver_status)

# --- 8) quality_check: Bilanz, batt_net_kwh, Abdeckungs-Flags ---
def traces(imp=1.0, exp=0.0, pv=0.0, base=1.0, hp=0.0, wb=0.0,
           nan_frac=0.0, price=0.3):
    nm = np.zeros(N, bool)
    nm[: int(N * nan_frac)] = True
    return {"imp": np.full(N, imp), "exp": np.full(N, exp), "pv": np.full(N, pv),
            "base_load": np.full(N, base), "hp": np.full(N, hp), "wb": np.full(N, wb),
            "price_imp": np.full(N, price), "nan_mask": nm}

ok, f = quality_check(traces(), DT)
check("8a perfekter Tag -> ok", ok, str(f))
ok, f = quality_check(traces(imp=1.3), DT)   # 0.3 kW ungedeckt über 24 h = 7.2 kWh
check("8b 7.2 kWh Rest -> nicht ok", not ok, f"residual={f['residual_kwh']}")
# Netzlade-Tag: Import enthält 4 kWh Speicherladung (v0.13.5-Regression)
ok, f = quality_check(traces(imp=1.0 + 4.0 / N), DT, batt_net_kwh=4.0)
check("8c Netto-Netzladung mit batt_net_kwh ausgeglichen -> ok", ok, str(f))
ok, f = quality_check(traces(imp=1.0 + 4.0 / N), DT)
check("8d gleiche Tag OHNE batt_net_kwh -> nicht ok", not ok, f"residual={f['residual_kwh']}")
ok, f = quality_check(traces(nan_frac=0.2), DT)
check("8e 20% Lücken -> nicht ok", not ok, f"coverage={f['coverage']}")
ok, f = quality_check(traces(price=0.0), DT)
check("8f Preise null -> nicht ok", not ok)
ok, f = quality_check(traces(imp=0.01, base=0.01), DT)
check("8g Import < 0.5 kWh -> nicht ok", not ok, f"import={f['import_kwh']}")

# --- 9) Zaehlpunkt-Richtung: kein Waschen bei price_exp > price_imp ---
# Kein PV, keine Last, Speicher 0 kW: physikalisch ist nichts moeglich,
# also muss der Optimum auf 0 EUR kommen. Ohne Complementarity kauft das
# MILP 11 kW ein und speist gleichzeitig 11 kW ein (Phantomgewinn aus
# negativem Bezugspreis + fester EEG-Verguetung, v0.13.14-Regression).
zero9 = np.zeros(N)
d9 = make_day(price_imp=np.full(N, -0.40), price_exp=np.full(N, 0.124),
              base=0.0, pv=0.0, real_import=zero9, real_export=zero9)
c9 = cfg(battery=BatteryConfig(capacity_kwh=0.0, p_charge_max=0.0,
                               p_discharge_max=0.0),
         hp=DeviceLimits(p_min=0.0, p_max=0.0),
         wb=DeviceLimits(p_min=0.0, p_max=0.0))
r9 = run_day(d9, c9)
check("9a kein Zaeher-Waschen: Kosten = 0", abs(r9.optimum_cost) < 1e-6,
      f"cost={r9.optimum_cost:.4f}")
# 9b: echte Arbitrage ueber Speicher bleibt erlaubt (Einspeisung aus Batterie
# bei hohem Preis, Bezug bei niedrigem — nie gleichzeitig im selben Slot).
d9b = make_day(price_imp=np.array([0.10] * (N // 2) + [0.50] * (N - N // 2)),
               price_exp=np.array([0.10] * (N // 2) + [0.50] * (N - N // 2)),
               base=0.5, pv=0.0)
r9b = run_day(d9b, cfg())
check("9b Speicher-Arbitrage gegen Netz weiter erlaubt",
      r9b.optimum_cost < r9b.real_cost - 0.5,
      f"opt={r9b.optimum_cost:.2f} real={r9b.real_cost:.2f}")

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE MODEL-TESTS BESTANDEN")
