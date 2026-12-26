"""Kennfeld-Datenbank-Suche Speicher/Wallbox (v0.25.0).

Freitext aus settings.json ('Speicher-Modell'/'Wallbox-Modell') -> Kuratkatalog
benchmark/data/*.json. Prioritaet im Daemon: explizite Nutzerzahl >
Kennfeldwert > Default — dieses Modul liefert nur den Kennfeldwert (oder None).

Tolerante Normalisierung: 'E3DC S10 E 9.75', 'e3dc-s10e9.75' und der
Flow-Wert 'E3DC S10 E 9.75' (hersteller + leer + modell) treffen denselben
Eintrag. Klammern/Interpunktion spielen keine Rolle.
"""
import json
import os
import re

_DATA_DIR = os.path.dirname(os.path.abspath(__file__))


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


_cache = {}


def lade(datei, path=None):
    key = path or datei
    if key not in _cache:
        p = path or os.path.join(_DATA_DIR, "data", datei)
        try:
            with open(p, encoding="utf-8") as f:
                _cache[key] = json.load(f)
        except (OSError, ValueError):
            _cache[key] = []
    return _cache[key]


def _finde(db, text):
    """Eintrag per Freitext; nur auto-taugliche Eintraege liefern Treffer."""
    t = _norm(text)
    if not t:
        return None
    for r in db:
        if not r.get("auto_uebernahme"):
            continue
        if _norm(r.get("hersteller", "") + " " + r.get("modell", "")) == t:
            return r
    for r in db:
        if not r.get("auto_uebernahme"):
            continue
        if _norm(r.get("modell", "")) == t:
            return r
    # Eindeutiger Unterstring (z. B. 'S10 E 9.75' ohne Hersteller)
    treffer = [r for r in db
               if r.get("auto_uebernahme") and t
               and t in _norm(r.get("hersteller", "") + " " + r.get("modell", ""))]
    return treffer[0] if len(treffer) == 1 else None


def lookup_speicher(text, path=None):
    return _finde(lade("speicher_kennfelder.json", path), text)


def lookup_wallbox(text, path=None):
    return _finde(lade("wallbox_kennfelder.json", path), text)


def wallbox_min_kw(rec):
    """Mindest-Ladeleistung einer Wallbox in kW aus Strom-Minimum und Phasen.

    1-phasig (oder umschaltbar -> günstigster Fall): A x 0,23 kW;
    fest 3-phasig: A x 0,69 kW. Ohne Daten None.
    """
    if not rec:
        return None
    a = rec.get("strom_min_a")
    if not a:
        return None
    faktor = 0.69 if str(rec.get("phasen") or "").strip() == "3" else 0.23
    return round(float(a) * faktor, 1)
