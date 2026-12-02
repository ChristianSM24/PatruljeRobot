"""Sikkerhedstest af Mosquitto i Azure: TLS, login og ACL.
Samme idé som testene i opgave 5 (rigtigt/forkert login, sensor skriver til
forkert topic, monitor læser noget den ikke må), bare automatiseret med pytest.

Kør fra egen laptop (ikke fra VM'en, så vi tester gennem NSG'en):
    pip install pytest paho-mqtt
    export BROKER=patrulje-gruppe7.northeurope.cloudapp.azure.com
    export BROKER_IP=20.1.2.3
    export CA=./ca.crt
    export ROBOT1_PW=... OPERATOR_PW=... INGEST_PW=...
    pytest tests/security -v
"""
import json
import os
import queue
import socket
import ssl
import time
import uuid

import paho.mqtt.client as paho
import pytest

HOST = os.environ.get("BROKER", "localhost")
IP = os.environ.get("BROKER_IP", HOST)
CA = os.environ.get("CA", "ca.crt")
PW = {"robot1": os.environ.get("ROBOT1_PW"), "operator": os.environ.get("OPERATOR_PW"),
      "ingest": os.environ.get("INGEST_PW")}
BASE = "patrol/robot1"

pytestmark = pytest.mark.skipif(not all(PW.values()), reason="sæt ROBOT1_PW, OPERATOR_PW og INGEST_PW")


def client(user, password=None, tls=True, port=8883, ca=CA):
    """Forbinder og returnerer (client, connack-reason, inbox)."""
    c = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=f"sec-{user}-{uuid.uuid4().hex[:6]}")
    if user:
        c.username_pw_set(user, PW.get(user) if password is None else password)
    if tls:
        c.tls_set(ca_certs=ca)
    result, inbox, subacks = queue.Queue(), queue.Queue(), queue.Queue()
    c.on_connect = lambda cl, u, f, rc, p: result.put(rc)
    c.on_message = lambda cl, u, m: inbox.put((m.topic, m.payload))
    c.on_subscribe = lambda cl, u, mid, rcs, p: subacks.put(rcs)
    c.connect(HOST, port, keepalive=10)
    c.loop_start()
    rc = result.get(timeout=10)
    c.subacks = subacks
    return c, rc, inbox


def stop(*clients):
    for c in clients:
        c.loop_stop()
        c.disconnect()


def subscribe(c, topic):
    c.subscribe(topic, qos=1)
    return c.subacks.get(timeout=5)[0]


def got_message(inbox, seconds=2):
    try:
        return inbox.get(timeout=seconds)
    except queue.Empty:
        return None


# ---------- Netværk / porte ----------
def test_plain_mqtt_port_1883_closed():
    s = socket.socket()
    s.settimeout(3)
    assert s.connect_ex((IP, 1883)) != 0, "port 1883 må ikke være åben"
    s.close()


def test_mqtt_without_tls_on_8883_fails():
    with pytest.raises(Exception):
        c, rc, _ = client("robot1", tls=False)
        assert rc.is_failure
        stop(c)


# ---------- TLS ----------
def test_tls_version_and_certificate():
    ctx = ssl.create_default_context(cafile=CA)
    with socket.create_connection((HOST, 8883), timeout=5) as raw:
        with ctx.wrap_socket(raw, server_hostname=HOST) as tls:
            assert tls.version() in ("TLSv1.2", "TLSv1.3")
            cert = tls.getpeercert()
            names = [v for k, v in cert["subjectAltName"] if k == "DNS"]
            assert HOST in names


def test_tls_1_1_rejected():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(CA)
    try:
        ctx.minimum_version = ssl.TLSVersion.TLSv1
        ctx.maximum_version = ssl.TLSVersion.TLSv1_1
    except ValueError:
        pytest.skip("lokal OpenSSL kan ikke engang tale TLS 1.1")
    with socket.create_connection((HOST, 8883), timeout=5) as raw:
        with pytest.raises(ssl.SSLError):
            ctx.wrap_socket(raw, server_hostname=HOST)


def test_wrong_ca_is_rejected_by_client(tmp_path):
    """Hvis nogen udgiver sig for at være brokeren (MITM), passer certifikatet
    ikke med vores ca.crt. Her bruger vi systemets CA'er i stedet, og så skal
    forbindelsen fejle."""
    with pytest.raises(ssl.SSLError):
        ctx = ssl.create_default_context()      # offentlige CA'er, ikke vores
        with socket.create_connection((HOST, 8883), timeout=5) as raw:
            ctx.wrap_socket(raw, server_hostname=HOST)


# ---------- Authentication ----------
def test_correct_login_accepted():
    c, rc, _ = client("robot1")
    assert not rc.is_failure
    stop(c)


def test_wrong_password_rejected():
    c, rc, _ = client("robot1", password="forkert-password")
    assert rc.is_failure
    stop(c)


def test_anonymous_rejected():
    c, rc, _ = client(None)
    assert rc.is_failure
    stop(c)


def test_unknown_user_rejected():
    c, rc, _ = client("hacker", password="x")
    assert rc.is_failure
    stop(c)


# ---------- Authorization (ACL) ----------
def test_robot_publishes_event_operator_and_ingest_receive():
    op, _, op_in = client("operator")
    ing, _, ing_in = client("ingest")
    assert not subscribe(op, f"{BASE}/event").is_failure
    assert not subscribe(ing, f"{BASE}/event").is_failure
    rob, _, _ = client("robot1")
    rob.publish(f"{BASE}/event", json.dumps({"test": True}), qos=1).wait_for_publish(5)
    assert got_message(op_in) is not None
    assert got_message(ing_in) is not None
    stop(op, ing, rob)


def test_operator_sends_cmd_robot_receives():
    rob, _, rob_in = client("robot1")
    assert not subscribe(rob, f"{BASE}/cmd").is_failure
    op, _, _ = client("operator")
    op.publish(f"{BASE}/cmd", json.dumps({"ts": time.time(), "nonce": uuid.uuid4().hex, "cmd": "stop"}),
               qos=1).wait_for_publish(5)
    assert got_message(rob_in) is not None
    stop(rob, op)


def test_robot_cannot_send_commands_to_itself():
    listener, _, inbox = client("ingest")
    subscribe(listener, f"{BASE}/cmd")
    rob, _, _ = client("robot1")
    rob.publish(f"{BASE}/cmd", "{}", qos=1)
    assert got_message(inbox) is None, "robot1 må ikke kunne skrive på cmd"
    stop(listener, rob)


# Mosquitto 2 svarer "Granted" på en subscription, selv om ACL'en ikke giver
# læseadgang. ACL'en tjekkes i stedet for HVER besked, der skal leveres. Derfor
# tester vi ikke SUBACK, men om der faktisk kommer data igennem. En kontrol-
# lytter (operator) beviser, at beskeden rent faktisk blev sendt.

def test_robot_cannot_read_events():
    spy, _, spy_in = client("robot1")
    subscribe(spy, f"{BASE}/event")
    ctrl, _, ctrl_in = client("operator")
    subscribe(ctrl, f"{BASE}/event")
    pub, _, _ = client("robot1")
    pub.publish(f"{BASE}/event", json.dumps({"test": "acl"}), qos=1).wait_for_publish(5)
    assert got_message(ctrl_in) is not None, "kontrol: beskeden blev ikke sendt"
    assert got_message(spy_in, 1) is None, "robot1 må ikke kunne læse events"
    stop(spy, ctrl, pub)


def test_robot_cannot_read_everything_with_wildcard():
    spy, _, spy_in = client("robot1")
    subscribe(spy, "#")
    ctrl, _, ctrl_in = client("operator")
    subscribe(ctrl, f"{BASE}/status")
    pub, _, _ = client("robot1")
    pub.publish(f"{BASE}/status", json.dumps({"state": "ACLTEST"}), qos=1).wait_for_publish(5)
    assert got_message(ctrl_in) is not None, "kontrol: beskeden blev ikke sendt"
    assert got_message(spy_in, 1) is None, "robot1 må ikke kunne læse status via #"
    stop(spy, ctrl, pub)


def test_operator_cannot_fake_robot_status():
    listener, _, inbox = client("ingest")
    subscribe(listener, f"{BASE}/status")
    op, _, _ = client("operator")
    op.publish(f"{BASE}/status", json.dumps({"state": "FAKE"}), qos=1)
    assert got_message(inbox) is None, "operator må ikke kunne forfalske status"
    stop(listener, op)


def test_ingest_cannot_publish_anything():
    listener, _, inbox = client("operator")
    subscribe(listener, f"{BASE}/#")
    ing, _, _ = client("ingest")
    for t in ("status", "event", "alarm", "cmd"):
        ing.publish(f"{BASE}/{t}", "{}", qos=1)
    assert got_message(inbox) is None, "ingest må kun læse"
    stop(listener, ing)


def test_nobody_can_read_sys_topics():
    """Brokeren lægger driftsinfo i $SYS (versionsnummer, antal klienter m.m.).
    Det skal ingen af vores brugere kunne læse. $SYS-beskederne er retained,
    så de ville komme med det samme, hvis læsning var tilladt."""
    for user in ("robot1", "operator", "ingest"):
        c, _, inbox = client(user)
        subscribe(c, "$SYS/#")
        assert got_message(inbox, 3) is None, f"{user} må ikke kunne læse $SYS"
        stop(c)


def test_nobody_can_use_other_robot_topics():
    listener, _, inbox = client("operator")
    subscribe(listener, "patrol/robot2/#")
    rob, _, _ = client("robot1")
    rob.publish("patrol/robot2/status", json.dumps({"state": "FAKE"}), qos=1)
    assert got_message(inbox) is None, "robot1 må ikke kunne skrive som robot2"
    stop(listener, rob)


def test_oversized_message_dropped():
    listener, _, inbox = client("operator")
    subscribe(listener, f"{BASE}/image")
    rob, _, _ = client("robot1")
    rob.publish(f"{BASE}/image", b"x" * 400_000, qos=0)    # over max_packet_size
    time.sleep(1)
    assert got_message(inbox) is None
    stop(listener)
