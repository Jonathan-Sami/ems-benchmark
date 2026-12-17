"""PV-Fenster vs. Nachtbetrieb der Waermepumpe — der 16.12.-Fall als Check.

Realverlauf 16.12.: WP laeuft 01-05 h voll (2,0-2,1 kW) bei 0,247-0,272 EUR/kWh,
PV-Ueberschuss geht mittags fuer 0,124 EUR/kWh ins Netz. Das Optimum haette die
Waerme in die PV-Stunden 09-14 h gelegt — Index 0,671, Luecke 1,07 EUR/Tag.

Dieser Test faehrt genau dieses Muster als synthetischen Tag: identischer
Waerme-Anker, identische Preise, zwei reale Zeitplaene (WP nachts vs. WP in der
PV-Zeit). Das Optimum ist in beiden Faellen dasselbe — der Index misst damit
ausschliesslich die Guete der WP-Taktung. Alle Erwartungswerte sind analytisch
vorgerechnet, nicht abgeschrieben.

Aufruf:  <venv-python> tests/pv_hp_shift_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark.model import run_day, DayData, BenchConfig, BatteryConfig, DeviceLimits

N = 24
DT = 1.0
fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


# --- Aufbau wie 16.12. (vereinfacht, 1-h-Slots) ----------------------------
# Preis: Nacht 0-5 h 0.30, Tag 9-15 h 0.40, Rest 0.32; Einspeisung fix 0.124.
# κ=0.05 macht Nacht-Netzladen -> Tag-Entladung unprofitabel
# (0.40*0.9025 - 0.30 - 0.05*(1+1/0.9025) = -0.044 < 0), damit der Test
# nicht gegen berechtigte Arbitrage prüft.
PRICE = np.full(N, 0.32); PRICE[:6] = 0.30; PRICE[9:16] = 0.40
PRICE_EXP = np.full(N, 0.124)
PV = np.zeros(N); PV[10:14] = 3.0          # 12 kWh PV, Surplus 2.7 kW/h
BASE = 0.3
HP_KWH = 6.0                                # elektrischer WP-Anker
HP_NIGHT = np.zeros(N); HP_NIGHT[1:4] = 2.0  # real A: WP nachts (1-3 h)
HP_DAY = np.zeros(N);   HP_DAY[10:13] = 2.0  # real B: WP in der PV-Zeit
assert HP_NIGHT.sum() == HP_KWH and HP_DAY.sum() == HP_KWH

CFG = BenchConfig(
    battery=BatteryConfig(capacity_kwh=4.8, p_charge_max=2.2,
                          p_discharge_max=2.2, eta=0.95),
    hp=DeviceLimits(p_min=0.5, p_max=2.0),
    wb=DeviceLimits(p_min=0.0, p_max=11.0),
    kappa=0.05)


def make(hp_sched):
    """Real-Spur: Grundlast + WP-Zeitplan, PV deckt erst Last, Rest geht ins Netz.
    Import und Export schliessen sich pro Slot aus (wie ein echter Zaehler).
    Speicher-Durchsatz real = 0 (κ-Anteil faehrt damit aus real_cost raus)."""
    imp = np.maximum(BASE + hp_sched - PV, 0.0)
    exp = np.maximum(PV - BASE - hp_sched, 0.0)
    return DayData(pv=PV, base_load=np.full(N, BASE),
                   price_imp=PRICE, price_exp=PRICE_EXP,
                   hp_energy_kwh=HP_KWH, wb_energy_kwh=0.0,
                   wb_window=np.zeros(N, bool),
                   grid_import=imp, grid_export=exp,
                   dt_h=DT, real_battery_throughput_kwh=0.0)


# Analytische Real-Kosten (PV deckt Grundlast 10-13 h, dort kein Netzbezug):
# Grundlast-Bezug: 0.3 * (6*0.30 + 7*0.40 + 11*0.32) = 2.436,
# davon 10-13 h (4 Slots a 0.40) von PV gedeckt: -0.48  -> 1.956
BASE_COST = BASE * (6 * 0.30 + 7 * 0.40 + 11 * 0.32) - 4 * BASE * 0.40  # = 1.956
REAL_A_EXPECT = BASE_COST + 6 * 0.30 - 10.8 * 0.124        # = 2.4168
REAL_B_EXPECT = BASE_COST - 4.8 * 0.124                    # = 1.3608
SHIFT_VALUE = HP_KWH * (0.30 - 0.124)                      # = 1.056

rA = run_day(make(HP_NIGHT), CFG)
rB = run_day(make(HP_DAY), CFG)

# --- 1) Real-Kosten exakt wie vorgerechnet ----------------------------------
check("1a real_cost WP-nachts = 2.4168 EUR", abs(rA.real_cost - REAL_A_EXPECT) < 1e-3,
      f"{rA.real_cost}")
check("1b real_cost WP-PV-Zeit = 1.3608 EUR", abs(rB.real_cost - REAL_B_EXPECT) < 1e-3,
      f"{rB.real_cost}")
check("1c Verschiebe-Wert = 6 kWh * (0.30-0.124) = 1.056 EUR",
      abs((rA.real_cost - rB.real_cost) - SHIFT_VALUE) < 1e-3,
      f"{rA.real_cost - rB.real_cost}")

# --- 2) Optimum ist plaenunabhaengig (gleicher Anker, gleiche Preise) -------
check("2a optimum_cost A == optimum_cost B (deterministisch, identisch)",
      rA.optimum_cost == rB.optimum_cost, f"{rA.optimum_cost} vs {rB.optimum_cost}")
check("2b Optimum schlaegt beide Realplaene",
      rA.optimum_cost < rA.real_cost - 1e-6 and rB.optimum_cost < rB.real_cost - 1e-6,
      f"opt {rA.optimum_cost} < realB {rB.real_cost}")

# --- 3) Wo liegt die WP im Optimum? ------------------------------------------
h = np.asarray(rB.optimum_plan["h"])
g = np.asarray(rB.optimum_plan["g"])
c = np.asarray(rB.optimum_plan["c"])
e = np.asarray(rB.optimum_plan["e"])
check("3a gesamter WP-Anker liegt im PV-Fenster 10-13 h",
      abs(h[10:14].sum() - HP_KWH) < 1e-6, f"{h[10:14].sum()} kWh")
check("3b ausserhalb des PV-Fensters ist die WP aus", h.sum() - h[10:14].sum() < 1e-6,
      f"Rest {h.sum() - h[10:14].sum()}")
check("3c nachts kein Bezug ueber Grundlast hinaus (g <= 0.3 kW)",
      np.all(g[:6] <= BASE + 1e-6), f"max {g[:6].max()}")
check("3d nachts wird nicht aus dem Netz geladen (κ macht es unprofitabel)",
      c[:6].sum() < 1e-6, f"{c[:6].sum()} kWh")

# --- 4) PV wird aufgenommen statt verschleudert ------------------------------
exp_opt = e.sum() * DT
check("4a Optimum exportiert weniger als Real nachts (10.8 kWh PV-Surplus)",
      exp_opt < 10.8 - 1e-6, f"{exp_opt:.3f} kWh")
check("4b Optimum exportiert hoechstens wie Real PV-Zeit (4.8 kWh)",
      exp_opt <= 4.8 + 1e-6, f"{exp_opt:.3f} kWh")

# --- 5) Index misst die Taktung, nicht das Wetter ----------------------------
check("5a Index PV-getaktet > Index nachts-getaktet",
      rB.quotient > rA.quotient + 0.1, f"{rA.quotient:.4f} -> {rB.quotient:.4f}")
check("5b kein Relaxierungs-Fallback noetig", not rA.relaxed and not rB.relaxed)

print(f"\n{len(fails)} von 12 Checks fehlgeschlagen" if fails else
      "\nalle 12 Checks gruen")
sys.exit(1 if fails else 0)
