"""Konstanten der EMS-Benchmark-Integration."""
from datetime import timedelta

DOMAIN = "ems_benchmark"
VERSION = "1.0.1"

CONF_BASE_URL = "base_url"
CONF_OPTIONS = "options"

DEFAULT_BASE_URL = "http://localhost:8091"

# Die Add-on-Dashboard-URL ist je nach Installation anders erreichbar
# (localhost funktioniert auf HAOS gerade NICHT, obwohl der Core im
# Host-Netz laeuft — die Add-on-Ports antworten dort nicht auf loopback).
# Der Wert ist deshalb ein Config-Flow-Feld mit Erreichbarkeits-Check.

UPDATE_INTERVAL = timedelta(minutes=15)

# Kennzahlen und Perioden — identisch zu benchmark/mqtt.py des Add-ons,
# damit die nativen Sensoren die MQTT-Sensoren 1:1 ersetzen koennen.
# (key, Label, Einheit, device_class, state_class, Dezimalstellen)
METRICS = [
    ("real_kosten", "Real Kosten", "€", "monetary", "total", 2),
    ("opt_kosten", "Optimum Kosten", "€", "monetary", "total", 2),
    ("sparpotential", "Sparpotential", "€", "monetary", "total", 2),
    ("index", "Index", None, None, None, 3),
    ("autarkie", "Autarkie", "%", None, None, 1),
    ("eigenverbrauch", "Eigenverbrauch", "%", None, None, 1),
]
PERIODS = [("tag", "Tag"), ("woche", "Woche"), ("monat", "Monat"), ("jahr", "Jahr")]

# Dateipfad der Bridge-Datei relativ zum HA-config-Verzeichnis
SETTINGS_DIR = "ems_benchmark"
SETTINGS_FILE = "settings.json"
SETTINGS_SCHEMA_VERSION = 1
