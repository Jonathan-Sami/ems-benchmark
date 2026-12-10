"""Tests auf das Tages-Gate: benchmark.quality (quality_check).

quality.py entscheidet als EINZIGES, ob ein Tag ins Leaderboard darf. Ein
zu lockeres Gate lässt Tage mit kaputten Sensoren durch und vergiftet den
Hersteller-Vergleich; ein zu strenges Gate frisst ganze Tage (10.12. von
Jonathan nachgerechnet: halbe Tage müssen abgelehnt werden, volle durch).

Der Gate rechnet eine Energiebilanz: sum(pv + imp) vs. sum(base + hp + wb +
exp) plus batt_net_kwh (AC-seitiger Netto-Verbrauch des Speichers, vom Daemon
aus der SOC-Änderung mit asymmetrischem eta gebildet: Laden /eta, Entladen
*eta — hier als Eingabe geprüft, Formel selbst steht in daemon.run_one_day).

WICHTIGE VERTRAGSSTELLE (Q18/Q19): quality.py maskiert mit `arr * valid`.
Das ist nur sicher, wenn die Spuren keine NaN enthalten — NaN * False ist NaN,
nicht 0. build_day_traces liefert genau das (NaN-Slots werden auf 0 gesetzt),
also ist der Vertrag: sanitisierte Spuren. Q18 dokumentiert, dass der Gate bei
Bruch des Vertrags FAIL-CLOSED reagiert (ablehnen, nicht crashen, nicht
durchlassen). Q19 ist der Gegenfall: sauber sanitisiert, Maske gesetzt -> durch.

Getestet werden die Rechenpfade:
  Perfekter Tag      — ok, alle Flags numerisch korrekt
  Coverage-Gate      — 0.90 exakt, knapp drüber/drunter, Override
  Residual-Gate      — Absolut-Toleranz, prozentuale Skalierung, Grenzwert <=
  batt_net_kwh       — Netzladungstag, Entladetag, falsches Vorzeichen
  Import-Gate        — Inseltag abgelehnt, 0.5 kWh exakt durch, Override
  Preis-Gate         — price_imp komplett 0 -> abgelehnt
  hp/wb-Sanity       — negative Leistung -> abgelehnt
  Kontrakt NaN       — fail-closed bei kontraktwidrigen Spuren
  dt_h-Skalierung    — 15-Minuten-Raster skaliert kWh korrekt

Aufruf:  <venv-python> tests/quality_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import quality

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def traces(n, pv=0.0, imp=0.0, exp=0.0, base=0.0, hp=0.0, wb=0.0,
           price=0.30, mask=None):
    """Konstante Spuren wie von build_day_traces: keine NaN, Maske separat."""
    t = {k: np.full(n, float(v))
         for k, v in (("pv", pv), ("imp", imp), ("exp", exp),
                      ("base_load", base), ("hp", hp), ("wb", wb),
                      ("price_imp", price))}
    m = np.zeros(n, dtype=bool)
    if mask:
        m[list(mask)] = True
    t["nan_mask"] = m
    return t


# --- Perfekter Tag ---------------------------------------------------------
# 24 h, alles balanciert: e_in = (2+5)*24 = 168, e_out = (3+3+0+1)*24 = 168
t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3)
ok, f = quality.quality_check(t, 1.0)
check("Q1 balancierter Tag besteht", ok, str(f))
check("Q2 coverage-Flag 1.0", f["coverage"] == 1.0)
check("Q3 residual-Flag 0", f["residual_kwh"] == 0.0)
check("Q4 import-Flag 120 kWh", f["import_kwh"] == 120.0, str(f["import_kwh"]))
check("Q5 export-Flag 24 kWh", f["export_kwh"] == 24.0)
check("Q6 hp-Flag 72 kWh", f["hp_kwh"] == 72.0)
check("Q7 wb-Flag 0", f["wb_kwh"] == 0.0)
check("Q8 batt_net-Flag 0", f["batt_net_kwh"] == 0.0)

# --- Coverage-Gate ----------------------------------------------------------
# Maskierte Slots werden aus BEIDEN Seiten der Bilanz genommen; bei pro-Slot
# balancierten Spuren bleibt der Residual 0, das Gate isoliert.
t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3, mask=range(2))   # 22/24
ok, f = quality.quality_check(t, 1.0)
check("Q9 22/24 valid (0.917) besteht", ok and f["coverage"] == 0.917, str(f["coverage"]))

t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3, mask=range(3))   # 21/24
ok, f = quality.quality_check(t, 1.0)
check("Q10 21/24 valid (0.875) abgelehnt", not ok, str(f["coverage"]))

t = traces(20, pv=2, imp=5, exp=1, base=3, hp=3, mask=range(2))   # 18/20 = 0.90
ok, f = quality.quality_check(t, 1.0)
check("Q11 coverage exakt 0.90 besteht (>=)", ok, str(f["coverage"]))

t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3, mask=range(10))  # 14/24
ok, f = quality.quality_check(t, 1.0, min_coverage=0.5)
check("Q12 Override min_coverage=0.5 lässt 0.583 durch", ok, str(f["coverage"]))

# --- Residual-Gate ----------------------------------------------------------
# Toleranz = max(max_residual_kwh, max_residual_frac * max(e_in, 1.0))
t = traces(10, imp=1.0, base=0.75)          # e_in 10, e_out 7.5, Res 2.5
ok, f = quality.quality_check(t, 1.0)
check("Q13 Residual 2.5 > Absolut-Toleranz 2.0 abgelehnt", not ok,
      str(f["residual_kwh"]))

t = traces(10, imp=1.0, base=0.85)          # Res 1.5 <= 2.0
ok, f = quality.quality_check(t, 1.0)
check("Q14 Residual 1.5 innerhalb Toleranz besteht", ok, str(f["residual_kwh"]))

t = traces(100, imp=1.0, base=0.97)         # e_in 100, Res 3.0, Toleranz 8.0
ok, f = quality.quality_check(t, 1.0)
check("Q15 großer Tag: Residual 3.0 durch prozentuale Toleranz", ok,
      f"res={f['residual_kwh']} e_in=100")

t = traces(10, imp=1.0, base=0.8)           # Res exakt 2.0 == Toleranz
ok, f = quality.quality_check(t, 1.0)
check("Q16 Residual exakt an Toleranz besteht (<=)", ok, str(f["residual_kwh"]))

# --- batt_net_kwh -----------------------------------------------------------
# Netzladungstag: Speicher nimmt 3 kWh AC-seitig auf -> e_in - e_out = +3.
# Ohne batt_net-Term würde dieser Tag durchs Gate fallen (Regression aus dem
# Docstring: Billigfenster-Ladung ist kein Sensorfehler).
t = traces(10, imp=1.3, base=1.0)           # e_in 13, e_out 10, Differenz 3
ok_no, f_no = quality.quality_check(t, 1.0)
ok, f = quality.quality_check(t, 1.0, batt_net_kwh=3.0)
check("Q17 Ladetag OHNE batt_net abgelehnt", not ok_no, str(f_no["residual_kwh"]))
check("Q18 Ladetag MIT batt_net=3 besteht", ok, str(f["residual_kwh"]))

t = traces(10, imp=0.8, base=1.0)           # e_in 8, e_out 10, Differenz -2
ok, f = quality.quality_check(t, 1.0, batt_net_kwh=-2.0)
check("Q19 Entladetag batt_net=-2 besteht", ok, str(f["residual_kwh"]))
ok, f = quality.quality_check(t, 1.0, batt_net_kwh=2.0)
check("Q20 batt_net mit falschem Vorzeichen abgelehnt", not ok,
      str(f["residual_kwh"]))

# --- Import-Gate ------------------------------------------------------------
t = traces(24, pv=5, base=5, exp=0, imp=0.0)
ok, f = quality.quality_check(t, 1.0)
check("Q21 Inseltag ohne Netzimport abgelehnt", not ok, str(f["import_kwh"]))

t = traces(10, imp=0.05, base=0.05)         # import exakt 0.5 kWh
ok, f = quality.quality_check(t, 1.0)
check("Q22 import exakt 0.5 kWh besteht (>=)", ok, str(f["import_kwh"]))

t = traces(10, imp=0.04, base=0.04)         # 0.4 kWh
ok, f = quality.quality_check(t, 1.0, min_import_kwh=0.0)
check("Q23 Override min_import=0 lässt Inseltag durch", ok)

# --- Preis-Gate -------------------------------------------------------------
t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3, price=0.0)
ok, f = quality.quality_check(t, 1.0)
check("Q24 Preis komplett 0 -> abgelehnt (keine Preisdaten)", not ok)

t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3)
t["price_imp"][5] = 0.01                    # ein einziger Nicht-Null-Wert
ok, f = quality.quality_check(t, 1.0)
check("Q25 ein Nicht-Null-Preis genügt", ok)

# --- hp/wb-Sanity -----------------------------------------------------------
# negative WP-Leistung: Bilanz lässt sich durch Gegenrechnung sauber halten,
# das Sanity-Feld muss den Tag trotzdem werfen
t = traces(24, pv=2, imp=5, exp=1, base=7, hp=-1)
ok, f = quality.quality_check(t, 1.0)
check("Q26 negative hp-Leistung abgelehnt (Sanity)", not ok, str(f["hp_kwh"]))

# --- Kontrakt NaN (fail-closed) ----------------------------------------------
mask = np.zeros(24, dtype=bool)
mask[0] = True
t = traces(24, pv=2, imp=5, exp=1, base=3, hp=3)
t["pv"][0] = np.nan                          # kontraktwidrig: NaN in Spur
ok, f = quality.quality_check(t, 1.0)
check("Q27 NaN in Spur: Gate lehnt ab statt durchzulassen", not ok)
check("Q28 NaN-Fall: Flags enthalten NaN statt Unsinn",
      np.isnan(f["residual_kwh"]), str(f["residual_kwh"]))

t2 = traces(24, pv=2, imp=5, exp=1, base=3, hp=3, mask=range(1))
t2["pv"] = np.nan_to_num(t2["pv"])           # so wie build_day_traces liefert
ok, f = quality.quality_check(t2, 1.0)
check("Q29 sauber sanitisiert + Maske -> besteht", ok, str(f))

# --- dt_h-Skalierung ----------------------------------------------------------
t = traces(96, pv=2, imp=5, exp=1, base=3, hp=3)   # 15-Minuten-Raster
ok, f = quality.quality_check(t, 0.25)
check("Q30 15-Min-Raster: import 120 kWh (96*5*0.25)", ok and f["import_kwh"] == 120.0,
      str(f["import_kwh"]))
t = traces(96, imp=1.0, base=0.875)         # e_in 24, Res 3.0 kWh
ok, f = quality.quality_check(t, 0.25)
check("Q31 dt_h fließt in kWh ein (Res 3.0)", abs(f["residual_kwh"] - 3.0) < 1e-9,
      str(f["residual_kwh"]))

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE QUALITY-TESTS BESTANDEN")
