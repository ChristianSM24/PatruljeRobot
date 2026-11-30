#!/usr/bin/env python3
import argparse
import base64
import json
import queue
import sys
import time
import uuid

import numpy as np

import config

results = []


def check(name, ok, detail=""):
    results.append(ok)
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def fake_frame():
    img = np.full((480, 640, 3), 120, np.uint8)
    img[200:400, 250:450] = (40, 40, 180)
    return img


#stubs
def test_stubs():
    print("\nStubs")
    import robot_mqtt_stub as m
    m.connect()
    m.publish_status("DRIVE", 1, 90)
    eid = m.publish_event(2, "objekt", 0.9, fake_frame())
    check("publish_event returns an event_id string", isinstance(eid, str) and len(eid) > 0)
    got = []
    m.on_command(got.append)
    m.fake_command("stop")
    check("on_command callback receives the command", got == ["stop"])
    m.disconnect()


#mqtt
def test_mqtt(listen_user, listen_pass):
    import paho.mqtt.client as paho
    import robot_mqtt as m

    print(f"\nrobot_mqtt.py against {config.MQTT_HOST}:{config.MQTT_PORT}"
          f"{' (TLS)' if config.MQTT_TLS_CA else ''}")
    base = f"patrol/{config.ROBOT_ID}"
    inbox = queue.Queue()

    cloud = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=f"test-cloud-{uuid.uuid4().hex[:6]}")
    user = listen_user or config.MQTT_USERNAME
    if user:
        cloud.username_pw_set(user, listen_pass if listen_user else config.MQTT_PASSWORD)
    if config.MQTT_TLS_CA:
        cloud.tls_set(ca_certs=config.MQTT_TLS_CA)
    subscribed = queue.Queue()
    cloud.on_message = lambda c, u, msg: inbox.put((msg.topic, msg.payload))
    cloud.on_subscribe = lambda *a: subscribed.put(True)
    cloud.connect(config.MQTT_HOST, config.MQTT_PORT)
    cloud.loop_start()
    cloud.subscribe(f"{base}/#", qos=1)
    subscribed.get(timeout=5)

    def collect(seconds=2.0):
        out = {}
        end = time.time() + seconds
        while time.time() < end:
            try:
                topic, payload = inbox.get(timeout=0.1)
            except queue.Empty:
                continue
            out.setdefault(topic.rsplit("/", 1)[-1], []).append(payload)
        return out

    try:
        m.connect()
        time.sleep(1.5)  
        check("connect()", True)
    except Exception as e:  
        check("connect()", False, repr(e))
        return

    def safe(name, fn, *a):
        try:
            return True, fn(*a)
        except Exception as e:  
            check(name, False, f"{type(e).__name__}: {e}")
            return False, None

    #status
    ok, _ = safe("publish_status runs", m.publish_status, "DRIVE", 1, 88)
    got = collect()
    ok = "status" in got
    check("publish_status arrives on .../status", ok)
    if ok:
        d = json.loads(got["status"][0])
        check("status has ts, state, checkpoint, battery",
              {"ts", "state", "checkpoint", "battery"} <= d.keys(), str(d))

    #event with image, not a person
    ok, eid = safe("publish_event runs", m.publish_event, 2, "objekt", 0.93, fake_frame())
    check("publish_event returns an event_id string", isinstance(eid, str) and len(eid) > 0)
    got = collect()
    ok = "event" in got
    check("event arrives on .../event", ok)
    if ok:
        d = json.loads(got["event"][0])
        check("event has ts, event_id, checkpoint, class, confidence, image_id",
              {"ts", "event_id", "checkpoint", "class", "confidence", "image_id"} <= d.keys(), str(d))
        check("event_id in message matches the returned one", d.get("event_id") == eid)
    ok = "image" in got
    check("image arrives on .../image", ok)
    if ok:
        d = json.loads(got["image"][0])
        try:
            import cv2
            jpg = base64.b64decode(d["jpeg_base64"])
            img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            check("image is a valid JPEG of the configured size",
                  img is not None and (img.shape[1], img.shape[0]) == tuple(config.IMAGE_SIZE),
                  f"got {None if img is None else img.shape}, {len(jpg)} bytes")
        except Exception as e:  # noqa: BLE001
            check("image is a valid JPEG of the configured size", False, repr(e))
        check("image event_id matches the event", d.get("event_id") == eid)
    check("no alarm for 'objekt'", "alarm" not in got)

    #person -> alarm
    safe("publish_event runs for 'person'", m.publish_event, 3, "person", 0.88, fake_frame())
    got = collect()
    check("alarm arrives on .../alarm for 'person'", "alarm" in got)

    #commands
    calls = []
    m.on_command(calls.append)
    time.sleep(0.3)

    def send(payload, raw=False):
        cloud.publish(f"{base}/cmd", payload if raw else json.dumps(payload), qos=1)
        time.sleep(1.0)

    nonce = uuid.uuid4().hex
    send({"ts": time.time(), "nonce": nonce, "cmd": "stop"})
    check("valid command reaches the callback", calls == ["stop"], f"callback got {calls}")
    calls.clear()
    send({"ts": time.time(), "nonce": nonce, "cmd": "stop"})
    check("replayed nonce is rejected", calls == [], f"callback got {calls}")
    send({"ts": time.time() - 3600, "nonce": uuid.uuid4().hex, "cmd": "start"})
    check("command older than CMD_MAX_AGE_S is rejected", calls == [], f"callback got {calls}")
    send({"ts": time.time(), "nonce": uuid.uuid4().hex, "cmd": "self-destruct"})
    check("unknown command is rejected", calls == [], f"callback got {calls}")
    send(b"not json at all", raw=True)
    check("malformed message is rejected without crashing", calls == [], f"callback got {calls}")
    send({"ts": time.time(), "nonce": uuid.uuid4().hex, "cmd": "return"})
    check("still works after bad messages", calls == ["return"], f"callback got {calls}")

    m.disconnect()
    cloud.loop_stop()
    cloud.disconnect()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stub", action="store_true")
    ap.add_argument("--mqtt", action="store_true")
    ap.add_argument("--listen-user")
    ap.add_argument("--listen-pass")
    args = ap.parse_args()
    if not (args.stub or args.mqtt):
        ap.error("choose --stub and/or --mqtt")
    if args.stub:
        test_stubs()
    if args.mqtt:
        test_mqtt(args.listen_user, args.listen_pass)
    passed = sum(results)
    print(f"\n{passed}/{len(results)} passed" + ("" if passed == len(results) else "  <- fix before pushing"))
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
