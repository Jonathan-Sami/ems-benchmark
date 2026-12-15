"""Waermepumpen-Kennfeld: exogenes COP(t) und Leistungsgrenzen.

Das Optimierungsmodell bleibt linear: Das Kennfeld (EN 14511-Testpunkte aus
data/wp_kennfelder.json) wird VOR dem Loesen vorgerechnet. Aus gemessener
Aussentemperatur T_amb(t) und Vorlauf-Soll (Sensor oder Heizkurve) folgt der
Kennfeldpunkt; durch Interpolation ueber die Testpunkte entsteht COP(t). Die
Waermemenge des Tages wird damit zum festen Ziel:  sum h_t * COP_t * dt = W_th
(linear in h).

Leistungsgrenzen: Modulationsgrenzen des Datenblatts (thermisch) geteilt durch
COP(t) -> elektrische Grenzen je Slot. Die P_th-Werte der Testpunkte sind dafuer
ungeeignet (je Punkt unterschiedliche Modulationsstufen, siehe Daten-README).
"""
import json
import os
import re

import numpy as np

_PATH = os.path.join(os.path.dirname(__file__), "data", "wp_kennfelder.json")
_db = None


def _load():
    global _db
    if _db is None:
        with open(_PATH, encoding="utf-8") as f:
            _db = {m["id"]: m for m in json.load(f)["modelle"]}
    return _db


def _slug(s):
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', s.lower())).strip('-')


def selectable():
    """Modelle, die im Dropdown angeboten werden: Luft/Wasser und >=3 COP-Punkte.

    Sole/Wasser draussen: deren Kennfelder hängen an der Sole-Eintrittstemperatur,
    nicht an der gemessenen Aussenluft — falscher Eingang, lieber gar kein Kennfeld.
    """
    out = []
    for m in _load().values():
        if m.get("typ") != "luft/wasser":
            continue
        if sum(1 for p in m["testpunkte"] if p.get("cop") is not None) < 3:
            continue
        out.append((m["hersteller"] + " " + m["modell"], m["id"]))
    return sorted(out)


def resolve_model(name):
    """Label ('Alpha Innotec Hybrox 8') oder alt: ID -> Modell-ID, sonst ''."""
    if not name:
        return ""
    db = _load()
    if name in db:
        return name
    for label, mid in selectable():
        if label == name or _slug(label) == _slug(name):
            return mid
    return ""


def model_brand(model_id):
    return (_load().get(model_id) or {}).get("hersteller", "")


def model_ids():
    return sorted(_load().keys())


def model_label(model_id):
    m = _load().get(model_id)
    return f"{m['hersteller']} {m['modell']}" if m else model_id


def heizkurve(t_amb, steigung, niveau):
    """Vorlauftemperatur nach Heizkurve T_VL = S*(20 - T_AU) + N, geclamped."""
    return np.clip(steigung * (20.0 - np.asarray(t_amb, float)) + niveau,
                   20.0, 65.0)


def _points(model, key):
    pts, vals = [], []
    for p in model["testpunkte"]:
        v = p.get(key)
        if v is None or p.get("T_amb_C") is None or p.get("T_flow_C") is None:
            continue
        pts.append((float(p["T_amb_C"]), float(p["T_flow_C"])))
        vals.append(float(v))
    return np.array(pts), np.array(vals)


def _interp(pts, vals, t_amb, t_flow):
    """Linear auf (T_amb, T_flow), ausserhalb der Punkte-Woelbung naechster Punkt.
    Clamping an den Datenrand: extrapolieren ins Nichts verbieten.

    Ausgeartete Punktewolke: viele Datenblaetter fuehren Testpunkte nur auf EINEM
    Vorlauf-Level (z. B. ausschliesslich W35). Dann ist die Wolke flach, und
    LinearNDInterpolator (Qhull) wirft QhullError — ein RuntimeError, den der
    Daemon nicht faengt; der Tag waere verloren. Ein Kennfeld mit nur einer
    Vorlauf-Stufe ist entlang der anderen Achse schlicht 1-dimensional: das wird
    hier explizit interpoliert (np.interp klemmt am Datenrand, wie oben).
    """
    from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
    pts = np.asarray(pts, float)
    vals = np.asarray(vals, float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    ta = np.clip(np.asarray(t_amb, float), lo[0], hi[0])
    tf = np.clip(np.asarray(t_flow, float), lo[1], hi[1])
    flach_flow = (hi[1] - lo[1]) < 1e-9
    flach_amb = (hi[0] - lo[0]) < 1e-9
    if flach_flow or flach_amb:
        achse = 0 if flach_flow else 1
        x = pts[:, achse]
        order = np.argsort(x)
        xs, ys = x[order], vals[order]
        ux = np.unique(xs)
        # Mehrere Testpunkte auf derselben Stuetzstelle (Messstreuung) -> Mittelwert
        uy = np.array([ys[xs == v].mean() for v in ux])
        query = ta if achse == 0 else tf
        if len(ux) < 2:
            return np.full(np.shape(query), float(uy[0]))
        return np.interp(query, ux, uy)
    out = LinearNDInterpolator(pts, vals)(ta, tf)
    bad = ~np.isfinite(out)
    if bad.any():
        out[bad] = NearestNDInterpolator(pts, vals)(ta[bad], tf[bad])
    return out


def cop_series(model_id, t_amb, steigung=0.5, niveau=25.0, t_flow=None):
    """COP je Slot aus Kennfeld + Heizkurve. Plausibilitaetsfenster [1.2, 7.0].

    t_flow: optionale gemessene Vorlauf-Soll-Temperatur je Slot — dann entfaellt
    die Heizkurve-Naeherung und der Reglerwert bestimmt den Kennfeldpunkt.
    """
    m = _load().get(model_id)
    if m is None:
        raise ValueError(f"WP-Kennfeld unbekannt: {model_id}")
    pts, vals = _points(m, "cop")
    if len(vals) < 3:
        raise ValueError(f"{model_id}: zu wenige belegte COP-Punkte ({len(vals)})")
    # Lücken in der Temperatur-Serie sind kein Einzelfall (History beginnt oft
    # erst nach Mitternacht). Ohne definierte Temperatur gibt es keinen
    # Kennfeldpunkt: lieber Tag ohne Kennfeld-Schaerfe als erfundenes COP.
    ta_in = np.asarray(t_amb, float)
    if not np.all(np.isfinite(ta_in)):
        raise ValueError(f"{model_id}: Aussentemperatur lückenhaft "
                         f"({int(np.sum(~np.isfinite(ta_in)))} von {ta_in.size} Slots)")
    if t_flow is not None and not np.all(np.isfinite(np.asarray(t_flow, float))):
        raise ValueError(f"{model_id}: Vorlauf-Soll lückenhaft")
    tf = (np.asarray(t_flow, float) if t_flow is not None
          else heizkurve(t_amb, steigung, niveau))
    return np.clip(_interp(pts, vals, t_amb, tf), 1.2, 7.0)


def modulation(model_id):
    """(p_min_th_kW, p_max_th_kW) aus dem Datenblatt oder None."""
    m = _load().get(model_id) or {}
    mod = m.get("modulation") or {}
    lo, hi = mod.get("p_min_kW"), mod.get("p_max_kW")
    if lo is None or hi is None:
        return None
    return float(lo), float(hi)
