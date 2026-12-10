"""Phase 1 tests: student accounts, sign-in, sessions, password changes,
rate limiting, cross-site protection, legacy claim codes, the admin
commands, database migrations and the session secret key.

Each test uses its own temporary SQLite file.

Run from the project root:  python -m unittest discover -s backend/tests -t .
"""

import contextlib
import io
import os
import re
import shutil
import sqlite3
import tempfile
import time
import unittest
from datetime import timedelta
from unittest import mock

from backend import database, manage, migrations
from backend.app import create_app
from backend.database import get_db
from backend.services import auth_service, footprint_service

PASSWORD = "green-bottle-42"
COOKIE = "plastitrack_session"


def save_legacy_record(app, user_id):
    """One footprint for a nickname user created before accounts existed."""
    with app.app_context():
        footprint_service.save_calculation(get_db(), user_id, {"bottle": 7})


class AuthTestCase(unittest.TestCase):
    config = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "test.db")
        self.app = create_app(dict({"TESTING": True,
                                    "DATABASE": self.db_path}, **self.config))
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers ----------------------------------------------------------
    def register(self, username="riya", password=PASSWORD, client=None,
                 status=201, **extra):
        r = (client or self.client).post("/api/auth/register", json=dict(
            {"username": username, "password": password}, **extra))
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def login(self, username="riya", password=PASSWORD, client=None,
              status=200):
        r = (client or self.client).post("/api/auth/login", json={
            "username": username, "password": password})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def me(self, client=None):
        return (client or self.client).get("/api/auth/me").get_json()

    def new_client_with_cookie(self, value):
        other = self.app.test_client()
        other.set_cookie(COOKIE, value)
        return other

    def db(self):
        return sqlite3.connect(self.db_path)


class RegistrationTests(AuthTestCase):
    def test_register_creates_account_and_signs_in(self):
        body = self.register("Riya_22", display_name="Riya")
        user = body["user"]
        self.assertTrue(body["authenticated"])
        self.assertRegex(user["plastitrack_id"], r"^pt-[2-9a-hjkmnp-z]{6}$")
        self.assertEqual(user["username"], "Riya_22")
        self.assertEqual(user["display_name"], "Riya")
        me = self.me()
        self.assertTrue(me["authenticated"])
        self.assertEqual(me["user"], user)
        # The PlastiTrack ID is a normal users row (existing tables keep
        # working with it).
        conn = self.db()
        self.assertEqual(conn.execute(
            "SELECT is_sample FROM users WHERE id = ?",
            (user["plastitrack_id"],)).fetchone(), (0,))
        conn.close()

    def test_password_is_hashed_and_never_returned(self):
        body = self.register()
        self.assertNotIn(PASSWORD, str(body))
        self.assertNotIn("password", str(body).lower().replace(
            "'authenticated'", ""))
        conn = self.db()
        stored = conn.execute("SELECT password_hash FROM accounts").fetchone()
        conn.close()
        self.assertTrue(stored[0].startswith("scrypt:"), stored[0][:10])
        self.assertNotIn(PASSWORD, stored[0])

    def test_username_unique_case_insensitive(self):
        self.register("riya")
        other = self.app.test_client()
        r = self.register("RIYA", client=other, status=409)
        self.assertIn("already taken", r["error"])

    def test_validation(self):
        cases = [
            ({"password": PASSWORD}, "username"),
            ({"username": "ab", "password": PASSWORD}, "username"),
            ({"username": "has space", "password": PASSWORD}, "username"),
            ({"username": "_leading", "password": PASSWORD}, "username"),
            ({"username": "x" * 31, "password": PASSWORD}, "username"),
            ({"username": "sample_demo", "password": PASSWORD}, "username"),
            ({"username": "riya"}, "password"),
            ({"username": "riya", "password": "short1"}, "password"),
            ({"username": "riya", "password": "x" * 129}, "password"),
            ({"username": "riya", "password": "password123"}, "password"),
            ({"username": "riya", "password": "aaaaaaaaaa"}, "password"),
            ({"username": "riya_long", "password": "RIYA_LONG"}, "password"),
            ({"username": "riya", "password": PASSWORD,
              "display_name": "x" * 81}, "display_name"),
        ]
        for body, field in cases:
            with self.subTest(body=body):
                r = self.client.post("/api/auth/register", json=body)
                self.assertEqual(r.status_code, 400, r.get_json())
                self.assertIn(field, r.get_json().get("details", {}))
        self.assertEqual(self.client.post(
            "/api/auth/register", data="x").status_code, 400)
        conn = self.db()
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM accounts").fetchone()[0], 0)
        conn.close()

    def test_generated_ids_are_unique(self):
        ids = {self.register("student%d" % i,
                             client=self.app.test_client())["user"]
               ["plastitrack_id"] for i in range(6)}
        self.assertEqual(len(ids), 6)

    def test_generated_id_skips_existing_user_ids(self):
        with self.app.app_context():
            db = get_db()
            db.execute("INSERT INTO users (id, is_sample, created_at) "
                       "VALUES ('pt-222222', 0, 'x')")
            db.commit()
        ids = iter(["pt-222222", "pt-333333"])
        with mock.patch.object(auth_service, "_new_plastitrack_id",
                               side_effect=lambda: next(ids)):
            body = self.register()
        self.assertEqual(body["user"]["plastitrack_id"], "pt-333333")


class RegistrationRateLimitTests(AuthTestCase):
    config = {"AUTH_REGISTER_PER_IP": (3, 3600)}

    def test_register_rate_limited_per_ip(self):
        for i in range(3):
            self.register("student%d" % i, client=self.app.test_client())
        r = self.app.test_client().post("/api/auth/register", json={
            "username": "student9", "password": PASSWORD})
        self.assertEqual(r.status_code, 429)
        self.assertGreater(int(r.headers["Retry-After"]), 0)


class SignInTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.register()["user"]
        self.client.post("/api/auth/logout")

    def test_login_me_logout(self):
        self.assertFalse(self.me()["authenticated"])
        body = self.login("RIYA")                 # usernames ignore case
        self.assertEqual(body["user"], self.user)
        self.assertTrue(self.me()["authenticated"])
        r = self.client.post("/api/auth/logout")
        self.assertEqual(r.get_json(), {"authenticated": False})
        self.assertFalse(self.me()["authenticated"])
        # Signing out twice is harmless.
        self.assertEqual(self.client.post("/api/auth/logout").status_code,
                         200)

    def test_wrong_password_and_unknown_user_look_the_same(self):
        a = self.login("riya", "wrong-password-1", status=401)
        b = self.login("nobody_here", PASSWORD, status=401)
        self.assertEqual(a["error"], b["error"])
        self.assertEqual(a["error"], "Incorrect username or password.")
        self.assertFalse(self.me()["authenticated"])
        self.assertEqual(self.client.post("/api/auth/login", json={
            "username": "riya"}).status_code, 400)

    def test_login_rate_limited_per_username(self):
        for _ in range(5):
            self.login("riya", "wrong-password-1", status=401)
        # Even the correct password is refused while locked.
        r = self.client.post("/api/auth/login", json={
            "username": "riya", "password": PASSWORD})
        self.assertEqual(r.status_code, 429)
        self.assertIn("Too many", r.get_json()["error"])
        self.assertGreater(int(r.headers["Retry-After"]), 0)
        # Another student is not affected.
        self.register("dev", client=self.app.test_client())
        self.login("dev", client=self.app.test_client())

    def test_successful_login_clears_failures(self):
        for _ in range(4):
            self.login("riya", "wrong-password-1", status=401)
        self.login()
        for _ in range(4):
            self.login("riya", "wrong-password-1", status=401)
        self.login()

    def test_session_cookie_flags_and_no_store(self):
        r = self.client.post("/api/auth/login", json={
            "username": "riya", "password": PASSWORD})
        cookie = r.headers["Set-Cookie"]
        self.assertIn(COOKIE + "=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertIn("Expires=", cookie)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/api/auth/me")
                         .headers["Cache-Control"], "no-store")


class IpRateLimitTests(AuthTestCase):
    config = {"AUTH_LOGIN_FAILS_PER_IP": (4, 900)}

    def test_login_rate_limited_per_ip_across_usernames(self):
        for i in range(4):
            self.login("guess%d" % i, "wrong-password-1", status=401)
        r = self.client.post("/api/auth/login", json={
            "username": "guess9", "password": "wrong-password-1"})
        self.assertEqual(r.status_code, 429)


class SessionTests(AuthTestCase):
    def test_logout_kills_every_copy_of_the_cookie(self):
        self.register()
        stolen = self.client.get_cookie(COOKIE).value
        thief = self.new_client_with_cookie(stolen)
        self.assertTrue(self.me(thief)["authenticated"])
        self.client.post("/api/auth/logout")
        self.assertFalse(self.me(thief)["authenticated"])

    def test_tampered_or_forged_cookie_rejected(self):
        self.register()
        value = self.client.get_cookie(COOKIE).value
        forged = self.new_client_with_cookie(value[:-3] + "abc")
        self.assertFalse(self.me(forged)["authenticated"])
        # A cookie signed with another key is not accepted either.
        other_app = create_app({"TESTING": True, "SECRET_KEY": "k" * 40,
                                "DATABASE": self.db_path})
        with other_app.test_client() as c:
            c.post("/api/auth/login", json={"username": "riya",
                                            "password": PASSWORD})
            foreign = c.get_cookie(COOKIE).value
        self.assertFalse(self.me(
            self.new_client_with_cookie(foreign))["authenticated"])

    def test_session_expires(self):
        app = create_app({"TESTING": True, "DATABASE": self.db_path,
                          "PERMANENT_SESSION_LIFETIME": timedelta(seconds=1)})
        client = app.test_client()
        client.post("/api/auth/register", json={"username": "riya",
                                                "password": PASSWORD})
        value = client.get_cookie(COOKIE).value
        time.sleep(2.1)
        late = app.test_client()
        late.set_cookie(COOKIE, value)     # replayed after expiry
        self.assertFalse(late.get("/api/auth/me").get_json()
                         ["authenticated"])

    def test_session_of_deleted_user_is_rejected(self):
        uid = self.register()["user"]["plastitrack_id"]
        conn = self.db()
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        conn.commit()
        conn.close()
        self.assertFalse(self.me()["authenticated"])


class PasswordChangeTests(AuthTestCase):
    def test_change_password(self):
        self.register()
        laptop = self.app.test_client()
        self.login(client=laptop)
        r = self.client.post("/api/auth/password", json={
            "current_password": "wrong-password-1",
            "new_password": "new-secret-phrase"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/api/auth/password", json={
            "current_password": PASSWORD, "new_password": "password123"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/auth/password", json={
            "current_password": PASSWORD, "new_password": PASSWORD})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/auth/password", json={
            "current_password": PASSWORD,
            "new_password": "new-secret-phrase"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn("signed out", r.get_json()["message"])
        self.assertTrue(self.me()["authenticated"])      # this device stays
        self.assertFalse(self.me(laptop)["authenticated"])  # others out
        self.login("riya", PASSWORD, client=self.app.test_client(),
                   status=401)
        self.login("riya", "new-secret-phrase",
                   client=self.app.test_client())

    def test_wrong_current_password_is_rate_limited(self):
        """Someone holding a stolen session cannot guess the password to
        change it and lock the student out."""
        self.register()
        wrong = {"current_password": "wrong-password-1",
                 "new_password": "new-secret-phrase"}
        for _ in range(5):
            self.assertEqual(self.client.post("/api/auth/password",
                                              json=wrong).status_code, 403)
        r = self.client.post("/api/auth/password", json={
            "current_password": PASSWORD,
            "new_password": "new-secret-phrase"})
        self.assertEqual(r.status_code, 429)          # even the right one
        self.assertGreater(int(r.headers["Retry-After"]), 0)
        self.login("riya", PASSWORD, client=self.app.test_client())

    def test_correct_current_password_clears_failures(self):
        self.register()
        wrong = {"current_password": "wrong-password-1",
                 "new_password": "new-secret-phrase"}
        for _ in range(4):
            self.client.post("/api/auth/password", json=wrong)
        self.assertEqual(self.client.post("/api/auth/password", json={
            "current_password": PASSWORD,
            "new_password": "new-secret-phrase"}).status_code, 200)
        for _ in range(4):
            self.assertEqual(self.client.post("/api/auth/password", json={
                "current_password": "wrong-password-1",
                "new_password": "another-phrase-9"}).status_code, 403)

    def test_change_password_requires_sign_in(self):
        r = self.client.post("/api/auth/password", json={
            "current_password": PASSWORD, "new_password": "new-secret-1"})
        self.assertEqual(r.status_code, 401)
        self.assertIn("sign in", r.get_json()["error"])


class CrossSiteTests(AuthTestCase):
    def test_cross_site_posts_rejected(self):
        self.register()
        evil = {"Origin": "https://evil.example"}
        for path, body in [("/api/auth/logout", {}),
                           ("/api/auth/login", {"username": "riya",
                                                "password": PASSWORD}),
                           ("/api/history", {"user_id": "riya_22",
                                             "quantities": {"bottle": 1}}),
                           ("/api/challenges/join", {"user_id": "riya_22",
                                                     "challenge_id": 1})]:
            with self.subTest(path=path):
                r = self.client.post(path, json=body, headers=evil)
                self.assertEqual(r.status_code, 403)
                self.assertIn("other websites", r.get_json()["error"])
        self.assertTrue(self.me()["authenticated"])   # logout was refused
        # Same-origin requests and plain GETs are fine.
        r = self.client.post("/api/auth/logout",
                             headers={"Origin": "http://localhost"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/api/challenges",
                                         headers=evil).status_code, 200)

    def test_trusted_origin_config(self):
        app = create_app({"TESTING": True, "DATABASE": self.db_path,
                          "TRUSTED_ORIGINS": ["https://campus.example"]})
        r = app.test_client().post(
            "/api/auth/logout", headers={"Origin": "https://campus.example"})
        self.assertEqual(r.status_code, 200)


class LegacyClaimTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        # A nickname user from before accounts existed. Nobody can write as
        # a nickname through the API any more, so use the service directly.
        save_legacy_record(self.app, "riya_22")

    def code_for(self, user_id, days=14):
        with self.app.app_context():
            return auth_service.create_claim_code(get_db(), user_id, days)[0]

    def test_claim_attaches_existing_data_to_new_account(self):
        code = self.code_for("riya_22")
        self.assertRegex(code, r"^[2-9A-HJ-NP-Z]{5}-[2-9A-HJ-NP-Z]{5}$")
        body = self.register("riya", claim_id="riya_22",
                             claim_code=code.lower().replace("-", " "))
        self.assertEqual(body["user"]["plastitrack_id"], "riya_22")
        history = self.client.get("/api/history?user_id=riya_22").get_json()
        self.assertEqual(history["total_records"], 1)
        # One-time: the same code cannot be used again.
        r = self.register("riya2", client=self.app.test_client(),
                          claim_id="riya_22", claim_code=code, status=403)
        self.assertIn("not valid", r["error"])
        conn = self.db()
        stored = conn.execute("SELECT code_hash, used_at FROM legacy_claims"
                              ).fetchone()
        conn.close()
        self.assertNotIn(code.replace("-", ""), stored[0])
        self.assertIsNotNone(stored[1])

    def test_wrong_codes_are_rejected_and_rate_limited(self):
        self.code_for("riya_22")
        for _ in range(5):
            r = self.register("thief", client=self.app.test_client(),
                              claim_id="riya_22", claim_code="AAAAA-AAAAA",
                              status=403)
        r = self.app.test_client().post("/api/auth/register", json={
            "username": "thief", "password": PASSWORD,
            "claim_id": "riya_22", "claim_code": "AAAAA-AAAAA"})
        self.assertEqual(r.status_code, 429)
        conn = self.db()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounts")
                         .fetchone()[0], 0)
        conn.close()

    def test_unknown_id_and_missing_code_look_the_same(self):
        a = self.register("x_user", claim_id="ghost_1",
                          claim_code="AAAAA-AAAAA", status=403)
        b = self.register("x_user", claim_id="riya_22",
                          claim_code="AAAAA-AAAAA", status=403)
        self.assertEqual(a["error"], b["error"])
        self.register("x_user", claim_id="riya_22", status=400)
        self.register("x_user", claim_code="AAAAA-AAAAA", status=400)

    def test_expired_code_rejected(self):
        code = self.code_for("riya_22", days=1)
        conn = self.db()
        conn.execute("UPDATE legacy_claims SET expires_at = "
                     "'2000-01-01T00:00:00+00:00'")
        conn.commit()
        conn.close()
        self.register("riya", claim_id="riya_22", claim_code=code,
                      status=403)

    def test_new_code_replaces_old_one(self):
        old = self.code_for("riya_22")
        new = self.code_for("riya_22")
        self.register("riya", claim_id="riya_22", claim_code=old, status=403)
        self.register("riya", claim_id="riya_22", claim_code=new)

    def test_codes_only_for_unclaimed_real_users(self):
        self.code_for("riya_22")
        uid = self.register("dev")["user"]["plastitrack_id"]
        with self.app.app_context():
            with self.assertRaises(Exception):
                auth_service.create_claim_code(get_db(), uid)
            with self.assertRaises(Exception):
                auth_service.create_claim_code(get_db(), "ghost_1")
            get_db().execute("INSERT INTO users (id, is_sample, created_at) "
                             "VALUES ('sample_x', 1, 'x')")
            get_db().commit()
            with self.assertRaises(Exception):
                auth_service.create_claim_code(get_db(), "sample_x")
        # A nickname cannot be taken without a code.
        self.register("riya", claim_id="riya_22", status=400)


class ManageCommandTests(AuthTestCase):
    def run_manage(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = manage.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_legacy_list_and_claim_code(self):
        save_legacy_record(self.app, "riya_22")
        code, out, _ = self.run_manage("legacy-list")
        self.assertEqual(code, 0)
        self.assertIn("riya_22", out)
        self.assertIn("footprints=1", out)
        self.assertIn("no code yet", out)
        code, out, _ = self.run_manage("claim-code", "riya_22", "--days", "3")
        self.assertEqual(code, 0)
        claim = re.search(r"([2-9A-Z]{5}-[2-9A-Z]{5})", out).group(1)
        self.register("riya", claim_id="riya_22", claim_code=claim)
        _, out, _ = self.run_manage("legacy-list")
        self.assertIn("No nicknames without an account", out)
        code, _, err = self.run_manage("claim-code", "ghost_1")
        self.assertEqual(code, 1)
        self.assertIn("No user", err)

    def test_reset_password(self):
        self.register()
        code, out, _ = self.run_manage("reset-password", "riya")
        self.assertEqual(code, 0)
        temp = re.search(r"Temporary password: (\S+)", out).group(1)
        self.assertFalse(self.me()["authenticated"])     # signed out
        self.login("riya", PASSWORD, status=401)
        self.login("riya", temp)
        code, _, err = self.run_manage("reset-password", "nobody")
        self.assertEqual(code, 1)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "old.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def backups(self):
        folder = os.path.join(self.tmp, "backups")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_existing_v0_database_is_migrated_with_backup(self):
        # A database exactly as the app created it before accounts existed.
        conn = sqlite3.connect(self.db_path)
        conn.executescript(database.SCHEMA)
        conn.execute("INSERT INTO users VALUES ('riya_22', 'Riya', 0, 't')")
        conn.execute("INSERT INTO footprints (user_id, recorded_at, "
                     "weekly_grams, annual_kg, annual_co2e_kg, eco_score, "
                     "dataset_version) VALUES ('riya_22', 't', 211.5, 11, "
                     "33, 79, 'v1')")
        conn.commit()
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
        conn.close()

        app = create_app({"TESTING": True, "DATABASE": self.db_path})
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],
                         migrations.LATEST_VERSION)
        self.assertEqual(conn.execute("SELECT id, display_name FROM users")
                         .fetchall(), [("riya_22", "Riya")])
        self.assertEqual(conn.execute("SELECT weekly_grams FROM footprints")
                         .fetchall(), [(211.5,)])
        conn.close()
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertIn("before-v1", backups[0])
        old = sqlite3.connect(os.path.join(self.tmp, "backups", backups[0]))
        self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertEqual(old.execute("SELECT COUNT(*) FROM footprints")
                         .fetchone()[0], 1)
        old.close()
        self.assertEqual(app.test_client().get("/api/health")
                         .get_json()["database"], "ok")

        # Starting again changes nothing and makes no second backup.
        create_app({"TESTING": True, "DATABASE": self.db_path})
        self.assertEqual(len(self.backups()), 1)

    def test_fresh_database_needs_no_backup(self):
        create_app({"TESTING": True, "DATABASE": self.db_path})
        self.assertEqual(self.backups(), [])
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],
                         migrations.LATEST_VERSION)
        conn.close()

    def test_failed_migration_rolls_back(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript(database.SCHEMA)
        broken = [(1, "broken", ["CREATE TABLE accounts (x TEXT)",
                                 "THIS IS NOT SQL"])]
        with mock.patch.object(migrations, "MIGRATIONS", broken):
            with self.assertRaises(sqlite3.OperationalError):
                migrations.migrate(conn, self.db_path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertIsNone(conn.execute(
            "SELECT name FROM sqlite_master WHERE name = 'accounts'"
        ).fetchone())
        conn.close()


class SecretKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "k.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generated_key_is_kept_so_sessions_survive_restart(self):
        with mock.patch.dict(os.environ, {}, clear=False) as env:
            env.pop("PLASTITRACK_SECRET_KEY", None)
            app1 = create_app({"DATABASE": self.db_path})
            client = app1.test_client()
            client.post("/api/auth/register", json={
                "username": "riya", "password": PASSWORD})
            cookie = client.get_cookie(COOKIE).value
            app2 = create_app({"DATABASE": self.db_path})     # "restart"
        self.assertEqual(app1.config["SECRET_KEY"], app2.config["SECRET_KEY"])
        self.assertGreaterEqual(len(app1.config["SECRET_KEY"]), 64)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, ".secret_key")))
        later = app2.test_client()
        later.set_cookie(COOKIE, cookie)
        self.assertTrue(later.get("/api/auth/me").get_json()["authenticated"])

    def test_environment_key(self):
        with mock.patch.dict(os.environ,
                             {"PLASTITRACK_SECRET_KEY": "e" * 40}):
            app = create_app({"DATABASE": self.db_path})
        self.assertEqual(app.config["SECRET_KEY"], "e" * 40)
        with mock.patch.dict(os.environ, {"PLASTITRACK_SECRET_KEY": "short"}):
            with self.assertRaises(RuntimeError):
                create_app({"DATABASE": self.db_path})


if __name__ == "__main__":
    unittest.main()
