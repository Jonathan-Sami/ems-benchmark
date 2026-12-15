"""Kennfeld-DATENSATZ: alle 93 Modelle / 77 Dropdown-Modelle gegen die Laufzeit.

kennfeld_test.py (aus main) prueft einzelne Handwerte an Hybrox 8. Dieser Test
nimmt den GEGENSATZ: jede Modellreihe im ausgelieferten Datensatz muss durch
die echten Laufzeitpfade durchlaufen — sonst ist ein Modell im Dropdown sichtbar
und crasht erst, wenn jemand es waehlt. Aufgefundene und behobene Faelle:

  * 15 von 77 Dropdown-Modellen fuehren Testpunkte nur auf EINEM Vorlauf-Level
    (z. B. nur W35). Die Punktewolke ist flach, Qhull wirft QhullError — ein
    RUNTIMEError, den daemon.run_one_day nicht fing: der Tag war mit kryptischer
    Meldung verloren, ohne Verworfen-Zeile. kennfeld._interp interpoliert
    ausgeartete Wolken jetzt 1-dimensional entlang der offenen Achse.
  * Luecken in der Temperatur-Serie (History beginnt oft nach Mitternacht)
    lieferten je nach Modell entweder ValueError (2d-Pfad, vom Daemon gefangen)
    oder still NaN (1d-Pfad). cop_series verlangt jetzt vollstaendige Serien
    und scheitert einheitlich mit ValueError -> Daemon laeuft ohne Kennfeld weiter.

Aufruf:  <venv-python> tests/kennfeld_data_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))
from benchmark import kennfeld    # noqa: E402

fails = []


def check(name, cond, info=""):
    print(f"[{'ok ' if cond else 'FAIL'}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


sel = kennfeld.selectable()
db = kennfeld._load()
ids = kennfeld.model_ids()

# --- 1) Datensatz-Integritaet: jede Zeile hat, was die Laufzeit voraussetzt
ohne_id = [m for m in db.values() if not m.get("id")]
doppelt = len(ids) != len({i for i in ids})
ohne_name = [m.get("id") for m in db.values() if not m.get("hersteller") or not m.get("modell")]
falscher_typ = sorted({m.get("typ") for m in db.values()} - {"luft/wasser", "sole/wasser"})
check("eindeutige IDs, keine leeren", not ohne_id and not doppelt, f"{len(ids)} Modelle")
check("Hersteller + Modell ueberall gesetzt", not ohne_name, f"fehlt bei {ohne_name[:3]}")
check("typ nur luft/wasser oder sole/wasser", not falscher_typ, str(falscher_typ))
check("testpunkte-Liste ueberall vorhanden",
      all(isinstance(m.get("testpunkte"), list) and m["testpunkte"] for m in db.values()))

# --- 2) Dropdown-Auswahl: Selektionsregel gilt rueckwaerts
check("Dropdown nur luft/wasser",
      all(db[mid]["typ"] == "luft/wasser" for _, mid in sel))
check("Dropdown nur mit >=3 COP-Punkten",
      all(sum(1 for p in db[mid]["testpunkte"] if p.get("cop") is not None) >= 3
          for _, mid in sel))
check("Dropdown sortiert und groesser als die Haelfte",
      sel == sorted(sel) and len(sel) > len(ids) // 2, f"{len(sel)}/{len(ids)}")

# --- 3) resolve_model: jedes Label findet seine ID, Schrott keine
check("Roundtrip Label -> ID fuer jedes Dropdown-Modell",
      all(kennfeld.resolve_model(label) == mid for label, mid in sel))
check("Roundtrip ID -> ID", all(kennfeld.resolve_model(mid) == mid for _, mid in sel))
check("resolve_model('') -> ''", kennfeld.resolve_model("") == "")
check("resolve_model(None) -> ''", kennfeld.resolve_model(None) == "")
check("resolve_model(Schrott) -> ''", kennfeld.resolve_model("Phantom WP 9000 XL") == "")
check("model_brand fuer jedes Dropdown-Modell nicht leer",
      all(kennfeld.model_brand(mid) for _, mid in sel))
check("model_label setzt sich zusammen",
      kennfeld.model_label("alpha-innotec-hybrox-8") == "Alpha Innotec Hybrox 8")
check("model_label(Unbekannt) gibt Eingabe zurueck",
      kennfeld.model_label("gibt-es-nicht") == "gibt-es-nicht")

# --- 4) DER Regressionstest: ausgeartete Punktewolken (nur EIN Vorlauf-Level)
def flow_levels(mid):
    return sorted({p["T_flow_C"] for p in db[mid]["testpunkte"]
                   if p.get("cop") is not None and p.get("T_flow_C") is not None})


flach = [mid for _, mid in sel if len(flow_levels(mid)) < 2]
check("Modelle mit nur einem Vorlauf-Level im Datensatz", len(flach) >= 1,
      f"{len(flach)} von {len(sel)}")
t_sweep = np.arange(-20.0, 21.0, 1.0)
crash, nan_out, ausser_plausi = [], [], []
for mid in flach:
    try:
        c = kennfeld.cop_series(mid, t_sweep)
        if not np.all(np.isfinite(c)):
            nan_out.append(mid)
        if c.size and (c.min() < 1.2 - 1e-9 or c.max() > 7.0 + 1e-9):
            ausser_plausi.append(mid)
    except Exception as e:
        crash.append((mid, type(e).__name__))
check("flache Kennfelder craschen nicht (QhullError-frei)", not crash, str(crash[:3]))
check("flache Kennfelder liefern endliche COP", not nan_out, str(nan_out[:3]))
check("flache Kennfelder in Plausi [1.2, 7.0]", not ausser_plausi, str(ausser_plausi[:3]))

# Handprobe an einem flachen Modell: Stuetzstellen werden linear verbunden
if flach:
    mid = flach[0]
    pts = sorted((p["T_amb_C"], p["cop"]) for p in db[mid]["testpunkte"]
                 if p.get("cop") is not None)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    probe = np.array([xs[0], (xs[0] + xs[-1]) / 2.0, xs[-1]])
    c = kennfeld.cop_series(mid, probe)
    erwartet = np.interp(probe, xs, ys).clip(1.2, 7.0)
    check("flach: Zwischenwert = lineare Interpolation der Stuetzstellen",
          np.allclose(c, erwartet, atol=1e-9), f"{np.round(c, 3)} vs {np.round(erwartet, 3)}")
    check("flach: ausserhalb des Datenbereichs geklemmt",
          np.isfinite(kennfeld.cop_series(mid, np.array([-40.0, 40.0]))).all())

# --- 5) Kompletter Sweep: JEDES Dropdown-Modell durch cop_series + heizkurve
fehler = []
for label, mid in sel:
    try:
        c = kennfeld.cop_series(mid, t_sweep)
        if not np.all(np.isfinite(c)) or c.min() < 1.2 - 1e-9 or c.max() > 7.0 + 1e-9:
            fehler.append((mid, "Plausi"))
    except Exception as e:
        fehler.append((mid, f"{type(e).__name__}: {e}"[:60]))
check(f"cop_series laeuft durch alle {len(sel)} Dropdown-Modelle", not fehler, str(fehler[:3]))

fehler_flow = []
for label, mid in sel:
    try:
        kennfeld.cop_series(mid, t_sweep, t_flow=np.full(t_sweep.shape, 45.0))
    except Exception as e:
        fehler_flow.append((mid, f"{type(e).__name__}: {e}"[:60]))
check("cop_series mit gemessenem Vorlauf-Soll fuer alle Modelle",
      not fehler_flow, str(fehler_flow[:3]))

# --- 6) Monotonie ueber den ganzen Datensatz (Datenqualitaet, keine Annahme)
viol_amb, viol_flow = [], []
for label, mid in sel:
    pts = {(p["T_amb_C"], p["T_flow_C"]): p["cop"] for p in db[mid]["testpunkte"]
           if p.get("cop") is not None and p.get("T_amb_C") is not None
           and p.get("T_flow_C") is not None}
    for fl in {k[1] for k in pts}:
        col = sorted([(k[0], v) for k, v in pts.items() if k[1] == fl])
        for (t1, c1), (t2, c2) in zip(col, col[1:]):
            if t2 > t1 and c2 < c1 - 1e-9:
                viol_amb.append((mid, fl, t1, c1, t2, c2))
    for ta in {k[0] for k in pts}:
        col = sorted([(k[1], v) for k, v in pts.items() if k[0] == ta])
        for (f1, c1), (f2, c2) in zip(col, col[1:]):
            if f2 > f1 and c2 > c1 + 1e-9:
                viol_flow.append((mid, ta, f1, c1, f2, c2))
check("COP steigt mit der Aussentemperatur (alle Modelle)", not viol_amb,
      f"{len(viol_amb)} Verstoesse: {viol_amb[:2]}")
check("COP sinkt mit dem Vorlauf (alle Modelle)", not viol_flow,
      f"{len(viol_flow)} Verstoesse: {viol_flow[:2]}")

# --- 7) Luecken in der Temperatur-Serie: einheitlicher ValueError, kein NaN
hy = "alpha-innotec-hybrox-8"
try:
    c = kennfeld.cop_series(hy, np.array([5.0, np.nan, 0.0]))
    check("NaN in Aussentemperatur -> ValueError (nicht NaN)", False, f"kam: {c}")
except ValueError as e:
    check("NaN in Aussentemperatur -> ValueError", "lückenhaft" in str(e), str(e)[:60])
except Exception as e:
    check("NaN in Aussentemperatur -> ValueError", False, f"{type(e).__name__}: {e}")
try:
    kennfeld.cop_series(hy, np.array([5.0, 3.0]), t_flow=np.array([np.nan, 35.0]))
    check("NaN in Vorlauf-Soll -> ValueError", False)
except ValueError as e:
    check("NaN in Vorlauf-Soll -> ValueError", "lückenhaft" in str(e), str(e)[:60])
except Exception as e:
    check("NaN in Vorlauf-Soll -> ValueError", False, f"{type(e).__name__}: {e}")
if flach:
    try:
        kennfeld.cop_series(flach[0], np.array([5.0, np.nan]))
        check("NaN gilt auch fuer flache Kennfelder (1d-Pfad)", False)
    except ValueError:
        check("NaN gilt auch fuer flache Kennfelder (1d-Pfad)", True)
    except Exception as e:
        check("NaN gilt auch fuer flache Kennfelder (1d-Pfad)", False, type(e).__name__)

# --- 8) heizkurve: Formel und Klemmung
check("heizkurve Formel bei T_amb=0", abs(kennfeld.heizkurve(0.0, 0.5, 25.0) - 35.0) < 1e-9)
check("heizkurve klemmt nach oben (65)", float(kennfeld.heizkurve(-40.0, 1.2, 35.0)) == 65.0)
check("heizkurve klemmt nach unten (20)", float(kennfeld.heizkurve(25.0, 0.5, 20.0)) == 20.0)
check("heizkurve Vektor-faehig", kennfeld.heizkurve(np.array([-10.0, 10.0]), 0.5, 25.0).shape == (2,))

# --- 9) Modulationsgrenzen: nur sinnvolle Paare, sonst None
mod_ohne = [mid for _, mid in sel if kennfeld.modulation(mid) is None]
mod_bad = [mid for _, mid in sel
           if kennfeld.modulation(mid) and not (
               0 < kennfeld.modulation(mid)[0] <= kennfeld.modulation(mid)[1])]
check("Modulationsgrenzen entweder None oder 0 < min <= max", not mod_bad, str(mod_bad[:3]))
check("Modulationsgrenzen nicht fuer alle Modelle vorhanden (erwartet)",
      len(mod_ohne) > 0, f"{len(mod_ohne)} ohne, {len(sel) - len(mod_ohne)} mit")

# --- 10) Unbekanntes Modell wirft ValueError (Daemon-Fang)
try:
    kennfeld.cop_series("phantom", t_sweep)
    check("unbekanntes Modell -> ValueError", False)
except ValueError:
    check("unbekanntes Modell -> ValueError", True)
except Exception as e:
    check("unbekanntes Modell -> ValueError", False, type(e).__name__)

print()
if fails:
    print(f"{len(fails)} FEHLGESCHLAGEN: {fails}")
    sys.exit(1)
print("ALLE KENNFELD-DATENSATZ-TESTS BESTANDEN")
