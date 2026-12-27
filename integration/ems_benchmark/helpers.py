"""Reine Hilfsfunktionen ohne Home-Assistant-Importe (dadurch isoliert testbar).

Die Bridge zur Add-on-Konfiguration: aus den gesammelten Config-Flow-Eingaben
entsteht ein Options-Dict mit denselben deutschen Schluesseln wie die
Supervisor-Optionen des Add-ons, geschrieben als versioniertes JSON nach
/config/ems_benchmark/settings.json. Das Add-on (v0.19.0+) ueberlagert damit
seine Supervisor-Optionen.
"""
import json
import os
import tempfile

SCHEMA_VERSION = 1

# Sentinel des Modell-Dropdowns: Nutzer will alle Felder manuell lassen.
EIGENE_ANGABE = "__eigene__"

# Deutsche Schluessel je Schritt — MÜSSEN mit dem schema:-Block in
# addons/ems-benchmark/config.yaml uebereinstimmen (tests/settings_overlay_test.py
# prueft das gegen config.yaml).
ZAHLER_KEYS = [
    "Netz gesamt (negativ = Einspeisung)",
    "Netz Bezug (nur bei getrennten Sensoren)",
    "Netz Einspeisung (nur bei getrennten Sensoren)",
    "Hausverbrauch",
    "Max. Netzeinspeisung in kW",
]
SPEICHER_KEYS = [
    "Speicher-Modell",
    "Kapazität in kWh",
    "Ladeleistung in kW",
    "Entladeleistung in kW",
    "Wirkungsgrad in %",
    "Ladezustand in % (Sensor)",
]
WP_KEYS = [
    "Sensor",
    "WP-Modell (Kennfeld)",
    "Außentemperatur (Sensor)",
    "Vorlauf-Soll (Sensor)",
    "Raumtemperatur (Sensor)",
]
WB_KEYS = [
    "Sensor",
    "Auto anwesend (Binärsensor)",
    "Mindestleistung in kW",
    "Höchstleistung in kW",
    "Wallbox-Modell",
]
TARIF_KEYS = [
    "Preis Bezug (Sensor)",
    "Einspeisung",
    "Sensor Einspeisung (nur bei Direktvermarktung)",
    "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)",
]
SHARE_KEY = "Teile einen Index pro Tag, mach den Vergleich für alle genauer"


def _s(v):
    return str(v or "").strip()


def _modell(v):
    """Dropdown-Wert -> freitextliche Modellangabe ('Eigene Angabe' -> leer)."""
    v = _s(v)
    return "" if not v or v == EIGENE_ANGABE else v


def build_options(collected: dict) -> dict:
    """Gesammelte Flow-Eingaben -> Options-Dict in Add-on-Form (deutsche Keys).

    Leere optionale Sensorfelder werden als "" geschrieben (identisch zu den
    Add-on-Release-Defaults); ein leeres Kennfeld-Feld faellt ganz weg, damit
    das Add-on den "kein Kennfeld"-Pfad ohne Sonderfall behandelt.
    """
    opts = {
        "Auflösung": _s(collected.get("Auflösung")) or "1 Minute",
        "Zähler": {k: _s(collected.get(k)) for k in ZAHLER_KEYS},
        "Wechselrichter": {"PV Leistung": _s(collected.get("PV Leistung"))},
        "Speicher": {
            "Speicher-Modell": _modell(collected.get("Speichermodell (Hersteller/Modell)")),
            "Kapazität in kWh": float(collected.get("Kapazität in kWh") or 0),
            "Ladeleistung in kW": float(collected.get("Ladeleistung in kW") or 0),
            "Entladeleistung in kW": float(collected.get("Entladeleistung in kW") or 0),
            "Wirkungsgrad in %": int(float(collected.get("Wirkungsgrad in %") or 95)),
            "Ladezustand in % (Sensor)": _s(collected.get("Ladezustand in % (Sensor)")),
        },
        "Wärmepumpe": {
            "Sensor": _s(collected.get("Sensor (Wärmepumpe)")),
            "Außentemperatur (Sensor)": _s(collected.get("Außentemperatur (Sensor)")),
            "Vorlauf-Soll (Sensor)": _s(collected.get("Vorlauf-Soll (Sensor)")),
            "Raumtemperatur (Sensor)": _s(collected.get("Raumtemperatur (Sensor)")),
        },
        "Wallbox": {
            "Sensor": _s(collected.get("Sensor (Wallbox)")),
            "Auto anwesend (Binärsensor)": _s(collected.get("Auto anwesend (Binärsensor)")),
            "Mindestleistung in kW": float(collected.get("Mindestleistung in kW") or 1.0),
            "Höchstleistung in kW": float(collected.get("Höchstleistung in kW") or 11.0),
            "Wallbox-Modell": _modell(collected.get("Wallboxmodell (Hersteller/Modell)")),
        },
        "Tarif": {
            "Preis Bezug (Sensor)": _s(collected.get("Preis Bezug (Sensor)")),
            "Einspeisung": _s(collected.get("Einspeisung")) or "Einspeisevergütung",
            "Sensor Einspeisung (nur bei Direktvermarktung)": _s(
                collected.get("Sensor Einspeisung (nur bei Direktvermarktung)")),
            "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)": float(
                collected.get("Feste Vergütung in €/kWh (nur bei Einspeisevergütung)") or 0.124),
        },
        "MQTT Sensoren": bool(collected.get("MQTT Sensoren", False)),
        SHARE_KEY: bool(collected.get(SHARE_KEY, False)),
    }
    kennfeld = _s(collected.get("WP-Modell (Kennfeld)"))
    if kennfeld:
        opts["Wärmepumpe"]["WP-Modell (Kennfeld)"] = kennfeld
    return opts


def flow_prefill(options: dict) -> dict:
    """Gespeicherte Options -> flusses Flow-Eingabe (Umkehrung von build_options).

    Leere Werte werden zu None, damit optionale Felder im Selector leer bleiben
    statt "" anzuzeigen.
    """
    def g(d, k):
        v = (options.get(d) or {}).get(k)
        return v if v not in (None, "") else None

    out = {
        "Auflösung": options.get("Auflösung") or "1 Minute",
        "PV Leistung": g("Wechselrichter", "PV Leistung"),
        "Speichermodell (Hersteller/Modell)": g("Speicher", "Speicher-Modell"),
        "Kapazität in kWh": (options.get("Speicher") or {}).get("Kapazität in kWh", 0.0),
        "Ladeleistung in kW": (options.get("Speicher") or {}).get("Ladeleistung in kW", 0.0),
        "Entladeleistung in kW": (options.get("Speicher") or {}).get("Entladeleistung in kW", 0.0),
        "Wirkungsgrad in %": (options.get("Speicher") or {}).get("Wirkungsgrad in %", 95),
        "Ladezustand in % (Sensor)": g("Speicher", "Ladezustand in % (Sensor)"),
        "Sensor (Wärmepumpe)": g("Wärmepumpe", "Sensor"),
        "WP-Modell (Kennfeld)": g("Wärmepumpe", "WP-Modell (Kennfeld)"),
        "Außentemperatur (Sensor)": g("Wärmepumpe", "Außentemperatur (Sensor)"),
        "Vorlauf-Soll (Sensor)": g("Wärmepumpe", "Vorlauf-Soll (Sensor)"),
        "Raumtemperatur (Sensor)": g("Wärmepumpe", "Raumtemperatur (Sensor)"),
        "Sensor (Wallbox)": g("Wallbox", "Sensor"),
        "Auto anwesend (Binärsensor)": g("Wallbox", "Auto anwesend (Binärsensor)"),
        "Wallboxmodell (Hersteller/Modell)": g("Wallbox", "Wallbox-Modell"),
        "Mindestleistung in kW": (options.get("Wallbox") or {}).get("Mindestleistung in kW", 1.0),
        "Höchstleistung in kW": (options.get("Wallbox") or {}).get("Höchstleistung in kW", 11.0),
        "Preis Bezug (Sensor)": g("Tarif", "Preis Bezug (Sensor)"),
        "Einspeisung": (options.get("Tarif") or {}).get("Einspeisung") or "Einspeisevergütung",
        "Sensor Einspeisung (nur bei Direktvermarktung)": g(
            "Tarif", "Sensor Einspeisung (nur bei Direktvermarktung)"),
        "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)": (options.get("Tarif") or {}).get(
            "Feste Vergütung in €/kWh (nur bei Einspeisevergütung)", 0.124),
        "MQTT Sensoren": bool(options.get("MQTT Sensoren", False)),
        SHARE_KEY: bool(options.get(SHARE_KEY, False)),
    }
    for k in ZAHLER_KEYS:
        out[k] = g("Zähler", k)
    return out


def addon_candidates(lan_ips=(), port: int = 8091) -> list:
    """Probenkandidaten fuer die Auto-Erkennung, in dieser Reihenfolge:
    localhost (Docker-Core: Add-on im Container-Netz), LAN-Adressen (HAOS:
    der Core laeuft im Host-Netz, aber die Add-on-Ports antworten dort
    gerade NICHT auf loopback), zuletzt die Supervisor-Bruecke 172.30.32.1.
    """
    urls = [f"http://localhost:{port}"]
    urls += [f"http://{ip}:{port}" for ip in lan_ips]
    urls.append(f"http://172.30.32.1:{port}")
    return urls


def settings_payload(options: dict, generated_by: str = "custom_components.ems_benchmark") -> dict:
    """Versionierter Datei-Inhalt fuer settings.json."""
    import datetime as dtm
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_by": generated_by,
        "generated_at": dtm.datetime.now(dtm.timezone.utc).isoformat(timespec="seconds"),
        "options": options,
    }


def write_settings(config_dir: str, options: dict, generated_by: str) -> str:
    """Atomar nach <config_dir>/ems_benchmark/settings.json schreiben; Pfad zurueck."""
    payload = settings_payload(options, generated_by)
    target_dir = os.path.join(config_dir, "ems_benchmark")
    os.makedirs(target_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, os.path.join(target_dir, "settings.json"))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return os.path.join(target_dir, "settings.json")


def remove_settings(config_dir: str) -> bool:
    """settings.json loeschen (beim Entfernen des Eintrags). True wenn geloescht."""
    path = os.path.join(config_dir, "ems_benchmark", "settings.json")
    try:
        os.unlink(path)
        return True
    except OSError:
        return False
