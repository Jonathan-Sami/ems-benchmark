"""Tests fuer die Konfigurations-Bridge Integration <-> Add-on (v0.22.0).

Zwei Haelfen, ein Vertrag:
  A) Add-on-Seite: userconfig.load_with_settings — seit v0.22.0 ist die
     HA-Integration die EINE Konfigurationsquelle:
     settings.json > user_config.json (nur Migrier-Altbestand) > nichts;
     options.json traegt keine Nutzer-Konfiguration mehr. Quellen-String,
     tolerante Schema-Faelle, is_configured-Gate.
  B) Integrations-Seite: helpers.build_options / flow_prefill — Roundtrip
     build_options(flow_prefill(o)) == o; Kontrakt: jedes Schluesselfeld,
     das der Options-Flow zeigt, laesst build_options durch (sonst
     verschwindet eine Nutzer-Eingabe stillschweigend aus settings.json);
     WP-Modelle loesen im Add-on auf; Entitaetennamen (24 Basis + Extras).

Der Test braucht kein Netzwerk. scipy wird nur ueber den daemon-Import
benoetigt (venv-Python verwenden).

Aufruf:  <venv-python> tests/settings_overlay_test.py   (Exit-Code 0 = alles ok)
"""
import ast
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))

from benchmark import userconfig  # noqa: E402


def _load_pure(name):
    """Reine Module der Integration ohne Paket-Import laden (der __init__.py
    der Integration braucht homeassistant, das hier nicht installiert ist)."""
    spec = importlib.util.spec_from_file_location(
        f"emsb_{name}", os.path.join(ROOT, "integration", "ems_benchmark", f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


helpers = _load_pure("helpers")
const = _load_pure("const")

FAILS = []


def ok(cond, msg):
    if cond:
        print(f"[ok] {msg}")
    else:
        print(f"[FAIL] {msg}")
        FAILS.append(msg)


# ---------------------------------------------------------------- A) Overlay
def test_overlay():
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "options.json"), "w") as f:
            json.dump({"Auflösung": "5 Minuten",
                       "Speicher": {"Wirkungsgrad in %": 90,
                                    "Kapazität in kWh": 10.0}}, f)
        # Vollstaendige, konfiguriert wirkende Migrier-Altbestand-Config
        with open(os.path.join(tmp, "user_config.json"), "w") as f:
            json.dump({"Auflösung": "1 Minute",
                       "Zähler": {"Netz gesamt (negativ = Einspeisung)": "sensor.netz"},
                       "Wechselrichter": {"PV Leistung": "sensor.pv"},
                       "Speicher": {"Wirkungsgrad in %": 92,
                                    "Ladeleistung in kW": 5.0,
                                    "Ladezustand in % (Sensor)": "sensor.soc"}}, f)
        settings = os.path.join(tmp, "settings.json")

        # ohne settings.json: user_config (Migrier-Altbestand) ist die Quelle
        o, src = userconfig.load_with_settings(tmp, settings_paths=[settings])
        ok(o["Auflösung"] == "1 Minute", "user_config ist Nutzerquelle")
        ok(o["Speicher"]["Wirkungsgrad in %"] == 92, "user_config tief gemerged")
        ok("Kapazität in kWh" not in o["Speicher"],
           "options.json-Werte erscheinen nicht mehr (v0.22.0)")
        ok(src == userconfig.SOURCE_ADDON, "Quelle ohne settings.json = migriert")
        ok(userconfig.is_configured(o), "migrierter Altbestand gilt als konfiguriert")

        # mit settings.json: hoechste Prioritaet, Quelle = Integration
        with open(settings, "w") as f:
            json.dump({"schema_version": 1,
                       "options": {"Auflösung": "10 Sekunden (rechenintensiv)",
                                   "Speicher": {"Wirkungsgrad in %": 95}}}, f)
        o, src = userconfig.load_with_settings(tmp, settings_paths=[settings])
        ok(o["Auflösung"] == "10 Sekunden (rechenintensiv)",
           "settings.json ueber user_config.json")
        ok(o["Speicher"]["Wirkungsgrad in %"] == 95, "settings.json tief gemerged")
        ok(o["Speicher"]["Ladeleistung in kW"] == 5.0, "Merge erhaelt Migrier-Werte")
        ok(src == userconfig.SOURCE_SETTINGS, "Quelle mit settings.json = Integration")

        # flaches Alt-Schema ohne options-Block
        with open(settings, "w") as f:
            json.dump({"schema_version": 1, "Tarif": {"Einspeisung": "Direktvermarktung"}}, f)
        o, src = userconfig.load_with_settings(tmp, settings_paths=[settings])
        ok(o["Tarif"]["Einspeisung"] == "Direktvermarktung", "flaches Fallback-Schema")

        # kaputte Datei: Graceful-Fallback auf user_config-Ebene
        with open(settings, "w") as f:
            f.write("{kein json")
        o, src = userconfig.load_with_settings(tmp, settings_paths=[settings])
        ok(src == userconfig.SOURCE_ADDON, "kaputte settings.json -> Migrier-Ebene")

        # leer: kein stiller Betrieb, das Gate erkennt es
        for fn in ("settings.json", "user_config.json"):
            if os.path.exists(os.path.join(tmp, fn)):
                os.remove(os.path.join(tmp, fn))
        o, src = userconfig.load_with_settings(tmp, settings_paths=[settings])
        ok(o == {}, "leeres /data -> leere Config")
        ok(not userconfig.is_configured(o), "leere Config -> nicht konfiguriert")


def test_migrate():
    with tempfile.TemporaryDirectory() as tmp:
        opts_file = os.path.join(tmp, "options.json")
        with open(opts_file, "w") as f:
            json.dump({"Auflösung": "1 Minute", "Port": 8091,
                       "Speicher": {"Kapazität in kWh": 9.9},
                       "Leeres Feld": ""}, f)
        keys = userconfig.migrate_from_options(tmp, opts_file)
        ok(keys == sorted(["Auflösung", "Speicher.Kapazität in kWh"]),
           f"migriert nur Nutzerwerte, ohne 'Port' und ohne Leeres Feld: {keys}")
        with open(os.path.join(tmp, "user_config.json")) as f:
            uc = json.load(f)
        ok(uc == {"Auflösung": "1 Minute", "Speicher": {"Kapazität in kWh": 9.9}},
           "user_config.json == Nutzerwerte, 'Port' bleibt technisches Feld")
        ok(userconfig.migrate_from_options(tmp, opts_file) is None,
           "zweiter Start migriert nichts mehr (idempotent, keine Luecke)")
        # settings.json deckt die Werte ab -> keine Luecke, keine Migration
        sfile = os.path.join(tmp, "settings.json")
        with open(sfile, "w") as f:
            json.dump({"schema_version": 1,
                       "options": {"Auflösung": "5 Minuten",
                                   "Speicher": {"Kapazität in kWh": 1.0}}}, f)
        os.remove(os.path.join(tmp, "user_config.json"))
        ok(userconfig.migrate_from_options(tmp, opts_file, [sfile]) is None,
           "settings.json vorhanden -> Migration unterbleibt (Integration gewinnt)")


# ------------------------------------------------------- B) Bridge-Helfer
FLOW_EINGABE = {
    "base_url": "http://192.168.2.144:8091",
    "Auflösung": "1 Minute",
    "Netz gesamt (negativ = Einspeisung)": "sensor.grid",
    "Netz Bezug (nur bei getrennten Sensoren)": "",
    "Netz Einspeisung (nur bei getrennten Sensoren)": None,
    "Hausverbrauch": "sensor.house",
    "Max. Netzeinspeisung in kW": "0.8",
    "PV Leistung": "sensor.pv",
    "Speichermodell (Hersteller/Modell)": "E3DC S10 E 9.75",
    "Kapazität in kWh": 9.9,
    "Ladeleistung in kW": 2.2,
    "Entladeleistung in kW": 2.2,
    "Wirkungsgrad in %": 95,
    "Ladezustand in % (Sensor)": "sensor.soc",
    "WP-Modell (Kennfeld)": "Alpha Innotec Hybrox 8",
    "Sensor (Wärmepumpe)": "sensor.hp",
    "Außentemperatur (Sensor)": "sensor.outdoor",
    "Vorlauf-Soll (Sensor)": "sensor.flow",
    "Raumtemperatur (Sensor)": None,
    "Sensor (Wallbox)": "sensor.wb",
    "Wallboxmodell (Hersteller/Modell)": "go-eCharger (go-e GmbH) HOME+ 11 kW",
    "Auto anwesend (Binärsensor)": "binary_sensor.wb_conn",
    "Mindestleistung in kW": 1.0,
    "Höchstleistung in kW": 11.0,
    "Preis Bezug (Sensor)": "sensor.price",
    "Einspeisung": "Einspeisevergütung",
    "Sensor Einspeisung (nur bei Direktvermarktung)": None,
    "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)": 0.124,
    "MQTT Sensoren": False,
    helpers.SHARE_KEY: True,
}


def test_helpers():
    opts = helpers.build_options(FLOW_EINGABE)
    ok(opts["Zähler"]["Netz gesamt (negativ = Einspeisung)"] == "sensor.grid",
       "Zähler-Block in Add-on-Form")
    ok(opts["Zähler"]["Netz Einspeisung (nur bei getrennten Sensoren)"] == "",
       "None-Feld wird leerer String (Add-on-Default-Form)")
    ok(opts["Wärmepumpe"]["Sensor"] == "sensor.hp", "WP-Flow-Key -> Add-on-Key 'Sensor'")
    ok(opts["Wallbox"]["Sensor"] == "sensor.wb", "WB-Flow-Key -> Add-on-Key 'Sensor'")
    ok(opts["Wärmepumpe"]["WP-Modell (Kennfeld)"] == "Alpha Innotec Hybrox 8",
       "Kennfeld-Label uebernommen")
    ok(opts[helpers.SHARE_KEY] is True, "Teilen-Schalter uebernommen")
    ok(json.dumps(opts, ensure_ascii=False), "Options sind JSON-serialisierbar")

    # Roundtrip: Prefill aus gespeicherten Options -> wieder gleiche Options
    again = helpers.build_options(helpers.flow_prefill(opts))
    ok(again == opts, "Roundtrip build_options(flow_prefill(o)) == o")

    # settings.json Payload + Dateischreibung
    with tempfile.TemporaryDirectory() as tmp:
        path = helpers.write_settings(tmp, opts, "test")
        payload = json.load(open(path))
        ok(payload["schema_version"] == helpers.SCHEMA_VERSION, "schema_version gesetzt")
        ok(payload["options"] == opts, "options-Block identisch")
        ok(helpers.remove_settings(tmp), "remove_settings loescht die Datei")
        ok(not helpers.remove_settings(tmp), "remove_settings ohne Datei -> False")


def _flow_schema_keys():
    """Alle deutschen Schluesselfelder, die der Config-/Options-Flow zeigt —
    per AST, damit der Test ohne Home-Assistant-Import auskommt."""
    src = open(os.path.join(ROOT, "integration", "ems_benchmark",
                            "config_flow.py"), encoding="utf-8").read()
    keys = set()
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        f = node.func
        lit = isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
        if lit and isinstance(f, ast.Attribute) and f.attr in ("Required", "Optional"):
            keys.add(node.args[0].value)
        elif lit and isinstance(f, ast.Name) and f.id in ("_req", "_opt"):
            keys.add(node.args[0].value)
    return keys


def test_options_flow_deckung():
    """Kontrakt (v0.22.0): jedes Schluesselfeld des Flows muss in
    build_options wieder auftauchen (verschachtelt, teils umbenannt) —
    sonst verschwindet eine Nutzer-Eingabe stillschweigend aus settings.json."""
    shown = _flow_schema_keys()
    shown.discard("base_url")  # technisches Feld, keine Nutzer-Konfiguration
    fixture_luecke = shown - set(FLOW_EINGABE)
    ok(not fixture_luecke,
       f"FLOW_EINGABE deckt alle Flow-Felder ab (Fehlend: {fixture_luecke})")
    flat = set()

    def walk(o):
        for k, v in o.items():
            flat.add(k)
            if isinstance(v, dict):
                walk(v)

    walk(helpers.build_options(FLOW_EINGABE))
    renames = {"Sensor (Wärmepumpe)", "Sensor (Wallbox)",
               "Speichermodell (Hersteller/Modell)",   # -> Speicher.Speicher-Modell
               "Wallboxmodell (Hersteller/Modell)"}   # -> Wallbox.Wallbox-Modell
    missing = {k for k in shown if k not in flat and k not in renames}
    ok(not missing, f"Flow-Felder alle in build_options ({len(shown)} Felder, fehlen: {missing})")

    # Kennfeld-Liste der Integration loest im Add-on auf
    modelle = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                          "wp_modelle.json"), encoding="utf-8"))
    from benchmark import kennfeld
    ok(all(kennfeld.resolve_model(m) is not None for m in modelle),
       f"alle {len(modelle)} wp_modelle loesen im Add-on auf")

    # Entitaetennamen in strings/translations: 24 Basis + Extras (v0.23.0)
    strings = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                          "strings.json"), encoding="utf-8"))
    names = strings["entity"]["sensor"]
    erwartet = ({f"{m}_{p}" for m, *_ in const.METRICS for p, _ in const.PERIODS}
                | {key for key, *_r in const.EXTRAS})
    n_soll = 24 + len(const.EXTRAS)
    ok(set(names) == erwartet and len(names) == n_soll,
       f"{n_soll} Entitaetennamen in strings.json ({len(names)})")
    for lang in ("en", "de"):
        t = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                        "translations", f"{lang}.json"), encoding="utf-8"))
        ok(set(t["entity"]["sensor"]) == erwartet, f"translations/{lang}.json vollstaendig")
        ok(set(t["entity"].get("binary_sensor", {}))
           == {key for key, _l, _p in const.EXTRA_BINARY},
           f"translations/{lang}.json: Binary-Namen vollständig")
    # Flow-Texte: Auto-Erkennung + Fortgeschrittenen-Feld in beiden Sprachen
    for lang in ("en", "de"):
        t = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                        "translations", f"{lang}.json"), encoding="utf-8"))
        cfg = t["config"]["step"]
        ok("user_adresse" in cfg and "init_adresse" in cfg
           and "addon_unreachable" in t["config"].get("error", {}),
           f"translations/{lang}.json: Ausnahmefeld + Fehlertext vorhanden")


def test_run_opts_annahme():
    """Das Add-on muss die von der Integration erzeugten Options unverdaut fressen."""
    from benchmark import daemon
    opts = helpers.build_options(FLOW_EINGABE)
    o = daemon.run_opts(opts)
    ok(o["resolution_sec"] == 60, "run_opts: Aufloesung 1 Minute -> 60 s")
    ok("sensor.soc" in (o["entities"] or {}).values(), "run_opts: SOC-Sensor uebernommen")
    ok(o["battery"]["capacity_kwh"] == 9.9, "run_opts: Kapazitaet uebernommen")
    ok(o["hp"]["p_min"] > 0, "run_opts: WP-Grenzen gesetzt")
    ok(o["share"] is True, "run_opts: Teilen-Schalter erreicht daemon")
    # Kennfeld-Label muss dem Add-on bekannt sein (resolve_model)
    from benchmark import kennfeld
    ok(kennfeld.resolve_model(opts["Wärmepumpe"]["WP-Modell (Kennfeld)"]) is not None,
       "Kennfeld-Label der Integration loest im Add-on auf")


if __name__ == "__main__":
    test_overlay()
    test_migrate()
    test_helpers()
    test_options_flow_deckung()
    test_run_opts_annahme()
    print(f"\n{len(FAILS)} Fehler")
    sys.exit(1 if FAILS else 0)
