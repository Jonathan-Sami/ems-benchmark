"""RC-Vorheiz-Analyse (benchmark.rcfit + model.run_day_thermal) — v0.18.0.

Synthetische RC-Antwort mit bekanntem C, G erzeugen (Vorwärts-Euler aus
C·dT/dt = Q_th − G·(T_in−T_out)), Fit muss sie auf <10 % zurückschätzen.
Dazu: R²-Gate, Heizstunden-Gate, Kein-Kennfeld-Fall, DB-Roundtrip und die
thermische Gegenrechnung (Vorheizen muss teure Stunden ersetzen, ohne das
unkontrastierte Optimum zu unterbieten). Kein pytest — Skript, Exit 0 = ok.

Aufruf:  <venv-python> tests/rcfit_test.py
"""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import rcfit, store
from benchmark.model import (BatteryConfig, BenchConfig, DayData, DeviceLimits,
                             run_day, run_day_thermal)

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


# --- synthetischer Heiztag ----------------------------------------------------
# Gebäude: C=8000 Wh/K, G=100 W/K. WP 5-9 und 16-21 Uhr mit 4 kW thermisch.
# T_in wird per Vorwärts-Euler exakt aus dem Modell erzeugt, dann Rauschen
# (Sensorauflösung) drauf. 1-min-Slots.
C_TRUE = 8000.0
G_TRUE = 100.0
DT_H = 1.0 / 60.0
N = 1440


def synth_day(noise=0.03, seed=7, cop_val=4.0):
    rng = np.random.default_rng(seed)
    t = np.arange(N) * DT_H                       # Stunden
    t_out = 2.0 + 6.0 * np.sin(2 * np.pi * (t - 21.0) / 24.0)
    heating = ((t >= 5) & (t < 9)) | ((t >= 16) & (t < 21))
    q_w = np.where(heating, 4000.0, 0.0)         # W thermisch
    hp_kw = q_w / cop_val / 1000.0               # WP-Strom [kW]
    cop = np.full(N, cop_val)
    t_in = np.empty(N)
    t_in[0] = 21.0
    for i in range(N - 1):
        t_in[i + 1] = t_in[i] + DT_H / C_TRUE * (q_w[i] - G_TRUE * (t_in[i] - t_out[i]))
    t_in_noisy = t_in + rng.uniform(-noise, noise, N)
    return hp_kw, cop, t_in_noisy, t_out


# --- 1) Fit auf 3 Tagen: C und G auf <10 % ---
days = [synth_day(seed=s) for s in (7, 8, 9)]
recs = [rcfit.day_moments(h, c, ti, to, DT_H) for h, c, ti, to in days]
check("day_moments liefert 3 Tagsätze", all(r is not None for r in recs))
fit = rcfit.fit_from_rows(recs)
check("Gate bestanden (3 Tage à 9 Heizstunden)", fit["ok"], fit["reason"])
check("R² > 0,7", fit["r2"] is not None and fit["r2"] > 0.7,
      f"R²={fit['r2']:.3f}" if fit["r2"] is not None else "R²=None")
check("C auf <10 % zurückgeschätzt",
      fit["c_wh_k"] is not None and abs(fit["c_wh_k"] - C_TRUE) / C_TRUE < 0.10,
      f"C={fit['c_wh_k']:.0f} vs {C_TRUE:.0f} Wh/K")
check("G auf <10 % zurückgeschätzt",
      fit["g_w_k"] is not None and abs(fit["g_w_k"] - G_TRUE) / G_TRUE < 0.10,
      f"G={fit['g_w_k']:.1f} vs {G_TRUE:.1f} W/K")
check("Heizstunden akkumuliert (3×9 h)", abs(fit["heat_hours"] - 27.0) < 0.5,
      f"{fit['heat_hours']:.1f} h")

# --- 2) R²-Gate: stark verrauschte Messung fällt durch R² ≤ 0,7 ---
noisy = [rcfit.day_moments(*synth_day(noise=0.6, seed=s), DT_H)
         for s in (7, 8, 9)]
fit_noisy = rcfit.fit_from_rows(noisy)
check("R²-Gate: Müll-Daten abgelehnt", not fit_noisy["ok"] and "R²" in fit_noisy["reason"],
      f"R²={fit_noisy['r2']:.3f}" if fit_noisy["r2"] is not None else fit_noisy["reason"])
check("R² wird trotzdem berichtet", fit_noisy["r2"] is not None)

# --- 3) Heizstunden-Gate: ein Tag (9 h) < 24 h ---
fit_1d = rcfit.fit_from_rows(recs[:1])
check("Heizstunden-Gate: 9 h < 24 h abgelehnt",
      not fit_1d["ok"] and "Heizstunden" in fit_1d["reason"], fit_1d["reason"])

# --- 4) Kein Kennfeld: Q_th = 0 -> kein Fit möglich ---
h, _, ti, to = days[0]
rec_nokf = rcfit.day_moments(h, None, ti, to, DT_H)
fit_nokf = rcfit.fit_from_rows([rec_nokf] * 3)
check("Kein Kennfeld: abgelehnt (Q_th unbekannt)",
      not fit_nokf["ok"] and "Kennfeld" in fit_nokf["reason"], fit_nokf["reason"])

# --- 5) Guard-Bänder: unplausibles C/G wird verworfen ---
bad = {"m": {"x1x1": 1e6, "x1x2": 0.0, "x2x2": 1e6, "x1y": 500.0,
             "x2y": 500.0, "yy": 10.0, "x1": 0.0, "x2": 0.0, "y": 0.0},
       "heat_hours": 30.0, "n_blocks": 100}
fit_bad = rcfit.fit_from_rows([bad])
check("Unplausibles C/G verworfen",
      not fit_bad["ok"] and ("unplausibel" in fit_bad["reason"]
                             or "R²" in fit_bad["reason"]), fit_bad["reason"])
check("Leere Aggregation: keine Daten",
      not rcfit.fit_from_rows([])["ok"])

# --- 6) DB-Roundtrip: rc_fit + rc_potential in bench.db ---
tmp = os.path.join(tempfile.mkdtemp(), "bench.db")
con = store.store(tmp)
check("Tabellen rc_fit/rc_potential angelegt",
      {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
      >= {"rc_fit", "rc_potential"})
for iso, rec in zip(("2026-12-22", "2026-12-23", "2026-12-24"), recs):
    store.save_rc_fit(con, iso, rec)
rows = store.rc_fit_rows(con, "2026-12-23", "2026-12-24")
check("rc_fit_rows Fensterfilter (2 von 3)", len(rows) == 2)
fit_db = rcfit.fit_from_rows(store.rc_fit_rows(con, "2026-12-11", "2026-12-24"))
check("Fit aus DB == Fit aus Direktrekorden",
      abs(fit_db["c_wh_k"] - fit["c_wh_k"]) < 1e-6,
      f"C={fit_db['c_wh_k']:.1f}")
store.save_rc_potential(con, "2026-12-24", {"c_wh_k": fit["c_wh_k"],
                                            "g_w_k": fit["g_w_k"], "r2": fit["r2"],
                                            "k_buffer": 3.0, "k_real": 4.0,
                                            "potential_pct": 25.0})
check("rc_potential_all Roundtrip",
      store.rc_potential_all(con) == {"2026-12-24": 25.0})
store.save_rc_potential(con, "2026-12-24", {"c_wh_k": 1.0, "g_w_k": 1.0, "r2": 0.9,
                                            "k_buffer": 3.1, "k_real": 4.0,
                                            "potential_pct": 22.5})
check("rc_potential REPLACE statt Duplikat",
      store.rc_potential_all(con) == {"2026-12-24": 22.5})
con.close()

# --- 7) Thermische Gegenrechnung (Vorheiz-MILP) -------------------------------
# Konstanter Bedarf: T_in=21, T_out=0, G=100 W/K -> 2,1 kW_th Dauerbedarf.
# Realität heizt gleichmäßig über den Tag (teuer gemischt), Optimum ohne
# Trägheit legt alles in die billigsten 6 Nachtstunden, das Puffer-Modell darf
# nur ±1 K vorheizen — es muss teurer sein als das uferlose Optimum und
# billiger als die Realität.
N2 = 288
DT2 = 5.0 / 60.0
hour = np.arange(N2) * DT2
price = np.where((hour >= 0) & (hour < 6), 0.10, 0.30)
cop2 = np.full(N2, 4.0)
hp_meas = np.full(N2, G_TRUE * 21.0 / 1000.0 / 4.0)   # 0,525 kW el konstant
base = np.full(N2, 0.3)
imp = base + hp_meas
exp = np.zeros(N2)
t_in2 = np.full(N2, 21.0)
t_out2 = np.zeros(N2)
dd = DayData(pv=np.zeros(N2), base_load=base, price_imp=price,
             price_exp=np.full(N2, 0.07),
             hp_energy_kwh=float(np.sum(hp_meas)) * DT2, wb_energy_kwh=0.0,
             wb_window=np.zeros(N2, bool), grid_import=imp, grid_export=exp,
             dt_h=DT2, real_battery_throughput_kwh=0.0)
dd.hp_cop = cop2
dd.hp_heat_kwh = float(np.sum(hp_meas * cop2)) * DT2
cfg = BenchConfig(battery=BatteryConfig(capacity_kwh=0.0, p_charge_max=0.0,
                                        p_discharge_max=0.0, eta=1.0),
                  hp=DeviceLimits(p_min=0.5, p_max=2.0),
                  wb=DeviceLimits(p_min=0.0, p_max=0.0), kappa=0.0)
cfg.grid_import_max = 10.0
cfg.grid_export_max = 1.0
res = run_day(dd, cfg)
k_opt = res.optimum_cost_raw
k_real = res.real_cost_raw
k_buf = run_day_thermal(dd, cfg, C_TRUE, G_TRUE, t_in2, t_out2)
check("Gegenrechnung lösbar", np.isfinite(k_buf), f"k_buf={k_buf:.3f} €")
check("Puffer-Optimum teurer als uferloses Optimum", k_buf > k_opt + 1e-3,
      f"opt={k_opt:.3f} buf={k_buf:.3f}")
check("Puffer-Optimum billiger als Realität (Vorheizen lohnt)", k_buf < k_real - 1e-3,
      f"buf={k_buf:.3f} real={k_real:.3f}")
pot = 100.0 * (k_real - k_buf) / k_real
check("Potential plausibel (0–100 %)", 0 < pot < 100, f"{pot:.1f} %")
check("Index-Hauptlauf unverändert (run_day relaxed=False)", not res.relaxed)

# Ohne Kennfeld (hp_cop=None) muss die Gegenrechnung sauber ablehnen
dd_noc = DayData(pv=dd.pv, base_load=base, price_imp=price, price_exp=dd.price_exp,
                 hp_energy_kwh=dd.hp_energy_kwh, wb_energy_kwh=0.0,
                 wb_window=np.zeros(N2, bool), grid_import=imp, grid_export=exp,
                 dt_h=DT2)
try:
    run_day_thermal(dd_noc, cfg, C_TRUE, G_TRUE, t_in2, t_out2)
    check("Gegenrechnung ohne Kennfeld: ValueError", False)
except ValueError:
    check("Gegenrechnung ohne Kennfeld: ValueError", True)

# --- 8) Dashboard-Kachel-Status (web._rc_state) --------------------------------
from benchmark import web
tmp2 = os.path.join(tempfile.mkdtemp(), "bench.db")
con2 = store.store(tmp2)
check("Kachel ohne Sensor: no_sensor",
      web._rc_state(tmp2, False)["status"] == "no_sensor")
check("Kachel mit Sensor, ohne Daten: insufficient",
      web._rc_state(tmp2, True)["status"] == "insufficient")
store.save_rc_fit(con2, "2026-12-24", recs[0])
st = web._rc_state(tmp2, True)
check("Kachel Gate nicht erreicht (1 Tag reicht nicht): insufficient",
      st["status"] == "insufficient" and st["fit"] is not None,
      st["fit"]["reason"] if st["fit"] else "")
store.save_rc_fit(con2, "2026-12-22", recs[1])
store.save_rc_fit(con2, "2026-12-23", recs[2])
store.save_rc_potential(con2, "2026-12-25", {"c_wh_k": 8000, "g_w_k": 100,
                                             "r2": 0.9, "k_buffer": 3.0,
                                             "k_real": 4.0, "potential_pct": 25.0})
st = web._rc_state(tmp2, True)
check("Kachel nach Gate: fit + Potential",
      st["status"] == "fit" and st["potential"] == {"2026-12-25": 25.0},
      str(st["fit"]["reason"]) if st["fit"] else "")
con2.close()

print()
if fails:
    print(f"{len(fails)} FEHLGESCHLAGEN: {fails}")
    sys.exit(1)
print("rcfit_test: alle Checks bestanden")
