"""Tests fuer die Konfigurations-Bridge Integration <-> Add-on (v0.19.0).

Zwei Haelfen, ein Vertrag:
  A) Add-on-Seite: userconfig.load_with_settings — Overlay-Prioritaet
     settings.json > user_config.json > options.json, Quellen-String,
     tolerante Schema-Faelle.
  B) Integrations-Seite: helpers.build_options / flow_prefill — deutsche
     Schluessel identisch zum Supervisor-Schema in addons/ems-benchmark/
     config.yaml; Roundtrip build_options(flow_prefill(o)) == o; WP-Modell-
     Liste der Integration == Dropdown des Add-ons; 24 Entitaetennamen.

Der Test braucht kein Netzwerk. scipy wird nur ueber den daemon-Import
benoetigt (venv-Python verwenden).

Aufruf:  <venv-python> tests/settings_overlay_test.py   (Exit-Code 0 = alles ok)
"""
import importlib.util
import json
import os
import re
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
        opts_file = os.path.join(tmp, "options.json")
        with open(opts_file, "w") as f:
            json.dump({"Auflösung": "5 Minuten",
                       "Speicher": {"Wirkungsgrad in %": 90,
                                    "Kapazität in kWh": 10.0}}, f)
        with open(os.path.join(tmp, "user_config.json"), "w") as f:
            json.dump({"Auflösung": "1 Minute",
                       "Speicher": {"Wirkungsgrad in %": 92}}, f)
        settings = os.path.join(tmp, "settings.json")

        # ohne settings.json: user_config gewinnt, Quelle = Add-on-Reiter
        o, src = userconfig.load_with_settings(tmp, opts_file, [settings])
        ok(o["Auflösung"] == "1 Minute", "user_config ueber options.json")
        ok(o["Speicher"]["Wirkungsgrad in %"] == 92, "user_config tief gemerged")
        ok(src == userconfig.SOURCE_ADDON, "Quelle ohne settings.json = Add-on-Reiter")

        # mit settings.json: hoechste Prioritaet, Quelle = Integration
        with open(settings, "w") as f:
            json.dump({"schema_version": 1,
                       "options": {"Auflösung": "10 Sekunden (rechenintensiv)",
                                   "Speicher": {"Wirkungsgrad in %": 95}}}, f)
        o, src = userconfig.load_with_settings(tmp, opts_file, [settings])
        ok(o["Auflösung"] == "10 Sekunden (rechenintensiv)",
           "settings.json ueber user_config.json")
        ok(o["Speicher"]["Wirkungsgrad in %"] == 95, "settings.json tief gemerged")
        ok(o["Speicher"]["Kapazität in kWh"] == 10.0, "Merge erhaelt options-Werte")
        ok(src == userconfig.SOURCE_SETTINGS, "Quelle mit settings.json = Integration")

        # flaches Alt-Schema ohne options-Block
        with open(settings, "w") as f:
            json.dump({"schema_version": 1, "Tarif": {"Einspeisung": "Direktvermarktung"}}, f)
        o, src = userconfig.load_with_settings(tmp, opts_file, [settings])
        ok(o["Tarif"]["Einspeisung"] == "Direktvermarktung", "flaches Fallback-Schema")

        # kaputte Datei: Graceful-Fallback auf options-Ebene
        with open(settings, "w") as f:
            f.write("{kein json")
        o, src = userconfig.load_with_settings(tmp, opts_file, [settings])
        ok(src == userconfig.SOURCE_ADDON, "kaputte settings.json -> Add-on-Reiter")


# ------------------------------------------------------- B) Bridge-Helfer
FLOW_EINGABE = {
    "base_url": "http://192.168.2.144:8091",
    "Auflösung": "1 Minute",
    "Netz gesamt (negativ = Einspeisung)": "sensor.grid",
    "Netz Bezug (nur bei getrennten Sensoren)": "",
    "Netz Einspeisung (nur bei getrennten Sensoren)": None,
    "Hausverbrauch": "sensor.house",
    "PV Leistung": "sensor.pv",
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


def test_schema_deckung():
    """Die deutschen Schluessel der Integration müssen im Add-on-Schema existieren."""
    cfg = open(os.path.join(ROOT, "addons", "ems-benchmark", "config.yaml"),
               encoding="utf-8").read()
    opts = helpers.build_options(FLOW_EINGABE)
    missing = []

    def check(block, keys):
        for k in keys:
            if k and f'"{k}"' not in cfg and f"{k}:" not in cfg and f"{k} " not in cfg:
                missing.append(f"{block}.{k}")

    check("Zähler", list(opts["Zähler"]))
    check("Speicher", list(opts["Speicher"]))
    check("Wärmepumpe", list(opts["Wärmepumpe"]))
    check("Wallbox", list(opts["Wallbox"]))
    check("Tarif", list(opts["Tarif"]))
    check("Top", ["Auflösung", "MQTT Sensoren", helpers.SHARE_KEY])
    ok(not missing, f"alle Schluessel im Add-on-Schema (fehlen: {missing})")

    # Kennfeld-Liste der Integration == Dropdown des Add-ons
    m = re.search(r"WP-Modell \(Kennfeld\): list\((.*?)\)\n", cfg, re.S)
    labels = [x.strip() for x in m.group(1).split("|")]
    modelle = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                          "wp_modelle.json"), encoding="utf-8"))
    ok(labels == modelle, f"wp_modelle.json == config.yaml-Dropdown ({len(labels)} Modelle)")

    # 24 Entitaetennamen in strings/translations
    strings = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                          "strings.json"), encoding="utf-8"))
    names = strings["entity"]["sensor"]
    erwartet = {f"{m}_{p}" for m, *_ in const.METRICS for p, _ in const.PERIODS}
    ok(set(names) == erwartet and len(names) == 24,
       f"24 Entitaetennamen in strings.json ({len(names)})")
    for lang in ("en", "de"):
        t = json.load(open(os.path.join(ROOT, "integration", "ems_benchmark",
                                        "translations", f"{lang}.json"), encoding="utf-8"))
        ok(set(t["entity"]["sensor"]) == erwartet, f"translations/{lang}.json vollstaendig")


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
    test_helpers()
    test_schema_deckung()
    test_run_opts_annahme()
    print(f"\n{len(FAILS)} Fehler")
    sys.exit(1 if FAILS else 0)
