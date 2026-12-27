"""Tests auf daemon.run_opts — die Config-Aufnahme des Add-ons.

run_opts ist der Einstieg fuer ALLES: jedes Dashboard-Feld und jede
Supervisor-Option laeuft hier durch, bevor Modell, Qualitaet oder Dashboard
etwas damit anfangen. Die Funktion traegt drei Kompatibilitaets-Schichten:

  1. v6-Pfad (ab v0.7): deutsche Aufklapp-Menues HEMS/Zaehler/Wechselrichter/
     Speicher/Waermepumpe/Wallbox/Tarif; Zaehler und Wechselrichter koennen
     bei Aelter-Installationen noch flach im HEMS-Menue liegen.
  2. Alt-Pfad: Sensoren dict ODER MariaDB-artige Liste {Funktion, Entitaet},
     Batterie/Grenzwerte/Geraete mit drei Schluessel-Varianten (deutsch,
     snake_case, englisch).
  3. Einspeisung: Direktvermarktung (Sensor) vs. feste Verguetung.

Getestet wird der echte Code, kein Modell davon. Der Test braucht kein
Netzwerk und keine Dateien.

Aufruf:  <venv-python> tests/run_opts_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os

os.environ.setdefault("BENCH_HA_URL", "http://127.0.0.1:1")   # nie erreichbar

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))
from benchmark import daemon    # noqa: E402

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  {info}" if info and not cond else ""))
    if not cond:
        fails.append(name)


# ---------------------------------------------------------------- norm_hems
check("_norm_key entfernt Nicht-Alnum", daemon._norm_key("Netz Bezug (nur!)") == "netzbezugnur")
check("_norm_key None -> leerer String", daemon._norm_key(None) == "")
check("norm_hems bekannter Hersteller", daemon.norm_hems("Fronius") == "Fronius")
check("norm_hems normalisiert Gross/Kleinschreibung und Satzzeichen",
      daemon.norm_hems("  fro-nius ") == "Fronius")
check("norm_hems Sonderzeichen Grad",
      daemon.norm_hems("1KOMMA5° (Heartbeat AI)") == "1KOMMA5° (Heartbeat AI)")
check("norm_hems unbekannt -> eigene", daemon.norm_hems("Mondtechnik GmbH") == "eigene")
check("norm_hems leer -> leer (nicht 'eigene')", daemon.norm_hems("") == "")
check("norm_hems None -> leer", daemon.norm_hems(None) == "")

# ------------------------------------------------------- v6-Erkennung
# Jeder der v6-Schluessel allein schaltet auf den Menue-Pfad; auch die
# ASCII-Variante Waermepumpe ohne Umlaut.
check("v6-Pfad ab 'Waermepumpe' (ASCII-Fallback)",
      "min_coverage" in daemon.run_opts({"Waermepumpe": {}}))
check("Alt-Pfad ohne v6-Schluessel",
      "min_coverage" in daemon.run_opts({"Sensoren": {}}))  # Alt liefert auch min_coverage
# Unterscheidung ueber devices-Form: v6 nutzt ems_product aus HEMS-Menue
check("v6-Pfad bei 'HEMS'-Menue",
      daemon.run_opts({"HEMS": {"Hersteller": "evcc"}})["devices"]["ems_product"] == "evcc")

# ---------------------------------------------------------------- v6: Aufbau
v6 = {
    "HEMS": {"Hersteller": "Fronius", "PV Leistung": "sensor.flach_pv"},
    "Zähler": {"Netz gesamt (negativ = Einspeisung)": "sensor.netz"},
    "Speicher": {"Kapazität in kWh": 9.88, "Ladeleistung in kW": 5.0,
                 "Entladeleistung in kW": 5.0, "Wirkungsgrad in %": 95,
                 "Ladezustand in % (Sensor)": "sensor.soc", "Hersteller": "BYD"},
    "Wärmepumpe": {"Sensor": "sensor.wp", "Mindestleistung in kW": 0.4,
                   "Höchstleistung in kW": 2.5, "Hersteller": "Alpha Innotec"},
    "Wallbox": {},
    "Tarif": {"Einspeisung": "Direktvermarktung",
              "Preis Bezug (Sensor)": "sensor.price_imp",
              "Sensor Einspeisung (nur bei Direktvermarktung)": "sensor.price_exp"},
    "MQTT Sensoren": True,
    daemon.SHARE_KEY: True,
}
r = daemon.run_opts(v6)
check("v6 Entities aus Zaehler-Menue", r["entities"]["grid_net"] == "sensor.netz")
check("v6 Rueckwaertskompatibilitaet: PV flach im HEMS-Menue",
      r["entities"]["pv"] == "sensor.flach_pv")
check("v6 eigenes Wechselrichter-Menue gewinnt ueber flachen Wert",
      daemon.run_opts({**v6, "Wechselrichter": {"PV Leistung": "sensor.echt_pv"}})
      ["entities"]["pv"] == "sensor.echt_pv")
check("v6 Speicher-Werte", r["battery"]["capacity_kwh"] == 9.88
      and r["battery"]["p_charge_max"] == 5.0
      and r["battery"]["p_discharge_max"] == 5.0)
check("v6 Wirkungsgrad 95 % -> 0.95", abs(r["battery"]["eta"] - 0.95) < 1e-9)
check("v6 WP-Grenzen (ohne Kennfeld: kennfeld=None)",
      r["hp"] == {"p_min": 0.4, "p_max": 2.5, "kennfeld": None})
check("v6 Wallbox ohne Sensor -> Grenzen 1.0/11.0",
      r["wallbox"] == {"p_min": 1.0, "p_max": 11.0})
check("v6 _devices_on: WP an, Wallbox aus",
      r["_devices_on"] == {"hp": True, "wb": False})
check("v6 Direktvermarktung: Preis-Exp-Sensor gesetzt, fix leer",
      r["entities"]["price_exp"] == "sensor.price_exp" and r["price_exp_fixed"] == "")
check("v6 share-Flag ueberetzt", r["share"] is True and r["mqtt"] is True)
check("v6 Konstanten", r["min_coverage"] == 0.90 and r["kappa"] == 0.05)
check("v6 devices-Marken", r["devices"] == {
    "ems_product": "Fronius", "battery_brand": "BYD", "pv_brand": "",
    "hp_brand": "Alpha Innotec", "wallbox_brand": ""})
check("v6 devices-Marken: ohne Hersteller-Feld leer (Schema 0.15 hat es nicht mehr)",
      daemon.run_opts({**v6, "Wärmepumpe": {"Sensor": "sensor.wp"}})["devices"]["hp_brand"] == "")

# v6: Kennfeld-Konfiguration (ab v0.14.3/v0.15.0). Das WP-Menue bietet jetzt ein
# Modell-Dropdown; damit bekommt das interne hp-Dict einen kennfeld-Block, und
# die Marke kommt aus dem Modell statt aus einem eigenen Hersteller-Feld.
kfwp = {**v6, "Wärmepumpe": {
    "Sensor": "sensor.wp",
    "WP-Modell (Kennfeld)": "Alpha Innotec Hybrox 8",
    "Außentemperatur (Sensor)": "sensor.t_amb",
    "Vorlauf-Soll (Sensor)": "sensor.t_flow",
    "Heizkurve Steigung": 0.35, "Heizkurve Niveau": 28.0}}
rk = daemon.run_opts(kfwp)
check("v6 Kennfeld: Modell-ID aus Dropdown-Label",
      rk["hp"]["kennfeld"]["modell"] == "alpha-innotec-hybrox-8", str(rk["hp"]["kennfeld"]))
check("v6 Kennfeld: Heizkurve uebernommen",
      rk["hp"]["kennfeld"]["steigung"] == 0.35 and rk["hp"]["kennfeld"]["niveau"] == 28.0)
check("v6 Kennfeld: Heizkurve-Defaults 0.5/25.0",
      daemon.run_opts({**v6, "Wärmepumpe": {"WP-Modell (Kennfeld)": "Alpha Innotec Hybrox 8"}})
      ["hp"]["kennfeld"] == {"modell": "alpha-innotec-hybrox-8", "steigung": 0.5, "niveau": 25.0})
check("v6 Kennfeld: alte Schluessel 'Kennfeld-Modell (optional)' und 'Heizkurz ...'",
      daemon.run_opts({**v6, "Wärmepumpe": {
          "Kennfeld-Modell (optional)": "alpha-innotec-hybrox-8",
          "Heizkurz Steigung": 0.4, "Heizkurz Niveau": 30.0}})["hp"]["kennfeld"]
      == {"modell": "alpha-innotec-hybrox-8", "steigung": 0.4, "niveau": 30.0})
check("v6 Kennfeld: Marke folgt dem Modell",
      rk["devices"]["hp_brand"] == "Alpha Innotec")
check("v6 Kennfeld: Muell-Label -> kein Kennfeld-Block (Modell laeuft ohne)",
      daemon.run_opts({**v6, "Wärmepumpe": {"WP-Modell (Kennfeld)": "Phantom WP 9000"}})["hp"]["kennfeld"] is None)
check("v6 Kennfeld: Kennfeld ohne Sensor laesst Grenzen unveraendert",
      daemon.run_opts({**v6, "Wärmepumpe": {
          "WP-Modell (Kennfeld)": "Alpha Innotec Hybrox 8",
          "Mindestleistung in kW": 0.4, "Höchstleistung in kW": 2.5}})["hp"]["p_min"] == 0.4)
check("v6 Temperatur-Sensoren landen bei entities",
      rk["entities"]["t_amb"] == "sensor.t_amb" and rk["entities"]["t_flow"] == "sensor.t_flow")
check("v6 Temperatur-Sensoren fehlen -> leerer String (kein KeyError)",
      daemon.run_opts(v6)["entities"]["t_amb"] == "" and daemon.run_opts(v6)["entities"]["t_flow"] == "")
check("v6 WP-Grenzen-Defaults ohne Felder (Schema 0.15: keine Grenzen mehr)",
      daemon.run_opts({**v6, "Wärmepumpe": {"Sensor": "sensor.wp"}})["hp"]["p_min"] == 0.5
      and daemon.run_opts({**v6, "Wärmepumpe": {"Sensor": "sensor.wp"}})["hp"]["p_max"] == 2.0)

# v6: feste Verguetung statt Direktvermarktung
v6fix = {**v6, "Tarif": {"Einspeisung": "Einspeisevergütung",
                         "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)": 0.078,
                         "Preis Bezug (Sensor)": "sensor.price_imp",
                         "Sensor Einspeisung (nur bei Direktvermarktung)": "sensor.price_exp"}}
rf = daemon.run_opts(v6fix)
check("v6 Einspeiseverguetung: fix gesetzt, Sensor leer",
      rf["price_exp_fixed"] == "0.078" and rf["entities"]["price_exp"] == "")
check("v6 fix=None -> leerer String",
      daemon.run_opts({**v6, "Tarif": {"Einspeisung": "Einspeisevergütung"}})["price_exp_fixed"] == "")

# v6: Aufloesung inkl. ASCII-Fallback und Klemmen
check("v6 Aufloesung 10 Sekunden",
      daemon.run_opts({**v6, "Auflösung": "10 Sekunden"})["resolution_sec"] == 10)
check("v6 Aufloesung rechenintensiv -> 10",
      daemon.run_opts({**v6, "Auflösung": "10 Sekunden (rechenintensiv)"})["resolution_sec"] == 10)
check("v6 Aufloesung 5 Minuten",
      daemon.run_opts({**v6, "Auflösung": "5 Minuten"})["resolution_sec"] == 300)
check("v6 unbekannte Aufloesung -> 60",
      daemon.run_opts({**v6, "Auflösung": "3 Minuten"})["resolution_sec"] == 60)
check("v6 ASCII-Schluessel Aufloesung",
      daemon.run_opts({**v6, "Aufloesung": "5 Minuten"})["resolution_sec"] == 300)
check("v6 Aufloesung fehlt -> 60", daemon.run_opts(v6)["resolution_sec"] == 60)

# v6: Randfaelle
check("v6 Wirkungsgrad 100 -> 1.0",
      daemon.run_opts({**v6, "Speicher": {}})["battery"]["eta"] == 1.0)
check("v6 Speicher leer -> Kapazitaet 0, Grenzen 0",
      daemon.run_opts({**v6, "Speicher": {}})["battery"]["capacity_kwh"] == 0.0)
check("v6 Kapazitaet '' -> 0 (or-Guard)",
      daemon.run_opts({**v6, "Speicher": {"Kapazität in kWh": ""}})["battery"]["capacity_kwh"] == 0.0)
check("v6 WP ohne Sensor -> Geraet aus",
      daemon.run_opts({**v6, "Wärmepumpe": {}})["_devices_on"]["hp"] is False)
check("v6 pv_brand flacher Fallback 'Wechselrichter' im HEMS-Menue",
      daemon.run_opts({**v6, "HEMS": {"Hersteller": "Fronius",
                                      "Wechselrichter": "KOSTAL"}})["devices"]["pv_brand"] == "KOSTAL")

# ------------------------------------------------------------- Alt-Pfad
alt = {
    "Sensoren": {
        "PV Leistung": "sensor.pv",
        "Netz gesamt (negativ = Einspeisung)": "sensor.netz",
        "Netz Bezug (nur bei getrennten Sensoren)": "sensor.bezug",
        "Hausverbrauch": "sensor.haus",
        "Wärmepumpe Leistung": "sensor.wp",
        "Preis Bezug": "sensor.preis",
    },
    "Batterie": {"Kapazität in kWh": 10.0, "Ladeleistung in kW": 4.6,
                 "Entladeleistung in kW": 4.6, "Wirkungsgrad in %": 93},
    "Grenzwerte": {"Wärmepumpe mindestens in kW": 0.5, "Wallbox höchstens in kW": 11.0},
    "Geräte": {"HEMS": "evcc", "Speicher": "E3/DC"},
    "Einspeisung": {"Feste Vergütung in €/kWh": 0.08},
}
a = daemon.run_opts(alt)
check("alt Vorzeichen-Pick: 'Netz Bezug' trifft langen Schluessel",
      a["entities"]["grid_import"] == "sensor.bezug")
check("alt Entities", a["entities"]["pv"] == "sensor.pv"
      and a["entities"]["hp"] == "sensor.wp"
      and a["entities"]["price_imp"] == "sensor.preis")
check("alt share IMMER False (Opt-in-Schutz)",
      daemon.run_opts({**alt, daemon.SHARE_KEY: True})["share"] is False)
check("alt Batterie", a["battery"]["capacity_kwh"] == 10.0
      and abs(a["battery"]["eta"] - 0.93) < 1e-9)
check("alt Grenzwerte-Defaults", a["hp"]["p_min"] == 0.5 and a["wallbox"]["p_max"] == 11.0)
check("alt Einspeisung fix", a["price_exp_fixed"] == "0.08")
check("alt devices deutsch", a["devices"]["ems_product"] == "evcc"
      and a["devices"]["battery_brand"] == "E3/DC")

# MariaDB-artige Zeilen
zeilen = {"Sensoren": [
    {"Funktion": "PV Leistung", "Entität": "sensor.pv"},
    {"Funktion": "Preis Bezug", "Entität": "sensor.preis"},
    {"Funktion": "Ohne Entität"},
    {"Entität": "sensor.waise"},
    "kein dict",
]}
z = daemon.run_opts(zeilen)
check("alt MariaDB-Zeilen -> Entities", z["entities"]["pv"] == "sensor.pv"
      and z["entities"]["price_imp"] == "sensor.preis")
check("alt MariaDB-Zeilen: unvollstaendige Zeilen ignoriert",
      z["entities"]["grid_net"] == "")

# Aufloesung im Alt-Pfad: String > Sekunden > Minuten > Default
check("alt Aufloesung String", daemon.run_opts({**alt, "Auflösung": "1 Minute"})["resolution_sec"] == 60)
check("alt Aufloesung Sekunden int", daemon.run_opts({**alt, "Auflösung": 30})["resolution_sec"] == 30)
check("alt Aufloesung_in_Sekunden", daemon.run_opts({**alt, "Auflösung_in_Sekunden": 120})["resolution_sec"] == 120)
check("alt aufloesung_minuten", daemon.run_opts({**alt, "aufloesung_minuten": 5})["resolution_sec"] == 300)
check("alt resolution_min Default 1 -> 60", daemon.run_opts(alt)["resolution_sec"] == 60)
check("alt Klemmung nach unten", daemon.run_opts({**alt, "Auflösung": 5})["resolution_sec"] == 10)
check("alt Klemmung nach oben", daemon.run_opts({**alt, "Auflösung": 3600})["resolution_sec"] == 600)

# Schluessel-Varianten und Ketten
check("alt snake_case Sensoren + engl. Batterie",
      daemon.run_opts({"sensoren": {"pv": "sensor.pv"},
                       "battery": {"capacity_kwh": 5, "eta": 0.9}})["battery"]["eta"] == 0.9)
check("alt pick-Fallback 'pv' trifft 'pv_leistung'",
      daemon.run_opts({"Sensoren": {"pv_leistung": "sensor.x"}})["entities"]["pv"] == "sensor.x")
check("alt pick ignoriert leere Werte",
      daemon.run_opts({"Sensoren": {"PV Leistung": "", "pv": "sensor.echt"}})["entities"]["pv"] == "sensor.echt")
check("alt wirkungsgrad_prozent-Fallback",
      daemon.run_opts({"Batterie": {"wirkungsgrad_prozent": 90}})["battery"]["eta"] == 0.9)
check("alt preis_einspeisung_fix_eur-Fallback",
      daemon.run_opts({"preis_einspeisung_fix_eur": 0.06})["price_exp_fixed"] == "0.06")
check("alt price_exp_fixed-Englisch-Fallback",
      daemon.run_opts({"price_exp_fixed": "0.05"})["price_exp_fixed"] == "0.05")
check("alt price_exp aus Sensoren 'Preis Einspeisung'",
      daemon.run_opts({"Sensoren": {"Preis Einspeisung": "sensor.pe"}})["entities"]["price_exp"] == "sensor.pe")
check("alt Einspeisung.Sensor schlägt Sensoren-Fallback",
      daemon.run_opts({"Sensoren": {"Preis Einspeisung": "sensor.pe"},
                       "Einspeisung": {"Sensor": "sensor.besser"}})["entities"]["price_exp"] == "sensor.besser")
check("alt devices snake_case-Fallback",
      daemon.run_opts({"Geräte": {"hersteller_hems": "Tibber"}})["devices"]["ems_product"] == "Tibber")
check("alt devices: leerer String faellt NICHT durch (Charakterisierung)",
      daemon.run_opts({"Geräte": {"HEMS": "", "hersteller_hems": "Tibber"}})["devices"]["ems_product"] == "")
check("Balkon: Max. Netzeinspeisung als String -> float",
      daemon.run_opts({"Zähler": {"Max. Netzeinspeisung in kW": "0.8"}})["grid_export_limit_kw"] == 0.8)
check("Balkon: Max. Netzeinspeisung als float bleibt float",
      daemon.run_opts({"Zähler": {"Max. Netzeinspeisung in kW": 0.8}})["grid_export_limit_kw"] == 0.8)
check("Balkon: ohne Feld -> None (kein Limit)",
      daemon.run_opts({"Zähler": {}})["grid_export_limit_kw"] is None)
check("Balkon: leerer String -> None",
      daemon.run_opts({"Zähler": {"Max. Netzeinspeisung in kW": "  "}})["grid_export_limit_kw"] is None)

print()
if fails:
    print(f"{len(fails)} FEHLGESCHLAGEN: {fails}")
    sys.exit(1)
print("Alle Checks ok.")
