#!/usr/bin/env python3
"""API-Server für die EMS-Benchmark-Community.

Empfängt pro Haushalt und Tag EIN Aggregat (niemals Rohdaten). stdlib-only,
SQLite. Läuft auf dem KI-Server. Liefert zusätzlich die Community-Website
(index.html) auf Pfad /.

Regeln (mit Kai festgelegt):
- devices.ems_product MUSS ein HEMS aus manufacturers.json sein
  (Groß-/Kleinschreibung egal, normalisiert auf den Listennamen).
- Max. 5 Pushes pro household_id pro Kalendertag (Europe/Berlin).
- Stromtarife und HEMS-Softwareversionen werden ignoriert; übermittelt wird
  als Version nur die ems-benchmark-App (benchmark_version).

Endpoints:
  POST /api/v1/daily       -> ein Tagesergebnis speichern
  GET  /api/v1/leaderboard -> Ø-Index pro HEMS-Hersteller (Website)
  GET  /api/v1/stats       -> (alt) Gruppierung nach Produkt+Version
  GET  /api/v1/healthz
  GET  /                   -> Community-Website
"""
import json
import math
import os
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("BENCH_API_DB", os.path.join(HERE, "results.db"))
SITE = os.path.join(HERE, "index.html")
# Unterpfade -> Reiter (Single-Page: alle liefern index.html, JS waehlt den Tab)
TAB_PATHS = {"/benchmark": "bench", "/methodik": "meth", "/setup": "setup",
             "/mitmachen": "mit",
             "/datenschutz": "dsg", "/impressum": "imp"}
PORT = int(os.environ.get("PORT", "8090"))
MAX_PUSHES_PER_DAY = 5
# Live-Demo: statischer Tagesschnappschuss des Add-on-Dashboards
# (scripts/ems-demo-export.py legt ihn nachts als demo.html ab). Kein Proxy
# mehr — das Heimnetz bleibt von außen unerreichbar, die API bleibt schlank.
DEMO_FILE = os.path.join(HERE, "demo.html")

with open(os.path.join(HERE, "manufacturers.json"), encoding="utf-8") as f:
    MANUFACTURERS = json.load(f)
HEMS_LOOKUP = {m.lower(): m for m in MANUFACTURERS["HEMS"]}

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  received_at REAL,
  benchmark_version TEXT NOT NULL,
  household_id TEXT NOT NULL,
  date TEXT NOT NULL,
  resolution_min INTEGER,
  quotient REAL,
  optimum_cost REAL,
  real_cost REAL,
  battery_throughput_kwh REAL,
  relaxed INTEGER,
  quality TEXT,
  devices TEXT,
  share_hp REAL,
  share_batt REAL,
  share_wb REAL,
  UNIQUE(benchmark_version, household_id, date)
);
CREATE INDEX IF NOT EXISTS idx_prod ON daily_results(benchmark_version);
CREATE TABLE IF NOT EXISTS push_log (
  household_id TEXT NOT NULL,
  day TEXT NOT NULL,
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (household_id, day)
);
"""

# v0.17.0: optionale Geräte-Anteile (Prozent, keine Euro) — Altdatenbanken
# bekommen die Spalten per ALTER TABLE.
SHARE_COLS = ("share_hp", "share_batt", "share_wb")


def con():
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    have = {r[1] for r in c.execute("PRAGMA table_info(daily_results)")}
    for col in SHARE_COLS:
        if col not in have:
            c.execute(f"ALTER TABLE daily_results ADD COLUMN {col} REAL")
    c.commit()
    return c


def berlin_day():
    # Echte Zone statt fix UTC+1: sonst fällt der Tageswechsel im Sommer daneben
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y-%m-%d")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _proxy_demo(self):
        """Statischer Demo-Schnappschuss (Mitmachen-Reiter).

        demo.html ist selbstenthaltend: Chart.js, fetch-Shim und die Serien
        der letzten 14 Tage sind inline — kein Kontakt zum Heimnetz nötig.
        """
        try:
            with open(DEMO_FILE, "rb") as f:
                data = f.read()
        except OSError:
            return self._send(502, {"error": "Demo-Daten noch nicht erzeugt"})
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path in ("/", "/index.html") or path in TAB_PATHS:
            try:
                with open(SITE, "rb") as f:
                    body = f.read()
            except OSError:
                return self._send(503, {"error": "website nicht gefunden"})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path.startswith("/api/v1/healthz"):
            return self._send(200, {"ok": True, "ts": time.time()})
        if os.path.exists(DEMO_FILE) and (path == "/demo" or path.startswith("/demo/")):
            return self._proxy_demo()
        if path.startswith("/assets/"):
            # Statische Website-Assets (Setup-Screenshots, Bilder).
            # Nur Dateien direkt unter HERE/assets/... — keine Pfadflucht.
            rel = os.path.normpath(path[len("/assets/"):])
            fp = os.path.join(HERE, "assets", rel)
            if rel.startswith("..") or os.path.isabs(rel) or not os.path.isfile(fp):
                return self._send(404, {"error": "not found"})
            ext = os.path.splitext(fp)[1].lower()
            ctype = {".png": "image/png", ".svg": "image/svg+xml",
                     ".jpg": "image/jpeg", ".webp": "image/webp",
                     ".js": "application/javascript", ".css": "text/css"}.get(ext, "application/octet-stream")
            with open(fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if path == "/og.png":
            try:
                with open(os.path.join(HERE, "og.png"), "rb") as f:
                    data = f.read()
            except OSError:
                return self._send(404, {"error": "not found"})
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/chart.js":
            fp = os.path.join(HERE, "chart.umd.min.js")
            try:
                with open(fp, "rb") as f:
                    data = f.read()
            except OSError:
                return self._send(404, {"error": "chart.js nicht gefunden"})
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if path.startswith("/api/v1/leaderboard"):
            with con() as c:
                rows = c.execute(
                    """SELECT json_extract(devices,'$.ems_product') AS hems,
                              COUNT(DISTINCT date) days, COUNT(DISTINCT household_id) homes,
                              AVG(quotient) mean_q, MIN(quotient) min_q,
                              MAX(quotient) max_q, MAX(date) last_date
                       FROM daily_results
                       WHERE household_id IN (SELECT household_id FROM daily_results
                            GROUP BY household_id HAVING COUNT(DISTINCT date) >= 3)
                       GROUP BY hems ORDER BY mean_q DESC""").fetchall()
            lb = [{"hems": r[0], "days": r[1], "homes": r[2],
                   "mean_index": r[3], "min_index": r[4], "max_index": r[5],
                   "last_date": r[6]} for r in rows]
            return self._send(200, {"leaderboard": lb})
        if path.startswith("/api/v1/stats"):
            with con() as c:
                rows = c.execute(
                    """SELECT json_extract(devices,'$.ems_product') AS product,
                              json_extract(devices,'$.ems_version') AS ver,
                              COUNT(DISTINCT date) days, COUNT(DISTINCT household_id) homes,
                              AVG(quotient) mean_q, MIN(quotient) min_q,
                              MAX(quotient) max_q
                       FROM daily_results
                       WHERE household_id IN (SELECT household_id FROM daily_results
                            GROUP BY household_id HAVING COUNT(DISTINCT date) >= 3)
                       GROUP BY product, ver ORDER BY mean_q DESC""").fetchall()
            stats = [dict(zip(
                ["product", "version", "days", "homes", "mean_quotient",
                 "min_quotient", "max_quotient"], r)) for r in rows]
            return self._send(200, {"stats": stats})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/v1/daily"):
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 65536:
                return self._send(413, {"error": "body too large"})
            p = json.loads(self.rfile.read(n))
        except Exception as e:
            return self._send(400, {"error": f"bad json: {e}"})
        required = ("benchmark_version", "household_id", "date", "quotient")
        missing = [k for k in required if k not in p]
        if missing:
            return self._send(400, {"error": f"missing fields: {missing}"})
        # Sicherheitsnetz: Index > 1 ist kein gültiges Messergebnis (reale Bahn
        # außerhalb der Modellgrenzen -> Konfigurationsfehler). Das Add-on
        # filtert solche Tage seit v0.13.12 selbst; dieser Guard fängt
        # Altversionen und Drittanbieter ab.
        try:
            qv = float(p["quotient"])
        except (TypeError, ValueError):
            return self._send(400, {"error": "quotient must be a number"})
        if not math.isfinite(qv) or qv <= 0:
            return self._send(400, {"error": "quotient muss eine endliche "
                                    "positive Zahl sein"})
        if qv > 1.0:
            return self._send(400, {"error": "quotient > 1 abgelehnt: Add-on "
                                    "aktualieren oder Geräte-Konfiguration prüfen"})
        # Hersteller-Pflicht: nur HEMS von der Liste, normalisiert
        dev = p.get("devices") or {}
        hems = HEMS_LOOKUP.get(str(dev.get("ems_product", "")).strip().lower())
        if not hems:
            return self._send(400, {"error": "ems_product nicht auf der "
                                             "HEMS-Liste (manufacturers.json)"})
        # Geräte-Metadaten abspecken: Tarife & HEMS-Softwareversion sind egal,
        # relevant sind Hersteller + ems-benchmark-App-Version (benchmark_version).
        slim = {k: dev[k] for k in
                ("ems_product", "battery_brand", "pv_brand", "hp_brand",
                 "wallbox_brand") if dev.get(k)}
        slim["ems_product"] = hems
        # Optional: Geräte-Anteile (v0.17.0) — Prozent, nie Euro. Ältere
        # Add-ons senden das Feld nicht; wenn es da ist, wird hart geprüft.
        shares = p.get("device_shares")
        sh = [None, None, None]
        if shares is not None:
            if not isinstance(shares, dict):
                return self._send(400, {"error": "device_shares muss ein "
                                                 "Objekt sein"})
            sh = []
            for k in ("hp", "batt", "wb"):
                v = shares.get(k)
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    return self._send(400, {"error": "device_shares-Werte müssen "
                                                     "Zahlen sein"})
                sh.append(float(v))
            if not all(math.isfinite(v) and 0.0 <= v <= 100.0 for v in sh):
                return self._send(400, {"error": "device_shares-Werte müssen "
                                                 "in 0..100 liegen"})
        try:
            with con() as c:
                # Rate-Limit: max. MAX_PUSHES_PER_DAY Pushes pro Haushalt/Tag.
                # Zählen+Erhöhen in EINEM UPDATE — zwei parallele Requests
                # dürfen nicht beide durch ein getrenntes SELECT durchrutschen.
                day = berlin_day()
                c.execute("INSERT INTO push_log(household_id, day, n) "
                          "VALUES(?,?,0) ON CONFLICT DO NOTHING",
                          (p["household_id"], day))
                hit = c.execute(
                    "UPDATE push_log SET n=n+1 WHERE household_id=? AND day=? AND n<?",
                    (p["household_id"], day, MAX_PUSHES_PER_DAY)).rowcount
                if not hit:
                    return self._send(429, {"error": f"max. {MAX_PUSHES_PER_DAY} "
                                                     "Pushes pro Tag erreicht"})
                c.execute(
                    """INSERT OR REPLACE INTO daily_results
                       (received_at, benchmark_version, household_id, date,
                        resolution_min, quotient, devices,
                        share_hp, share_batt, share_wb)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (time.time(), p["benchmark_version"], p["household_id"],
                     p["date"], p.get("resolution_min"), p["quotient"],
                     json.dumps(slim), sh[0], sh[1], sh[2]))
            return self._send(200, {"ok": True, "stored": p["date"]})
        except Exception:
            # Interne Fehlerdetails nicht nach aussen (Fingerprint/Leaks)
            return self._send(500, {"error": "interner Fehler"})

    def log_message(self, fmt, *args):
        print(f"[api] {self.address_string()} {fmt % args}")

    def version_string(self):
        # Nicht "BaseHTTP/0.6 Python/3.x" — Versions-Fingerprint vermeiden
        return "ems-bench"


if __name__ == "__main__":
    print(f"EMS-Benchmark API on :{PORT}, db={DB}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
