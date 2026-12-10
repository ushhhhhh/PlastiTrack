"""
Eco Challenge logic: listing, joining, daily check-ins, streaks and badges.

A joined challenge is a seven-day journey of DAILY check-ins:

* one check-in per user, per challenge, per calendar day (enforced by a
  UNIQUE constraint in SQLite, not only by the frontend);
* a check-in on the day after the previous one continues the streak;
* ONE REST DAY per attempt: one missed calendar day per attempt ("journey")
  is forgiven - the next check-in still continues the streak (days 1, 2, 3,
  miss day 4, check in on day 5 -> Day 4 of 7);
* a second missed day in the same attempt (two days in a row, or another
  single day later) ends the attempt: the next check-in starts a new
  attempt at day 1. Earlier check-ins and attempts are never deleted;
* after ``duration_days`` check-ins in one attempt (so within at most
  duration_days + 1 calendar days) the challenge is marked completed - only
  then do the challenge badges count it.

The rest day needs no extra column: it is a one-day gap between two
check-ins of the same attempt, so it is derived from the stored dates.
Attempts recorded before the rest day existed are never rewritten.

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

        rows = _checkins(db, user_id, challenge["id"])
        if rows and rows[-1]["date"] >= today:
            raise ConflictError(
                "You have already checked in today for this challenge. "
                "Come back tomorrow to continue your streak.")
        streak_day, journey, uses_rest_day = _next_checkin(rows, today,
                                                           duration)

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
    elif uses_rest_day:
        message = ("%s Day %d of %d completed."
                   % (REST_DAY_USED_MESSAGE, streak_day, duration))
    elif streak_day == 1:
        message = ("Great job! Day 1 of %d completed. Come back tomorrow "
                   "to continue your streak." % duration)
    else:
        message = ("Great job! Your streak continues. Day %d of %d "
                   "completed." % (streak_day, duration))
    return {
        "entry": entry,
        "checkin": {"date": today.isoformat(), "streak_day": streak_day,
                    "journey": journey, "used_rest_day": uses_rest_day},
        "challenge_completed": completed,
        "message": message,
    }


def complete_challenge(db, user_id, challenge_ref, today=None):
    """Backwards-compatible name for check_in (the old one-click
    "Mark as completed" now records today's daily check-in)."""
    return check_in(db, user_id, challenge_ref, today)


# -------------------------------------------------------------- streaks ----

REST_DAYS_PER_ATTEMPT = 1
REST_DAY_USED_MESSAGE = ("You missed a day, but your streak is safe! Your "
                         "rest day has been used.")
STREAK_RESET_MESSAGE = ("Your streak has reset, but your previous progress "
                        "is saved. Start again today!")


def _checkins(db, user_id, challenge_id):
    """Every stored check-in for one user and challenge, oldest first."""
    return [{"date": date.fromisoformat(r["checkin_date"]),
             "streak_day": r["streak_day"], "journey": r["journey"]}
            for r in db.execute(
                "SELECT checkin_date, streak_day, journey FROM "
                "challenge_checkins WHERE user_id = ? AND challenge_id = ? "
                "ORDER BY checkin_date", (user_id, challenge_id))]


def _missed_days(dates):
    """Calendar days missed between consecutive check-in dates."""
    return sum((b - a).days - 1 for a, b in zip(dates, dates[1:]))


def _attempt(rows):
    """The check-ins of the latest attempt (journey)."""
    if not rows:
        return []
    return [r for r in rows if r["journey"] == rows[-1]["journey"]]


def _next_checkin(rows, today, duration):
    """What a check-in on `today` would be: (streak_day, journey,
    uses_rest_day). The single rule for both check_in and streak_info.

    It continues the latest attempt if, counting the days missed before
    today, the attempt has missed at most REST_DAYS_PER_ATTEMPT days;
    otherwise it starts a new attempt at day 1."""
    if not rows:
        return 1, 1, False
    last = rows[-1]
    attempt = _attempt(rows)
    missed_before = _missed_days([r["date"] for r in attempt])
    missed_now = (today - last["date"]).days - 1
    if (missed_now >= 0 and last["streak_day"] < duration
            and missed_before + missed_now <= REST_DAYS_PER_ATTEMPT):
        return last["streak_day"] + 1, last["journey"], missed_now > 0
    return 1, last["journey"] + 1, False


def streak_info(db, user_id, challenge, status, today=None):
    """Seven-day progress for one joined challenge, derived from the stored
    check-ins (so it survives restarts and can never drift).

    state is one of:
      not_started      joined, no check-in yet - today's check-in is open
      checked_in_today today is done; next check-in tomorrow
      ready            checked in yesterday; today's check-in is open
      rest_day         yesterday was missed but the attempt's rest day was
                       still free: the streak is safe, today's check-in
                       continues it (and uses the rest day)
      missed           a second day was missed: the streak is reset, the
                       next check-in starts a new attempt at day 1
      completed        the challenge is completed

    Also reported: whether the attempt's rest day is still available, which
    day it was (if used), and the previous attempts' best progress and the
    total number of check-ins, so earlier effort stays visible.
    """
    today = today or server_today()
    duration = challenge["duration_days"]
    rows = _checkins(db, user_id, challenge["id"])
    last = rows[-1] if rows else None
    last_date = last["date"] if last else None

    if status == "completed":
        state = "completed"
    elif last is None:
        state = "not_started"
    elif last_date >= today:
        state = "checked_in_today"
    else:
        _, journey, uses_rest_day = _next_checkin(rows, today, duration)
        if journey != last["journey"]:
            state = "missed"
        else:
            state = "rest_day" if uses_rest_day else "ready"

    # The attempt shown in the tracker: the latest one, unless it has just
    # been broken (missed) - then the next check-in starts a fresh one.
    attempt = _attempt(rows) if state not in ("missed", "not_started") \
        else []
    current = attempt[-1]["streak_day"] if attempt else 0
    dates = [r["date"] for r in attempt]
    rest_day = None
    for prev, nxt in zip(attempt, attempt[1:]):
        if (nxt["date"] - prev["date"]).days == 2:
            rest_day = {"date": (prev["date"] + timedelta(days=1)).isoformat(),
                        "after_day": prev["streak_day"]}
    if state == "rest_day":                 # yesterday, used by today's
        rest_day = {"date": (today - timedelta(days=1)).isoformat(),
                    "after_day": current}
    rest_used = (_missed_days(dates) >= REST_DAYS_PER_ATTEMPT
                 or state == "rest_day")

    can_check_in = state in ("not_started", "ready", "rest_day", "missed")
    if state == "completed":
        next_date = None
    elif state == "checked_in_today":
        next_date = last_date + timedelta(days=1)
    else:
        next_date = today

    # Day 1..duration: the dates of this attempt's check-ins, then the dates
    # the remaining days fall on if no further day is missed.
    days = []
    for i in range(1, duration + 1):
        if i <= len(attempt):
            day_date = attempt[i - 1]["date"]
        else:
            day_date = next_date + timedelta(days=i - current - 1) \
                if next_date else None
        days.append({"day": i,
                     "date": day_date.isoformat() if day_date else None,
                     "done": i <= current})

    previous = [r for r in rows
                if not attempt or r["journey"] != attempt[-1]["journey"]]
    best_previous = max((r["streak_day"] for r in previous), default=None)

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
        # One missed day per attempt is allowed (see module docstring).
        "rest_days_allowed": REST_DAYS_PER_ATTEMPT,
        "rest_day_used": rest_used,
        "rest_day_available": state != "completed" and not rest_used,
        "rest_day": rest_day,
        # Earlier attempts (never deleted): how many, and the best day
        # reached in any of them.
        "previous_attempts": len({r["journey"] for r in previous}),
        "best_previous_streak": best_previous,
        # False only for challenges completed with the old one-click button
        # (before daily check-ins existed); such data is kept as it was.
        "completed_by_daily_streak": (state == "completed" and current
                                      >= duration),
        "days": days,
        "message": (REST_DAY_USED_MESSAGE if state == "rest_day" else
                    STREAK_RESET_MESSAGE if state == "missed" else None),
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
