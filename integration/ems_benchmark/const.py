"""Konstanten der EMS-Benchmark-Integration."""
from datetime import timedelta

DOMAIN = "ems_benchmark"
VERSION = "1.3.0"

CONF_BASE_URL = "base_url"
CONF_OPTIONS = "options"

# Standard-Port des Add-on-Dashboards. Seit v1.1.0 wird die Basis-URL nicht
# mehr abgefragt: der Flow erkennt das Add-on per Auto-Erkennung
# (config_flow._autodetect); die Adresse ist nur noch ein
# Fortgeschrittenen-Ausnahmefeld, falls alles durchfaellt.
ADDON_PORT = 8091
DEFAULT_BASE_URL = f"http://localhost:{ADDON_PORT}"

UPDATE_INTERVAL = timedelta(minutes=15)

# Kennzahlen und Perioden — identisch zu benchmark/mqtt.py des Add-ons,
# damit die nativen Sensoren die MQTT-Sensoren 1:1 ersetzen koennen.
# (key, Label, Einheit, device_class, state_class, Dezimalstellen)
# device_class 'currency' statt des deprecated 'monetary' (v0.23.0).
METRICS = [
    ("real_kosten", "Real Kosten", "€", "currency", "total", 2),
    ("opt_kosten", "Optimum Kosten", "€", "currency", "total", 2),
    ("sparpotential", "Sparpotential", "€", "currency", "total", 2),
    ("index", "Index", None, None, None, 3),
    ("autarkie", "Autarkie", "%", None, None, 1),
    ("eigenverbrauch", "Eigenverbrauch", "%", None, None, 1),
]
PERIODS = [("tag", "Tag"), ("woche", "Woche"), ("monat", "Monat"), ("jahr", "Jahr")]

# Zusaetzliche Sensoren (v0.23.0): jedes Dashboard-Ergebnis als native Entitaet.
# Tuple: (key, Label, Einheit, device_class, state_class, Dezimalstellen, Pfad,
# Kategorie). Der Pfad zeigt durch die Sektionen des /api/summary (Sektionen
# phi/eta/rc/meta, v0.23.0). Label ist in de und en identisch — die entity_id
# wird aus dem uebersetzten Namen abgeleitet und soll in beiden Sprachen
# dieselbe sein (Guard: tests/integration_naming_test.py). Kategorie
# 'diagnostic' = Betriebs-Meta, im UI standardmaessig ausgeblendet.
EXTRAS = [
    ("shapley_warmepumpe_tag", "Shapley Wärmepumpe Tag", "%", None, "measurement", 1,
     ("phi", "tag", "hp_pct"), ""),
    ("shapley_speicher_tag", "Shapley Speicher Tag", "%", None, "measurement", 1,
     ("phi", "tag", "batt_pct"), ""),
    ("shapley_wallbox_tag", "Shapley Wallbox Tag", "%", None, "measurement", 1,
     ("phi", "tag", "wb_pct"), ""),
    ("shapley_warmepumpe_monat", "Shapley Wärmepumpe Monat", "%", None, "measurement", 1,
     ("phi", "monat", "hp_pct"), ""),
    ("shapley_speicher_monat", "Shapley Speicher Monat", "%", None, "measurement", 1,
     ("phi", "monat", "batt_pct"), ""),
    ("shapley_wallbox_monat", "Shapley Wallbox Monat", "%", None, "measurement", 1,
     ("phi", "monat", "wb_pct"), ""),
    ("shapley_luecke_tag", "Shapley Lücke Tag", "€", "currency", "total", 2,
     ("phi", "tag", "luecke_eur"), ""),
    ("shapley_luecke_monat", "Shapley Lücke Monat", "€", "currency", "total", 2,
     ("phi", "monat", "luecke_eur"), ""),
    ("wirkungsgrad_gemessen", "Wirkungsgrad gemessen", "%", None, "measurement", 1,
     ("eta", "eta_rt_pct"), ""),
    ("wirkungsgrad_laden", "Wirkungsgrad Laden", "%", None, "measurement", 1,
     ("eta", "eta_lade_pct"), ""),
    ("wirkungsgrad_entladen", "Wirkungsgrad Entladen", "%", None, "measurement", 1,
     ("eta", "eta_entlade_pct"), ""),
    ("wirkungsgrad_datenblatt", "Wirkungsgrad Datenblatt", "%", None, None, 1,
     ("eta", "datenblatt_pct"), ""),
    ("wirkungsgrad_segmente", "Wirkungsgrad Segmente", None, None, "measurement", 0,
     ("eta", "n_segmente"), ""),
    ("gemessene_kapazitaet", "Gemessene Kapazität", "kWh", None, "measurement", 2,
     ("kapazitaet", "kapazitaet_kwh"), ""),
    ("nennkapazitaet", "Nennkapazität", "kWh", None, None, 2,
     ("kapazitaet", "nennwert_kwh"), ""),
    ("degradation_nennwert", "Degradation ggü. Nennwert", "%", None,
     "measurement", 1, ("kapazitaet", "degradation_pct"), ""),
    ("kapazitaet_status", "Kapazität Status", None, None, None, None,
     ("kapazitaet", "status"), "diagnostic"),
    ("rc_warmekapazitaet", "RC Wärmekapazität", "Wh/K", None, "measurement", 0,
     ("rc", "c_wh_k"), ""),
    ("rc_warmeverlust", "RC Wärmeverlust", "W/K", None, "measurement", 0,
     ("rc", "g_w_k"), ""),
    ("rc_guete", "RC Güte", None, None, "measurement", 2,
     ("rc", "r2"), ""),
    ("rc_status", "RC Status", None, None, None, None, ("rc", "status"), ""),
    ("vorheiz_potential", "Vorheiz-Potential", "%", None, "measurement", 1,
     ("rc", "potential_pct"), ""),
    ("qualitaetsabdeckung", "Qualitätsabdeckung", "%", None, "measurement", 1,
     ("meta", "abdeckung_pct"), ""),
    ("tage_gesamt", "Tage gesamt", None, None, "measurement", 0,
     ("meta", "tage_gesamt"), "diagnostic"),
    ("konfigurationsquelle", "Konfigurationsquelle", None, None, None, None,
     ("meta", "konfig_quelle"), "diagnostic"),
    ("addon_version", "Add-on Version", None, None, None, None,
     ("meta", "version"), "diagnostic"),
    ("letzter_lauf", "Letzter Lauf", None, "timestamp", None, None,
     ("meta", "letzter_lauf"), "diagnostic"),
]

# binary_sensor (v0.23.0): Kalibrier-Status des Speichers, key -> Pfad
EXTRA_BINARY = [
    ("kalibriert", "Speicher kalibriert", ("eta", "kalibriert")),
]

# Dateipfad der Bridge-Datei relativ zum HA-config-Verzeichnis
SETTINGS_DIR = "ems_benchmark"
SETTINGS_FILE = "settings.json"
SETTINGS_SCHEMA_VERSION = 1
