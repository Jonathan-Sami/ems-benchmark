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
  created_at REAL,
  phi_hp REAL, phi_batt REAL, phi_wb REAL
);
CREATE TABLE IF NOT EXISTS day_series (
  date TEXT PRIMARY KEY, payload TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS batt_calib (
  datum TEXT PRIMARY KEY,
  eta_lade REAL, eta_entlade REAL, eta_rt REAL,
  n_lade INTEGER, n_entlade INTEGER,
  bands_json TEXT
);
CREATE TABLE IF NOT EXISTS rc_fit (
  datum TEXT PRIMARY KEY,
  heat_hours REAL, n_blocks INTEGER, m_json TEXT
);
CREATE TABLE IF NOT EXISTS rc_potential (
  datum TEXT PRIMARY KEY,
  c_wh_k REAL, g_w_k REAL, r2 REAL,
  k_buffer REAL, k_real REAL, potential_pct REAL
);
CREATE TABLE IF NOT EXISTS cap_calib (
  datum TEXT PRIMARY KEY,
  segs_json TEXT,
  n_full INTEGER, n_joint INTEGER,
  c_full REAL, c_joint REAL,
  kapazitaet REAL, methode TEXT,
  gueltig INTEGER
);
"""

# Spalten, die erst mit v0.17.0 in die days-Tabelle kamen — Altdatenbanken
# bekommen sie per ALTER TABLE (robust: bereits vorhanden = nichts tun).
_PHI_COLS = ("phi_hp", "phi_batt", "phi_wb")


def store(path):
    con = sqlite3.connect(path, timeout=30)
    con.executescript(SCHEMA)
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    have = {r[1] for r in con.execute("PRAGMA table_info(days)")}
    for col in _PHI_COLS:
        if col not in have:
            con.execute(f"ALTER TABLE days ADD COLUMN {col} REAL")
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
        "INSERT OR REPLACE INTO days (date, benchmark_version, resolution_min,"
        " optimum_cost, real_cost, quotient, battery_throughput_kwh, relaxed,"
        " quality_flags, pushed, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,0,?)",
        (date, version, resolution_sec,
         result.optimum_cost, result.real_cost, result.quotient,
         result.battery_throughput_kwh, int(result.relaxed),
         json.dumps(flags), time.time()))
    con.commit()


def save_skipped(con, date, version, resolution_sec, flags):
    """Qualitätsgate verworfen: Null-Werte, pushed=1 (wird NIEMALS gemeldet),
    damit das Dashboard transparent vorwarnen kann."""
    con.execute(
        "INSERT OR REPLACE INTO days (date, benchmark_version, resolution_min,"
        " optimum_cost, real_cost, quotient, battery_throughput_kwh, relaxed,"
        " quality_flags, pushed, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,1,?)",
        (date, version, resolution_sec, None, None, None, None, 0,
         json.dumps(flags), time.time()))
    con.commit()


def save_phi(con, date, phi: dict):
    """Shapley-Geräte-Anteile (EUR) eines Tages (v0.17.0, Konzept §2)."""
    con.execute(
        "UPDATE days SET phi_hp=?, phi_batt=?, phi_wb=? WHERE date=?",
        (phi.get("hp"), phi.get("batt"), phi.get("wb"), date))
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


def save_batt_calib(con, datum, rec):
    """Speicher-η-Kalibrierung eines Tages (battcalib.day_record)."""
    con.execute(
        "INSERT OR REPLACE INTO batt_calib VALUES (?,?,?,?,?,?,?)",
        (datum, rec.get("eta_lade"), rec.get("eta_entlade"), rec.get("eta_rt"),
         rec.get("n_lade", 0), rec.get("n_entlade", 0),
         json.dumps(rec.get("bands") or {})))
    con.commit()


def batt_calib_rows(con, since=None, until=None):
    """Tagesdatensaetze des Kalibrierfensters (datum auf-/absteigend inclusive)."""
    sql = "SELECT bands_json FROM batt_calib"
    conds, args = [], []
    if since:
        conds.append("datum>=?")
        args.append(since)
    if until:
        conds.append("datum<=?")
        args.append(until)
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    # als day_record-artige Dicts, damit aggregate_rows sie direkt frisst
    return [{"bands": json.loads(r[0])} for r in con.execute(sql, args).fetchall()
            if r[0]]


def batt_calib_latest(con):
    """Neuester Kalibrier-Datensatz {datum, eta_rt, n_lade, n_entlade} oder None."""
    row = con.execute(
        "SELECT datum, eta_rt, n_lade, n_entlade FROM batt_calib"
        " ORDER BY datum DESC LIMIT 1").fetchone()
    if not row:
        return None
    return {"datum": row[0], "eta_rt": row[1],
            "n_lade": row[2] or 0, "n_entlade": row[3] or 0}


# --- Kapazitäts-Kalibrierung (v0.24.0, Konzept §1b) --------------------------

def save_cap_calib(con, datum, rec, agg=None):
    """Segment-Pool eines Tages (capcalib.day_record) + die Fenster-
    Aggregation desselben Laufs (Diagnose-Felder; Autorität für die MILP ist
    der jeweils frische capcalib.estimate-Lauf im Daemon)."""
    agg = agg or {}
    con.execute(
        "INSERT OR REPLACE INTO cap_calib VALUES (?,?,?,?,?,?,?,?,?)",
        (datum, json.dumps(rec.get("segs") or []),
         agg.get("n_full", 0), agg.get("n_joint", 0),
         agg.get("c_full"), agg.get("c_joint"),
         agg.get("kapazitaet"), agg.get("methode"),
         int(bool(agg.get("gueltig")))))
    con.commit()


def cap_calib_rows(con, since=None, until=None):
    """Tagesdatensätze des Fensters als capcalib.estimate-kompatible Dicts."""
    sql = "SELECT segs_json FROM cap_calib"
    conds, args = [], []
    if since:
        conds.append("datum>=?")
        args.append(since)
    if until:
        conds.append("datum<=?")
        args.append(until)
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    return [{"segs": json.loads(r[0])} for r in con.execute(sql, args)
            .fetchall() if r[0]]


def cap_calib_latest_valid(con):
    """Letzter gültiger Messwert {datum, kapazitaet, methode} oder None."""
    row = con.execute(
        "SELECT datum, kapazitaet, methode FROM cap_calib"
        " WHERE gueltig=1 AND kapazitaet IS NOT NULL"
        " ORDER BY datum DESC LIMIT 1").fetchone()
    if not row:
        return None
    return {"datum": row[0], "kapazitaet": row[1], "methode": row[2]}


# --- RC-Vorheiz-Analyse (v0.18.0, Konzept §3) -------------------------------

def save_rc_fit(con, datum, rec):
    """Tages-Momente der RC-Regression (rcfit.day_moments)."""
    con.execute(
        "INSERT OR REPLACE INTO rc_fit VALUES (?,?,?,?)",
        (datum, rec.get("heat_hours", 0.0), int(rec.get("n_blocks", 0)),
         json.dumps(rec.get("m") or {})))
    con.commit()


def rc_fit_rows(con, since=None, until=None):
    """Tages-Momente des Fensters als rcfit-fit_from_rows-kompatible Dicts."""
    sql = "SELECT m_json, heat_hours, n_blocks FROM rc_fit"
    conds, args = [], []
    if since:
        conds.append("datum>=?")
        args.append(since)
    if until:
        conds.append("datum<=?")
        args.append(until)
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    return [{"m": json.loads(r[0]), "heat_hours": r[1] or 0.0,
             "n_blocks": r[2] or 0}
            for r in con.execute(sql, args).fetchall() if r[0]]


def save_rc_potential(con, datum, rec):
    """Ergebnis der Vorheiz-Gegenrechnung eines Tages (nur bei passendem Gate)."""
    con.execute(
        "INSERT OR REPLACE INTO rc_potential VALUES (?,?,?,?,?,?,?)",
        (datum, rec.get("c_wh_k"), rec.get("g_w_k"), rec.get("r2"),
         rec.get("k_buffer"), rec.get("k_real"), rec.get("potential_pct")))
    con.commit()


def rc_potential_all(con):
    """{datum: potential_pct} aller Tage mit Gegenrechnung."""
    return {r[0]: r[1] for r in con.execute(
        "SELECT datum, potential_pct FROM rc_potential").fetchall()}


def day_row(con, date):
    """(optimum_cost, real_cost, quotient) fuer den Tag, None wenn kein Eintrag."""
    return con.execute(
        "SELECT optimum_cost, real_cost, quotient FROM days WHERE date=?",
        (date,)).fetchone()


def pending(con):
    return con.execute(
        "SELECT date, benchmark_version, resolution_min, optimum_cost, real_cost,"
        " quotient, battery_throughput_kwh, relaxed, quality_flags,"
        " phi_hp, phi_batt, phi_wb"
        " FROM days WHERE pushed=0 ORDER BY date").fetchall()


def mark_pushed(con, dates):
    con.executemany("UPDATE days SET pushed=1 WHERE date=?",
                    [(d,) for d in dates])
    con.commit()
