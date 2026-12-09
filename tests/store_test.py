"""Tests auf die lokale Persistenz: benchmark.store (SQLite) + benchmark.userconfig.

Beides überlebt Add-on-Updates und ist die einzige Stelle, an der Ergebnisse
und Nutzerangaben liegen. Ein Fehler hier kostet entweder Tage in der
Leaderboard-Warteschlange oder die Geräte-Auswahl des Nutzers nach jedem Update.

Getestet werden die Rechen- und Vertragspfade:
  store       — Schema, INSERT OR REPLACE, pushed-Flag (skipped Tage werden
                NIEMALS gemeldet), Pending-Reihenfolge, Meta-Marker, Serien-Roundtrip
  userconfig  — Deep-Merge Overlay > Supervisor-Optionen, kaputte Dateien,
                atomares Speichern, Unicode

Aufruf:  <venv-python> tests/store_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import json
import sqlite3
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import store, userconfig
from benchmark.model import DayResult

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def result(opt=1.0, real=2.0, q=0.5, thr=3.0, relaxed=False):
    return DayResult(optimum_cost=opt, real_cost=real, quotient=q,
                     battery_throughput_kwh=thr, solver_status="ok",
                     relaxed=relaxed, optimum_plan={})


tmp = tempfile.mkdtemp(prefix="bench_store_")


# ------------------------------------------------------- Schema

print("--- store: Schema und Anlegen ---")

db = os.path.join(tmp, "bench.db")
con = store.store(db)
tables = {r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='table'")}
check("T1 drei Tabellen angelegt (days, day_series, meta)",
      {"days", "day_series", "meta"} <= tables, str(sorted(tables)))

con.execute("INSERT INTO meta VALUES ('marker', 'wert')")
con.commit()
con.close()
con = store.store(db)          # zweites Oeffnen: Schema-Script laeuft erneut
check("T2 store() auf bestehender Datei idempotent (kein Schema-Fehler)", True)
check("T3 vorhandene Daten bleiben beim erneuten Oeffnen",
      store.meta_get(con, "marker") == "wert", str(store.meta_get(con, "marker")))

# ------------------------------------------------------- save_day / day_row

print("--- store: Tagesergebnisse ---")

store.save_day(con, "2026-12-07", "0.13.9", 900, result(1.2, 3.4, 0.35, 8.5),
               {"coverage": 0.97, "hersteller": "E3DC"})
row = store.day_row(con, "2026-12-07")
check("T4 day_row liefert optimum_cost, real_cost, quotient",
      row == (1.2, 3.4, 0.35), str(row))
check("T5 unbekanntes Datum -> None (kein leerer Tuple)",
      store.day_row(con, "2020-01-01") is None, str(store.day_row(con, "2020-01-01")))

pend = store.pending(con)
check("T6 neuer Tag steht in der Push-Warteschlange", len(pend) == 1, str(len(pend)))
check("T7 Warteschlangen-Zeile traegt Datum, Version und quotient",
      pend[0][0] == "2026-12-07" and pend[0][1] == "0.13.9"
      and abs(pend[0][5] - 0.35) < 1e-9, str(pend[0][:6]))
check("T8 quality_flags als JSON gespeichert und lesbar",
      json.loads(pend[0][8]) == {"coverage": 0.97, "hersteller": "E3DC"},
      pend[0][8])
check("T9 Aufloesung liegt in der Spalte resolution_min — aktuell in SEKUNDEN, "
      "weil der Daemon res_sec uebergibt (Pin auf das bestehende Verhalten)",
      pend[0][2] == 900, str(pend[0][2]))

store.save_day(con, "2026-12-07", "0.13.9", 900, result(9.9, 9.9, 1.0, 0.0), {})
check("T10 gleicher Tag nochmal -> ersetzt, keine Doppelzeile",
      con.execute("SELECT COUNT(*) FROM days WHERE date='2026-12-07'").fetchone()[0] == 1)
check("T11 Ersatz ueberschreibt die Kosten",
      store.day_row(con, "2026-12-07") == (9.9, 9.9, 1.0),
      str(store.day_row(con, "2026-12-07")))
check("T12 Ersatz setzt pushed zurueck auf 0 (Tag geht erneut raus)",
      len(store.pending(con)) == 1, str(len(store.pending(con))))

store.save_day(con, "2026-12-05", "0.13.9", 900, result(), {})
store.save_day(con, "2026-12-06", "0.13.9", 900, result(), {})
dates = [r[0] for r in store.pending(con)]
check("T13 Warteschlange nach Datum aufsteigend (aeltester Tag zuerst)",
      dates == sorted(dates) and dates == ["2026-12-05", "2026-12-06", "2026-12-07"],
      str(dates))

store.mark_pushed(con, ["2026-12-05", "2026-12-06"])
check("T14 mark_pushed nimmt Tage aus der Warteschlange",
      [r[0] for r in store.pending(con)] == ["2026-12-07"],
      str([r[0] for r in store.pending(con)]))
check("T15 mark_pushed loescht die Zeile nicht (Dashboard bleibt gefüllt)",
      store.day_row(con, "2026-12-05") is not None)
store.mark_pushed(con, [])
check("T16 mark_pushed mit leerer Liste ist harmlos",
      len(store.pending(con)) == 1)

# ------------------------------------------------------- save_skipped

print("--- store: vom Qualitaetsgate verworfene Tage ---")

store.save_skipped(con, "2026-12-01", "0.13.9", 900,
                   {"coverage": 0.4, "residual_kwh": 7.5})
check("T17 skipped-Tag hat keine Kosten (None statt 0, Dashboard warnt)",
      store.day_row(con, "2026-12-01") == (None, None, None),
      str(store.day_row(con, "2026-12-01")))
check("T18 skipped-Tag steht NICHT in der Push-Warteschlange",
      "2026-12-01" not in [r[0] for r in store.pending(con)],
      str([r[0] for r in store.pending(con)]))
check("T19 skipped-Tag ist trotzdem lokal lesbar (Flags fuer das Dashboard)",
      json.loads(con.execute("SELECT quality_flags FROM days WHERE date='2026-12-01'"
                             ).fetchone()[0])["coverage"] == 0.4)
check("T20 skipped-Tag zaehlt nicht als ausstehender Push (pushed=1 ab Werk)",
      con.execute("SELECT pushed FROM days WHERE date='2026-12-01'").fetchone()[0] == 1)

# ------------------------------------------------------- Meta + Serien

print("--- store: Meta-Marker und Tagesserien ---")

check("T21 Meta-Schluessel fehlt -> None", store.meta_get(con, "nix") is None)
store.meta_set(con, "backfill5", "2026-12-07")
check("T22 Meta roundtrip", store.meta_get(con, "backfill5") == "2026-12-07")
store.meta_set(con, "backfill5", "2026-12-08")
check("T23 Meta_set ersetzt (INSERT OR REPLACE)",
      store.meta_get(con, "backfill5") == "2026-12-08",
      str(store.meta_get(con, "backfill5")))
store.meta_set(con, "unicode", "Größe ß ä ö")
check("T24 Meta mit Umlauten", store.meta_get(con, "unicode") == "Größe ß ä ö")

payload = {"date": "2026-12-07", "res_sec": 900, "t": [0, 15, 30],
           "real": {"soc": [50.0, 52.5, 55.0]}, "kpi": {"real": {"cost": 1.23}}}
store.save_series(con, "2026-12-07", payload)
check("T25 Serie roundtrip (Struktur unveraendert)",
      store.get_series(con, "2026-12-07") == payload,
      str(store.get_series(con, "2026-12-07"))[:60])
check("T26 Serie eines unbekannten Tages -> None",
      store.get_series(con, "1999-01-01") is None)
store.save_series(con, "2026-12-07", {"date": "2026-12-07", "t": [0]})
check("T27 Serie wird ersetzt, nicht angehaengt",
      store.get_series(con, "2026-12-07") == {"date": "2026-12-07", "t": [0]})
check("T28 genau eine Serienzeile pro Tag",
      con.execute("SELECT COUNT(*) FROM day_series").fetchone()[0] == 1)
con.close()

# ------------------------------------------------------- userconfig

print("--- userconfig: Overlay ueber Add-on-Optionen ---")

d = tempfile.mkdtemp(prefix="bench_opts_")


def write_options(obj):
    """Optionsdatei wie vom Supervisor: JSON-Text oder Dict."""
    p = os.path.join(d, "options.json")
    with open(p, "w") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f)
    return p


def write_overlay(obj_or_text):
    p = os.path.join(d, userconfig.USER_FILE)
    with open(p, "w") as f:
        if isinstance(obj_or_text, str):
            f.write(obj_or_text)
        else:
            json.dump(obj_or_text, f)
    return p


opts_file = os.path.join(d, "feHLT.json")
check("U1 fehlende Options-Datei -> leeres Dict (Addon laeuft trotzdem)",
      userconfig.load(d, opts_file) == {})

of = write_options({"resolution_sec": 900, "devices": {"battery_brand": "E3DC"}})
check("U2 nur Optionsdatei wird durchgereicht",
      userconfig.load(d, of) == {"resolution_sec": 900,
                                 "devices": {"battery_brand": "E3DC"}})

write_overlay({"resolution_sec": 300})
cfg = userconfig.load(d, of)
check("U3 Overlay ueberschreibt skalar (Nutzerwert gewinnt)",
      cfg["resolution_sec"] == 300, str(cfg["resolution_sec"]))
check("U4 Overlay loescht nichts aus der Basis",
      cfg["devices"]["battery_brand"] == "E3DC", str(cfg))

write_overlay({"devices": {"hp_brand": "Alpha Innotec"}})
cfg = userconfig.load(d, of)
check("U5 Deep Merge: vorhandener Geraete-Block bleibt erhalte",
      cfg["devices"]["battery_brand"] == "E3DC"
      and cfg["devices"]["hp_brand"] == "Alpha Innotec", str(cfg["devices"]))
check("U6 Basisdatei bleibt auf der Platte unveraendert (nur Overlay aendert)",
      json.load(open(of))["resolution_sec"] == 900)

write_options({"a": {"b": {"c": 1, "d": 2}}})
write_overlay({"a": {"b": {"c": 9}}})
check("U7 drei Ebenen tief: nur der Blattwert wird ersetzt",
      userconfig.load(d, of) == {"a": {"b": {"c": 9, "d": 2}}},
      str(userconfig.load(d, of)))

write_overlay("kein json {{{")
check("U8 kaputte Overlay-Datei wird ignoriert, Basis bleibt nutzbar",
      userconfig.load(d, of) == {"a": {"b": {"c": 1, "d": 2}}},
      str(userconfig.load(d, of)))

os.remove(os.path.join(d, userconfig.USER_FILE))
write_options("{ kaputt")
check("U9 kaputte Optionsdatei ohne Overlay -> leeres Dict",
      userconfig.load(d, of) == {}, repr(userconfig.load(d, of)))
write_overlay({"x": 1})
check("U10 Overlay gilt auch ohne gueltige Optionsdatei",
      userconfig.load(d, of) == {"x": 1}, repr(userconfig.load(d, of)))

# Bekannter Stand: JSON, das gueltig aber kein Objekt ist, wird durchgereicht
# (load prueft nicht auf dict). Pin, damit eine spaetere dict-Pruefung auffaellt.
write_options("[1, 2]")
check("U20 PIN: Optionsdatei mit JSON-Liste wird durchgereicht (kein dict-Guard)",
      userconfig.load(d, of) == [1, 2], repr(userconfig.load(d, of)))
write_options({"a": 1})

# ------------------------------------------------------- save

print("--- userconfig: Speichern (ueberlebt Add-on-Updates) ---")

d2 = tempfile.mkdtemp(prefix="bench_save_")
saved = userconfig.save(d2, {"devices": {"battery_brand": "E3DC"}, "share": True})
check("U11 save gibt die Zusammenfuehrung zurueck",
      saved == {"devices": {"battery_brand": "E3DC"}, "share": True}, str(saved))
check("U12 save legt die Datei im Datenverzeichnis an",
      os.path.exists(os.path.join(d2, userconfig.USER_FILE)))
check("U13 kein .tmp-Rest nach atomarem Schreiben",
      not any(f.endswith(".tmp") for f in os.listdir(d2)), str(os.listdir(d2)))

userconfig.save(d2, {"devices": {"hp_brand": "Alpha Innotec"}})
cfg = userconfig.load(d2, os.path.join(d2, "gibt-es-nicht.json"))
check("U14 save fuegt zusammen, statt die Datei zu ueberschreiben",
      cfg == {"devices": {"battery_brand": "E3DC", "hp_brand": "Alpha Innotec"},
              "share": True}, str(cfg))
check("U15 load nach save liest denselben Stand",
      cfg["devices"]["battery_brand"] == "E3DC" and cfg["share"] is True)

userconfig.save(d2, {"share": False})
check("U16 save ueberschreibt einen einzelnen Schalter",
      userconfig.load(d2, os.path.join(d2, "x.json"))["share"] is False)

raw = open(os.path.join(d2, userconfig.USER_FILE), encoding="utf-8").read()
userconfig.save(d2, {"hinweis": "Größe 18,2 °C"})
raw = open(os.path.join(d2, userconfig.USER_FILE), encoding="utf-8").read()
check("U17 Umlaute stehen lesbar in der Datei (ensure_ascii=False)",
      "Größe 18,2 °C" in raw and "\\u" not in raw, raw[:40])
check("U18 Datei ist gueltiges JSON (ein Ladevorgang, kein Aneinanderkleben)",
      json.loads(raw)["hinweis"] == "Größe 18,2 °C")

userconfig.save(d2, {"fenster": [1, 2, 3]})
userconfig.save(d2, {"fenster": [9]})
check("U19 Listen werden ersetzt, nicht zusammengefuehrt",
      userconfig.load(d2, os.path.join(d2, "x.json"))["fenster"] == [9],
      str(userconfig.load(d2, os.path.join(d2, "x.json"))["fenster"]))

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE PERSISTENZ-TESTS BESTANDEN")
