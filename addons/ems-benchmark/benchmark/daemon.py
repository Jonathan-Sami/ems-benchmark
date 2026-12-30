"""Entry point: nightly benchmark of yesterday (+ backfill), then push.

Konfiguration v0.4.0: deutsch (inkl. Umlaute) im Supervisor-Schema. Fixwerte,
die kein Nutzer anfassen soll: Zeitzone (Container-TZ Europe/Berlin),
Sensorabdeckungs-Gate 90 %, Verschleiß-Aufschlag 5 ct/kWh.
API-URL, HA-URL, Port und App-Version sind Konstanten — nicht konfigurierbar.
Der Push startet zu einem zufälligen Zeitpunkt zwischen 00:30 und 04:30,
damit bei vielen Haushalten nicht alle gleichzeitig auf dem Server stehen.
"""
import datetime as dtm
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from benchmark import ha, quality, store, push, userconfig, series, battcalib, rcfit, capcalib
from benchmark.manufacturers import MANUFACTURERS
from benchmark.model import (BenchConfig, BatteryConfig, DeviceLimits, DayData,
                             run_day, run_day_band_eta, run_day_thermal,
                             shapley_split)
from benchmark import kennfeld
from benchmark import kennfelder_db

# Die echte Add-on-Version wird beim Build aus dem Supervisor-Build-Arg
# in /opt/benchmark/VERSION gebrannt (Env-Var HASSIO_ADDON_VERSION gibt es nicht).
def _addon_version():
    try:
        with open("/opt/benchmark/VERSION") as f:
            v = f.read().strip()
        if v:
            return v
    except Exception:
        pass
    # Ausserhalb des Add-on-Containers (Tests, Nachtschicht-Re-Runs) gibt es
    # /opt/benchmark/VERSION nicht. Ohne diesen Pfad lief jeder ausserhalb
    # erzeugte Lauf mit einem veralteten String auf — Ergebnisse waren dann
    # einer Modellversion zugeordnet, die es nicht mehr gibt (16.12. real:
    # Klon 0.15.2, Label 0.13.25). config.yaml liegt direkt ueber dem Paket.
    try:
        cfg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "config.yaml")
        with open(cfg, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("version:"):
                    v = s.split(":", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
    except Exception:
        pass
    return "0.13.25"

BENCHMARK_VERSION = _addon_version()
# Opt-in-Schalter (native Supervisor-Option): ohne Zustimmung wird nichts gesendet.
SHARE_KEY = "Teile einen Index pro Tag, mach den Vergleich für alle genauer"
DATA_DIR = os.environ.get("BENCH_DATA", "/data")
OPTIONS_FILE = os.environ.get("BENCH_OPTIONS", "/data/options.json")

# Fest im Code (Integritaet + Bedienbarkeit):
API_URL = os.environ.get("BENCH_API_URL", "https://www.ems-benchmark.de")
HA_URL = os.environ.get("BENCH_HA_URL", "http://supervisor/core/api")
DASHBOARD_PORT = int(os.environ.get("BENCH_PORT", "8091"))

# Klare Anleitung statt stillem Leerlauf mit leeren Sensoren (v0.22.0):
# ohne Konfiguration aus der Integration werden keine Tage bewertet.
CONFIG_NOTICE = (
    "KEINE KONFIGURATION — der EMS-Benchmark braucht Sensoren, Speicher und "
    "Tarif aus der Home-Assistant-Integration 'EMS Benchmark'. Bitte in HA "
    "einrichten: Einstellungen -> Ger\u00e4te -> 'EMS Benchmark' hinzuf\u00fcgen "
    "(der Assistent fragt alles ab). Bis dahin werden keine Tage bewertet.")


def dashboard_port():
    """Port fuer das Dashboard: Env BENCH_PORT (Tests) > options.json 'Port'
    (einziges Feld, das seit v0.22.0 aus options.json gelesen wird) > 8091."""
    try:
        with open(OPTIONS_FILE) as f:
            p = int(json.load(f).get("Port") or 0)
        if 1 <= p <= 65535:
            return p
    except Exception:
        pass
    return DASHBOARD_PORT
KAPPA_EUR_PER_KWH = 0.05      # Speicher-Verschleiß-Aufschlag
MIN_COVERAGE = 0.90           # unter 90 % Messabdeckung: Tag verwerfen, nicht pushen
PUSH_WINDOW = (0, 30, 4, 30)  # zufaelliges Push-Fenster 00:30–04:30


def local_tz():
    """Echte Zone inkl. DST aus TZ-Umgebung (HAOS: Europe/Berlin).
    .astimezone().tzinfo wäre ein fixer Offset — nach der Zeitumstellung läge
    die Tagesgrenze im History-Fenster eine Stunde daneben."""
    try:
        return ZoneInfo(os.environ.get("TZ", "Europe/Berlin"))
    except Exception:
        return dtm.datetime.now().astimezone().tzinfo


def _lim(v, default):
    """Geräte-Grenze: nur leere Werte (None/'') fallen auf den Default zurück.
    Ein echtes 0.0 ist erlaubt — `x or default` hätte es verschluckt."""
    if v is None or str(v).strip() == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())

_HEMS_INDEX = {_norm_key(m): m for m in MANUFACTURERS["HEMS"]}


def norm_hems(name: str) -> str:
    """HEMS-Hersteller validieren: normalisiert gegen Liste, sonst 'eigene'."""
    key = _norm_key(name)
    if not key:
        return ""
    return _HEMS_INDEX.get(key, "eigene")


def load_options():
    # Seit v0.22.0: settings.json (Integration) ueberlagert user_config.json
    # (migrierter Altbestand). options.json ist keine Nutzerquelle mehr.
    opts, _ = userconfig.load_with_settings(DATA_DIR)
    return opts


def _run_opts_v6(raw: dict) -> dict:
    """Deutsche Aufklapp-Menues -> internes Schema.

    v0.7: Zaehler und Wechselrichter sind eigene Menues; die Werte liegen bei
    aelteren Installationen noch flach im HEMS-Menue (Rueckwaertskompatibilitaet).
    """
    def s(v):
        return str(v or "").strip()
    h = raw.get("HEMS") or {}
    zh = raw.get("Zähler") or raw.get("Zaehler") or {}
    wr = raw.get("Wechselrichter") or {}
    sp = raw.get("Speicher") or {}
    wp = raw.get("Wärmepumpe") or raw.get("Waermepumpe") or {}
    wb = raw.get("Wallbox") or {}
    tf = raw.get("Tarif") or {}
    res = {
        "10 Sekunden": 10, "10 Sekunden (rechenintensiv)": 10,
        "30 Sekunden": 30, "1 Minute": 60, "5 Minuten": 300,
    }.get(s(raw.get("Auflösung", raw.get("Aufloesung"))), 60)
    modus = s(tf.get("Einspeisung"))
    fix = tf.get("Feste Vergütung in €/kWh (nur bei Einspeisevergütung)")
    # v0.25.0 Kennfeld-Übernahme: settings.json darf 'Speicher-Modell' /
    # 'Wallbox-Modell' als Freitext tragen. Priorität: explizite Nutzerzahl >
    # Kennfeldwert > Default. Ein vom Flow gesetzter Wert ist immer eine
    # Nutzerzahl (der Flow schreibt die geprüften Datenblattwerte), der
    # Kennfeld-Pfad füllt also vor allem handgeschriebene settings.json.
    sp_kb = kennfelder_db.lookup_speicher(s(sp.get("Speicher-Modell")))
    wb_kb = kennfelder_db.lookup_wallbox(s(wb.get("Wallbox-Modell")))

    def _kb(v, kb_wert):
        """Explizite Zahl (>0) gewinnt; leer/0/Müll -> Kennfeldwert."""
        try:
            f = float(v)
        except (TypeError, ValueError):
            f = 0.0
        if f > 0:
            return f
        try:
            return float(kb_wert) if kb_wert else 0.0
        except (TypeError, ValueError):
            return 0.0

    eff = _kb(sp.get("Wirkungsgrad in %"),
              (sp_kb["eta_rt"] * 100) if sp_kb and sp_kb.get("eta_rt") else None)
    if not eff:
        eff = 100.0
    if eff > 1.5:
        eff /= 100.0
    # Kennfeld-Modell: Dropdown-Label (neu) oder alt: Modell-ID (Bestandsanlagen)
    kf_modell = kennfeld.resolve_model(
        s(wp.get("WP-Modell (Kennfeld)")) or s(wp.get("Kennfeld-Modell (optional)")))
    return {
        "resolution_sec": max(10, min(int(res), 600)),
        "mqtt": bool(raw.get("MQTT Sensoren", False)),
        "share": bool(raw.get(SHARE_KEY, False)),
        "min_coverage": MIN_COVERAGE,
        "kappa": KAPPA_EUR_PER_KWH,
        "price_exp_fixed": ("" if modus == "Direktvermarktung"
                            else ("" if fix is None else str(fix))),
        "entities": {
            "pv": s(wr.get("PV Leistung") or h.get("PV Leistung")),
            "grid_net": s(zh.get("Netz gesamt (negativ = Einspeisung)")
                          or h.get("Netz gesamt (negativ = Einspeisung)")),
            "grid_import": s(zh.get("Netz Bezug (nur bei getrennten Sensoren)")
                             or h.get("Netz Bezug (nur bei getrennten Sensoren)")),
            "grid_export": s(zh.get("Netz Einspeisung (nur bei getrennten Sensoren)")
                             or h.get("Netz Einspeisung (nur bei getrennten Sensoren)")),
            "house": s(zh.get("Hausverbrauch") or h.get("Hausverbrauch")),
            "hp": s(wp.get("Sensor")),
            "wb": s(wb.get("Sensor")),
            "wb_connected": s(wb.get("Auto anwesend (Binärsensor)")),
            "soc": s(sp.get("Ladezustand in % (Sensor)")),
            "price_imp": s(tf.get("Preis Bezug (Sensor)")),
            "price_exp": (s(tf.get("Sensor Einspeisung (nur bei Direktvermarktung)"))
                          if modus == "Direktvermarktung" else ""),
            "t_amb": s(wp.get("Außentemperatur (Sensor)")),
            "t_flow": s(wp.get("Vorlauf-Soll (Sensor)")),
            "t_room": s(wp.get("Raumtemperatur (Sensor)")),
        },
        "battery": {
            "capacity_kwh": _kb(sp.get("Kapazität in kWh"),
                                sp_kb and sp_kb.get("kapazitaet_kwh")),
            "p_charge_max": _kb(sp.get("Ladeleistung in kW"),
                                sp_kb and sp_kb.get("ladeleistung_kw")),
            "p_discharge_max": _kb(sp.get("Entladeleistung in kW"),
                                   sp_kb and sp_kb.get("leistung_kw")),
            "eta": eff,
        },
        "hp": {"p_min": _lim(wp.get("Mindestleistung in kW"), 0.5),
               "p_max": _lim(wp.get("Höchstleistung in kW"), 2.0),
               "kennfeld": ({"modell": kf_modell,
                             "steigung": float(wp.get("Heizkurve Steigung")
                                               or wp.get("Heizkurz Steigung") or 0.5),
                             "niveau": float(wp.get("Heizkurve Niveau")
                                             or wp.get("Heizkurz Niveau") or 25.0)}
                            if kf_modell else None)},
        "wallbox": {"p_min": _lim(wb.get("Mindestleistung in kW"),
                                  kennfelder_db.wallbox_min_kw(wb_kb) or 1.0),
                    "p_max": _lim(wb.get("Höchstleistung in kW"),
                                  (wb_kb and wb_kb.get("leistung_kw")) or 11.0)},
        # Balkon-Kraftwerk: optionale harte Einspeise-Obergrenze in kW
        "grid_export_limit_kw": (float(str(zh.get("Max. Netzeinspeisung in kW")).strip())
                                 if str(zh.get("Max. Netzeinspeisung in kW") or "").strip()
                                 else None),
        # Gerät ohne Sensor => existiert für das Optimum nicht (Grenzen 0)
        "_devices_on": {"hp": bool(s(wp.get("Sensor"))),
                        "wb": bool(s(wb.get("Sensor")))},
        "devices": {
            "ems_product": norm_hems(s(h.get("Hersteller"))),
            "battery_brand": s(sp.get("Hersteller")) or (sp_kb and sp_kb["hersteller"]) or "",
            "pv_brand": s(wr.get("Hersteller") or h.get("Wechselrichter")),
            "hp_brand": (kennfeld.model_brand(kf_modell) if kf_modell
                         else s(wp.get("Hersteller"))),
            "wallbox_brand": s(wb.get("Hersteller")) or (wb_kb and wb_kb["hersteller"]) or "",
        },
    }


def run_opts(raw: dict) -> dict:
    """Deutsche Options-Schluessel -> internes Schema (mit Alt-Fallbacks)."""
    if any(k in raw for k in ("HEMS", "Zähler", "Speicher", "Wärmepumpe", "Waermepumpe",
                              "Wallbox", "Tarif")):
        return _run_opts_v6(raw)
    g = lambda k, d=None: raw.get(k, d)
    sr = g("Sensoren") or g("sensoren") or g("entities") or {}
    if isinstance(sr, list):
        # MariaDB-artige Zeilen: [{Funktion: ..., Entität: ...}, ...]
        s = {}
        for e in sr:
            if isinstance(e, dict) and e.get("Funktion") and e.get("Entität"):
                s[e["Funktion"]] = e["Entität"]
    else:
        s = sr
    b = g("Batterie") or g("batterie") or g("battery") or {}
    gr = g("Grenzwerte") or g("grenzwerte") or {}
    d = g("Geräte") or g("geräte") or g("devices") or {}
    e = g("Einspeisung") or {}

    def pick(*prefixes, dflt=""):
        """Vorzeichen-basiert: 'Netz Bezug' trifft auch
        'Netz Bezug (nur bei getrennten Sensoren)'."""
        for p in prefixes:
            np_ = _norm_key(p)
            for k, v in s.items():
                if v and _norm_key(k).startswith(np_):
                    return v
        return dflt

    # Auflösung: Auswahl-String (neu) > Sekunden > Minuten deutsch > Minuten alt
    RES = {"10 Sekunden": 10, "10 Sekunden (rechenintensiv)": 10,
           "30 Sekunden": 30, "1 Minute": 60, "5 Minuten": 300}
    raw_res = g("Auflösung", g("Auflösung_in_Sekunden"))
    if isinstance(raw_res, str) and raw_res in RES:
        res = RES[raw_res]
    elif raw_res is None:
        am = g("aufloesung_minuten")
        res = int(am) * 60 if am else None
        if res is None:
            res = int(g("resolution_min", 1) or 1) * 60
    else:
        res = int(raw_res)
    res = max(10, min(int(res), 600))

    # Einspeisevergütung: Sensor (Direktvermarktung) > fixer Wert > ""
    # (Fallback Bezugspreis, geschieht in build_day_traces).
    e_fix = str(e.get("Feste Vergütung in €/kWh",
                      g("preis_einspeisung_fix_eur",
                        g("price_exp_fixed", ""))) or "").strip()
    e_sensor = str(e.get("Sensor", s.get("Preis Einspeisung", "")) or "").strip()

    eff = b.get("Wirkungsgrad in %",
               b.get("wirkungsgrad_prozent", b.get("eta", 100)))
    eff = float(eff)
    if eff > 1.5:
        eff /= 100.0

    return {
        "resolution_sec": res,
        "share": False,  # Alt-Installation ohne Opt-in: es wird nichts geteilt
        "min_coverage": MIN_COVERAGE,
        "kappa": KAPPA_EUR_PER_KWH,
        "price_exp_fixed": e_fix,
        "entities": {
            "pv": pick("PV Leistung", "pv_leistung", "pv"),
            "grid_net": pick("Netz gesamt", "netz_gesamt", "grid_net"),
            "grid_import": pick("Netz Bezug", "netz_bezug_alternativ", "grid_import"),
            "grid_export": pick("Netz Einspeisung", "netz_einspeisung_alternativ", "grid_export"),
            "house": pick("Hausverbrauch", "haus_verbrauch", "house"),
            "hp": pick("Wärmepumpe Leistung", "waermepumpe", "hp"),
            "wb": pick("Wallbox Leistung", "wallbox", "wb"),
            "wb_connected": pick("Wallbox verbunden", "wallbox_verbunden", "wb_connected"),
            "price_imp": pick("Preis Bezug", "preis_bezug", "price_imp"),
            "price_exp": e_sensor or pick("Preis Einspeisung", "preis_einspeisung"),
        },
        "battery": {
            "capacity_kwh": float(b.get("Kapazität in kWh", b.get("kapazitaet_kwh", b.get("capacity_kwh", 0)))),
            "p_charge_max": float(b.get("Ladeleistung in kW", b.get("ladeleistung_kw", b.get("p_charge_max", 0)))),
            "p_discharge_max": float(b.get("Entladeleistung in kW", b.get("entladeleistung_kw", b.get("p_discharge_max", 0)))),
            "eta": eff,
        },
        "hp": {"p_min": float(gr.get("Wärmepumpe mindestens in kW", gr.get("waermepumpe_min_kw", 0.5))),
               "p_max": float(gr.get("Wärmepumpe höchstens in kW", gr.get("waermepumpe_max_kw", 2.0)))},
        "wallbox": {"p_min": float(gr.get("Wallbox mindestens in kW", gr.get("wallbox_min_kw", 1.0))),
                    "p_max": float(gr.get("Wallbox höchstens in kW", gr.get("wallbox_max_kw", 11.0)))},
        "devices": {
            "ems_product": norm_hems(d.get("HEMS", d.get("hersteller_hems", d.get("ems_product", "")))),
            "battery_brand": d.get("Speicher", d.get("hersteller_speicher", d.get("battery_brand", ""))),
            "pv_brand": d.get("Wechselrichter", d.get("hersteller_wechselrichter", d.get("pv_brand", ""))),
            "hp_brand": d.get("Wärmepumpe", d.get("hersteller_waermepumpe", d.get("hp_brand", ""))),
            "wallbox_brand": d.get("Wallbox", d.get("hersteller_wallbox", d.get("wallbox_brand", ""))),
        },
    }


def get_or_create_household_id():
    p = os.path.join(DATA_DIR, "household_id")
    if os.path.exists(p):
        return open(p).read().strip()
    import secrets
    hid = secrets.token_hex(8)
    with open(p, "w") as f:
        f.write(hid)
    return hid


def run_one_day(con, o: dict, day: dtm.date, tz, quiet_empty=False):
    """Führt die Bewertung für einen Tag aus und speichert das Ergebnis.

    quiet_empty=True (Erststart-Backfill): Tage ohne Messdaten werden still
    übersprungen, ohne eine Verworfen-Zeile zu hinterlassen.
    """
    res_sec = o["resolution_sec"]
    n = 24 * 3600 // res_sec
    dt_h = res_sec / 3600.0
    midnight = dtm.datetime.combine(day, dtm.time(0, 0), tzinfo=tz)
    start = midnight.astimezone(dtm.timezone.utc)
    end = (midnight + dtm.timedelta(days=1)).astimezone(dtm.timezone.utc)

    # Offener Tag: ha.resample hold_last fuellt die Zukunft bis Mitternacht,
    # nan_mask bleibt leer, das Qualitaets-Gate laesst den Tag durch (10.12.
    # 22:04 gemessen: coverage 0.994 fuer einen Tag, dem 115 Slots fehlen).
    # Ein halber Tag ist kein Tag — vor jedem Fetch ablehnen.
    if end > dtm.datetime.now(dtm.timezone.utc):
        print(f"{day}: SKIPPED — Tag noch nicht abgeschlossen")
        if not quiet_empty:
            store.save_skipped(con, day.isoformat(), BENCHMARK_VERSION, res_sec,
                               {"coverage": 0.0,
                                "reason": "Tag noch nicht abgeschlossen"})
        return None

    entities = [v for v in o["entities"].values() if v]
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    units = ha.fetch_units(HA_URL, token, entities)
    hist = ha.fetch_history(HA_URL, token, entities, start, end)
    tr = ha.build_day_traces(hist, o["entities"], start, n, dt_h, units)

    # Einspeisevergütung: Preis-Sensor > fixer Wert > Bezugspreis (Fallback
    # schon in build_day_traces). Der Bezugspreis als Fallback ist bewusst
    # streng: er legt die Optimum-Latte am höchsten aus.
    fx = o["price_exp_fixed"]
    if fx:
        tr["price_exp"] = np.full(n, float(fx))

    # Speicher-Energiebilanz des Tages (AC-Seite) für den Gate: gemessene
    # SOC-Änderung × Kapazität; Laden kostet η-bedingt mehr von Netz/PV,
    # Entladung liefert η-reduziert. Pflichtfeld SOC macht den Term verlässlich.
    # v0.21.0-Einheitenfix: konfiguriertes η ist der RUNDENwert; die einfache
    # η je Richtung ist sqrt(eta_rt).
    batt_net_kwh = 0.0
    soc_tr = tr.get("soc")
    if soc_tr is not None and np.any(np.isfinite(soc_tr)):
        f01 = np.clip(soc_tr[np.isfinite(soc_tr)] / 100.0, 0.0, 1.0)
        d_soc = float(f01[-1] - f01[0])
        bb = o["battery"]
        cap = float(bb["capacity_kwh"])
        # v0.24.0: gültige Messkapazität ist näher an der Wahrheit als die
        # Konfiguration (Gate-Toleranz; der frische Lauf kommt weiter unten).
        try:
            _cv = store.cap_calib_latest_valid(con)
            if _cv:
                cap = float(_cv["kapazitaet"])
        except Exception:
            pass
        eta_1w = math.sqrt(float(bb.get("eta", 1.0)) or 1.0)
        batt_net_kwh = d_soc * cap / eta_1w if d_soc > 0 else d_soc * cap * eta_1w

    ok, flags = quality.quality_check(tr, dt_h, min_coverage=o["min_coverage"],
                                      batt_net_kwh=batt_net_kwh)
    if not ok:
        print(f"{day}: SKIPPED by quality gate {flags}")
        if quiet_empty and float(flags.get("coverage", 1.0)) <= 0.0:
            print(f"{day}: Backfill — keine Messdaten, ohne Eintrag übersprungen")
            return None
        store.save_skipped(con, day.isoformat(), BENCHMARK_VERSION, res_sec, flags)
        return None

    # Realer Speicher-Durchsatz aus der Leistungsbilanz (κ auf beiden Seiten)
    batt_net = (tr["imp"] + tr["pv"] - tr["base_load"] - tr["hp"]
                - tr["wb"] - tr["exp"])
    real_thr = float(np.sum(np.abs(np.nan_to_num(batt_net)))) * dt_h
    # SOC-Fenster: Optimum startet/endet auf dem real gemessenen Ladezustand.
    # Pflicht seit v0.10: ohne Ladezustand-Sensor wird der Tag verworfen.
    soc = tr.get("soc")
    if soc is None or not np.any(np.isfinite(soc)):
        print(f"{day}: SKIPPED — Ladezustand-Sensor fehlt oder ohne Daten")
        if quiet_empty:
            print(f"{day}: Backfill — ohne Eintrag übersprungen")
            return None
        store.save_skipped(con, day.isoformat(), BENCHMARK_VERSION, res_sec,
                           {"coverage": 0.0, "reason": "Ladezustand-Sensor fehlt"})
        return None
    finite = soc[np.isfinite(soc)]
    soc_sf = float(np.clip(finite[0] / 100.0, 0.0, 1.0))
    soc_ef = float(np.clip(finite[-1] / 100.0, 0.0, 1.0))
    # --- Speicher-Rundenwirkungsgrad aus Messdaten (Konzept v2 §1, v0.16.0) ---
    # Segmente aus dem heutigen Trace (Speicher-AC-Leistungsbilanz + SOC)
    # kommen nach batt_calib. Bei >=5 Lade- UND >=5 Entladesegmenten in den
    # letzten 14 Tagen ersetzt der gemessene Rundenwirkungsgrad den
    # Datenblatt-Wert im MILP — konstant pro Tag, Linearitaet bleibt erhalten.
    # v0.21.0: Einheiten-Fix (eta ist Rundenwert, Modell rechnet mit eta_c/eta_d)
    # und Band-η: Leistungsband-Aggregation ueber 90 Tage, Fixpunkt-Iteration.
    b = o["battery"]
    eta_sheet = float(b.get("eta", 1.0)) or 1.0     # Datenblatt-Rundenwert
    eta_rt_milp = eta_sheet
    eta_c_meas = eta_d_meas = None                  # gemessene Einweg-η
    agg = agg_band = None
    segs = []
    try:
        segs = battcalib.find_segments(
            batt_net, soc, dt_h, float(b["capacity_kwh"]),
            float(b["p_charge_max"]), float(b["p_discharge_max"]))
        store.save_batt_calib(con, day.isoformat(), battcalib.day_record(segs))
        agg = battcalib.aggregate_rows(store.batt_calib_rows(
            con,
            (day - dtm.timedelta(days=battcalib.WINDOW_DAYS - 1)).isoformat(),
            day.isoformat()))
        if agg["valid"]:
            eta_rt_milp = agg["eta_rt"]
            # Nach oben auf 1,0 klemmen: ein gemessenes Einweg-η>1 (real auf 144
            # im Ladeband beobachtet) wäre im MILP Gratis-Energie; der
            # Rundenwert-Guard (eta_rt<=1,02) allein lässt 1,06·0,89 durch.
            eta_c_meas = min(float(agg["eta_lade"]), 1.0)
            eta_d_meas = min(float(agg["eta_entlade"]), 1.0)
            eta_txt = f"{eta_rt_milp:.3f}".replace(".", ",")
            sheet_txt = f"{eta_sheet:.2f}".replace(".", ",")
            print(f"{day}: Wirkungsgrad: gemessen {eta_txt} "
                  f"({agg['n_lade'] + agg['n_entlade']} Segmente) statt "
                  f"Datenblatt {sheet_txt}")
        elif agg["eta_rt"] is not None:
            # Noch unter der Gültigkeitsschwelle: Zahlen in den Log, aber der
            # Datenblatt-Wert bleibt im MILP — der Beobachtung halber.
            pre = f"{agg['eta_rt']:.3f}".replace(".", ",")
            print(f"{day}: Wirkungsgrad: Kalibrierung noch nicht gültig — "
                  f"{agg['n_lade']} Lade-, {agg['n_entlade']} Entladesegmente "
                  f"(nötig je 5), vorläufiger η_rt {pre}")
        # Band-Aggregation (v0.21.0): 90-Tage-Fenster, damit dünne Leistungs-
        # bänder überhaupt auf >=5 Segmente kommen. Skalar-Mediane bleiben im
        # 14-Tage-Fenster (agg oben) — die merged-Aggregation mischt beide.
        try:
            agg90 = battcalib.aggregate_rows(store.batt_calib_rows(
                con,
                (day - dtm.timedelta(
                    days=battcalib.BAND_WINDOW_DAYS - 1)).isoformat(),
                day.isoformat()))
            if any(agg90["bands_n"][d][bd] >= battcalib.MIN_BAND_SEGMENTS
                   for d in ("c", "d") for bd in battcalib.BANDS):
                agg_band = dict(agg90)
                agg_band.update({k: agg[k] for k in
                                 ("eta_lade", "eta_entlade", "eta_rt",
                                  "valid")})
        except Exception as e:
            print(f"{day}: Band-η-Aggregation fehlgeschlagen — Skalar-Pfad ({e})")
    except Exception as e:
        print(f"{day}: η-Kalibrierung fehlgeschlagen — Datenblatt-Wert bleibt "
              f"({e})")
    # --- Batteriekapazität aus Messung (v0.24.0, Konzept §1b) ---------------
    # C und η sind gekoppelt; die Joint-Schätzung sqrt(a·b) (capcalib) löst
    # das ohne zirkulären η-Eingang. Gültige Messkapazität ersetzt die
    # konfigurierte im MILP; die mit C_konf gerechneten Einweg-η werden
    # konsistent reskaliert (k = C_mess/C_konf, η_rt invariant).
    cap_cfg = float(b["capacity_kwh"])
    cap_eff = cap_cfg
    capagg = None
    try:
        csegs = segs if cap_cfg > 0 else capcalib.find_segments(
            batt_net, soc, dt_h, 0.0,
            float(b["p_charge_max"]), float(b["p_discharge_max"]))
        prev = store.cap_calib_latest_valid(con)
        anchor = cap_cfg if cap_cfg > 0 else float(
            (prev or {}).get("kapazitaet") or 0.0)
        rec_cap = capcalib.day_record(csegs)
        rows_cap = store.cap_calib_rows(
            con,
            (day - dtm.timedelta(days=capcalib.WINDOW_DAYS - 1)).isoformat(),
            day.isoformat())
        capagg = capcalib.estimate(rows_cap + [rec_cap], anchor_cap=anchor,
                                   eta_rt=(agg or {}).get("eta_rt"),
                                   eta_sheet=eta_sheet)
        store.save_cap_calib(con, day.isoformat(), rec_cap, capagg)
        if capagg["gueltig"]:
            cap_eff = float(capagg["kapazitaet"])
            t = lambda v: f"{v:.2f}".replace(".", ",")
            print(f"{day}: Kapazität: gemessen {t(cap_eff)} kWh "
                  f"(Methode {capagg['methode']}, {capagg['n_full']} Voll-Lade-, "
                  f"{capagg['n_joint']} Joint-Segmente, "
                  f"{capcalib.WINDOW_DAYS}-Tage-Fenster) statt konfiguriert "
                  f"{t(cap_cfg) if cap_cfg else '—'}")
        else:
            print(f"{day}: Kapazität: Messung noch nicht gültig — "
                  f"{capagg['grund']}")
    except Exception as e:
        print(f"{day}: Kapazitäts-Messung fehlgeschlagen — konfigurierter "
              f"Wert bleibt ({e})")
    k_cap = (cap_eff / cap_cfg
             if cap_cfg > 0 and cap_eff > 0 and cap_eff != cap_cfg else 1.0)
    if k_cap != 1.0:
        agg = capcalib.rescale_agg(agg, k_cap)
        agg_band = capcalib.rescale_agg(agg_band, k_cap)
        if agg and agg.get("valid"):
            eta_c_meas = min(float(agg["eta_lade"]), 1.0)
            eta_d_meas = min(float(agg["eta_entlade"]), 1.0)
    if cap_eff <= 0:
        print(f"{day}: SKIPPED — Kapazität weder konfiguriert noch gültig "
              f"messbar (Segment-Pool beobachten)")
        if quiet_empty:
            print(f"{day}: Backfill — ohne Eintrag übersprungen")
            return None
        store.save_skipped(con, day.isoformat(), BENCHMARK_VERSION, res_sec,
                           {"coverage": 1.0, "reason": "Kapazität fehlt"})
        return None
    dd = DayData(
        pv=tr["pv"], base_load=tr["base_load"],
        price_imp=tr["price_imp"], price_exp=tr["price_exp"],
        hp_energy_kwh=float(np.sum(tr["hp"])) * dt_h,
        wb_energy_kwh=float(np.sum(tr["wb"])) * dt_h,
        wb_window=tr["window"],
        grid_import=tr["imp"], grid_export=tr["exp"], dt_h=dt_h,
        real_battery_throughput_kwh=real_thr)
    on = o.get("_devices_on", {"hp": True, "wb": True})
    cfg = BenchConfig(
        battery=BatteryConfig(
            capacity_kwh=cap_eff,
            p_charge_max=float(b["p_charge_max"]),
            p_discharge_max=float(b["p_discharge_max"]),
            eta=eta_rt_milp,
            eta_c=eta_c_meas, eta_d=eta_d_meas,
            soc_start_frac=soc_sf, soc_end_frac=soc_ef),
        hp=DeviceLimits(p_min=o["hp"]["p_min"] if on["hp"] else 0.0,
                        p_max=o["hp"]["p_max"] if on["hp"] else 0.0),
        wb=DeviceLimits(p_min=o["wallbox"]["p_min"] if on["wb"] else 0.0,
                        p_max=o["wallbox"]["p_max"] if on["wb"] else 0.0),
        kappa=o["kappa"])
    # Netz-Grenzen: keine Nutzer-Eingabe nötig. Die Obergrenzen sind physikalisch:
    # Bezug muss nie mehr schlucken können als Speicher+Geräte+Last aufnehmen,
    # Einspeisung nie mehr als PV+Batterie liefern — und keine Grenze bleibt je
    # unter dem gemessenen Tagesmaximum (sonst erklärt unser Modell die Realität
    # für unmöglich).
    gi = float(np.max(dd.grid_import)) if dd.grid_import.size else 0.0
    ge = float(np.max(dd.grid_export)) if dd.grid_export.size else 0.0
    absorb = float(b["p_charge_max"]) + cfg.hp.p_max + cfg.wb.p_max
    absorb += float(np.max(dd.base_load)) if dd.base_load.size else 0.0
    supply = float(np.max(dd.pv)) if dd.pv.size else 0.0
    cfg.grid_import_max = max(gi, absorb, 1.0)
    cfg.grid_export_max = max(ge, supply + float(b["p_discharge_max"]), 1.0)
    # Optionaler Nutzer-Deckel (Balkon-Kraftwerk: 0,8 kW Einspeise-Limit).
    # Wirkt nur als Obergrenze und bleibt immer >= gemessenes Tagesmaximum,
    # damit ein Tag durch eine zu niedrige Eingabe nie "unmoeglich" wird.
    exp_cap = o.get("grid_export_limit_kw")
    if exp_cap:
        cfg.grid_export_max = min(cfg.grid_export_max, max(float(exp_cap), ge))
    # Geraete-Grenzen bleiben, wie konfiguriert bzw. vom Kennfeld gesetzt:
    # eine Messwert-Relaxierung der Modulationsgrenzen wurde verworfen — der
    # WP-Sensor misst Standby/Umwaelzpumpen (~30 W) mit, und das Optimum hat
    # diese kuenstliche Mindestleistung dann als Gratis-Waermequelle genutzt.
    # Nur die Zaehlpunkt-Grenzen oben folgen weiterhin der Messrealitaet,
    # damit ein Tag nie "unmoeglich" wird.

    # Kennfeld-Schaerfe (optional): COP(t) exogen aus WP-Datenblatt + Heizkurve.
    # Fester Tagesanker wird dann die Waermemenge sum(h*cop*dt) statt der
    # elektrischen Energie — das Optimum verschiebt Waerme in COP-starke
    # Stunden. Alles bleibt linear; ohne Konfiguration aendert sich nichts.
    kf = o["hp"].get("kennfeld")
    if kf and on["hp"] and tr.get("t_amb") is not None \
            and np.any(np.isfinite(tr["t_amb"])):
        try:
            tf = tr.get("t_flow")
            if tf is None or not np.any(np.isfinite(tf)):
                tf = None
            cop = kennfeld.cop_series(kf["modell"], tr["t_amb"],
                                      kf["steigung"], kf["niveau"],
                                      t_flow=tf)
            dd.hp_cop = cop
            dd.hp_heat_kwh = float(np.sum(tr["hp"] * cop)) * dt_h
            mod = kennfeld.modulation(kf["modell"])
            if mod:
                # Untergrenze: rein Datenblatt (therm. Min / COP) — Messwerte
                # relaxen hier NICHT, denn der Sensor misst Standby/Umwaelzpumpen
                # (~30 W) und dieses Getrickle ist keine Modulationsstufe.
                dd.hp_p_min_t = mod[0] / cop
                # Obergrenze: Datenblatt-COP ist Teillast-COP (EN 14511 druckt
                # A7 nur teillast). Bei Volllast sinkt der COP, der reale Strom-
                # zug liegt ueber P_th_max/COP(t) (Hybrox 8: Messung 2,0-2,1 vs.
                # Rechenwert 1,53 kW el). Die Messung enthaelt zusaetzlich
                # Pumpen/Heizstab — alles real. Darf die Messung ueber dem
                # Rechenwert liegen, muss das Optimum sie abbilden koennen,
                # sonst kann sie die Realitaet nicht nachbauen (Index verzerrt).
                dd.hp_p_max_t = np.maximum(mod[1] / cop, tr["hp"])
            print(f"{day}: Kennfeld {kf['modell']}: COP {cop.min():.2f}-"
                  f"{cop.max():.2f}, Waerme {dd.hp_heat_kwh:.1f} kWh"
                  + (", Modulationsgrenzen aktiv" if mod else ""))
        except (ValueError, RuntimeError) as e:
            # RuntimeError faengt auch scipy/Qhull-Fehler: ein unbrauchbares
            # Kennfeld darf nie den ganzen Tag kosten, sondern nur die Schaerfe.
            print(f"{day}: Kennfeld verworfen ({e}) — Modell laeuft ohne")

    # Gemessene Bahnen fuer das Shapley-Festnageln (v0.17.0, Konzept §2):
    # dieselbe Basis wie real_thr oben, NaN -> 0.
    dd.hp_meas = np.nan_to_num(tr["hp"])
    dd.wb_meas = np.nan_to_num(tr["wb"])
    dd.batt_net = np.nan_to_num(batt_net)

    t0 = time.time()
    eta_info = None
    if agg_band is not None:
        # Fixpunkt-Iteration (v0.21.0): η[t] je Slot aus dem Leistungsband der
        # Vorwärts-Lösung — das MILP bleibt in jedem Durchlauf linear.
        sheet_1w = math.sqrt(max(eta_sheet, 0.0))
        p_c = float(b["p_charge_max"])
        p_d = float(b["p_discharge_max"])

        def eta_fn(c, d):
            return (battcalib.eta_series(agg_band, "c", c, p_c, sheet_1w),
                    battcalib.eta_series(agg_band, "d", d, p_d, sheet_1w))

        result, eta_info = run_day_band_eta(dd, cfg, eta_fn)
        hist = " → ".join(f"{h:.4f}".replace(".", ",")
                          for h in eta_info["history"])
        print(f"{day}: η-Fixpunktiteration (Band-η): {eta_info['iterations']} "
              f"Lösung(en), max|Δη| {hist} — "
              + ("konvergiert" if eta_info["converged"]
                 else "nach 3 Iterationen nicht konvergiert, letzte η bleibt"))
    else:
        result = run_day(dd, cfg)
    print(f"{day}: optimum={result.optimum_cost:.2f}€ real={result.real_cost:.2f}€ "
          f"index={result.quotient:.3f} relaxed={result.relaxed} "
          f"({time.time()-t0:.1f}s) {flags}")
    # Für die Dashboard-Kachel 'Speicher-Wirkungsgrad': welche η steckt jetzt
    # im MILP (bewusst als Meta, damit das Dashboard nicht rekonstruieren muss).
    try:
        store.meta_set(con, "eta_milp_last", json.dumps({
            "datum": day.isoformat(),
            "modus": ("band" if eta_info is not None else
                      ("skalar14d" if eta_c_meas is not None else "datenblatt")),
            "eta_rt": round(eta_rt_milp, 4),
            "eta_c": round(float(np.mean(np.asarray(cfg.battery.eta_c,
                                                    dtype=float))), 4),
            "eta_d": round(float(np.mean(np.asarray(cfg.battery.eta_d,
                                                    dtype=float))), 4),
            "iteration": ({k: eta_info[k] for k in
                           ("iterations", "history", "converged")}
                          if eta_info else None),
            "n_lade": (agg or {}).get("n_lade", 0),
            "n_entlade": (agg or {}).get("n_entlade", 0)}))
    except Exception:
        pass
    # Dasselbe Muster für die Kapazität: was im MILP steckt und warum.
    try:
        store.meta_set(con, "cap_milp_last", json.dumps({
            "datum": day.isoformat(),
            "kapazitaet": round(cap_eff, 3),
            "konfiguriert": round(cap_cfg, 3) if cap_cfg else None,
            "quelle": "gemessen" if (capagg or {}).get("gueltig")
                      else "konfiguriert",
            "methode": (capagg or {}).get("methode"),
            "n_full": (capagg or {}).get("n_full", 0),
            "n_joint": (capagg or {}).get("n_joint", 0),
            "grund": ((capagg or {}).get("grund") or None)}))
    except Exception:
        pass
    if not (result.quotient is not None and 0 < result.quotient <= 1.0):
        # Index > 100 % oder undefiniert: die reale Tagesbahn ist innerhalb der
        # Modell-Grenzen nicht darstellbar — fast immer ein Konfigurationsfehler
        # (z. B. Mindestleistung von WP/Wallbox höher als real gemessen,
        # Batterieleistung, Preis-/Sensorzuordnung). Tag wird NICHT gewertet
        # und NICHT übertragen; Nutzerbekanntgabe über Dashboard + Log.
        hint = ("Index > 100 % — reale Bahn liegt außerhalb der Modellgrenzen. "
                "Bitte Geräte-Konfiguration prüfen: Mindest-/Höchstleistung von "
                "Wärmepumpe und Wallbox, Batterieleistung, Netzbezug/"
                "Netzeinspeisung max, Sensorzuordnung.")
        print(f"{day}: SKIPPED — {hint}")
        store.save_skipped(con, day.isoformat(), BENCHMARK_VERSION, res_sec,
                           {**flags, "reason": "config",
                            "reason_text": hint, "index_raw": result.quotient})
        return None
    store.save_day(con, day.isoformat(), BENCHMARK_VERSION, res_sec, result, flags)
    # --- Shapley-Geräte-Anteile (Konzept v2 §2, v0.17.0) ---
    # Nur für Tage, die das Gate passieren: 8 Teilmengen {WP, Speicher, Wallbox}
    # lösen, φ_d = Kostenanteil des Geräts an der Lücke. Die harte
    # Summen-Prüfung (Σφ = K_real − K_opt, 1e-6 €) läuft in shapley_split;
    # bei Abweichung oder Unerfüllbarkeit bleiben die Anteile NULL.
    t0 = time.time()
    try:
        sh = shapley_split(dd, cfg, result.optimum_cost_raw, result.real_cost_raw)
        if sh["ok"]:
            store.save_phi(con, day.isoformat(), sh["phi"])
            g = sh["gap"]
            parts = []
            for key, lab in (("hp", "WP"), ("batt", "Speicher"), ("wb", "Wallbox")):
                v = sh["phi"][key]
                share = (100.0 * v / g) if g > 0 else 0.0
                parts.append(f"{lab} {v:.2f}€ ({share:.0f}%)")
            print(f"{day}: Geräte-Anteile (Summe = Sparpotential {g:.2f}€): "
                  + " · ".join(parts) + f" — {time.time()-t0:.0f}s")
        else:
            print(f"{day}: Geräte-Anteile verworfen — {sh['reason']}")
    except Exception as e:
        print(f"{day}: Geräte-Anteile fehlgeschlagen: {e}")
    # --- RC-Vorheiz-Analyse (Konzept v2 §3, v0.18.0) — rein informativ ---
    # Index und Optimum oben bleiben davon unberührt. Nur wenn ein
    # Raumtemperatur-Sensor konfiguriert ist: Tages-Momente ablegen, C und G
    # über das 14-Tage-Fenster fitten; passiert das Gate (R² > 0,7 und
    # ≥ 24 Heizstunden), simuliert run_day_thermal das Vorheizen mit dem
    # gemessenen thermischen Puffer. Alles in try/except — die Analyse darf
    # weder Tag noch Lauf kosten.
    if o["entities"].get("t_room"):
        try:
            rec = rcfit.day_moments(tr["hp"], dd.hp_cop, tr.get("t_room"),
                                    tr.get("t_amb"), dt_h)
            if rec:
                store.save_rc_fit(con, day.isoformat(), rec)
            win_start = (day - dtm.timedelta(
                days=rcfit.WINDOW_DAYS - 1)).isoformat()
            agg = rcfit.fit_from_rows(store.rc_fit_rows(
                con, win_start, day.isoformat()))
            if agg["ok"]:
                print(f"{day}: Vorheiz-Analyse: C={agg['c_wh_k']:.0f} Wh/K · "
                      f"G={agg['g_w_k']:.0f} W/K · R²={agg['r2']:.3f} · "
                      f"{agg['heat_hours']:.0f} Heizstunden")
                try:
                    k_buf = run_day_thermal(dd, cfg, agg["c_wh_k"],
                                            agg["g_w_k"],
                                            tr["t_room"], tr["t_amb"])
                    k_real = result.real_cost_raw
                    pot = (100.0 * (k_real - k_buf) / k_real
                           if k_real > 0.005 else None)
                    store.save_rc_potential(con, day.isoformat(), {
                        "c_wh_k": agg["c_wh_k"], "g_w_k": agg["g_w_k"],
                        "r2": agg["r2"], "k_buffer": k_buf, "k_real": k_real,
                        "potential_pct": pot})
                    if pot is not None:
                        print(f"{day}: Vorheiz-Potential (Schätzung): "
                              f"{pot:.1f} % der Tageskosten "
                              f"(Puffer-Optimum {k_buf:.2f} €)")
                except (RuntimeError, ValueError) as e:
                    print(f"{day}: Vorheiz-Gegenrechnung nicht möglich: {e}")
            else:
                print(f"{day}: Vorheiz-Analyse: {agg['reason']}")
        except Exception as e:
            print(f"{day}: Vorheiz-Analyse fehlgeschlagen: {e}")
    try:
        store.save_series(con, day.isoformat(),
                          series.build_series(day, res_sec, tr, dd, result, o))
    except Exception as e:
        print(f"{day}: Zeitserien fehlgeschlagen: {e}")
    if o.get("mqtt"):
        # v0.19.1: Ist die Integration Konfig-Quelle (settings.json aktiv),
        # uebernehmen die nativen Sensoren die MQTT-Sensoren. Publizieren
        # unterbleibt dann — die alten MQTT-Entitaeten laufen leer und sind
        # loeschbar, statt weiter parallel zu den nativen zu laufen.
        _, cfg_src = userconfig.load_with_settings(DATA_DIR)
        if cfg_src == userconfig.SOURCE_SETTINGS:
            print("MQTT: deaktiviert (Integration aktiv)")
        else:
            try:
                from benchmark import mqtt as _mqtt
                _mqtt.publish_all(os.path.join(DATA_DIR, "bench.db"))
            except Exception as e:
                print(f"{day}: MQTT fehlgeschlagen: {e}")
    return result


def push_pending(con, hhid, o):
    """Alle noch nicht gemeldeten Tage senden. Payload fest zusammengestellt:
    NUR Index + validierte Hersteller + feste App-Version (Datenschutz).
    Ohne Opt-in („Daten teilen“) wird nichts übertragen; Tage bleiben lokal."""
    if not o.get("share"):
        pend = store.pending(con)
        if pend:
            store.mark_pushed(con, [r[0] for r in pend])
            print(f"Daten teilen ist deaktiviert — {len(pend)} Tag(e) bleiben "
                  f"lokal, nichts wird übertragen")
        return
    for r in store.pending(con):
        (date, ver, res, oc, rc, q, thr, rel, fl, phi_hp, phi_batt, phi_wb) = r
        dev = o["devices"]
        slim = {k: v for k, v in
                (("ems_product", dev["ems_product"]),
                 ("battery_brand", dev["battery_brand"]),
                 ("pv_brand", dev["pv_brand"]),
                 ("hp_brand", dev["hp_brand"]),
                 ("wallbox_brand", dev["wallbox_brand"])) if v}
        payload = {
            "benchmark_version": BENCHMARK_VERSION,
            "household_id": hhid, "date": date,
            "quotient": q, "devices": slim,
        }
        # Prozent-Anteile (keine Euro!) — optional, ältere Server ignorieren sie
        shares = push.device_shares(phi_hp, phi_batt, phi_wb,
                                    (rc - oc) if (rc is not None and oc is not None) else None)
        if shares:
            payload["device_shares"] = shares
        try:
            resp = push.push_day(API_URL, payload)
            store.mark_pushed(con, [date])
            print(f"{date}: pushed, server says {resp}")
        except Exception as e:
            print(f"{date}: push failed: {e}")
            break


def _sleep_until_next_night(tz):
    """Bis ~00:05 morgens (plus Jitter, damit Rechner nicht synchron rechnen).
    Der fruehe Zeitpunkt ist moeglich, weil die History-Abdeckung des Vortags
    um 00:05 bereits abgeschlossen ist; sollte der Tag trotzdem verworfen
    werden, greift die Nachpruefung vor dem naechsten Push."""
    now = dtm.datetime.now(tz)
    nxt = (now + dtm.timedelta(days=1)).replace(
        hour=0, minute=5, second=0, microsecond=0) + dtm.timedelta(
        seconds=random.uniform(0, 240))
    time.sleep(max((nxt - now).total_seconds(), 60))


def main():
    tz = local_tz()
    os.makedirs(DATA_DIR, exist_ok=True)
    # Einmalige Migration vor allem anderen: alte Installationen hatten ihre
    # Werte in options.json, das das Add-on seit v0.22.0 nicht mehr auswertet.
    mig = userconfig.migrate_from_options(DATA_DIR, OPTIONS_FILE)
    if mig:
        print(f"Migration: {len(mig)} Wert(e) aus options.json nach "
              f"user_config.json überführt — Konfigurationsquelle ist die "
              f"Integration: " + ", ".join(mig))
    raw = load_options()
    _, cfg_src = userconfig.load_with_settings(DATA_DIR)
    print(f"Konfiguration: {cfg_src}")
    configured = userconfig.is_configured(raw)
    if not configured:
        print(CONFIG_NOTICE)
    con = store.store(os.path.join(DATA_DIR, "bench.db"))
    hhid = get_or_create_household_id()

    backfill_mode = len(sys.argv) > 1 and sys.argv[1] == "backfill5"
    if backfill_mode:
        # Erststart-Backfill: die letzten 5 Tage (außer Gestern — der läuft
        # ohnehin im Hauptdurchlauf), Tage ohne Daten bleiben ohne Eintrag.
        days = [dtm.datetime.now(tz).date() - dtm.timedelta(days=i)
                for i in range(5, 1, -1)]
        loop = False
    elif len(sys.argv) > 1:
        days = [dtm.date.fromisoformat(sys.argv[1])]
        loop = False
    else:
        days = [dtm.date.today() - dtm.timedelta(days=1)]
        loop = True

    if not loop and not configured:
        # backfill5 bekommt rc!=0, damit der Erststart-Marker NICHT gesetzt
        # wird — nach dem Einrichten der Integration läuft er beim nächsten
        # Start regulär nach.
        sys.exit(1 if backfill_mode else 0)

    if loop:
        from benchmark import web
        web.start_server(dashboard_port(),
                         os.path.join(DATA_DIR, "bench.db"),
                         BENCHMARK_VERSION, tz)
        # Erststart-Backfill genau einmal: Marker liegt in bench.db auf /data
        # und überlebt Updates — nach einem Update läuft nichts erneut.
        backfill_pending = store.meta_get(con, "backfill5") is None

        def _spawn_backfill():
            def _first_backfill():
                try:
                    p = subprocess.run(
                        [sys.executable, os.path.abspath(__file__), "backfill5"],
                        capture_output=True, text=True, timeout=3600)
                    if p.returncode == 0:
                        c2 = store.store(os.path.join(DATA_DIR, "bench.db"))
                        store.meta_set(c2, "backfill5",
                                       dtm.datetime.now(tz).isoformat())
                        c2.close()
                        print("Erststart-Backfill: abgeschlossen")
                    else:
                        print(f"Erststart-Backfill: Fehler rc={p.returncode} "
                              f"{(p.stderr or '')[-200:]}")
                except Exception as e:
                    print(f"Erststart-Backfill: {e}")
            threading.Thread(target=_first_backfill, daemon=True).start()
    else:
        backfill_pending = False

        def _spawn_backfill():
            pass

    while True:
        # Im Dauerbetrieb den Vortag JEDEN Durchlauf neu bestimmen —
        # sonst wird nach dem Aufwachen ewig der Starttag wiederholt.
        if loop:
            days = [dtm.datetime.now(tz).date() - dtm.timedelta(days=1)]
            # Konfiguration kann jederzeit entstehen (Integration eingerichtet,
            # ohne dass der Container neu startet) — jede Nacht neu prüfen.
            if not userconfig.is_configured(load_options()):
                print(CONFIG_NOTICE)
                _sleep_until_next_night(tz)
                continue
            if backfill_pending:
                backfill_pending = False
                _spawn_backfill()
        for day in days:
            try:
                # Backfill füllt nur Lücken: ein Tag mit vorhandenem Ergebnis
                # wird nie neu berechnet — sonst könnte knappe Recorder-Historie
                # ein gutes Ergebnis durch eine Verworfen-Zeile ersetzen.
                if not loop and len(days) > 1:
                    row = store.day_row(con, day.isoformat())
                    if row is not None and row[2] is not None:
                        print(f"{day}: bereits bewertet — übersprungen")
                        continue
                # Konfiguration pro Tag frisch: Dashboard-Aenderungen wirken
                # ohne Daemon-Neustart.
                run_one_day(con, run_opts(load_options()), day, tz,
                            quiet_empty=(not loop and len(days) > 1))
            except Exception as e:
                print(f"{day}: ERROR {e}")

        if not loop:
            push_pending(con, hhid, run_opts(load_options()))
            break

        # Nachpruefung vor dem Push: spaet eingetroffene Messdaten
        # beruecksichtigen — wurde der Tag im Fruehlauf (00:05) verworfen oder
        # gar nicht angelegt, wird er hier ein zweites Mal bewertet.
        yday = dtm.datetime.now(tz).date() - dtm.timedelta(days=1)
        row = store.day_row(con, yday.isoformat())
        if row is None or row[2] is None:
            print(f"{yday}: Nachpruefung — Daten unvollstaendig, neuer Versuch")
            try:
                run_one_day(con, run_opts(load_options()), yday, tz)
            except Exception as e:
                print(f"{yday}: Nachpruefung ERROR {e}")

        # Push zu zufälligem Zeitpunkt im Fenster 00:30–04:30
        # (Lastverteilung des Community-Servers bei vielen Haushalten).
        now = dtm.datetime.now(tz)
        h0, m0, h1, m1 = PUSH_WINDOW
        lo = now.replace(hour=h0, minute=m0, second=0, microsecond=0)
        hi = now.replace(hour=h1, minute=m1, second=0, microsecond=0)
        span = max((hi - lo).total_seconds(), 60)
        push_at = lo + dtm.timedelta(seconds=random.uniform(0, span))
        if push_at <= now:
            push_at = now + dtm.timedelta(seconds=random.uniform(60, 600))
        wait = (push_at - now).total_seconds()
        if wait > 0:
            print(f"Push geplant für {push_at:%H:%M} Uhr ({wait/60:.0f} min)")
            time.sleep(wait)
        push_pending(con, hhid, run_opts(load_options()))

        _sleep_until_next_night(tz)


if __name__ == "__main__":
    main()
