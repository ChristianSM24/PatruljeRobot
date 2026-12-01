"""Kør dashboardet lokalt med testdata, uden broker og uden Azure.

    python dashboard/dev_server.py
    -> https://localhost:8443  (bruger: demo-operator / Stop-Robotten-2026, demo-viewer / Kig-Men-Rør-Ikke-1)

Bruger servercertifikatet fra secrets/ (kør scripts/make_certs.sh localhost 127.0.0.1 først).
Kommandoer bliver bare printet i stedet for at blive sendt.
"""
import base64
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ingest"), str(ROOT / "dashboard")]

import ingest  # noqa: E402
import storage  # noqa: E402
import users  # noqa: E402


class PrintPublisher:
    def connected(self):
        return True

    def publish(self, topic, payload):
        print(f"[dev] ville sende {topic}: {payload}")
        return True


def seed(data_dir):
    db = storage.connect(f"{data_dir}/patrol.db")
    ingest.IMAGE_DIR = f"{data_dir}/images"
    jpg_path = ROOT / "tests" / "sample.jpg"
    jpg = jpg_path.read_bytes() if jpg_path.exists() else None
    now = time.time()
    ingest.handle(db, "patrol/robot1/status", json.dumps(
        {"ts": now, "state": "DRIVE", "checkpoint": 2, "battery": None}).encode())
    for i, (cls, conf) in enumerate([("objekt", 0.91), ("person", 0.87), ("objekt", 0.74)]):
        eid = uuid.uuid4().hex[:12]
        ingest.handle(db, "patrol/robot1/event", json.dumps(
            {"ts": now - 300 * (3 - i), "event_id": eid, "checkpoint": i + 1, "class": cls,
             "confidence": conf, "image_id": eid if jpg else None}).encode())
        if jpg:
            ingest.handle(db, "patrol/robot1/image", json.dumps(
                {"event_id": eid, "jpeg_base64": base64.b64encode(jpg).decode()}).encode())
        if cls == "person":
            ingest.handle(db, "patrol/robot1/alarm", json.dumps(
                {"ts": now - 300 * (3 - i), "event_id": eid, "checkpoint": i + 1, "class": cls}).encode())
    users.add(f"{data_dir}/users.json", "demo-operator", "Stop-Robotten-2026", "operator")
    users.add(f"{data_dir}/users.json", "demo-viewer", "Kig-Men-Rør-Ikke-1", "viewer")
    return db


def main():
    data = tempfile.mkdtemp(prefix="patrulje-dev-")
    os.environ.update(DB_PATH=f"{data}/patrol.db", IMAGE_DIR=f"{data}/images",
                      USERS_FILE=f"{data}/users.json")
    db = seed(data)
    import threading
    import app as appmod

    def heartbeat():      # så robotten ser "online" ud
        while True:
            time.sleep(2)
            ingest.handle(db, "patrol/robot1/status", json.dumps(
                {"ts": time.time(), "state": "DRIVE", "checkpoint": 2, "battery": None}).encode())
    threading.Thread(target=heartbeat, daemon=True).start()

    a = appmod.create_app(publisher=PrintPublisher(), testing=True)
    certs = ROOT / "secrets" / "mosquitto"
    a.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8443")),
          ssl_context=(str(certs / "server.crt"), str(certs / "server.key")))


if __name__ == "__main__":
    main()
