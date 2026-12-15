#!/usr/bin/env python3
"""Prüft data/wp_kennfelder.json (oder Shard-Ordner) auf Struktur + Plausibilität
und exportiert CSV zur Durchsicht. Nur Stdlib.

Aufruf:
  python scripts/wp_kennfeld_check.py                    # prüft data/wp_kennfelder.json
  python scripts/wp_kennfeld_check.py --shards data/_shards
  python scripts/wp_kennfeld_check.py --csv out.csv
  python scripts/wp_kennfeld_check.py --json pfad.json

Plausi-Regeln (Auftrag 14.12.2026):
  COP A7/W35 3.5-5.5 | A2/W35 3.0-4.5 | A-7/W35 2.5-4.0 | A7/W55 2.4-3.5
  P_th(A7) > P_th(A-7); COP fällt mit wachsendem (T_flow - T_amb).
  Sole-Richtwerte (eigene Leitplanken, keine Norm): B0/W35 3.5-5.5, B0/W50 2.8-4.2.
Ausreißer werden markiert (flags), nie gelöscht.
"""
import argparse, csv, json, os, re, sys

ABWEICH_PEL = 0.05  # 5 % Toleranz P_el vs P_th/cop

# label -> (cop_min, cop_max); None = nur Klassifikation, kein COP-Band
COP_BANDER = {
    "A7/W35": (3.5, 5.5),
    "A2/W35": (3.0, 4.5),
    "A-7/W35": (2.5, 4.0),
    "A7/W55": (2.4, 3.5),
    "A2/W50": (None, None),
    "A-7/W50": (None, None),
    "B0/W35": (3.5, 5.5),   # Sole-Richtwert (eigene Leitplanke)
    "B0/W50": (2.8, 4.2),   # Sole-Richtwert (eigene Leitplanke)
}
# Fallback für Punkte ohne Standard-Bezeichnung: (T_amb, T_flow, label)
T_FALLBACK = [
    (7, 35, "A7/W35"), (2, 35, "A2/W35"), (-7, 35, "A-7/W35"),
    (7, 55, "A7/W55"), (2, 50, "A2/W50"), (-7, 50, "A-7/W50"),
    (0, 35, "B0/W35"), (0, 50, "B0/W50"),
]
BEZ_RE = re.compile(r"^\s*([AB])\s*(-?\d{1,2})\s*/\s*W\s*(\d{2})\s*$", re.I)
PFLICHT_LUFT = ["A7/W35", "A7/W55", "A2/W35", "A2/W50", "A-7/W35", "A-7/W50"]
PFLICHT_SOLE = ["B0/W35", "B0/W50"]

MODEL_KEYS = {"id", "hersteller", "modell", "baureihe", "typ", "bauform", "kaeltemittel",
              "leistungsklasse_kW", "bezugspunkt", "testpunkte", "modulation",
              "max_vorlauftemperatur_C", "quelle", "quality", "flags", "kommentar"}
PFLICHT_KEYS = ["id", "hersteller", "modell", "typ", "leistungsklasse_kW", "testpunkte",
                "modulation", "max_vorlauftemperatur_C", "quelle", "quality"]
TP_KEYS = {"bezeichnung", "T_amb_C", "T_flow_C", "P_th_kW", "cop", "P_el_kW",
           "P_el_abgeleitet", "flags"}
TP_PFLICHT = ["bezeichnung", "T_amb_C", "T_flow_C", "P_th_kW", "cop", "P_el_kW"]


def klassifiziere(tp, typ=None):
    """Standard-Kennfeldpunkt: zuerst Bezeichnung (verbindlich), sonst T-Fallback.
    Sole-Punkte (B0) werden nie als A2 fehlklassifiziert und umgekehrt."""
    m = BEZ_RE.match(tp.get("bezeichnung") or "")
    if m:
        label = f"{m.group(1).upper()}{int(m.group(2))}/W{int(m.group(3))}"
        return label if label in COP_BANDER else None
    amb, flow = tp.get("T_amb_C"), tp.get("T_flow_C")
    for a, f, label in T_FALLBACK:
        if amb is None or flow is None:
            return None
        if abs(amb - a) <= 1.5 and abs(flow - f) <= 2.0:
            if typ == "sole/wasser" and not label.startswith("B"):
                continue
            if typ == "luft/wasser" and label.startswith("B"):
                continue
            return label
    return None


def pruefe_modell(m):
    """Gibt (strukturfehler, flags) zurück."""
    fehler, flags = [], []
    for k in PFLICHT_KEYS:
        if k not in m:
            fehler.append(f"fehlt Pflichtfeld: {k}")
    for k in m:
        if k not in MODEL_KEYS:
            fehler.append(f"unbekanntes Feld: {k}")
    if m.get("typ") not in ("luft/wasser", "sole/wasser"):
        fehler.append(f"typ ungültig: {m.get('typ')}")
    if m.get("quality") not in ("datenblatt", "prüfbericht", "community", "interpoliert"):
        fehler.append(f"quality ungültig: {m.get('quality')}")
    q = m.get("quelle") or {}
    if not q.get("url"):
        fehler.append("quelle.url fehlt")
    if q.get("dokumenttyp") not in ("datenblatt", "prüfbericht", "community-messung", "katalog", "prospekt", "förderliste"):
        fehler.append("quelle.dokumenttyp ungültig")
    if not q.get("abrufdatum"):
        fehler.append("quelle.abrufdatum fehlt")
    mod = m.get("modulation") or {}
    if "p_min_kW" not in mod or "p_max_kW" not in mod:
        fehler.append("modulation.p_min_kW/p_max_kW fehlen (auch als null)")
    elif mod.get("p_min_kW") is None or mod.get("p_max_kW") is None:
        flags.append("modulation_unvollstaendig")
    elif mod["p_min_kW"] > mod["p_max_kW"]:
        flags.append("p_min>p_max")

    tps = m.get("testpunkte") or []
    gefundene = set()
    for tp in tps:
        for k in TP_PFLICHT:
            if k not in tp:
                fehler.append(f"{tp.get('bezeichnung','?')}: Feld {k} fehlt")
        for k in tp:
            if k not in TP_KEYS:
                fehler.append(f"{tp.get('bezeichnung','?')}: unbekanntes Feld {k}")
        pt, cop, pel = tp.get("P_th_kW"), tp.get("cop"), tp.get("P_el_kW")
        if pt and cop and pel:
            if abs(pel - pt / cop) / pel > ABWEICH_PEL:
                flags.append(f"pel_inkonsistent:{tp.get('bezeichnung')}")
        if cop is None and pt is not None:
            flags.append(f"cop_null:{tp.get('bezeichnung')}")
        label = klassifiziere(tp, m.get("typ"))
        if label:
            if pt is not None or cop is not None:
                gefundene.add(label)
            lo, hi = COP_BANDER[label]
            if cop is not None and lo is not None and not (lo <= cop <= hi):
                flags.append(f"cop_ausserhalb_band:{label}={cop} (Soll {lo}-{hi})")
    # Pflichtpunkte
    pflicht = PFLICHT_SOLE if m.get("typ") == "sole/wasser" else PFLICHT_LUFT
    for p in pflicht:
        if p not in gefundene:
            flags.append(f"punkt_fehlt:{p}")
    # Aggregat-Checks
    def max_pth(label):
        vals = [tp.get("P_th_kW") for tp in tps
                if klassifiziere(tp, m.get("typ")) == label and tp.get("P_th_kW")]
        return max(vals) if vals else None
    p7, pm7 = max_pth("A7/W35"), max_pth("A-7/W35")
    if p7 and pm7 and p7 <= pm7:
        flags.append(f"pth_a7_nicht_groesser_a-7 ({p7}<= {pm7})")
    # bei fester T_flow: COP muss mit T_amb STEIGEN (milderes Außen = höhere COP)
    by_flow = {}
    for tp in tps:
        if tp.get("cop") and tp.get("T_amb_C") is not None and tp.get("T_flow_C") is not None:
            by_flow.setdefault(tp["T_flow_C"], []).append(tp)
    for flow, group in by_flow.items():
        group = sorted(group, key=lambda t: t["T_amb_C"])
        for a, b in zip(group, group[1:]):
            if a["T_amb_C"] != b["T_amb_C"] and b["cop"] < a["cop"] * 0.98:
                flags.append(f"cop_sinkt_bei_milderem_A:W{flow:g} A{a['T_amb_C']:g}->{b['T_amb_C']:g}")
    # bei fester T_amb: COP muss mit T_flow FALLEN (höherer Vorlauf = schlechter)
    by_amb = {}
    for tp in tps:
        if tp.get("cop") and tp.get("T_amb_C") is not None and tp.get("T_flow_C") is not None:
            by_amb.setdefault(tp["T_amb_C"], []).append(tp)
    for amb, group in by_amb.items():
        group = sorted(group, key=lambda t: t["T_flow_C"])
        for a, b in zip(group, group[1:]):
            if a["T_flow_C"] != b["T_flow_C"] and b["cop"] > a["cop"] * 1.02:
                flags.append(f"cop_sinkt_nicht_mit_Vorlauf:A{amb:g} W{a['T_flow_C']:g}->W{b['T_flow_C']:g}")
    return fehler, flags


def lade_quellen(args):
    if args.shards:
        modelle = []
        for fn in sorted(os.listdir(args.shards)):
            if fn.endswith(".json"):
                with open(os.path.join(args.shards, fn), encoding="utf-8") as f:
                    data = json.load(f)
                modelle.extend(data.get("modelle", []))
        return modelle
    with open(args.json, encoding="utf-8") as f:
        return json.load(f).get("modelle", [])


def main():
    ap = argparse.ArgumentParser()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--json", default=os.path.join(root, "data", "wp_kennfelder.json"))
    ap.add_argument("--shards", default=None, help="Ordner mit Shard-JSONs zusammenführen")
    ap.add_argument("--csv", default=os.path.join(root, "data", "wp_kennfelder.csv"))
    args = ap.parse_args()

    modelle = lade_quellen(args)
    ids = set()
    n_ok = n_flag = n_fehler = 0
    csv_rows = []
    for m in modelle:
        mid = m.get("id", "?")
        if mid in ids:
            print(f"[FEHLER] {mid}: doppelte id")
            n_fehler += 1
        ids.add(mid)
        fehler, flags = pruefe_modell(m)
        merged = list(dict.fromkeys((m.get("flags") or []) + flags))
        for f in fehler:
            print(f"[FEHLER] {mid}: {f}")
        for f in flags:
            print(f"[flag]   {mid}: {f}")
        if fehler:
            n_fehler += 1
        elif flags:
            n_flag += 1
        else:
            n_ok += 1
        for tp in m.get("testpunkte") or []:
            csv_rows.append({
                "id": mid, "hersteller": m.get("hersteller"), "modell": m.get("modell"),
                "typ": m.get("typ"), "punkt": tp.get("bezeichnung"),
                "T_amb_C": tp.get("T_amb_C"), "T_flow_C": tp.get("T_flow_C"),
                "P_th_kW": tp.get("P_th_kW"), "cop": tp.get("cop"),
                "P_el_kW": tp.get("P_el_kW"),
                "P_el_abgeleitet": tp.get("P_el_abgeleitet", ""),
                "quality": m.get("quality"),
                "quelle_url": (m.get("quelle") or {}).get("url"),
                "flags": ";".join(merged),
            })
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            if csv_rows:
                w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
                w.writeheader()
                w.writerows(csv_rows)
    print(f"\n{len(modelle)} Modelle: {n_ok} sauber, {n_flag} mit Flags, {n_fehler} mit Strukturfehlern")
    print(f"CSV: {args.csv} ({len(csv_rows)} Testpunkte)")
    sys.exit(1 if n_fehler else 0)


if __name__ == "__main__":
    main()
