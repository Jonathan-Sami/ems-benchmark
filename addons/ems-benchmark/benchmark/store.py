"""Local SQLite: results + push queue (offline-safe)."""
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
  date TEXT PRIMARY KEY,
  benchmark_version TEXT, resolution_min INTEGER,
  optimum_cost REAL, real_cost REAL, quotient REAL,
  battery_throughput_kwh REAL, relaxed INTEGER,
  quality_flags TEXT, pushed INTEGER DEFAULT 0,
  created_at REAL
);
CREATE TABLE IF NOT EXISTS day_series (
  date TEXT PRIMARY KEY, payload TEXT, created REAL
);
"""


def store(path):
    con = sqlite3.connect(path, timeout=30)
    con.executescript(SCHEMA)
    # Migration: Spalte oracle_cost -> optimum_cost (Umbenennung v0.11)
    cols = [r[1] for r in con.execute("PRAGMA table_info(days)")]
    if "oracle_cost" in cols and "optimum_cost" not in cols:
        con.execute("ALTER TABLE days RENAME COLUMN oracle_cost TO optimum_cost")
        con.commit()
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    con.commit()
    return con


def meta_get(con, key):
    """Dauerhafter Marker (überlebt Updates, liegt in bench.db auf /data)."""
    row = con.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
    return row[0] if row else None


def meta_set(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
    con.commit()


def save_day(con, date, version, resolution_sec, result, flags):
    con.execute(
        "INSERT OR REPLACE INTO days VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (date, version, resolution_sec,
         result.optimum_cost, result.real_cost, result.quotient,
         result.battery_throughput_kwh, int(result.relaxed),
         json.dumps(flags), 0, time.time()))
    con.commit()


def save_skipped(con, date, version, resolution_sec, flags):
    """Qualitätsgate verworfen: Null-Werte, pushed=1 (wird NIEMALS gemeldet),
    damit das Dashboard transparent vorwarnen kann."""
    con.execute(
        "INSERT OR REPLACE INTO days VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (date, version, resolution_sec, None, None, None, None, 0,
         json.dumps(flags), 1, time.time()))
    con.commit()


def save_series(con, date, payload):
    con.execute(
        "INSERT OR REPLACE INTO day_series VALUES (?,?,?)",
        (date, json.dumps(payload), time.time()))
    con.commit()


def get_series(con, date):
    row = con.execute(
        "SELECT payload FROM day_series WHERE date=?", (date,)).fetchone()
    return json.loads(row[0]) if row else None


def day_row(con, date):
    """(optimum_cost, real_cost, quotient) fuer den Tag, None wenn kein Eintrag."""
    return con.execute(
        "SELECT optimum_cost, real_cost, quotient FROM days WHERE date=?",
        (date,)).fetchone()


def pending(con):
    return con.execute(
        "SELECT date, benchmark_version, resolution_min, optimum_cost, real_cost,"
        " quotient, battery_throughput_kwh, relaxed, quality_flags"
        " FROM days WHERE pushed=0 ORDER BY date").fetchall()


def mark_pushed(con, dates):
    con.executemany("UPDATE days SET pushed=1 WHERE date=?",
                    [(d,) for d in dates])
    con.commit()
