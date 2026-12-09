"""Tests auf die Broker-Ermittlung in benchmark/mqtt.py.

Hintergrund (Nachtschicht 08./09.12.): der Supervisor meldete die Reparatur
'Veraltete Nutzung des Supervisor-API-Tokens' (Issue deprecated_tcp_api_request,
Kontext addon, Referenz local_ems-benchmark). Ursache war der TCP-Fallback
http://172.30.32.2:80 in _broker_cfg(). Der Weg ist seit HA 2026.12 verboten;
der Supervisor injiziert stattdessen SUPERVISOR_SOCKET in jeden
Add-on-Container.

Zwei Dinge sind dabei zu beachten und werden hier mitgeprüft:
  * Der Socket braucht KEINEN Authorization-Header; er weist das Add-on über
    die Verbindung aus.
  * Ein Add-on darf nur die Endpunkte, zu denen es in configuration.yaml
    berechtigt ist. /discovery ist für Add-ons mit 401 verschlossen,
    /services/mqtt braucht den Diensteintrag `services: - mqtt:need`
    (sonder 403 "No access to mqtt service!").

Getestet wird gegen einen gefälschten Supervisor auf einem Unix-Socket —
derselbe Mechanismus, den der echte Supervisor bietet.

Aufruf:  <venv-python> tests/mqtt_broker_test.py   (Exit-Code 0 = alles ok)
"""
import sys, os, json, socket, tempfile, threading, http.server

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "addons", "ems-benchmark")
sys.path.insert(0, ADDON)
from benchmark import mqtt

fails = []
TMP = tempfile.mkdtemp(prefix="bench_sup_")
ENV_KEYS = ("MQTT_HOST", "MQTT_PORT", "MQTT_USERNAME", "MQTT_PASSWORD",
            "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "SUPERVISOR_SOCKET",
            "SUPERVISOR_ADDRESS")
env_backup = {k: os.environ.get(k) for k in ENV_KEYS}


def check(name, cond, info=""):
    print(("[ok ] " if cond else "[FAIL] ") + name + (f"  ({info})" if info else ""))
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
    """Mini-Supervisor auf Unix-Socket; gibt (sock_path, server, seen) zurück.

    seen protokolliert path und auth des letzten Requests.
    """
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen["path"] = self.path
            seen["auth"] = self.headers.get("Authorization")
            if self.path == "/services/mqtt" and status == 200:
                body = json.dumps(payload).encode()
                self.send_response(200)
            else:
                body = b'{"result": "error", "message": "No access to mqtt service!"}'
                self.send_response(403 if status == 403 else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    path = os.path.join(TMP, "sup.sock")
    if os.path.exists(path):
        os.unlink(path)
    srv = Supervisor(path, Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return path, srv, seen


SERVICES = {"result": "ok", "data": {"host": "core-mosquitto", "port": 1883,
                                     "username": "bench", "password": "geheim"}}

print("--- Broker-Ermittlung über Unix-Socket ---")

set_env(SUPERVISOR_SOCKET="/tmp/gibt-es-hier-nicht.sock")
check("M1 fehlender Socket -> kein Absturz, Rückfall auf Kern-Hostname",
      mqtt._broker_cfg()[0] == "core-mosquitto", str(mqtt._broker_cfg()))

sock, srv, seen = make_supervisor(SERVICES)
try:
    set_env(SUPERVISOR_SOCKET=sock)
    host, port, user, pw = mqtt._broker_cfg()
    check("M2 Broker aus /services/mqtt", host == "core-mosquitto" and port == 1883,
          f"{host}:{port}")
    check("M3 Zugangsdaten mitgenommen", user == "bench" and pw == "geheim", user)
    check("M4 Unix-Socket befragt (Pfad /services/mqtt)",
          seen.get("path") == "/services/mqtt", str(seen))
    check("M5 kein Authorization-Header über den Socket", seen.get("auth") is None,
          str(seen.get("auth")))

    print("--- Vorrang und Fallbacks ---")
    set_env(MQTT_HOST="eigener-broker", MQTT_PORT="1884", MQTT_USERNAME="u",
            MQTT_PASSWORD="p", SUPERVISOR_SOCKET=sock)
    check("M6 MQTT_HOST aus der Umgebung hat Vorrang vor /services/mqtt",
          mqtt._broker_cfg() == ("eigener-broker", 1884, "u", "p"), str(mqtt._broker_cfg()))

    set_env(MQTT_HOST="eigener-broker", SUPERVISOR_SOCKET="")
    check("M7 ohne Socket bleibt der Umgebungs-Broker gültig",
          mqtt._broker_cfg()[0] == "eigener-broker", "")
finally:
    srv.shutdown()

print("--- Fehlerbehandlung im Supervisor-Zugriff ---")
set_env(SUPERVISOR_SOCKET=os.path.join(TMP, "kein.sock"))
try:
    mqtt._supervisor_get("/services/mqtt")
    check("M8 fehlender Socket -> FileNotFoundError", False, "kein Fehler")
except FileNotFoundError:
    check("M8 fehlender Socket -> FileNotFoundError", True)
except Exception as ex:
    check("M8 fehlender Socket -> FileNotFoundError", False, type(ex).__name__)

sock2, srv2, seen2 = make_supervisor(SERVICES, status=403)
try:
    set_env(SUPERVISOR_SOCKET=sock2)
    try:
        mqtt._supervisor_get("/services/mqtt")
        check("M9 403 wirft (fehlende Berechtigung wird nicht als Erfolg gelesen)",
              False, "kein Fehler")
    except RuntimeError as ex:
        check("M9 403 wirft (fehlende Berechtigung wird nicht als Erfolg gelesen)",
              True, str(ex))
    check("M10 Supervisor-Fehler lässt _broker_cfg durchfallen (Default-Broker)",
          mqtt._broker_cfg()[0] == "core-mosquitto", "")
    check("M11 bei 403 wird /services/mqtt nicht als Discovery-Erfolg gewertet",
          seen2.get("path") == "/services/mqtt", str(seen2))
finally:
    srv2.shutdown()

sock3, srv3, _ = make_supervisor({"result": "ok", "data": {"port": 1883}})
try:
    set_env(SUPERVISOR_SOCKET=sock3)
    check("M12 Antwort ohne host -> Rückfall auf Kern-Hostname",
          mqtt._broker_cfg()[0] == "core-mosquitto", "")
finally:
    srv3.shutdown()

print("--- Regression: veralteter Weg und Berechtigung ---")
quelle = open(mqtt.__file__, encoding="utf-8").read()
check("M13 keine Adresse 172.30.32.2 mehr im Quelltext", "172.30.32.2" not in quelle, "")
check("M14 kein SUPERVISOR_ADDRESS-Fallback mehr", "SUPERVISOR_ADDRESS" not in quelle, "")
check("M15 Unix-Socket wird benutzt", "AF_UNIX" in quelle and "SUPERVISOR_SOCKET" in quelle, "")
check("M16 /discovery nicht mehr aufgerufen (Add-ons dort mit 401 abgewiesen)",
      '"/discovery"' not in quelle, "")
check("M17 genau ein Supervisor-Aufrufpfad", quelle.count("def _supervisor_get") == 1, "")

manifest = open(os.path.join(ADDON, "configuration.yaml"), encoding="utf-8").read()
check("M18 configuration.yaml gewährt mqtt:need (sonst 403 auf /services/mqtt)",
      "mqtt:need" in manifest, "")
check("M19 kein veraltetes `mqtt: true` mehr im Manifest",
      "\nmqtt: true" not in manifest, "")

for k, v in env_backup.items():
    os.environ.pop(k, None)
    if v is not None:
        os.environ[k] = v

print()
if fails:
    print(f"{len(fails)} FEHLER: {fails}")
    sys.exit(1)
print("ALLE MQTT-BROKER-TESTS BESTANDEN")
