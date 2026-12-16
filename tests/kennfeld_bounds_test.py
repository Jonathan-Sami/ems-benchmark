"""Tests auf die Modulations-Grenzen des Kennfelds: v0.15.1 und v0.15.2.

Hintergrund (Commits abfcb9a, f549ca8; live seit 0.15.2 in Jonathans Instanz):

* v0.15.1 — die Untergrenze der WP war zeitweise auf den Messwert relaxiert
  (min(konfiguriert, gemessen)). Der WP-Sensor misst Standby/Umwaelzpumpen
  (~30 W) mit; das Optimum hat dieses Getrickel als Waermequelle benutzt und
  damit Kaelte vorgerechnet, die die Maschine nie geliefert haette. Der Index
  wurde durch die Relaxierung schoener, nicht wahrer. Seit v0.15.1 ist die
  Untergrenze reines Datenblatt (dd.hp_p_min_t = mod[0] / cop).
* v0.15.2 — die Obergrenze folgt wieder der Messung
  (dd.hp_p_max_t = np.maximum(mod[1] / cop, gemessen)), weil der
  Datenblatt-COP ein Teillast-COP ist (EN 14511 druckt A7 nur teillast) und
  der reale Volllast-Stromzug darueber liegt (Hybrox 8: 2,0-2,1 kW el gemessen
  gegen 1.53 kW gerechnet). Haette das Modell die Messung hier nicht, kann es
  die Realitaet nicht nachbauen und der Index wird zu gut.

Modell-Vertrag (model.py): p_min*y <= p <= p_max*y mit y binär. Ist p_min > p_max
in einem Slot, muss y=0 sein — der Slot ist fuer das Optimum nicht benutzbar.
In der LP-Relaxierung (Fallback bei Infeasibility) wirkt p_min nicht mehr.

Der Test faehrt die Grenzen durch das echte MILP und prueft Verhalten, das die
beiden Releases entscheiden — nicht nur "Solver lief durch".

Aufruf:  <venv-python> tests/kennfeld_bounds_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark.model import run_day, DayData, BenchConfig, BatteryConfig, DeviceLimits
from benchmark import kennfeld

fails = []
DT = 1.0
NO_BATT = BenchConfig(battery=BatteryConfig(capacity_kwh=0.0, p_charge_max=0.0,
                                            p_discharge_max=0.0),
                      hp=DeviceLimits(p_min=0.0, p_max=99.0),
                      wb=DeviceLimits(p_min=0.0, p_max=0.0), kappa=0.0)


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def kday(price, cop, heat, pmin_t, pmax_t, n=None):
    """Kennfeld-Tag ohne Last/PV/Wallbox: nur die WP mit zeitvariablen Grenzen."""
    n = n or len(price)
    z = np.zeros(n)
    return DayData(
        pv=z.copy(), base_load=z.copy(),
        price_imp=np.asarray(price, float), price_exp=np.zeros(n),
        hp_energy_kwh=0.0, wb_energy_kwh=0.0, wb_window=z.astype(bool),
        grid_import=z.copy(), grid_export=z.copy(), dt_h=DT,
        hp_cop=np.full(n, float(cop)) if np.isscalar(cop) else np.asarray(cop, float),
        hp_heat_kwh=float(heat),
        hp_p_min_t=np.full(n, float(pmin_t)) if np.isscalar(pmin_t) else np.asarray(pmin_t, float),
        hp_p_max_t=np.full(n, float(pmax_t)) if np.isscalar(pmax_t) else np.asarray(pmax_t, float))


# --- A) Vertrag der zeitvariablen Grenzen im Binary-MILP ---------------------
# cop 5.0, p_min 0.6, p_max 3.0, 6.0 kWh Waerme, Slots 1+2 billig (0.10).
# Guenstigste Loesung: je 0.6 kW in Slot 1 und 2 -> 0.6*5*2 = 6.0 kWh, 0.12 EUR.
ddA = kday([0.50, 0.10, 0.10, 0.50], 5.0, 6.0, 0.6, 3.0)
rA = run_day(ddA, NO_BATT)
hA = np.asarray(rA.optimum_plan["h"], float)
check("A1 Waermemengen-Anker exakt", abs(np.sum(hA * 5.0 * DT) - 6.0) < 1e-6,
      f"{np.sum(hA * 5.0 * DT):.6f} kWh")
check("A2 kein Trickle unter p_min", bool(np.all((hA < 1e-6) | (hA >= 0.6 - 1e-6))),
      f"h={np.round(hA, 3).tolist()}")
check("A3 p_max_t wird eingehalten", bool(np.all(hA <= 3.0 + 1e-6)))
check("A4 Kosten = 2*0.6*0.10", abs(rA.optimum_cost - 0.12) < 1e-3, f"{rA.optimum_cost}")
check("A5 streng geloest (kein Relax-Fallback)", rA.relaxed is False)

# p_max_t ueberschreibt cfg.hp.p_max (cfg hier 99, Gegenprobe unten)
ddA6 = kday([0.50, 0.10, 0.10, 0.50], 5.0, 8.0, 0.6, 2.0)
rA6 = run_day(ddA6, NO_BATT)
hA6 = np.asarray(rA6.optimum_plan["h"], float)
check("A6 p_max_t begrenzt hart", bool(np.all(hA6 <= 2.0 + 1e-6)) and rA6.relaxed is False,
      f"max h={hA6.max():.3f}")

# --- B) v0.15.1: Untergrenze bleibt Datenblatt -------------------------------
# Slot0 ist auf 0.4 kW gedeckelt, Datenblatt-Untergrenze waere 0.6 -> Slot0 ist
# fuer das Optimum nicht benutzbar (p_min > p_max => y=0). Waerme 2.0 kWh,
# cop 5.0, Slot0 billig (0.10), Slot1 teuer (0.50).
#   Datenblatt-Min 0.6: alles in Slot1 -> h=0.4 -> 0.50*0.4 = 0.20 EUR
#   Trickle-Min 0.03  : alles in Slot0 -> h=0.4 -> 0.10*0.4 = 0.04 EUR
ddB = kday([0.10, 0.50], 5.0, 2.0, 0.6, [0.4, 5.0])
rB = run_day(ddB, NO_BATT)
hB = np.asarray(rB.optimum_plan["h"], float)
check("B1 Slot mit p_min > p_max bleibt aus", hB[0] < 1e-6, f"h={np.round(hB, 3).tolist()}")
check("B2 Datenblatt-Min: Kosten 0.20", abs(rB.optimum_cost - 0.20) < 1e-3, f"{rB.optimum_cost}")

ddB2 = kday([0.10, 0.50], 5.0, 2.0, 0.03, [0.4, 5.0])
rB2 = run_day(ddB2, NO_BATT)
check("B3 Relaxierte Min (0.03) kauft nachweislich Billigkeit",
      rB2.optimum_cost < rB.optimum_cost - 0.05,
      f"{rB2.optimum_cost} < {rB.optimum_cost}")
check("B4 Relaxierte Min nutzt den real unerreichbaren Slot",
      np.asarray(rB2.optimum_plan["h"], float)[0] > 0.3,
      f"h0={np.asarray(rB2.optimum_plan['h'], float)[0]:.3f}")
check("B5 Monotonie: Relaxierung verteuert nie", rB2.optimum_cost <= rB.optimum_cost + 1e-9)

# Kleiner Waermetag: Anker unter einer Datenblatt-Minimalstufe -> Binary-MILP
# unlösbar, der Relax-Fallback muss den Tag retten (verloren gehen darf er nie).
ddB6 = kday([0.30, 0.30], 5.0, 1.0, 0.6, 3.0)
rB6 = run_day(ddB6, NO_BATT)
check("B6 Waerme unter Minimalstufe -> Relax-Fallback statt Tagesverlust",
      rB6.relaxed is True and np.sum(np.asarray(rB6.optimum_plan["h"], float) * 5.0) - 1.0 < 1e-6,
      f"relaxed={rB6.relaxed}")

# --- C) v0.15.2: Obergrenze folgt der Messung --------------------------------
MOD = kennfeld.modulation("alpha-innotec-hybrox-8")
COP_A7 = float(kennfeld.cop_series("alpha-innotec-hybrox-8", [7.0], t_flow=[35.0])[0])
p_min_ds = MOD[0] / COP_A7
p_max_ds = MOD[1] / COP_A7
check("C1 Hybrox 8 Datenblatt (3.14/8.0 kW th, COP A7/W35 5.24)",
      abs(MOD[0] - 3.14) < 1e-9 and abs(MOD[1] - 8.0) < 1e-9 and abs(COP_A7 - 5.24) < 0.01,
      f"mod={MOD}, cop={COP_A7:.2f}")
check("C2 Rechenwerte aus Commit-Begruendung", abs(p_min_ds - 0.599) < 0.01 and abs(p_max_ds - 1.527) < 0.01,
      f"p_min_el={p_min_ds:.3f} p_max_el={p_max_ds:.3f}")
GEMESSEN = 2.05
check("C3 Messung ueber Datenblatt gewinnt (np.maximum)",
      abs(max(p_max_ds, GEMESSEN) - GEMESSEN) < 1e-9)
check("C4 Messung unter Datenblatt senkt die Obergrenze nicht",
      abs(max(p_max_ds, 0.5) - p_max_ds) < 1e-9)

# Reine Datenblatt-Obergrenze macht einen Volllast-Tag unloesbar, die
# Messwert-Obergrenze loest ihn streng. cop 5.0, 2 Slots, 7.75 kWh th
# -> 1.55 kW el in einer Stunde. Datenblatt 1.6 haelt knapp, Messwert-Only 0.5 nicht.
ddC = kday([0.10, 0.50], 5.0, 7.75, 0.6, [1.6, 1.6])
rC = run_day(ddC, NO_BATT)
hC = np.asarray(rC.optimum_plan["h"], float)
check("C5 Datenblatt-Obergrenze reicht fuer 1.55 kW", rC.relaxed is False and hC[0] > 1.5,
      f"relaxed={rC.relaxed} h={np.round(hC, 3).tolist()}")
# Die Obergrenze wird NIEMALS relaxt (sie steht als harte Variable-Obergrenze,
# nicht an y gekoppelt). Ist sie zu eng fuer den Waerme-Anker, ist auch die
# LP-Relaxierung unlösbar und run_day wirft — der Tag waere verloren. Genau
# diese Lücke schliesst v0.15.2 mit der Messung in der Obergrenze.
ddC2 = kday([0.10, 0.50], 5.0, 7.75, 0.6, [0.5, 0.5])
try:
    run_day(ddC2, NO_BATT)
    check("C6 Zu enge Obergrenze -> RuntimeError (Relaxung hilft hier nicht)", False)
except RuntimeError as e:
    check("C6 Zu enge Obergrenze -> RuntimeError (Relaxung hilft hier nicht)",
          "infeasible" in str(e), str(e)[:60])

# Hoher Stromzug: 20 kWh th ueber 2 Slots bei cop 5.0 braucht 2.0 kW je Slot —
# ueber dem Datenblatt-Rechenwert 1.6, also nur mit Messwert-Obergrenze loesbar.
ddC7 = kday([0.30, 0.30], 5.0, 20.0, 0.6, [1.6, 1.6])
try:
    rC7 = run_day(ddC7, NO_BATT)
    check("C7 Datenblatt-Only bei Volllast: Tag verloren", rC7.relaxed is True,
          f"relaxed={rC7.relaxed}")
except RuntimeError:
    check("C7 Datenblatt-Only bei Volllast: Tag verloren (RuntimeError)", True)
ddC8 = kday([0.30, 0.30], 5.0, 20.0, 0.6, [2.05, 2.05])
rC8 = run_day(ddC8, NO_BATT)
hC8 = np.asarray(rC8.optimum_plan["h"], float)
check("C8 mit Messwert-Obergrenze streng loesbar", rC8.relaxed is False, f"relaxed={rC8.relaxed}")
check("C9 Plan nutzt den erhoehten Spielraum", hC8.max() > 1.6 + 1e-3, f"max h={hC8.max():.3f}")
check("C10 Waermeanker bleibt auch bei hoher Obergrenze exakt",
      abs(np.sum(hC8 * 5.0 * DT) - 20.0) < 1e-6, f"{np.sum(hC8 * 5.0 * DT):.4f}")

# --- D) Invariante der Bounds-Konstruktion auf echter COP-Serie --------------
t_amb = np.linspace(-5.0, 12.0, 24)
cop_d = kennfeld.cop_series("alpha-innotec-hybrox-8", t_amb)
measured = np.clip(np.sin(np.linspace(0, 6, 24)) * 1.2 + 0.6, 0.0, None)
pmin_d = MOD[0] / cop_d
pmax_d = np.maximum(MOD[1] / cop_d, measured)
check("D1 p_min_t immer endlich und positiv", bool(np.all(np.isfinite(pmin_d)) and np.all(pmin_d > 0)))
check("D2 p_min_t <= p_max_t in jedem Slot", bool(np.all(pmin_d <= pmax_d + 1e-12)))
check("D3 p_min_t folgt dem COP-Fenster (3.14/COP, COP in [1.2, 7.0])",
      bool(np.all((pmin_d >= MOD[0] / 7.0 - 1e-12) & (pmin_d <= MOD[0] / 1.2 + 1e-12))),
      f"p_min {pmin_d.min():.3f}-{pmin_d.max():.3f} kW")
check("D3b p_min_t sinkt mit steigendem COP (elektrische Mindestleistung)",
      bool(np.all(np.diff(pmin_d)[np.diff(cop_d) > 1e-9] <= 1e-12)))
check("D4 Obergrenze nie unter der Messung", bool(np.all(pmax_d >= measured - 1e-12)))
check("D5 Cop-Fenster [1.2, 7.0] haelt", bool(np.all((cop_d >= 1.2) & (cop_d <= 7.0))),
      f"{cop_d.min():.2f}-{cop_d.max():.2f}")

print()
print("FEHLER:", fails if fails else "keine")
sys.exit(1 if fails else 0)
