"""SQLite-database som ingest skriver i og dashboardet læser fra.

SQLite er valgt frem for MariaDB (som vi brugte i opgave 3), fordi der kun er
én robot og få brugere. Det sparer en container, RAM og en åben databaseport,
og der er ingen database-password at holde styr på. WAL-mode gør, at
dashboardet kan læse samtidig med at ingest skriver.
"""
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS status (
    id INTEGER PRIMARY KEY, robot TEXT, ts REAL, state TEXT,
    checkpoint INTEGER, battery REAL, received REAL);
CREATE INDEX IF NOT EXISTS ix_status_received ON status(robot, received);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY, robot TEXT, ts REAL, checkpoint INTEGER,
    class TEXT, confidence REAL, image_id TEXT, received REAL);
CREATE INDEX IF NOT EXISTS ix_events_received ON events(received);

CREATE TABLE IF NOT EXISTS images (
    event_id TEXT PRIMARY KEY, filename TEXT, size INTEGER,
    width INTEGER, height INTEGER, received REAL);

CREATE TABLE IF NOT EXISTS alarms (
    event_id TEXT PRIMARY KEY, robot TEXT, ts REAL, checkpoint INTEGER,
    class TEXT, received REAL, ack_by TEXT, ack_at REAL);

-- Kommandoer: dashboardet skriver hvem der sendte, ingest markerer når
-- kommandoen er set på brokeren. En kommando uden issued_by er sendt
-- udenom dashboardet, og det skal vi kunne se.
CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY, robot TEXT, ts REAL, nonce TEXT UNIQUE, cmd TEXT,
    issued_by TEXT, source_ip TEXT, seen_on_broker REAL);

-- Login-forsøg og andre sikkerhedshændelser fra dashboardet
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, ts REAL, username TEXT, source_ip TEXT,
    action TEXT, ok INTEGER, detail TEXT);
"""

STATUS_KEEP_S = 3 * 24 * 3600      # status-historik gemmes i 3 dage


def connect(path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    db = sqlite3.connect(path, timeout=10, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    return db


def save(db, image_dir, robot, kind, data):
    now = time.time()
    with db:
        if kind == "status":
            db.execute("INSERT INTO status(robot, ts, state, checkpoint, battery, received)"
                       " VALUES (?,?,?,?,?,?)",
                       (robot, data["ts"], data["state"], data["checkpoint"], data["battery"], now))
        elif kind == "event":
            # INSERT OR IGNORE: QoS 1 kan levere samme besked to gange
            db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?)",
                       (data["event_id"], robot, data["ts"], data["checkpoint"], data["class"],
                        data["confidence"], data["image_id"], now))
        elif kind == "alarm":
            db.execute("INSERT OR IGNORE INTO alarms(event_id, robot, ts, checkpoint, class, received)"
                       " VALUES (?,?,?,?,?,?)",
                       (data["event_id"], robot, data["ts"], data["checkpoint"], data["class"], now))
        elif kind == "image":
            # Filnavnet er event_id, som allerede er tjekket mod [0-9a-f]{6,32},
            # så ingen kan skrive "../../etc/passwd" som filnavn.
            os.makedirs(image_dir, exist_ok=True)
            name = f"{data['event_id']}.jpg"
            tmp = os.path.join(image_dir, name + ".tmp")
            with open(tmp, "wb") as f:
                f.write(data["jpeg"])
            os.replace(tmp, os.path.join(image_dir, name))
            db.execute("INSERT OR REPLACE INTO images VALUES (?,?,?,?,?,?)",
                       (data["event_id"], name, len(data["jpeg"]), data["width"], data["height"], now))
        elif kind == "cmd":
            cur = db.execute("UPDATE commands SET seen_on_broker=? WHERE nonce=?", (now, data["nonce"]))
            if cur.rowcount == 0:
                db.execute("INSERT OR IGNORE INTO commands(robot, ts, nonce, cmd, seen_on_broker)"
                           " VALUES (?,?,?,?,?)", (robot, data["ts"], data["nonce"], data["cmd"], now))


def prune(db):
    with db:
        db.execute("DELETE FROM status WHERE received < ?", (time.time() - STATUS_KEEP_S,))
