"""Phase 3: teams with a leader and join codes.

Rules checked here:
* creating a team makes you its leader and first member;
* others join only with the team's join code (wrong codes rate limited);
* one team per student;
* leader-only actions (new code, remove, hand over, disband) are refused
  for everyone else;
* the leader never sees a member list or any member's records, and nothing
  a leader does changes anyone's footprints, challenges or badges;
* the leader cannot leave while leading;
* existing teams get a code and a leader when the database is migrated;
* Phase 4: team statistics are the same for leader and members, and
  figures from fewer than 3 members are withheld.
"""

import contextlib
import io
import os
import shutil
import sqlite3
import tempfile
import unittest

from backend import migrations
from backend.app import create_app
from backend.database import get_db

PASSWORD = "a long private phrase"
DEFAULTS = {"bottle": 7, "bag": 5, "straw": 3, "cutlery": 2, "box": 2,
            "cup": 4, "wrap": 6}
LOWER = {"bottle": 1, "bag": 1, "straw": 0, "cutlery": 0, "box": 0,
         "cup": 1, "wrap": 1}


class TeamTestCase(unittest.TestCase):
    CONFIG = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "teams.db")
        self.app = create_app(dict({"TESTING": True,
                                    "DATABASE": self.db_path}, **self.CONFIG))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def register(self, username):
        client = self.app.test_client()
        r = client.post("/api/auth/register", json={
            "username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 201, r.get_json())
        client.pt_id = r.get_json()["user"]["plastitrack_id"]
        return client

    def create(self, client, name="Green Warriors", status=201):
        r = client.post("/api/campus/teams", json={"name": name})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def join(self, client, code, status=201):
        r = client.post("/api/campus/join", json={"join_code": code})
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def my_team(self, client):
        r = client.get("/api/campus/my-team")
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["team"]

    def records_snapshot(self):
        """Every personal record except team membership."""
        conn = sqlite3.connect(self.db_path)
        try:
            return {t: conn.execute("SELECT * FROM %s ORDER BY 1" % t)
                    .fetchall()
                    for t in ("users", "footprints", "footprint_items",
                              "user_challenges", "challenge_checkins")}
        finally:
            conn.close()


class CreateAndJoinTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.lead = self.register("leader1")
        self.team = self.create(self.lead)
        self.code = self.team["join_code"]

    def test_creator_is_leader_and_first_member(self):
        self.assertEqual(self.team["role"], "leader")
        self.assertEqual(self.team["member_count"], 1)
        self.assertEqual(self.team["leader_username"], "leader1")
        self.assertRegex(self.code, r"^[2-9A-HJKMNP-Z]{8}$")

    def test_join_with_code_any_case_and_dash(self):
        member = self.register("member1")
        team = self.join(member, self.code[:4].lower() + "-" +
                         self.code[4:].lower())
        self.assertEqual((team["team_name"], team["role"],
                          team["member_count"]),
                         ("Green Warriors", "member", 2))
        self.join(member, self.code, status=200)     # already a member

    def test_members_see_no_code_and_no_member_list(self):
        member = self.register("member1")
        self.join(member, self.code)
        other = self.register("member2")
        self.join(other, self.code)
        view = self.my_team(member)
        self.assertNotIn("join_code", view)
        text = str(view)
        for hidden in ("member2", other.pt_id, self.lead.pt_id):
            self.assertNotIn(hidden, text)
        # The leader sees the code and the size, but still no member list.
        lead_view = self.my_team(self.lead)
        self.assertEqual(lead_view["join_code"], self.code)
        self.assertEqual(lead_view["member_count"], 3)
        for hidden in ("member1", "member2", member.pt_id, other.pt_id):
            self.assertNotIn(hidden, str(lead_view))

    def test_public_team_list_has_no_codes_or_leaders(self):
        text = self.app.test_client().get("/api/campus/teams") \
            .get_data(as_text=True)
        self.assertIn("Green Warriors", text)
        for hidden in (self.code, "leader1", self.lead.pt_id):
            self.assertNotIn(hidden, text)

    def test_wrong_and_missing_codes(self):
        member = self.register("member1")
        r = member.post("/api/campus/join", json={"join_code": "ZZZZZZZZ"})
        self.assertEqual(r.status_code, 404)
        self.assertIn("doesn't match any team", r.get_json()["error"])
        self.assertEqual(member.post("/api/campus/join", json={})
                         .status_code, 400)
        # The old way (picking a team by id) no longer works.
        self.assertEqual(member.post("/api/campus/join", json={
            "team_id": self.team["team_id"]}).status_code, 400)
        self.assertIsNone(self.my_team(member))

    def test_one_team_per_student(self):
        other_lead = self.register("leader2")
        other = self.create(other_lead, "Eco Rangers")
        member = self.register("member1")
        self.join(member, self.code)
        self.join(member, other["join_code"], status=409)
        self.create(member, "Third Team", status=409)
        self.create(self.lead, "Fourth Team", status=409)
        self.assertEqual(self.my_team(member)["team_name"], "Green Warriors")

    def test_duplicate_and_reserved_names(self):
        self.create(self.register("leader2"), "green warriors", status=409)
        self.create(self.register("leader3"), "[SAMPLE] Fake", status=400)

    def test_visitors_need_to_sign_in(self):
        visitor = self.app.test_client()
        for method, path, body in (
                ("POST", "/api/campus/teams", {"name": "Visitors"}),
                ("POST", "/api/campus/join", {"join_code": self.code}),
                ("GET", "/api/campus/my-team", None),
                ("GET", "/api/campus/my-team/stats", None),
                ("POST", "/api/campus/my-team/leave", {}),
                ("POST", "/api/campus/my-team/new-code", {}),
                ("POST", "/api/campus/my-team/remove", {"username": "x"}),
                ("POST", "/api/campus/my-team/leader", {"username": "x"}),
                ("POST", "/api/campus/my-team/disband",
                 {"confirm_name": "Green Warriors"})):
            with self.subTest(path=path):
                r = visitor.open(path, method=method, json=body)
                self.assertEqual(r.status_code, 401)
        self.assertEqual(self.my_team(self.lead)["member_count"], 1)


class JoinCodeRateLimitTests(TeamTestCase):
    CONFIG = {"TEAM_JOIN_FAILS_PER_USER": (3, 900)}

    def test_wrong_codes_are_rate_limited(self):
        lead = self.register("leader1")
        code = self.create(lead)["join_code"]
        guesser = self.register("guesser")
        for _ in range(3):
            self.join(guesser, "ZZZZZZZZ", status=404)
        r = guesser.post("/api/campus/join", json={"join_code": code})
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        self.assertIsNone(self.my_team(guesser))
        # The limit is per student: someone else can still join.
        self.join(self.register("member1"), code)


class LeaderActionTests(TeamTestCase):
    def setUp(self):
        super().setUp()
        self.lead = self.register("leader1")
        self.code = self.create(self.lead)["join_code"]
        self.member = self.register("member1")
        self.join(self.member, self.code)
        # Both have their own records.
        for client in (self.lead, self.member):
            client.post("/api/history", json={"quantities": DEFAULTS})
            client.post("/api/history", json={"quantities": LOWER})
            client.post("/api/challenges/join", json={"challenge_id": 1})
            client.post("/api/challenges/checkin", json={"challenge_id": 1})

    LEADER_ONLY = [
        ("/api/campus/my-team/new-code", {}),
        ("/api/campus/my-team/remove", {"username": "leader1"}),
        ("/api/campus/my-team/leader", {"username": "member1"}),
        ("/api/campus/my-team/disband", {"confirm_name": "Green Warriors"}),
    ]

    def test_members_cannot_use_leader_actions(self):
        outsider = self.register("outsider")
        before = self.records_snapshot()
        for path, body in self.LEADER_ONLY:
            with self.subTest(path=path):
                r = self.member.post(path, json=body)
                self.assertEqual(r.status_code, 403, r.get_json())
                self.assertEqual(r.get_json()["error"],
                                 "Only the team leader can do that.")
        for path, body in self.LEADER_ONLY:
            with self.subTest(path=path, outsider=True):
                self.assertEqual(outsider.post(path, json=body).status_code,
                                 404)
        view = self.my_team(self.lead)
        self.assertEqual((view["role"], view["member_count"],
                          view["join_code"]), ("leader", 2, self.code))
        self.assertEqual(self.records_snapshot(), before)

    def test_new_code_replaces_the_old_one(self):
        new = self.lead.post("/api/campus/my-team/new-code").get_json()
        self.assertNotEqual(new["join_code"], self.code)
        self.join(self.register("late1"), self.code, status=404)
        self.join(self.register("late2"), new["join_code"])

    def test_remove_member_keeps_their_records_and_changes_the_code(self):
        before = self.records_snapshot()
        r = self.lead.post("/api/campus/my-team/remove",
                           json={"username": "MEMBER1"})   # any case
        self.assertEqual(r.status_code, 200, r.get_json())
        team = r.get_json()
        self.assertEqual(team["member_count"], 1)
        self.assertNotEqual(team["join_code"], self.code)
        self.assertIsNone(self.my_team(self.member))
        self.assertIsNone(self.member.get("/api/passport").get_json()["team"])
        self.assertEqual(self.records_snapshot(), before)
        self.assertEqual(self.member.get("/api/history").get_json()
                         ["total_records"], 2)
        # The old code no longer lets them back in; the new one does.
        self.join(self.member, self.code, status=404)
        self.join(self.member, team["join_code"])

    def test_remove_and_hand_over_only_work_for_own_members(self):
        other_lead = self.register("leader2")
        self.create(other_lead, "Eco Rangers")
        for path in ("/api/campus/my-team/remove",
                     "/api/campus/my-team/leader"):
            for username in ("leader2", "nobody-here", ""):
                with self.subTest(path=path, username=username):
                    r = self.lead.post(path, json={"username": username})
                    self.assertEqual(r.status_code,
                                     400 if not username else 404)
            # Same answer for a real student in another team and a username
            # that does not exist: nothing is revealed about either.
            a = self.lead.post(path, json={"username": "leader2"})
            b = self.lead.post(path, json={"username": "nobody-here"})
            self.assertEqual(a.get_json(), b.get_json())
        self.assertEqual(self.my_team(other_lead)["role"], "leader")
        self.assertEqual(self.lead.post("/api/campus/my-team/remove", json={
            "username": "leader1"}).status_code, 409)       # not yourself

    def test_hand_over_then_the_old_leader_can_leave(self):
        self.assertEqual(self.lead.post("/api/campus/my-team/leave")
                         .status_code, 409)       # leading: cannot leave
        r = self.lead.post("/api/campus/my-team/leader",
                           json={"username": "member1"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["role"], "member")
        self.assertNotIn("join_code", r.get_json())
        new_view = self.my_team(self.member)
        self.assertEqual((new_view["role"], new_view["join_code"]),
                         ("leader", self.code))
        self.assertEqual(self.lead.post("/api/campus/my-team/new-code")
                         .status_code, 403)
        self.assertEqual(self.member.post("/api/campus/my-team/leave")
                         .status_code, 409)
        r = self.lead.post("/api/campus/my-team/leave")
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.my_team(self.member)["member_count"], 1)

    def test_members_can_leave(self):
        before = self.records_snapshot()
        r = self.member.post("/api/campus/my-team/leave")
        self.assertEqual(r.get_json(), {"left": True,
                                        "team_name": "Green Warriors"})
        self.assertIsNone(self.my_team(self.member))
        self.assertEqual(self.member.post("/api/campus/my-team/leave")
                         .status_code, 404)
        self.assertEqual(self.records_snapshot(), before)

    def test_disband_needs_the_team_name_and_keeps_records(self):
        before = self.records_snapshot()
        r = self.lead.post("/api/campus/my-team/disband",
                           json={"confirm_name": "Green"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.my_team(self.member)["member_count"], 2)
        r = self.lead.post("/api/campus/my-team/disband",
                           json={"confirm_name": " green warriors "})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(self.my_team(self.lead))
        self.assertIsNone(self.my_team(self.member))
        self.assertEqual(self.app.test_client().get("/api/campus/teams")
                         .get_json()["teams"], [])
        self.assertEqual(self.records_snapshot(), before)
        # The old code is gone with the team; the name can be used again.
        self.join(self.member, self.code, status=404)
        self.create(self.member, "Green Warriors")

    def test_leader_actions_never_reveal_member_records(self):
        for path, body in (("/api/campus/my-team/new-code", {}),
                           ("/api/campus/my-team/leader",
                            {"username": "member1"})):
            text = self.lead.post(path, json=body).get_data(as_text=True)
            self.assertNotIn(self.member.pt_id, text)
            self.assertNotIn("weekly_grams", text)
        # Leading a team gives no access to a member's own records.
        self.assertEqual(self.member.get(
            "/api/history?user_id=" + self.lead.pt_id).status_code, 403)
        self.assertEqual(self.lead.get(
            "/api/history?user_id=" + self.member.pt_id).status_code, 403)


class TeamStatsTests(TeamTestCase):
    """Phase 4: your team's statistics. Members and the leader see the
    same aggregate figures; anything from fewer than 3 members is
    withheld; nobody sees a member list or another member's figures."""

    def setUp(self):
        super().setUp()
        self.lead = self.register("leader1")
        self.code = self.create(self.lead)["join_code"]
        self.members = [self.register(n) for n in ("member1", "member2")]
        for m in self.members:
            self.join(m, self.code)

    def save(self, client, *weeks):
        for q in weeks:
            r = client.post("/api/history", json={"quantities": q})
            self.assertEqual(r.status_code, 201, r.get_json())

    def stats(self, client, status=200):
        r = client.get("/api/campus/my-team/stats")
        self.assertEqual(r.status_code, status, r.get_json())
        return r.get_json()

    def test_small_group_figures_are_withheld_and_team_unranked(self):
        self.save(self.lead, DEFAULTS, LOWER)
        self.save(self.members[0], DEFAULTS, DEFAULTS)
        data = self.stats(self.lead)
        team = data["team"]
        self.assertEqual((team["member_count"], team["members_with_records"],
                          team["members_with_comparable_data"]), (3, 2, 2))
        # 2 contributors: the leader could otherwise work out member1's
        # footprint from the average and their own.
        self.assertIsNone(team["average_latest_weekly_grams"])
        self.assertIsNone(team["average_reduction_percent"])
        self.assertIn("average_latest_weekly_grams", team["withheld"])
        self.assertEqual(data["ranking"]["ranked"], False)
        self.assertIn("(2 so far)", data["ranking"]["reason"])
        self.assertEqual(data["you"], {"saved_weeks": 2,
                                       "counted_in_averages": True,
                                       "counted_in_ranking": True})
        self.assertEqual(data["min_group_size"], 3)

    def test_three_members_rank_the_team(self):
        self.save(self.lead, DEFAULTS, LOWER)
        self.save(self.members[0], DEFAULTS, DEFAULTS)
        self.save(self.members[1], DEFAULTS, LOWER)
        data = self.stats(self.members[1])
        self.assertEqual(data["ranking"], {"ranked": True, "rank": 1,
                                           "ranked_teams": 1,
                                           "reason": None})
        self.assertEqual(data["team"]["withheld"], [])
        weekly = lambda q: self.app.test_client().post(  # noqa: E731
            "/api/calculate", json={"quantities": q}).get_json()[
            "weekly_grams"]
        first, lower = weekly(DEFAULTS), weekly(LOWER)
        # Two members reduced by the same %, one by 0 %.
        self.assertAlmostEqual(data["team"]["average_reduction_percent"],
                               round((first - lower) / first * 100 * 2 / 3,
                                     2))

    def test_leader_and_members_see_exactly_the_same_team_figures(self):
        self.save(self.lead, DEFAULTS, LOWER)
        self.save(self.members[0], DEFAULTS, LOWER)
        self.save(self.members[1], DEFAULTS)
        views = [self.stats(c) for c in [self.lead] + self.members]
        self.assertEqual(views[0]["team"], views[1]["team"])
        self.assertEqual(views[0]["team"], views[2]["team"])
        self.assertEqual(views[0]["ranking"], views[2]["ranking"])
        # Only "you" differs - and it is about the viewer only.
        self.assertEqual(views[2]["you"]["counted_in_ranking"], False)
        self.assertEqual(views[2]["you"]["saved_weeks"], 1)

    def test_stats_never_identify_members(self):
        self.save(self.members[0], DEFAULTS, LOWER)
        for client in [self.lead] + self.members:
            text = client.get("/api/campus/my-team/stats").get_data(
                as_text=True)
            for m in self.members:
                with self.subTest(member=m.pt_id):
                    self.assertNotIn(m.pt_id, text)
                    self.assertNotIn("member1", text)
                    self.assertNotIn("member2", text)
                    self.assertNotIn("user_id", text)

    def test_matches_the_public_leaderboard(self):
        for c in [self.lead] + self.members:
            self.save(c, DEFAULTS, LOWER)
        mine = self.stats(self.lead)["team"]
        public = self.app.test_client().get(
            "/api/campus/leaderboard").get_json()["leaderboard"][0]
        public = {k: v for k, v in public.items() if k != "rank"}
        self.assertEqual(mine, public)

    def test_team_disbanded_while_stats_are_read(self):
        """The leader disbands between the two reads of a stats request:
        the answer is a clean 404, not a server error."""
        from unittest import mock
        from backend.services import campus_service
        real_board = campus_service.leaderboard

        def disband_first(db, include_sample=True):
            db.execute("DELETE FROM team_members")
            db.execute("DELETE FROM teams")
            return real_board(db, include_sample)
        with mock.patch.object(campus_service, "leaderboard", disband_first):
            r = self.members[0].get("/api/campus/my-team/stats")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["error"], "You are not in a team.")

    def test_not_in_a_team(self):
        loner = self.register("loner1")
        r = loner.get("/api/campus/my-team/stats")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["error"], "You are not in a team.")


class MigrationAndAdminTests(TeamTestCase):
    def test_new_database_is_at_the_latest_version(self):
        conn = sqlite3.connect(self.db_path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],
                         migrations.LATEST_VERSION)
        columns = {r[1] for r in conn.execute("PRAGMA table_info(teams)")}
        conn.close()
        self.assertTrue({"leader_user_id", "join_code"} <= columns)

    def test_existing_teams_get_a_code_and_a_leader(self):
        late = self.register("late_joiner")
        early = self.register("early_joiner")
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.executescript("""
            INSERT INTO users (id, is_sample, created_at) VALUES
                ('old_nick', 0, '2025-01-01T00:00:00+00:00');
            INSERT INTO teams (id, name, is_sample, created_at) VALUES
                (1, 'Old Team', 0, '2025-01-01T00:00:00+00:00'),
                (2, 'Empty Team', 0, '2025-01-01T00:00:00+00:00'),
                (3, '[SAMPLE] Demo', 1, '2025-01-01T00:00:00+00:00');
        """)
        # A nickname without an account joined first; it cannot lead.
        conn.executemany(
            "INSERT INTO team_members (user_id, team_id, joined_at) "
            "VALUES (?, 1, ?)",
            [("old_nick", "2025-01-01T00:00:00+00:00"),
             (late.pt_id, "2025-03-01T00:00:00+00:00"),
             (early.pt_id, "2025-02-01T00:00:00+00:00")])
        migrations._backfill_team_leaders_and_codes(conn)
        conn.commit()
        rows = {r["id"]: r for r in conn.execute("SELECT * FROM teams")}
        conn.close()
        self.assertEqual(rows[1]["leader_user_id"], early.pt_id)
        self.assertIsNone(rows[2]["leader_user_id"])
        self.assertIsNotNone(rows[1]["join_code"])
        self.assertIsNotNone(rows[2]["join_code"])
        self.assertNotEqual(rows[1]["join_code"], rows[2]["join_code"])
        self.assertIsNone(rows[3]["join_code"])          # sample team
        view = self.my_team(early)
        self.assertEqual((view["role"], view["join_code"]),
                         ("leader", rows[1]["join_code"]))

    def test_admin_team_list_and_set_leader(self):
        from backend import manage
        lead = self.register("leader1")
        code = self.create(lead)["join_code"]
        member = self.register("member1")
        self.join(member, code)
        os.environ["PLASTITRACK_DB"] = self.db_path
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(manage.main(["team-list"]), 0)
            self.assertIn(code, out.getvalue())
            self.assertIn("leader1", out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(manage.main(["team-leader", "1",
                                              "member1"]), 0)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(manage.main(["team-leader", "1",
                                              "nobody"]), 1)
        finally:
            del os.environ["PLASTITRACK_DB"]
        self.assertEqual(self.my_team(member)["role"], "leader")
        self.assertEqual(self.my_team(lead)["role"], "member")


if __name__ == "__main__":
    unittest.main()
