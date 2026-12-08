"""Tests auf die Datenaufnahme: benchmark.ha (Resampling, Trace-Aufbau).

Das MILP bekommt nur, was ha.py aus der HA-Historie macht. Ein Bias im
zeitgewichteten Mittel oder eine falsch rekonstruierte Grundlast verschiebt
das Ergebnis des Tages, ohne dass der Solver merkwuerdig wirkt — deshalb hier
getrennt vom Optimierer getestet:

  resample        — zeitgewichtetes Mittel, hold_last, Luecken, None-Werte
  _api_base       — Direkt- vs. Supervisor-Proxy-URL
  build_day_traces — Grundlast (house - hp - wb), Vorzeichen-Split des
                     Netzsignals, W->kW, Preis-Default, Wallbox-Fenster

Aufruf:  <venv-python> tests/ha_data_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import datetime as dtm
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import ha

N = 24
DT = 1.0
START = dtm.datetime(2026, 12, 8, 0, 0, 0, tzinfo=dtm.timezone.utc)
fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def t(h, m=0):
    """Zeitpunkt relativ zu START."""
    return START + dtm.timedelta(hours=h, minutes=m)


def const(v, n=N):
    """Konstante Serie: ein Punkt, hold_last traegt ihn bis zum Horizont."""
    return [(START, float(v))]


# ------------------------------------------------------- resample

print("--- resample: zeitgewichtetes Mittel ---")

r = ha.resample(const(2.0), START, N, DT)
check("R1 Konstantwert fuellt alle 24 Bins", np.all(r == 2.0), str(r[:3]))

r = ha.resample([(t(0), 1.0), (t(0, 30), 3.0)], START, 2, DT)
check("R2 Stufenwechsel halbe Stunde: Bin0 = 0.5*1 + 0.5*3 = 2.0",
      abs(r[0] - 2.0) < 1e-9, f"{r[0]}")
check("R3 Bin1 = 3.0 (hold_last traegt den letzten Wert)",
      abs(r[1] - 3.0) < 1e-9, f"{r[1]}")

# Energieerhaltung: Summe der Bins * dt muss dem zeitgewichteten Integral
# der Rohserie entsprechen — sonst verschwindet beim Resampling Energie.
# 00:00-00:15 1 kW | 00:15-01:40 2 kW | 01:40-03:00 0.5 kW | 03:00-04:00 0 kW
# = 0.25 + 1.416667*2 + 1.333333*0.5 + 0 = 3.75 kWh
stufen = [(t(0), 1.0), (t(0, 15), 2.0), (t(1, 40), 0.5), (t(3), 0.0)]
r = ha.resample(stufen, START, 4, DT)
check("R4 Bins zeitgewichtet: 1.75 / 1.5 / 0.5 / 0.0",
      np.allclose(r, [1.75, 1.5, 0.5, 0.0], atol=1e-9), str(r))
check("R5 Energieerhaltung: Summe*dt = 3.75 kWh",
      abs(float(np.sum(r)) * DT - 3.75) < 1e-9, f"{float(np.sum(r))}")

r = ha.resample([(t(2), 4.0)], START, 4, DT)
check("R6 Luecke am Anfang: fruehe Bins bleiben NaN",
      np.isnan(r[0]) and np.isnan(r[1]), str(r))
check("R7 ab erstem Punkt gesetzt", r[2] == 4.0 and r[3] == 4.0, str(r))

r = ha.resample([(t(0), 1.0), (t(0, 30), 2.0)], START, 2, DT, hold_last=False)
# Achtung: ohne hold_last hat der LETZTE Zustand keinen Folgezeitpunkt
# und tragt damit nichts bei — Bin0 zeigt 1.0, als waere die ganze Stunde
# beobachtet. build_day_traces nutzt immer hold_last=True, dokumentiert.
check("R8 hold_last=False: letzter Zustand faellt raus, Bin0 = 1.0",
      abs(r[0] - 1.0) < 1e-9, f"{r[0]}")
check("R9 hold_last=False: letzter Bin ohne Zustand NaN", np.isnan(r[1]), str(r))

# None = Sensor nicht verfuegbar: die Zeit zaehlt aus dem Nenner raus,
# sie wird NICHT als 0 gemittelt (sonst haette man einen Unterbiaseffekt).
r = ha.resample([(t(0), 1.0), (t(0, 30), None)], START, 2, DT)
check("R10 None-Zeit wird ignoriert, nicht als 0 gemittelt (Bin0 = 1.0)",
      abs(r[0] - 1.0) < 1e-9, f"{r[0]}")
check("R11 None am Ende -> kein hold_last, Bin1 NaN", np.isnan(r[1]), str(r))

check("R12 leere Serie -> alles NaN",
      np.all(np.isnan(ha.resample([], START, 4, DT))))

r = ha.resample(const(0.0), START, 4, DT)
check("R13 echtes 0.0 ist kein fehlender Wert", np.all(r == 0.0), str(r))

r = ha.resample([(t(-2), 5.0)], START - dtm.timedelta(hours=1), 4, DT)
check("R14 Serie vor Binstart: Ueberlapp wird abgeschnitten, Wert halt",
      np.allclose(r, 5.0, atol=1e-9), str(r))
r = ha.resample([(t(0), 5.0)], START - dtm.timedelta(hours=1), 4, DT)
check("R14b Punkt erst nach Binstart: erste Stunde bleibt NaN (kein Rueckwaerts-Fuellen)",
      np.isnan(r[0]) and r[1] == 5.0, str(r))

r = ha.resample(const(4.0), START, 8, 0.25)
check("R15 15-Minuten-Slots (dt_h=0.25) werden gefuellt", np.all(r == 4.0), str(r))
r = ha.resample([(t(0), 2.0), (t(0, 30), 6.0)], START, 4, 0.25)
check("R16 15-Min-Slot vor der Stufe = 2.0, danach 6.0",
      r[0] == 2.0 and r[1] == 2.0 and r[2] == 6.0 and r[3] == 6.0, str(r))

# ------------------------------------------------------- _api_base

print("--- _api_base: URL-Normalisierung ---")
check("B1 Host:Port ohne Pfad -> /8123/api",
      ha._api_base("http://192.168.2.144:8123") == "http://192.168.2.144:8123/api",
      ha._api_base("http://192.168.2.144:8123"))
check("B2 Schwaegstrich am Ende wird nicht doppelt",
      ha._api_base("http://192.168.2.144:8123/") == "http://192.168.2.144:8123/api",
      ha._api_base("http://192.168.2.144:8123/"))
check("B3 Supervisor-Proxy bleibt unveraendert",
      ha._api_base("http://supervisor/core/api") == "http://supervisor/core/api")
check("B4 Supervisor-Proxy mit Schwaegstrich",
      ha._api_base("http://supervisor/core/api/") == "http://supervisor/core/api")

# ------------------------------------------------------- build_day_traces

print("--- build_day_traces: Grundlast, Netz-Split, Einheiten ---")


def hist_const(**kw):
    """{entity_id: konstante Serie}; kw: pv=..., house=..., hp=..., wb=..."""
    return {f"sensor.{k}": const(v) for k, v in kw.items()}


def base_entities(**extra):
    e = {"pv": "sensor.pv", "house": "sensor.house", "hp": "sensor.hp",
         "wb": "sensor.wb", "price_imp": "sensor.price"}
    e.update(extra)
    return e


# a) Grundlast = house - hp - wb
hist = hist_const(pv=1.0, house=3.0, hp=2.0, wb=0.5, price=0.3)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G1 base_load = house - hp - wb = 0.5 kW",
      np.allclose(tr["base_load"], 0.5), str(tr["base_load"][:2]))

# b) Negativ geklemmt (Haus-Sensor kleiner als WP+Wallbox)
hist = hist_const(pv=0.0, house=1.0, hp=2.0, wb=0.5, price=0.3)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G2 base_load wird bei negativem Rest auf 0 geklemmt",
      np.allclose(tr["base_load"], 0.0), str(tr["base_load"][:2]))

# c) Grundlast-Rekonstruktion aus der Netzbilanz, wenn der Haus-Sensor fehlt
hist = hist_const(pv=2.0, hp=1.0, wb=0.5, price=0.3)
hist["sensor.net"] = const(0.5)          # +0.5 kW Import
tr = ha.build_day_traces(hist, base_entities(house=None, grid_net="sensor.net"),
                         START, N, DT)
# pv + imp - exp - hp - wb = 2 + 0.5 - 0 - 1 - 0.5 = 1.0
check("G3 Haus-Sensor fehlt: base_load aus pv+imp-exp-hp-wb = 1.0",
      np.allclose(tr["base_load"], 1.0), str(tr["base_load"][:2]))

hist = hist_const(pv=0.0, house=0.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.net"] = const(1.0)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G4 Haus-Sensor nur Nullen -> gilt als fehlend, Rekonstruktion greift",
      np.allclose(tr["base_load"], 1.0), str(tr["base_load"][:2]))

# d) Vorzeichen-Split des Netzsignals
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.net"] = [(t(0), 2.0), (t(12), -3.0)]
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G5 Netz +2 kW -> Import 2, Export 0",
      tr["imp"][0] == 2.0 and tr["exp"][0] == 0.0, f"{tr['imp'][0]}/{tr['exp'][0]}")
check("G6 Netz -3 kW -> Import 0, Export 3",
      tr["imp"][12] == 0.0 and tr["exp"][12] == 3.0, f"{tr['imp'][12]}/{tr['exp'][12]}")

# e) getrennte Import-/Export-Sensoren
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.imp"] = const(1.5)
hist["sensor.exp"] = const(0.25)
tr = ha.build_day_traces(hist, base_entities(grid_import="sensor.imp",
                                             grid_export="sensor.exp"), START, N, DT)
check("G7 getrennte Sensoren: imp/exp direkt uebernommen",
      tr["imp"][5] == 1.5 and tr["exp"][5] == 0.25, f"{tr['imp'][5]}/{tr['exp'][5]}")

# f) W -> kW Skalierung
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.hp"] = const(3200.0)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT,
                         units={"sensor.hp": "W"})
check("G8 Einheit W -> durch 1000 (3200 W = 3.2 kW)",
      abs(tr["hp"][0] - 3.2) < 1e-9, f"{tr['hp'][0]}")
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT,
                         units={"sensor.hp": "kW"})
check("G9 Einheit kW -> unskaliert", abs(tr["hp"][0] - 3200.0) < 1e-9, f"{tr['hp'][0]}")

# g) Preis-Default
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.4)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G10 ohne price_exp: Einspeisung = Arbeitspreis",
      np.allclose(tr["price_exp"], 0.4) and np.allclose(tr["price_imp"], 0.4), "")
hist["sensor.price_exp"] = const(0.07)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net",
                                             price_exp="sensor.price_exp"),
                         START, N, DT)
check("G11 mit price_exp: getrennte Einspeiseverguetung",
      np.allclose(tr["price_exp"], 0.07) and np.allclose(tr["price_imp"], 0.4), "")

# h) Wallbox-Fenster
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.wb"] = [(t(0), 0.0), (t(18), 7.4)]
hist["sensor.conn"] = [(t(0), 0.0), (t(17), 1.0)]
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net",
                                             wb_connected="sensor.conn"),
                         START, N, DT)
check("G12 Fenster aus wb_connected (>0.5)",
      not tr["window"][16] and tr["window"][17] and tr["window"][23], str(tr["window"][16:19]))
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net"), START, N, DT)
check("G13 ohne connected-Sensor: Fenster aus Ladeleistung (>0.1 kW)",
      not tr["window"][10] and tr["window"][18], str(tr["window"][10:19]))
hist["sensor.conn"] = const(0.0)     # Sensor vorhanden, aber durchgaengig 0
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net",
                                             wb_connected="sensor.conn"),
                         START, N, DT)
check("G14 connected-Sensor nur Nullen -> Rueckfall auf Ladeleistung",
      not tr["window"][10] and tr["window"][18], str(tr["window"][10:19]))

# i) NaN-Maske und Nullsetzung. Eine Luecke entsteht, wenn die Serie mit einem
# None endet (hold_last greift dann nicht) — so meldet HA einen ausgefallenen
# Sensor bis zum Tagesende.
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.imp"] = [(t(0), 1.0), (t(7), None)]     # Import ab 7 Uhr weg
hist["sensor.exp"] = const(0.0)
hist["sensor.pv"] = [(t(0), 0.0), (t(5), None)]      # PV ab 5 Uhr weg
tr = ha.build_day_traces(hist, base_entities(grid_import="sensor.imp",
                                             grid_export="sensor.exp"), START, N, DT)
check("G15 nan_mask markiert Luecken (PV ab 5, Import ab 7)",
      not tr["nan_mask"][4] and tr["nan_mask"][5] and tr["nan_mask"][7],
      str(tr["nan_mask"][4:9]))
check("G15b gueltige Stunden nicht markiert",
      not tr["nan_mask"][0] and not tr["nan_mask"][4], str(tr["nan_mask"][:8]))
check("G16 Import an NaN-Stellen auf 0 gesetzt (Qualitaets-Gate klaert sonst)",
      tr["imp"][7] == 0.0 and tr["imp"][3] == 1.0, f"{tr['imp'][7]}/{tr['imp'][3]}")
check("G17 pv an NaN-Stelle als 0 im Array (nan_to_num)",
      tr["pv"][5] == 0.0, f"{tr['pv'][5]}")
check("G17b Preis-Luecke markiert ebenfalls (Preise sind Pflicht)",
      bool(tr["nan_mask"][5]), str(tr["nan_mask"][5]))

# j) SOC optional
check("G18 ohne soc-Sensor: soc ist None",
      ha.build_day_traces(hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3),
                          base_entities(grid_net="sensor.net"), START, N, DT)["soc"] is None)
hist = hist_const(pv=0.0, house=1.0, hp=0.0, wb=0.0, price=0.3)
hist["sensor.soc"] = const(62.0)
tr = ha.build_day_traces(hist, base_entities(grid_net="sensor.net", soc="sensor.soc"),
                         START, N, DT)
check("G19 soc wird durchgereicht", np.allclose(tr["soc"], 62.0), str(tr["soc"][:2]))

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE DATENAUFNAHME-TESTS BESTANDEN")
