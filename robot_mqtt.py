
import base64
import json
import threading
import time
import uuid

import cv2
import paho.mqtt.client as paho

import config

_client = None
_callback = None
_seen_nonces = {}         
_lock = threading.Lock()

VALID_COMMANDS = {"start", "stop", "return"}


def _topic(name):
    return f"patrol/{config.ROBOT_ID}/{name}"


def _publish(name, payload, qos):
    if _client is None:
        raise RuntimeError("call connect() first")
    info = _client.publish(_topic(name), json.dumps(payload), qos=qos)
    return info.rc == paho.MQTT_ERR_SUCCESS


def _encode_image(image_bgr):
    small = cv2.resize(image_bgr, config.IMAGE_SIZE, interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, config.JPEG_QUALITY])
    if not ok:
        raise ValueError("could not encode image")
    return base64.b64encode(jpeg.tobytes()).decode("ascii")


#connection
def _on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"[mqtt] connect failed: {reason_code}")
        return
    print(f"[mqtt] connected to {config.MQTT_HOST}:{config.MQTT_PORT}")
    client.subscribe(_topic("cmd"), qos=1)


def _on_message(client, userdata, msg):
    _handle_command(msg.payload)


def connect():
    """Connect to the broker and start the network loop in the background."""
    global _client
    _client = paho.Client(paho.CallbackAPIVersion.VERSION2,
                          client_id=f"{config.ROBOT_ID}-{uuid.uuid4().hex[:6]}")
    if config.MQTT_USERNAME:
        _client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
    if config.MQTT_TLS_CA:
        _client.tls_set(ca_certs=config.MQTT_TLS_CA)
    _client.on_connect = _on_connect
    _client.on_message = _on_message
    _client.reconnect_delay_set(min_delay=1, max_delay=30)
    _client.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
    _client.loop_start()


def disconnect():
    if _client is not None:
        _client.loop_stop()
        _client.disconnect()


#publishing
def publish_status(state, checkpoint, battery=None):
    """Heartbeat. QoS 0: losing one is fine, the next arrives shortly."""
    return _publish("status", {"ts": time.time(), "state": state,
                               "checkpoint": checkpoint, "battery": battery}, qos=0)


def publish_event(checkpoint, cls, confidence, image=None):
    """A finding at a checkpoint. QoS 1: it must arrive. Returns the event_id."""
    event_id = uuid.uuid4().hex[:12]
    ts = time.time()
    _publish("event", {"ts": ts, "event_id": event_id, "checkpoint": checkpoint,
                       "class": cls, "confidence": round(float(confidence), 3),
                       "image_id": event_id if image is not None else None}, qos=1)
    if image is not None:
        _publish("image", {"event_id": event_id, "jpeg_base64": _encode_image(image)}, qos=1)
    if cls == "person":
        _publish("alarm", {"ts": ts, "event_id": event_id, "checkpoint": checkpoint,
                           "class": cls}, qos=1)
    return event_id


#commands
def on_command(callback):
    """Register callback(cmd) for valid commands: "start", "stop" or "return"."""
    global _callback
    _callback = callback


def _is_valid(msg):
    """Reject malformed, unknown, too old or replayed commands."""
    try:
        ts = float(msg["ts"])
        nonce = str(msg["nonce"])
        cmd = msg["cmd"]
    except (KeyError, TypeError, ValueError):
        return False, "malformed"
    if cmd not in VALID_COMMANDS:
        return False, f"unknown command {cmd!r}"
    now = time.time()
    if abs(now - ts) > config.CMD_MAX_AGE_S:
        return False, "too old (or clock skew)"
    with _lock:
        for n, seen in list(_seen_nonces.items()):
            if now - seen > config.CMD_MAX_AGE_S * 2:
                del _seen_nonces[n]
        if nonce in _seen_nonces:
            return False, "replayed nonce"
        _seen_nonces[nonce] = now
    return True, cmd


def _handle_command(raw):
    try:
        msg = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        print("[mqtt] rejected command: not JSON")
        return
    ok, result = _is_valid(msg)
    if not ok:
        print(f"[mqtt] rejected command: {result}")
        return
    print(f"[mqtt] command: {result}")
    if _callback:
        _callback(result)
