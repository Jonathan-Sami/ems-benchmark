"""EMS-Benchmark core: optimum MILP + real cost + quotient.

Per-day experiment, measured-SOC-window rule:
  battery starts AND ends the day at the REAL measured SOC (fallback 50/50
  when no SOC sensor), free optimization in between. Both sides pay kappa
  (grid cost + battery wear), so the comparison is apples-to-apples.

Variables per slot t (0..N-1):
  g[t]  grid import [kW]        e[t]  feed-in [kW]
  c[t]  battery charge [kW AC]  d[t]  battery discharge [kW AC]
  h[t]  heat-pump power [kW]    w[t]  wallbox power [kW]
  yh[t] HP on/off binary        yw[t] wallbox on/off binary
  E[t]  battery energy [kWh], t=0..N

Constraints: power balance, SOC dynamics+bounds (E[0]=E[N]=0.5*C),
device min/max ({0} u [min,max] kW via binary), wallbox presence window,
fixed total energies for HP and wallbox (from measurement).

Objective: min sum (lambda_imp*g - lambda_exp*e + kappa*(c+d)) * dt
kappa prices cycle wear so the optimum cannot cheat with endless cycling.
"""

from dataclasses import dataclass, field
import math
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import lil_matrix, eye as sieye, diags


@dataclass
class DayData:
    """Measured traces of one day, already resampled onto the slot grid."""
    pv: np.ndarray            # PV production [kW]
    base_load: np.ndarray     # non-shiftable base load [kW] (house minus HP/wallbox)
    price_imp: np.ndarray     # import price [EUR/kWh]
    price_exp: np.ndarray     # feed-in price [EUR/kWh]
    hp_energy_kwh: float      # total HP energy that must be placed (measured)
    wb_energy_kwh: float      # total wallbox energy that must be placed (measured)
    wb_window: np.ndarray     # bool mask, slots where wallbox may charge
    # measured (real EMS behaviour) for the real-cost side:
    grid_import: np.ndarray   # [kW]
    grid_export: np.ndarray   # [kW]
    dt_h: float               # slot length in hours
    # gemessener Speicher-Durchsatz [kWh]; -1 = unbekannt -> Real zahlt kein κ
    real_battery_throughput_kwh: float = -1.0
    # optionale Kennfeld-Schaerfe (v0.14): COP je Slot [—], dann ist die
    # WAERMEMENGE (nicht die elektrische Energie) der feste Tagesanker und
    # hp_p_min_t/hp_p_max_t sind elektrische Leistungsgrenzen je Slot [kW].
    hp_cop: "np.ndarray | None" = None
    hp_heat_kwh: "float | None" = None
    hp_p_min_t: "np.ndarray | None" = None
    hp_p_max_t: "np.ndarray | None" = None
    # gemessene Bahnen zum Festnageln einzelner Geraete (Shapley, v0.17):
    # hp_meas/wb_meas [kW], batt_net [kW] AC-Seite (+ = laden). None =
    # nicht verfuegbar (normale Laeufe brauchen sie nicht).
    hp_meas: "np.ndarray | None" = None
    wb_meas: "np.ndarray | None" = None
    batt_net: "np.ndarray | None" = None

    @property
    def n(self):
        return len(self.pv)


@dataclass
class BatteryConfig:
    """Speicher-Konfiguration. SEIT v0.21.0 korrekte Einheiten:

    `eta` ist der RUNDEN-Wirkungsgrad (AC->Batterie->AC), wie Datenblatt und
    η-Messung ihn liefern. Die einfache η je Richtung ist eta_c (Laden) bzw.
    eta_d (Entladen); ohne Angabe gilt eta_c = eta_d = sqrt(eta), damit das
    Modell-Runden-η exakt `eta` ergibt. Bis v0.20 wurde der Rundenwert als
    einfache η eingesetzt — das quadratische Fehler, Korrektur in v0.21.0.
    eta_c/eta_d dürfen Arrays der Slot-Anzahl sein (lastabhängiges η,
    Fixpunkt-Iteration run_day_band_eta) — die Linearität bleibt, η[t] ist
    nur ein Koeffizient der A-Matrix.
    """
    capacity_kwh: float
    p_charge_max: float       # kW
    p_discharge_max: float    # kW
    eta: float = 1.0          # Runden-Wirkungsgrad (AC->Batterie->AC)
    eta_c: object = None      # einfache η Laden [kW AC -> kW DC], float|[N]
    eta_d: object = None      # einfache η Entladen [kW DC -> kW AC], float|[N]
    soc_start_frac: float = 0.5
    soc_end_frac: float = 0.5
    soc_min_frac: float = 0.0
    soc_max_frac: float = 1.0

    def __post_init__(self):
        base = math.sqrt(max(float(self.eta), 0.0))
        if self.eta_c is None:
            self.eta_c = base
        if self.eta_d is None:
            self.eta_d = base


@dataclass
class DeviceLimits:
    p_min: float              # min power when on [kW]
    p_max: float              # max power [kW]


@dataclass
class ThermalConfig:
    """RC-Puffer der Vorheiz-Gegenrechnung (v0.18, rein informativ).

    Ersetzt im MILP den starren Waermemengen-Anker durch Gebaeude-Dynamik:
    C·dT = h·COP·dt − G·(T−T_out)·dt, T in einem Komfortband um die
    gemessene Bahn, Tagesmittel der Raumtemperatur fix (±MEAN_TOL_K).
    Sparpotential kommt damit nur noch aus ZEITVERSCHIEBUNG der Waerme-
    produktion (Vorheizen), nicht aus veraenderter Komforttemperatur.
    """
    c_wh_k: float             # Kapazitaet [Wh/K]
    g_w_k: float              # Verlustleistung [W/K]
    t_in: np.ndarray          # gemessene Raumtemperatur [°C], Laenge N
    t_out: np.ndarray         # Aussentemperatur [°C], Laenge N
    tol_k: float = 1.0        # Komfortband +/- um die Messbahn [K]


@dataclass
class BenchConfig:
    battery: BatteryConfig
    hp: DeviceLimits
    wb: DeviceLimits
    kappa: float = 0.05       # EUR per kWh battery throughput (cycle wear)
    grid_import_max: float = 11.0
    grid_export_max: float = 11.0


@dataclass
class DayResult:
    optimum_cost: float
    real_cost: float
    quotient: float           # optimum/real, raw, may be negative by design
    battery_throughput_kwh: float
    solver_status: str
    relaxed: bool             # True if binary device mins had to be dropped
    optimum_plan: dict = field(default_factory=dict, repr=False)
    # ungerundete Kosten — die Shapley-Summenpruefung (v0.17) braucht 1e-6 €
    # Genauigkeit, das Runden auf 4 Nachkommastellen waere zu grob
    optimum_cost_raw: float = float("nan")
    real_cost_raw: float = float("nan")


def _build_and_solve(dd: DayData, cfg: BenchConfig, binaries: bool,
                     pin: frozenset = frozenset(), thermal=None):
    """Loest das Tages-MILP. `pin` nennt Geraete ('hp','batt','wb'), die auf
    ihrer GEMESSENEN Bahn festgenagelt sind (lb=ub=Messwert) — fuer die
    Shapley-Teilmengen (Konzept v2 §2). Gepinnte Geraete verlieren ihre
    Modulations-/Fenster-/Anker-Nebenbedingungen: die Messbahn gilt, was sie
    an Energie verschiebt ist damit automatisch enthalten.
    `thermal` (ThermalConfig oder None): Vorheiz-Gegenrechnung (v0.18) —
    ersetzt den Waermemengen-Anker durch Gebaeude-Dynamik. None laesst den
    Hauptpfad unveraendert (harte Anforderung: Index bleibt identisch)."""
    N = dd.n
    dt = dd.dt_h
    B = cfg.battery
    E_mid = B.soc_start_frac * B.capacity_kwh

    # variable blocks
    ix = {}
    off = 0
    blocks = [("g", N), ("e", N), ("c", N), ("d", N),
              ("h", N), ("w", N), ("yh", N), ("yw", N), ("z", N),
              ("E", N + 1)]
    if thermal is not None:
        blocks.append(("T", N + 1))   # Raumtemperatur-Schienen (Gegenrechnung)
    for name, size in blocks:
        ix[name] = slice(off, off + size)
        off += size
    nvar = off

    def v(name, t):
        """absolute variable index of block name at slot t"""
        return ix[name].start + t

    rows = []          # (A_row, lb, ub)
    def add(A, lb, ub):
        rows.append((A, lb, ub))

    # --- power balance: g - e + d - c - h - w = L - pv
    # (physical: pv + g + d = L + e + c + w + h)
    A = lil_matrix((N, nvar))
    for t in range(N):
        A[t, v("g", t)] = 1
        A[t, v("e", t)] = -1
        A[t, v("d", t)] = 1
        A[t, v("c", t)] = -1
        A[t, v("h", t)] = -1
        A[t, v("w", t)] = -1
    add(A.tocsr(), dd.base_load - dd.pv, dd.base_load - dd.pv)

    # --- SOC dynamics: E[t+1] - E[t] - eta_c[t]*c*dt + d*dt/eta_d[t] = 0
    # eta_c/eta_d sind Skalare oder Arrays der Laenge N (lastabhaengiges η,
    # Fixpunkt-Iteration). Beides ist je loesung ein fester A-Matrix-Koeffizient
    # — das MILP bleibt linear.
    ec = np.broadcast_to(np.asarray(B.eta_c, dtype=float), N)
    ed = np.broadcast_to(np.asarray(B.eta_d, dtype=float), N)
    A = lil_matrix((N, nvar))
    for t in range(N):
        A[t, v("E", t + 1)] = 1
        A[t, v("E", t)] = -1
        A[t, v("c", t)] = -ec[t] * dt
        A[t, v("d", t)] = dt / ed[t]
    add(A.tocsr(), np.zeros(N), np.zeros(N))

    # --- Gebaeude-Dynamik (Vorheiz-Gegenrechnung, thermal-Modus nur):
    #     C_kwh·(T[t+1]−T[t]) = h·COP·dt − G_kw·(T[t]−T_out[t])·dt
    #     Alles linear in (T, h); COP kommt vorgerechnet aus dem Kennfeld.
    if thermal is not None:
        from benchmark.rcfit import MEAN_TOL_K
        if dd.hp_cop is None:
            raise ValueError("thermischer Puffer ohne COP(t) — Kennfeld fehlt")
        c_kwh = thermal.c_wh_k / 1000.0     # Wh/K -> kWh/K (MILP-Einheiten)
        g_kw = thermal.g_w_k / 1000.0       # W/K  -> kW/K
        ti = np.asarray(thermal.t_in, float)
        to = np.asarray(thermal.t_out, float)
        A = lil_matrix((N, nvar))
        rhs = np.zeros(N)
        for t in range(N):
            A[t, v("T", t + 1)] = c_kwh
            A[t, v("T", t)] = -c_kwh + g_kw * dt
            A[t, v("h", t)] = -dd.hp_cop[t] * dt
            rhs[t] = g_kw * to[t] * dt
        add(A.tocsr(), rhs, rhs)
        # Komfort: Tagesmittel der Raumtemperatur fix (±0,05 K) — die Gegen-
        # rechnung darf nur verschieben, nicht kaelter/waermer heizen.
        A = lil_matrix((1, nvar))
        A[0, ix["T"].start:ix["T"].start + N] = 1.0
        mean_rhs = float(np.sum(ti[:N]))
        tol = MEAN_TOL_K * N
        add(A.tocsr(), [mean_rhs - tol], [mean_rhs + tol])

    # --- device min/max:  p_min*y <= p <= p_max*y  (binary off -> p=0)
    #   hp kann zeitabhaengige Grenzen haben (Kennfeld: thermisch/COP(t))
    #   gepinnte Geraete (Shapley) sind auf die Messbahn festgelegt — ihre
    #   Modulationsgrenzen gelten fuer eine Messbahn nicht (sonst waere ein
    #   Standby-Getrickle unter dem Datenblatt-Min unerfuellbar).
    for p_name, y_name, lim, dev in [("h", "yh", cfg.hp, "hp"),
                                     ("w", "yw", cfg.wb, "wb")]:
        if dev in pin:
            continue
        pmin = lim.p_min
        pmax = lim.p_max
        if p_name == "h" and isinstance(dd.hp_p_min_t, np.ndarray):
            pmin = dd.hp_p_min_t
        if p_name == "h" and isinstance(dd.hp_p_max_t, np.ndarray):
            pmax = dd.hp_p_max_t
        A = lil_matrix((2 * N, nvar))
        for t in range(N):
            A[2 * t, v(p_name, t)] = 1
            A[2 * t, v(y_name, t)] = -pmax[t] if isinstance(pmax, np.ndarray) else -pmax
            A[2 * t + 1, v(p_name, t)] = -1
            A[2 * t + 1, v(y_name, t)] = pmin[t] if isinstance(pmin, np.ndarray) else pmin
        lb = np.full(2 * N, -np.inf)
        ub = np.zeros(2 * N)   # p - pmax*y <= 0 ; pmin*y - p <= 0
        add(A.tocsr(), lb, ub)

    # --- Zaehlpunkt-Richtung: Bezug und Einspeisung schliessen sich aus
    #     (Netto fliesst nur eine Richtung je Slot). z=1 -> Bezug erlaubt,
    #     z=0 -> Einspeisung erlaubt. Ohne diese Bedingung wuesse das MILP
    #     bei price_exp > price_imp Strom durch den Zaehler (Phantomgewinn,
    #     physikalisch unmoeglich, z.B. negativer Bezugspreis + fixe EEG-Verguetung).
    A = lil_matrix((2 * N, nvar))
    ub_comp = np.zeros(2 * N)
    for t in range(N):
        A[2 * t, v("g", t)] = 1
        A[2 * t, v("z", t)] = -cfg.grid_import_max
        A[2 * t + 1, v("e", t)] = 1
        A[2 * t + 1, v("z", t)] = cfg.grid_export_max
        ub_comp[2 * t + 1] = cfg.grid_export_max   # e + exp_max*z <= exp_max
    add(A.tocsr(), np.full(2 * N, -np.inf), ub_comp)

    # --- fixed total energies
    # Kennfeld-Modus: fester Anker ist die WAERMEMENGE sum(h*cop*dt), nicht die
    # elektrische Energie — so sieht das Optimum, dass Waerme in COP-starken
    # Stunden weniger Strom kostet. Beides bleibt linear in h.
    # thermal-Modus (Vorheiz-Gegenrechnung): der Waerme-Anker entfaellt komplett,
    # die Gebaeude-Dynamik + Komfortband + Mittelwert-Constraint uebernehmen ihn.
    if thermal is not None:
        A = lil_matrix((1, nvar))
        A[0, ix["w"]] = dt
        add(A.tocsr(), [dd.wb_energy_kwh], [dd.wb_energy_kwh])
    else:
        A = lil_matrix((2, nvar))
        if dd.hp_cop is not None:
            A[0, ix["h"]] = dd.hp_cop * dt
            heat = dd.hp_heat_kwh
        else:
            A[0, ix["h"]] = dt
            heat = dd.hp_energy_kwh
        A[1, ix["w"]] = dt
        e_lb = np.array([heat, dd.wb_energy_kwh])
        e_ub = np.array([heat, dd.wb_energy_kwh])
        if "hp" in pin:
            e_lb[0], e_ub[0] = -np.inf, np.inf   # Messbahn enthaelt die Energie
        if "wb" in pin:
            e_lb[1], e_ub[1] = -np.inf, np.inf
        add(A.tocsr(), e_lb, e_ub)

    # --- variable bounds
    lb = np.full(nvar, 0.0)
    ub = np.full(nvar, np.inf)
    ub[ix["g"]] = cfg.grid_import_max
    ub[ix["e"]] = cfg.grid_export_max
    ub[ix["c"]] = B.p_charge_max
    ub[ix["d"]] = B.p_discharge_max
    ub[ix["h"]] = dd.hp_p_max_t if dd.hp_p_max_t is not None else cfg.hp.p_max
    ub[ix["w"]] = cfg.wb.p_max
    # wallbox only inside presence window (entfaellt bei gepinnter Messbahn)
    if "wb" not in pin:
        wmask = ~dd.wb_window
        ub[np.where(wmask)[0] + ix["w"].start] = 0.0
    if binaries:
        lb[ix["yh"]], ub[ix["yh"]] = 0.0, 1.0
        lb[ix["yw"]], ub[ix["yw"]] = 0.0, 1.0
        lb[ix["z"]], ub[ix["z"]] = 0.0, 1.0
    else:
        # LP-Relaxierung: y frei nach oben -> p_min*y <= p wirkt nicht mehr,
        # Mindestlaufleistungen sind aufgehoben, p <= p_max*y bleibt.
        # z frei -> Complementarity wird zu g/imp_max + e/exp_max <= 1.
        ub[ix["yh"]] = np.inf
        ub[ix["yw"]] = np.inf
        ub[ix["z"]] = np.inf
    # battery bounds
    if "batt" in pin:
        # Speicher auf gemessener AC-Bahn (Shapley): c/d hart auf dem
        # Bilanzwert der Messung; E ist dann nur noch eine mitlaufende
        # Rekonstruktion, die nichts kostet — SOC-Grenzen und Tagesend-Anker
        # entfallen, denn bei Modell-η != Mess-η waere die Messbahn sonst
        # oft unerfuellbar, ohne dass die Kosten davon abhaengen.
        if dd.batt_net is None:
            raise ValueError("batt gepinnt, aber dd.batt_net fehlt")
        b_net = np.nan_to_num(dd.batt_net)
        c_m = np.maximum(b_net, 0.0)
        d_m = np.maximum(-b_net, 0.0)
        lb[ix["c"]], ub[ix["c"]] = c_m, c_m
        lb[ix["d"]], ub[ix["d"]] = d_m, d_m
        lb[ix["E"]], ub[ix["E"]] = -np.inf, np.inf
    else:
        lb[ix["E"]] = B.soc_min_frac * B.capacity_kwh
        ub[ix["E"]] = B.soc_max_frac * B.capacity_kwh
        # 50/50-Regel: Start UND Ende hart auf Vorgabe (auch bei start==end —
        # sonst darf der Optimum den Tagesanfang gratis leerziehen).
        lb[ix["E"].start] = ub[ix["E"].start] = B.soc_start_frac * B.capacity_kwh
        lb[ix["E"].stop - 1] = ub[ix["E"].stop - 1] = B.soc_end_frac * B.capacity_kwh
    # --- thermal bounds (Vorheiz-Gegenrechnung): Komfortband um die Messbahn,
    #     Tagesendpunkte hart auf gemessener Raumtemperatur (Analogon zur
    #     SOC-Regel). Obergrenze fuer h zusaetzlich aufgeweitet auf das, was
    #     die gemessene Bahn bei den gefitteten Werten verlangt — Fit-Rest
    #     darf den Gegenrechnungstag nicht unerfuellbar machen.
    if thermal is not None:
        ti = np.asarray(thermal.t_in, float)
        to = np.asarray(thermal.t_out, float)
        c_kwh = thermal.c_wh_k / 1000.0
        g_kw = thermal.g_w_k / 1000.0
        if dd.hp_cop is None:
            raise ValueError("thermischer Puffer ohne COP(t) — Kennfeld fehlt")
        lb[ix["T"]] = -np.inf
        ub[ix["T"]] = np.inf
        lb[ix["T"].start + 1: ix["T"].stop - 1] = ti[1:N] - thermal.tol_k
        ub[ix["T"].start + 1: ix["T"].stop - 1] = ti[1:N] + thermal.tol_k
        lb[ix["T"].start] = ub[ix["T"].start] = ti[0]
        lb[ix["T"].stop - 1] = ub[ix["T"].stop - 1] = ti[N - 1]
        h_req = (c_kwh * np.diff(ti, append=ti[-1])
                 + g_kw * (ti - to) * dt) / (dd.hp_cop * dt)
        ub[ix["h"]] = np.maximum(ub[ix["h"]], 1.25 * h_req + 0.05)
    # Shapley-Festnageln: lb=ub=Messwert (nach allen allgemeinen Grenzen)
    if "hp" in pin:
        if dd.hp_meas is None:
            raise ValueError("hp gepinnt, aber dd.hp_meas fehlt")
        h_m = np.nan_to_num(dd.hp_meas)
        lb[ix["h"]], ub[ix["h"]] = h_m, h_m
    if "wb" in pin:
        if dd.wb_meas is None:
            raise ValueError("wb gepinnt, aber dd.wb_meas fehlt")
        w_m = np.nan_to_num(dd.wb_meas)
        lb[ix["w"]], ub[ix["w"]] = w_m, w_m

    # --- objective
    cost = np.zeros(nvar)
    cost[ix["g"]] = dd.price_imp * dt
    cost[ix["e"]] = -dd.price_exp * dt
    cost[ix["c"]] = cfg.kappa * dt
    cost[ix["d"]] = cfg.kappa * dt

    integrality = np.zeros(nvar)
    if binaries:
        integrality[ix["yh"]] = 1
        integrality[ix["yw"]] = 1
        integrality[ix["z"]] = 1

    from scipy.sparse import vstack as svstack
    cons = LinearConstraint(svstack([r[0] for r in rows]),
                            np.concatenate([r[1] for r in rows]),
                            np.concatenate([r[2] for r in rows]))
    res = milp(c=cost, constraints=cons,
               integrality=integrality,
               bounds=Bounds(lb, ub),
               options={"time_limit": 300, "mip_rel_gap": 1e-4})
    return res, ix


def run_day(dd: DayData, cfg: BenchConfig, pin=()) -> DayResult:
    """Solve one benchmark day. Retries with LP relaxation if the strict
    min-power binaries are infeasible (e.g. tiny measured energies).
    `pin` (Iterable über 'hp'/'batt'/'wb'): Geräte auf Messbahn festnageln."""
    pin = frozenset(pin)
    res, ix = _build_and_solve(dd, cfg, binaries=True, pin=pin)
    relaxed = False
    if not res.success:
        res, ix = _build_and_solve(dd, cfg, binaries=False, pin=pin)
        relaxed = True
    if not res.success:
        raise RuntimeError(f"optimum infeasible: {res.message}")

    x = res.x
    dt = dd.dt_h
    optimum_cost = float(res.fun)
    real_cost = float(np.sum(dd.price_imp * dd.grid_import * dt
                             - dd.price_exp * dd.grid_export * dt))
    if dd.real_battery_throughput_kwh >= 0:
        # Verschleiß symmetric: Real zahlt κ auf den eigenen gemessenen Durchsatz
        real_cost += cfg.kappa * dd.real_battery_throughput_kwh
    thr = float(np.sum((x[ix["c"]] + x[ix["d"]])) * dt)
    q = optimum_cost / real_cost if real_cost != 0 else float("nan")
    return DayResult(
        optimum_cost=round(optimum_cost, 4),
        real_cost=round(real_cost, 4),
        quotient=round(q, 4),
        battery_throughput_kwh=round(thr, 3),
        solver_status=res.message,
        relaxed=relaxed,
        optimum_plan={
            "g": np.round(x[ix["g"]], 3), "e": np.round(x[ix["e"]], 3),
            "c": np.round(x[ix["c"]], 3), "d": np.round(x[ix["d"]], 3),
            "h": np.round(x[ix["h"]], 3), "w": np.round(x[ix["w"]], 3),
            "E": np.round(x[ix["E"]], 3),
        },
        optimum_cost_raw=optimum_cost,
        real_cost_raw=real_cost,
    )


def run_day_thermal(dd: DayData, cfg: BenchConfig, c_wh_k: float,
                    g_w_k: float, t_in, t_out, tol_k: float = 1.0) -> float:
    """Optimum-Kosten mit thermischem Puffer (Vorheiz-Gegenrechnung v0.18).

    Gleiches Modell wie run_day, aber der Waermemengen-Anker ist durch die
    Gebaeude-Dynamik (C, G) mit Komfortband ±tol_k um die gemessene Bahn und
    festem Tagesmittel der Raumtemperatur ersetzt. Benoetigt dd.hp_cop
    (Kennfeld). Rueckgabe: Roh-Kosten des Optimums [EUR]. binary→LP-Fallback
    wie im Normal lauf, danach einmal Bandverdopplung; bleibt die
    Gegenrechnung unerfuellbar, RuntimeError (Aufrufer: Kachel ohne
    Gegenrechnung, Tag im Index bleibt davon unberuehrt).
    """
    if dd.hp_cop is None:
        raise ValueError("thermischer Puffer benoetigt COP(t) — Kennfeld fehlt")
    ti = np.asarray(t_in, float)
    to = np.asarray(t_out, float)
    if ti.size != dd.n or to.size != dd.n:
        raise ValueError("Temperatur-Traces passen nicht zum Slot-Raster")
    if not (np.all(np.isfinite(ti)) and np.all(np.isfinite(to))):
        raise ValueError("Temperatur-Traces lueckenhaft")
    th = ThermalConfig(c_wh_k=float(c_wh_k), g_w_k=float(g_w_k),
                       t_in=ti, t_out=to, tol_k=float(tol_k))
    res, _ = _build_and_solve(dd, cfg, binaries=True, thermal=th)
    if not res.success:
        res, _ = _build_and_solve(dd, cfg, binaries=False, thermal=th)
    if not res.success and th.tol_k < 4.0:
        th = ThermalConfig(c_wh_k=th.c_wh_k, g_w_k=th.g_w_k, t_in=ti,
                           t_out=to, tol_k=2.0 * th.tol_k)
        res, _ = _build_and_solve(dd, cfg, binaries=False, thermal=th)
    if not res.success:
        raise RuntimeError(f"thermische Gegenrechnung nicht loesbar: {res.message}")
    return float(res.fun)


def run_day_band_eta(dd: DayData, cfg: BenchConfig, eta_fn,
                     max_iter: int = 3, tol: float = 0.005):
    """Fixpunkt-Iteration für lastabhängiges η (v0.21.0, Band-η).

    η[t] hängt von den Leistungen ab, die der Solver erst kennt — zirkulär.
    Auflösung durch Iteration, die Linearität bleibt: MILP mit Start-η (Skalar
    aus cfg) lösen → Lösungs-Leistungen c[t], d[t] → eta_fn(c, d) liefert je
    Slot (eta_c[t], eta_d[t]) → A-Matrix neu → re-loesen. Abbruch wenn
    max|Δη| < tol, spaetestens nach max_iter Loesungen.

    eta_fn: Callable (c[N], d[N]) -> (eta_c[N], eta_d[N]) — rein, ohne Seiteneffekte.
    Rueckgabe (DayResult, info): info = {iterations, history (Δη je Iteration),
    converged, eta_c, eta_d}. cfg.battery.eta_c/eta_d endet auf dem letzten η —
    nachgelagerte Loesungen (Shapley, Gegenrechnung) nutzen dasselbe Modell.
    """
    N = dd.n
    B = cfg.battery
    ec0 = float(np.mean(np.asarray(B.eta_c, dtype=float)))
    ed0 = float(np.mean(np.asarray(B.eta_d, dtype=float)))
    ec = np.full(N, ec0)
    ed = np.full(N, ed0)
    info = {"iterations": 0, "history": [], "converged": False,
            "eta_c_start": ec0, "eta_d_start": ed0}
    result = None
    for it in range(1, max_iter + 1):
        B.eta_c, B.eta_d = ec, ed
        result = run_day(dd, cfg)
        c = np.maximum(np.nan_to_num(result.optimum_plan["c"]), 0.0)
        d = np.maximum(np.nan_to_num(result.optimum_plan["d"]), 0.0)
        nc_new, nd_new = eta_fn(c, d)
        nc = np.broadcast_to(np.asarray(nc_new, dtype=float), N).copy()
        nd = np.broadcast_to(np.asarray(nd_new, dtype=float), N).copy()
        delta = float(max(np.max(np.abs(nc - ec)), np.max(np.abs(nd - ed))))
        info["iterations"] = it
        info["history"].append(round(delta, 5))
        ec, ed = nc, nd
        if delta < tol:
            info["converged"] = True
            break
    B.eta_c, B.eta_d = ec, ed
    info["eta_c"] = ec
    info["eta_d"] = ed
    if result is None:   # max_iter < 1 — defensive, normaler Lauf loest mind. 1x
        raise ValueError("run_day_band_eta: max_iter muss >= 1 sein")
    return result, info


# --- Shapley-Geräte-Anteile (Konzept v2 §2, v0.17.0) ------------------------
# K(S) = Optimumskosten, wenn die Geräte der Teilmenge S auf ihrer gemessenen
# Bahn festgenagelt sind; die übrigen bleiben frei. K(∅) = normales Optimum,
# K({alle}) = Realität (bis auf κ-Details). φ_d = gemittelter Randbeitrag über
# alle 6 Reihenfolgen — damit gilt Σφ_d = K({alle}) − K(∅) EXAKT
# (Effizienz-Axiom, die Randbeiträge teleskopieren). Die Summe wird hart gegen
# G = K_real − K_opt geprüft; weicht sie ab (inkonsistente Messbahn,
# Unerfüllbarkeit), gibt es keine Anteile.
SHAPLEY_DEVICES = ("hp", "batt", "wb")
_SHAPLEY_PERMS = (
    ("hp", "batt", "wb"), ("hp", "wb", "batt"),
    ("batt", "hp", "wb"), ("batt", "wb", "hp"),
    ("wb", "hp", "batt"), ("wb", "batt", "hp"),
)


def _solve_pinned_cost(dd: DayData, cfg: BenchConfig, pin: frozenset) -> float:
    """K(S) mit binär→LP-Fallback wie im Normal lauf."""
    res, _ = _build_and_solve(dd, cfg, binaries=True, pin=pin)
    if not res.success:
        res, _ = _build_and_solve(dd, cfg, binaries=False, pin=pin)
    if not res.success:
        raise RuntimeError(f"Teilmenge {sorted(pin)} nicht lösbar: {res.message}")
    return float(res.fun)


def shapley_split(dd: DayData, cfg: BenchConfig,
                  k_opt: float, k_real: float) -> dict:
    """Zerlegt die Lücke G = k_real − k_opt in Geräte-Anteile.

    Benötigt dd.hp_meas, dd.wb_meas, dd.batt_net. Rückgabe:
      ok=True  -> {"ok", "phi": {"hp","batt","wb"} in EUR, "gap"}
      ok=False -> {"ok", "reason"}   (keine Anteile, Grund im Log)
    """
    if dd.hp_meas is None or dd.wb_meas is None or dd.batt_net is None:
        return {"ok": False, "reason": "Messbahnen fehlen (hp_meas/wb_meas/batt_net)"}
    cache = {frozenset(): float(k_opt)}

    def K(subset):
        key = frozenset(subset)
        if key not in cache:
            cache[key] = _solve_pinned_cost(dd, cfg, key)
        return cache[key]

    try:
        K(frozenset(SHAPLEY_DEVICES))   # vorab: schlägt hier fehl, gar nicht erst mitteln
        phi = {d: 0.0 for d in SHAPLEY_DEVICES}
        for perm in _SHAPLEY_PERMS:
            acc = []
            for d in perm:
                phi[d] += K(acc + [d]) - K(acc)
                acc.append(d)
        phi = {d: v / len(_SHAPLEY_PERMS) for d, v in phi.items()}
    except RuntimeError as e:
        return {"ok": False, "reason": str(e)}
    total = sum(phi.values())
    gap = float(k_real) - float(k_opt)
    if abs(total - gap) >= 1e-6:
        return {"ok": False,
                "reason": (f"Summen-Axiom verletzt: Σφ={total:.6f} € statt "
                           f"G={gap:.6f} € (Δ={abs(total - gap):.1e} €)")}
    return {"ok": True, "phi": phi, "gap": gap}
