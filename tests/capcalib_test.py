"""Batteriekapazitaets-Messung (benchmark.capcalib) gegen bekannte Sollwerte.

Synthetische Traces mit bekannter Ist-Kapazitaet C_true und Richtungs-Wirkungs-
graden: das BMS referenziert den SOC auf C_true (real beobachtetes Verhalten),
die AC-Energie folgt E_lade = C_true*delta/eta_c bzw. E_entlade = C_true*delta*
eta_d. Erwartet: Rueckgabe der Kapazitaet auf <5 %, Guard- und Gueltigkeits-
Verhalten, Nicht-Zirkularitaet (Anker darf das Joint-Ergebnis nicht verzerren),
Degradations-Drift im rollenden Fenster, DB-Roundtrip, Nennwert-Lookup.

Kein pytest — Skript, Exit-Code 0 = alles ok.
Aufruf:  <venv-python> tests/capcalib_test.py
"""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import battcalib, capcalib, store, web

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


DT = 1.0 / 60.0   # 1-Minuten-Slots


def day(charge=(), discharge=(), soc0=40.0, cap_true=10.0,
        eta_c=0.96, eta_d=0.95, noise=0.0, seed=7, n=1440):
    """Tages-Trace aus der Physik bauen: vorgegebene Lade-/Entlade-Segmente
    (kW, Minuten) setzen den SOC-Sprung auf der C_true-Skala des BMS.

    charge/discharge: [(kW, min)] — SOC springt am SegmentENDE (BMS-Stufe).
    noise: relative Slot-Toernung der Leistung (Seed fest -> reproduzierbar);
    der SOC folgt dem tatsächlichen Integral, nicht dem Nennwert.
    """
    rng = np.random.default_rng(seed)
    p = np.zeros(n)
    soc = np.full(n, soc0)
    t = 0
    for kw, minutes, sign in ([ (kw, m, +1) for kw, m in charge ]
                              + [(kw, m, -1) for kw, m in discharge]):
        if noise:
            vals = kw * (1.0 + rng.uniform(-noise, noise, minutes))
        else:
            vals = np.full(minutes, kw)
        e = float(vals.sum()) / 60.0          # AC-Energie des Segments [kWh]
        p[t:t + minutes] = sign * vals
        d_pp = 100.0 * (e * eta_c / cap_true if sign > 0
                        else e / (cap_true * eta_d))
        soc[t + minutes:] += sign * d_pp
        t += minutes + 6
    return p, np.clip(soc, 0.0, 100.0)


def segs_of(p, soc, anchor, pc=2.2, pd=2.2):
    return capcalib.find_segments(p, soc, DT, anchor, pc, pd)


# --- 1) Joint-Schaetzung: exakte Rueckgabe von C_true ------------------------
# 14 Tage mit je 3 Lade- und 3 Entladesegmenten, C_true = 10 kWh,
# eta_c=0,96 eta_d=0,95 (asymmetrisch — Joint braucht keinen η-Eingang!)
p, soc = day(charge=[(2.0, 60), (1.5, 90), (2.2, 45)],
             discharge=[(1.8, 60), (1.2, 90), (2.0, 40)],
             cap_true=10.0)
recs = [capcalib.day_record(segs_of(p, soc, 10.0)) for _ in range(14)]
agg = capcalib.estimate(recs, anchor_cap=10.0, eta_rt=0.96 * 0.95)
check("Joint gueltig (>=10 Segmente)", agg["gueltig"], agg["grund"])
check("Joint-Methode gewaehlt", agg["methode"] == "joint",
      f"methode={agg['methode']}")
err = abs(agg["c_joint"] - 10.0) / 10.0
check("C_joint = 10 kWh (Fehler < 1 %)", err < 0.01,
      f"C={agg['c_joint']}, Fehler {err * 100:.2f} %")

# --- 2) Nicht-Zirkularitaet: der Anker veraendert das Joint-Ergebnis nicht ---
agg_a = capcalib.estimate(recs, anchor_cap=8.0, eta_rt=0.912)
agg_b = capcalib.estimate(recs, anchor_cap=12.0, eta_rt=0.912)
check("Joint rechnet anker-unabhaengig (Ergebnis identisch)",
      agg_a["c_joint"] == agg["c_joint"] and agg_b["c_joint"] == agg["c_joint"],
      f"{agg_a['c_joint']} / {agg['c_joint']} / {agg_b['c_joint']}")
# Gegenprobe: der zirkulare Naiv-Ansatz (η aus battcalib mit C_konf=8) in
# C = Σ(E·η·δ)/Σ(δ²) eingesetzt MUSS ~8 kWh liefern — genau die Zirkularität,
# die capcalib mit sqrt(a·b) vermeidet.
segs8 = battcalib.find_segments(p, soc, DT, 8.0, 2.2, 2.2)
num = sum(s["e_ac_kwh"] * s["eta"] * abs(s["delta_soc_pp"]) / 100.0
          for s in segs8 if s["dir"] == "c")
den = sum((s["delta_soc_pp"] / 100.0) ** 2 for s in segs8 if s["dir"] == "c")
check("Gegenprobe: zirkulare Formel liefert nur den Anker zurueck (~8)",
      den > 0 and abs(num / den - 8.0) < 0.05, f"C_naiv={num / den:.3f}")

# --- 3) Voll-Lade-Methode: Segmente mit Ende >= 97 % -------------------------
# C_true = 9 kWh, zwei Ladesegmente, das zweite endet bei ~98,5 % (BMS-Attest).
p, soc = day(charge=[(2.0, 60), (2.08, 60)], soc0=55.0, cap_true=9.0)
segs = segs_of(p, soc, 9.0)
full = [s for s in segs if s["soc_end"] >= capcalib.FULL_SOC_END]
check("Voll-Ladesegment erkannt", len(full) == 1,
      f"soc_end={[s['soc_end'] for s in segs]}")
recs_f = [capcalib.day_record(segs) for _ in range(6)]
agg_f = capcalib.estimate(recs_f, anchor_cap=9.0, eta_rt=0.96 * 0.95)
check("Voll-Lade-Methode gewinnt", agg_f["methode"] == "voll",
      f"methode={agg_f['methode']}, n_full={agg_f['n_full']}")
err = abs(agg_f["c_full"] - 9.0) / 9.0
check("C_voll = 9 kWh (Fehler < 5 %)", err < 0.05,
      f"C={agg_f['c_full']}, Fehler {err * 100:.2f} %")

# --- 4) Guard: unplausible Kapazitaet wird abgelehnt -------------------------
# C_true = 10, Anker 4 kWh -> 10 > 4*1,2 = 4,8 -> ablehnen.
agg_g = capcalib.estimate(recs, anchor_cap=4.0, eta_rt=0.912)
check("Guard ausserhalb [0,3;1,2]x Anker lehnt ab",
      not agg_g["gueltig"] and "Guard" in agg_g["grund"], agg_g["grund"])
# Und innerhalb: Anker 9 -> 10 <= 9*1,2 = 10,8 ok
agg_g2 = capcalib.estimate(recs, anchor_cap=9.0, eta_rt=0.912)
check("Guard innerhalb laesst zu", agg_g2["gueltig"], agg_g2["grund"])

# --- 5) Gueltigkeitsschwellen -----------------------------------------------
recs_few = [capcalib.day_record(segs)]   # ein Tag: 2 Segmente, 1 Voll-Lade
agg_few = capcalib.estimate(recs_few, anchor_cap=9.0, eta_rt=0.912)
check("<5 Voll-Lade und <10 Joint: noch nicht gueltig",
      not agg_few["gueltig"] and "zu wenig" in agg_few["grund"],
      agg_few["grund"])
check("leere Records: nicht gueltig",
      not capcalib.estimate([], anchor_cap=10.0)["gueltig"])

# --- 6) Degradation: rollendes Fenster folgt dem Kapazitaets-Rueckgang -------
# 30 Tage C_true=10, dann 30 Tage C_true=8 (Stufe). Das Fenster der letzten
# 30 Tage muss ~8 kWh zeigen (Toleranz 5 %).
recs_deg = [capcalib.day_record(segs_of(
    *day(charge=[(2.0, 60), (1.5, 90)], discharge=[(1.8, 60), (1.2, 90)],
         cap_true=10.0), 10.0)) for _ in range(30)]
recs_deg += [capcalib.day_record(segs_of(
    *day(charge=[(1.6, 60), (1.2, 90)], discharge=[(1.4, 60), (1.0, 90)],
         cap_true=8.0), 10.0)) for _ in range(30)]
agg_old = capcalib.estimate(recs_deg[:30], anchor_cap=10.0, eta_rt=0.912)
agg_new = capcalib.estimate(recs_deg[30:], anchor_cap=10.0, eta_rt=0.912)
check("Fenster vor Degradation: ~10 kWh",
      agg_old["gueltig"] and abs(agg_old["kapazitaet"] - 10.0) / 10.0 < 0.05,
      f"C={agg_old['kapazitaet']}")
check("Fenster nach Degradation: ~8 kWh (Schätzung folgt)",
      agg_new["gueltig"] and abs(agg_new["kapazitaet"] - 8.0) / 8.0 < 0.05,
      f"C={agg_new['kapazitaet']}")

# --- 7) Rauschen: ±5 % Slot-Leistung -> Fehler bleibt < 5 % ------------------
recs_n = [capcalib.day_record(segs_of(
    *day(charge=[(2.0, 60), (1.5, 90), (2.2, 45)],
         discharge=[(1.8, 60), (1.2, 90), (2.0, 40)],
         cap_true=10.0, noise=0.05, seed=s), 10.0))
    for s in range(20)]
agg_n = capcalib.estimate(recs_n, anchor_cap=10.0, eta_rt=0.912)
check("Rauschen ±5 %: C-Fehler < 5 %",
      agg_n["gueltig"] and abs(agg_n["kapazitaet"] - 10.0) / 10.0 < 0.05,
      f"C={agg_n['kapazitaet']}")

# --- 8) Bootstrap ohne Anker (Kapazität nie konfiguriert) ---------------------
p_b, soc_b = day(charge=[(2.0, 60), (1.5, 90)],
                 discharge=[(1.8, 60), (1.2, 90)], cap_true=10.0)
segs_b = segs_of(p_b, soc_b, 0.0)   # Anker 0 -> neutrale Segmentierung
check("Bootstrap: Segmente ohne Anker findbar",
      len(segs_b) == 4 and abs(segs_b[0]["e_ac_kwh"] - 2.0) < 1e-9,
      f"{len(segs_b)} Segmente")
recs_b = [capcalib.day_record(segs_b) for _ in range(12)]
agg_b = capcalib.estimate(recs_b, anchor_cap=0.0, eta_rt=0.912)
check("Bootstrap: Joint ohne Anker gueltig und ~10 kWh",
      agg_b["gueltig"] and abs(agg_b["kapazitaet"] - 10.0) / 10.0 < 0.05,
      f"C={agg_b['kapazitaet']} {agg_b['grund']}")

# --- 9) rescale_agg: η_rt invariant, Bänder skaliert --------------------------
src = {"eta_lade": 1.056, "eta_entlade": 0.893, "eta_rt": 0.943,
       "valid": True, "n_lade": 6, "n_entlade": 6,
       "bands": {"c": {"<25 %": 1.06, "25-50 %": 1.05, "50-75 %": None,
                       ">75 %": 1.04},
                 "d": {"<25 %": 0.89, "25-50 %": 0.90, "50-75 %": 0.91,
                       ">75 %": None}},
       "bands_n": {"c": {}, "d": {}}}
k = 4.34 / 4.8
rs = capcalib.rescale_agg(src, k)
check("rescale: η_lade * k", abs(rs["eta_lade"] - 1.056 * k) < 1e-3,
      f"{rs['eta_lade']}")
check("rescale: η_entlade / k", abs(rs["eta_entlade"] - 0.893 / k) < 1e-3,
      f"{rs['eta_entlade']}")
check("rescale: η_rt unveraendert (Produkt invariant)",
      rs.get("eta_rt") == src["eta_rt"])
check("rescale: Band c skaliert, None bleibt None",
      abs(rs["bands"]["c"]["<25 %"] - 1.06 * k) < 1e-3
      and rs["bands"]["c"]["50-75 %"] is None)
check("rescale: Original unveraendert", src["eta_lade"] == 1.056)
check("rescale: k=1 ist Noop", capcalib.rescale_agg(src, 1.0) is src)

# --- 10) DB-Roundtrip: cap_calib in bench.db ----------------------------------
with tempfile.TemporaryDirectory() as td:
    con = store.store(os.path.join(td, "bench.db"))
    rec = capcalib.day_record(segs)
    a = capcalib.estimate([rec] * 6, anchor_cap=9.0, eta_rt=0.912)
    store.save_cap_calib(con, "2026-12-20", rec, a)
    store.save_cap_calib(con, "2026-12-21", capcalib.day_record([]),
                         capcalib.estimate([], anchor_cap=9.0))
    rows = store.cap_calib_rows(con, "2026-12-01", "2026-12-31")
    check("cap_calib Roundtrip: 2 Zeilen, Segmente zurueck",
          len(rows) == 2 and len(rows[0]["segs"]) == len(segs))
    lv = store.cap_calib_latest_valid(con)
    check("latest_valid: gueltiger Tag gefunden",
          bool(lv) and lv["datum"] == "2026-12-20"
          and lv["methode"] in ("voll", "joint"), str(lv))
    con.close()

# --- 11) Nennwert-Lookup (research/speicher) ----------------------------------
nw = capcalib.nennwert("E3-DC", 5.8)
check("Nennwert E3-DC bei 5,8 kWh: S10 E 6.5 (nutzbar 5,8)",
      bool(nw) and nw["hersteller"] == "E3DC"
      and abs(nw["nennwert_kwh"] - 5.8) < 1e-9
      and nw["nennwert_art"] == "nutzbar", str(nw))
check("Nennwert unbekannter Hersteller -> None",
      capcalib.nennwert("Fantasia-Speicher", 5.8) is None)
check("Nennwert ohne Kapazität -> None",
      capcalib.nennwert("E3DC", 0) is None)

# --- 12) Dashboard-Zustand (web._cap_state) -----------------------------------
# E3DC-Anlage mit C_true = 5,8 kWh (Nennwert der Recherche): Degradation ~0.
p12, soc12 = day(charge=[(1.3, 60), (1.3, 60)], soc0=55.0, cap_true=5.8)
segs12 = segs_of(p12, soc12, 5.8, 1.5, 1.5)
with tempfile.TemporaryDirectory() as td:
    db = os.path.join(td, "bench.db")
    con = store.store(db)
    rec = capcalib.day_record(segs12)
    a = capcalib.estimate([rec] * 6, anchor_cap=5.8, eta_rt=0.912)
    store.save_cap_calib(con, "2026-12-20", rec, a)
    store.meta_set(con, "cap_milp_last",
                   '{"datum": "2026-12-20", "grund": null}')
    opts = {"Speicher": {"Kapazität in kWh": 5.8, "Hersteller": "E3DC"}}
    st = web._cap_state(db, opts)
    check("_cap_state: status gemessen", st["status"] == "gemessen",
          f"{st['status']} {a['grund']}")
    check("_cap_state: Nennwert 5,8 + kleine Degradation",
          st["nennwert_kwh"] == 5.8 and st["degradation_pct"] is not None
          and abs(st["degradation_pct"]) < 2.0,
          f"nenn={st['nennwert_kwh']} deg={st['degradation_pct']}")
    check("_cap_note liefert Zeile", "C gemessen" in web._cap_note(st),
          web._cap_note(st))
    con.close()
    con2 = store.store(os.path.join(td, "leer.db"))
    con2.close()
    st0 = web._cap_state(os.path.join(td, "leer.db"), opts)
    check("_cap_state alte/leere DB: keine_daten",
          st0["status"] == "keine_daten")

print()
if fails:
    print(f"capcalib_test: {len(fails)} FEHLER")
    sys.exit(1)
print("capcalib_test: alle Checks bestanden")
