"""Speicher-η-Kalibrierung (benchmark.battcalib) gegen bekannte Sollwerte.

Synthetische Lade-/Entladesegmente mit exakt vorrechnbarem η (inkl. Rauschen),
alle Guards aus Konzept §1, Leistungsband-Zuordnung, 14-Tage-Aggregation und
DB-Roundtrip (store.batt_calib). Kein pytest — Skript, Exit-Code 0 = alles ok.

Aufruf:  <venv-python> tests/battcalib_test.py
"""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import battcalib, store

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


DT = 1.0 / 60.0   # 1-Minuten-Slots
CAP = 10.0        # kWh


def day_arrays(charge=None, discharge=None, n=1440):
    """Tages-Traces aus Segmenten bauen: charge/discharge = [(kW, min, ΔSOC_pp)].

    SOC springt am SegmentENDE um ΔSOC (BMS-Stufe), waehrend des Segments
    konstant — so misst find_segments exakt den vollen Sprung.
    """
    p = np.zeros(n)
    soc = np.full(n, 50.0)
    t = 0
    for direction, specs in (("c", charge or []), ("d", discharge or [])):
        for kw, minutes, d_pp in specs:
            nsl = int(minutes)
            if t + nsl + 1 >= n:
                raise ValueError("Segment passt nicht in den Tag")
            p[t:t + nsl] = kw if direction == "c" else -kw
            soc[t + nsl:] += d_pp
            t += nsl + 5   # Pause zwischen Segmenten
    return p, soc


# --- 1) Ladesegment mit bekanntem η (exakt) ---
# 2 kW über 180 min = 6 kWh AC; ΔSOC 57 pp an 10 kWh = 5,7 kWh DC -> η=0,95
p, soc = day_arrays(charge=[(2.0, 180, 57.0)])
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
check("Ladesegment erkannt", len(segs) == 1, f"{len(segs)} Segmente")
if segs:
    check("η_lade = 0,95 exakt", abs(segs[0]["eta"] - 0.95) < 1e-6,
          f"eta={segs[0]['eta']}")
    check("Segment-Richtung laden", segs[0]["dir"] == "c")
    check("ΔSOC = 57 pp", abs(segs[0]["delta_soc_pp"] - 57.0) < 1e-6)
    check("E_AC = 6 kWh", abs(segs[0]["e_ac_kwh"] - 6.0) < 1e-6)

# --- 2) Entladesegment mit bekanntem η (exakt) ---
# 1,92 kW über 120 min = 3,84 kWh AC; |ΔSOC| 40 pp = 4 kWh DC -> η=0,96
p, soc = day_arrays(discharge=[(1.92, 120, -40.0)])
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
check("Entladesegment erkannt", len(segs) == 1, f"{len(segs)} Segmente")
if segs:
    check("η_entlade = 0,96 exakt", abs(segs[0]["eta"] - 0.96) < 1e-9,
          f"eta={segs[0]['eta']}")
    check("Segment-Richtung entladen", segs[0]["dir"] == "d")

# --- 3) η_rt = η_lade · η_entlade über day_record ---
p, soc = day_arrays(charge=[(2.0, 180, 57.0)], discharge=[(1.92, 120, -40.0)])
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
rec = battcalib.day_record(segs)
check("day_record: n_lade/n_entlade", rec["n_lade"] == 1 and rec["n_entlade"] == 1)
check("day_record: eta_rt = Produkt",
      abs(rec["eta_rt"] - 0.95 * 0.96) < 1e-6, f"eta_rt={rec['eta_rt']}")

# --- 4) Rauschen auf der Leistung: η bleibt nahe am Sollwert ---
rng = np.random.default_rng(42)
p, soc = day_arrays(charge=[(2.0, 180, 57.0)])
mask = p > 0
p[mask] *= 1.0 + rng.uniform(-0.03, 0.03, int(mask.sum()))  # ±3 %
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
check("Rauschen ±3 %: ein Segment", len(segs) == 1)
if segs:
    check("Rauschen: η weicht < 1 pp ab", abs(segs[0]["eta"] - 0.95) < 0.01,
          f"eta={segs[0]['eta']}")

# --- 5) Guards ---
# 5a) Segment kürzer als 5 min
p, soc = day_arrays(charge=[(2.0, 4, 57.0)])
check("Guard: Segment < 5 min verworfen",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5b) |ΔSOC| unter 10 pp
p, soc = day_arrays(charge=[(2.0, 180, 9.0)])
check("Guard: ΔSOC < 10 pp verworfen",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5c) Leistung schwankt stark (Std/Mittel > 0,5)
p, soc = day_arrays(charge=[(2.0, 180, 57.0)])
p[0:180] = np.tile([0.4, 4.0], 90)   # Mittel 2,2 / Std 1,8 -> CV ~0,82
check("Guard: CV > 0,5 verworfen",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5d) η > 1,60 (SOC steigt weit mehr als die zugeführte Energie — Sensor-Müll)
p, soc = day_arrays(charge=[(1.0, 60, 30.0)])   # 1 kWh AC, 3 kWh DC -> η=3
check("Guard: η > 1,60 verworfen",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5e) η < 0,30 (AC-Aufwand weit über SOC-Gewinn)
p, soc = day_arrays(charge=[(4.0, 60, 10.0)])   # 4 kWh AC, 1 kWh DC -> η=0,25
check("Guard: η < 0,30 verworfen",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5j) E3DC-Fall: scheinbares η > 1,02 (SOC-Referenz < konfigurierte Kapazität)
#     wird auf Segmentebene akzeptiert — das Band [0,50;1,02] gilt auf η_rt.
p, soc = day_arrays(charge=[(2.0, 180, 65.0)])  # η_schein = 1,083
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
check("Segmentebene: η 1,08 akzeptiert (Kapazitäts-Offset)",
      len(segs) == 1 and segs[0]["eta"] > 1.02, str(segs))
# 5f) Vorzeichen-Widerspruch: laden, aber SOC fällt
p, soc = day_arrays(charge=[(2.0, 180, -57.0)])
check("Guard: Leistung/SOC-Vorzeichen widersprüchlich",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5g) NaN bricht Segment: beide Hälften scheitern an ΔSOC-/η-Guard -> 0
p, soc = day_arrays(charge=[(2.0, 180, 57.0)])
p[90] = np.nan
soc[90] = np.nan
check("Guard: NaN bricht Segment (keine gültigen Hälften)",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5h) Stiller Tag ohne Speicherfluss
p = np.zeros(1440)
soc = np.full(1440, 50.0)
check("Kein Segment ohne Speicherleistung",
      len(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)) == 0)
# 5i) Kapazität 0 (nicht konfiguriert) -> nichts
p, soc = day_arrays(charge=[(2.0, 180, 57.0)])
check("Guard: Kapazität 0 -> keine Segmente",
      len(battcalib.find_segments(p, soc, DT, 0.0, 2.2, 2.2)) == 0)

# --- 6) Leistungsband-Zuordnung (Referenz 2,2 kW konfiguriert) ---
# 0,5 kW·4 h = 2 kWh AC -> ΔSOC 18 pp bei η=0,9; Mittel/Max je Band
specs_c = [(0.5, 240, 18.0), (1.0, 120, 18.0), (1.5, 80, 18.0), (2.0, 60, 18.0)]
p, soc = day_arrays(charge=specs_c)
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
bands = sorted(s["band"] for s in segs)
check("Band-Zerlegung alle vier Bänder",
      bands == sorted(battcalib.BANDS), str(bands))
check("Band-Grenzwerte korrekt",
      [s["band"] for s in segs] == ["<25 %", "25-50 %", "50-75 %", ">75 %"],
      str([(s['p_mean'], s['band']) for s in segs]))
# ohne konfigurierte Maximalleistung: band None, Segment zählt trotzdem
segs0 = battcalib.find_segments(*day_arrays(charge=[(2.0, 180, 57.0)]),
                                DT, CAP, 0.0, 0.0)
check("Band None ohne Maximalleistung",
      len(segs0) == 1 and segs0[0]["band"] is None)

# --- 7) Aggregation über 14 Tage: Median, Gültigkeit, Bänder ---
def fake_day(d_dir, etas):
    rec = {"bands": {"c": {b: [] for b in battcalib.BANDS},
                     "d": {b: [] for b in battcalib.BANDS}}}
    for e in etas:
        rec["bands"][d_dir][battcalib.BANDS[1]].append(e)
    return rec

# 5 Lade- + 5 Entladesegmente -> gültig
recs = [fake_day("c", [0.90, 0.91, 0.92, 0.93, 0.94]),
        fake_day("d", [0.95, 0.96, 0.97])]
agg = battcalib.aggregate_rows(recs)
check("Aggregation: 5+3 -> noch ungültig (zu wenige Entladesegmente)",
      not agg["valid"])
recs.append(fake_day("d", [0.98, 0.99]))
agg = battcalib.aggregate_rows(recs)
check("Aggregation: 5 Lade + 5 Entlade -> gültig", agg["valid"])
check("Median η_lade = 0,92", abs(agg["eta_lade"] - 0.92) < 1e-9)
check("Median η_entlade = 0,97", abs(agg["eta_entlade"] - 0.97) < 1e-9)
check("η_rt = Mediane-Produkt",
      abs(agg["eta_rt"] - 0.92 * 0.97) < 1e-6, f"eta_rt={agg['eta_rt']}")
check("Zähler n_lade/n_entlade", agg["n_lade"] == 5 and agg["n_entlade"] == 5)
# Median ist robust gegen einen Ausreißer
recs.append(fake_day("c", [0.60]))
agg2 = battcalib.aggregate_rows(recs)
check("Median robust gegen Ausreißer 0,60",
      abs(agg2["eta_lade"] - 0.915) < 1e-9, f"eta_lade={agg2['eta_lade']}")
check("Band-Median mitgezählt",
      agg2["bands"]["c"]["25-50 %"] is not None)
check("Leere Aggregation: ungültig, keine η",
      not battcalib.aggregate_rows([])["valid"]
      and battcalib.aggregate_rows([])["eta_rt"] is None)
# η_rt-Bereichs-Guard: 5+5 Segmente, aber η_rt außerhalb [0,50;1,02] -> ungültig
agg_hi = battcalib.aggregate_rows([fake_day("c", [1.10] * 5),
                                   fake_day("d", [0.95] * 5)])
check("η_rt > 1,02 -> ungültig trotz 5+5",
      not agg_hi["valid"] and agg_hi["eta_rt"] > 1.02,
      f"eta_rt={agg_hi['eta_rt']}")
# Kapazitäts-Invarianz: SOC-Referenz ~9,06 kWh bei konfigurierter 10 kWh.
# Einweg-η erscheinen falsch (1,048 / 0,861), ihr Produkt ist exakt richtig.
# Wahrheit: η_ch = η_dis = 0,95 -> η_rt = 0,9025
p, soc = day_arrays(charge=[(2.0, 60, 20.96)],     # 2 kWh AC, η_app 1,048
                    discharge=[(1.9, 60, -22.07)])  # 1,9 kWh AC, η_app 0,861
rec = battcalib.day_record(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2))
check("η_rt kapazitätsinvariant (trotz Kapazitätsfehler 10 statt 9,06)",
      abs(rec["eta_rt"] - 0.9025) < 0.005, f"eta_rt={rec['eta_rt']}")

# --- 8) DB-Roundtrip: batt_calib in bench.db ---
tmp = os.path.join(tempfile.mkdtemp(), "bench.db")
con = store.store(tmp)
check("Tabelle batt_calib angelegt",
      con.execute("SELECT name FROM sqlite_master WHERE name='batt_calib'"
                  " AND type='table'").fetchone() is not None)
p, soc = day_arrays(charge=[(2.0, 180, 57.0)], discharge=[(1.92, 120, -40.0)])
rec = battcalib.day_record(battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2))
store.save_batt_calib(con, "2026-12-24", rec)
store.save_batt_calib(con, "2026-12-10", rec)   # außerhalb 14-Tage-Fenster
rows = store.batt_calib_rows(con, "2026-12-11", "2026-12-24")
check("batt_calib_rows: Fensterfilter", len(rows) == 1)
latest = store.batt_calib_latest(con)
check("batt_calib_latest: neuester Tag",
      latest["datum"] == "2026-12-24" and latest["n_lade"] == 1
      and abs(latest["eta_rt"] - rec["eta_rt"]) < 1e-9)
store.save_batt_calib(con, "2026-12-24", rec)   # INSERT OR REPLACE
check("batt_calib: REPLACE statt Duplikat",
      con.execute("SELECT COUNT(*) FROM batt_calib").fetchone()[0] == 2)
# Ende-zu-Ende: geschriebene Zeilen müssen aggregate_rows füttern (Form-
# Fallstrick: bands_json vs. day_record-Form — 25.12. real auf 144 aufgefallen)
p, soc = day_arrays(charge=[(2.0, 180, 57.0)], discharge=[(1.92, 120, -40.0)])
for iso in ("2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"):
    store.save_batt_calib(con, iso, battcalib.day_record(
        battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)))
agg_db = battcalib.aggregate_rows(
    store.batt_calib_rows(con, "2026-12-11", "2026-12-24"))
check("Ende-zu-Ende DB -> Aggregation gültig (5+5)",
      agg_db["valid"] and agg_db["n_lade"] == 5 and agg_db["n_entlade"] == 5,
      str(agg_db["n_lade"]) + "/" + str(agg_db["n_entlade"]))
check("Ende-zu-Ende η_rt = 0,95·0,96",
      abs(agg_db["eta_rt"] - 0.912) < 1e-6, f"eta_rt={agg_db['eta_rt']}")
con.close()

# --- 9) Dashboard-Messzeile (web._batt_eta_note) ---
from benchmark import web
tmp2 = os.path.join(tempfile.mkdtemp(), "bench.db")
con2 = store.store(tmp2)
check("Messzeile ohne Daten: leer", web._batt_eta_note(tmp2, 95.0) == "")
store.save_batt_calib(con2, "2026-12-24",
                      {"eta_rt": 0.912, "n_lade": 3, "n_entlade": 0, "bands": {}})
check("Messzeile zu wenig Daten",
      web._batt_eta_note(tmp2, 95.0) == " · η noch zu wenig Daten (n=3)")
store.save_batt_calib(con2, "2026-12-24",
                      {"eta_rt": 0.912, "n_lade": 12, "n_entlade": 11,
                       "bands": {}})
check("Messzeile gültig",
      web._batt_eta_note(tmp2, 95.0)
      == " · η gemessen: 91 % (Datenblatt 95 %, n=23)",
      web._batt_eta_note(tmp2, 95.0))
store.save_batt_calib(con2, "2026-12-24",
                      {"eta_rt": 1.05, "n_lade": 6, "n_entlade": 6, "bands": {}})
check("Messzeile η_rt außerhalb Band",
      web._batt_eta_note(tmp2, 95.0) == " · η Messung unplausibel (n=12)",
      web._batt_eta_note(tmp2, 95.0))
con2.close()

# --- 10) SOC je Segment + neues bands-Format (v0.21.0) ---
p, soc = day_arrays(charge=[(2.0, 180, 57.0)], discharge=[(1.92, 120, -40.0)])
segs = battcalib.find_segments(p, soc, DT, CAP, 2.2, 2.2)
sc = next(s for s in segs if s["dir"] == "c")
sd = next(s for s in segs if s["dir"] == "d")
check("Segment schreibt soc_start/soc_end (Laden 50→107)",
      sc["soc_start"] == 50.0 and sc["soc_end"] == 107.0,
      f"{sc['soc_start']}→{sc['soc_end']}")
check("Segment schreibt soc_start/soc_end (Entladen 107→67)",
      sd["soc_start"] == 107.0 and sd["soc_end"] == 67.0,
      f"{sd['soc_start']}→{sd['soc_end']}")
rec21 = battcalib.day_record(segs)
b_entry = rec21["bands"]["c"][">75 %"][0]   # 2,0 kW / 2,2 kW = 91 % -> >75 %
check("bands-Eintrag ist dict mit eta/soc_start/soc_end",
      isinstance(b_entry, dict) and set(b_entry) == {"eta", "soc_start", "soc_end"},
      str(b_entry))
# abwärtskompatibel: altes Format (nackte η) und neues (dict) gemischt
mixed = battcalib.aggregate_rows([
    {"bands": {"c": {"25-50 %": [0.90, {"eta": 0.92, "soc_start": 10.0,
                                        "soc_end": 40.0}],
                          "50-75 %": [], "<25 %": [], ">75 %": []},
               "d": {b: [] for b in battcalib.BANDS}}}])
check("aggregate_rows liest altes + neues bands-Format gemischt",
      mixed["n_lade"] == 2 and abs(mixed["bands"]["c"]["25-50 %"] - 0.91) < 1e-9,
      str(mixed["bands"]["c"]["25-50 %"]))
check("aggregate_rows liefert band-Zaehlungen bands_n",
      mixed["bands_n"]["c"]["25-50 %"] == 2
      and mixed["bands_n"]["d"][">75 %"] == 0)

# --- 11) Fallback-Leiter waehle_eta (v0.21.0) ---
# Handgebaute Aggregation: c-Band <25 % voll (n=6, η 0,80), c-Band 25-50 %
# duenn (n=2, η 0,99), c-Band 50-75 % leer; d ohne Band-Daten.
# Gesamtmedian 0,93/0,91 (gueltig), Datenblatt-Einfach-η 0,97.
lad = {"valid": True, "eta_lade": 0.93, "eta_entlade": 0.91, "eta_rt": 0.846,
       "bands": {"c": {"<25 %": 0.80, "25-50 %": 0.99,
                       "50-75 %": None, ">75 %": None},
                 "d": {b: None for b in battcalib.BANDS}},
       "bands_n": {"c": {"<25 %": 6, "25-50 %": 2, "50-75 %": 0, ">75 %": 0},
                   "d": {b: 0 for b in battcalib.BANDS}}}
check("Leiter: Band ≥5 Segmente -> Band-Median",
      abs(battcalib.waehle_eta(lad, "c", 0.3, 2.2, 0.97) - 0.80) < 1e-9)
check("Leiter: Band duenn (n<5) -> Gesamtmedian",
      abs(battcalib.waehle_eta(lad, "c", 0.8, 2.2, 0.97) - 0.93) < 1e-9)
check("Leiter: leeres Band -> Gesamtmedian",
      abs(battcalib.waehle_eta(lad, "c", 1.5, 2.2, 0.97) - 0.93) < 1e-9)
check("Leiter: Richtung ohne Band-Daten -> Gesamtmedian",
      abs(battcalib.waehle_eta(lad, "d", 1.5, 2.2, 0.97) - 0.91) < 1e-9)
lad_inv = dict(lad, valid=False)
check("Leiter: duennes Band + ungültige Aggregation -> Datenblatt",
      abs(battcalib.waehle_eta(lad_inv, "c", 0.8, 2.2, 0.97) - 0.97) < 1e-9)
check("Leiter: volles Band bleibt auch bei ungültiger Skalar-Aggregation",
      abs(battcalib.waehle_eta(lad_inv, "c", 0.3, 2.2, 0.97) - 0.80) < 1e-9)
check("Leiter: ohne Maximalleistung (p_ref=0) -> kein Band, Gesamtmedian",
      abs(battcalib.waehle_eta(lad, "c", 0.3, 0.0, 0.97) - 0.93) < 1e-9)
check("Leiter: leere Aggregation -> Datenblatt",
      abs(battcalib.waehle_eta(battcalib.aggregate_rows([]), "c", 0.3, 2.2,
                               0.97) - 0.97) < 1e-9)
# Klemmung nach oben: gemessenes η>1 (SOC-Skalenproblem, real auf 144 im
# Ladeband beobachtet) wäre im MILP Gratis-Energie — nie >1 durchlassen.
lad_hi = dict(lad)
lad_hi["bands"] = {"c": {">75 %": 1.06, "25-50 %": 0.99, "<25 %": 0.80},
                   "d": {}}
lad_hi["bands_n"] = {"c": {">75 %": 7, "25-50 %": 2, "<25 %": 6}, "d": {}}
check("Klemmung: Band-Median >1 -> η=1,0 (keine Gratis-Energie im MILP)",
      battcalib.waehle_eta(lad_hi, "c", 2.0, 2.2, 0.97) == 1.0)
lad_hi_scalar = dict(lad_hi, eta_lade=1.06)
check("Klemmung: Gesamtmedian >1 -> η=1,0",
      battcalib.waehle_eta(lad_hi_scalar, "c", 0.8, 2.2, 0.97) == 1.0)
ser = battcalib.eta_series(lad, "c", [0.3, 0.8, 1.5, 2.0], 2.2, 0.97)
check("eta_series vektorisiert == waehle_eta",
      all(abs(ser[i] - battcalib.waehle_eta(lad, "c", p, 2.2, 0.97)) < 1e-12
          for i, p in enumerate([0.3, 0.8, 1.5, 2.0])))

# --- 12) Modell: sqrt-Fix + asymmetrisches η (Summen-Axiom bleibt!) ---
from benchmark.model import (BenchConfig, BatteryConfig, DeviceLimits, DayData,
                             run_day, run_day_band_eta, shapley_split)
b_rt = BatteryConfig(capacity_kwh=10, p_charge_max=5, p_discharge_max=5,
                     eta=0.81)
check("sqrt-Fix: eta=0,81 (Rundenwert) -> eta_c = eta_d = 0,9",
      abs(b_rt.eta_c - 0.9) < 1e-12 and abs(b_rt.eta_d - 0.9) < 1e-12)
b_asym = BatteryConfig(capacity_kwh=10, p_charge_max=5, p_discharge_max=5,
                       eta_c=1.05, eta_d=0.87)   # E3DC-artig: SOC-Referenz-Offset
check("asymmetrische η bleiben unveraendert durchgereicht",
      b_asym.eta_c == 1.05 and b_asym.eta_d == 0.87)

# Shapley mit asymmetrischem η: κ=2 -> Speicher im Optimum tot, die ganze
# Lücke haengt an der WP; das Summen-Axiom muss trotzdem EXAKT gelten.
N24 = 24
P12 = np.full(N24, 0.30); P12[:6] = 0.10; P12[17:20] = 0.50
hp12 = np.zeros(N24); hp12[17:20] = 2.0
imp12 = np.full(N24, 1.0) + hp12
dd12 = DayData(pv=np.zeros(N24), base_load=np.full(N24, 1.0),
               price_imp=P12, price_exp=np.zeros(N24),
               hp_energy_kwh=6.0, wb_energy_kwh=0.0,
               wb_window=np.zeros(N24, bool),
               grid_import=imp12, grid_export=np.zeros(N24), dt_h=1.0,
               real_battery_throughput_kwh=0.0,
               hp_meas=hp12, wb_meas=np.zeros(N24), batt_net=np.zeros(N24))
c12 = BenchConfig(battery=BatteryConfig(capacity_kwh=10, p_charge_max=5,
                                        p_discharge_max=5,
                                        eta_c=0.95, eta_d=0.88),
                  hp=DeviceLimits(p_min=0.0, p_max=2.0),
                  wb=DeviceLimits(p_min=0.0, p_max=11.0), kappa=2.0)
r12 = run_day(dd12, c12)
sh12 = shapley_split(dd12, c12, r12.optimum_cost_raw, r12.real_cost_raw)
G12 = r12.real_cost_raw - r12.optimum_cost_raw
check("Shapley asymmetrisches η: ok", sh12["ok"], sh12.get("reason", ""))
check("Shapley asymmetrisches η: Summen-Axiom Σφ = G exakt",
      sh12["ok"] and abs(sum(sh12["phi"].values()) - G12) < 1e-6,
      f"Δ={abs(sum(sh12['phi'].values()) - G12):.2e}" if sh12["ok"] else "-")

# --- 13) Fixpunkt-Iteration auf synthetischem η(P) = 1 − c·P ---
# eta_fn liefert je Slot 1 − 0,02·P. Zwei Slots (billig -> teuer), eindeutige
# Lösung: Slot 0 lädt, Slot 1 entlädt. Bei preisgleichen oder flachen Tagen
# springt der Solver zwischen gleich guten Lösungen und die Iteration
# oszilliert — echte Eigenschaft des Verfahrens, kein Fehler; der Daemon hält
# das mit "max 3 + letzte η bleibt" aus und meldet es im Log.
dd13 = DayData(pv=np.zeros(2), base_load=np.ones(2),
               price_imp=np.array([0.10, 0.50]), price_exp=np.array([0.10, 0.50]),
               hp_energy_kwh=0.0, wb_energy_kwh=0.0, wb_window=np.zeros(2, bool),
               grid_import=np.ones(2), grid_export=np.zeros(2), dt_h=1.0)

def cfg13(cap=10.0, eta_c=None, eta_d=None, eta=1.0):
    return BenchConfig(battery=BatteryConfig(capacity_kwh=cap, p_charge_max=5,
                                             p_discharge_max=5, eta=eta,
                                             eta_c=eta_c, eta_d=eta_d),
                       hp=DeviceLimits(p_min=0.0, p_max=2.0),
                       wb=DeviceLimits(p_min=0.0, p_max=11.0), kappa=0.02)

def eta_fn_13(c, d):
    return (1.0 - 0.02 * c, 1.0 - 0.02 * d)

# Fall A (Volllast 5 kW): Iteration 1 sieht c=d=5 -> η=0,90; die Entladung
# wird dadurch partial (d ≈ 4,13) -> η_d steigt auf ~0,917; Iteration 3
# ändert nur noch < 0,005 -> Fixpunkt nach genau 3 Lösungen.
c13 = cfg13()
r13, info13 = run_day_band_eta(dd13, c13, eta_fn_13)
check("Iteration A: konvergiert in ≤3 Loesungen",
      info13["converged"] and info13["iterations"] <= 3,
      f"iter={info13['iterations']} Δ={info13['history']}")
check("Iteration A: letztes η ist Fixpunkt (η == eta_fn(Lösung))",
      np.max(np.abs(c13.battery.eta_c - (1.0 - 0.02 * r13.optimum_plan["c"])))
      < 0.005
      and np.max(np.abs(c13.battery.eta_d - (1.0 - 0.02 * r13.optimum_plan["d"])))
      < 0.005)
check("Iteration A: η(P) wirkt — Volllast-Slots tragen η<1",
      float(np.min(c13.battery.eta_c)) < 0.99,
      f"min eta_c={float(np.min(c13.battery.eta_c)):.3f}")
# η(P) ≠ Skalar: die partialle Entladung sieht η_d=0,917 statt 0,90 —
# anderes Ergebnis als ein stures Skalar-Modell 0,9/0,9.
r13_scalar = run_day(dd13, cfg13(eta_c=0.9, eta_d=0.9))
check("Iteration A: slot-weises η unterscheidet sich vom Skalar-η 0,9/0,9",
      abs(r13.optimum_cost - r13_scalar.optimum_cost) > 1e-4,
      f"{r13.optimum_cost} vs {r13_scalar.optimum_cost}")
# Fall B (Teillast, Kapazität 9 kWh -> c=4,5): Ladeslot selbst partial,
# η_c=0,91 != 0,90 — Konvergenz ebenfalls in 3.
c13b = cfg13(cap=9.0)
r13b, info13b = run_day_band_eta(dd13, c13b, eta_fn_13)
r13b_scalar = run_day(dd13, cfg13(cap=9.0, eta_c=0.9, eta_d=0.9))
check("Iteration B: konvergiert in ≤3 Loesungen",
      info13b["converged"] and info13b["iterations"] <= 3,
      f"iter={info13b['iterations']} Δ={info13b['history']}")
check("Iteration B: slot-weises η unterscheidet sich vom Skalar-η(0,9)",
      abs(r13b.optimum_cost - r13b_scalar.optimum_cost) > 1e-4,
      f"{r13b.optimum_cost} vs {r13b_scalar.optimum_cost}")

print()
if fails:
    print(f"{len(fails)} FEHLGESCHLAGEN: {fails}")
    sys.exit(1)
print("battcalib_test: alle Checks bestanden")
