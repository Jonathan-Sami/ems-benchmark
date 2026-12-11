"""Tests auf daemon.push_pending — der echte Push-Pfad, nicht push.build_payload.

push.build_payload ist toter Code (09.12. dokumentiert): der Daemon stellt den
Payload in push_pending selbst zusammen. Dieser Test haengt push.push_day ab
(Tripwire bzw. Fake) und prueft damit die einzigen vier Dinge, die zaehlen:

1. Opt-out: ohne share wird NIEMALS netzgewerkelt, Tage bleiben lokal und
   werden trotzdem aus der Warteschlange genommen (kein Stau).
2. Datenschutz-Vertrag: der Payload enthaelt exakt version/household_id/date/
   quotient/devices — keine Kosten, keine Flags, keine Aufloesung.
3. Fehlerpfad: scheitert der Push, bleibt der Tag pushed=0 und die Schleife
   bricht ab (Tage in Reihenfolge, kein Durcheinander-Wiederholen).
4. skip-Tage (Qualitaetsgate) tauchen in der Warteschlange nie auf.

Kein Netzwerk noetig: push.push_day wird vor dem ersten Aufruf ersetzt.

Aufruf:  <venv-python> tests/push_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os
import json
import tempfile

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


class Res:
    """Mini-Resultat fuer store.save_day (nur die benoetigten Attribute)."""
    def __init__(self, oc, rc, q, bt=1.0, relaxed=False):
        self.optimum_cost, self.real_cost = oc, rc
        self.quotient, self.battery_throughput_kwh = q, bt
        self.relaxed = relaxed


def fresh_db():
    return store.store(os.path.join(tempfile.mkdtemp(), "bench.db"))


def opts(share, devices=None):
    return {"share": share,
            "devices": devices or {"ems_product": "E3DC S10E",
                                   "battery_brand": "E3DC",
                                   "pv_brand": "",
                                   "hp_brand": "Alpha Innotec",
                                   "wallbox_brand": "",
                                   "fremdschluessel": "soll-ignoriert"}}


sent = []          # Payloads des Fakes
fail_dates = set()  # Dates, bei denen der Fake werfen soll


def fake_push(api_url, payload, timeout=30):
    sent.append(payload)
    if payload["date"] in fail_dates:
        raise RuntimeError("Fake: Server nicht erreichbar")
    return {"ok": True}


def tripwire(api_url, payload, timeout=30):
    sent.append(payload)
    raise AssertionError("Netzwerk-Push trotz Opt-out")


daemon.push.push_day = fake_push

# --- Opt-out ---------------------------------------------------------------
con = fresh_db()
store.save_day(con, "2026-12-09", "0.13.6", 60, Res(5.77, 6.76, 0.854), {})
store.save_day(con, "2026-12-10", "0.13.6", 60, Res(6.08, 6.78, 0.897), {})
sent.clear()
daemon.push.push_day = tripwire
daemon.push_pending(con, "hh-test", opts(share=False))
check("S1 Opt-out: kein einziger Netzwerk-Push", not sent, f"{len(sent)} Pushes")
check("S2 Opt-out: Warteschlange wird geleert (kein Stau)",
      store.pending(con) == [])
row = con.execute("SELECT optimum_cost FROM days ORDER BY date").fetchall()
check("S3 Opt-out: Daten bleiben lokal in der DB",
      len(row) == 2 and row[0][0] == 5.77)
sent.clear()
daemon.push_pending(con, "hh-test", opts(share=False))
check("S4 Opt-out ohne Warteschlange: bleibt ruhig", not sent)

# --- Opt-in, Erfolg ----------------------------------------------------------
daemon.push.push_day = fake_push
con = fresh_db()
store.save_day(con, "2026-12-09", "0.13.6", 60, Res(5.77, 6.76, 0.854), {})
store.save_day(con, "2026-12-10", "0.13.6", 60, Res(6.08, 6.78, 0.897), {})
sent.clear()
daemon.push_pending(con, "hh-test", opts(share=True))
check("P1 beide Tage gepusht, in Datumsreihenfolge",
      [p["date"] for p in sent] == ["2026-12-09", "2026-12-10"], str(sent))
p = sent[0]
check("P2 Payload-Schluessel exakt der Datenschutz-Vertrag",
      set(p) == {"benchmark_version", "household_id", "date", "quotient",
                 "devices"}, str(sorted(p)))
blob = json.dumps(sent)
check("P3 keine Kosten/Flags/Aufloesung im Payload",
      not any(k in blob for k in ("optimum_cost", "real_cost",
                                  "quality_flags", "resolution",
                                  "battery_throughput")))
check("P4 household_id und quotient korrekt durchgereicht",
      p["household_id"] == "hh-test" and p["quotient"] == 0.854)
check("P5 nach Erfolg: Warteschlange leer", store.pending(con) == [])

# --- Geraete-Metadaten -------------------------------------------------------
dev = p["devices"]
check("D1 leere Marken werden weggelassen",
      set(dev) == {"ems_product", "battery_brand", "hp_brand"}, str(dev))
check("D2 unbekannte Schluessel verlassen das Haus nicht",
      "fremdschluessel" not in dev)

# --- Fehlerpfad --------------------------------------------------------------
con = fresh_db()
store.save_day(con, "2026-12-09", "0.13.6", 60, Res(5.77, 6.76, 0.854), {})
store.save_day(con, "2026-12-10", "0.13.6", 60, Res(6.08, 6.78, 0.897), {})
sent.clear()
fail_dates.add("2026-12-09")
daemon.push_pending(con, "hh-test", opts(share=True))
check("F1 gescheiterter Tag bleibt pushed=0",
      [r[0] for r in store.pending(con)] == ["2026-12-09", "2026-12-10"])
check("F2 Schleife bricht ab: zweiter Tag gar nicht erst versucht",
      len(sent) == 1, f"{len(sent)} Push-Versuche")
fail_dates.clear()
sent.clear()
daemon.push_pending(con, "hh-test", opts(share=True))
check("F3 naechster Lauf holt beide nach",
      [p["date"] for p in sent] == ["2026-12-09", "2026-12-10"]
      and store.pending(con) == [])

# --- skip-Tage ---------------------------------------------------------------
con = fresh_db()
store.save_day(con, "2026-12-09", "0.13.6", 60, Res(5.77, 6.76, 0.854), {})
store.save_skipped(con, "2026-12-10", "0.13.6", 60, {"reason": "gate"})
sent.clear()
daemon.push_pending(con, "hh-test", opts(share=True))
check("K1 skip-Tage werden nie gemeldet",
      [p["date"] for p in sent] == ["2026-12-09"], str(sent))

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE PUSH-TESTS BESTANDEN")
