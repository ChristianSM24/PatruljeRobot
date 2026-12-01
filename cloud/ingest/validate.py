"""Tjek af alt der kommer ind fra MQTT, før det rører databasen eller disken.

Vi stoler ikke blindt på beskeder, heller ikke fra robot1. Hvis robottens
password blev lækket, kunne nogen sende hvad som helst. Derfor tjekkes
type, længde og format på hvert felt, og billeder skal være rigtige JPEG'er.
"""
import base64
import binascii
import json
import math
import re

MAX_PAYLOAD = 256 * 1024          # samme grænse som max_packet_size i mosquitto.conf
MAX_JPEG = 200 * 1024
MAX_W, MAX_H = 1280, 960          # robotten sender 320x240, alt meget større er mistænkeligt

TOPIC_RE = re.compile(r"^patrol/([a-z0-9_-]{1,32})/(status|event|image|alarm|cmd)$")
ID_RE = re.compile(r"^[0-9a-f]{6,32}$")          # event_id / nonce (uuid4 hex)
STATE_RE = re.compile(r"^[A-Z_]{1,20}$")
CLASS_RE = re.compile(r"^[\w æøåÆØÅ-]{1,32}$")
COMMANDS = {"start", "stop", "return"}


class Invalid(ValueError):
    pass


def parse_topic(topic):
    m = TOPIC_RE.match(topic)
    if not m:
        raise Invalid(f"ukendt topic {topic!r}")
    return m.group(1), m.group(2)


def _num(d, key, lo=None, hi=None, optional=False):
    v = d.get(key)
    if v is None and optional:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise Invalid(f"{key} skal være et tal")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise Invalid(f"{key} uden for interval")
    return float(v)


def _int(d, key, optional=False):
    v = d.get(key)
    if v is None and optional:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 1000:
        raise Invalid(f"{key} skal være et heltal 0-1000")
    return v


def _match(d, key, regex, optional=False):
    v = d.get(key)
    if v is None and optional:
        return None
    if not isinstance(v, str) or not regex.match(v):
        raise Invalid(f"{key} har forkert format")
    return v


def _load(payload):
    if len(payload) > MAX_PAYLOAD:
        raise Invalid("besked for stor")
    try:
        d = json.loads(payload)
    except (ValueError, UnicodeDecodeError):
        raise Invalid("ikke gyldig JSON")
    if not isinstance(d, dict):
        raise Invalid("JSON skal være et objekt")
    return d


def jpeg_size(data):
    """Find bredde og højde i en JPEG ved at læse SOF-markøren.
    Returnerer (w, h) eller kaster Invalid. Ingen eksterne biblioteker."""
    if not (data[:3] == b"\xff\xd8\xff" and data[-2:] == b"\xff\xd9"):
        raise Invalid("ikke en JPEG (mangler start/slut-markør)")
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise Invalid("ødelagt JPEG")
        marker = data[i + 1]
        if marker == 0xFF:          # fyld-byte
            i += 1
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > len(data):
                raise Invalid("ødelagt JPEG")
            h = int.from_bytes(data[i + 5:i + 7], "big")
            w = int.from_bytes(data[i + 7:i + 9], "big")
            return w, h
        i += 2 + length
    raise Invalid("ingen billedstørrelse fundet i JPEG")


def status(payload):
    d = _load(payload)
    return {"ts": _num(d, "ts", 0),
            "state": _match(d, "state", STATE_RE),
            "checkpoint": _int(d, "checkpoint", optional=True),
            "battery": _num(d, "battery", 0, 100, optional=True)}


def event(payload):
    d = _load(payload)
    return {"ts": _num(d, "ts", 0),
            "event_id": _match(d, "event_id", ID_RE),
            "checkpoint": _int(d, "checkpoint", optional=True),
            "class": _match(d, "class", CLASS_RE),
            "confidence": _num(d, "confidence", 0, 1),
            "image_id": _match(d, "image_id", ID_RE, optional=True)}


def alarm(payload):
    d = _load(payload)
    return {"ts": _num(d, "ts", 0),
            "event_id": _match(d, "event_id", ID_RE),
            "checkpoint": _int(d, "checkpoint", optional=True),
            "class": _match(d, "class", CLASS_RE)}


def image(payload):
    """Dekoder jpeg_base64 og tjekker at det er en rigtig JPEG i en fornuftig størrelse."""
    d = _load(payload)
    event_id = _match(d, "event_id", ID_RE)
    b64 = d.get("jpeg_base64")
    if not isinstance(b64, str):
        raise Invalid("jpeg_base64 mangler")
    try:
        jpg = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise Invalid("jpeg_base64 er ikke gyldig base64")
    if len(jpg) > MAX_JPEG:
        raise Invalid("billede for stort")
    w, h = jpeg_size(jpg)
    if not (0 < w <= MAX_W and 0 < h <= MAX_H):
        raise Invalid(f"billede har mærkelig størrelse {w}x{h}")
    return {"event_id": event_id, "jpeg": jpg, "width": w, "height": h}


def cmd(payload):
    d = _load(payload)
    c = d.get("cmd")
    if c not in COMMANDS:
        raise Invalid("ukendt kommando")
    return {"ts": _num(d, "ts", 0), "nonce": _match(d, "nonce", ID_RE), "cmd": c}


PARSERS = {"status": status, "event": event, "image": image, "alarm": alarm, "cmd": cmd}
