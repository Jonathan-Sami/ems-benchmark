"""Speicher-Rundenwirkungsgrad aus Messdaten (Konzept v2 §1, v0.16.0).

Der Datenblatt-Wirkungsgrad ist höchstens ein Rundwert; η hängt aber von der
Leistung ab (Stromgesetz: fester Anteil Wirkleistung → bei Teillast schlechter).
Wir haben aber jede Minute die AC-Leistung des Speichers (Leistungsbilanz aus
der ha.py-History) und den SOC. Daraus ist η direkt messbar — Coulomb-Bilanz
auf der AC-Seite, genau der Seite, auf der das MILP rechnet;
Wechselrichterverluste sind damit automatisch enthalten.

    Ladesegment    (P > 0):  eta_lade    = C * dSOC / integral(P dt)
    Entladesegment (P < 0):  eta_entlade = integral(|P| dt) / (C * |dSOC|)
    eta_rt = eta_lade * eta_entlade

Guards gegen Müll (hier sterben solche Kalibrierungen):
  - Segment >= 5 min zusammenhängend (NaN unterbricht)
  - |dSOC| >= 10 Prozentpunkte (SOC-Auflösung ~1 % = ~48 Wh an der E3DC;
    darunter dominiert Quantisierungsrauschen)
  - Std/Mittel der Segmentleistung <= 0,5 (sonst verschmiert die Mittelung)
  - Ausreißer-η: nur 0,50 <= η_rt <= 1,02 akzeptiert. Auf SEGMENTEBENE gilt
    ein weiteres Plausibilitätsband [0,30; 1,60] — Begründung: die
    SOC-Referenzkapazität des BMS kann unter der Nennkapazität liegen. Real
    auf 144 gemessen (26.12.2026, über die E3DC-eigenen Zähler
    battery_charge/discharge_energy gegen ΔSOC): 4,34 kWh pro 100 SOC-Punkte
    (Laden 4,45, Entladen 4,19) statt 4,8 kWh Datenblatt — das BMS referenziert
    den SOC auf die angelernte Ist-Kapazität. Mit falscher Kapazität
    erscheinen die Einweg-η um den Faktor zu hoch (Laden) bzw. zu niedrig
    (Entladen); das PRODUKT η_rt = η_lade·η_entlade ist jedoch exakt
    kapazitätsinvariant (C kürzt sich raus) und bleibt korrekt gemessen.
    Anlage 144 seit 26.12.2026 auf 4,4 kWh konfiguriert (Symmetrie-Anker:
    Kapazität, die η_lade ≈ η_entlade ≈ sqrt(η_rt=0,944) ergibt, liefert 4,42);
    Ladeband-Median fiel damit von 1,056 auf 0,968 — die η≤1-Klemmung greift
    nicht mehr. Ein Segment-Guard [0,50;1,02] würde auf Anlagen mit
    Kapazitätsabweichung jeden Ladevorgang verwerfen und die Kalibrierung
    unmöglich machen, ohne Müll stärker zu filtern als Median + Band auf η_rt
    + die übrigen Guards.
  - Aggregation: Median ueber alle Segmente der letzten 14 Tage, getrennt nach
    Lade-/Entladerichtung und Leistungsband (<25 %, 25-50 %, 50-75 %, >75 %
    der konfigurierten Maximalleistung der jeweiligen Richtung)

Kein scipy, nur numpy + stdlib — das Modul läuft auch ausserhalb des Containers.
"""
from statistics import median
import numpy as np

# Leistungsband-Grenzen als Anteil der konfigurierten Maximalleistung
BANDS = ("<25 %", "25-50 %", "50-75 %", ">75 %")

# Guards (Konzept §1 — Werte sind Vertragsbestandteil, nicht Stellschrauben)
MIN_MINUTES = 5.0        # Segmentlaenge mindestens
MIN_DELTA_SOC_PP = 10.0  # |ΔSOC| mindestens in Prozentpunkten
MAX_CV = 0.5             # Std/Mittel der Leistung hoechstens
MIN_SEGMENTS_PER_DIR = 5  # Gueltigkeit: >=5 Lade- UND >=5 Entladesegmente
WINDOW_DAYS = 14          # Median ueber Segmente der letzten 14 Tage
# Plausibilitaetsband je Segment (faengt groben Sensor-Muell; die eigentliche
# η-Gueltigkeit [0,50;1,02] liegt auf dem aggregierten η_rt — siehe Docstring)
SEG_ETA_LO, SEG_ETA_HI = 0.30, 1.60
ETA_RT_LO, ETA_RT_HI = 0.50, 1.02


def _band(p_mean_abs, p_ref):
    """Leistungsband nach Mittelbetrag der Leistung / Maximalleistung."""
    if p_ref is None or p_ref <= 0:
        return None
    frac = p_mean_abs / p_ref
    if frac < 0.25:
        return BANDS[0]
    if frac < 0.50:
        return BANDS[1]
    if frac < 0.75:
        return BANDS[2]
    return BANDS[3]


def find_segments(p_batt, soc, dt_h, capacity_kwh,
                  p_max_charge=0.0, p_max_discharge=0.0,
                  min_minutes=MIN_MINUTES,
                  min_delta_soc_pp=MIN_DELTA_SOC_PP,
                  max_cv=MAX_CV,
                  eta_lo=SEG_ETA_LO, eta_hi=SEG_ETA_HI):
    """Erkennt Lade-/Entladesegmente im Tages-Trace und berechnet je Segment η.

    p_batt: Speicher-AC-Leistung [kW], >0 = laden (Leistungsbilanz des Daemons)
    soc:    Ladezustand [%], kann NaN enthalten (bricht ein Segment)
    dt_h:   Slotlaenge [h], capacity_kwh: Nennkapazitaet [kWh]
    p_max_charge / p_max_discharge: konfigurierte Maximalleistungen [kW]
        (fuer die Band-Zerlegung; 0 = Band 'None', Segmente zaehlen trotzdem)

    Gibt die Segmente als Liste von dicts zurueck, die alle Guards passiert
    haben: {dir, start, end, minutes, delta_soc_pp, e_ac_kwh, p_mean, eta, band}
    """
    p = np.asarray(p_batt, dtype=float)
    s = np.asarray(soc, dtype=float)
    n = min(len(p), len(s))
    out = []
    if n == 0 or capacity_kwh <= 0:
        return out
    p, s = p[:n], s[:n]
    finite = np.isfinite(p) & np.isfinite(s)
    # Richtung je Slot: +1 laden, -1 entladen, 0 Pause/Luecke
    direction = np.zeros(n, dtype=int)
    direction[finite & (p > 0)] = 1
    direction[finite & (p < 0)] = -1
    i = 0
    while i < n:
        d = direction[i]
        if d == 0:
            i += 1
            continue
        j = i
        while j < n and direction[j] == d:
            j += 1
        seg = _evaluate(p[i:j], s, i, j, d, dt_h, capacity_kwh,
                        p_max_charge, p_max_discharge,
                        min_minutes, min_delta_soc_pp, max_cv, eta_lo, eta_hi)
        if seg is not None:
            out.append(seg)
        i = j
    return out


def _evaluate(p_run, soc, i0, i1, d, dt_h, capacity_kwh,
              p_max_charge, p_max_discharge,
              min_minutes, min_delta_soc_pp, max_cv, eta_lo, eta_hi):
    minutes = (i1 - i0) * dt_h * 60.0
    if minutes < min_minutes:
        return None
    # SOC an den Segmentgrenzen: Ende = erster Slot nach dem Segment (falls
    # vorhanden und messgueltig), sonst letzter Slot des Segments.
    soc_start = soc[i0]
    soc_end = soc[i1] if i1 < len(soc) and np.isfinite(soc[i1]) else soc[i1 - 1]
    if not (np.isfinite(soc_start) and np.isfinite(soc_end)):
        return None
    d_soc_pp = float(soc_end - soc_start)
    if abs(d_soc_pp) < min_delta_soc_pp:
        return None
    # Vorzeichenprobe: Ladesegment muss SOC heben, Entladesegment senken
    if d > 0 and d_soc_pp <= 0:
        return None
    if d < 0 and d_soc_pp >= 0:
        return None
    p_mean_abs = float(np.mean(np.abs(p_run)))
    if p_mean_abs <= 0:
        return None
    # Streuung der Leistung: Std/Mittel (Konzept: >0,5 -> Mittelung verschmiert)
    if float(np.std(p_run)) / p_mean_abs > max_cv:
        return None
    e_ac = float(np.sum(p_run)) * dt_h  # kWh, vorzeichenbehaftet
    if d > 0 and e_ac <= 0:
        return None
    if d < 0 and e_ac >= 0:
        return None
    cap_e = capacity_kwh * abs(d_soc_pp) / 100.0  # umgesetzte DC-Energie [kWh]
    if d > 0:
        eta = cap_e / e_ac            # C*dSOC / integral(P dt)
    else:
        eta = abs(e_ac) / cap_e       # integral(|P| dt) / (C*|dSOC|)
    if not (eta_lo <= eta <= eta_hi):
        return None
    p_ref = p_max_charge if d > 0 else p_max_discharge
    if not p_ref:
        p_ref = p_max_discharge if d > 0 else p_max_charge
    return {
        "dir": "c" if d > 0 else "d",
        "start": int(i0), "end": int(i1),
        "minutes": round(minutes, 1),
        "delta_soc_pp": round(d_soc_pp, 2),
        "soc_start": round(float(soc_start), 2),
        "soc_end": round(float(soc_end), 2),
        "e_ac_kwh": round(abs(e_ac), 4),
        "p_mean": round(p_mean_abs, 3),
        "eta": round(eta, 4),
        "band": _band(p_mean_abs, p_ref),
    }


def day_record(segments):
    """Tages-Zusammenfassung fuer die Tabelle batt_calib.

    eta_lade/eta_entlade = Mediane des Tages, eta_rt = Produkt (nur wenn beide
    Richtungen vorhanden). bands = je Richtung und Band die Segmente — ab
    v0.21.0 als dicts {eta, soc_start, soc_end} (vorher nackte η-Werte;
    aggregate_rows liest beide Formen). Daraus bildet aggregate_rows die
    Mediane ueber das Aggregationsfenster.
    """
    rec = {"eta_lade": None, "eta_entlade": None, "eta_rt": None,
           "n_lade": 0, "n_entlade": 0,
           "bands": {"c": {b: [] for b in BANDS}, "d": {b: [] for b in BANDS}}}
    for s in segments:
        d = s["dir"]
        rec["n_lade" if d == "c" else "n_entlade"] += 1
        if s["band"]:
            rec["bands"][d][s["band"]].append(
                {"eta": s["eta"], "soc_start": s.get("soc_start"),
                 "soc_end": s.get("soc_end")})
    cl = [s["eta"] for s in segments if s["dir"] == "c"]
    dl = [s["eta"] for s in segments if s["dir"] == "d"]
    if cl:
        rec["eta_lade"] = round(float(median(cl)), 4)
    if dl:
        rec["eta_entlade"] = round(float(median(dl)), 4)
    if cl and dl:
        rec["eta_rt"] = round(rec["eta_lade"] * rec["eta_entlade"], 4)
    return rec


def _seg_eta(v):
    """η aus einem bands-Eintrag — altes Format (nackte Zahl) und neues
    (dict mit eta) — abwaertskompatibel."""
    return v["eta"] if isinstance(v, dict) else v


def aggregate_rows(records, min_per_dir=MIN_SEGMENTS_PER_DIR):
    """Aggregation ueber Tagesdatensaetze (Skalar-Fenster 14 Tage, Bänder 90 Tage).

    records: Liste von day_record-artigen dicts (bands-Struktur aus
    bands_json; altes und neues Segment-Format, siehe _seg_eta). Gibt dict mit
    Mediane eta_lade/eta_entlade/eta_rt, Anzahlungen, Band-Medianen (bands) und
    Band-Zaehlungen (bands_n) zurueck; valid nur bei >=5 Lade- UND >=5
    Entladesegmenten.
    """
    etas = {"c": [], "d": []}
    band_etas = {"c": {b: [] for b in BANDS}, "d": {b: [] for b in BANDS}}
    for rec in records or []:
        bands = rec.get("bands") or {}
        for d in ("c", "d"):
            for b in BANDS:
                vals = (bands.get(d) or {}).get(b) or []
                vals = [_seg_eta(v) for v in vals]
                band_etas[d][b].extend(vals)
                etas[d].extend(vals)
    n_lade, n_entlade = len(etas["c"]), len(etas["d"])
    eta_lade = round(float(median(etas["c"])), 4) if etas["c"] else None
    eta_entlade = round(float(median(etas["d"])), 4) if etas["d"] else None
    eta_rt = (round(eta_lade * eta_entlade, 4)
              if eta_lade is not None and eta_entlade is not None else None)
    # Konzept-Guard auf dem kapazitätsinvarianten Endwert: η_rt nur in
    # [0,50; 1,02] gueltig (Ausreißer-η verwerfen).
    rt_ok = eta_rt is not None and ETA_RT_LO <= eta_rt <= ETA_RT_HI
    return {
        "eta_lade": eta_lade,
        "eta_entlade": eta_entlade,
        "eta_rt": eta_rt,
        "n_lade": n_lade,
        "n_entlade": n_entlade,
        "valid": rt_ok and n_lade >= min_per_dir and n_entlade >= min_per_dir,
        "bands": {d: {b: (round(float(median(v)), 4) if v else None)
                      for b, v in band_etas[d].items()} for d in ("c", "d")},
        "bands_n": {d: {b: len(v) for b, v in band_etas[d].items()}
                    for d in ("c", "d")},
    }


# --- Band-η mit Fallback-Leiter (v0.21.0) ------------------------------------
# Band-η ist nur so gut wie seine Datenbasis: ein Band mit 1-2 Segmenten ist
# Rauschen. Stufen: Band-Median (ab MIN_BAND_SEGMENTS Segmenten) → Gesamtmedian
# (nur wenn die Skalar-Aggregation gueltig ist) → Datenblatt-Wert.
MIN_BAND_SEGMENTS = 5
BAND_WINDOW_DAYS = 90   # Bänder brauchen mehr Daten als der Skalar-Median


def waehle_eta(agg, direction, p_abs, p_ref, fallback_eta,
               min_band=MIN_BAND_SEGMENTS):
    """η für einen Slot mit Leistungsband p_abs/p_ref (Fallback-Leiter).

    agg: aggregate_rows-Ergebnis (Bänder aus dem 90-Tage-Fenster, Skalar-
    Mediane aus dem 14-Tage-Fenster — der Daemon baut die merged-Aggregation).
    direction 'c' (laden) / 'd' (entladen); p_abs = |Leistung| [kW],
    p_ref = konfigurierte Maximalleistung der Richtung; fallback_eta =
    Datenblatt-Einfach-η. Rueckgabe: einfache η [—], nach oben auf 1,0
    begrenzt: ein gemessenes η>1 (SOC-Skalen-/Sensorproblem, real auf 144
    beobachtet) wäre im MILP Gratis-Energie — der Solver lädt damit verlustfrei
    und schüttet die Arbitrage auf. Die Rohwerte bleiben in batt_calib erhalten.
    """
    band = _band(float(p_abs), p_ref) if p_ref else None
    if band is not None and agg:
        n = ((agg.get("bands_n") or {}).get(direction) or {}).get(band) or 0
        eta_b = ((agg.get("bands") or {}).get(direction) or {}).get(band)
        if n >= min_band and eta_b is not None:
            return min(float(eta_b), 1.0)
    if agg and agg.get("valid"):
        med = agg.get("eta_lade") if direction == "c" else agg.get("eta_entlade")
        if med is not None:
            return min(float(med), 1.0)
    return float(fallback_eta)


def eta_series(agg, direction, p_abs_arr, p_ref, fallback_eta,
               min_band=MIN_BAND_SEGMENTS):
    """waehle_eta vektorisiert ueber alle Slots einer Richtung."""
    return np.array([waehle_eta(agg, direction, float(p), p_ref,
                                fallback_eta, min_band)
                     for p in np.asarray(p_abs_arr, dtype=float)])
