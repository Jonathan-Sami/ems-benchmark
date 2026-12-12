#!/usr/bin/env python3
"""Merge-sichere Optionen-Migration, läuft auf dem HAOS-Host (sudo python3).

Liest die AKTUELLEN Optionen des Add-on-Containers, ergänzt nur FEHLENDE
Schlüssel aus einer neuen Vorlage und POSTet das Ergebnis über den
Unix-Socket des Supervisors (kein Token, kein TCP). TCP mit
SUPERVISOR_TOKEN ist seit Supervisor 2026.12 deprecated und meldet die
HA-Reparatur "Veraltete Verwendung des Supervisor-API-Tokens"
(deprecated_tcp_api_request, Support-Ende 2027.6). Individuell gesetzte
Werte (z. B. geänderte Ladeleistung) bleiben immer erhalten — nie wieder
ein volles options-POST über eine Nutzer-Installation!

Aufruf (als root auf 192.168.2.144):
    python3 sup_merge_options.py /tmp/newopts070.json
"""
import json
import subprocess
import sys

SLUG = "local_ems-benchmark"
# Socket im homeassistant-Container; Aufrufe brauchen dort keinen
# Authorization-Header (der Socket weist den Aufrufer über die Verbindung aus).
SOCK = "/run/supervisor/api/supervisor.sock"


def sup(method, path, body=None):
    cmd = ["docker", "exec", "homeassistant", "curl", "-s", "-X", method,
           "--unix-socket", SOCK, f"http://localhost{path}"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", body]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    if '"result":"error"' in out:
        raise SystemExit(f"Supervisor-Fehler: {out[:200]}")
    return out


def current_options():
    out = subprocess.run(
        ["docker", "exec", f"app_{SLUG}", "cat", "/data/options.json"],
        capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except Exception:
        return {}


def merge(old, new):
    """old gewinnt; neue Schlüssel aus new werden ergänzt."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return old if old is not None else new
    out = dict(old)
    for k, v in new.items():
        out[k] = merge(out[k], v) if k in out else v
    return out


def main():
    vorlage = json.load(open(sys.argv[1]))
    if "options" in vorlage:
        vorlage = vorlage["options"]
    cur = current_options()
    merged = merge(cur, vorlage)
    neu = sorted(set(json.dumps(merged, sort_keys=True)) - set(json.dumps(cur, sort_keys=True)))
    print("POST:", sup("POST", f"/addons/{SLUG}/options",
                       json.dumps({"options": merged}))[:120])
    print("restart:", sup("POST", f"/addons/{SLUG}/restart")[:120])
    print("Schlüssel:", list(merged.keys()))


if __name__ == "__main__":
    main()
