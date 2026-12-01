"""Unit-tests af dashboardets adgangskontrol. Bruger en falsk MQTT-forbindelse.
Kør: pytest tests/unit -v
"""
import json
import re
import time

import pytest

import storage
import users


class FakePublisher:
    def __init__(self):
        self.sent = []

    def connected(self):
        return True

    def publish(self, topic, payload):
        self.sent.append((topic, json.loads(payload)))
        return True


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "p.db"))
    monkeypatch.setenv("IMAGE_DIR", str(tmp_path / "img"))
    monkeypatch.setenv("USERS_FILE", str(tmp_path / "users.json"))
    users.add(str(tmp_path / "users.json"), "olga", "operator-pw-123456", "operator")
    users.add(str(tmp_path / "users.json"), "vera", "viewer-pw-1234567", "viewer")
    import app as appmod
    pub = FakePublisher()
    a = appmod.create_app(publisher=pub, testing=True)
    # __Host- cookies kræver HTTPS, så testklienten bruger https://
    c = a.test_client()
    c.environ_base["wsgi.url_scheme"] = "https"
    return a, c, pub, tmp_path


def csrf_of(client, path="/login"):
    html = client.get(path, base_url="https://localhost").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def login(client, user, pw):
    token = csrf_of(client)
    return client.post("/login", data={"username": user, "password": pw, "csrf": token},
                       base_url="https://localhost")


def api_csrf(client):
    html = client.get("/", base_url="https://localhost").get_data(as_text=True)
    return re.search(r'data-csrf="([^"]+)"', html).group(1)


# ---------- uden login ----------
def test_dashboard_requires_login(env):
    _, c, _, _ = env
    r = c.get("/", base_url="https://localhost")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


@pytest.mark.parametrize("path", ["/api/state", "/image/a1b2c3d4e5f6"])
def test_api_requires_login(env, path):
    _, c, _, _ = env
    assert c.get(path, base_url="https://localhost").status_code in (401, 302)


def test_cmd_requires_login(env):
    _, c, pub, _ = env
    r = c.post("/api/cmd", json={"cmd": "stop"}, base_url="https://localhost")
    assert r.status_code == 401 and pub.sent == []


# ---------- login ----------
def test_wrong_password(env):
    _, c, _, _ = env
    r = login(c, "olga", "forkert")
    assert r.status_code == 401
    assert "Forkert brugernavn eller password" in r.get_data(as_text=True)


def test_unknown_user_same_message(env):
    _, c, _, _ = env
    r = login(c, "findes-ikke", "hvad-som-helst")
    assert r.status_code == 401
    assert "Forkert brugernavn eller password" in r.get_data(as_text=True)


def test_login_without_csrf_rejected(env):
    _, c, _, _ = env
    r = c.post("/login", data={"username": "olga", "password": "operator-pw-123456"},
               base_url="https://localhost")
    assert r.status_code == 400


def test_bruteforce_lockout(env):
    _, c, _, _ = env
    for _ in range(5):
        login(c, "olga", "gæt")
    r = login(c, "olga", "operator-pw-123456")       # rigtigt password, men spærret
    assert r.status_code == 429


def test_correct_login(env):
    _, c, _, _ = env
    r = login(c, "olga", "operator-pw-123456")
    assert r.status_code == 302
    assert c.get("/api/state", base_url="https://localhost").status_code == 200


def test_session_cookie_flags(env):
    _, c, _, _ = env
    r = login(c, "olga", "operator-pw-123456")
    cookie = r.headers["Set-Cookie"]
    assert "__Host-patrulje" in cookie and "Secure" in cookie and "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie


def test_deleted_user_loses_access(env):
    _, c, _, tmp = env
    login(c, "vera", "viewer-pw-1234567")
    users.remove(str(tmp / "users.json"), "vera")
    time.sleep(0.01)
    assert c.get("/api/state", base_url="https://localhost").status_code == 401


# ---------- roller og kommandoer ----------
def test_viewer_cannot_send_commands(env):
    _, c, pub, _ = env
    login(c, "vera", "viewer-pw-1234567")
    token = api_csrf(c)
    r = c.post("/api/cmd", json={"cmd": "stop"}, headers={"X-CSRF-Token": token},
               base_url="https://localhost")
    assert r.status_code == 403 and pub.sent == []


def test_operator_cmd_without_csrf_rejected(env):
    _, c, pub, _ = env
    login(c, "olga", "operator-pw-123456")
    r = c.post("/api/cmd", json={"cmd": "stop"}, base_url="https://localhost")
    assert r.status_code == 400 and pub.sent == []


def test_operator_sends_command_in_robot_format(env):
    _, c, pub, tmp = env
    login(c, "olga", "operator-pw-123456")
    r = c.post("/api/cmd", json={"cmd": "stop"}, headers={"X-CSRF-Token": api_csrf(c)},
               base_url="https://localhost")
    assert r.status_code == 200
    topic, msg = pub.sent[0]
    assert topic == "patrol/robot1/cmd"
    assert set(msg) == {"ts", "nonce", "cmd"} and msg["cmd"] == "stop"
    assert abs(msg["ts"] - time.time()) < 5 and re.fullmatch(r"[0-9a-f]{32}", msg["nonce"])
    db = storage.connect(str(tmp / "p.db"))
    assert db.execute("SELECT issued_by FROM commands").fetchone()[0] == "olga"


def test_unknown_command_rejected(env):
    _, c, pub, _ = env
    login(c, "olga", "operator-pw-123456")
    r = c.post("/api/cmd", json={"cmd": "self-destruct"}, headers={"X-CSRF-Token": api_csrf(c)},
               base_url="https://localhost")
    assert r.status_code == 400 and pub.sent == []


# ---------- billeder ----------
def test_image_path_traversal_blocked(env):
    _, c, _, _ = env
    login(c, "vera", "viewer-pw-1234567")
    for bad in ["../users.json", "..%2Fusers.json", "a1b2c3d4e5f6.jpg", "zzzzzz"]:
        assert c.get(f"/image/{bad}", base_url="https://localhost").status_code == 404


def test_image_served_when_in_db(env):
    _, c, _, tmp = env
    from helpers import tiny_jpeg
    (tmp / "img").mkdir()
    (tmp / "img" / "a1b2c3d4e5f6.jpg").write_bytes(tiny_jpeg())
    db = storage.connect(str(tmp / "p.db"))
    with db:
        db.execute("INSERT INTO images VALUES ('a1b2c3d4e5f6','a1b2c3d4e5f6.jpg',10,320,240,?)", (time.time(),))
    login(c, "vera", "viewer-pw-1234567")
    r = c.get("/image/a1b2c3d4e5f6", base_url="https://localhost")
    assert r.status_code == 200 and r.mimetype == "image/jpeg"


# ---------- headers ----------
def test_security_headers(env):
    _, c, _, _ = env
    r = c.get("/login", base_url="https://localhost")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_password_policy():
    with pytest.raises(ValueError):
        users.add("/tmp/x-users.json", "kim", "kort", "viewer")
    with pytest.raises(ValueError):
        users.add("/tmp/x-users.json", "kim", "kim-er-den-bedste-123", "viewer")
