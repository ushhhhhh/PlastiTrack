"""Test helpers: real signed-in sessions for the readable test user ids
("riya_22", "dev_01", ...) that the API tests have always used.

Since Phase 2 every personal-data endpoint needs a signed-in student and
only serves that student's own records. ``PerUserClient`` keeps the older
tests readable: each request is sent by a separate test client that is
signed in as the user the request names (the ``user_id`` in the JSON body
or the query string). Requests that name nobody - or an id that cannot
have an account, such as a sample id - go out anonymously.

The accounts are created directly in the database (that is the
equivalent of a claimed nickname, whose PlastiTrack ID keeps its old
readable form) and then signed in through the real /api/auth/login, so
the server sees an ordinary session.
"""

import hashlib
from urllib.parse import parse_qs, urlsplit

from werkzeug.security import generate_password_hash

from backend import models
from backend.database import get_db

PASSWORD = "test-password-for-api-tests"
_HASH = generate_password_hash(PASSWORD)          # hashed once (scrypt)


def username_for(user_id):
    """A valid, stable username for any test user id."""
    return "u" + hashlib.sha1(user_id.encode()).hexdigest()[:20]


def make_account(app, user_id):
    """Create users + accounts rows for user_id (if missing)."""
    with app.app_context():
        db = get_db()
        db.execute("INSERT OR IGNORE INTO users (id, display_name, is_sample, "
                   "created_at) VALUES (?, NULL, 0, ?)",
                   (user_id, models.now_iso()))
        db.execute("INSERT OR IGNORE INTO accounts (user_id, username, "
                   "password_hash, created_at) VALUES (?, ?, ?, ?)",
                   (user_id, username_for(user_id), _HASH, models.now_iso()))
        db.commit()


def can_have_account(user_id):
    return (isinstance(user_id, str)
            and models.USER_ID_PATTERN.match(user_id) is not None
            and not models.is_sample_user_id(user_id)
            and user_id == user_id.strip())


def signed_in_client(app, user_id):
    make_account(app, user_id)
    client = app.test_client()
    r = client.post("/api/auth/login", json={
        "username": username_for(user_id), "password": PASSWORD})
    assert r.status_code == 200, r.get_json()
    return client


def named_user(path, kwargs):
    body = kwargs.get("json")
    if isinstance(body, dict) and "user_id" in body:
        return body["user_id"]
    query = parse_qs(urlsplit(path).query)
    return query.get("user_id", [None])[0]


class PerUserClient:
    """Drop-in for app.test_client(): each request is signed in as the
    user it names (see module docstring)."""

    def __init__(self, app):
        self.app = app
        self.anonymous = app.test_client()
        self.clients = {}

    def as_user(self, user_id):
        if user_id not in self.clients:
            self.clients[user_id] = signed_in_client(self.app, user_id)
        return self.clients[user_id]

    def _pick(self, path, kwargs):
        user_id = named_user(path, kwargs)
        return self.as_user(user_id) if can_have_account(user_id) \
            else self.anonymous

    def open(self, path, method="GET", **kwargs):
        return self._pick(path, kwargs).open(path, method=method, **kwargs)

    def get(self, path, **kwargs):
        return self._pick(path, kwargs).get(path, **kwargs)

    def post(self, path, **kwargs):
        return self._pick(path, kwargs).post(path, **kwargs)

    def put(self, path, **kwargs):
        return self._pick(path, kwargs).put(path, **kwargs)

    def delete(self, path, **kwargs):
        return self._pick(path, kwargs).delete(path, **kwargs)
