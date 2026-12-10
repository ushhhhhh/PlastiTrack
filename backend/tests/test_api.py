"""API, database and service tests. Each test uses its own temporary
SQLite file, so the real database/plastitrack.db is never touched.

Run from the project root:  python -m unittest discover -s backend/tests -t .
"""

import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from backend.app import create_app
from backend.database import get_db
from backend.services import challenge_service, footprint_service
from backend.tests.accounts_helper import PerUserClient, signed_in_client

DEFAULTS = {"bottle": 7, "bag": 5, "straw": 3, "cutlery": 2, "box": 2,
            "cup": 4, "wrap": 6}                       # 211.5 g/week
LOWER = {"bottle": 2, "bag": 1, "cup": 1}              #  40   g/week
HIGHER = dict(DEFAULTS, bottle=20)                     # 367.5 g/week

# Simulated server clock for daily check-ins: day 0 = 2026-03-02 (noon UTC).
DAY0 = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)


def on_day(n):
    """Pretend the server's clock is on day n (used for check-ins)."""
    return mock.patch.object(challenge_service, "_now_utc",
                             return_value=DAY0 + timedelta(days=n))


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "test.db")
        # Fixed UTC calendar days, so tests do not depend on the machine's
        # time zone.
        self.app = create_app({"TESTING": True, "DATABASE": self.db_path,
                               "CHECKIN_UTC_OFFSET_MINUTES": 0})
        # Each request is signed in as the user it names (Phase 2: personal
        # data needs that user's own session). See accounts_helper.py.
        self.client = PerUserClient(self.app)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers ----------------------------------------------------------
    def save(self, user, quantities, status=201):
        r = self.client.post("/api/history",
                             json={"user_id": user, "quantities": quantities})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def save_at(self, user, quantities, when):
        """Save with a fixed timestamp (not possible through the API)."""
        with self.app.app_context():
            footprint_service.save_calculation(
                get_db(), user, quantities,
                recorded_at=when.isoformat(timespec="seconds"))

    def join(self, user, challenge):
        r = self.client.post("/api/challenges/join", json={
            "user_id": user, "challenge_id": challenge})
        self.assertIn(r.status_code, (200, 201), r.get_json())
        return r.get_json()

    def checkin(self, user, challenge, day, status=201):
        with on_day(day):
            r = self.client.post("/api/challenges/checkin", json={
                "user_id": user, "challenge_id": challenge})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def streak(self, user, challenge, day):
        with on_day(day):
            body = self.client.get(
                "/api/challenges?user_id=%s" % user).get_json()
        return next(c for c in body["challenges"]
                    if c["id"] == challenge)["streak"]

    def join_and_complete(self, user, challenge, first_day=0):
        """Join, then check in on 7 consecutive days (completes it)."""
        self.join(user, challenge)
        for d in range(7):
            body = self.checkin(user, challenge, first_day + d)
        self.assertTrue(body["challenge_completed"], body)
        return body

    def make_team(self, name, leader):
        """Create a team as `leader` (who becomes its leader and first
        member); remember its join code for join_team()."""
        r = self.client.post("/api/campus/teams",
                             json={"user_id": leader, "name": name})
        self.assertEqual(r.status_code, 201, r.get_json())
        body = r.get_json()
        self.__dict__.setdefault("codes", {})[body["team_id"]] = \
            body["join_code"]
        return body["team_id"]

    def join_team(self, user, team_id, status=201):
        code = self.__dict__.get("codes", {}).get(team_id, "AAAAAAAA")
        r = self.client.post("/api/campus/join",
                             json={"user_id": user, "join_code": code})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()


class HealthAndFrontendTests(ApiTestCase):
    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["database"], "ok")

    def test_tables_created_automatically(self):
        conn = sqlite3.connect(self.db_path)
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()
        self.assertTrue({"users", "footprints", "footprint_items",
                         "challenges", "user_challenges", "teams",
                         "team_members"} <= names)

    def test_original_frontend_served_unchanged(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        for url, name in (("/", "index.html"), ("/style.css", "style.css"),
                          ("/script.js", "script.js")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            with open(os.path.join(root, name), "rb") as fh:
                self.assertEqual(r.data, fh.read())
            r.close()

    def test_frontend_allow_list_is_exact(self):
        from backend.app import FRONTEND_FILES
        self.assertEqual(FRONTEND_FILES, {
            "index.html", "style.css", "script.js",
            "api.js", "integration.js", "integration.css",
            "report.js", "report.css", "nav.js", "site.css"})

    def test_integration_files_served_with_correct_types(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        for name, ctype in (("api.js", "javascript"),
                            ("integration.js", "javascript"),
                            ("integration.css", "text/css"),
                            ("report.js", "javascript"),
                            ("report.css", "text/css"),
                            ("nav.js", "javascript"),
                            ("site.css", "text/css")):
            path = os.path.join(root, name)
            r = self.client.get("/" + name)
            if not os.path.exists(path):
                # Allowed but not created yet -> clean JSON 404, no crash.
                self.assertEqual(r.status_code, 404, name)
                continue
            self.assertEqual(r.status_code, 200, name)
            self.assertIn(ctype, r.headers["Content-Type"])
            with open(path, "rb") as fh:
                self.assertEqual(r.data, fh.read())
            r.close()

    def test_private_files_not_served(self):
        for url in ("/backend/app.py", "/database/plastitrack.db",
                    "/.git/config", "/README.md"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 404, url)
            self.assertIn("error", r.get_json())


class CalculateApiTests(ApiTestCase):
    def test_calculate(self):
        r = self.client.post("/api/calculate", json={"quantities": DEFAULTS})
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertAlmostEqual(body["weekly_grams"], 211.5)
        self.assertEqual(body["eco_score"], 79)
        self.assertEqual(len(body["categories"]), 7)

    def test_calculate_does_not_save(self):
        self.client.post("/api/calculate", json={"quantities": DEFAULTS})
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM footprints").fetchone()[0], 0)
        conn.close()

    def test_negative_input_400(self):
        r = self.client.post("/api/calculate",
                             json={"quantities": {"bottle": -2}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["details"]["bottle"],
                         "must not be negative")

    def test_missing_body_400(self):
        r = self.client.post("/api/calculate", data="not json",
                             content_type="text/plain")
        self.assertEqual(r.status_code, 400)

    def test_items_endpoint(self):
        body = self.client.get("/api/items").get_json()
        self.assertEqual(len(body["items"]), 7)
        self.assertEqual(body["co2e_per_kg_plastic"], 3.0)


class HistoryTests(ApiTestCase):
    def test_save_and_retrieve(self):
        saved = self.save("riya_22", DEFAULTS)
        record = saved["record"]
        self.assertEqual(record["user_id"], "riya_22")
        self.assertAlmostEqual(record["weekly_grams"], 211.5)
        self.assertAlmostEqual(record["annual_co2e_kg"], 32.994)
        self.assertEqual(record["eco_score"], 79)
        bottle = next(c for c in record["categories"]
                      if c["item_id"] == "bottle")
        self.assertEqual(bottle["weekly_quantity"], 7)
        self.assertEqual(bottle["weekly_grams"], 84)

        self.save("riya_22", LOWER)
        body = self.client.get("/api/history?user_id=riya_22").get_json()
        self.assertEqual(body["total_records"], 2)
        self.assertAlmostEqual(body["records"][0]["weekly_grams"], 40)  # newest
        self.assertEqual(len(body["records"][1]["categories"]), 7)

    def test_server_recalculates_ignoring_client_results(self):
        r = self.client.post("/api/history", json={
            "user_id": "riya_22", "quantities": DEFAULTS,
            "weekly_grams": 1, "eco_score": 100})
        self.assertEqual(r.get_json()["record"]["eco_score"], 79)

    def test_history_is_per_user(self):
        self.save("riya_22", DEFAULTS)
        self.save("dev_01", LOWER)
        body = self.client.get("/api/history?user_id=dev_01").get_json()
        self.assertEqual(body["total_records"], 1)

    def test_limit(self):
        for _ in range(3):
            self.save("riya_22", DEFAULTS)
        body = self.client.get(
            "/api/history?user_id=riya_22&limit=2").get_json()
        self.assertEqual(body["returned"], 2)
        self.assertEqual(body["total_records"], 3)
        self.assertEqual(self.client.get(
            "/api/history?user_id=riya_22&limit=abc").status_code, 400)
        self.assertEqual(self.client.get(
            "/api/history?user_id=riya_22&limit=0").status_code, 400)

    def test_invalid_user_and_quantities(self):
        # Nobody can be signed in as an invalid id: 401 before anything.
        self.save("", DEFAULTS, status=401)
        self.save("a b c", DEFAULTS, status=401)
        self.save("riya_22", {"cup": -1}, status=400)
        self.save("riya_22", "lots", status=400)
        self.assertEqual(self.client.get("/api/history").status_code, 401)
        # Nothing invalid was stored.
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM footprints").fetchone()[0], 0)
        conn.close()

    def test_comparison_decreasing(self):
        self.save("riya_22", DEFAULTS)
        self.save("riya_22", LOWER)
        body = self.client.get(
            "/api/history/comparison?user_id=riya_22").get_json()
        self.assertEqual(body["trend"], "decreasing")
        self.assertAlmostEqual(body["change"]["weekly_grams"], -171.5)
        self.assertAlmostEqual(body["change"]["weekly_percent"], -81.09)
        self.assertEqual(body["change"]["eco_score"], 96 - 79)
        bottle = next(c for c in body["category_changes"]
                      if c["item_id"] == "bottle")
        self.assertEqual(bottle["change_weekly_grams"], -60)

    def test_comparison_increasing_and_unchanged(self):
        self.save("riya_22", DEFAULTS)
        self.save("riya_22", HIGHER)
        self.assertEqual(self.client.get(
            "/api/history/comparison?user_id=riya_22").get_json()["trend"],
            "increasing")
        self.save("riya_22", HIGHER)
        self.assertEqual(self.client.get(
            "/api/history/comparison?user_id=riya_22").get_json()["trend"],
            "unchanged")

    def test_comparison_insufficient_data(self):
        body = self.client.get(
            "/api/history/comparison?user_id=nobody").get_json()
        self.assertEqual(body["trend"], "insufficient_data")
        self.save("riya_22", DEFAULTS)
        body = self.client.get(
            "/api/history/comparison?user_id=riya_22").get_json()
        self.assertEqual(body["trend"], "insufficient_data")
        self.assertIsNone(body["previous"])


class ChallengeTests(ApiTestCase):
    def test_list_challenges(self):
        body = self.client.get("/api/challenges").get_json()
        self.assertEqual(len(body["challenges"]), 5)
        self.assertIn("self-reported", body["note"])

    def test_join_and_complete(self):
        r = self.client.post("/api/challenges/join",
                             json={"user_id": "riya_22", "challenge_id": 1})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["status"], "joined")
        # Joining twice is harmless.
        r = self.client.post("/api/challenges/join",
                             json={"user_id": "riya_22", "challenge_id": 1})
        self.assertEqual(r.status_code, 200)

        body = self.client.get("/api/challenges?user_id=riya_22").get_json()
        self.assertEqual(body["challenges"][0]["status"], "joined")
        self.assertEqual(body["challenges"][1]["status"], "not_joined")
        self.assertIsNone(body["challenges"][1]["streak"])

        # The old /complete endpoint still works, but now records only
        # today's check-in (day 1) - it no longer completes in one click.
        with on_day(0):
            r = self.client.post("/api/challenges/complete",
                                 json={"user_id": "riya_22",
                                       "challenge_id": 1})
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["entry"]["status"], "joined")
        self.assertEqual(body["checkin"]["streak_day"], 1)
        self.assertEqual(body["badges"], [])
        self.assertEqual(body["completed_count"], 0)
    def test_join_by_slug(self):
        r = self.client.post("/api/challenges/join", json={
            "user_id": "riya_22", "challenge_id": "reusable-shopping-bag"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["challenge"]["id"], 2)

    def test_complete_errors(self):
        # Not joined yet -> 409 (both endpoints)
        for path in ("/api/challenges/complete", "/api/challenges/checkin"):
            r = self.client.post(path, json={"user_id": "riya_22",
                                             "challenge_id": 1})
            self.assertEqual(r.status_code, 409)
        self.join_and_complete("riya_22", 1)
        # Completed -> further check-ins 409; re-joining a completed one 409
        self.checkin("riya_22", 1, 7, status=409)
        with on_day(7):
            self.assertEqual(self.client.post(
                "/api/challenges/complete", json={
                    "user_id": "riya_22", "challenge_id": 1}).status_code,
                409)
        self.assertEqual(self.client.post("/api/challenges/join", json={
            "user_id": "riya_22", "challenge_id": 1}).status_code, 409)
        # Unknown challenge -> 404; missing fields -> 400
        self.assertEqual(self.client.post("/api/challenges/join", json={
            "user_id": "riya_22", "challenge_id": 99}).status_code, 404)
        self.assertEqual(self.client.post("/api/challenges/checkin", json={
            "user_id": "riya_22", "challenge_id": 99}).status_code, 404)
        self.assertEqual(self.client.post("/api/challenges/join", json={
            "user_id": "riya_22"}).status_code, 400)
        # No user named and no session -> 401 (not signed in).
        self.assertEqual(self.client.post("/api/challenges/join", json={
            "challenge_id": 1}).status_code, 401)
        self.assertEqual(self.client.post("/api/challenges/checkin", json={
            "challenge_id": 1}).status_code, 401)
    def test_badges_and_progress(self):
        for cid in range(1, 6):
            self.join_and_complete("riya_22", cid)
        body = self.client.get(
            "/api/challenges/progress?user_id=riya_22").get_json()
        self.assertEqual(body["completed_count"], 5)
        codes = [b["code"] for b in body["badges"]]
        self.assertEqual(codes, ["first-step", "habit-builder",
                                 "plastic-free-champion"])
        self.assertTrue(all(b["basis"] == "self_reported"
                            for b in body["badges"]))

    def test_measured_badges(self):
        self.save("riya_22", DEFAULTS)
        self.save("riya_22", LOWER)
        self.save("riya_22", LOWER)
        body = self.client.get(
            "/api/challenges/progress?user_id=riya_22").get_json()
        badges = {b["code"]: b["basis"] for b in body["badges"]}
        self.assertEqual(badges, {"footprint-tracker": "measured",
                                  "measured-reducer": "measured"})

    def test_completing_challenge_adds_no_savings(self):
        self.save("riya_22", DEFAULTS)
        before = self.client.get(
            "/api/passport?user_id=riya_22").get_json()["measured_footprint"]
        for cid in range(1, 6):
            self.join_and_complete("riya_22", cid)
        after = self.client.get(
            "/api/passport?user_id=riya_22").get_json()["measured_footprint"]
        self.assertEqual(before, after)


class DailyStreakTests(ApiTestCase):
    """Seven-day daily check-in journeys (self-reported)."""

    def rows(self, user, challenge):
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(
                "SELECT checkin_date, streak_day, journey FROM "
                "challenge_checkins WHERE user_id = ? AND challenge_id = ? "
                "ORDER BY checkin_date", (user, challenge)).fetchall()
        finally:
            conn.close()

    def badges(self, user):
        return [b["code"] for b in self.client.get(
            "/api/challenges/progress?user_id=%s" % user).get_json()
            ["badges"]]

    def test_join_starts_journey_without_badge(self):
        entry = self.join("riya_22", 1)
        self.assertEqual(entry["status"], "joined")
        st = self.streak("riya_22", 1, 0)
        self.assertEqual((st["state"], st["current_streak"],
                          st["can_check_in"], st["duration_days"]),
                         ("not_started", 0, True, 7))
        self.assertEqual(st["next_checkin_date"], "2026-03-02")
        self.assertEqual(len(st["days"]), 7)
        self.assertFalse(any(d["done"] for d in st["days"]))
        self.assertEqual(self.badges("riya_22"), [])

    def test_first_checkin(self):
        self.join("riya_22", 1)
        body = self.checkin("riya_22", 1, 0)
        self.assertEqual(body["checkin"], {"date": "2026-03-02",
                                           "streak_day": 1, "journey": 1,
                                           "used_rest_day": False})
        self.assertFalse(body["challenge_completed"])
        self.assertEqual(body["message"], "Great job! Day 1 of 7 completed. "
                         "Come back tomorrow to continue your streak.")
        st = body["entry"]["streak"]
        self.assertEqual((st["state"], st["current_streak"],
                          st["checked_in_today"], st["can_check_in"]),
                         ("checked_in_today", 1, True, False))
        self.assertEqual(st["next_checkin_date"], "2026-03-03")
        self.assertEqual([d["done"] for d in st["days"]],
                         [True] + [False] * 6)
        self.assertEqual(body["badges"], [])
        self.assertIn("self-reported", body["note"])

    def test_next_day_checkin(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        st = self.streak("riya_22", 1, 1)          # user returns next day
        self.assertEqual((st["state"], st["current_streak"],
                          st["can_check_in"]), ("ready", 1, True))
        self.assertEqual(st["next_checkin_date"], "2026-03-03")
        body = self.checkin("riya_22", 1, 1)
        self.assertEqual(body["checkin"]["streak_day"], 2)
        self.assertIn("Day 2 of 7", body["message"])

    def test_same_day_checkins_rejected(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        second = self.checkin("riya_22", 1, 0, status=409)
        self.assertIn("already checked in today", second["error"])
        with on_day(0):                    # old endpoint is guarded too
            self.assertEqual(self.client.post("/api/challenges/complete",
                             json={"user_id": "riya_22",
                                   "challenge_id": 1}).status_code, 409)
        self.assertEqual(len(self.rows("riya_22", 1)), 1)
        # Later on the same calendar day (23:59 local) is still "today".
        with mock.patch.object(challenge_service, "_now_utc",
                               return_value=DAY0.replace(hour=23,
                                                         minute=59)):
            self.assertEqual(self.client.post("/api/challenges/checkin",
                             json={"user_id": "riya_22",
                                   "challenge_id": 1}).status_code, 409)

    def test_database_enforces_one_checkin_per_day(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        conn = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO challenge_checkins (user_id, challenge_id,"
                    " checkin_date, streak_day, journey, created_at) "
                    "VALUES ('riya_22', 1, '2026-03-02', 2, 1, 'x')")
        finally:
            conn.close()

    def test_streak_progression_day1_to_day7(self):
        self.join("riya_22", 1)
        for d in range(7):
            body = self.checkin("riya_22", 1, d)
            st = body["entry"]["streak"]
            self.assertEqual(body["checkin"]["streak_day"], d + 1)
            self.assertEqual(st["current_streak"], d + 1)
            self.assertEqual(sum(x["done"] for x in st["days"]), d + 1)
            self.assertEqual(body["challenge_completed"], d == 6)
        self.assertEqual(body["message"],
                         "Congratulations! You completed your 7-day "
                         "challenge!")
        self.assertEqual(body["entry"]["status"], "completed")
        st = body["entry"]["streak"]
        self.assertEqual((st["state"], st["can_check_in"],
                          st["next_checkin_date"],
                          st["completed_by_daily_streak"]),
                         ("completed", False, None, True))
        self.assertEqual(st["days"][0]["date"], "2026-03-02")
        self.assertEqual(st["days"][6]["date"], "2026-03-08")

    # ---- one rest day per attempt ----------------------------------------

    REST_USED = ("You missed a day, but your streak is safe! Your rest day "
                 "has been used.")
    RESET = ("Your streak has reset, but your previous progress is saved. "
             "Start again today!")

    def test_one_missed_day_continues_the_streak(self):
        """Days 1-3 done, day 4 missed, day 5: continues at Day 4 of 7."""
        self.join("riya_22", 1)
        for d in range(3):
            self.checkin("riya_22", 1, d)
        st = self.streak("riya_22", 1, 3)          # day 4, not yet missed
        self.assertEqual((st["state"], st["current_streak"]), ("ready", 3))
        self.assertTrue(st["rest_day_available"])
        st = self.streak("riya_22", 1, 4)          # day 5: day 4 was missed
        self.assertEqual((st["state"], st["current_streak"],
                          st["can_check_in"]), ("rest_day", 3, True))
        self.assertEqual(st["message"], self.REST_USED)
        self.assertEqual((st["rest_day_used"], st["rest_day_available"]),
                         (True, False))
        self.assertEqual(st["rest_day"], {"date": "2026-03-05",
                                          "after_day": 3})
        body = self.checkin("riya_22", 1, 4)
        self.assertEqual(body["checkin"], {"date": "2026-03-06",
                                           "streak_day": 4, "journey": 1,
                                           "used_rest_day": True})
        self.assertEqual(body["message"],
                         self.REST_USED + " Day 4 of 7 completed.")
        st = body["entry"]["streak"]
        self.assertEqual((st["state"], st["current_streak"]),
                         ("checked_in_today", 4))
        self.assertEqual([d["done"] for d in st["days"]],
                         [True] * 4 + [False] * 3)
        # Done days carry their real dates; the rest day sits after day 3.
        self.assertEqual([d["date"] for d in st["days"]],
                         ["2026-03-02", "2026-03-03", "2026-03-04",
                          "2026-03-06", "2026-03-07", "2026-03-08",
                          "2026-03-09"])
        self.assertEqual(st["rest_day"]["after_day"], 3)
        body = self.checkin("riya_22", 1, 5)       # the next check-in
        self.assertEqual(body["message"],
                         "Great job! Your streak continues. Day 5 of 7 "
                         "completed.")
        self.assertEqual(body["checkin"]["used_rest_day"], False)
        self.assertEqual([r[1:] for r in self.rows("riya_22", 1)],
                         [(1, 1), (2, 1), (3, 1), (4, 1), (5, 1)])

    def test_second_missed_day_resets_and_keeps_previous_progress(self):
        self.join("riya_22", 1)
        for d in (0, 1, 3, 4):        # miss day index 2 (rest day)
            self.checkin("riya_22", 1, d)
        st = self.streak("riya_22", 1, 6)          # miss index 5 as well
        self.assertEqual((st["state"], st["current_streak"],
                          st["can_check_in"]), ("missed", 0, True))
        self.assertEqual(st["message"], self.RESET)
        self.assertEqual((st["previous_attempts"],
                          st["best_previous_streak"],
                          st["total_checkins"]), (1, 4, 4))
        self.assertFalse(any(d["done"] for d in st["days"]))
        self.assertIsNone(st["rest_day"])
        body = self.checkin("riya_22", 1, 6)
        self.assertEqual((body["checkin"]["streak_day"],
                          body["checkin"]["journey"]), (1, 2))
        st = body["entry"]["streak"]
        # A new attempt gets its own rest day again.
        self.assertEqual((st["rest_day_available"], st["previous_attempts"],
                          st["best_previous_streak"], st["total_checkins"]),
                         (True, 1, 4, 5))
        self.assertEqual([r[1:] for r in self.rows("riya_22", 1)],
                         [(1, 1), (2, 1), (3, 1), (4, 1), (1, 2)])

    def test_two_consecutive_missed_days_reset(self):
        self.join("riya_22", 1)
        for d in range(3):
            self.checkin("riya_22", 1, d)
        st = self.streak("riya_22", 1, 5)          # indices 3 and 4 missed
        self.assertEqual((st["state"], st["message"]), ("missed", self.RESET))
        body = self.checkin("riya_22", 1, 5)
        self.assertEqual((body["checkin"]["streak_day"],
                          body["checkin"]["journey"],
                          body["checkin"]["used_rest_day"]), (1, 2, False))
        self.assertEqual(body["entry"]["status"], "joined")
        self.assertEqual(len(self.rows("riya_22", 1)), 4)

    def test_long_absence_resets(self):
        self.join("riya_22", 1)
        for d in range(5):
            self.checkin("riya_22", 1, d)
        st = self.streak("riya_22", 1, 20)
        self.assertEqual((st["state"], st["best_previous_streak"],
                          st["total_checkins"]), ("missed", 5, 5))

    def test_missing_a_day_after_day_six_still_completes(self):
        self.join("riya_22", 1)
        for d in range(6):
            self.checkin("riya_22", 1, d)
        st = self.streak("riya_22", 1, 7)          # index 6 missed
        self.assertEqual((st["state"], st["current_streak"]),
                         ("rest_day", 6))
        body = self.checkin("riya_22", 1, 7)
        self.assertTrue(body["challenge_completed"])
        self.assertEqual(body["message"],
                         "Congratulations! You completed your 7-day "
                         "challenge!")
        st = body["entry"]["streak"]
        self.assertEqual((st["state"], st["current_streak"],
                          st["completed_by_daily_streak"],
                          st["rest_day_used"], st["rest_day_available"]),
                         ("completed", 7, True, True, False))
        self.assertEqual(st["rest_day"], {"date": "2026-03-08",
                                          "after_day": 6})

    def test_complete_with_one_rest_day_badge_and_passport(self):
        self.save("riya_22", DEFAULTS)
        before = self.client.get(
            "/api/passport?user_id=riya_22").get_json()["measured_footprint"]
        self.join("riya_22", 1)
        for d in (0, 1, 2, 4, 5, 6):              # rest day at index 3
            body = self.checkin("riya_22", 1, d)
            self.assertEqual(body["badges"], [])
        body = self.checkin("riya_22", 1, 7)       # 7th check-in, 8 days
        self.assertTrue(body["challenge_completed"])
        self.assertEqual([b["code"] for b in body["badges"]],
                         ["first-step"])
        self.assertEqual(body["badges"][0]["basis"], "self_reported")
        passport = self.client.get("/api/passport?user_id=riya_22").get_json()
        self.assertEqual(passport["self_reported_actions"]
                         ["completed_challenges"], 1)
        # Check-ins never count as measured plastic reduction.
        self.assertEqual(passport["measured_footprint"], before)
        # No more check-ins, no second badge.
        self.checkin("riya_22", 1, 8, status=409)
        self.assertEqual(self.badges("riya_22"), ["first-step"])

    def test_duplicate_checkin_on_the_rest_day_return(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        self.checkin("riya_22", 1, 2)              # uses the rest day
        second = self.checkin("riya_22", 1, 2, status=409)
        self.assertIn("already checked in today", second["error"])
        self.assertEqual([r[1:] for r in self.rows("riya_22", 1)],
                         [(1, 1), (2, 1)])

    def test_rest_day_cannot_be_reused_in_the_same_attempt(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        self.checkin("riya_22", 1, 2)              # rest day 1 used
        st = self.streak("riya_22", 1, 3)
        self.assertEqual((st["state"], st["rest_day_available"]),
                         ("ready", False))
        body = self.checkin("riya_22", 1, 5)       # another single miss
        self.assertEqual((body["checkin"]["streak_day"],
                          body["checkin"]["journey"]), (1, 2))

    def test_all_attempts_are_preserved(self):
        self.join("riya_22", 1)
        for d in (0, 1, 2, 5, 6, 10, 11, 12, 13):  # three attempts
            self.checkin("riya_22", 1, d)
        rows = self.rows("riya_22", 1)
        self.assertEqual([r[1:] for r in rows],
                         [(1, 1), (2, 1), (3, 1),
                          (1, 2), (2, 2),
                          (1, 3), (2, 3), (3, 3), (4, 3)])
        st = self.streak("riya_22", 1, 14)
        self.assertEqual((st["current_streak"], st["previous_attempts"],
                          st["best_previous_streak"], st["total_checkins"],
                          st["journeys_started"]), (4, 2, 3, 9, 3))

    def test_attempts_from_the_old_rule_are_not_rewritten(self):
        """Before the rest day, one missed day started a new attempt. Those
        rows stay exactly as they were; the new rule applies from the next
        check-in."""
        self.join("riya_22", 1)
        conn = sqlite3.connect(self.db_path)
        try:
            for when, day, journey in (("2026-02-20", 1, 1),
                                       ("2026-02-21", 2, 1),
                                       ("2026-02-23", 1, 2)):
                conn.execute(
                    "INSERT INTO challenge_checkins (user_id, challenge_id,"
                    " checkin_date, streak_day, journey, created_at) "
                    "VALUES ('riya_22', 1, ?, ?, ?, 'old')",
                    (when, day, journey))
            conn.commit()
        finally:
            conn.close()
        before = self.rows("riya_22", 1)
        st = self.streak("riya_22", 1, -7)         # 2026-02-23 (+0)
        self.assertEqual((st["current_streak"], st["best_previous_streak"]),
                         (1, 2))
        body = self.checkin("riya_22", 1, -5)      # 02-25: one day missed
        self.assertEqual((body["checkin"]["streak_day"],
                          body["checkin"]["journey"],
                          body["checkin"]["used_rest_day"]), (2, 2, True))
        self.assertEqual(self.rows("riya_22", 1)[:3], before)

    def test_badge_only_after_seven_consecutive_days(self):
        self.join("riya_22", 1)
        self.assertEqual(self.badges("riya_22"), [])       # joined only
        for d in range(6):
            body = self.checkin("riya_22", 1, d)
            self.assertEqual(body["badges"], [], "day %d" % (d + 1))
            self.assertEqual(self.badges("riya_22"), [])
        body = self.checkin("riya_22", 1, 6)
        self.assertEqual([b["code"] for b in body["badges"]],
                         ["first-step"])
        self.assertEqual(body["badges"][0]["basis"], "self_reported")

    def test_no_duplicate_badges(self):
        self.join_and_complete("riya_22", 1)
        self.checkin("riya_22", 1, 7, status=409)
        self.checkin("riya_22", 1, 8, status=409)
        self.assertEqual(self.badges("riya_22"), ["first-step"])
        self.join_and_complete("riya_22", 2, first_day=10)
        self.join_and_complete("riya_22", 3, first_day=10)
        self.assertEqual(self.badges("riya_22"),
                         ["first-step", "habit-builder"])
        self.checkin("riya_22", 3, 17, status=409)
        self.assertEqual(self.badges("riya_22"),
                         ["first-step", "habit-builder"])

    def test_completed_challenge_rejects_checkins(self):
        self.join_and_complete("riya_22", 1)
        r = self.checkin("riya_22", 1, 7, status=409)
        self.assertIn("already completed", r["error"])
        self.assertEqual(len(self.rows("riya_22", 1)), 7)
        st = self.streak("riya_22", 1, 30)
        self.assertEqual((st["state"], st["can_check_in"]),
                         ("completed", False))

    def test_users_have_independent_streaks(self):
        self.join("riya_22", 1)
        self.join("dev_01", 1)
        for d in range(3):
            self.checkin("riya_22", 1, d)
        self.checkin("dev_01", 1, 2)               # dev starts on day 3
        self.assertEqual(self.streak("riya_22", 1, 2)["current_streak"], 3)
        self.assertEqual(self.streak("dev_01", 1, 2)["current_streak"], 1)
        # Same challenge, same day, different users: both allowed.
        self.checkin("riya_22", 1, 3)
        self.checkin("dev_01", 1, 3)
        # Different challenges of one user are also independent.
        self.join("riya_22", 2)
        self.checkin("riya_22", 2, 3)
        self.assertEqual(self.streak("riya_22", 2, 3)["current_streak"], 1)
        self.assertEqual(self.streak("riya_22", 1, 3)["current_streak"], 4)

    def test_clock_going_backwards_cannot_add_checkins(self):
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 3)
        self.checkin("riya_22", 1, 2, status=409)

    def test_sample_ids_cannot_check_in(self):
        self.assertEqual(self.client.post("/api/challenges/checkin", json={
            "user_id": "sample_x", "challenge_id": 1}).status_code, 401)

    def test_checkins_never_change_measured_data_or_campus(self):
        tid = self.make_team("Streakers", "riya_22")
        # Three members with two saved weeks each, so the team is ranked.
        for user in ("riya_22", "dev_01", "sam_9"):
            if user != "riya_22":
                self.join_team(user, tid)
            self.save_at(user, DEFAULTS, DAY0 - timedelta(days=14))
            self.save_at(user, LOWER, DAY0 - timedelta(days=7))
        passport = self.client.get("/api/passport?user_id=riya_22")
        before_fp = passport.get_json()["measured_footprint"]
        before_board = self.client.get(
            "/api/campus/leaderboard").get_json()["leaderboard"]
        self.join("riya_22", 1)
        self.checkin("riya_22", 1, 0)
        self.assertEqual(self.client.get(
            "/api/passport?user_id=riya_22").get_json()
            ["self_reported_actions"]["completed_challenges"], 0)
        for d in range(1, 7):
            self.checkin("riya_22", 1, d)
        after = self.client.get("/api/passport?user_id=riya_22").get_json()
        self.assertEqual(after["measured_footprint"], before_fp)
        self.assertEqual(after["self_reported_actions"]
                         ["completed_challenges"], 1)
        # Ranking and every measured figure are unchanged; only the
        # separately labelled self-reported count goes up.
        after_board = self.client.get(
            "/api/campus/leaderboard").get_json()["leaderboard"]
        strip = lambda board: [  # noqa: E731
            {k: v for k, v in e.items()
             if k != "self_reported_challenges_completed"} for e in board]
        self.assertEqual(strip(after_board), strip(before_board))
        self.assertEqual(after_board[0]["average_reduction_percent"],
                         before_board[0]["average_reduction_percent"])
        summary = self.client.get("/api/campus/summary").get_json()
        self.assertEqual(summary["totals"]
                         ["self_reported_challenges_completed"], 1)


class CalendarDayPolicyTests(unittest.TestCase):
    def test_fixed_offset_policy(self):
        app = create_app({"TESTING": True, "DATABASE": os.path.join(
            tempfile.mkdtemp(), "t.db"), "CHECKIN_UTC_OFFSET_MINUTES": 330})
        late = datetime(2026, 3, 2, 19, 0, tzinfo=timezone.utc)  # 00:30 IST
        with app.app_context(), mock.patch.object(
                challenge_service, "_now_utc", return_value=late):
            self.assertEqual(challenge_service.server_today().isoformat(),
                             "2026-03-03")

    def test_default_is_server_local_day(self):
        app = create_app({"TESTING": True, "DATABASE": os.path.join(
            tempfile.mkdtemp(), "t.db")})
        with app.app_context():
            self.assertEqual(challenge_service.server_today(),
                             datetime.now().astimezone().date())


class PassportTests(ApiTestCase):
    def test_passport_needs_sign_in_and_starts_empty(self):
        self.assertEqual(self.client.get("/api/passport").status_code, 401)
        # A signed-in student with no records yet gets an empty passport.
        p = self.client.get("/api/passport?user_id=ghost_1").get_json()
        self.assertEqual(p["measured_footprint"]["total_records"], 0)
        self.assertEqual(p["self_reported_actions"]["completed_challenges"],
                         0)

    def test_passport_values(self):
        t0 = datetime(2026, 9, 1, tzinfo=timezone.utc)
        # 211.5 g -> 211.5 g (2 weeks) -> 40 g (2 weeks)
        self.save_at("riya_22", DEFAULTS, t0)
        self.save_at("riya_22", DEFAULTS, t0 + timedelta(weeks=2))
        self.save_at("riya_22", LOWER, t0 + timedelta(weeks=4))
        self.join_and_complete("riya_22", 1)

        p = self.client.get("/api/passport?user_id=riya_22").get_json()
        m = p["measured_footprint"]
        self.assertEqual(m["total_records"], 3)
        self.assertEqual(m["latest_eco_score"], 96)  # round(100 - 4)
        self.assertEqual(m["change_since_baseline"]["trend"], "decreasing")
        self.assertAlmostEqual(m["change_since_baseline"]["weekly_grams"],
                               -171.5)
        self.assertAlmostEqual(
            m["change_since_baseline"]["annualised_reduction_kg_if_sustained"],
            171.5 * 52 / 1000)

        est = m["estimated_cumulative_reduction"]
        self.assertTrue(est["sufficient_data"])
        self.assertAlmostEqual(est["weeks_covered"], 4)
        # Period 1: no change -> 0. Period 2: average use (211.5+40)/2 =
        # 125.75 g, i.e. 85.75 g/week below baseline for 2 weeks = 171.5 g.
        self.assertAlmostEqual(est["estimated_kg"], 0.1715)
        self.assertAlmostEqual(est["estimated_co2e_kg"], 0.5145)

        s = p["self_reported_actions"]
        self.assertEqual(s["completed_challenges"], 1)
        self.assertIn("first-step", [b["code"] for b in p["badges"]])

    def test_cumulative_negative_when_usage_rises(self):
        t0 = datetime(2026, 9, 1, tzinfo=timezone.utc)
        self.save_at("dev_01", DEFAULTS, t0)
        self.save_at("dev_01", HIGHER, t0 + timedelta(weeks=1))
        est = self.client.get("/api/passport?user_id=dev_01").get_json()[
            "measured_footprint"]["estimated_cumulative_reduction"]
        # -(367.5 - 211.5) / 2 g/week for 1 week = -78 g
        self.assertAlmostEqual(est["estimated_kg"], -0.078)

    def test_insufficient_data(self):
        self.save("riya_22", DEFAULTS)
        m = self.client.get("/api/passport?user_id=riya_22").get_json()[
            "measured_footprint"]
        self.assertFalse(m["estimated_cumulative_reduction"][
            "sufficient_data"])
        self.assertIsNone(m["estimated_cumulative_reduction"]["estimated_kg"])
        self.assertEqual(m["change_since_baseline"]["trend"],
                         "insufficient_data")


class CampusTests(ApiTestCase):
    def test_team_registration(self):
        tid = self.make_team("Green Warriors", "riya_22")
        self.assertEqual(self.client.post("/api/campus/teams", json={
            "user_id": "dev_01", "name": "green warriors"}).status_code,
            409)  # case-insensitive
        self.assertEqual(self.client.post("/api/campus/teams", json={
            "user_id": "dev_01", "name": "x"}).status_code, 400)
        self.join_team("riya_22", tid, status=200)  # already in it
        other = self.make_team("Eco Rangers", "dev_01")
        self.join_team("riya_22", other, status=409)  # one team per user
        self.join_team("sam_9", 999, status=404)      # unknown code
        self.assertEqual(self.client.post("/api/campus/join", json={
            "user_id": "sam_9"}).status_code, 400)    # no code
        teams = self.client.get("/api/campus/teams").get_json()["teams"]
        self.assertEqual({t["name"]: t["member_count"] for t in teams},
                         {"Green Warriors": 1, "Eco Rangers": 1})
        # The public list never shows codes or leaders.
        self.assertNotIn("join_code", str(teams))
        self.assertNotIn("leader", str(teams))

    def team_of(self, name, saves):
        """saves: {user: [quantities per saved week]}; first user leads."""
        users = list(saves)
        tid = self.make_team(name, users[0])
        for user in users[1:]:
            self.join_team(user, tid)
        for user, weeks in saves.items():
            for quantities in weeks:
                self.save(user, quantities)
        return tid

    def test_leaderboard_and_summary(self):
        half = {"bottle": 3.5, "bag": 2.5, "straw": 1.5, "cutlery": 1,
                "box": 1, "cup": 2, "wrap": 3}          # 105.75 g = -50 %
        # Alpha: 211.5 -> 40 (-81.09 %), -> 211.5 (0 %), -> 105.75 (-50 %)
        self.team_of("Alpha", {"riya_22": [DEFAULTS, LOWER],
                               "dev_01": [DEFAULTS, DEFAULTS],
                               "kim_3": [DEFAULTS, half]})
        # Beta: three members at -50 % each
        self.team_of("Beta", {"sam_9": [DEFAULTS, half],
                              "ana_4": [DEFAULTS, half],
                              "joe_5": [DEFAULTS, half]})
        # Gamma: 3 members with records but only 2 with two saved weeks
        self.team_of("Gamma", {"lee_7": [DEFAULTS, LOWER],
                               "mo_8": [DEFAULTS, half],
                               "nia_6": [DEFAULTS]})
        # Delta: a team of one - nothing about it may be published
        self.team_of("Delta", {"pat_2": [DEFAULTS, LOWER]})
        # Completed challenges must not affect the ranking.
        for cid in range(1, 6):
            self.join_and_complete("lee_7", cid)

        board = self.client.get("/api/campus/leaderboard").get_json()
        self.assertEqual(board["min_group_size"], 3)
        ranked = [(e["team_name"], e["rank"], e["average_reduction_percent"])
                  for e in board["leaderboard"]]
        # Beta 50 % beats Alpha's (81.09 + 0 + 50) / 3 = 43.7 %.
        self.assertEqual(ranked, [("Beta", 1, 50.0), ("Alpha", 2, 43.7)])
        unranked = {t["team_name"]: t for t in board["unranked"]}
        self.assertEqual(sorted(unranked), ["Delta", "Gamma"])
        self.assertIn("(2 so far)", unranked["Gamma"]["unranked_reason"])
        self.assertIn("(1 so far)", unranked["Delta"]["unranked_reason"])
        self.assertFalse(board["contains_sample_data"])

        summary = self.client.get("/api/campus/summary").get_json()
        teams = {t["team_name"]: t for t in summary["teams"]}
        # Gamma: averages from 3 members with records are shown; the
        # reduction figures (only 2 contributors) are withheld.
        gamma = teams["Gamma"]
        self.assertEqual(gamma["average_latest_weekly_grams"],
                         round((40 + 105.75 + 211.5) / 3, 2))
        self.assertEqual(gamma["total_footprint_records"], 5)
        self.assertEqual(gamma["self_reported_challenges_completed"], 5)
        self.assertIsNone(gamma["average_reduction_percent"])
        self.assertIsNone(gamma["total_measured_weekly_reduction_grams"])
        self.assertEqual(gamma["withheld"],
                         ["total_measured_weekly_reduction_grams",
                          "average_reduction_percent"])
        # Delta: only counts; every figure from pat's data is withheld.
        delta = teams["Delta"]
        self.assertEqual((delta["member_count"],
                          delta["members_with_records"],
                          delta["members_with_comparable_data"]), (1, 1, 1))
        self.assertEqual(len(delta["withheld"]), 6)
        self.assertEqual(teams["Alpha"]["withheld"], [])

        totals = summary["totals"]
        self.assertEqual(totals["teams"], 4)
        self.assertEqual(totals["participants"], 10)
        self.assertEqual(totals["participants_with_comparable_data"], 9)
        self.assertEqual(totals["teams_with_figures_shown"], 3)
        # Totals add up shown team figures only - Delta's 2 records and
        # 171.5 g, and Gamma's withheld reduction, are not hidden inside
        # them, so they cannot be recovered by subtraction.
        self.assertEqual(totals["footprint_records"], 6 + 6 + 5)
        self.assertEqual(totals["self_reported_challenges_completed"], 5)
        self.assertAlmostEqual(
            totals["total_measured_weekly_reduction_grams"],
            (171.5 + 0 + 105.75) + 3 * 105.75)
        self.assertIn("at least 3 members", summary["privacy_note"])

    def test_one_member_team_reveals_nothing_publicly(self):
        """Before Phase 4 a one-person team's averages were that student's
        own footprint, readable by anyone."""
        self.team_of("Solo", {"riya_22": [DEFAULTS, LOWER]})
        self.join_and_complete("riya_22", 1)
        visitor = self.app.test_client()
        summary = visitor.get("/api/campus/summary").get_json()
        board = visitor.get("/api/campus/leaderboard").get_json()
        team = summary["teams"][0]
        for key in ("total_footprint_records", "average_latest_weekly_grams",
                    "average_latest_eco_score",
                    "total_measured_weekly_reduction_grams",
                    "average_reduction_percent",
                    "self_reported_challenges_completed"):
            with self.subTest(key=key):
                self.assertIsNone(team[key])
                self.assertIsNone(board["unranked"][0][key])
        for key in ("footprint_records",
                    "total_measured_weekly_reduction_grams",
                    "self_reported_challenges_completed"):
            self.assertIsNone(summary["totals"][key])
        self.assertEqual(board["leaderboard"], [])

    def test_sample_data_flagged_and_filterable(self):
        from backend.services import campus_service
        with self.app.app_context():
            db = get_db()
            team = campus_service.create_team(db, "[SAMPLE] Demo",
                                              is_sample=True)
            campus_service.join_team(db, "sample_x", team["id"],
                                     is_sample=True)
        self.make_team("Real Team", "riya_22")
        board = self.client.get("/api/campus/summary").get_json()
        self.assertTrue(board["contains_sample_data"])
        flagged = {t["team_name"]: t["is_sample"] for t in board["teams"]}
        self.assertEqual(flagged, {"[SAMPLE] Demo": True, "Real Team": False})
        filtered = self.client.get(
            "/api/campus/summary?include_sample=false").get_json()
        self.assertEqual([t["team_name"] for t in filtered["teams"]],
                         ["Real Team"])
        self.assertEqual(self.client.get(
            "/api/campus/leaderboard?include_sample=maybe").status_code, 400)


class SampleSeparationRegressionTests(ApiTestCase):
    """Before the audit fixes, real users could take sample ids, create
    '[SAMPLE]' teams and join sample teams, and the seed script would then
    mix sample records into real accounts."""

    def test_api_cannot_use_reserved_sample_user_ids(self):
        # Sample ids can never sign in, so nothing can be written as them.
        for user in ("sample_aarav", "SAMPLE_x1"):
            self.save(user, DEFAULTS, status=401)
            self.assertEqual(self.client.post("/api/challenges/join", json={
                "user_id": user, "challenge_id": 1}).status_code, 401)
        tid = self.make_team("Real Team", "riya_22")
        self.join_team("sample_aarav", tid, status=401)
        # Individual sample records are private too (Phase 2); sample data
        # is only visible in the campus summary and leaderboard.
        self.assertEqual(self.client.get(
            "/api/history?user_id=sample_aarav").status_code, 401)

    def test_api_cannot_create_sample_named_team(self):
        for name in ("[SAMPLE] Fake", "[sample] fake"):
            r = self.client.post("/api/campus/teams",
                                 json={"user_id": "riya_22", "name": name})
            self.assertEqual(r.status_code, 400, name)

    def test_real_and_sample_users_cannot_share_teams(self):
        from backend.services import campus_service
        with self.app.app_context():
            sample_team = campus_service.create_team(
                get_db(), "[SAMPLE] Demo", is_sample=True)
        # Sample teams have no join code, so no real student can join one.
        self.assertIsNone(sample_team.get("join_code"))
        with self.app.app_context():
            with self.assertRaises(Exception):
                campus_service.join_team(get_db(), "riya_22",
                                         sample_team["id"])
        real_team = self.make_team("Real Team", "dev_01")
        with self.app.app_context():
            with self.assertRaises(Exception):
                campus_service.join_team(get_db(), "sample_x", real_team,
                                         is_sample=True)

    def test_history_and_comparison_report_is_sample(self):
        self.save("riya_22", DEFAULTS)
        for url in ("/api/history?user_id=riya_22",
                    "/api/history/comparison?user_id=riya_22"):
            self.assertIs(self.client.get(url).get_json()["is_sample"], False)
        with self.app.app_context():
            footprint_service.save_calculation(get_db(), "sample_x", DEFAULTS,
                                               sample=True)
            # Sample users cannot sign in, so check the service directly.
            body = footprint_service.get_history(get_db(), "sample_x")
        self.assertIs(body["is_sample"], True)

    def test_seed_refuses_to_touch_legacy_real_user_with_sample_id(self):
        # Simulate a database created before ids were reserved.
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT INTO users (id, is_sample, created_at) VALUES "
                     "('sample_aarav', 0, '2026-01-01T00:00:00+00:00')")
        conn.commit()
        conn.close()
        from unittest import mock
        import io
        import contextlib
        from backend import seed_sample_data
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                seed_sample_data.seed()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("NOT loaded", out.getvalue())
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM footprints WHERE user_id = 'sample_aarav'"
        ).fetchone()[0], 0)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM users WHERE is_sample = 1").fetchone()[0], 0)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM teams").fetchone()[0], 0)
        conn.close()

    def test_seed_and_remove_leave_real_data_intact(self):
        from unittest import mock
        import io
        import contextlib
        from backend import seed_sample_data
        self.save("riya_22", DEFAULTS)
        self.make_team("Real Team", "riya_22")
        with mock.patch.dict(os.environ, {"PLASTITRACK_DB": self.db_path}), \
                contextlib.redirect_stdout(io.StringIO()):
            seed_sample_data.seed()
        summary = self.client.get("/api/campus/summary").get_json()
        self.assertTrue(summary["contains_sample_data"])
        conn = sqlite3.connect(self.db_path)
        seed_sample_data.remove(conn)
        conn.close()
        summary = self.client.get("/api/campus/summary").get_json()
        self.assertFalse(summary["contains_sample_data"])
        self.assertEqual([t["team_name"] for t in summary["teams"]],
                         ["Real Team"])
        self.assertEqual(self.client.get("/api/history?user_id=riya_22")
                         .get_json()["total_records"], 1)


class TransactionAndIsolationTests(ApiTestCase):
    def test_failed_save_leaves_no_partial_data(self):
        from unittest import mock
        from backend import models
        original = models.insert_footprint

        def insert_then_fail(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("simulated crash after insert")

        app = create_app({"TESTING": False, "DATABASE": self.db_path})
        client = signed_in_client(app, "riya_22")    # account row exists
        with mock.patch.object(models, "insert_footprint", insert_then_fail):
            r = client.post("/api/history", json={"quantities": DEFAULTS})
        self.assertEqual(r.status_code, 500)
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM users")
                         .fetchone()[0], 1)           # only the account
        for table in ("footprints", "footprint_items"):
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM %s" % table).fetchone()[0], 0, table)
        conn.close()

    def test_users_cannot_see_each_others_data(self):
        self.save("riya_22", DEFAULTS)
        self.save("riya_22", LOWER)
        self.join_and_complete("riya_22", 1)
        self.save("dev_01", HIGHER)
        dev = self.client.get("/api/history?user_id=dev_01").get_json()
        self.assertEqual([r["user_id"] for r in dev["records"]], ["dev_01"])
        cmp_ = self.client.get(
            "/api/history/comparison?user_id=dev_01").get_json()
        self.assertEqual(cmp_["trend"], "insufficient_data")
        prog = self.client.get(
            "/api/challenges/progress?user_id=dev_01").get_json()
        self.assertEqual(prog["completed_count"], 0)
        self.assertEqual(prog["badges"], [])
        passport = self.client.get("/api/passport?user_id=dev_01").get_json()
        self.assertEqual(passport["measured_footprint"]["total_records"], 1)
        self.assertEqual(passport["self_reported_actions"]
                         ["completed_challenges"], 0)

    def test_user_ids_are_case_sensitive(self):
        self.save("riya_22", DEFAULTS)
        body = self.client.get("/api/history?user_id=RIYA_22").get_json()
        self.assertEqual(body["total_records"], 0)

    def test_complete_for_unknown_user_is_409(self):
        r = self.client.post("/api/challenges/complete",
                             json={"user_id": "ghost_1", "challenge_id": 1})
        self.assertEqual(r.status_code, 409)

    def test_health_reports_missing_tables(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("DROP TABLE team_members")
        conn.commit()
        conn.close()
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json()["database"], "missing_tables")

    def test_restart_recreates_missing_tables(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("DROP TABLE team_members")
        conn.commit()
        conn.close()
        app = create_app({"TESTING": True, "DATABASE": self.db_path})
        self.assertEqual(app.test_client().get(
            "/api/health").get_json()["database"], "ok")


class ErrorHandlingTests(ApiTestCase):
    def test_unknown_api_route_404_json(self):
        r = self.client.get("/api/does-not-exist")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["status"], 404)

    def test_wrong_method_405_json(self):
        r = self.client.get("/api/calculate")
        self.assertEqual(r.status_code, 405)
        self.assertIn("error", r.get_json())

    def test_json_array_body_400(self):
        r = self.client.post("/api/history", json=[1, 2])
        self.assertEqual(r.status_code, 400)

    def test_unexpected_error_500_json(self):
        app = create_app({"TESTING": False, "DATABASE": self.db_path})

        @app.get("/api/boom")
        def boom():
            raise RuntimeError("boom")

        r = app.test_client().get("/api/boom")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.get_json()["error"], "Internal server error.")


if __name__ == "__main__":
    unittest.main()
