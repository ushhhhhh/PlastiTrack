"""Real-HTTP regression tests.

These start an actual multi-threaded Werkzeug HTTP server (the same server
`python -m backend.app` uses) on a free local port and talk to it with
urllib, so they cover things the Flask test client cannot: concurrent
requests, persistence across a server restart, request-size limits and
static file delivery.

Run from the project root:  python -m unittest discover -s backend/tests -t .
"""

import json
import logging
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from werkzeug.serving import make_server

from backend.app import create_app
from backend.tests.accounts_helper import (PASSWORD, can_have_account,
                                           make_account, username_for)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
DEFAULTS = {"bottle": 7, "bag": 5, "straw": 3, "cutlery": 2, "box": 2,
            "cup": 4, "wrap": 6}


class LiveServer:
    def __init__(self, db_path, config=None):
        # Keep test output readable: no per-request access log lines.
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        self.app = create_app(dict({"DATABASE": db_path}, **(config or {})))
        self.server = make_server("127.0.0.1", 0, self.app, threaded=True)
        self.base = "http://127.0.0.1:%d" % self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.cookies = {}          # user id -> session cookie

    def session_cookie(self, user_id):
        """Sign in (over real HTTP) as user_id; cached per user. Since
        Phase 2 personal data needs the owner's own session."""
        if user_id not in self.cookies:
            make_account(self.app, user_id)
            req = urllib.request.Request(
                self.base + "/api/auth/login", method="POST",
                data=json.dumps({"username": username_for(user_id),
                                 "password": PASSWORD}).encode())
            req.add_header("Content-Type", "application/json")
            with urllib.request.urlopen(req, timeout=20) as resp:
                cookie = resp.headers["Set-Cookie"].split(";")[0]
            self.cookies[user_id] = cookie
        return self.cookies[user_id]

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    def request(self, method, path, body=None, raw=None,
                content_type="application/json", as_user=None):
        """as_user: send the request signed in as that user. By default
        the user named in the body/query string (user_id) is used, like
        accounts_helper.PerUserClient; pass as_user="" for no session."""
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method)
        if data is not None:
            req.add_header("Content-Type", content_type)
        if as_user is None:
            named = body.get("user_id") if isinstance(body, dict) else None
            if named is None:
                query = urllib.parse.parse_qs(
                    urllib.parse.urlsplit(path).query)
                named = query.get("user_id", [None])[0]
            as_user = named if can_have_account(named) else ""
        if as_user:
            req.add_header("Cookie", self.session_cookie(as_user))
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def json(self, method, path, body=None, **kw):
        status, _headers, content = self.request(method, path, body, **kw)
        return status, json.loads(content) if content else None


def burst(fn, n=12):
    """Call fn from n threads released at the same instant."""
    results, barrier = [], threading.Barrier(n)
    lock = threading.Lock()

    def run():
        barrier.wait()
        value = fn()
        with lock:
            results.append(value)

    threads = [threading.Thread(target=run) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    return sorted(results)


class LiveServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # Folder deliberately does not exist yet.
        self.db_path = os.path.join(self.tmp, "new", "folder", "pt.db")
        self.live = LiveServer(self.db_path)

    def tearDown(self):
        self.live.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class DatabaseLifecycleTests(LiveServerTestCase):
    def test_database_created_in_missing_folder(self):
        self.assertTrue(os.path.exists(self.db_path))
        status, body = self.live.json("GET", "/api/health")
        self.assertEqual((status, body["database"]), (200, "ok"))

    def test_data_persists_across_server_restart(self):
        self.live.json("POST", "/api/history",
                       {"user_id": "riya_22", "quantities": DEFAULTS})
        self.live.json("POST", "/api/challenges/join",
                       {"user_id": "riya_22", "challenge_id": 1})
        self.live.json("POST", "/api/challenges/complete",
                       {"user_id": "riya_22", "challenge_id": 1})
        self.live.json("POST", "/api/campus/teams",
                       {"user_id": "riya_22", "name": "Persist Team"})
        _, before = self.live.json("GET", "/api/passport?user_id=riya_22")
        old_cookies = dict(self.live.cookies)

        self.live.stop()                       # "restart Flask"
        self.live = LiveServer(self.db_path)
        # The session made before the restart still works afterwards
        # (the signing key is kept next to the database).
        self.live.cookies = dict(old_cookies)

        _, after = self.live.json("GET", "/api/passport?user_id=riya_22")
        self.assertEqual(before, after)
        self.assertEqual(after["measured_footprint"]["total_records"], 1)
        # One check-in (via the old /complete endpoint) is day 1 of 7,
        # not a completed challenge.
        self.assertEqual(after["self_reported_actions"]
                         ["completed_challenges"], 0)
        self.assertEqual(after["self_reported_actions"]
                         ["challenges_in_progress"], 1)
        self.assertEqual(after["team"]["team_name"], "Persist Team")

    def test_daily_checkins_persist_across_server_restart(self):
        self.live.json("POST", "/api/challenges/join",
                       {"user_id": "riya_22", "challenge_id": 2})
        status, body = self.live.json("POST", "/api/challenges/checkin",
                                      {"user_id": "riya_22",
                                       "challenge_id": 2})
        self.assertEqual((status, body["checkin"]["streak_day"]), (201, 1))

        self.live.stop()                       # "restart Flask"
        self.live = LiveServer(self.db_path)

        _, data = self.live.json("GET", "/api/challenges?user_id=riya_22")
        streak = data["challenges"][1]["streak"]
        self.assertEqual((streak["current_streak"], streak["state"],
                          streak["total_checkins"]),
                         (1, "checked_in_today", 1))
        # The restart does not allow a second check-in on the same day.
        status, body = self.live.json("POST", "/api/challenges/checkin",
                                      {"user_id": "riya_22",
                                       "challenge_id": 2})
        self.assertEqual(status, 409)
        self.assertIn("already checked in today", body["error"])


class PrivacyOverHttpTests(LiveServerTestCase):
    def test_personal_data_needs_the_owners_session(self):
        self.live.json("POST", "/api/history",
                       {"user_id": "riya_22", "quantities": DEFAULTS})
        status, body = self.live.json("GET", "/api/history?user_id=riya_22",
                                      as_user="")
        self.assertEqual(status, 401)
        self.assertNotIn("records", body)
        status, _ = self.live.json("GET", "/api/history?user_id=riya_22",
                                   as_user="dev_01")
        self.assertEqual(status, 403)
        status, body = self.live.json("GET", "/api/history?user_id=riya_22")
        self.assertEqual((status, body["total_records"]), (200, 1))
        status, headers, _ = self.live.request("GET", "/api/history",
                                               as_user="riya_22")
        self.assertEqual(headers.get("Cache-Control"), "no-store")


class ConcurrencyRegressionTests(LiveServerTestCase):
    """Before the audit fixes these returned HTTP 500 (UNIQUE constraint
    failed) or let the same challenge be completed several times."""

    def test_concurrent_duplicate_challenge_join(self):
        codes = burst(lambda: self.live.json(
            "POST", "/api/challenges/join",
            {"user_id": "racer_1", "challenge_id": 3})[0])
        self.assertNotIn(500, codes)
        self.assertEqual(codes.count(201), 1, codes)

    def test_concurrent_duplicate_challenge_completion(self):
        self.live.json("POST", "/api/challenges/join",
                       {"user_id": "racer_1", "challenge_id": 3})
        codes = burst(lambda: self.live.json(
            "POST", "/api/challenges/complete",
            {"user_id": "racer_1", "challenge_id": 3})[0])
        self.assertEqual(codes.count(200), 1, codes)
        self.assertEqual(codes.count(409), len(codes) - 1, codes)

    def test_concurrent_duplicate_daily_checkin(self):
        """Many identical check-ins at the same instant: exactly one is
        stored for the day, the rest get 409 - never 500."""
        self.live.json("POST", "/api/challenges/join",
                       {"user_id": "racer_1", "challenge_id": 4})
        codes = burst(lambda: self.live.json(
            "POST", "/api/challenges/checkin",
            {"user_id": "racer_1", "challenge_id": 4})[0])
        self.assertEqual(codes.count(201), 1, codes)
        self.assertEqual(codes.count(409), len(codes) - 1, codes)
        _, data = self.live.json("GET", "/api/challenges?user_id=racer_1")
        self.assertEqual(data["challenges"][3]["streak"]["total_checkins"],
                         1)

    def test_concurrent_checkins_on_a_rest_day_return(self):
        """Simultaneous check-ins after one missed day: exactly one is
        stored, it continues the streak (day 2, rest day used), never 500."""
        from datetime import timedelta
        from backend.database import get_db
        from backend.services import challenge_service
        self.live.json("POST", "/api/challenges/join",
                       {"user_id": "racer_1", "challenge_id": 5})
        with self.live.app.app_context():
            challenge_service.check_in(
                get_db(), "racer_1", 5,
                today=challenge_service.server_today() - timedelta(days=2))
        def post():
            status, body = self.live.json(
                "POST", "/api/challenges/checkin",
                {"user_id": "racer_1", "challenge_id": 5})
            return status, json.dumps(body)      # sortable by burst()
        results = burst(post)
        codes = [r[0] for r in results]
        self.assertEqual(codes.count(201), 1, codes)
        self.assertEqual(codes.count(409), len(codes) - 1, codes)
        stored = json.loads(next(r[1] for r in results
                                 if r[0] == 201))["checkin"]
        self.assertEqual((stored["streak_day"], stored["journey"],
                          stored["used_rest_day"]), (2, 1, True))

    def test_concurrent_duplicate_team_creation(self):
        self.live.session_cookie("racer_1")          # sign in beforehand
        codes = burst(lambda: self.live.json(
            "POST", "/api/campus/teams",
            {"user_id": "racer_1", "name": "Race Team"})[0])
        self.assertNotIn(500, codes)
        self.assertEqual(codes.count(201), 1, codes)

    def test_concurrent_creation_of_different_teams_by_one_student(self):
        # One team per student: only one of the teams may be created, and
        # the refused ones must not leave empty teams behind.
        self.live.session_cookie("racer_4")
        names = iter(["Race %d" % i for i in range(100)])
        lock = threading.Lock()

        def create():
            with lock:
                name = next(names)
            return self.live.json("POST", "/api/campus/teams",
                                  {"user_id": "racer_4", "name": name})[0]
        codes = burst(create)
        self.assertNotIn(500, codes)
        self.assertEqual(codes.count(201), 1, codes)
        _, teams = self.live.json("GET", "/api/campus/teams")
        self.assertEqual([t["member_count"] for t in teams["teams"]], [1])

    def test_concurrent_duplicate_team_join(self):
        _, team = self.live.json("POST", "/api/campus/teams",
                                 {"user_id": "racer_lead",
                                  "name": "Race Team"})
        self.live.session_cookie("racer_2")
        codes = burst(lambda: self.live.json(
            "POST", "/api/campus/join",
            {"user_id": "racer_2", "join_code": team["join_code"]})[0])
        self.assertNotIn(500, codes)
        self.assertEqual(codes.count(201), 1, codes)
        _, teams = self.live.json("GET", "/api/campus/teams")
        self.assertEqual(teams["teams"][0]["member_count"], 2)

    def test_joins_racing_a_disband_get_clean_answers(self):
        """Joins sent at the same instant as the leader disbands either
        happen before it (201, then removed with the team) or after it
        (404 wrong code) - never a conflict or a server error, and nobody
        is left in a team that no longer exists."""
        _, team = self.live.json("POST", "/api/campus/teams",
                                 {"user_id": "racer_lead",
                                  "name": "Race Team"})
        joiners = ["joiner_%d" % i for i in range(11)]
        for uid in joiners:
            self.live.session_cookie(uid)            # sign in beforehand
        pending = iter(joiners)
        lock = threading.Lock()

        def act():
            with lock:
                uid = next(pending, None)
            if uid is None:
                return ("disband", self.live.json(
                    "POST", "/api/campus/my-team/disband",
                    {"confirm_name": "Race Team"}, as_user="racer_lead")[0])
            return ("join", self.live.json(
                "POST", "/api/campus/join",
                {"user_id": uid, "join_code": team["join_code"]})[0])
        results = burst(act)
        self.assertIn(("disband", 200), results)
        join_codes = {code for kind, code in results if kind == "join"}
        self.assertLessEqual(join_codes, {201, 404}, results)
        _, teams = self.live.json("GET", "/api/campus/teams")
        self.assertEqual(teams["teams"], [])
        for uid in joiners:
            _, mine = self.live.json("GET", "/api/campus/my-team",
                                     as_user=uid)
            self.assertIsNone(mine["team"])

    def test_concurrent_first_saves_for_new_user(self):
        codes = burst(lambda: self.live.json(
            "POST", "/api/history",
            {"user_id": "racer_3", "quantities": DEFAULTS})[0])
        self.assertEqual(codes, [201] * 12)
        _, body = self.live.json("GET", "/api/history?user_id=racer_3")
        self.assertEqual(body["total_records"], 12)


class HttpBehaviourTests(LiveServerTestCase):
    def test_oversized_body_rejected_with_json_413(self):
        raw = json.dumps({"quantities": DEFAULTS,
                          "pad": "x" * 200_000}).encode()
        status, body = self.live.json("POST", "/api/calculate", raw=raw)
        self.assertEqual(status, 413)
        self.assertIn("error", body)

    def test_static_files_served_with_correct_types(self):
        for path, name, ctype in (("/", "index.html", "text/html"),
                                  ("/style.css", "style.css", "text/css"),
                                  ("/script.js", "script.js", "javascript")):
            status, headers, content = self.live.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(ctype, headers["Content-Type"])
            with open(os.path.join(PROJECT_ROOT, name), "rb") as fh:
                self.assertEqual(content, fh.read(), name)

    def test_wrong_method_with_body_returns_json_405(self):
        for method, path in (("PUT", "/api/history"),
                             ("DELETE", "/api/history"),
                             ("POST", "/api/passport")):
            status, body = self.live.json(method, path, {})
            self.assertEqual(status, 405, (method, path))
            self.assertIn("error", body)


if __name__ == "__main__":
    unittest.main()
