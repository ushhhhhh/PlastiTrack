"""Phase 2 tests: individual data ownership and privacy.

Every personal-data endpoint must
* refuse visitors who are not signed in (401),
* refuse a signed-in student who names someone else's user_id (403),
  without revealing anything about that person and without changing
  anything,
* serve the signed-in student's own data with or without user_id.

Public endpoints (health, items, calculate, the challenge catalogue and
the campus aggregates) stay open.

Run from the project root:  python -m unittest discover -s backend/tests -t .
"""

import os
import shutil
import sqlite3
import tempfile
import unittest

from backend.app import create_app
from backend.database import get_db
from backend.services import auth_service, footprint_service
from backend.tests.accounts_helper import signed_in_client

DEFAULTS = {"bottle": 7, "bag": 5, "straw": 3, "cutlery": 2, "box": 2,
            "cup": 4, "wrap": 6}
PASSWORD = "green-bottle-42"

# (method, path, body) for every personal-data endpoint. "{id}" is replaced
# by the user being targeted.
PERSONAL_READS = [
    ("GET", "/api/history?user_id={id}", None),
    ("GET", "/api/history/comparison?user_id={id}", None),
    ("GET", "/api/challenges/progress?user_id={id}", None),
    ("GET", "/api/passport?user_id={id}", None),
    ("GET", "/api/challenges?user_id={id}", None),
]
PERSONAL_WRITES = [
    ("POST", "/api/history", {"user_id": "{id}", "quantities": DEFAULTS}),
    ("POST", "/api/challenges/join", {"user_id": "{id}", "challenge_id": 2}),
    ("POST", "/api/challenges/checkin", {"user_id": "{id}",
                                         "challenge_id": 1}),
    ("POST", "/api/challenges/complete", {"user_id": "{id}",
                                          "challenge_id": 1}),
    ("POST", "/api/campus/join", {"user_id": "{id}", "team_id": 1}),
]
# The same endpoints without any user_id (the normal way to call them now).
OWN_ONLY = [
    ("GET", "/api/history", None),
    ("GET", "/api/history/comparison", None),
    ("GET", "/api/challenges/progress", None),
    ("GET", "/api/passport", None),
    ("POST", "/api/history", {"quantities": DEFAULTS}),
    ("POST", "/api/challenges/join", {"challenge_id": 3}),
    ("POST", "/api/challenges/checkin", {"challenge_id": 3}),
    ("POST", "/api/campus/join", {"team_id": 1}),
]


def fill(value, user_id):
    if isinstance(value, str):
        return value.replace("{id}", user_id)
    if isinstance(value, dict):
        return {k: fill(v, user_id) for k, v in value.items()}
    return value


class PrivacyTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "privacy.db")
        self.app = create_app({"TESTING": True, "DATABASE": self.db_path})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def register(self, username):
        client = self.app.test_client()
        r = client.post("/api/auth/register", json={
            "username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 201, r.get_json())
        return client, r.get_json()["user"]["plastitrack_id"]

    def call(self, client, method, path, body, user_id):
        path, body = fill(path, user_id), fill(body, user_id)
        if method == "GET":
            return client.get(path)
        return client.post(path, json=body)

    def snapshot(self):
        """Every row of every personal-data table."""
        conn = sqlite3.connect(self.db_path)
        try:
            return {t: conn.execute("SELECT * FROM %s ORDER BY 1" % t)
                    .fetchall()
                    for t in ("users", "footprints", "footprint_items",
                              "user_challenges", "challenge_checkins",
                              "team_members")}
        finally:
            conn.close()


class CrossUserAccessTests(PrivacyTestCase):
    def setUp(self):
        super().setUp()
        self.alice, self.alice_id = self.register("alice")
        self.bob, self.bob_id = self.register("bobby")
        # Alice has real data in every area.
        self.assertEqual(self.alice.post("/api/history", json={
            "quantities": DEFAULTS}).status_code, 201)
        self.assertEqual(self.alice.post("/api/challenges/join", json={
            "challenge_id": 1}).status_code, 201)
        self.assertEqual(self.alice.post("/api/challenges/checkin", json={
            "challenge_id": 1}).status_code, 201)
        r = self.alice.post("/api/campus/teams", json={"name": "Team A"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.alice.post("/api/campus/join", json={
            "team_id": r.get_json()["id"]}).status_code, 201)

    def test_another_student_can_read_nothing(self):
        for method, path, body in PERSONAL_READS:
            with self.subTest(path=path):
                r = self.call(self.bob, method, path, body, self.alice_id)
                self.assertEqual(r.status_code, 403, r.get_json())
                text = r.get_data(as_text=True)
                self.assertNotIn("211.5", text)          # Alice's footprint
                self.assertNotIn("Team A", text)
                self.assertEqual(r.get_json()["error"],
                                 "You can only access your own records.")

    def test_another_student_can_change_nothing(self):
        before = self.snapshot()
        for method, path, body in PERSONAL_WRITES:
            with self.subTest(path=path):
                r = self.call(self.bob, method, path, body, self.alice_id)
                self.assertEqual(r.status_code, 403, r.get_json())
        self.assertEqual(self.snapshot(), before)

    def test_visitors_can_read_and_change_nothing(self):
        visitor = self.app.test_client()
        before = self.snapshot()
        for method, path, body in PERSONAL_READS + PERSONAL_WRITES:
            with self.subTest(path=path):
                r = self.call(visitor, method, path, body, self.alice_id)
                self.assertEqual(r.status_code, 401, r.get_json())
                self.assertNotIn("211.5", r.get_data(as_text=True))
        for method, path, body in OWN_ONLY:
            with self.subTest(path=path, named=False):
                r = self.call(visitor, method, path, body, "")
                self.assertEqual(r.status_code, 401, r.get_json())
        self.assertEqual(self.snapshot(), before)

    def test_unknown_and_existing_ids_look_the_same(self):
        """A 403 never reveals whether the named student exists."""
        for method, path, body in PERSONAL_READS:
            with self.subTest(path=path):
                a = self.call(self.bob, method, path, body, self.alice_id)
                b = self.call(self.bob, method, path, body, "pt-nobody")
                self.assertEqual((a.status_code, a.get_json()),
                                 (b.status_code, b.get_json()))

    def test_ids_must_match_exactly(self):
        r = self.bob.get("/api/history?user_id=" + self.bob_id.upper())
        self.assertEqual(r.status_code, 403)
        r = self.bob.get("/api/history?user_id=" + self.bob_id)
        self.assertEqual(r.status_code, 200)

    def test_own_data_without_user_id(self):
        for method, path, body in OWN_ONLY:
            with self.subTest(path=path):
                r = self.call(self.bob, method, path, body, "")
                self.assertIn(r.status_code, (200, 201), r.get_json())
        history = self.bob.get("/api/history").get_json()
        self.assertEqual([r["user_id"] for r in history["records"]],
                         [self.bob_id])
        self.assertEqual(self.bob.get("/api/passport").get_json()
                         ["user"]["user_id"], self.bob_id)
        # Alice still sees only her own one record.
        alice = self.alice.get("/api/history").get_json()
        self.assertEqual([r["user_id"] for r in alice["records"]],
                         [self.alice_id])

    def test_challenge_list_shows_only_own_status(self):
        mine = self.alice.get("/api/challenges").get_json()["challenges"]
        self.assertEqual(mine[0]["status"], "joined")
        self.assertEqual(mine[0]["streak"]["current_streak"], 1)
        bobs = self.bob.get("/api/challenges").get_json()["challenges"]
        self.assertEqual({c["status"] for c in bobs}, {"not_joined"})
        public = self.app.test_client().get("/api/challenges").get_json()
        self.assertEqual(len(public["challenges"]), 5)
        self.assertNotIn("status", public["challenges"][0])

    def test_after_sign_out_the_old_cookie_reads_nothing(self):
        cookie = self.alice.get_cookie("plastitrack_session").value
        self.alice.post("/api/auth/logout")
        thief = self.app.test_client()
        thief.set_cookie("plastitrack_session", cookie)
        for method, path, body in OWN_ONLY[:4]:
            with self.subTest(path=path):
                self.assertEqual(self.call(thief, method, path, body, "")
                                 .status_code, 401)

    def test_display_name_in_body_changes_only_own_name(self):
        self.bob.post("/api/history", json={"quantities": DEFAULTS,
                                            "display_name": "Bob"})
        conn = sqlite3.connect(self.db_path)
        names = dict(conn.execute("SELECT id, display_name FROM users"))
        conn.close()
        self.assertEqual(names[self.bob_id], "Bob")
        self.assertIsNone(names[self.alice_id])


class LegacyAndSampleDataTests(PrivacyTestCase):
    def test_unclaimed_nickname_data_is_locked(self):
        with self.app.app_context():
            footprint_service.save_calculation(get_db(), "riya_22", DEFAULTS)
        visitor = self.app.test_client()
        other, _ = self.register("someone")
        for method, path, body in PERSONAL_READS:
            with self.subTest(path=path):
                self.assertEqual(self.call(visitor, method, path, body,
                                           "riya_22").status_code, 401)
                self.assertEqual(self.call(other, method, path, body,
                                           "riya_22").status_code, 403)
        # Only a claim code opens it - for its new owner alone.
        with self.app.app_context():
            code, _ = auth_service.create_claim_code(get_db(), "riya_22")
        owner = self.app.test_client()
        self.assertEqual(owner.post("/api/auth/register", json={
            "username": "riya", "password": PASSWORD, "claim_id": "riya_22",
            "claim_code": code}).status_code, 201)
        self.assertEqual(owner.get("/api/history").get_json()
                         ["total_records"], 1)
        self.assertEqual(self.call(other, "GET", "/api/history?user_id={id}",
                                   None, "riya_22").status_code, 403)

    def test_sample_users_are_only_visible_as_campus_aggregates(self):
        from backend import seed_sample_data  # noqa: F401  (import check)
        from backend.services import campus_service
        with self.app.app_context():
            team = campus_service.create_team(get_db(), "[SAMPLE] Demo",
                                              is_sample=True)
            campus_service.join_team(get_db(), "sample_x", team["id"],
                                     is_sample=True)
            footprint_service.save_calculation(get_db(), "sample_x",
                                               DEFAULTS, sample=True)
        reader, _ = self.register("reader")
        self.assertEqual(reader.get("/api/history?user_id=sample_x")
                         .status_code, 403)
        summary = self.app.test_client().get("/api/campus/summary").get_json()
        self.assertTrue(summary["contains_sample_data"])
        self.assertNotIn("sample_x", str(summary))


class PublicEndpointTests(PrivacyTestCase):
    def test_public_endpoints_need_no_sign_in(self):
        visitor = self.app.test_client()
        for path in ("/api/health", "/api/items", "/api/challenges",
                     "/api/campus/teams", "/api/campus/summary",
                     "/api/campus/leaderboard"):
            with self.subTest(path=path):
                self.assertEqual(visitor.get(path).status_code, 200)
        r = visitor.post("/api/calculate", json={"quantities": DEFAULTS})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["weekly_grams"], 211.5)

    def test_campus_aggregates_never_list_students(self):
        alice, alice_id = self.register("alice")
        team = alice.post("/api/campus/teams", json={"name": "Team A"})
        alice.post("/api/campus/join", json={"team_id": team.get_json()["id"]})
        alice.post("/api/history", json={"quantities": DEFAULTS})
        visitor = self.app.test_client()
        for path in ("/api/campus/teams", "/api/campus/summary",
                     "/api/campus/leaderboard"):
            with self.subTest(path=path):
                text = visitor.get(path).get_data(as_text=True)
                self.assertNotIn(alice_id, text)
                self.assertNotIn("alice", text)

    def test_api_responses_are_never_cached(self):
        alice, _ = self.register("alice")
        for path in ("/api/history", "/api/passport", "/api/challenges",
                     "/api/campus/summary"):
            with self.subTest(path=path):
                self.assertEqual(alice.get(path).headers["Cache-Control"],
                                 "no-store")


class HelperTests(PrivacyTestCase):
    def test_signed_in_client_helper_is_a_real_session(self):
        client = signed_in_client(self.app, "riya_22")
        me = client.get("/api/auth/me").get_json()
        self.assertEqual(me["user"]["plastitrack_id"], "riya_22")


if __name__ == "__main__":
    unittest.main()
