"""Batteriekapazität messen statt fragen (v0.24.0, EOS-inspiriert).

Die konfigurierte Kapazität ist eine Fehlerquelle — besonders bei Degradation
kennt niemand die Ist-Kapazität auf die Prozent genau, und das BMS referenziert
den SOC ohnehin auf seine angelernte Ist-Kapazität (auf 144 real gemessen:
4,34 kWh/100 pp statt 4,8 kWh Datenblatt, siehe battcalib-Docstring und
research/eos-batteriehandling.md §1.3). Wir messen die Kapazität daher aus
demselben Segment-Pool wie η (battcalib): AC-Leistungsbilanz × BMS-SOC.

Kernproblem: C und η sind gekoppelt. Ein einzelnes Intervall kann nie beide
trennen — EOS dokumentiert das wörtlich („A single interval cannot
independently identify both capacity and efficiencies", batterycapacity.py
Z. 183). Der naivste Joint-Ansatz — C-Schätzung mit η aus der v0.21-Band-
Kalibrierung — ist ZIRKULÄR und liefert exakt die konfigurierte Kapazität
zurück: battcalib misst η_c = C_konf·δ/E_ac; eingesetzt in
C = Σ(E·η_c·δ)/Σ(δ²) kürzt sich alles zu C_konf. (δ = ΔSOC-Anteil.)

Was ohne C messbar ist (δ aus BMS-SOC, E_ac gemessen):
    Lade-Pool:      E_ac = (C/η_c)·δ    → Steigung a = C/η_c
    Entlade-Pool:   E_ac =  C·η_d·δ     → Steigung b = C·η_d
Beide Steigungen sind reine Regressionen durch den Ursprung über die Segmente
— kein η-Eingang, keine Zirkularität. Das Produkt kürzt die Richtungs-η:
    a·b = C²·η_d/η_c   →   C = sqrt(a·b)  (exakt, wenn η_c = η_d)
Das ist dieselbe Physik, die η_rt = η_c·η_d kapazitätsinvariant macht — hier
umgekehrt: die Kapazität ist η-split-invariant. Weicht die Aufteilung ab
(η_c≠η_d), wirkt nur der Faktor sqrt(η_d/η_c); bei realistischen Werten
(0,95–1,00) sind das <2,5 %. Die Symmetrie-Annahme ist genau der Anker, mit
dem die Kapazität auf 144 per Hand gesetzt wurde (v0.21.1-Nachlese).

Zwei Schätzer, zwei Anker-Qualitäten:

(a) VOLL-LADESEGMENTE (Ende ≥ 97 %): Das BMS attestiert bei voller Ladung
    SOC=100 % (EOS: Anker nur vom BMS akzeptieren, soc_reference-Attest).
    Mit η_c = sqrt(η_rt) (kapazitätsinvariant aus battcalib, sonst
    sqrt(Datenblatt-Rundenwert)):  C_i = E_ac,i · η_c / δ_i,  Median.

(b) JOINT über alle Segmente: C = sqrt(a·b) aus den obigen Steigungen.
    Braucht beide Richtungen, braucht gar kein η.

Guards (diese Kalibrierungen sterben an fehlenden Guards):
  - Segmente = exakt der battcalib-Pool (gleiche Disziplin: ≥5 min,
    |ΔSOC| ≥ 10 pp, Std/Mittel ≤ 0,5, Vorzeichenprobe).
  - Plausibilität gegen Anker: abgelehnt außerhalb [0,3; 1,2]× des Ankers
    (Anker = konfigurierte Kapazität, sonst letzter gültiger Messwert),
    Grund wird geloggt. Ohne jeden Anker (Kapazität nie konfiguriert) entfällt
    der relative Guard; absolute Plausibilität 0,5–200 kWh bleibt.
  - Gültigkeit: ≥5 Voll-Ladesegmente ODER ≥10 Joint-Segmente (beide
    Richtungen) im 90-Tage-Fenster.
  - Aggregation Median (Voll-Lade) bzw. gepoolte Regression über das Fenster
    — „Median über Wochen" aus dem Auftrag; Degradation folgt über das
    rollende Fenster.

Einbau: gültige Messkapazität ersetzt die konfigurierte im MILP (Anker für
SOC→kWh-Umrechnung). Die Einweg-η aus battcalib wurden mit C_konf gerechnet
und müssen konsistent skaliert werden: η_c' = η_c·k, η_d' = η_d/k mit
k = C_gemessen/C_konf (η_rt bleibt invariant) — sonst rechnet das MILP mit
zwei verschiedenen Kapazitäten gleichzeitig (SOC-Dynamik: η_c/C muss
physikalisch konsistent sein). Siehe rescale_agg().

Kein scipy, nur numpy + stdlib — läuft auch außerhalb des Containers.
"""
import json
import math
import os
import re
from statistics import median

import numpy as np

# Guards — Werte sind Vertragsbestandteil (Konzept v2 §1b)
FULL_SOC_END = 97.0      # Voll-Ladesegment: SOC-Ende mindestens [%]
MIN_FULL = 5             # Gültigkeit (a): >=5 Voll-Ladesegmente im Fenster
MIN_JOINT = 10           # Gültigkeit (b): >=10 Joint-Segmente (beide Richt.)
WINDOW_DAYS = 90         # rollendes Fenster ("Median über Wochen")
GUARD_LO, GUARD_HI = 0.3, 1.2   # Plausibilität als Vielfaches des Ankers
ABS_LO, ABS_HI = 0.5, 200.0     # absolute Plausibilität ohne Anker [kWh]

_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
_KENNFELDER_PATH = os.path.join(_DATA_DIR, "data", "speicher_kennfelder.json")


def find_segments(p_batt, soc, dt_h, anchor_cap, p_max_charge=0.0,
                  p_max_discharge=0.0):
    """Segment-Pool für die Kapazitäts-Schätzung.

    Mit bekanntem Anker identisch zu battcalib.find_segments (gleiche Guards,
    gleiche Segmente — ein Segmentbegriff für η und C). Ohne Anker
    (anchor_cap <= 0, Bootstrap): Segmentierung mit neutraler Kapazität und
    ohne das η-Plausibilitätsband — die η-Guards brauchen C, die
    Joint-Regression braucht es nicht. e_ac_kwh und delta_soc_pp sind in beiden
    Fällen korrekt; das η-Feld ist ohne Anker wertlos und wird nicht genutzt.
    """
    from benchmark import battcalib
    if anchor_cap and anchor_cap > 0:
        return battcalib.find_segments(p_batt, soc, dt_h, float(anchor_cap),
                                       p_max_charge, p_max_discharge)
    return battcalib.find_segments(p_batt, soc, dt_h, 1.0,
                                   p_max_charge, p_max_discharge,
                                   eta_lo=0.0, eta_hi=float("inf"))


def day_record(segments):
    """Tages-Zusammenfassung für die Tabelle cap_calib (kompakte Segmente).

    Pro Segment nur, was die Schätzer brauchen: Richtung, AC-Energie,
    ΔSOC in Prozentpunkten, SOC-Ende (Voll-Lade-Erkennung).
    """
    return {"segs": [{"dir": s["dir"], "e": s["e_ac_kwh"],
                      "d": s["delta_soc_pp"], "se": s.get("soc_end")}
                     for s in segments]}


def _slope(pairs):
    """Regression durch den Ursprung: Steigung y = m·x über (x, y)-Paare."""
    sx2 = sum(x * x for x, _ in pairs)
    if sx2 <= 0:
        return None
    return sum(x * y for x, y in pairs) / sx2


def _plausibel(c, anchor):
    if c is None or not math.isfinite(c):
        return False
    if anchor and anchor > 0:
        return anchor * GUARD_LO <= c <= anchor * GUARD_HI
    return ABS_LO <= c <= ABS_HI


def estimate(records, anchor_cap=0.0, eta_rt=None, eta_sheet=None,
             min_full=MIN_FULL, min_joint=MIN_JOINT):
    """Kapazität aus dem Segment-Pool des Aggregationsfensters.

    records: Liste von day_record-artigen dicts {segs: [...]} (cap_calib).
    anchor_cap: Startanker (konfigurierte Kapazität oder letzter gültiger
        Messwert; 0 = kein Anker, Bootstrap ohne relativen Guard).
    eta_rt: kapazitätsinvarianter Runden-η aus battcalib (für Methode a);
        Fallback: Datenblatt-Rundenwert eta_sheet; beides None → η_c = 1.
        (Nur Methode a braucht η; die Joint-Methode ist η-frei.)

    Rückgabe: {c_full, c_joint, kapazitaet, methode, n_full, n_lade,
    n_entlade, n_joint, gueltig, grund}. methode 'voll' schlägt 'joint'
    (BMS-Attest am Segmentende wiegt schwerer als Pool-Regression).
    """
    full, chg, dis = [], [], []
    for rec in records or []:
        for s in rec.get("segs") or []:
            d_pp = s.get("d")
            e = s.get("e")
            if not d_pp or not e or e <= 0:
                continue
            delta = abs(float(d_pp)) / 100.0
            if delta <= 0:
                continue
            if s["dir"] == "c":
                chg.append((delta, float(e)))
                if s.get("se") is not None and s["se"] >= FULL_SOC_END:
                    full.append((delta, float(e)))
            else:
                dis.append((delta, float(e)))
    # (a) Voll-Ladesegmente: C_i = E·η_c/δ, Median
    eta_1w = eta_rt if eta_rt else (eta_sheet if eta_sheet else None)
    eta_c1w = math.sqrt(max(float(eta_1w), 0.0)) if eta_1w else 1.0
    c_full_vals = [e * eta_c1w / d for d, e in full]
    c_full = round(float(median(c_full_vals)), 4) if c_full_vals else None
    # (b) Joint: C = sqrt(a·b), a=Lade-Steigung (C/η_c), b=Entlade-Steigung
    a = _slope(chg)
    b = _slope(dis)
    c_joint = (round(math.sqrt(a * b), 4)
               if a and b and a > 0 and b > 0 else None)
    n_joint = len(chg) + len(dis)
    # Gültigkeit + Guard
    grund, kap, methode = "", None, None
    full_ok = len(full) >= min_full and _plausibel(c_full, anchor_cap)
    joint_ok = (n_joint >= min_joint and len(chg) > 0 and len(dis) > 0
                and _plausibel(c_joint, anchor_cap))
    if full_ok:
        kap, methode = c_full, "voll"
    elif joint_ok:
        kap, methode = c_joint, "joint"
    else:
        if len(full) < min_full and n_joint < min_joint:
            grund = (f"zu wenig Segmente: {len(full)} Voll-Lade "
                     f"(nötig {min_full}), {n_joint} Joint (nötig {min_joint})")
        else:
            ablehn = []
            if len(full) >= min_full and not _plausibel(c_full, anchor_cap):
                ablehn.append(f"Voll-Lade-Schätzung {c_full}")
            if n_joint >= min_joint and not _plausibel(c_joint, anchor_cap):
                ablehn.append(f"Joint-Schätzung {c_joint}")
            ank = (f"{anchor_cap}×[{GUARD_LO};{GUARD_HI}]" if anchor_cap
                   else f"[{ABS_LO};{ABS_HI}] kWh")
            grund = "Plausibilitäts-Guard abgelehnt (" + ", ".join(
                ablehn) + f" außerhalb {ank})"
    return {"c_full": c_full, "c_joint": c_joint, "kapazitaet": kap,
            "methode": methode, "n_full": len(full), "n_lade": len(chg),
            "n_entlade": len(dis), "n_joint": n_joint,
            "gueltig": kap is not None, "grund": grund}


def rescale_agg(agg, k):
    """Einweg-η einer battcalib-Aggregation auf andere Kapazität umrechnen.

    battcalib misst η_c = C_konf·δ/E — proportional zur eingesetzten
    Kapazität. Bei MILP-Kapazität C_mess statt C_konf gilt k = C_mess/C_konf:
    η_c' = η_c·k (Laden), η_d' = η_d/k (Entladen); das Produkt η_rt bleibt
    invariant (battcalib-Lehre). Gibt eine Kopie zurück, Eingabe unverändert.
    """
    if not agg or k == 1.0:
        return agg
    out = dict(agg)
    if agg.get("eta_lade") is not None:
        out["eta_lade"] = round(float(agg["eta_lade"]) * k, 4)
    if agg.get("eta_entlade") is not None:
        out["eta_entlade"] = round(float(agg["eta_entlade"]) / k, 4)
    if agg.get("bands") or agg.get("bands_n"):
        bands = {}
        for d in ("c", "d"):
            f = k if d == "c" else 1.0 / k
            bands[d] = {b: (round(float(v) * f, 4) if v is not None else None)
                        for b, v in ((agg.get("bands") or {}).get(d) or {}).items()}
        out["bands"] = bands
    return out


# --- Nennwert-Referenz für Degradation (Recherche research/speicher) ---------

def _norm_brand(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def nennwert(brand, cap_cfg, path=None, tol=0.15):
    """Nenn-/Nutzkapazität des verbauten Speichers aus der Recherche.

    Match: Hersteller (normalisiert, 'E3-DC' == 'E3DC') und Kapazität des
    nächsten Eintrags innerhalb ±tol relativ zur konfigurierten Kapazität.
    Referenz ist kapazitaet_nutzbar_kwh (die nutzbare Größe, nicht der
    Brutto-Nennwert — sonst frisst der Hersteller-Puffer die Degradation);
    A-Einträge haben Vorrang, B/C nur wenn kein A passt. Nur wenn die
    Referenz bekannt ist, gibt es eine Degradations-Aussage — sonst bleibt
    der Sensor bewusst leer (Auftrag: 'nur wenn Nennwert bekannt').
    """
    if not brand or not cap_cfg or cap_cfg <= 0:
        return None
    try:
        with open(path or _KENNFELDER_PATH, encoding="utf-8") as f:
            modelle = json.load(f)
    except (OSError, ValueError):
        return None
    nb = _norm_brand(brand)
    best = None
    for m in modelle:
        if _norm_brand(m.get("hersteller")) != nb:
            continue
        ref = m.get("kapazitaet_nutzbar_kwh") or m.get("kapazitaet_nominal_kwh")
        if not ref or ref <= 0:
            continue
        dev = abs(ref - cap_cfg) / cap_cfg
        if dev > tol:
            continue
        q = m.get("qualitaet") or m.get("datenqualitaet")  # v0.25 Schema, alt: datenqualitaet
        rank = (0 if q == "A" else 1, dev)
        if best is None or rank < best[0]:
            best = (rank, m, ref)
    if not best:
        return None
    m, ref = best[1], best[2]
    return {"modell": m.get("modell"), "hersteller": m.get("hersteller"),
            "nennwert_kwh": ref,
            "nennwert_art": ("nutzbar" if m.get("kapazitaet_nutzbar_kwh")
                             else "nominal"),
            "datenqualitaet": m.get("qualitaet") or m.get("datenqualitaet")}
