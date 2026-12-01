"""Unit-tests af ingest: validering og lagring. Kræver ingen broker.
Kør: pytest tests/unit -v
"""
import json
import time

import pytest

import ingest
import storage
import validate
from helpers import b64, tiny_jpeg


def real_robot_jpeg():
    """Laver billedet på præcis samme måde som robot_mqtt._encode_image."""
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    img = np.full((480, 640, 3), 120, np.uint8)
    small = cv2.resize(img, (320, 240), interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return jpg.tobytes()


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "IMAGE_DIR", str(tmp_path / "images"))
    return storage.connect(str(tmp_path / "t.db"))


def event_msg(**kw):
    d = {"ts": time.time(), "event_id": "a1b2c3d4e5f6", "checkpoint": 2,
         "class": "objekt", "confidence": 0.93, "image_id": "a1b2c3d4e5f6"}
    d.update(kw)
    return json.dumps(d).encode()


# ---------- topics ----------
@pytest.mark.parametrize("topic", ["patrol/robot1/status", "patrol/robot1/cmd"])
def test_valid_topics(topic):
    assert validate.parse_topic(topic)[0] == "robot1"


@pytest.mark.parametrize("topic", ["patrol/robot1/other", "patrol/../status",
                                   "patrol/robot1/status/extra", "building/floor1/room101/co2"])
def test_invalid_topics(topic):
    with pytest.raises(validate.Invalid):
        validate.parse_topic(topic)


# ---------- kontrakten fra robot_mqtt.py ----------
def test_status_from_robot():
    d = validate.status(json.dumps({"ts": time.time(), "state": "DRIVE",
                                    "checkpoint": 1, "battery": None}).encode())
    assert d["state"] == "DRIVE" and d["battery"] is None


def test_event_from_robot():
    assert validate.event(event_msg())["class"] == "objekt"


def test_image_from_robot_is_decoded():
    jpg = real_robot_jpeg()
    d = validate.image(json.dumps({"event_id": "a1b2c3d4e5f6", "jpeg_base64": b64(jpg)}).encode())
    assert (d["width"], d["height"]) == (320, 240)
    assert d["jpeg"] == jpg


def test_cmd_format_matches_robot():
    d = validate.cmd(json.dumps({"ts": time.time(), "nonce": "ab" * 16, "cmd": "stop"}).encode())
    assert d["cmd"] == "stop"


# ---------- ondsindede / ødelagte beskeder ----------
@pytest.mark.parametrize("payload", [
    b"not json",
    b"[1,2,3]",
    event_msg(event_id="../../etc/passwd"),
    event_msg(confidence=7),
    event_msg(confidence="0.9"),
    event_msg(**{"class": "<script>alert(1)</script>"}),
    event_msg(ts=float("nan")),
    event_msg(ts="nu"),
    event_msg(checkpoint=True),
])
def test_bad_events_rejected(payload):
    with pytest.raises(validate.Invalid):
        validate.event(payload)


@pytest.mark.parametrize("b64data", [
    "ikke base64!!",
    b64(b"GIF89a....."),                     # ikke JPEG
    b64(tiny_jpeg(5000, 5000)),              # urealistisk stor
    b64(b"\xff\xd8\xff" + b"\x00" * 300_000 + b"\xff\xd9"),   # for mange bytes
])
def test_bad_images_rejected(b64data):
    with pytest.raises(validate.Invalid):
        validate.image(json.dumps({"event_id": "a1b2c3d4e5f6", "jpeg_base64": b64data}).encode())


def test_unknown_command_rejected():
    with pytest.raises(validate.Invalid):
        validate.cmd(json.dumps({"ts": 1, "nonce": "ab" * 16, "cmd": "self-destruct"}).encode())


def test_oversized_payload_rejected():
    with pytest.raises(validate.Invalid):
        validate.status(b"{" + b" " * (validate.MAX_PAYLOAD + 1) + b"}")


# ---------- hele vejen ind i databasen ----------
def test_handle_saves_event_image_alarm(db, tmp_path):
    eid = "a1b2c3d4e5f6"
    assert ingest.handle(db, "patrol/robot1/event", event_msg(**{"class": "person"}))
    assert ingest.handle(db, "patrol/robot1/image",
                         json.dumps({"event_id": eid, "jpeg_base64": b64(tiny_jpeg())}).encode())
    assert ingest.handle(db, "patrol/robot1/alarm",
                         json.dumps({"ts": time.time(), "event_id": eid, "checkpoint": 2,
                                     "class": "person"}).encode())
    assert db.execute("SELECT class FROM events").fetchone()[0] == "person"
    assert db.execute("SELECT COUNT(*) FROM alarms").fetchone()[0] == 1
    assert (tmp_path / "images" / f"{eid}.jpg").read_bytes() == tiny_jpeg()


def test_duplicate_qos1_delivery_is_stored_once(db):
    ingest.handle(db, "patrol/robot1/event", event_msg())
    ingest.handle(db, "patrol/robot1/event", event_msg())
    assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


def test_bad_message_does_not_crash_and_is_counted(db):
    before = sum(ingest.rejected.values())
    assert ingest.handle(db, "patrol/robot1/event", b"\x00\xff garbage") is False
    assert sum(ingest.rejected.values()) == before + 1


def test_command_not_from_dashboard_is_flagged(db):
    ingest.handle(db, "patrol/robot1/cmd",
                  json.dumps({"ts": time.time(), "nonce": "cd" * 16, "cmd": "stop"}).encode())
    row = db.execute("SELECT issued_by, seen_on_broker FROM commands").fetchone()
    assert row["issued_by"] is None and row["seen_on_broker"] is not None


def test_metrics_output(db):
    ingest.handle(db, "patrol/robot1/status",
                  json.dumps({"ts": time.time(), "state": "DRIVE", "checkpoint": 1, "battery": 80}).encode())
    text = ingest.metrics_text()
    assert 'patrol_messages_total{robot="robot1",topic="status"}' in text
    assert "patrol_seconds_since_status" in text
