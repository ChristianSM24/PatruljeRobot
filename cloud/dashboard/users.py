"""Brugere til dashboardet gemt som JSON med hashede passwords (scrypt)."""
import json
import os
import tempfile

from werkzeug.security import generate_password_hash

ROLES = ("viewer", "operator")
MIN_LENGTH = 12
# Bruges når brugeren ikke findes, så login tager lige lang tid uanset hvad
DUMMY_HASH = generate_password_hash("dummy-password-ingen-bruger")

_cache = {"mtime": None, "path": None, "data": {}}


def load(path):
    try:
        mtime = os.path.getmtime(path)
    except FileNotFoundError:
        return {}
    if _cache["path"] != path or _cache["mtime"] != mtime:
        with open(path) as f:
            _cache.update(path=path, mtime=mtime, data=json.load(f))
    return _cache["data"]


def save(path, data):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def check_password_policy(pw, username):
    if len(pw) < MIN_LENGTH:
        return f"mindst {MIN_LENGTH} tegn"
    if username.lower() in pw.lower():
        return "må ikke indeholde brugernavnet"
    return None


def add(path, username, password, role):
    if role not in ROLES:
        raise ValueError(f"rolle skal være en af {ROLES}")
    problem = check_password_policy(password, username)
    if problem:
        raise ValueError("password: " + problem)
    data = dict(load(path))
    data[username] = {"hash": generate_password_hash(password), "role": role}
    save(path, data)


def remove(path, username):
    data = dict(load(path))
    data.pop(username, None)
    save(path, data)
