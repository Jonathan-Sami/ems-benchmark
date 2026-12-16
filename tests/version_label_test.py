"""Test auf das Versions-Label des Benchmarks (daemon.BENCHMARK_VERSION).

Jeder gespeicherte Tag traegt diese Version; sie ist die einzige Stelle, die
spaeter zeigt, mit welchem Modell ein Index entstanden ist (steht nur in
bench.db, nicht im Dashboard). Fiel der Daemon ausserhalb des Add-on-Containers
zurueck, stand jahrelang der hartcodierte String "0.13.25" — auch dann, wenn
laengst eine andere Version lief. Ein Nachtschicht-Re-Run vom 16.12. war
dadurch mit 0.15.2 gerechnet und mit 0.13.25 unterschrieben.

Der Fix (im Clone, UEBERNAHME STEHT AUS): ausserhalb des Containers wird die
Version aus config.yaml neben dem Paket gelesen. Im Container gewinnt weiterhin
/opt/benchmark/VERSION, damit scharfe Läufe unveraendert bleiben.

Aufruf:  <venv-python> tests/version_label_test.py   (Exit-Code 0 = alles ok)
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "addons", "ems-benchmark"))
from benchmark import daemon   # noqa: E402

fails = []


def check(name, cond, info=""):
    print(f"[{'ok ' if cond else 'FAIL'}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


CFG = os.path.join(ROOT, "addons", "ems-benchmark", "config.yaml")
cfg_version = ""
with open(CFG, encoding="utf-8") as f:
    for line in f:
        m = re.match(r'^version:\s*["\']?([^"\'\s]+)', line.strip())
        if m:
            cfg_version = m.group(1)
            break

check("config.yaml hat eine Version", bool(cfg_version), cfg_version)
in_container = os.path.exists("/opt/benchmark/VERSION")
check("Label = config.yaml (ausserhalb) bzw. VERSION (im Container)",
      daemon.BENCHMARK_VERSION == cfg_version or in_container,
      f"Label={daemon.BENCHMARK_VERSION}, container={in_container}")
check("kein veralteter Fallback-String", daemon.BENCHMARK_VERSION != "0.13.25" or cfg_version == "0.13.25",
      daemon.BENCHMARK_VERSION)
check("Label sieht nach Version aus", bool(re.fullmatch(r"\d+\.\d+(\.\d+)?", daemon.BENCHMARK_VERSION)),
      daemon.BENCHMARK_VERSION)

print()
print("FEHLER:", fails if fails else "keine")
sys.exit(1 if fails else 0)
