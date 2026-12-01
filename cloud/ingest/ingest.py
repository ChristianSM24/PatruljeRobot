"""Ingest: lytter på patrol/<robot>/# og gemmer alt i SQLite.

Bygget videre på idéen fra monitor.py i opgave 5 (subscribe -> json.loads ->
håndter fejl), men med TLS, login, validering af hvert felt og en lille
/metrics-side til Prometheus (opgave 4).
"""
import logging
import os
import threading
import time
import uuid
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import storage
import validate

log = logging.getLogger("ingest")

ROBOTS = os.environ.get("ROBOTS", "robot1").split(",")
DB_PATH = os.environ.get("DB_PATH", "/data/patrol.db")
IMAGE_DIR = os.environ.get("IMAGE_DIR", "/data/images")

received = Counter()        # (robot, kind) -> antal
rejected = Counter()        # årsag -> antal
last_status = {}            # robot -> time.time()
_lock = threading.Lock()


def handle(db, topic, payload):
    """Håndterer én besked. Returnerer True hvis den blev gemt.
    Kaster aldrig - en dårlig besked må ikke vælte servicen."""
    try:
        robot, kind = validate.parse_topic(topic)
        data = validate.PARSERS[kind](payload)
    except validate.Invalid as e:
        with _lock:
            rejected[str(e).split(" ")[0]] += 1
        log.warning("afvist besked på %s: %s", topic, e)
        return False
    try:
        storage.save(db, IMAGE_DIR, robot, kind, data)
    except Exception:  # noqa: BLE001
        with _lock:
            rejected["db"] += 1
        log.exception("kunne ikke gemme %s", topic)
        return False
    with _lock:
        received[(robot, kind)] += 1
        if kind == "status":
            last_status[robot] = time.time()
    if kind == "alarm":
        log.warning("ALARM fra %s ved checkpoint %s: %s", robot, data["checkpoint"], data["class"])
    return True


def metrics_text():
    lines = ["# TYPE patrol_messages_total counter"]
    with _lock:
        for (robot, kind), n in sorted(received.items()):
            lines.append(f'patrol_messages_total{{robot="{robot}",topic="{kind}"}} {n}')
        lines.append("# TYPE patrol_rejected_messages_total counter")
        lines.append(f"patrol_rejected_messages_total {sum(rejected.values())}")
        lines.append("# TYPE patrol_seconds_since_status gauge")
        for robot in ROBOTS:
            age = time.time() - last_status[robot] if robot in last_status else 1e9
            lines.append(f'patrol_seconds_since_status{{robot="{robot}"}} {age:.1f}')
    return "\n".join(lines) + "\n"


class Metrics(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        body = metrics_text().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def read_secret(env_file, env_plain):
    path = os.environ.get(env_file)
    if path:
        with open(path) as f:
            return f.read().strip()
    return os.environ.get(env_plain)


def main():
    import paho.mqtt.client as paho

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db = storage.connect(DB_PATH)

    port = int(os.environ.get("METRICS_PORT", "9101"))
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", port), Metrics).serve_forever,
                     daemon=True).start()

    client = paho.Client(paho.CallbackAPIVersion.VERSION2,
                         client_id=f"ingest-{uuid.uuid4().hex[:6]}")
    client.username_pw_set(os.environ["MQTT_USERNAME"],
                           read_secret("MQTT_PASSWORD_FILE", "MQTT_PASSWORD"))
    client.tls_set(ca_certs=os.environ["MQTT_CA"])   # tjekker også at certifikatet passer til navnet

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("kunne ikke forbinde: %s", reason_code)
            return
        log.info("forbundet til broker")
        for robot in ROBOTS:
            c.subscribe(f"patrol/{robot}/#", qos=1)

    def on_subscribe(c, userdata, mid, reason_codes, properties):
        for rc in reason_codes:
            if rc.is_failure:
                log.error("subscribe afvist af brokeren (ACL?): %s", rc)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = lambda c, u, msg: handle(db, msg.topic, msg.payload)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect(os.environ.get("MQTT_HOST", "mosquitto"), int(os.environ.get("MQTT_PORT", "8883")),
                   keepalive=30)
    client.loop_start()

    while True:
        time.sleep(3600)
        storage.prune(db)


if __name__ == "__main__":
    main()
