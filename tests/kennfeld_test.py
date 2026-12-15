"""Kennfeld-Integration: COP(t)-Interpolation + Waermemenge-Anker im Modell.

Prueft benchmark.kennfeld gegen Handwerte und benchmark.model im Kennfeld-Modus
gegen eine analytisch vorrechnete Erwartung (COP-stunde schlaegt COP-arme).

Aufruf:  <venv-python> tests/kennfeld_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import kennfeld
from benchmark.model import run_day, DayData, BenchConfig, BatteryConfig, DeviceLimits

fails = []


def check(name, cond, info=""):
    print(f"[{'ok ' if cond else 'FAIL'}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


# --- 1) Kennfeld-Bibliothek laedt, Hybrox 8 vorhanden
ids = kennfeld.model_ids()
check("44+ Modelle geladen", len(ids) >= 44, f"{len(ids)}")
check("Hybrox 8 dabei", "alpha-innotec-hybrox-8" in ids)

# --- 2) COP-Interpolation gegen Handwerte (Hybrox 8, Heizkurz konstant W35)
#     Niveau=35, Steigung=0 -> T_flow immer 35. Punkte: A7/W35 5.24, A2/W35 4.2, A-7/W35 3.0
t = np.array([7.0, 2.0, -7.0, 4.5])
cop = kennfeld.cop_series("alpha-innotec-hybrox-8", t, steigung=0.0, niveau=35.0)
check("COP A7/W35 = 5.24", abs(cop[0] - 5.24) < 0.05, f"{cop[0]:.2f}")
check("COP A2/W35 = 4.20", abs(cop[1] - 4.20) < 0.05, f"{cop[1]:.2f}")
check("COP A-7/W35 = 3.00", abs(cop[2] - 3.00) < 0.05, f"{cop[2]:.2f}")
check("COP sinkt mit T_amb", cop[0] > cop[1] > cop[2])
check("COP Mitte interpoliert", cop[2] < cop[3] < cop[0], f"{cop[3]:.2f}")

# Heizkurz: kalter Tag -> hoeherer Vorlauf -> schlechterer COP
cop_kalt = kennfeld.cop_series("alpha-innotec-hybrox-8", np.array([-7.0]), 0.6, 3.0)
cop_mild = kennfeld.cop_series("alpha-innotec-hybrox-8", np.array([10.0]), 0.6, 3.0)
check("Heizkurz: kalt schlechter als mild", cop_kalt[0] < cop_mild[0],
      f"{cop_kalt[0]:.2f} < {cop_mild[0]:.2f}")

# gemessener Vorlauf-Soll überschreibt Heizkurz: W50 statt W35 -> schlechterer COP
cop_w50 = kennfeld.cop_series("alpha-innotec-hybrox-8", np.array([7.0]),
                              steigung=0.0, niveau=35.0, t_flow=np.array([50.0]))
check("Vorlauf-Soll-Messwert schlägt Heizkurz", cop_w50[0] < cop[0],
      f"{cop_w50[0]:.2f} < {cop[0]:.2f}")

# Modulationsgrenzen
mod = kennfeld.modulation("alpha-innotec-hybrox-8")
check("Modulation Hybrox 8", mod == (3.14, 8.0), str(mod))

# Unbekanntes Modell -> ValueError
try:
    kennfeld.cop_series("gibt-es-nicht", np.array([5.0]))
    check("unbekanntes Modell wirft", False)
except ValueError:
    check("unbekanntes Modell wirft", True)

# --- 3) Modell: Waermemenge-Anker verschiebt Last zur COP-starken Stunde
# 4 Slots a 1 h, Preis 0.10/0.10/1.00/0.10, keine PV/Batt.
# COP: [2, 5, 2, 2]. Waerme 10 kWh thermisch fix.
# Elektrisch noetig: Slot0 5kWh(2), Slot1 2kWh(5), Slot2 5kWh(2), Slot3 5kWh(2)
# Guenstigstes Bild: Waerme dorthin, wo Strom*1/COP billig:
#   Kosten je kWh-Waerme: 0.10/2, 0.10/5, 1.00/2, 0.10/2 -> Slot1 am guenstigsten
#   -> Optimum packt moeglichst viel in Slot1 (p_max=20 el erlaubt alles)
N = 4
dd = DayData(
    pv=np.zeros(N), base_load=np.zeros(N),
    price_imp=np.array([0.10, 0.10, 1.00, 0.10]), price_exp=np.array([0.05]*4),
    hp_energy_kwh=0.0, wb_energy_kwh=0.0, wb_window=np.zeros(N, bool),
    grid_import=np.array([5.0, 2.0, 5.0, 5.0]), grid_export=np.zeros(N),
    dt_h=1.0,
    hp_cop=np.array([2.0, 5.0, 2.0, 2.0]), hp_heat_kwh=10.0,
)
cfg = BenchConfig(battery=BatteryConfig(10, 5, 5), hp=DeviceLimits(0.5, 20.0),
                  wb=DeviceLimits(1, 11), kappa=0.0)
res = run_day(dd, cfg)
h = res.optimum_plan["h"]
heat = float(np.sum(h * np.array([2.0, 5.0, 2.0, 2.0])))
check("Waermemenge exakt erfuellt", abs(heat - 10.0) < 1e-6, f"{heat:.4f}")
check("Optimum haelt Waerme von teurer Stunde fern", h[2] < 1e-6, f"h2={h[2]:.3f}")
# Erwartete Kosten: alles guenstige 0.10/2 bzw 0.10/5 pro kWh-Waerme:
#   10 kWh Waerme guenstigst: Slot1 (0.02/kWh_th) bis p_max el=20 -> 20*5=100 > 10 -> alles in Slot1
check("Alles in COP-starker Stunde", h[1] > 1.9, f"h1={h[1]:.3f}")
check("Kosten = 10*0.10/5", abs(res.optimum_cost - 0.20) < 0.01, f"{res.optimum_cost:.3f}")

# --- 4) ohne Kennfeld unveraendert (Regression: el. Anker)
dd2 = DayData(
    pv=np.zeros(N), base_load=np.zeros(N),
    price_imp=np.array([0.10, 0.10, 1.00, 0.10]), price_exp=np.array([0.05]*4),
    hp_energy_kwh=10.0, wb_energy_kwh=0.0, wb_window=np.zeros(N, bool),
    grid_import=np.array([5.0, 2.0, 5.0, 5.0]), grid_export=np.zeros(N), dt_h=1.0,
)
res2 = run_day(dd2, cfg)
check("ohne Kennfeld: el. Energie fix", abs(float(np.sum(res2.optimum_plan["h"])) - 10.0) < 1e-6)
check("ohne Kennfeld: meidet teure Stunde", res2.optimum_plan["h"][2] < 1e-6)

print()
print("FEHLER:", fails if fails else "keine")
sys.exit(1 if fails else 0)
