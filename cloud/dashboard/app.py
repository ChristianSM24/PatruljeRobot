"""Dashboard til patruljerobotten.

Kun brugere der er oprettet med manage_users.py kan logge ind.
Roller:
  viewer   - kan se status, fund, billeder og alarmer
  operator - kan også sende start/stop/return og kvittere for alarmer
"""
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from datetime import timedelta
from functools import wraps

from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash

import storage
import users as userstore

ID_RE = re.compile(r"^[0-9a-f]{6,32}$")
COMMANDS = {"start", "stop", "return"}
ONLINE_AFTER_S = 10          # robotten sender status hvert 2. sekund
MAX_FAILS = 5                # login-forsøg ...
FAIL_WINDOW_S = 15 * 60      # ... inden for 15 minutter, derefter spærret
SESSION_MAX_S = 8 * 3600     # man skal logge ind igen efter 8 timer uanset hvad


def read_secret(env_file, env_plain, default=None):
    path = os.environ.get(env_file)
    if path and os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    return os.environ.get(env_plain, default)


def create_app(publisher=None, testing=False):
    app = Flask(__name__)
    secret = read_secret("SECRET_KEY_FILE", "SECRET_KEY")
    if not secret:
        if not testing:
            raise SystemExit("SECRET_KEY mangler")
        secret = secrets.token_hex(32)
    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_NAME="__Host-patrulje",
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),   # logges ud efter 30 min inaktivitet
        MAX_CONTENT_LENGTH=16 * 1024,
        DB_PATH=os.environ.get("DB_PATH", "/data/patrol.db"),
        IMAGE_DIR=os.environ.get("IMAGE_DIR", "/data/images"),
        USERS_FILE=os.environ.get("USERS_FILE", "/data/users.json"),
        ROBOT_ID=os.environ.get("ROBOT_ID", "robot1"),
        TESTING=testing,
    )
    # Caddy står foran og sætter X-Forwarded-For. Uden ProxyFix ville alle
    # login-forsøg se ud til at komme fra Caddy, og spærringen ville ramme alle.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    if publisher is None:
        from mqtt_pub import Publisher
        publisher = Publisher.from_env()
    app.publisher = publisher
    app.failures = defaultdict(deque)       # nøgle -> tidspunkter for fejlede logins
    storage.connect(app.config["DB_PATH"]).close()   # opret tabeller hvis ingest ikke har gjort det

    # ---------- hjælpere ----------
    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"], timeout=10)
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def audit(action, ok, username=None, detail=""):
        with db() as conn:
            conn.execute("INSERT INTO audit(ts, username, source_ip, action, ok, detail) VALUES (?,?,?,?,?,?)",
                         (time.time(), username or session.get("user"), request.remote_addr,
                          action, int(ok), detail[:200]))

    def locked(key):
        q = app.failures[key]
        while q and time.time() - q[0] > FAIL_WINDOW_S:
            q.popleft()
        return len(q) >= MAX_FAILS

    def current_user():
        name = session.get("user")
        if not name:
            return None
        if time.time() - session.get("login_at", 0) > SESSION_MAX_S:
            session.clear()
            return None
        # Brugeren slås op hver gang, så en slettet bruger mister adgang med det samme
        u = userstore.load(app.config["USERS_FILE"]).get(name)
        if u is None:
            session.clear()
            return None
        return {"name": name, "role": u["role"]}

    def login_required(role=None):
        def deco(fn):
            @wraps(fn)
            def wrapper(*a, **kw):
                u = current_user()
                if u is None:
                    if request.path.startswith("/api/"):
                        return jsonify(error="login påkrævet"), 401
                    return redirect(url_for("login"))
                if role and u["role"] != role:
                    audit(f"forbidden:{request.path}", False, u["name"])
                    return jsonify(error="kræver rollen " + role), 403
                g.user = u
                return fn(*a, **kw)
            return wrapper
        return deco

    def check_csrf(token):
        expected = session.get("csrf", "")
        if not token or not expected or not hmac.compare_digest(token, expected):
            abort(400, "ugyldig CSRF-token")

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self'; script-src 'self'; style-src 'self'; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/") or request.path.startswith("/image/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- login ----------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "GET":
            session.setdefault("csrf", secrets.token_urlsafe(32))
            return render_template("login.html", csrf=session["csrf"], error=None)

        check_csrf(request.form.get("csrf"))
        username = request.form.get("username", "")[:64]
        password = request.form.get("password", "")[:256]
        ip = request.remote_addr
        if locked(("ip", ip)) or locked(("user", username)):
            audit("login", False, username, "spærret pga. for mange forsøg")
            return render_template("login.html", csrf=session["csrf"],
                                   error="For mange forsøg. Prøv igen om 15 minutter."), 429

        u = userstore.load(app.config["USERS_FILE"]).get(username)
        # check_password_hash køres også når brugeren ikke findes, så svartiden
        # ikke afslører hvilke brugernavne der eksisterer
        ok = check_password_hash(u["hash"] if u else userstore.DUMMY_HASH, password) and u is not None
        if not ok:
            app.failures[("ip", ip)].append(time.time())
            app.failures[("user", username)].append(time.time())
            audit("login", False, username)
            return render_template("login.html", csrf=session["csrf"],
                                   error="Forkert brugernavn eller password."), 401

        app.failures.pop(("user", username), None)
        session.clear()                      # ny session efter login (mod session fixation)
        session.permanent = True
        session.update(user=username, login_at=time.time(), csrf=secrets.token_urlsafe(32))
        audit("login", True, username)
        return redirect(url_for("index"))

    @app.post("/logout")
    def logout():
        check_csrf(request.form.get("csrf"))
        if session.get("user"):
            audit("logout", True)
        session.clear()
        return redirect(url_for("login"))

    # ---------- sider ----------
    @app.get("/")
    @login_required()
    def index():
        return render_template("index.html", user=g.user, csrf=session["csrf"],
                               robot=app.config["ROBOT_ID"])

    @app.get("/healthz")
    def healthz():
        return jsonify(ok=True, mqtt=app.publisher.connected())

    # ---------- API ----------
    @app.get("/api/state")
    @login_required()
    def api_state():
        robot = app.config["ROBOT_ID"]
        c = db()
        st = c.execute("SELECT * FROM status WHERE robot=? ORDER BY received DESC LIMIT 1", (robot,)).fetchone()
        events = c.execute("""SELECT e.*, i.event_id IS NOT NULL AS has_image FROM events e
                              LEFT JOIN images i ON i.event_id = e.event_id
                              WHERE e.robot=? ORDER BY e.received DESC LIMIT 50""", (robot,)).fetchall()
        alarms = c.execute("""SELECT a.*, i.event_id IS NOT NULL AS has_image FROM alarms a
                              LEFT JOIN images i ON i.event_id = a.event_id
                              WHERE a.robot=? AND a.ack_at IS NULL ORDER BY a.received DESC LIMIT 20""",
                           (robot,)).fetchall()
        cmds = c.execute("SELECT ts, cmd, issued_by, seen_on_broker FROM commands WHERE robot=?"
                         " ORDER BY ts DESC LIMIT 10", (robot,)).fetchall()
        now = time.time()
        return jsonify(
            now=now,
            robot=robot,
            online=bool(st and now - st["received"] < ONLINE_AFTER_S),
            status=dict(st) if st else None,
            events=[dict(r) for r in events],
            alarms=[dict(r) for r in alarms],
            commands=[dict(r) for r in cmds],
            broker_connected=app.publisher.connected(),
        )

    @app.post("/api/cmd")
    @login_required(role="operator")
    def api_cmd():
        check_csrf(request.headers.get("X-CSRF-Token"))
        body = request.get_json(silent=True) or {}
        cmd = body.get("cmd")
        if cmd not in COMMANDS:
            return jsonify(error="ukendt kommando"), 400
        # Formatet robotten forventer (robot_mqtt._is_valid): ts + nonce + cmd
        msg = {"ts": time.time(), "nonce": uuid.uuid4().hex, "cmd": cmd}
        with db() as conn:
            conn.execute("INSERT INTO commands(robot, ts, nonce, cmd, issued_by, source_ip) VALUES (?,?,?,?,?,?)",
                         (app.config["ROBOT_ID"], msg["ts"], msg["nonce"], cmd, g.user["name"],
                          request.remote_addr))
        ok = app.publisher.publish(f"patrol/{app.config['ROBOT_ID']}/cmd", json.dumps(msg))
        audit(f"cmd:{cmd}", ok, detail=msg["nonce"])
        if not ok:
            return jsonify(error="kunne ikke sende til brokeren"), 502
        return jsonify(ok=True, nonce=msg["nonce"])

    @app.post("/api/alarms/<event_id>/ack")
    @login_required(role="operator")
    def api_ack(event_id):
        check_csrf(request.headers.get("X-CSRF-Token"))
        if not ID_RE.match(event_id):
            abort(404)
        with db() as conn:
            cur = conn.execute("UPDATE alarms SET ack_by=?, ack_at=? WHERE event_id=? AND ack_at IS NULL",
                               (g.user["name"], time.time(), event_id))
        if cur.rowcount == 0:
            abort(404)
        audit("ack_alarm", True, detail=event_id)
        return jsonify(ok=True)

    @app.get("/image/<event_id>")
    @login_required()
    def image(event_id):
        # Billedet blev dekodet fra base64 og tjekket af ingest. Her slår vi
        # kun op i databasen, så man ikke kan hente vilkårlige filer.
        if not ID_RE.match(event_id):
            abort(404)
        row = db().execute("SELECT filename FROM images WHERE event_id=?", (event_id,)).fetchone()
        if row is None:
            abort(404)
        return send_from_directory(app.config["IMAGE_DIR"], row["filename"], mimetype="image/jpeg")

    return app


if __name__ == "__main__":   # kun til lokal udvikling
    create_app().run(host="127.0.0.1", port=8000)
