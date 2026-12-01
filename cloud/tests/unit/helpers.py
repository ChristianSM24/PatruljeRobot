import base64
import io
import struct


def tiny_jpeg(w=320, h=240):
    """En minimal byte-streng med JPEG-markører og en SOF0 med w x h.
    Nok til at teste validering uden at skulle have Pillow/OpenCV."""
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def b64(data):
    return base64.b64encode(data).decode()
