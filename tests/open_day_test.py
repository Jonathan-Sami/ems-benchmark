"""Tests auf die Offener-Tag-Ablehnung: daemon.run_one_day vor dem Fetch.

Befund vom 10.12. (22:04, live gemessen): ein Tag, dem noch 115 Slots fehlen,
besteht das Qualitaets-Gate — ha.resample hold_last fuellt die Zukunft bis
Mitternacht, nan_mask bleibt leer, coverage 0.994. Der Morgen-Report 10.12.
hatte das Gegenteil notiert (coverage 0.394, Gate lehnt ab); dieser Wert war
situationsabhaengig (in dem Moment endete eine der vier masken-relevanten
Spuren auf None) — der Gate hat KEIN Konzept von "Tag laeuft noch".

Der Daemon wertet im Normalbetrieb nur gestern aus, erreichbar war das Loch
bislang ueber CLI-Datum und Nachtschicht-Re-Runs. Die Korrektur (im Clone,
UEBERNAHME STEHT AUS): run_one_day lehnt einen Tag ab, dessen Tagesende in der
Zukunft liegt, BEVOR irgendetwas geladen wird.

Der Test braucht kein Netzwerk: ein Tripwire ersetzt ha.fetch_units und
ha.fetch_history — wird auch nur eine davon aufgerufen, ist der Guard nicht
 angesprungen. Zusaetzlich: Skip-Zeile in SQLite (reason-Feld) und quiet_empty
unterdrueckt die Zeile.

Aufruf:  <venv-python> tests/open_day_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import datetime as dtm
import json
import tempfile
from zoneinfo import ZoneInfo

os.environ.setdefault("BENCH_HA_URL", "http://127.0.0.1:1")   # nie erreichbar
os.environ.setdefault("SUPERVISOR_TOKEN", "test-token")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))
from benchmark import daemon, store    # noqa: E402

fails = []


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


calls = []


def tripwire(*a, **k):
    calls.append(1)
    raise AssertionError("Netzwerk-Fetch trotz Offener-Tag-Guard")


daemon.ha.fetch_units = tripwire
daemon.ha.fetch_history = tripwire

opts = daemon.run_opts(json.load(open(os.path.join(ROOT, "results",
                                                   "live_options.json"))))
tz = ZoneInfo("Europe/Berlin")
now = dtm.datetime.now(tz)
today = now.date()
yday = today - dtm.timedelta(days=1)

# --- offener Tag: abgelehnt, ohne jeden Fetch --------------------------------
con = store.store(os.path.join(tempfile.mkdtemp(), "bench.db"))
res = daemon.run_one_day(con, opts, today, tz)
check("O1 offener Tag liefert None", res is None)
check("O2 Guard feuert vor jedem Fetch", not calls, f"{len(calls)} Aufrufe")
row = con.execute("SELECT quality_flags, pushed FROM days WHERE date=?",
                  (today.isoformat(),)).fetchone()
check("O3 Skip-Zeile mit Grund geschrieben",
      row is not None and "nicht abgeschlossen" in row[0], str(row))
check("O4 Skip-Zeile ist nie in der Push-Warteschlange",
      row is not None and row[1] == 1)

# --- quiet_empty: keine Zeile, trotzdem None ---------------------------------
con2 = store.store(os.path.join(tempfile.mkdtemp(), "bench.db"))
res = daemon.run_one_day(con2, opts, today, tz, quiet_empty=True)
check("O5 quiet_empty: None ohne Zeile",
      res is None and con2.execute("SELECT COUNT(*) FROM days").fetchone()[0] == 0)

# --- abgeschlossener Tag: Guard laesst durch (Tripwire zeigt Fetch-Versuch) --
try:
    daemon.run_one_day(con, opts, yday, tz)
    reached = False
except AssertionError:
    reached = True
check("O6 gestern passiert den Guard (Fetch wurde versucht)", reached and calls)

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE OFFENER-TAG-TESTS BESTANDEN")
