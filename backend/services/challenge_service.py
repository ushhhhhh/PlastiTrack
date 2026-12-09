"""
Eco Challenge logic: listing, joining, daily check-ins, streaks and badges.

A joined challenge is a seven-day journey of DAILY check-ins:

* one check-in per user, per challenge, per calendar day (enforced by a
  UNIQUE constraint in SQLite, not only by the frontend);
* a check-in on the day after the previous one continues the streak; after a
  missed calendar day the next check-in starts again at day 1 (earlier
  check-ins stay in the history);
* after ``duration_days`` consecutive check-ins the challenge is marked
  completed - only then do the challenge badges count it.

Calendar-day policy: "today" is the server's date, never the browser's. By
default that is the server computer's local calendar day; set the config key
CHECKIN_UTC_OFFSET_MINUTES (e.g. 330 for India) to pin a fixed time zone.

IMPORTANT: check-ins and completions are SELF-REPORTED. They never add
plastic savings to anybody's footprint or to the campus leaderboard. Only
saved footprint calculations (measured data) can show a reduction.
"""

from datetime import date, datetime, timedelta, timezone

from flask import current_app, has_app_context

from .. import models
from ..errors import ConflictError, NotFoundError, ValidationError
from . import footprint_service

SELF_REPORTED_NOTE = (
    "Challenge completion is self-reported. It earns badges but does not "
    "add any plastic savings; reductions are only shown from your saved "
    "footprint calculations."
)


# ------------------------------------------------------ calendar days ----

def _now_utc():
    """Current time (patched in tests to simulate later days)."""
    return datetime.now(timezone.utc)


def server_today():
    """Today's calendar day by the server's clock (see module docstring)."""
    now = _now_utc()
    offset = (current_app.config.get("CHECKIN_UTC_OFFSET_MINUTES")
              if has_app_context() else None)
    if offset is None:
        return now.astimezone().date()          # server's local time zone
    return (now + timedelta(minutes=int(offset))).date()


def _challenge_to_dict(row):
    return {
        "id": row["id"], "slug": row["slug"], "title": row["title"],
        "description": row["description"],
        "related_item": row["related_item"],
        "duration_days": row["duration_days"],
    }


def _parse_challenge_id(raw):
    if raw is None:
        raise ValidationError("'challenge_id' is required.",
                              {"challenge_id": "required"})
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        raise ValidationError("Invalid 'challenge_id'.",
                              {"challenge_id": "must be an id or slug"})
    return raw


def get_challenge(db, challenge_ref):
    """Look a challenge up by numeric id or slug."""
    challenge_ref = _parse_challenge_id(challenge_ref)
    if isinstance(challenge_ref, int) or str(challenge_ref).isdigit():
        row = db.execute("SELECT * FROM challenges WHERE id = ?",
                         (int(challenge_ref),)).fetchone()
    else:
        row = db.execute("SELECT * FROM challenges WHERE slug = ?",
                         (challenge_ref,)).fetchone()
    if row is None:
        raise NotFoundError("Challenge '%s' not found." % challenge_ref)
    return _challenge_to_dict(row)


def _user_rows(db, user_id):
    rows = db.execute("SELECT * FROM user_challenges WHERE user_id = ?",
                      (user_id,)).fetchall()
    return {r["challenge_id"]: dict(r) for r in rows}


def list_challenges(db, user_id=None):
    challenges = [_challenge_to_dict(r) for r in
                  db.execute("SELECT * FROM challenges ORDER BY id")]
    if user_id:
        user_id = models.validate_user_id(user_id)
        progress = _user_rows(db, user_id)
        today = server_today()
        for c in challenges:
            p = progress.get(c["id"])
            c["status"] = p["status"] if p else "not_joined"
            c["joined_at"] = p["joined_at"] if p else None
            c["completed_at"] = p["completed_at"] if p else None
            c["streak"] = (streak_info(db, user_id, c, p["status"], today)
                           if p else None)
    return {"challenges": challenges, "note": SELF_REPORTED_NOTE}


def join_challenge(db, user_id, challenge_ref):
    """Join a challenge. Returns (entry, created)."""
    user_id = models.validate_user_id(user_id, sample=False)
    challenge = get_challenge(db, challenge_ref)
    models.ensure_user(db, user_id)
    # Atomic: if two identical requests arrive together, exactly one row is
    # inserted and the other request simply sees it (no crash).
    cur = db.execute(
        "INSERT INTO user_challenges (user_id, challenge_id, status, "
        "joined_at) VALUES (?, ?, 'joined', ?) "
        "ON CONFLICT(user_id, challenge_id) DO NOTHING",
        (user_id, challenge["id"], models.now_iso()))
    created = cur.rowcount == 1
    db.commit()
    row = _user_rows(db, user_id)[challenge["id"]]
    if not created and row["status"] == "completed":
        raise ConflictError("You have already completed this challenge.")
    return _entry(challenge, row, streak_info(
        db, user_id, challenge, row["status"])), created


def check_in(db, user_id, challenge_ref, today=None):
    """Record today's self-reported check-in for a joined challenge.

    Returns a dict with the stored check-in, the updated entry/streak, a
    message and whether this check-in completed the challenge. Raises
    ConflictError if the user has not joined, already completed the
    challenge, or already checked in today."""
    user_id = models.validate_user_id(user_id, sample=False)
    challenge = get_challenge(db, challenge_ref)
    duration = challenge["duration_days"]
    today = today or server_today()

    # One write transaction: the read-decide-insert-complete steps cannot
    # interleave with another request. The UNIQUE constraint is the final
    # guard against duplicates either way.
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            "SELECT status FROM user_challenges WHERE user_id = ? AND "
            "challenge_id = ?", (user_id, challenge["id"])).fetchone()
        if row is None:
            raise ConflictError("Join the challenge before checking in.")
        if row["status"] == "completed":
            raise ConflictError("This challenge is already completed.")

        last = _last_checkin(db, user_id, challenge["id"])
        if last is not None and last["date"] >= today:
            raise ConflictError(
                "You have already checked in today for this challenge. "
                "Come back tomorrow to continue your streak.")
        if (last is not None and last["date"] == today - timedelta(days=1)
                and last["streak_day"] < duration):
            streak_day, journey = last["streak_day"] + 1, last["journey"]
        else:                      # first check-in, or a day was missed
            streak_day = 1
            journey = last["journey"] + 1 if last is not None else 1

        cur = db.execute(
            "INSERT INTO challenge_checkins (user_id, challenge_id, "
            "checkin_date, streak_day, journey, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, challenge_id, checkin_date) DO NOTHING",
            (user_id, challenge["id"], today.isoformat(), streak_day,
             journey, models.now_iso()))
        if cur.rowcount != 1:
            raise ConflictError(
                "You have already checked in today for this challenge. "
                "Come back tomorrow to continue your streak.")

        completed = streak_day >= duration
        if completed:
            db.execute(
                "UPDATE user_challenges SET status = 'completed', "
                "completed_at = ? WHERE user_id = ? AND challenge_id = ? "
                "AND status = 'joined'",
                (models.now_iso(), user_id, challenge["id"]))
        db.commit()
    except Exception:
        db.rollback()
        raise

    row = _user_rows(db, user_id)[challenge["id"]]
    entry = _entry(challenge, row, streak_info(
        db, user_id, challenge, row["status"], today))
    if completed:
        message = ("Congratulations! You completed your %d-day challenge!"
                   % duration)
    else:
        message = ("Great job! Day %d of %d completed. Come back tomorrow "
                   "to continue your streak." % (streak_day, duration))
    return {
        "entry": entry,
        "checkin": {"date": today.isoformat(), "streak_day": streak_day,
                    "journey": journey},
        "challenge_completed": completed,
        "message": message,
    }


def complete_challenge(db, user_id, challenge_ref, today=None):
    """Backwards-compatible name for check_in (the old one-click
    "Mark as completed" now records today's daily check-in)."""
    return check_in(db, user_id, challenge_ref, today)


# -------------------------------------------------------------- streaks ----

def _last_checkin(db, user_id, challenge_id):
    r = db.execute(
        "SELECT checkin_date, streak_day, journey FROM challenge_checkins "
        "WHERE user_id = ? AND challenge_id = ? "
        "ORDER BY checkin_date DESC LIMIT 1",
        (user_id, challenge_id)).fetchone()
    if r is None:
        return None
    return {"date": date.fromisoformat(r["checkin_date"]),
            "streak_day": r["streak_day"], "journey": r["journey"]}


def streak_info(db, user_id, challenge, status, today=None):
    """Seven-day progress for one joined challenge, derived from the stored
    check-ins (so it survives restarts and can never drift).

    state is one of:
      not_started      joined, no check-in yet - today's check-in is open
      checked_in_today today is done; next check-in tomorrow
      ready            checked in yesterday; today's check-in is open
      missed           a calendar day was missed; the streak is reset and
                       the next check-in restarts at day 1
      completed        the challenge is completed
    """
    today = today or server_today()
    duration = challenge["duration_days"]
    rows = db.execute(
        "SELECT checkin_date, streak_day, journey FROM challenge_checkins "
        "WHERE user_id = ? AND challenge_id = ? ORDER BY checkin_date",
        (user_id, challenge["id"])).fetchall()
    last = rows[-1] if rows else None
    last_date = date.fromisoformat(last["checkin_date"]) if last else None

    if status == "completed":
        state = "completed"
        current = last["streak_day"] if last else 0
    elif last is None:
        state, current = "not_started", 0
    elif last_date >= today:
        state, current = "checked_in_today", last["streak_day"]
    elif last_date == today - timedelta(days=1):
        state, current = "ready", last["streak_day"]
    else:
        state, current = "missed", 0

    can_check_in = state in ("not_started", "ready", "missed")
    if state == "completed":
        next_date = None
    elif state == "checked_in_today":
        next_date = last_date + timedelta(days=1)
    else:
        next_date = today

    # Day 1..duration: the dates of the current streak, then the dates the
    # remaining days fall on if the streak continues without a gap.
    if current:
        start = last_date - timedelta(days=current - 1)
    else:
        start = today
    days = [{"day": i,
             "date": (start + timedelta(days=i - 1)).isoformat(),
             "done": i <= current}
            for i in range(1, duration + 1)]

    return {
        "duration_days": duration,
        "current_streak": current,
        "state": state,
        "checked_in_today": last_date is not None and last_date >= today,
        "can_check_in": can_check_in,
        "today": today.isoformat(),
        "next_checkin_date": next_date.isoformat() if next_date else None,
        "last_checkin_date": last_date.isoformat() if last_date else None,
        "total_checkins": len(rows),
        "journeys_started": last["journey"] if last else 0,
        # False only for challenges completed with the old one-click button
        # (before daily check-ins existed); such data is kept as it was.
        "completed_by_daily_streak": (state == "completed" and current
                                      >= duration),
        "days": days,
        "self_reported": True,
    }


def _entry(challenge, row, streak=None):
    return {
        "challenge": challenge, "status": row["status"],
        "joined_at": row["joined_at"], "completed_at": row["completed_at"],
        "streak": streak,
        "self_reported": True,
    }


# --------------------------------------------------------------- badges ----

def compute_badges(db, user_id):
    """Badges are derived from stored data, so they can never get out of
    sync or be awarded twice. Each badge says whether it is based on
    self-reported or measured data. A challenge only counts as completed
    after all of its consecutive daily check-ins (see check_in)."""
    completed = db.execute(
        "SELECT completed_at FROM user_challenges WHERE user_id = ? AND "
        "status = 'completed' ORDER BY completed_at", (user_id,)).fetchall()
    completed_times = [r["completed_at"] for r in completed]
    total_challenges = db.execute(
        "SELECT COUNT(*) FROM challenges").fetchone()[0]

    badges = []

    def add(code, name, description, basis, earned_at):
        badges.append({"code": code, "name": name,
                       "description": description, "basis": basis,
                       "earned_at": earned_at})

    if len(completed_times) >= 1:
        add("first-step", "First Step", "Completed your first eco challenge.",
            "self_reported", completed_times[0])
    if len(completed_times) >= 3:
        add("habit-builder", "Habit Builder", "Completed 3 eco challenges.",
            "self_reported", completed_times[2])
    if total_challenges and len(completed_times) >= total_challenges:
        add("plastic-free-champion", "Plastic-Free Champion",
            "Completed every eco challenge.", "self_reported",
            completed_times[total_challenges - 1])

    records = footprint_service.comparable_records(db, user_id)
    if len(records) >= 3:
        add("footprint-tracker", "Footprint Tracker",
            "Saved 3 footprint calculations.", "measured",
            records[2]["recorded_at"])
    if records:
        baseline = records[0]["weekly_grams"]
        first_lower = next(
            (r for r in records[1:] if r["weekly_grams"]
             < baseline - footprint_service.TREND_TOLERANCE_GRAMS), None)
        if first_lower:
            add("measured-reducer", "Measured Reducer",
                "A saved footprint showed lower weekly plastic use than "
                "your first one.", "measured", first_lower["recorded_at"])
    return badges


def get_progress(db, user_id):
    user_id = models.validate_user_id(user_id)
    rows = db.execute(
        """SELECT uc.*, c.slug, c.title, c.description, c.related_item,
                  c.duration_days, c.id AS cid
           FROM user_challenges uc JOIN challenges c ON c.id = uc.challenge_id
           WHERE uc.user_id = ? ORDER BY uc.joined_at, c.id""",
        (user_id,)).fetchall()
    joined, completed = [], []
    today = server_today()
    for r in rows:
        challenge = {"id": r["cid"], "slug": r["slug"], "title": r["title"],
                     "description": r["description"],
                     "related_item": r["related_item"],
                     "duration_days": r["duration_days"]}
        entry = _entry(challenge, r, streak_info(
            db, user_id, challenge, r["status"], today))
        (completed if r["status"] == "completed" else joined).append(entry)
    return {
        "user_id": user_id,
        "completed_count": len(completed),
        "in_progress_count": len(joined),
        "completed": completed,
        "in_progress": joined,
        "badges": compute_badges(db, user_id),
        "note": SELF_REPORTED_NOTE,
    }
