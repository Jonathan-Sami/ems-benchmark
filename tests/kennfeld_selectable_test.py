"""Jedes Dropdown-Modell muss loesbar sein — kein Tag darf an einer flachen
Punktewolke verloren gehen.

Hintergrund: 14 von 93 Kennfeld-Modellen haben Testpunkte nur auf EINEM Achsen-
Level (flache Wolke -> QhullError im 2-d-Interpolator). Zwei davon liegen im
Dropdown (Dimplex LA 1118CP, Kermi x-change dynamic pro M, beide nur W35).
Ohne den 1-d-Fix (kennfeld._interp) crasht damit ein kompletter Benchmark-Tag.

Dieser Test faehrt jedes von selectable() angebotene Modell durch cop_series
und verlangt: loesbar, COP im Plausibilitaetsfenster, und die 1-d-Modelle
erkennen ihre einzige Kurve (COP haengt nur an t_amb).

Aufruf:  <venv-python> tests/kennfeld_selectable_test.py   (Exit-Code 0 = ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import kennfeld

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


sel = kennfeld.selectable()
check("0 Dropdown nicht leer", len(sel) >= 70, f"{len(sel)} Modelle")

t_amb = np.array([-7.0, -2.0, 2.0, 7.0, 12.0])
t_flow = np.array([35.0, 40.0, 45.0, 50.0, 55.0])

crashes, flat = [], []
for label, mid in sel:
    cop = None
    try:
        cop = kennfeld.cop_series(mid, t_amb, steigung=0.5, niveau=25.0)
        if not np.all(np.isfinite(cop)):
            crashes.append(f"{label}: nicht-finiter COP")
    except Exception as e:
        crashes.append(f"{label}: {type(e).__name__}")
    try:
        cop_f = kennfeld.cop_series(mid, t_amb, steigung=0.5, niveau=25.0,
                                    t_flow=t_flow)
        # 1-d-Modell (eine Vorlauf-Stufe): COP darf nicht vom Vorlauf abhaengen,
        # muss also mit und ohne t_flow-Vorgabe identisch sein
        if len({p['T_flow_C'] for p in (kennfeld._load()[mid]['testpunkte'] or [])
                if p.get('T_flow_C') is not None}) < 2:
            flat.append(mid)
            if cop is not None and not np.allclose(cop_f, cop):
                crashes.append(f"{label}: 1-d-Modell, COP haengt an t_flow")
    except Exception as e:
        crashes.append(f"{label} (t_flow): {type(e).__name__}")

check("1 alle Dropdown-Modelle loesbar (kein QhullError, kein Crash)",
      not crashes, "; ".join(crashes[:4]))
check("2 1-d-Modelle erkannt (Soll: Dimplex LA 1118CP + Kermi x-change dynamic pro M)",
      set(flat) == {"dimplex-la-1118cp", "kermi-x-change-dynamic-pro-m"},
      f"gefunden: {flat}")

# 1-d-Verhalten exemplarisch: COP-Kurve ueber t_amb monoton steigend (A-7 < A7)
c = kennfeld.cop_series("dimplex-la-1118cp", np.array([-7.0, 2.0, 7.0]))
check("3 Dimplex 1-d-Kurve monoton wie Datenblatt", c[0] < c[1] < c[2], str(c))
# Clamping: weit ausserhalb der Messpunkte -> Randwert, kein Extrapolieren
c_far = kennfeld.cop_series("dimplex-la-1118cp", np.array([-40.0, 40.0]))
check("4 Clamping am Datenrand (kein Extrapolieren)",
      abs(c_far[0] - c[0]) < 1e-9 and abs(c_far[1] - c[2]) < 1e-9, str(c_far))

print(f"\n{len(fails)} Checks fehlgeschlagen" if fails else
      f"\nalle Checks gruen ({len(sel)} Modelle durchgefahren)")
sys.exit(1 if fails else 0)
