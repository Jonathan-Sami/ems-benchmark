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
from benchmark.model import (run_day, shapley_split, DayData, BenchConfig,
                             BatteryConfig, DeviceLimits)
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
# Slot0 Preis 0.10, Slot1 0.50, je 1 kW Last. Batterie 10 kWh, ±5 kW.
# v0.21.0-Einheitenfix: `eta` ist der RUNDENwert; die einfache η je Richtung
# heißt eta_c/eta_d. Hier explizit 0,9/0,9 (Runden-η 0,81).
# Optimal: c=5 (SOC 5->9.5), d=0,9·0,9·5=4.05 (SOC zurück 5), Überschuss
# 3.05 kW Feed-in. Kosten: 0.10*(1+5) − 0.50*3.05 + 0.02*(5+4.05) = −0.744
eta = 0.9
dd2 = DayData(pv=np.zeros(2), base_load=np.ones(2),
              price_imp=np.array([0.10, 0.50]), price_exp=np.array([0.10, 0.50]),
              hp_energy_kwh=0, wb_energy_kwh=0, wb_window=np.zeros(2, bool),
              grid_import=np.ones(2), grid_export=np.zeros(2), dt_h=1.0)
r2 = run_day(dd2, cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5,
    eta_c=0.9, eta_d=0.9), kappa=0.02))
check("1a 2-Slot-Arbitrage = exakt −0.744 EUR", abs(r2.optimum_cost - (-0.744)) < 1e-3,
      f"{r2.optimum_cost}")
check("1b Durchsatz = 5+4.05 kWh", abs(r2.battery_throughput_kwh - 9.05) < 1e-2,
      f"{r2.battery_throughput_kwh}")
check("1c real_cost = 0.60 EUR", abs(r2.real_cost - 0.60) < 1e-6)

# --- 1A) sqrt-Kompatibilität (v0.21.0): eta=0.81 (Rundenwert) ≡ 0.9/0.9 ---
b1a = BatteryConfig(capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=0.81)
check("1Aa sqrt-Default: eta_c = eta_d = sqrt(0,81) = 0,9",
      abs(b1a.eta_c - 0.9) < 1e-12 and abs(b1a.eta_d - 0.9) < 1e-12,
      f"{b1a.eta_c}/{b1a.eta_d}")
r1a = run_day(dd2, cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5, eta=0.81), kappa=0.02))
check("1Ab eta=0,81 rund == eta_c/eta_d=0,9 (gleiche Kosten)",
      abs(r1a.optimum_cost - r2.optimum_cost) < 1e-6,
      f"{r1a.optimum_cost} vs {r2.optimum_cost}")

# --- 1B) asymmetrisches Modell: eta_c=0,95 (MESSEN laden), eta_d=0,90 ---
# d = 0,95·0,90·5 = 4,275; Kosten: 0,60 − 0,50·3,275 + 0,02·9,275 = −0,852
r1b = run_day(dd2, cfg(battery=BatteryConfig(
    capacity_kwh=10, p_charge_max=5, p_discharge_max=5,
    eta_c=0.95, eta_d=0.90), kappa=0.02))
check("1Ba asymmetrisch η_c=0,95/η_d=0,90 = exakt −0,852 EUR",
      abs(r1b.optimum_cost - (-0.852)) < 1e-3, f"{r1b.optimum_cost}")
check("1bB Durchsatz asymmetrisch = 5+4,275 kWh",
      abs(r1b.battery_throughput_kwh - 9.275) < 1e-2,
      f"{r1b.battery_throughput_kwh}")

# --- 1C) 24-Slot-Strukturtest: Verschiebung billiger Bezug in teure Zeit ---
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

# --- 8h) Eingefrorene Serie (MQTT-Zufuhr tot, HA hält letzten Wert; Ägypten 12/2026) ---
NF = 1440
DT1 = 1 / 60
def ftraces(imp=1.435, base=1.435, hp=0.0):
    return {"imp": np.full(NF, imp), "exp": np.zeros(NF), "pv": np.zeros(NF),
            "base_load": np.full(NF, base), "hp": np.full(NF, hp),
            "wb": np.zeros(NF), "price_imp": np.full(NF, 0.3),
            "nan_mask": np.zeros(NF, bool)}
ok, f = quality_check(ftraces(), DT1)
check("8h eingefrorener Tag -> abgelehnt mit reason=frozen",
      (not ok) and f.get("reason") == "frozen", str(f))
noise = np.random.default_rng(7).normal(0, 0.05, NF)
t = ftraces(); jit = 1.435 + noise
t["imp"] = jit; t["base_load"] = jit   # Bilanz bleibt exakt, nur Streuung da
ok, f = quality_check(t, DT1)
check("8i same day mit Streuung -> ok", ok, str(f))
t2 = ftraces(); t2["hp"] = np.where(np.arange(NF) % 3 < 1, 1.2, 0.0)
t2["imp"] = t2["base_load"] + t2["hp"]  # WP schaltet -> imp/hp streuen
ok, f = quality_check(t2, DT1)
check("8j schaltende WP (nur hp streut) -> ok", ok, str(f))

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

# --- 10) Shapley-Geräte-Anteile (v0.17.0, Konzept §2): nur WP weicht ab ---
# κ=2 -> Optimum nutzt den Speicher nie; die reale Speicherbahn ist null und
# die Wallbox hat 0 kWh. Also MUSS die ganze Lücke an der WP hängen:
# real heizt 6 kWh WP-Energie in den teuren Slots 17-19 (0,50 €/kWh),
# Optimum legt sie komplett in die sechs billigen Slots 0-5 (à 0,10 €/kWh).
# Erwartung: K_opt = 6,60 + 0,60 = 7,20; K_real = 6,60 + 3,00 = 9,60;
# G = 2,40; φ_hp ≈ G, φ_batt ≈ 0, φ_wb ≈ 0, Σφ = G EXAKT (< 1e-6).
hp10 = np.zeros(N); hp10[17:20] = 2.0
imp10 = np.full(N, 1.0) + hp10          # Bilanz: Grundlast + WP, Speicher 0
dd10 = make_day(P, base=1.0, real_import=imp10, hp_energy=6.0, real_thr=0.0)
dd10.hp_meas = hp10.copy()
dd10.wb_meas = np.zeros(N)
dd10.batt_net = np.zeros(N)
c10 = cfg(battery=BatteryConfig(capacity_kwh=10, p_charge_max=5,
                                p_discharge_max=5, eta=0.9), kappa=2.0)
r10 = run_day(dd10, c10)
check("10a Normal-Lauf: K_opt=7,20 K_real=9,60",
      abs(r10.optimum_cost_raw - 7.20) < 1e-3 and abs(r10.real_cost_raw - 9.60) < 1e-3,
      f"opt={r10.optimum_cost_raw:.3f} real={r10.real_cost_raw:.3f}")
sh10 = shapley_split(dd10, c10, r10.optimum_cost_raw, r10.real_cost_raw)
check("10b Shapley ok", sh10["ok"], sh10.get("reason", ""))
if sh10["ok"]:
    G10 = r10.real_cost_raw - r10.optimum_cost_raw
    check("10c φ_hp ≈ G (nur WP weicht ab)",
          abs(sh10["phi"]["hp"] - G10) < 0.01,
          f"φ_hp={sh10['phi']['hp']:.4f} G={G10:.4f}")
    check("10d φ_batt ≈ 0", abs(sh10["phi"]["batt"]) < 0.01,
          f"{sh10['phi']['batt']:.4f}")
    check("10e φ_wb ≈ 0", abs(sh10["phi"]["wb"]) < 0.01,
          f"{sh10['phi']['wb']:.4f}")
    check("10f Summen-Axiom Σφ = G exakt",
          abs(sum(sh10["phi"].values()) - G10) < 1e-6,
          f"Δ={abs(sum(sh10['phi'].values()) - G10):.2e}")
else:
    for nm in ("10c", "10d", "10e", "10f"):
        check(nm + " (übersprungen, 10b fehlte)", False)

# --- 11) Alle drei Geräte im Spiel: Summen-Axiom auf ungleichmässiger Lücke ---
# κ=0.05, Speicher real ABSURD verschoben (laden zur teuren Zeit 17 h,
# entladen zur billigen 0 h), WP 4 kWh zur Mittagszeit, Wallbox 4 kWh in
# teurem Fenster 17-18 statt billigem Restfenster bei 21 h.
P11 = np.full(N, 0.30); P11[:6] = 0.10; P11[17:20] = 0.50
hp11 = np.zeros(N); hp11[17:19] = 2.0            # 4 kWh teuer
bn11 = np.zeros(N); bn11[17] = 5.0; bn11[0] = -5.0   # laden teuer, entladen billig
wb11 = np.zeros(N); wb11[17:19] = 2.0            # 4 kWh im teuren Teil des Fensters
win11 = np.zeros(N, bool); win11[17:22] = True   # Fenster 17-21 h
net11 = np.full(N, 1.0) + hp11 + wb11 + bn11
dd11 = DayData(pv=np.zeros(N), base_load=np.full(N, 1.0),
               price_imp=P11, price_exp=np.zeros(N),
               hp_energy_kwh=float(np.sum(hp11)), wb_energy_kwh=float(np.sum(wb11)),
               wb_window=win11,
               grid_import=np.maximum(net11, 0.0), grid_export=np.maximum(-net11, 0.0),
               dt_h=DT, real_battery_throughput_kwh=float(np.sum(np.abs(bn11))),
               hp_meas=hp11, wb_meas=wb11, batt_net=bn11)
c11 = cfg(battery=BatteryConfig(capacity_kwh=10, p_charge_max=5,
                                p_discharge_max=5, eta=0.9), kappa=0.05)
r11 = run_day(dd11, c11)
sh11 = shapley_split(dd11, c11, r11.optimum_cost_raw, r11.real_cost_raw)
check("11a Shapley ok (K_all == K_real)", sh11["ok"], sh11.get("reason", ""))
if sh11["ok"]:
    G11 = r11.real_cost_raw - r11.optimum_cost_raw
    check("11b Summen-Axiom Σφ = G exakt",
          abs(sum(sh11["phi"].values()) - G11) < 1e-6,
          f"Σφ={sum(sh11['phi'].values()):.6f} G={G11:.6f}")
    check("11c Speicher trägt (dumme Zyklen)", sh11["phi"]["batt"] > 0.5,
          f"φ_batt={sh11['phi']['batt']:.3f}")
    check("11d WP trägt", sh11["phi"]["hp"] > 0.5,
          f"φ_hp={sh11['phi']['hp']:.3f}")
    check("11e Wallbox trägt", sh11["phi"]["wb"] > 0.1,
          f"φ_wb={sh11['phi']['wb']:.3f}")
else:
    for nm in ("11b", "11c", "11d", "11e"):
        check(nm + " (übersprungen, 11a fehlte)", False)

# --- 12) Randfälle: fehlende Messbahnen + Push-Normalisierung ---
sh12 = shapley_split(make_day(P), cfg(), 1.0, 2.0)
check("12a ohne Messbahnen -> ok=False", not sh12["ok"], sh12.get("reason", ""))
from benchmark.push import device_shares
ds = device_shares(2.0, -1.0, 1.0, 2.0)
check("12b device_shares: negativ auf 0, Rest auf 100 % normalisiert",
      ds is not None and abs(ds["hp"] + ds["batt"] + ds["wb"] - 100.0) < 0.15
      and ds["batt"] == 0.0, str(ds))
check("12c device_shares: ohne Lücke/φ -> None",
      device_shares(1.0, 0.0, 0.0, 0.0) is None
      and device_shares(None, 1.0, 1.0, 2.0) is None)

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE MODEL-TESTS BESTANDEN")
