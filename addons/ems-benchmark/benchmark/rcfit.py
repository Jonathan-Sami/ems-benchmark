"""RC-Vorheiz-Analyse (Konzept v2 §3, v0.18.0) — rein informativ, NICHT im Index.

Modell des Gebäudes als thermischer Tiefpass erster Ordnung:

    C · dT_in/dt = Q_th(t) − G · (T_in(t) − T_out(t))

    C [Wh/K]  thermische Kapazität des Gebäudes
    G [W/K]   Transmissions-Verlustleistung
    Q_th [W]  WP-Wärmeleistung = elektrischer Strom × COP(t) aus dem Kennfeld
              (kein Kennfeld -> Q_th = 0, ohne Wärmeeintrag ist C nicht messbar)

Least-Squares: die diskretisierte DGL wird über NICHT-überlappende Blöcke
(Default 30 min) aufsummiert und ohne Achsenabschnitt regressiert:

    y_b  = T_in[end] − T_in[start]        [K]
    x1_b = Σ Q_th·dt                       [Wh]
    x2_b = −Σ (T_in − T_out)·dt            [K·h]
    C·y_b = x1_b + G·x2_b   ⇔   y_b = a·x1_b + b·x2_b  mit  a = 1/C,  b = G/C

Die Regression ist linear in (a, b); C = 1/a und G = b/a werden danach
zurückgerechnet. (Achtung Fallstrick: C und G sind NICHT direkt die
Regressionkoeffizienten — C multipliziert die linke Seite.)

Warum Block-Summe und nicht Slot-für-Slot-Ableitung: Raumtemperatur-Sensoren
haben typisch 0,1–0,5 K Auflösung — die Ableitung eines quantisierten Signals
ist fast reines Rauschen. Über einen 30-min-Block ist der Quantisierungsfehler
(±0,5 K) klein gegen das Signal (üblich 0,3–1,5 K). Die Blöcke sind
nicht-überlappend, damit die Normalengleichungs-Momente unverzerrt additiv
über Tage werden (2×2-System, pro Tag nur ~10 Zahlen in der DB).

Was das Modell NICHT enthält: solare Gewinne, Abwärme von Personen/Geräten
(Konzept §3: 0,5–2 kW). Sie erscheinen als Positiv-Rest und drücken R² —
genau dafür ist die R²-Hürde da: passt das RC-Modell nicht (R² ≤ 0,7), gibt
es keine Analyse, statt einer erfundenen Zahl.

Guards (Konzept §3 — Werte sind Vertragsbestandteil):
  - R² > 0,7 auf der Block-Regression
  - ≥ 24 Heizstunden (Q_th > 500 W) im Fenster
  - Plausibilitätsband C ∈ [500; 200000] Wh/K, G ∈ [1; 1000] W/K
  - Fenster: 14 Tage (wie battcalib)
"""
import numpy as np

# Guards (Konzept §3)
R2_GATE = 0.7
MIN_HEAT_HOURS = 24.0
WINDOW_DAYS = 14
BLOCK_MIN = 30.0          # Blocklänge für die Aggregation [min]
HEAT_ON_W = 500.0         # Q_th über diesem Wert zählt als Heizbetrieb [W]
C_LO, C_HI = 500.0, 200000.0     # Plausibilitätsband C [Wh/K]
G_LO, G_HI = 1.0, 1000.0         # Plausibilitätsband G [W/K]
# Toleranz auf die mittlere Raumtemperatur der Gegenrechnung [K] — verhindert,
# dass die Gegenrechnung durch Komfortsenkung (nicht Zeitverschiebung) spart.
MEAN_TOL_K = 0.05


def day_moments(hp_kw, cop, t_in, t_out, dt_h, block_min=BLOCK_MIN):
    """Sufficient Statistics eines Tages für die RC-Regression.

    hp_kw: WP-Strom [kW] (NaN-frei, aus ha.build_day_traces)
    cop:   COP je Slot oder None (kein Kennfeld -> Q_th = 0)
    t_in:  Raumtemperatur [°C] (NaN möglich, Lücken blockieren Blöcke)
    t_out: Außentemperatur [°C] (NaN möglich)
    dt_h:  Slotlänge [h]

    Rückgabe dict mit Momenten + heat_hours + n_blocks, oder None wenn der
    Tag nichts beiträgt (keine Blöcke). Die Momente sind über Tage additiv.
    """
    hp_kw = np.asarray(hp_kw, float)
    n = hp_kw.size
    if n == 0 or t_in is None or t_out is None:
        return None
    t_in = np.asarray(t_in, float)
    t_out = np.asarray(t_out, float)
    q_w = hp_kw * 1000.0 * (np.asarray(cop, float) if cop is not None else 1.0)
    if cop is None:
        q_w = np.zeros(n)          # ohne Kennfeld: Wärmeeintrag unbekannt -> 0
    q_w = np.nan_to_num(q_w, nan=0.0)
    ok = np.isfinite(t_in) & np.isfinite(t_out)
    k = max(2, int(round(block_min / 60.0 / dt_h)))
    m = {k_: 0.0 for k_ in ("x1x1", "x1x2", "x2x2", "x1y", "x2y", "yy",
                            "x1", "x2", "y")}
    n_blocks = 0
    heat_hours = 0.0
    for s in range(0, n - k, k):
        e = s + k                       # Block [s, e), Temperatur-Endpunkt e
        if e >= n or not ok[s:e + 1].all():
            continue
        y = float(t_in[e] - t_in[s])
        x1 = float(np.sum(q_w[s:e])) * dt_h          # Wh
        x2 = -float(np.sum(t_in[s:e] - t_out[s:e])) * dt_h   # K·h
        heat_hours += float(np.sum(q_w[s:e] > HEAT_ON_W)) * dt_h
        m["x1x1"] += x1 * x1
        m["x1x2"] += x1 * x2
        m["x2x2"] += x2 * x2
        m["x1y"] += x1 * y
        m["x2y"] += x2 * y
        m["yy"] += y * y
        m["x1"] += x1
        m["x2"] += x2
        m["y"] += y
        n_blocks += 1
    if n_blocks == 0:
        return None
    return {"m": m, "heat_hours": heat_hours, "n_blocks": n_blocks}


def fit_from_rows(rows):
    """Aggregiert Tages-Momente (rc_fit_rows) und löst die 2×2-Normalengleichung.

    Rückgabe: {"ok": bool, "reason": str, "c_wh_k", "g_w_k", "r2",
               "heat_hours", "n_blocks"}
    ok=True nur wenn alle Guards aus Konzept §3 erfüllt sind.
    """
    out = {"ok": False, "reason": "keine Daten", "c_wh_k": None, "g_w_k": None,
           "r2": None, "heat_hours": 0.0, "n_blocks": 0}
    recs = [r for r in rows if r and r.get("m")]
    if not recs:
        return out
    keys = ("x1x1", "x1x2", "x2x2", "x1y", "x2y", "yy", "x1", "x2", "y")
    m = {k_: sum(float(r["m"].get(k_, 0.0)) for r in recs) for k_ in keys}
    n = sum(int(r.get("n_blocks", 0)) for r in recs)
    heat_hours = sum(float(r.get("heat_hours", 0.0)) for r in recs)
    out["n_blocks"] = n
    out["heat_hours"] = heat_hours
    if n < 8:
        out["reason"] = f"zu wenige Datenblöcke ({n})"
        return out
    if m["x1x1"] <= 1e-9:
        out["reason"] = "kein Kennfeld — Wärmeeintrag Q_th unbekannt"
        return out
    det = m["x1x1"] * m["x2x2"] - m["x1x2"] ** 2
    if det <= 1e-9:
        out["reason"] = "Regression ausgeartet (kein Heiz-/Temperatur-Wechsel)"
        return out
    # Normalengleichung für (a, b) aus y = a·x1 + b·x2, dann C = 1/a, G = b/a
    a = (m["x2x2"] * m["x1y"] - m["x1x2"] * m["x2y"]) / det
    b = (m["x1x1"] * m["x2y"] - m["x1x2"] * m["x1y"]) / det
    if a <= 1e-12:
        out["reason"] = "kein positiver Wärme-Zusammenhang (C ≤ 0)"
        return out
    c = 1.0 / a
    g = b / a
    out["c_wh_k"], out["g_w_k"] = c, g
    # R² aus den Momenten: SS_res = Σ(y − a·x1 − b·x2)², SS_tot = yy − (Σy)²/n
    ss_res = (m["yy"] - 2 * a * m["x1y"] - 2 * b * m["x2y"]
              + a * a * m["x1x1"] + 2 * a * b * m["x1x2"] + b * b * m["x2x2"])
    ss_tot = m["yy"] - m["y"] ** 2 / n
    if ss_tot <= 1e-12:
        out["reason"] = "Raumtemperatur ohne Änderung — nichts zu messen"
        return out
    r2 = 1.0 - ss_res / ss_tot
    out["r2"] = r2
    if not (C_LO <= c <= C_HI):
        out["reason"] = f"C unplausibel ({c:.0f} Wh/K)"
        return out
    if not (G_LO <= g <= G_HI):
        out["reason"] = f"G unplausibel ({g:.0f} W/K)"
        return out
    if heat_hours < MIN_HEAT_HOURS:
        out["reason"] = (f"Heizstunden {heat_hours:.1f} < "
                         f"{MIN_HEAT_HOURS:.0f} im {WINDOW_DAYS}-Tage-Fenster")
        return out
    if r2 <= R2_GATE:
        out["reason"] = f"R² {r2:.2f} ≤ {R2_GATE}"
        return out
    out["ok"] = True
    out["reason"] = ""
    return out
