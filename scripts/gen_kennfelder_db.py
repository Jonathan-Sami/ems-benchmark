"""Kuratiert research/ -> Kennfeld-Datenbanken fuer Add-on und Integration (v0.25.0).

Erzeugt vier Dateien:
  addons/ems-benchmark/benchmark/data/speicher_kennfelder.json
  addons/ems-benchmark/benchmark/data/wallbox_kennfelder.json
  integration/ems_benchmark/speicher_modelle.json   (Dropdown-Liste, nur auto-tauglich)
  integration/ems_benchmark/wallbox_modelle.json    (Dropdown-Liste, nur auto-tauglich)

Speicher-Schema (Karten-Vorgabe): hersteller, modell, chemie, kapazitaet_kwh,
leistung_kw, ladeleistung_kw, eta_rt (null wenn unbekannt), eta_gemessen
(nur B/C-Quelle, immer mit eta_gemessen_quelle), ems_schnittstelle,
qualitaet A|B|C, quelle (Liste). Zusaetzlich: kapazitaet_nominal_kwh /
kapazitaet_nutzbar_kwh (Datenblatt-Unterscheidung, capcalib nutzt nutzbar als
Referenz), auto_uebernahme (nur A/B mit Kapazitaet und ohne Warnung),
warnung (2sigma-Markierung), anmerkung.

Kuratierungsregeln:
  * Duplikatbereinigung: (hersteller, modell) normalisiert; besserer
    Datenqualitaet gewinnt (A < B < C), bei Gleichstand erster Fund.
  * Unplausible Ausreiesser: |wert - Herstellermedian| > 2*Std AND
    relative Abweichung ueber einer Praxis-Untergrenze (eta 5 %,
    Kapazitaet/Leistung 25 %) -> warnung + auto_uebernahme=false.
    Die relative Untergrenze ist noetig, weil Produktfamilien mit enger
    Streuung (BYD eta 0,93/0,96) sonst laut 2sigma-Regel als "unplausibel"
    galoppieren, obwohl 1 % Abstand kein Datenfehler ist.
  * Community-Mess-eta (research/community-eta.json, Klasse B) wird per
    normalisiertem Namen angehaengt; Alias-Tabelle fuer sicher identische
    Produkte; ohne Match eigener Eintrag (nur eta, keine Kapazitaet ->
    Hinweis-Text, nie Auto-Uebernahme). Der HTW-Faustregel-Wert
    ("diverse") ist kein Modell und kommt nicht in die DB.
  * Quellenpflicht: Eintrag ohne Quelle wird verworfen (laut Karte
    "Quellenpflicht"); jedes eta_gemessen tragt seine eigene Quelle.
  * C-Eigeneintraege bleiben in der DB (Hinweis-Text im Flow-Kontext),
    gehen aber nie in die Auto-Uebernahme (auto_uebernahme=false).

Aufruf:  python3 scripts/gen_kennfelder_db.py
"""
import json
import os
import re
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC_SP = os.path.join(ROOT, "research", "speicher")
SRC_BALK = os.path.join(ROOT, "research", "balkon")
SRC_WB = os.path.join(ROOT, "research", "wallbox")
DST = os.path.join(ROOT, "addons", "ems-benchmark", "benchmark", "data")
DST_INT = os.path.join(ROOT, "integration", "ems_benchmark")

QUAL_RANK = {"A": 0, "B": 1, "C": 2}

# Sicher identische Produkte, deren Community-Messung unter abweichendem
# Namen vorliegt (Stand 12/2026): normalisierter (hersteller, modell)-Schluessel
# -> Modell-Name in der Speicher-Recherche.
ETA_ALIAS = {
    ("lgenergysolution", "resu10h"): ("LG Energy Solution", "RESU 10H (Gen2 HV)"),
}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def load_dir(d):
    out = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            for m in json.load(open(os.path.join(d, fn), encoding="utf-8")):
                m["_datei"] = fn[:-5]
                out.append(m)
    return out


def outlier_flags(entries, fields):
    """Markiert Ausreisser gegen den Herstellermedian (2sigma + Praxisfloor).

    Zusaetzlich IQR-Spreizungs-Guard: Gruppen mit IQR/Median > 0,5 sind
    modulare Produktfamilien (Kapazitaet skaliert mit Modulzahl) — dort ist
    der Median bedeutungslos, der Test wird uebersprungen. Ohne diesen Guard
    markierte die Regel allein in der Speicher-Recherche 24 meist legitime
    Eintraege (E3DC Xflex 15 kW per Vergleichstabelle bestaetigt, BYD HVB
    29,6 kWh real). Markierung = Hinweis + keine Auto-Uebernahme, nie Loeschung.
    """
    for field, rel_floor in fields:
        by = {}
        for e in entries:
            v = e.get(field)
            if isinstance(v, (int, float)) and v > 0:
                by.setdefault(e["hersteller"], []).append((v, e))
        for hersteller, vals in by.items():
            if len(vals) < 4:
                continue  # zu wenig statistische Masse
            xs = sorted(v for v, _ in vals)
            med = statistics.median(xs)
            sd = statistics.pstdev(xs)
            q1, q3 = xs[len(xs) // 4], xs[(3 * len(xs)) // 4]
            if med <= 0 or sd <= 0 or (q3 - q1) / med > 0.5:
                continue  # multimodale Familie — Median/σ nicht aussagefähig
            for v, e in vals:
                dev = abs(v - med)
                if dev > 2 * sd and dev / med > rel_floor:
                    e["warnung"] = (
                        f"{field}={v} weicht >2σ vom Hersteller-Median "
                        f"({med:g}) ab — Datenblatt gegenprüfen")
                    e["auto_uebernahme"] = False


def build_speicher():
    raw = load_dir(SRC_SP)
    for m in raw:
        m["kategorie"] = "haus"
    balk = load_dir(SRC_BALK) if os.path.isdir(SRC_BALK) else []
    for m in balk:
        m["kategorie"] = "balkon"
    raw.extend(balk)
    # Duplikatbereinigung
    seen = {}
    dropped_dupes = 0
    for m in raw:
        key = (norm(m["hersteller"]), norm(m["modell"]))
        q = m.get("datenqualitaet") or "C"
        if key in seen:
            dropped_dupes += 1
            if QUAL_RANK.get(q, 3) < QUAL_RANK.get(seen[key]["qualitaet"], 3):
                m["qualitaet"] = q
                seen[key] = m
            continue
        m["qualitaet"] = q
        seen[key] = m

    out = []
    for m in seen.values():
        quellen = m.get("quellen") or []
        if not quellen:
            continue  # Quellenpflicht
        nutz = m.get("kapazitaet_nutzbar_kwh")
        nom = m.get("kapazitaet_nominal_kwh")
        cap = nutz if nutz else nom
        qual = m["qualitaet"]
        rec = {
            "hersteller": m["hersteller"],
            "modell": m["modell"],
            "kategorie": m.get("kategorie", "haus"),
            "chemie": m.get("chemie"),
            "kapazitaet_kwh": cap,
            "kapazitaet_nominal_kwh": nom,
            "kapazitaet_nutzbar_kwh": nutz,
            "leistung_kw": m.get("leistung_max_kw"),
            "ladeleistung_kw": m.get("ladeleistung_max_kw"),
            "eta_rt": m.get("eta_rt_datenblatt"),
            "eta_gemessen": None,
            "eta_gemessen_quelle": None,
            "eta_gemessen_methode": None,
            "ems_schnittstelle": m.get("ems_schnittstelle"),
            "qualitaet": qual,
            "quelle": quellen,
            "auto_uebernahme": bool(qual in ("A", "B") and cap),
            "warnung": None,
            "anmerkung": m.get("anmerkung"),
        }
        out.append(rec)

    # Community-Mess-η anhängen bzw. als Hinweis-Einträge ergänzen
    ce = []
    for fn in sorted(os.listdir(os.path.join(ROOT, "research"))):
        if fn.endswith(".json") and (fn.startswith("community-eta") or fn.startswith("balkon-eta")):
            for e in json.load(open(os.path.join(ROOT, "research", fn), encoding="utf-8")):
                e["_kategorie"] = "balkon" if fn.startswith("balkon-eta") else "haus"
                ce.append(e)
    index = {(norm(r["hersteller"]), norm(r["modell"])): r for r in out}
    for e in ce:
        if "diverse" in str(e.get("hersteller", "")).lower():
            continue  # HTW-Faustregel, kein Modell — bleibt nur im research-Ordner
        hersteller, modell = e["hersteller"], e["modell"]
        key = (norm(hersteller), norm(modell))
        if key in ETA_ALIAS:
            alias_h, alias_m = ETA_ALIAS[key]
            key = (norm(alias_h), norm(alias_m))
        rec = index.get(key)
        if rec is None:
            rec = {
                "hersteller": hersteller,
                "modell": modell,
                "kategorie": e.get("_kategorie", "haus"),
                "chemie": None,
                "kapazitaet_kwh": None,
                "kapazitaet_nominal_kwh": None,
                "kapazitaet_nutzbar_kwh": None,
                "leistung_kw": None,
                "ladeleistung_kw": None,
                "eta_rt": None,
                "eta_gemessen": e["eta_rt_gemessen"],
                "eta_gemessen_quelle": e.get("quelle"),
                "eta_gemessen_methode": e.get("methode"),
                "ems_schnittstelle": None,
                "qualitaet": e.get("datenqualitaet") or "B",
                "quelle": [e["quelle"]] if e.get("quelle") else [],
                "auto_uebernahme": False,  # keine Kapazität -> nie Auto
                "warnung": None,
                "anmerkung": e.get("anmerkung"),
            }
            if rec["quelle"]:
                out.append(rec)
                index[key] = rec
        else:
            rec["eta_gemessen"] = e["eta_rt_gemessen"]
            rec["eta_gemessen_quelle"] = e.get("quelle")
            rec["eta_gemessen_methode"] = e.get("methode")

    outlier_flags(out, [("eta_rt", 0.05), ("kapazitaet_kwh", 0.25),
                        ("leistung_kw", 0.25)])
    out.sort(key=lambda r: (r["hersteller"].lower(),
                            -(r["kapazitaet_kwh"] or 0)))
    return out, len(raw), dropped_dupes


def build_wallbox():
    raw = load_dir(SRC_WB)
    seen = {}
    dropped_dupes = 0
    for m in raw:
        key = (norm(m["hersteller"]), norm(m["modell"]))
        q = m.get("datenqualitaet") or "C"
        if key in seen:
            dropped_dupes += 1
            if QUAL_RANK.get(q, 3) < QUAL_RANK.get(seen[key]["qualitaet"], 3):
                seen[key]["qualitaet"] = q
            continue
        m["qualitaet"] = q
        seen[key] = m

    out = []
    for m in seen.values():
        quellen = m.get("quellen") or []
        if not quellen:
            continue  # Quellenpflicht
        dyn = str(m.get("dynamik") or "")
        dynamisch = True if dyn.startswith("ja") else \
            ("eingeschränkt" if dyn.startswith("eingeschränkt") else False)
        qual = m["qualitaet"]
        rec = {
            "hersteller": m["hersteller"],
            "modell": m["modell"],
            "leistung_kw": m.get("leistung_max_kw"),
            "strom_min_a": m.get("strom_min_a"),
            "strom_max_a": m.get("strom_max_a"),
            "phasen": m.get("phasen"),
            "dynamisch": dynamisch,
            "dynamik": dyn or None,
            "ocpp": m.get("ocpp"),
            "wirkungsgrad": m.get("wirkungsgrad"),
            "ems_schnittstelle": m.get("ems_schnittstelle"),
            "qualitaet": qual,
            "quelle": quellen,
            "auto_uebernahme": bool(qual in ("A", "B")
                                    and m.get("leistung_max_kw")),
            "warnung": None,
            "anmerkung": m.get("anmerkung"),
        }
        out.append(rec)

    outlier_flags(out, [("leistung_kw", 0.25)])
    out.sort(key=lambda r: (r["hersteller"].lower(),
                            -(r["leistung_kw"] or 0)))
    return out, len(raw), dropped_dupes


def _de(x, nd=1):
    """Deutsche Zahl: 8.7 -> '8,7'."""
    if x is None:
        return None
    s = f"{x:.{nd}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def build_dropdown_speicher(db):
    """Kompakte Dropdown-Liste der Integration: nur auto-taugliche Einträge.

    Reine Batteriemodule ohne Wechselrichter (BYD Battery-Box, PW3-Expansion)
    bleiben in der DB (Kapazitäts-Referenz für capcalib), fehlen hier aber —
    der Flow verlangt Lade-/Entladeleistung als Pflichtfelder und könnte sie
    nicht füllen.
    """
    out = []
    for r in db:
        if not r["auto_uebernahme"]:
            continue
        if not (r["leistung_kw"] or r["ladeleistung_kw"]):
            continue
        quelle = str(r["quelle"][0])
        host = re.sub(r"^https?://", "", quelle).split("/")[0]
        host = host[4:] if host.startswith("www.") else host
        eta = r["eta_gemessen"] or r["eta_rt"]
        stuecke = [f'{_de(r["kapazitaet_kwh"])} kWh']
        if r["leistung_kw"]:
            stuecke.append(f'{_de(r["leistung_kw"])} kW')
        stuecke.append(f'η {_de(eta, 2)}' if eta else "η unbekannt")
        out.append({
            "wert": f'{r["hersteller"]} {r["modell"]}',
            "hersteller": r["hersteller"],
            "modell": r["modell"],
            "kapazitaet_kwh": r["kapazitaet_kwh"],
            "leistung_kw": r["leistung_kw"],
            "ladeleistung_kw": r["ladeleistung_kw"],
            "eta_rt": r["eta_rt"],
            "eta_gemessen": r["eta_gemessen"],
            "quelle_kurz": host,
            "qualitaet": r["qualitaet"],
            "kategorie": r.get("kategorie", "haus"),
            "hinweis": ("Aus Datenblatt übernommen: " + " / ".join(stuecke)
                        + f" — Quelle: {host}"),
        })
    return out


def build_dropdown_wallbox(db):
    out = []
    for r in db:
        if not r["auto_uebernahme"]:
            continue
        quelle = str(r["quelle"][0])
        host = re.sub(r"^https?://", "", quelle).split("/")[0]
        host = host[4:] if host.startswith("www.") else host
        teile = [f'{_de(r["leistung_kw"])} kW max']
        if r["strom_min_a"]:
            teile.append(f'min {_de(r["strom_min_a"], 0)} A')
        if r["dynamisch"] is True:
            dyn = "dynamisch steuerbar"
        elif r["dynamisch"] == "eingeschränkt":
            dyn = "nur eingeschränkt dynamisch steuerbar"
        else:
            dyn = ("NICHT dynamisch steuerbar — Benchmark-Grenze: "
                   "nur Ein/Aus-Bewertung möglich")
        hinweis = "Aus Datenblatt übernommen: " + " · ".join(teile) + \
                  f" · {dyn} — Quelle: {host}"
        out.append({
            "wert": f'{r["hersteller"]} {r["modell"]}',
            "hersteller": r["hersteller"],
            "modell": r["modell"],
            "leistung_kw": r["leistung_kw"],
            "strom_min_a": r["strom_min_a"],
            "phasen": r["phasen"],
            "dynamisch": r["dynamisch"],
            "qualitaet": r["qualitaet"],
            "quelle_kurz": host,
            "hinweis": hinweis,
        })
    return out


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{os.path.relpath(path, ROOT)}: {len(data)} Einträge")


def main():
    sp, sp_raw, sp_dupes = build_speicher()
    wb, wb_raw, wb_dupes = build_wallbox()
    write(os.path.join(DST, "speicher_kennfelder.json"), sp)
    write(os.path.join(DST, "wallbox_kennfelder.json"), wb)
    write(os.path.join(DST_INT, "speicher_modelle.json"),
          build_dropdown_speicher(sp))
    write(os.path.join(DST_INT, "wallbox_modelle.json"),
          build_dropdown_wallbox(wb))
    flagged = [r for r in sp + wb if r["warnung"]]
    print(f"Speicher: {sp_raw} Roh -> {len(sp)} (Duplikate {sp_dupes}, "
          f"Ausreißer-Markierungen {sum(1 for r in sp if r['warnung'])})")
    print(f"Wallbox: {wb_raw} Roh -> {len(wb)} (Duplikate {wb_dupes}, "
          f"Ausreißer-Markierungen {sum(1 for r in wb if r['warnung'])})")
    for r in flagged:
        print("  MARKIERT:", r["hersteller"], r["modell"], "—", r["warnung"])


if __name__ == "__main__":
    main()
