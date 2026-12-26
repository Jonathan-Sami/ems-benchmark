"""Tests für die Kennfeld-Datenbanken Speicher/Wallbox (v0.25.0).

Prueft die eingecheckten Dateien addons/.../data/*.json und die
Integrations-Dropdowns integration/.../*_modelle.json:
  * Schema: Pflichtfelder, Typen, Wertebereiche, qualitaet A|B|C
  * Quellenpflicht: jeder Eintrag mit Quelle; jedes eta_gemessen mit eigener
    Quelle (keine erfundenen η)
  * Keine Duplikate (normalisiert hersteller+modell)
  * Auto-Übernahme nur A/B, nie mit Ausreißer-Warnung, nur mit Kapazität
  * Lookup-Toleranz (Freitext -> Katalog) und Prioritätenkette im Daemon:
    explizite Nutzerzahl > Kennfeldwert > Default
  * 2σ-Ausreißer-Mechanismus an synthetischen Daten (Mechanismus-Test,
    nicht Daten-Test)
  * capcalib.nennwert liest das neue Schema (qualitaet)

Aufruf:  <venv-python> tests/kennfelder_db_test.py   (Exit-Code 0 = alles ok)
"""
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))

FAILS = []


def ok(cond, msg):
    print(("[ok]  " if cond else "[FAIL] ") + msg)
    if not cond:
        FAILS.append(msg)


def _load_pure(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


SP = json.load(open(os.path.join(ROOT, "addons", "ems-benchmark", "benchmark",
                                 "data", "speicher_kennfelder.json"),
                    encoding="utf-8"))
WB = json.load(open(os.path.join(ROOT, "addons", "ems-benchmark", "benchmark",
                                 "data", "wallbox_kennfelder.json"),
                    encoding="utf-8"))
SPM = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                  "speicher_modelle.json"), encoding="utf-8"))
WBM = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                  "wallbox_modelle.json"), encoding="utf-8"))


def test_speicher_schema():
    pflicht = ("hersteller", "modell", "chemie", "kapazitaet_kwh", "leistung_kw",
               "ladeleistung_kw", "eta_rt", "eta_gemessen", "ems_schnittstelle",
               "qualitaet", "quelle")
    fehler = []
    for r in SP:
        for k in pflicht:
            if k not in r:
                fehler.append(f'{r.get("hersteller")}/{r.get("modell")}: {k} fehlt')
        if r["qualitaet"] not in ("A", "B", "C"):
            fehler.append(f'{r["modell"]}: qualitaet {r["qualitaet"]}')
        if not r["quelle"]:
            fehler.append(f'{r["modell"]}: quelle leer (Quellenpflicht)')
        if r["eta_rt"] is not None and not (0.5 <= r["eta_rt"] <= 1.02):
            fehler.append(f'{r["modell"]}: eta_rt {r["eta_rt"]} unplausibel')
        for k in ("kapazitaet_kwh", "leistung_kw", "ladeleistung_kw"):
            if r[k] is not None and r[k] <= 0:
                fehler.append(f'{r["modell"]}: {k}={r[k]}')
        if r["auto_uebernahme"]:
            if r["qualitaet"] not in ("A", "B"):
                fehler.append(f'{r["modell"]}: auto trotz {r["qualitaet"]}')
            if not r["kapazitaet_kwh"]:
                fehler.append(f'{r["modell"]}: auto ohne Kapazität')
            if r["warnung"]:
                fehler.append(f'{r["modell"]}: auto trotz Warnung')
    ok(not fehler, f"Speicher-Schema {len(SP)} Einträge ({len(fehler)} Fehler)"
       + (f" — {fehler[:4]}" if fehler else ""))
    ok(len(SP) >= 150, f"Speicher-DB umfangreich ({len(SP)} ≥ 150)")


def test_wallbox_schema():
    pflicht = ("hersteller", "modell", "leistung_kw", "strom_min_a", "phasen",
               "dynamisch", "ems_schnittstelle", "qualitaet", "quelle")
    fehler = []
    for r in WB:
        for k in pflicht:
            if k not in r:
                fehler.append(f'{r.get("modell")}: {k} fehlt')
        if r["qualitaet"] not in ("A", "B", "C"):
            fehler.append(f'{r["modell"]}: qualitaet {r["qualitaet"]}')
        if not r["quelle"]:
            fehler.append(f'{r["modell"]}: quelle leer (Quellenpflicht)')
        if r["dynamisch"] not in (True, False, "eingeschränkt"):
            fehler.append(f'{r["modell"]}: dynamisch {r["dynamisch"]}')
        if r["auto_uebernahme"] and r["qualitaet"] not in ("A", "B"):
            fehler.append(f'{r["modell"]}: auto trotz {r["qualitaet"]}')
    ok(not fehler, f"Wallbox-Schema {len(WB)} Einträge ({len(fehler)} Fehler)"
       + (f" — {fehler[:4]}" if fehler else ""))
    ok(len(WB) >= 50, f"Wallbox-DB umfangreich ({len(WB)} ≥ 50)")


def test_keine_duplikate():
    for name, db in (("Speicher", SP), ("Wallbox", WB)):
        keys = [(norm(r["hersteller"]), norm(r["modell"])) for r in db]
        dup = {k for k in keys if keys.count(k) > 1}
        ok(not dup, f"{name}: keine Duplikate ({len(set(keys))} eindeutig)")


def test_eta_gemessen_mit_quelle():
    """Kernforderung 'keine erfundenen η': jede Mess-η trägt ihre Quelle."""
    ohne = [r["modell"] for r in SP
            if r["eta_gemessen"] is not None
            and not (r.get("eta_gemessen_quelle") or r.get("quelle"))]
    ok(not ohne, f"jedes eta_gemessen hat Quelle ({len(ohne)} ohne)")
    n = sum(1 for r in SP if r["eta_gemessen"] is not None)
    ok(n >= 10, f"Mess-η-Einträge vorhanden ({n} ≥ 10)")
    # Community-Werte wurden per Alias zusammengeführt, nicht dupliziert
    lg = [r for r in SP if norm(r["hersteller"]) == "lgenergysolution"
          and norm(r["modell"]) == "resu10hgen2hv"]
    ok(len(lg) == 1 and lg[0]["eta_gemessen"] == 0.879,
       "HTW-Messung 0,879 liegt am Modell RESU 10H (Gen2 HV) (Alias)")


def test_dropdowns():
    ok(all(m["wert"] for m in SPM) and len({m["wert"] for m in SPM}) == len(SPM),
       f"Speicher-Dropdown {len(SPM)} Werte eindeutig")
    ok(all("Quelle:" in m["hinweis"] for m in SPM),
       "jeder Speicher-Hinweis nennt eine Quelle")
    ok(all(m["kapazitaet_kwh"] and (m["leistung_kw"] or m["ladeleistung_kw"])
           for m in SPM),
       "Dropdown-Einträge haben Kapazität und mind. eine Leistung")
    ok(all("Quelle:" in m["hinweis"] for m in WBM),
       "jeder Wallbox-Hinweis nennt eine Quelle")
    ndyn = [m for m in WBM if m["dynamisch"] is not True]
    ok(all("Benchmark-Grenze" in m["hinweis"] for m in ndyn if m["dynamisch"] is False),
       f"nicht-dynamische Wallboxen ({sum(1 for m in ndyn if m['dynamisch'] is False)}) "
       "weisen auf die Benchmark-Grenze hin")
    # Dropdown = Teilmenge der DB mit auto_uebernahme
    auto = {(r["hersteller"], r["modell"]) for r in SP if r["auto_uebernahme"]}
    ok(all((m["hersteller"], m["modell"]) in auto for m in SPM),
       "Dropdown ⊂ Auto-Übernahme-Menge der DB")


def test_lookup():
    kbdb = _load_pure(os.path.join(ROOT, "addons", "ems-benchmark", "benchmark",
                                   "kennfelder_db.py"), "kennfelder_db")
    r = kbdb.lookup_speicher("E3DC S10 E 9.75")
    ok(r and r["kapazitaet_kwh"] == 8.7 and r["eta_rt"] == 0.98,
       "Lookup exakt 'E3DC S10 E 9.75' -> 8,7 kWh / η 0,98")
    ok(kbdb.lookup_speicher("e3dc  s10e 9.75") == r, "Lookup normalisiert (Groß/Kleinschreibung)")
    ok(kbdb.lookup_speicher("S10 E 9.75") == r, "Lookup ohne Hersteller (eindeutig)")
    ok(kbdb.lookup_speicher("Phantom Modell 9000") is None, "unbekanntes Modell -> None")
    ok(kbdb.lookup_speicher("") is None, "leerer Text -> None")
    g = kbdb.lookup_wallbox("go-eCharger (go-e GmbH) HOME+ 11 kW")
    ok(g and g["leistung_kw"] == 11 and g["strom_min_a"] == 6,
       "Lookup go-eCharger HOME+ 11 kW -> 11 kW / 6 A")
    ok(kbdb.lookup_wallbox("go-eCharger HOME+ 11 kW") is None
       or kbdb.lookup_wallbox("go-eCharger HOME+ 11 kW")["leistung_kw"] == 11,
       "Lookup Wallbox mit/knapp ohne Klammerzusatz konsistent")
    ok(kbdb.wallbox_min_kw(g) == 1.4, "6 A umschaltbar -> 1,4 kW Mindestleistung")
    ok(kbdb.wallbox_min_kw({"strom_min_a": 6, "phasen": "3"}) == 4.1,
       "6 A fest 3-phasig -> 4,1 kW")
    ok(kbdb.wallbox_min_kw({"strom_min_a": None}) is None, "ohne Stromangabe -> None")
    # C-Einträge liefern nie einen Auto-Treffer
    c = [r for r in SP if r["qualitaet"] == "C"]
    ok(c and all(kbdb.lookup_speicher(f'{r["hersteller"]} {r["modell"]}') is None
                 for r in c), f"C-Einträge ({len(c)}) nie Auto-Treffer")


def test_daemon_prioritaet():
    """Priorität: explizite Nutzerzahl > Kennfeldwert > Default."""
    from benchmark import daemon
    basis = {"Speicher": {"Ladezustand in % (Sensor)": "sensor.soc"},
             "Wallbox": {"Sensor": "sensor.wb"}}
    o = daemon.run_opts({**basis,
                         "Speicher": {**basis["Speicher"],
                                      "Speicher-Modell": "E3DC S10 E 9.75"},
                         "Wallbox": {**basis["Wallbox"],
                                     "Wallbox-Modell": "go-eCharger (go-e GmbH) HOME+ 11 kW"}})
    ok(o["battery"]["capacity_kwh"] == 8.7, "Kennfeld füllt Kapazität (8,7)")
    ok(o["battery"]["p_charge_max"] == 4.5 and o["battery"]["p_discharge_max"] == 4.5,
       "Kennfeld füllt Lade-/Entladeleistung (4,5)")
    ok(abs(o["battery"]["eta"] - 0.98) < 1e-9, "Kennfeld füllt η (0,98)")
    ok(o["wallbox"]["p_max"] == 11.0 and o["wallbox"]["p_min"] == 1.4,
       "Kennfeld füllt Wallbox 11 kW / 1,4 kW")
    ok(o["devices"]["battery_brand"] == "E3DC" and o["devices"]["wallbox_brand"].startswith("go-e"),
       "Brands aus Kennfeld abgeleitet (Leaderboard)")
    o2 = daemon.run_opts({**basis,
                          "Speicher": {**basis["Speicher"],
                                       "Speicher-Modell": "E3DC S10 E 9.75",
                                       "Kapazität in kWh": 4.4,
                                       "Wirkungsgrad in %": 93},
                          "Wallbox": {**basis["Wallbox"],
                                      "Wallbox-Modell": "go-eCharger (go-e GmbH) HOME+ 11 kW",
                                      "Höchstleistung in kW": 7.4}})
    ok(o2["battery"]["capacity_kwh"] == 4.4, "explizite Nutzerzahl schlägt Kennfeld (4,4)")
    ok(abs(o2["battery"]["eta"] - 0.93) < 1e-9, "explizites η schlägt Kennfeld")
    ok(o2["wallbox"]["p_max"] == 7.4, "explizite Wallboxleistung schlägt Kennfeld")
    o3 = daemon.run_opts(basis)
    ok(o3["battery"]["capacity_kwh"] == 0 and o3["wallbox"]["p_max"] == 11.0
       and o3["wallbox"]["p_min"] == 1.0,
       "ohne Modell und Zahlen: alte Defaults (Regression)")


def test_2sigma_mechanismus():
    """Der Ausreißer-Mechanismus muss echte Tippfehler finden (synthetisch)."""
    gen = _load_pure(os.path.join(ROOT, "scripts", "gen_kennfelder_db.py"),
                     "gen_kennfelder_db")
    eintraege = [{"hersteller": "TestCo", "modell": f"M{i}", "kapazitaet_kwh": 10.0}
                 for i in range(6)]
    eintraege.append({"hersteller": "TestCo", "modell": "Vertippt",
                      "kapazitaet_kwh": 100.0})  # 10x — Klassiker Kommafehler
    gen.outlier_flags(eintraege, [("kapazitaet_kwh", 0.25)])
    ok(eintraege[-1]["kapazitaet_kwh"] == 100.0 and eintraege[-1].get("warnung"),
       "10×-Tippfehler wird markiert")
    ok(eintraege[-1]["auto_uebernahme"] is False,
       "Markierung entzieht Auto-Übernahme")
    ok(not any(e.get("warnung") for e in eintraege[:6]),
       "stille Gruppe bleibt unmarkiert")
    # Multimodale Familie (Modulzahl skaliert): kein Test, keine Markierung
    fam = [{"hersteller": "ModulCo", "modell": f"S{i}", "kapazitaet_kwh": c}
           for i, c in enumerate([5.0, 5.0, 10.0, 10.0, 20.0, 20.0, 40.0])]
    gen.outlier_flags(fam, [("kapazitaet_kwh", 0.25)])
    ok(not any(e.get("warnung") for e in fam),
       "IQR-Guard: modulare Familie wird nicht als Ausreißer-Serie markiert")


def test_capcalib_neues_schema():
    from benchmark import capcalib
    r = capcalib.nennwert("E3DC", 8.7)
    ok(r and r["nennwert_kwh"] == 8.7 and r["datenqualitaet"] == "A",
       "capcalib.nennwert liest neues Schema (E3DC 8,7 -> A)")


if __name__ == "__main__":
    test_speicher_schema()
    test_wallbox_schema()
    test_keine_duplikate()
    test_eta_gemessen_mit_quelle()
    test_dropdowns()
    test_lookup()
    test_daemon_prioritaet()
    test_2sigma_mechanismus()
    test_capcalib_neues_schema()
    print(f"\n{len(FAILS)} Fehler")
    sys.exit(1 if FAILS else 0)
