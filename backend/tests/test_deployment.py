"""Phase 5: integration and deployment preparation.

Checked here:
* two tabs: a page showing one student never acts on another student who
  signed in later in the same browser (409 "account_changed");
* passwords never appear in logs, API answers or the database file;
* behind an HTTPS proxy (PLASTITRACK_PROXY_HOPS) the real client address
  and https:// origin are used, and forwarded headers are ignored without it;
* the deployment self-check, the backup command and the production server
  (waitress), including a real request through waitress.
"""

import contextlib
import io
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

from backend import deploy_check, manage, migrations, serve
from backend.app import create_app

PASSWORD = "a long private phrase"
DEFAULTS = {"bottle": 7, "bag": 5, "straw": 3, "cutlery": 2, "box": 2,
            "cup": 4, "wrap": 6}
HEADER = "X-PlastiTrack-User"


class DeploymentTestCase(unittest.TestCase):
    CONFIG = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "deploy.db")
        self.app = create_app(dict({"TESTING": True,
                                    "DATABASE": self.db_path}, **self.CONFIG))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def register(self, client, username, password=PASSWORD, status=201):
        r = client.post("/api/auth/register", json={
            "username": username, "password": password})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()["user"]["plastitrack_id"] if status == 201 \
            else None

    def login(self, client, username, password=PASSWORD):
        r = client.post("/api/auth/login", json={
            "username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.get_json())


class TwoTabTests(DeploymentTestCase):
    """One browser, two tabs: tab A still shows alice, then bob signs in
    in tab B (same cookie). Tab A's buttons must not act as bob."""

    def setUp(self):
        super().setUp()
        self.browser = self.app.test_client()
        self.bob_id = self.register(self.browser, "bob_b")
        self.browser.post("/api/auth/logout")
        self.alice_id = self.register(self.browser, "alice_a")
        r = self.browser.post("/api/campus/teams", json={"name": "Alice Team"},
                              headers={HEADER: self.alice_id})
        self.assertEqual(r.status_code, 201)
        # Tab B: sign in as bob. The browser's cookie is now bob's.
        self.browser.post("/api/auth/logout")
        self.login(self.browser, "bob_b")
        self.tab_a = {HEADER: self.alice_id}

    def counts(self):
        conn = sqlite3.connect(self.db_path)
        try:
            return {t: conn.execute("SELECT COUNT(*) FROM %s" % t)
                    .fetchone()[0]
                    for t in ("footprints", "teams", "team_members",
                              "user_challenges")}
        finally:
            conn.close()

    def test_old_tab_is_refused_and_nothing_changes(self):
        before = self.counts()
        for method, path, body in (
                ("POST", "/api/history", {"quantities": DEFAULTS}),
                ("GET", "/api/history", None),
                ("GET", "/api/passport", None),
                ("POST", "/api/challenges/join", {"challenge_id": 1}),
                ("POST", "/api/campus/teams", {"name": "Bob Team"}),
                ("GET", "/api/campus/my-team", None),
                ("GET", "/api/challenges", None),
                ("POST", "/api/auth/password",
                 {"current_password": PASSWORD,
                  "new_password": "another long phrase"})):
            with self.subTest(path=path, method=method):
                r = self.browser.open(path, method=method, json=body,
                                      headers=self.tab_a)
                self.assertEqual(r.status_code, 409)
                data = r.get_json()
                self.assertEqual(data["reason"], "account_changed")
                self.assertIn("another tab", data["error"])
                self.assertNotIn("records", data)
        self.assertEqual(self.counts(), before)
        # Bob's password was not changed by tab A.
        self.browser.post("/api/auth/logout")
        self.login(self.browser, "bob_b")

    def test_tab_a_can_find_out_who_is_signed_in_now(self):
        r = self.browser.get("/api/auth/me", headers=self.tab_a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["user"]["plastitrack_id"], self.bob_id)

    def test_matching_page_and_no_header_still_work(self):
        r = self.browser.get("/api/history", headers={HEADER: self.bob_id})
        self.assertEqual(r.status_code, 200)
        r = self.browser.get("/api/history")      # scripts, curl, old pages
        self.assertEqual(r.status_code, 200)

    def test_signed_out_elsewhere_is_still_401(self):
        self.browser.post("/api/auth/logout")
        r = self.browser.get("/api/history", headers=self.tab_a)
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("reason", r.get_json())

    def test_public_endpoints_ignore_the_header_when_signed_out(self):
        self.browser.post("/api/auth/logout")
        for path in ("/api/campus/leaderboard", "/api/challenges",
                     "/api/health"):
            with self.subTest(path=path):
                self.assertEqual(self.browser.get(
                    path, headers=self.tab_a).status_code, 200)


class PasswordsNeverLeakTests(DeploymentTestCase):
    SECRET = "Zebra-Quartz-Lantern-7731"
    NEW_SECRET = "Violet-Harbor-Engine-4482"

    def test_passwords_not_in_logs_answers_or_database(self):
        records = []
        handler = logging.Handler(logging.DEBUG)
        handler.emit = lambda record: records.append(
            handler.format(record) if handler.formatter else
            record.getMessage() + " " + str(record.args) + " "
            + str(record.exc_info))
        root = logging.getLogger()
        old_level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        answers = []
        try:
            client = self.app.test_client()
            for r in (
                    client.post("/api/auth/register", json={
                        "username": "secret_s", "password": self.SECRET}),
                    client.post("/api/auth/register", json={
                        "username": "short_s", "password": "Zebra-Q"}),
                    client.post("/api/auth/logout"),
                    client.post("/api/auth/login", json={
                        "username": "secret_s", "password": self.SECRET
                        + "x"}),
                    client.post("/api/auth/login", json={
                        "username": "secret_s", "password": self.SECRET}),
                    client.post("/api/auth/password", json={
                        "current_password": self.SECRET + "y",
                        "new_password": self.NEW_SECRET}),
                    client.post("/api/auth/password", json={
                        "current_password": self.SECRET,
                        "new_password": self.NEW_SECRET}),
                    client.post("/api/auth/login", data="{bad json " +
                                self.SECRET,
                                content_type="application/json")):
                answers.append(r.get_data(as_text=True)
                               + json.dumps(dict(r.headers)))
            with mock.patch.dict(os.environ,
                                 {"PLASTITRACK_DB": self.db_path}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(manage.main(
                    ["reset-password", "secret_s", "--password",
                     "Amber-Falcon-Willow-9055"]), 0)
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)
        logs = "\n".join(records)
        stored = b""
        for suffix in ("", "-wal", "-journal"):
            if os.path.exists(self.db_path + suffix):
                with open(self.db_path + suffix, "rb") as handle:
                    stored += handle.read()
        for secret in (self.SECRET, "Zebra-Q", self.NEW_SECRET,
                       "Amber-Falcon-Willow-9055"):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, logs)
                self.assertNotIn(secret, "".join(answers))
                self.assertNotIn(secret.encode(), stored)


class ProxyTests(DeploymentTestCase):
    def test_without_proxy_forwarded_headers_are_ignored(self):
        client = self.app.test_client()
        for i in range(25):     # 20 failures per address are allowed
            client.post("/api/auth/login", json={
                "username": "nobody%d" % i, "password": "wrong password"},
                headers={"X-Forwarded-For": "10.0.0.%d" % i})
        r = client.post("/api/auth/login", json={
            "username": "someone", "password": "wrong password"},
            headers={"X-Forwarded-For": "10.9.9.9"})
        self.assertEqual(r.status_code, 429)     # same real address
        r = client.post("/api/auth/logout",
                        headers={"Origin": "https://localhost",
                                 "X-Forwarded-Proto": "https"})
        self.assertEqual(r.status_code, 403)     # not this site's origin

    def test_behind_one_proxy_the_real_client_is_used(self):
        app = create_app({"TESTING": True, "PROXY_HOPS": 1,
                          "DATABASE": os.path.join(self.tmp, "proxy.db")})
        client = app.test_client()
        for i in range(25):     # 25 different students behind the proxy
            r = client.post("/api/auth/login", json={
                "username": "nobody%d" % i, "password": "wrong password"},
                headers={"X-Forwarded-For": "10.0.0.%d" % i})
            self.assertEqual(r.status_code, 401)
        # The site is https:// at the proxy: its own pages may post.
        r = client.post("/api/auth/logout",
                        headers={"Origin": "https://plastitrack.example",
                                 "Host": "plastitrack.example",
                                 "X-Forwarded-Proto": "https",
                                 "X-Forwarded-Host": "plastitrack.example"})
        self.assertEqual(r.status_code, 200)
        r = client.post("/api/auth/logout",
                        headers={"Origin": "https://evil.example",
                                 "X-Forwarded-Proto": "https",
                                 "X-Forwarded-Host": "plastitrack.example"})
        self.assertEqual(r.status_code, 403)

    def test_bad_proxy_setting_is_refused(self):
        with mock.patch.dict(os.environ, {"PLASTITRACK_PROXY_HOPS": "x"}):
            with self.assertRaises(RuntimeError):
                create_app({"TESTING": True, "DATABASE": self.db_path})


class DeployCheckTests(DeploymentTestCase):
    def levels(self, results):
        return [level for level, _ in results]

    def messages(self, results, level):
        return " ".join(m for lv, m in results if lv == level)

    def test_local_setup_has_no_problems(self):
        results = deploy_check.run_checks(self.app, host="127.0.0.1")
        self.assertNotIn("problem", self.levels(results))
        self.assertIn("Database ready (version %d)"
                      % migrations.LATEST_VERSION,
                      self.messages(results, "ok"))
        self.assertIn("No backup yet", self.messages(results, "warn"))

    def test_network_without_https_warns(self):
        results = deploy_check.run_checks(self.app, host="0.0.0.0")
        warn = self.messages(results, "warn")
        self.assertIn("plain HTTP", warn)
        self.assertIn("PLASTITRACK_SECRET_KEY", warn)

    def test_secure_cookies_without_https_proxy_is_a_problem(self):
        app = create_app({"TESTING": True, "DATABASE": self.db_path,
                          "SESSION_COOKIE_SECURE": True})
        results = deploy_check.run_checks(app, host="127.0.0.1")
        self.assertTrue(deploy_check.has_problems(results))
        self.assertIn("nobody could sign in",
                      self.messages(results, "problem"))

    def test_https_proxy_setup_is_clean(self):
        with mock.patch.dict(os.environ,
                             {"PLASTITRACK_SECRET_KEY": "k" * 40}):
            app = create_app({"TESTING": True, "DATABASE": self.db_path,
                              "SESSION_COOKIE_SECURE": True,
                              "PROXY_HOPS": 1})
        with contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}):
            manage.main(["backup"])
        results = deploy_check.run_checks(app, host="127.0.0.1")
        self.assertEqual(set(self.levels(results)), {"ok"}, results)
        # ...but listening on every network behind a proxy is a warning.
        results = deploy_check.run_checks(app, host="0.0.0.0")
        self.assertIn("fake their address", self.messages(results, "warn"))

    def test_onedrive_folders_are_detected(self):
        with mock.patch.dict(os.environ, {"OneDrive": r"C:\Users\x\OneDrive"}):
            self.assertTrue(deploy_check.inside_onedrive(
                r"C:\Users\x\OneDrive\Desktop\PlastiTrack\database\a.db"))
            self.assertFalse(deploy_check.inside_onedrive(
                r"C:\PlastiTrack-data\plastitrack.db"))
            self.assertFalse(deploy_check.inside_onedrive(
                r"C:\Users\x\OneDriveBackup\a.db"))
            self.assertTrue(deploy_check.inside_onedrive(
                r"D:\OneDrive - College\PlastiTrack\a.db"))

    def test_unusual_folder_names(self):
        """A '#' in the data folder's name used to cut the path short
        (false "missing tables" problem, server refused to start)."""
        for name in ("Class #2", "Eco 100%", "spaces here",
                     "\u0928\u093e\u092e"):
            with self.subTest(folder=name):
                folder = os.path.join(self.tmp, name)
                os.makedirs(folder)
                app = create_app({"TESTING": True,
                                  "DATABASE": os.path.join(folder, "p.db")})
                results = deploy_check.run_checks(app, host="127.0.0.1")
                self.assertFalse(deploy_check.has_problems(results), results)
                self.assertTrue(results[0][1].startswith("Database ready"))

    def test_missing_database_is_reported_not_created(self):
        app = create_app({"TESTING": True, "DATABASE": self.db_path})
        os.remove(self.db_path)
        results = deploy_check.run_checks(app, host="127.0.0.1")
        self.assertIn("Cannot open the database",
                      self.messages(results, "problem"))
        self.assertFalse(os.path.exists(self.db_path))

    def test_outdated_database_is_a_problem(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA user_version = 1")
        conn.close()
        results = deploy_check.run_checks(self.app, host="127.0.0.1")
        self.assertIn("manage migrate", self.messages(results, "problem"))

    def test_check_command_exit_code(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}), \
                contextlib.redirect_stdout(out):
            self.assertEqual(manage.main(["check", "--host", "127.0.0.1"]), 0)
        self.assertIn("Database ready", out.getvalue())
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path,
                                          "PLASTITRACK_SECURE_COOKIES": "1"}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(manage.main(["check"]), 1)


class BackupTests(DeploymentTestCase):
    def test_backup_is_a_full_consistent_copy(self):
        client = self.app.test_client()
        self.register(client, "backup_b")
        client.post("/api/history", json={"quantities": DEFAULTS})
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}), \
                contextlib.redirect_stdout(out):
            self.assertEqual(manage.main(["backup"]), 0)
        path = out.getvalue().split("Backup written: ")[1].split(" (")[0]
        self.assertTrue(path.endswith("-manual.db"))
        self.assertEqual(os.path.dirname(path),
                         os.path.join(self.tmp, "backups"))
        copy = sqlite3.connect(path)
        try:
            self.assertEqual(copy.execute(
                "SELECT COUNT(*) FROM footprints").fetchone()[0], 1)
            self.assertEqual(copy.execute(
                "SELECT username FROM accounts").fetchone()[0], "backup_b")
            self.assertEqual(copy.execute("PRAGMA user_version").fetchone()[0],
                             migrations.LATEST_VERSION)
        finally:
            copy.close()


class ProductionServerTests(DeploymentTestCase):
    def run_serve(self, argv, env=None):
        calls = []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, dict({"PLASTITRACK_DB":
                                               self.db_path}, **(env or {}))), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = serve.main(argv, serve=lambda app, **kw: calls.append(kw))
        return code, calls, out.getvalue(), err.getvalue()

    def test_starts_with_the_check_printed(self):
        code, calls, out, _ = self.run_serve(["--port", "8123"])
        self.assertEqual(code, 0)
        self.assertEqual(calls, [{"host": "127.0.0.1", "port": 8123,
                                  "threads": 8, "ident": "PlastiTrack"}])
        self.assertIn("PlastiTrack deployment check", out)
        self.assertIn("http://127.0.0.1:8123/", out)

    def test_refuses_to_start_with_a_problem(self):
        code, calls, _, err = self.run_serve(
            [], {"PLASTITRACK_SECURE_COOKIES": "1"})
        self.assertEqual((code, calls), (1, []))
        self.assertIn("Not starting", err)

    def test_real_requests_through_waitress(self):
        from waitress import create_server
        server = create_server(self.app, host="127.0.0.1", port=0,
                               threads=4)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % int(server.effective_port)
        try:
            with urllib.request.urlopen(base + "/api/health",
                                        timeout=10) as r:
                self.assertEqual(json.loads(r.read())["database"], "ok")
            with urllib.request.urlopen(base + "/", timeout=10) as r:
                self.assertIn(b"PlastiTrack", r.read())
            req = urllib.request.Request(
                base + "/api/auth/register", method="POST",
                data=json.dumps({"username": "waitress_w",
                                 "password": PASSWORD}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, 201)
                cookie = r.headers["Set-Cookie"]
            self.assertIn("HttpOnly", cookie)
            req = urllib.request.Request(
                base + "/api/history",
                headers={"Cookie": cookie.split(";")[0]})
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(json.loads(r.read())["total_records"], 0)
                self.assertEqual(r.headers["Cache-Control"], "no-store")
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + "/database/plastitrack.db",
                                       timeout=10)
            self.assertEqual(caught.exception.code, 404)
        finally:
            server.close()
            thread.join(5)


if __name__ == "__main__":
    unittest.main()
