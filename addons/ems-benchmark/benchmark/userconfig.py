"""Konfiguration seit v0.22.0: die HA-Integration ist die EINE Nutzer-Quelle.

Schichten (hoeher ueberlagert niedriger):
  1. /homeassistant/ems_benchmark/settings.json — schreibt die HA-Integration
     (Config-/Options-Flow) ins config-Verzeichnis; hier ueber den Mount
     homeassistant_config:ro sichtbar, /config bleibt Altbestand-Fallback.
  2. /data/user_config.json — Overlay des Add-ons selbst; ueberlebt jedes
     Update und nimmt die migrierten Supervisor-Werte auf (siehe
     migrate_from_options).
  3. /data/options.json — seit v0.22.0 KEINE Nutzer-Konfigurationsquelle mehr.
     Der Supervisor-Schema-Block entfaellt; aus options.json wird nur noch das
     technische Feld 'Port' gelesen (daemon.dashboard_port).

Warum die Migration nach user_config.json schreibt und nicht nach settings.json:
Der Add-on-Container haengt das HA-config-Verzeichnis nur lesbar ein (ro), und
settings.json gehoert der Integration — ein zweiter Schreiber wuerde beim
naechsten Flow-Lauf alles ueberschreiben, was der Flow nicht kennt (z. B. die
Hersteller-Felder). user_config.json liegt in derselben Kette direkt unter
settings.json; die effektiven Werte sind identisch.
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
SOURCE_ADDON = "user_config.json (Altbestand/Migration)"


def _deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load(data_dir, options_file=None):
    """Nutzer-Overlay user_config.json; {} wenn fehlt/kaputt.

    Das options_file-Argument ist nur Signatur-Altbestand: options.json ist
    seit v0.22.0 keine Konfigurationsquelle mehr (Ausnahme 'Port', siehe
    daemon.dashboard_port — das wird dort direkt gelesen).
    """
    try:
        with open(os.path.join(data_dir, USER_FILE)) as f:
            payload = json.load(f)
        if isinstance(payload, dict):
            return payload
    except Exception:
        pass
    return {}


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


def _settings_options(payload):
    """Versioniertes Schema {"schema_version": 1, "options": {...}} — mit
    tolerantem Fallback auf ein flaches Options-Dict ohne Meta-Schluessel."""
    if not isinstance(payload, dict):
        return {}
    if isinstance(payload.get("options"), dict):
        return payload["options"]
    return {k: v for k, v in payload.items() if k != "schema_version"}


def load_with_settings(data_dir, options_file=None, settings_paths=SETTINGS_PATHS):
    """Effektive Nutzer-Options, plus Quelle als String.

    Liefert (options, quelle). quelle ist SOURCE_SETTINGS wenn settings.json
    gelesen wurde, sonst SOURCE_ADDON (nur user_config.json / Migration).
    Das options_file-Argument ist Signatur-Altbestand und wird ignoriert.
    """
    opts = load(data_dir)
    payload, _path = _read_settings(settings_paths)
    if payload is None:
        return opts, SOURCE_ADDON
    return _deep_merge(opts, _settings_options(payload)), SOURCE_SETTINGS


def is_configured(raw: dict) -> bool:
    """Mindestbedingungen fuer einen sinnvollen Bewertungslauf.

    Ohne PV-, Netz- und SOC-Sensor bringt jeder Tag nur eine Verworfen-Zeile —
    dann lieber klare Anleitung statt stiller Leerlauf. Prueft das v6-Menue-
    format (Integration/migriert) und den flachen Altbestand (entities.*).
    """
    def s(v):
        return str(v or "").strip()

    zh = raw.get("Zähler") or raw.get("Zaehler") or {}
    wr = raw.get("Wechselrichter") or {}
    sp = raw.get("Speicher") or {}
    if zh or wr or sp:
        return bool(s(sp.get("Ladezustand in % (Sensor)"))
                    and s(wr.get("PV Leistung"))
                    and (s(zh.get("Netz gesamt (negativ = Einspeisung)"))
                         or s(zh.get("Netz Bezug (nur bei getrennten Sensoren)"))))
    ent = raw.get("entities") or {}
    return bool(ent.get("soc") and ent.get("pv")
                and (ent.get("grid_net") or ent.get("grid_import")))


# ------------------------------------------------------------- Migration

def _leaf_paths(obj, prefix=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaf_paths(v, prefix + (str(k),))
    else:
        yield prefix, obj


def _is_user_value(v) -> bool:
    """Release-Defaults (leer/0/False) sind keine Nutzerwerte."""
    if v is None or v is False:
        return False
    if isinstance(v, str):
        return v.strip() != ""
    if isinstance(v, (int, float)):
        return v != 0
    return True


def _path_present(obj, path) -> bool:
    cur = obj
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return False
        cur = cur[p]
    return True


def _nested_patch(pairs):
    out = {}
    for path, val in pairs:
        cur = out
        for p in path[:-1]:
            cur = cur.setdefault(p, {})
        cur[path[-1]] = val
    return out


def migrate_from_options(data_dir, options_file, settings_paths=SETTINGS_PATHS):
    """Einmalige Migration der Supervisor-Nutzerwerte nach user_config.json.

    Alte Installationen (vor der Integration) legten ihre Werte in options.json
    ab; das Add-on wertet options.json nicht mehr aus. Diese Funktion kopiert
    beim Start jeden Nutzerwert, der in settings.json UND in user_config.json
    fehlt (Schluessel-Pfad zählt, ein leerer String in settings.json ist eine
    bewusste Nutzerentscheidung und wird nicht ueberschrieben). Laeuft
    idempotent: ohne Luecken passiert nichts, ohne dass eine Datei geschrieben
    wird. Gibt die migrierten Schluessel (Punkt-Pfade) zurueck oder None.
    """
    try:
        with open(options_file) as f:
            raw = json.load(f)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    user = {p: v for p, v in _leaf_paths(raw)
            if p[0] != "Port" and _is_user_value(v)}
    if not user:
        return None
    payload, _ = _read_settings(settings_paths)
    settings = _settings_options(payload) if payload else {}
    cur = load(data_dir)
    gap = [(p, v) for p, v in user.items()
           if not _path_present(settings, p) and not _path_present(cur, p)]
    if not gap:
        return None
    save(data_dir, _nested_patch(gap))
    return [".".join(p) for p, _v in sorted(gap)]


def save(data_dir, patch):
    p = os.path.join(data_dir, USER_FILE)
    try:
        with open(p) as f:
            cur = json.load(f)
        if not isinstance(cur, dict):
            cur = {}
    except Exception:
        cur = {}
    cur = _deep_merge(cur, patch)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cur, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return cur
