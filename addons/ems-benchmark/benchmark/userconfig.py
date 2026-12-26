"""Konfiguration: Add-on-Optionen (Supervisor) + Nutzer-Overlay (/data/user_config.json)
+ Integrations-Overlay (/homeassistant/ems_benchmark/settings.json).

Der Overlay wird vom Dashboard-Einstellungsseiten geschrieben und liegt in /data —
das übersteht jedes Add-on-Update, der Nutzer muss nach Updates nichts neu
eintragen. Werte im Overlay gewinnen gegenüber den Supervisor-Defaults.

Seit v0.19.0 gibt es eine dritte, höchstrangige Schicht: die HA-Integration
ems_benchmark schreibt /config/ems_benchmark/settings.json, das hier als
/homeassistant/ems_benchmark/settings.json sichtbar ist (map:
homeassistant_config:ro). Prioritaet: settings.json > user_config.json >
options.json > Defaults.
"""
import copy
import json
import os

USER_FILE = "user_config.json"

# Kandidaten in Reihenfolge; der erste lesbare gewinnt. /homeassistant ist der
# Mount-Punkt des HA-config-Verzeichnisses im Add-on-Container (neuer
# Supervisor), /config bleibt als Altbestand-Fallback.
SETTINGS_PATHS = (
    "/homeassistant/ems_benchmark/settings.json",
    "/config/ems_benchmark/settings.json",
)

SOURCE_SETTINGS = "settings.json (Integration)"
SOURCE_ADDON = "Add-on-Reiter"


def _deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load(data_dir, options_file):
    try:
        with open(options_file) as f:
            opts = json.load(f)
    except Exception:
        opts = {}
    try:
        with open(os.path.join(data_dir, USER_FILE)) as f:
            user = json.load(f)
        opts = _deep_merge(opts, user)
    except Exception:
        pass
    return opts


def _read_settings(paths):
    """settings.json der Integration lesen; (payload, pfad) oder (None, None)."""
    for path in paths:
        try:
            with open(path) as f:
                payload = json.load(f)
        except FileNotFoundError:
            continue
        except Exception as ex:
            print(f"Konfiguration: {path} vorhanden, aber unlesbar ({type(ex).__name__}) "
                  f"— Overlay wird uebersprungen")
            continue
        if isinstance(payload, dict):
            return payload, path
    return None, None


def load_with_settings(data_dir, options_file, settings_paths=SETTINGS_PATHS):
    """Options mit Integrations-Overlay, plus Quelle als String.

    Liefert (options, quelle). quelle ist SOURCE_SETTINGS wenn settings.json
    gelesen wurde, sonst SOURCE_ADDON.
    """
    opts = load(data_dir, options_file)
    payload, _path = _read_settings(settings_paths)
    if payload is None:
        return opts, SOURCE_ADDON
    # Versioniertes Schema: {"schema_version": 1, "options": {...}} —
    # toleranter Fallback: flaches Options-Dict ohne Meta-Schluessel.
    if isinstance(payload.get("options"), dict):
        over = payload["options"]
    else:
        over = {k: v for k, v in payload.items() if k != "schema_version"}
    return _deep_merge(opts, over), SOURCE_SETTINGS


def save(data_dir, patch):
    p = os.path.join(data_dir, USER_FILE)
    try:
        with open(p) as f:
            cur = json.load(f)
    except Exception:
        cur = {}
    cur = _deep_merge(cur, patch)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return cur
