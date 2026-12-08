"""Tests auf die Broker-Ermittlung in benchmark/mqtt.py.

Hintergrund (Nachtschicht 08.12.): der Supervisor meldet die Reparatur
'Veraltete Nutzung des Supervisor-API-Tokens' (Issue deprecated_tcp_api_request,
Kontext addon, Referenz local_ems-benchmark). Ursache war der
TCP-Fallback http://172.30.32.2:80 in _broker_cfg(). Der Weg ist seit
HA 2026.12 verboten; der Supervisor injiziert stattdessen SUPERVISOR_SOCKET
in jeden Add-on-Container.

Getestet wird gegen einen gefälschten Supervisor auf einem Unix-Socket —
derselbe Mechanismus, den der echte Supervisor bietet.

Aufruf:  <venv-python> tests/mqtt_broker_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os, json, socket, tempfile, threading, http.server

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "addons", "ems-benchmark"))
from benchmark import mqtt

fails = []
TMP = tempfile.mkdtemp(prefix="bench_sup_")
ENV_KEYS = ("MQTT_HOST", "MQTT_PORT", "MQTT_USERNAME", "MQTT_PASSWORD",
            "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "SUPERVISOR_SOCKET",
            "SUPERVISOR_ADDRESS")
env_backup = {k: os.environ.get(k) for k in ENV_KEYS}


def check(name, cond, info=""):
    status = "ok " if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({info})" if info else ""))
    if not cond:
        fails.append(name)


def set_env(**kw):
    for k in ENV_KEYS:
        os.environ.pop(k, None)
    for k, v in kw.items():
        if v is not None:
            os.environ[k] = str(v)


class Supervisor(http.server.ThreadingHTTPServer):
    address_family = socket.AF_UNIX
    allow_reuse_address = False
    daemon_threads = True


def make_supervisor(payload, status=200):
    """Mini-Supervisor auf Unix-Socket; gibt (sock_path, server, seen) zurück."""
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen["path"] = self.path
            seen["auth"] = self.headers.get("Authorization")
            if self.path == "/discovery" and status == 200:
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                body = b'{"result": "error"}'
                self.send_response(404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

    path = os.path.join(TMP, "sup.sock")
    if os.path.exists(path):
        os.unlink(path)
    srv = Supervisor(path, Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return path, srv, seen


DISCOVERY = {"result": "ok", "data": {"discovery": [
    {"service": "mqtt", "config": {"host": "core-mosquitto", "port": 1883,
                                   "username": "bench", "password": "geheim"}},
    {"service": "influxdb", "config": {"host": "a0d7b954-influxdb", "port": 8086}},
]}}

print("--- Broker-Ermittlung über Unix-Socket ---")

set_env(SUPERVISOR_TOKEN="testtoken", SUPERVISOR_SOCKET="/tmp/gibt-es-hier-nicht.sock")
check("M1 fehlender Socket -> kein Absturz, Rückfall auf Kern-Hostname",
      mqtt._broker_cfg()[0] == "core-mosquitto", str(mqtt._broker_cfg()))

sock, srv, seen = make_supervisor(DISCOVERY)
try:
    set_env(SUPERVISOR_TOKEN="testtoken", SUPERVISOR_SOCKET=sock)
    host, port, user, pw = mqtt._broker_cfg()
    check("M2 Broker aus Supervisor-Discovery", host == "core-mosquitto" and port == 1883,
          f"{host}:{port}")
    check("M3 Zugangsdaten mitgenommen", user == "bench" and pw == "geheim", user)
    check("M4 Unix-Socket befragt (Pfad /discovery)", seen.get("path") == "/discovery",
          str(seen))
    check("M5 Token als Bearer übergeben", seen.get("auth") == "Bearer testtoken",
          str(seen.get("auth")))

    print("--- Vorrang und Fallbacks ---")
    set_env(MQTT_HOST="eigener-broker", MQTT_PORT="1884", MQTT_USERNAME="u",
            MQTT_PASSWORD="p", SUPERVISOR_TOKEN="testtoken", SUPERVISOR_SOCKET=sock)
    check("M6 MQTT_HOST aus config.yaml hat Vorrang vor Discovery",
          mqtt._broker_cfg() == ("eigener-broker", 1884, "u", "p"), str(mqtt._broker_cfg()))

    set_env(SUPERVISOR_SOCKET=sock)   # kein Token
    check("M7 ohne Token kein Supervisor-Aufruf, Rückfall auf Kern-Hostname",
          mqtt._broker_cfg()[0] == "core-mosquitto", "")

    set_env(HASSIO_TOKEN="alttoken", SUPERVISOR_SOCKET=sock)
    mqtt._broker_cfg()
    check("M8 HASSIO_TOKEN wird als Alternative akzeptiert",
          seen.get("auth") == "Bearer alttoken", str(seen.get("auth")))
finally:
    srv.shutdown()

print("--- Fehlerbehandlung im Supervisor-Zugriff ---")
set_env(SUPERVISOR_TOKEN="x", SUPERVISOR_SOCKET=os.path.join(TMP, "kein.sock"))
try:
    mqtt._supervisor_get("/discovery", "x")
    check("M9 fehlender Socket -> FileNotFoundError", False, "kein Fehler")
except FileNotFoundError:
    check("M9 fehlender Socket -> FileNotFoundError", True)
except Exception as ex:
    check("M9 fehlender Socket -> FileNotFoundError", False, type(ex).__name__)

sock2, srv2, _ = make_supervisor(DISCOVERY, status=404)
try:
    set_env(SUPERVISOR_SOCKET=sock2)
    try:
        mqtt._supervisor_get("/sichere_seite", "x")
        check("M10 Nicht-200 wirft (wird nicht als leere Discovery gelesen)", False,
              "kein Fehler")
    except RuntimeError as ex:
        check("M10 Nicht-200 wirft (wird nicht als leere Discovery gelesen)", True, str(ex))
    # _broker_cfg fängt den Fehler und fällt durch
    set_env(SUPERVISOR_TOKEN="t", SUPERVISOR_SOCKET=sock2)
    check("M11 Supervisor-Fehler lässt _broker_cfg durchfallen (Default-Broker)",
          mqtt._broker_cfg()[0] == "core-mosquitto", "")
finally:
    srv2.shutdown()

sock3, srv3, _ = make_supervisor({"result": "ok", "data": {"discovery": [
    {"service": "influxdb", "config": {"host": "x", "port": 8086}}]}})
try:
    set_env(SUPERVISOR_TOKEN="t", SUPERVISOR_SOCKET=sock3)
    check("M12 Discovery ohne mqtt-Eintrag -> Rückfall auf Kern-Hostname",
          mqtt._broker_cfg()[0] == "core-mosquitto", "")
finally:
    srv3.shutdown()

print("--- Regression: veralteter TCP-Weg ist weg ---")
quelle = open(mqtt.__file__, encoding="utf-8").read()
check("M13 keine Adresse 172.30.32.2 mehr im Quelltext", "172.30.32.2" not in quelle, "")
check("M14 kein SUPERVISOR_ADDRESS-Fallback mehr", "SUPERVISOR_ADDRESS" not in quelle, "")
check("M15 Unix-Socket wird benutzt", "AF_UNIX" in quelle and "SUPERVISOR_SOCKET" in quelle, "")
check("M16 keine unbekannte Discovery-Quelle: nur ein Supervisor-Aufrufpfad",
      quelle.count("def _supervisor_get") == 1, "")

for k, v in env_backup.items():
    os.environ.pop(k, None)
    if v is not None:
        os.environ[k] = v

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE MQTT-BROKER-TESTS BESTANDEN")
