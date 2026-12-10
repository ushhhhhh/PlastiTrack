"""
Student accounts: registration, sign-in, sessions, password changes, legacy
claim codes and sign-in rate limiting.

Design
------
* ``users.id`` stays the primary key of every user and IS the student's
  PlastiTrack ID. New accounts get a generated ID such as ``pt-7k3m9q``.
  The ``accounts`` table only adds a username and a password hash.
* Passwords are hashed with scrypt (werkzeug.security, part of Flask) and
  never stored, logged or returned.
* The session is Flask's signed cookie (HttpOnly, SameSite=Lax). It holds
  the user id and the account's ``session_version``. Signing out, changing
  or resetting a password increments ``session_version``, so every older
  copy of the cookie stops working immediately (sign-out = everywhere).
* Failed sign-ins are rate limited per username and per IP address;
  registrations per IP address. Attempts are stored in SQLite, so the
  limits survive restarts.
* Users created before accounts existed (nicknames) can only be attached to
  an account with a one-time claim code created from the command line
  (python -m backend.manage claim-code <id>). Nobody can claim a nickname
  just by knowing it.
* Sample-data users ('sample_' ids) can never sign in or be claimed.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import current_app, g, session
from werkzeug.security import check_password_hash, generate_password_hash

from .. import models
from ..database import get_db
from ..errors import (AuthenticationError, ConflictError, ForbiddenError,
                      RateLimitError, ValidationError)

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,29}$")
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128          # bounds the hashing work per request
# A short block-list of the most guessed passwords (NIST SP 800-63B style:
# length + block-list, no forced character classes).
COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789",
    "1234567890", "qwerty123", "qwertyuiop", "iloveyou", "11111111",
    "00000000", "abcd1234", "abc12345", "letmein1", "welcome1",
    "plastitrack", "plastitrack1", "plastic123", "student123",
    "college123", "changeme", "admin123",
}

ID_PREFIX = "pt-"
ID_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"   # no 0/o, 1/l/i look-alikes
ID_LENGTH = 6
CLAIM_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CLAIM_DAYS_DEFAULT = 14

SIGN_IN_FAILED = "Incorrect username or password."
CLAIM_FAILED = ("That claim code is not valid for this PlastiTrack ID. "
                "Check both, or ask your project coordinator for a new code.")

# Defaults; each can be overridden with an app config key of the same name.
LIMITS = {
    # (max events, window in seconds)
    "AUTH_LOGIN_FAILS_PER_USERNAME": (5, 15 * 60),
    "AUTH_LOGIN_FAILS_PER_IP": (20, 15 * 60),
    "AUTH_CLAIM_FAILS_PER_ID": (5, 15 * 60),
    # Wrong "current password" when changing it (stops someone with a
    # stolen session from guessing the password to take the account over).
    "AUTH_PASSWORD_FAILS_PER_USER": (5, 15 * 60),
    "AUTH_REGISTER_PER_IP": (10, 60 * 60),
    # Wrong team join codes (stops guessing codes to get into a team).
    "TEAM_JOIN_FAILS_PER_USER": (10, 15 * 60),
}


# ------------------------------------------------------------ helpers ----

def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _limit(name):
    value = current_app.config.get(name)
    return tuple(value) if value else LIMITS[name]


def _client_ip():
    from flask import request
    return request.remote_addr or "unknown"


def validate_username(value):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("'username' is required.",
                              {"username": "required"})
    value = value.strip()
    if not USERNAME_PATTERN.match(value):
        raise ValidationError("Invalid 'username'.", {
            "username": "3-30 characters: letters, digits, '_', '-' or '.', "
                        "starting with a letter or digit"})
    if models.is_sample_user_id(value):
        raise ValidationError("Invalid 'username'.", {
            "username": "names starting with '%s' are reserved for sample "
                        "data" % models.SAMPLE_USER_PREFIX})
    return value


def validate_password(value, username=None, field="password"):
    if not isinstance(value, str) or not value:
        raise ValidationError("'%s' is required." % field, {field: "required"})
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValidationError("Password too short.", {
            field: "at least %d characters" % PASSWORD_MIN_LENGTH})
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValidationError("Password too long.", {
            field: "at most %d characters" % PASSWORD_MAX_LENGTH})
    lowered = value.strip().lower()
    if username and lowered == username.lower():
        raise ValidationError("Password too easy to guess.", {
            field: "must not be the same as your username"})
    if lowered in COMMON_PASSWORDS or len(set(value)) < 3:
        raise ValidationError("Password too easy to guess.", {
            field: "this password is too common; choose a longer, less "
                   "predictable one"})
    return value


def _hash(password):
    return generate_password_hash(password)          # scrypt in Werkzeug 3


_DUMMY_HASH = None


def _dummy_check(password):
    """Spend the same hashing time for unknown usernames, so response time
    does not reveal which usernames exist."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _hash(secrets.token_urlsafe(16))
    check_password_hash(_DUMMY_HASH, password)


def _new_plastitrack_id():
    return ID_PREFIX + "".join(secrets.choice(ID_ALPHABET)
                               for _ in range(ID_LENGTH))


def new_claim_code():
    raw = "".join(secrets.choice(CLAIM_ALPHABET) for _ in range(10))
    return raw[:5] + "-" + raw[5:]


def _normalise_claim_code(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"[\s-]", "", value).upper()


# ------------------------------------------------------- rate limiting ----

def _recent(db, scope, window):
    since = _iso(_now() - timedelta(seconds=window))
    return db.execute(
        "SELECT attempted_at FROM auth_attempts WHERE scope = ? AND "
        "attempted_at > ? ORDER BY attempted_at", (scope, since)).fetchall()


def _check_limit(db, scope, limit_name, message):
    maximum, window = _limit(limit_name)
    rows = _recent(db, scope, window)
    if len(rows) >= maximum:
        oldest = datetime.fromisoformat(rows[0]["attempted_at"])
        retry = (oldest + timedelta(seconds=window) - _now()).total_seconds()
        raise RateLimitError(message, retry)


def _record(db, scope):
    db.execute("INSERT INTO auth_attempts (scope, attempted_at) VALUES "
               "(?, ?)", (scope, _iso(_now())))
    # Housekeeping: nothing older than a day is ever needed.
    db.execute("DELETE FROM auth_attempts WHERE attempted_at < ?",
               (_iso(_now() - timedelta(days=1)),))
    db.commit()


def _clear(db, scope):
    db.execute("DELETE FROM auth_attempts WHERE scope = ?", (scope,))
    db.commit()


# Shared with other services (team join codes).
check_limit = _check_limit
record_attempt = _record


TOO_MANY_SIGN_INS = ("Too many unsuccessful sign-in attempts. Please wait a "
                     "few minutes and try again.")


# ------------------------------------------------------------ accounts ----

def _account_row(db, user_id):
    return db.execute(
        """SELECT a.*, u.display_name, u.is_sample, u.created_at AS user_created
           FROM accounts a JOIN users u ON u.id = a.user_id
           WHERE a.user_id = ?""", (user_id,)).fetchone()


def user_to_public(row):
    """What the API may show about the signed-in student (never the hash)."""
    return {
        "plastitrack_id": row["user_id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "account_created_at": row["created_at"],
    }


def register(db, username, password, display_name=None, claim_id=None,
             claim_code=None):
    """Create an account. Without a claim it gets a new PlastiTrack ID; with
    a valid claim (legacy id + one-time code) it takes over that existing
    nickname's data. Returns the account row."""
    username = validate_username(username)
    validate_password(password, username)
    display_name = models.validate_display_name(display_name)
    claiming = claim_id not in (None, "") or claim_code not in (None, "")
    if claiming:
        claim_id = models.validate_user_id(claim_id, field="claim_id")
        if not _normalise_claim_code(claim_code):
            raise ValidationError("'claim_code' is required.",
                                  {"claim_code": "required"})

    ip_scope = "register-ip:" + _client_ip()
    _check_limit(db, ip_scope, "AUTH_REGISTER_PER_IP",
                 "Too many new accounts from this network. Please try "
                 "again later.")
    if claiming:
        _check_limit(db, "claim:" + claim_id.lower(), "AUTH_CLAIM_FAILS_PER_ID",
                     "Too many attempts for this PlastiTrack ID. Please wait "
                     "a few minutes and try again.")

    password_hash = _hash(password)            # slow part, outside the lock
    now = _iso(_now())
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("SELECT 1 FROM accounts WHERE username = ?",
                      (username,)).fetchone():
            raise ConflictError("That username is already taken.")
        if claiming:
            user_id = _use_claim(db, claim_id, claim_code, now)
            if display_name:
                db.execute("UPDATE users SET display_name = ? WHERE id = ?",
                           (display_name, user_id))
        else:
            user_id = _insert_new_user(db, display_name, now)
        db.execute(
            "INSERT INTO accounts (user_id, username, password_hash, "
            "created_at, last_login_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, password_hash, now, now))
        db.execute("INSERT INTO auth_attempts (scope, attempted_at) "
                   "VALUES (?, ?)", (ip_scope, now))
        db.commit()
    except _ClaimRejected:
        db.rollback()
        _record(db, "claim:" + claim_id.lower())
        raise ForbiddenError(CLAIM_FAILED)
    except Exception:
        db.rollback()
        raise
    return _account_row(db, user_id)


class _ClaimRejected(Exception):
    pass


def _use_claim(db, claim_id, claim_code, now):
    row = db.execute(
        """SELECT c.*, u.is_sample,
                  (SELECT 1 FROM accounts a WHERE a.user_id = c.user_id)
                      AS has_account
           FROM legacy_claims c JOIN users u ON u.id = c.user_id
           WHERE c.user_id = ?""", (claim_id,)).fetchone()
    code = _normalise_claim_code(claim_code)
    if (row is None or row["used_at"] or row["has_account"]
            or row["is_sample"] or row["expires_at"] <= now
            or not check_password_hash(row["code_hash"], code)):
        if row is None:
            _dummy_check(code)
        raise _ClaimRejected()
    db.execute("UPDATE legacy_claims SET used_at = ? WHERE user_id = ?",
               (now, claim_id))
    return row["user_id"]


def _insert_new_user(db, display_name, now):
    for _ in range(20):
        user_id = _new_plastitrack_id()
        cur = db.execute(
            "INSERT OR IGNORE INTO users (id, display_name, is_sample, "
            "created_at) VALUES (?, ?, 0, ?)", (user_id, display_name, now))
        if cur.rowcount == 1:
            return user_id
    raise RuntimeError("Could not generate a unique PlastiTrack ID.")


def authenticate(db, username, password):
    """Check a username + password. Returns the account row, or raises
    AuthenticationError (same message whether the username exists or not)
    or RateLimitError."""
    if not isinstance(username, str) or not isinstance(password, str) \
            or not username.strip() or not password:
        raise ValidationError("Enter your username and password.", {
            "username": "required", "password": "required"})
    username = username.strip()
    if len(username) > 30 or len(password) > PASSWORD_MAX_LENGTH:
        raise AuthenticationError(SIGN_IN_FAILED)
    user_scope = "login-user:" + username.lower()
    ip_scope = "login-ip:" + _client_ip()
    _check_limit(db, user_scope, "AUTH_LOGIN_FAILS_PER_USERNAME",
                 TOO_MANY_SIGN_INS)
    _check_limit(db, ip_scope, "AUTH_LOGIN_FAILS_PER_IP", TOO_MANY_SIGN_INS)

    row = db.execute("SELECT * FROM accounts WHERE username = ?",
                     (username,)).fetchone()
    if row is None:
        _dummy_check(password)
        ok = False
    else:
        ok = check_password_hash(row["password_hash"], password)
    if not ok:
        _record(db, user_scope)
        _record(db, ip_scope)
        raise AuthenticationError(SIGN_IN_FAILED)
    _clear(db, user_scope)
    db.execute("UPDATE accounts SET last_login_at = ? WHERE user_id = ?",
               (_iso(_now()), row["user_id"]))
    db.commit()
    return _account_row(db, row["user_id"])


def change_password(db, user_id, current_password, new_password):
    row = _account_row(db, user_id)
    if row is None:
        raise AuthenticationError("Please sign in again.")
    if not isinstance(current_password, str) or not current_password:
        raise ValidationError("'current_password' is required.",
                              {"current_password": "required"})
    validate_password(new_password, row["username"], field="new_password")
    scope = "password-user:" + user_id
    _check_limit(db, scope, "AUTH_PASSWORD_FAILS_PER_USER",
                 "Too many wrong passwords. Please wait a few minutes and "
                 "try again.")
    if not check_password_hash(row["password_hash"], current_password):
        _record(db, scope)
        raise ForbiddenError("Your current password is not correct.")
    _clear(db, scope)
    if current_password == new_password:
        raise ValidationError("Choose a new password.", {
            "new_password": "must be different from your current password"})
    _set_password(db, user_id, new_password)
    return _account_row(db, user_id)


def _set_password(db, user_id, new_password):
    db.execute(
        "UPDATE accounts SET password_hash = ?, password_changed_at = ?, "
        "session_version = session_version + 1 WHERE user_id = ?",
        (_hash(new_password), _iso(_now()), user_id))
    db.commit()


def end_all_sessions(db, user_id):
    db.execute("UPDATE accounts SET session_version = session_version + 1 "
               "WHERE user_id = ?", (user_id,))
    db.commit()


# ------------------------------------------------------------ sessions ----

def start_session(row):
    session.clear()
    session.permanent = True
    session["uid"] = row["user_id"]
    session["sv"] = row["session_version"]


def current_account():
    """The signed-in account row for this request, or None. Cached on g."""
    if "pt_account" in g:
        return g.pt_account
    row = None
    uid, sv = session.get("uid"), session.get("sv")
    if isinstance(uid, str) and isinstance(sv, int):
        row = _account_row(get_db(), uid)
        if row is None or row["session_version"] != sv or row["is_sample"]:
            row = None
            session.clear()
    g.pt_account = row
    return row


def sign_out():
    row = current_account()
    if row is not None:
        end_all_sessions(get_db(), row["user_id"])
    session.clear()
    g.pt_account = None


def login_required(view):
    """Route decorator: 401 unless a student is signed in. Phase 2 applies
    this to every personal-data endpoint."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_account() is None:
            raise AuthenticationError("Please sign in to continue.")
        return view(*args, **kwargs)
    return wrapped


# --------------------------------------------- command-line (admin) use ----

def list_legacy_users(db):
    """Real users without an account (created with nicknames)."""
    rows = db.execute(
        """SELECT u.id, u.created_at,
                  (SELECT COUNT(*) FROM footprints f WHERE f.user_id = u.id)
                      AS footprints,
                  (SELECT COUNT(*) FROM user_challenges c
                   WHERE c.user_id = u.id) AS challenges,
                  (SELECT t.name FROM team_members m JOIN teams t
                   ON t.id = m.team_id WHERE m.user_id = u.id) AS team,
                  lc.expires_at AS claim_expires, lc.used_at AS claim_used
           FROM users u
           LEFT JOIN accounts a ON a.user_id = u.id
           LEFT JOIN legacy_claims lc ON lc.user_id = u.id
           WHERE a.user_id IS NULL AND u.is_sample = 0
           ORDER BY u.created_at, u.id""").fetchall()
    return [dict(r) for r in rows]


def create_claim_code(db, user_id, days=CLAIM_DAYS_DEFAULT):
    """Issue (or replace) a one-time claim code for an existing nickname.
    Returns (code, expires_at). The code is shown once and stored hashed."""
    user = models.get_user(db, user_id)
    if user is None:
        raise ValidationError("No user with PlastiTrack ID '%s'." % user_id)
    if user["is_sample"]:
        raise ValidationError("Sample users cannot be claimed.")
    if _account_row(db, user_id) is not None:
        raise ConflictError("'%s' already belongs to an account." % user_id)
    days = int(days)
    if not 1 <= days <= 90:
        raise ValidationError("--days must be between 1 and 90.")
    code = new_claim_code()
    now = _now()
    expires = _iso(now + timedelta(days=days))
    db.execute(
        """INSERT INTO legacy_claims (user_id, code_hash, created_at,
                                      expires_at, used_at)
           VALUES (?, ?, ?, ?, NULL)
           ON CONFLICT(user_id) DO UPDATE SET code_hash = excluded.code_hash,
               created_at = excluded.created_at,
               expires_at = excluded.expires_at, used_at = NULL""",
        (user_id, _hash(_normalise_claim_code(code)), _iso(now), expires))
    db.execute("DELETE FROM auth_attempts WHERE scope = ?",
               ("claim:" + user_id.lower(),))
    db.commit()
    return code, expires


def reset_password(db, username, new_password):
    """Admin reset (forgotten password). Signs the student out everywhere."""
    row = db.execute("SELECT * FROM accounts WHERE username = ?",
                     (username,)).fetchone()
    if row is None:
        raise ValidationError("No account with username '%s'." % username)
    validate_password(new_password, row["username"])
    _set_password(db, row["user_id"], new_password)
    _clear(db, "login-user:" + row["username"].lower())
    return row["user_id"]
