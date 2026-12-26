"""Gezielte Tests auf benchmark.web — das Add-on-Dashboard (bislang ungetestet).

Getestet werden die reinen Teile: _esc_json (XSS-Escaping fuer die eingebettete
JSON-Zeile), _days (DB-Lesung inkl. kaputter quality_flags-JSON), render
(Fallback-Ketten HEMS/Speicher, Aufloesungs-Mapping, Haushalts-ID,
Geraete-Flags) und entity_check (Sensor-Want-Liste, 60-s-Cache, kein
Fehlalarm wenn HA unerreichbar). Kein Netzwerk, kein HA: Temp-SQLite und
gepatchte Module.

Aufruf:  <venv-python> tests/web_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os, json, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import web, store

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


class R:
    """Tagesergebnis-Stub mit den von store.save_day gelesenen Attributen."""
    def __init__(self, opt=7.0, real=8.0, q=0.875, th=3.3, relaxed=False):
        self.optimum_cost, self.real_cost, self.quotient = opt, real, q
        self.battery_throughput_kwh, self.relaxed = th, relaxed


# --- 1) _esc_json: XSS-Schutz der eingebetteten Datenzeile ---
s = web._esc_json({"x": "</script><b>"})
check("1a </ wird zu <\\/ (kein Script-Bruch)", "<\\/" in s and "</" not in s, s)
check("1b JSON bleibt nach Escaping lesbar", json.loads(s)["x"] == "</script><b>")
s2 = web._esc_json({"ä": "ü"})
check("1c Umlaute als \\u-Escapes (ensure_ascii)", "\\u" in s2, s2)

# --- 2) _days: DB-Lesung, Reihenfolge, kaputte quality_flags ---
tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "bench.db")
con = store.store(db)
store.save_day(con, "2026-12-12", "0.13.25", 60, R(), {"coverage": 0.994})
store.save_day(con, "2026-12-11", "0.13.25", 60, R(6, 7, 0.857, 2.0), {})
store.save_skipped(con, "2026-12-10", "0.13.25", 60,
                   {"coverage": 0.0, "reason": "Tag noch nicht abgeschlossen"})
# Explizite Spaltenliste: seit v0.17 (phi-Spalten) hat days 14 Spalten — ohne
# Listen waere dieser Test bei jedem Spalten-Nachzug gelaufen (war er auch).
_DAY_COLS = ("(date, benchmark_version, resolution_min, optimum_cost, real_cost,"
             " quotient, battery_throughput_kwh, relaxed, quality_flags,"
             " pushed, created_at)")
con.execute(f"INSERT INTO days {_DAY_COLS} "
            "VALUES ('2026-12-09','v',60,1,2,3,4,0,'{kaputt',0,0)")
con.execute(f"INSERT INTO days {_DAY_COLS} "
            "VALUES ('2026-12-08','v',60,1,2,3,4,0,NULL,0,0)")
con.commit()
days = web._days(db)
check("2a fuenf Zeilen, aufsteigend nach Datum",
      [d["d"] for d in days] == ["2026-12-08", "2026-12-09", "2026-12-10",
                                 "2026-12-11", "2026-12-12"])
check("2b coverage aus Flags extrahiert",
      abs(days[4]["cov"] - 0.994) < 1e-9 and days[4]["q"] == 0.875)
check("2c Skip-Tag: Grund + None-Werte",
      days[2]["reason"] == "Tag noch nicht abgeschlossen" and days[2]["r"] is None)
check("2d kaputtes quality_flags-JSON -> leere Strings, Werte bleiben",
      days[1]["cov"] == "" and days[1]["reason"] == "" and days[1]["r"] == 2.0)
check("2e NULL quality_flags -> leere Strings",
      days[0]["cov"] == "" and days[0]["rtext"] == "")

# --- 3) render: Fallback-Ketten, Aufloesung, Haushalts-ID, Flags ---
def render_with(opts, hhid_file=None):
    d = tempfile.mkdtemp()
    if hhid_file:
        with open(os.path.join(d, "household_id"), "w") as f:
            f.write(hhid_file)
    # v0.22.0: options.json ist keine Nutzerquelle mehr — die Tests schreiben
    # ihre Werte als user_config.json (die Migrier-/Overlay-Ebene des Add-ons).
    with open(os.path.join(d, "user_config.json"), "w") as f:
        json.dump(opts, f)
    web._DATA_DIR, web._OPTIONS_FILE = d, os.path.join(d, "options.json")
    return web.render(db, "0.13.25-test").decode()


h = render_with({"HEMS": {"Hersteller": "HEMS v6"}, "Speicher": {"Hersteller": "BYD"},
                 "Auflösung": "1 Minute"}, hhid_file="abcdef0123456789")
check("3a v6-Menues landen im Untertitel",
      "HEMS: HEMS v6" in h and "Speicher: BYD" in h)
check("3b Aufloesungs-Menuestring -> 1 min", "Auflösung 1 min" in h)
check("3c Haushalts-ID auf 8 Zeichen gekuerzt",
      "Haushalt abcdef01" in h and "abcdef0123456789" not in h)
check("3d Version sichtbar", "v0.13.25-test" in h)
check("3e keine Platzhalter uebrig",
      all(ph not in h for ph in ("__CSS__", "__LOGO__", "__SITE__", "__VER__",
                                 "__SUB__", "__HP_ON__", "__WB_ON__", "__DATA__",
                                 "__KONFIG__", "__CFG__")))
check("3f Tage-Daten als JSON eingebettet", "2026-12-12" in h)

h = render_with({"Geräte": {"ems_product": "Solaredge Home Hub",
                            "battery_brand": "E3DC"}})
check("3g flache Altbestaende als Fallback",
      "HEMS: Solaredge Home Hub" in h and "Speicher: E3DC" in h)

h = render_with({})
check("3h ohne Angaben Gedankenstrich", "HEMS: –" in h and "Speicher: –" in h)
check("3i ohne Sensor-Flags: HP/WB aus", "const HP_ON=false,WB_ON=false;" in h)

h = render_with({"Wärmepumpe": {"Sensor": "sensor.wp"},
                 "Wallbox": {"Sensor": "  "},
                 "Auflösung": "10 Sekunden (rechenintensiv)"})
check("3j WP-Sensor setzt Flag, Whitespace-Wallbox nicht",
      "const HP_ON=true,WB_ON=false;" in h)
check("3k Aufloesung 'rechenintensiv' -> 10 s", "Auflösung 10 s" in h)

h = render_with({"Auflösung": 300})
check("3l int 300 -> 5 min", "Auflösung 5 min" in h)
h = render_with({"Auflösung": "Quatsch"})
check("3m unparsebare Aufloesung -> Default 1 min", "Auflösung 1 min" in h)
h = render_with({"resolution_min": 60})
check("3n Schluessel resolution_min wird gelesen", "Auflösung 1 min" in h)
h = render_with({"household_id": "deadbeef9999"})
check("3o Haushalts-ID-Fallback aus Optionen", "Haushalt deadbeef" in h)

# Charakterisierung: household_id kommt aus einer lokalen Datei (lokal
# erzeugter Hash, kein Fremdeingabe) und wird unescaped in den Untertitel
# geschrieben — allerdings nur die ersten 8 Zeichen, was die Einstichstelle
# auf 8 Zeichen begrenzt. Bewusst dokumentiert, kein Bug im Bedrohungsmodell.
h = render_with({}, hhid_file="</b>xyz12345")
check("3p Charakterisierung: Haushalts-ID unescaped, auf 8 Zeichen begrenzt",
      "</b>xyz1" in h and "2345" not in h)

# --- 4) entity_check: Want-Liste, Cache, Unerreichbarkeit ---
_orig_fetch = web._ha.fetch_states


def ent_with(opts, states=None, boom=False):
    calls = {"n": 0}

    def fake_fetch(url, token):
        calls["n"] += 1
        if boom:
            raise RuntimeError("HA nicht erreichbar")
        return states or {}

    web._ha.fetch_states = fake_fetch
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "user_config.json"), "w") as f:
        json.dump(opts, f)
    web._DATA_DIR, web._OPTIONS_FILE = d, os.path.join(d, "options.json")
    web._ENT_CACHE["t"] = 0.0
    web._ENT_CACHE["res"] = []
    return web.entity_check(), calls


opts4 = {"Wechselrichter": {"PV Leistung": "sensor.pv"},
         "Zähler": {"Netz gesamt (negativ = Einspeisung)": "sensor.netz"},
         "Speicher": {"Ladezustand in % (Sensor)": "sensor.soc"},
         "Wärmepumpe": {"Sensor": "sensor.wp"},
         "Tarif": {"Preis Bezug (Sensor)": "sensor.preis"}}
res, calls = ent_with(opts4, states={"sensor.pv", "sensor.netz"})
check("4a Want-Liste folgt den Menues",
      [r["entity"] for r in res] == ["sensor.pv", "sensor.netz", "sensor.soc",
                                     "sensor.wp", "sensor.preis"])
check("4b ok-Flag = Existenz in HA-States",
      [r["ok"] for r in res] == [True, True, False, False, False])
res_again = web.entity_check()
check("4c zweiter Aufruf nutzt Cache (kein Fetch)", calls["n"] == 1
      and res_again == res)
res, _ = ent_with(opts4, boom=True)
check("4d HA unerreichbar: keine Meldung statt Fehlalarm", res == [])
res, _ = ent_with({"Zaehler": {"Netz gesamt (negativ = Einspeisung)": "sensor.alt"}})
check("4e ASCII-Schluessel Zaehler als Fallback",
      [r["entity"] for r in res] == ["sensor.alt"])
res, _ = ent_with({"HEMS": {"PV Leistung": "sensor.pvalt"}})
check("4f PV-Menue fehlt -> HEMS-Altbestand greift",
      [r["entity"] for r in res] == ["sensor.pvalt"])
res, _ = ent_with({"Wallbox": {"Sensor": "   "}})
check("4g Whitespace-Sensor zaehlt nicht", res == [])
res, _ = ent_with({})
check("4h leere Optionen -> leere Liste, kein Fetch-Fehler", res == [])

web._ha.fetch_states = _orig_fetch

# --- 5) _summary_extras: Sektionen phi/eta/rc/meta (v0.23.0) ---
import datetime as _dtm
from benchmark import battcalib as _bc

store.save_phi(con, "2026-12-12", {"hp": 0.1277, "batt": 0.1445, "wb": 0.0006})
store.save_phi(con, "2026-12-11", {"hp": 0.1, "batt": 0.2, "wb": -0.05})
_seg = lambda e: {"eta": e, "soc_start": 20, "soc_end": 80}
store.save_batt_calib(con, "2026-12-12", {
    "eta_lade": 0.96, "eta_entlade": 0.97, "eta_rt": 0.9312,
    "n_lade": 5, "n_entlade": 5,
    "bands": {"c": {b: [_seg(0.96)] * 5 for b in _bc.BANDS},
              "d": {b: [_seg(0.97)] * 5 for b in _bc.BANDS}}})


def extras_with(opts, database=None):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "user_config.json"), "w") as f:
        json.dump(opts, f)
    web._DATA_DIR, web._OPTIONS_FILE = d, os.path.join(d, "options.json")
    return web._summary_extras(database or db, "0.23.0-test", _dtm.timezone.utc)


x = extras_with({"Zähler": {"Netz gesamt (negativ = Einspeisung)": "sensor.netz"},
                 "Wechselrichter": {"PV Leistung": "sensor.pv"},
                 "Speicher": {"Wirkungsgrad in %": 95,
                              "Ladezustand in % (Sensor)": "sensor.soc"}})
pt = x["phi"]["tag"]
check("5a phi Tag: Lücke = real − opt", abs(pt["luecke_eur"] - 1.0) < 1e-9)
check("5b phi Tag: Prozent über positive φ normalisiert",
      abs(pt["hp_pct"] - 46.8) < 0.15 and abs(pt["batt_pct"] - 53.0) < 0.15
      and abs(pt["wb_pct"] - 0.2) < 0.05, str(pt))
pm = x["phi"]["monat"]
check("5c phi Monat: negative φ -> 0 %", pm["wb_pct"] == 0.0, str(pm))
check("5d phi Monat: Lücke = Summe über den Monat",
      abs(pm["luecke_eur"] - 4.0) < 1e-9)
check("5e phi Monat: Euro-Werte mitgeführt",
      abs(pm["hp_eur"] - 0.2277) < 1e-9)
et = x["eta"]
check("5f η: 14d-Skalar gültig -> kalibriert + Prozentwerte",
      et["kalibriert"] is True and et["eta_rt_pct"] == 93.1
      and et["eta_lade_pct"] == 96.0 and et["eta_entlade_pct"] == 97.0, str(et))
check("5g η: Datenblatt + Segmente + Band-Tabelle",
      et["datenblatt_pct"] == 95.0 and et["n_segmente"] == 40
      and all(r["eta"] == 0.96 and r["n"] == 5 for r in et["bands"]["c"]))
check("5h η: Status skalar14d (keine milp-Meta)", et["status"] == "skalar14d")
rc = x["rc"]
check("5i RC: ohne Raum-Sensor status no_sensor",
      rc["status"] == "no_sensor" and rc["potential_pct"] is None)
mt = x["meta"]
check("5j Meta: Abdeckung des letzten gewerteten Tages",
      mt["abdeckung_pct"] == 99.4 and mt["abdeckung_tag"] == "2026-12-12")
check("5k Meta: Tage gesamt zählt nur gewertete Tage", mt["tage_gesamt"] == 4)
check("5l Meta: Version und letzter Lauf (tz-aware ISO)",
      mt["version"] == "0.23.0-test" and mt["letzter_lauf"].endswith("+00:00"))
check("5m Meta: Konfig-Quelle migriert bei vollständigen Sensoren",
      mt["konfig_quelle"] == "migriert", str(mt))
x2 = extras_with({})
check("5n Meta: ohne Konfiguration Quelle 'keine'",
      x2["meta"]["konfig_quelle"] == "keine")
empty_db = os.path.join(tempfile.mkdtemp(), "leer.db")
c2 = store.store(empty_db)
c2.close()
x3 = extras_with({}, database=empty_db)
check("5o leere DB: phi None, η ohne Kalibrierung, RC ohne Sensor",
      x3["phi"]["tag"] is None and x3["eta"]["kalibriert"] is None
      and x3["eta"]["status"] == "datenblatt"
      and x3["rc"]["status"] == "no_sensor"
      and x3["meta"]["letzter_lauf"] is None)

print()
if fails:
    print(f"WEB-TESTS FEHLGESCHLAGEN: {len(fails)} — {fails}")
    sys.exit(1)
print("ALLE WEB-TESTS BESTANDEN")
