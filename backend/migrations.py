"""
Versioned database migrations for PlastiTrack.

* The base tables (version 0) are still created by ``database.SCHEMA`` with
  CREATE TABLE IF NOT EXISTS, exactly as before.
* Every later change is a numbered migration below. SQLite's built-in
  ``PRAGMA user_version`` records which migrations a database file already
  has, so each one runs exactly once.
* Before the first pending migration is applied to a database that already
  contains data, a full copy is written to ``<database folder>/backups/``
  (SQLite's online backup API, so the copy is consistent).
* Each migration runs in one IMMEDIATE transaction together with the
  version bump: it is applied completely or not at all.
* Migrations only ADD tables, columns and indexes (plus filling in new
  columns). Nothing is dropped or rewritten, so existing users, footprints,
  challenges, streaks and teams are kept as they are.
"""

import os
import secrets
import sqlite3
from datetime import datetime, timezone

# Team join codes: 8 characters without look-alikes (no 0/O, 1/I/L).
JOIN_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
JOIN_CODE_LENGTH = 8


def new_join_code():
    return "".join(secrets.choice(JOIN_CODE_ALPHABET)
                   for _ in range(JOIN_CODE_LENGTH))


def _backfill_team_leaders_and_codes(conn):
    """Existing real teams get a join code, and their earliest-joined
    member who has an account becomes the leader (teams with no such
    member stay leaderless until an admin runs
    `python -m backend.manage team-leader`). Sample teams get neither:
    nobody can join them with a code."""
    teams = conn.execute(
        "SELECT id FROM teams WHERE is_sample = 0 AND join_code IS NULL"
    ).fetchall()
    for (team_id,) in teams:
        leader = conn.execute(
            """SELECT m.user_id FROM team_members m
               JOIN accounts a ON a.user_id = m.user_id
               WHERE m.team_id = ? ORDER BY m.joined_at, m.user_id
               LIMIT 1""", (team_id,)).fetchone()
        while True:
            code = new_join_code()
            if not conn.execute("SELECT 1 FROM teams WHERE join_code = ?",
                                (code,)).fetchone():
                break
        conn.execute("UPDATE teams SET join_code = ?, leader_user_id = ? "
                     "WHERE id = ?",
                     (code, leader[0] if leader else None, team_id))

MIGRATIONS = [
    (1, "Student accounts, legacy claim codes and sign-in rate limiting", [
        # One login per user. users.id stays the primary key everywhere and
        # is the student's PlastiTrack ID; this table only adds credentials.
        """CREATE TABLE IF NOT EXISTS accounts (
               user_id          TEXT PRIMARY KEY
                                REFERENCES users(id) ON DELETE CASCADE,
               username         TEXT NOT NULL UNIQUE COLLATE NOCASE,
               password_hash    TEXT NOT NULL,      -- scrypt, never plain text
               session_version  INTEGER NOT NULL DEFAULT 1,
               created_at       TEXT NOT NULL,
               last_login_at    TEXT,
               password_changed_at TEXT
           )""",
        # One-time codes that let the owner of an existing nickname (created
        # before accounts existed) attach it to a new account. Created only
        # from the command line (python -m backend.manage), stored hashed.
        """CREATE TABLE IF NOT EXISTS legacy_claims (
               user_id     TEXT PRIMARY KEY
                           REFERENCES users(id) ON DELETE CASCADE,
               code_hash   TEXT NOT NULL,
               created_at  TEXT NOT NULL,
               expires_at  TEXT NOT NULL,
               used_at     TEXT
           )""",
        # Failed sign-ins / claims and registrations, for rate limiting.
        # Kept in the database so limits survive restarts.
        """CREATE TABLE IF NOT EXISTS auth_attempts (
               id            INTEGER PRIMARY KEY AUTOINCREMENT,
               scope         TEXT NOT NULL,
               attempted_at  TEXT NOT NULL
           )""",
        """CREATE INDEX IF NOT EXISTS idx_auth_attempts_scope_time
               ON auth_attempts(scope, attempted_at)""",
    ]),
    (2, "Team leaders and join codes", [
        # The leader manages the team (join code, removing members, handing
        # over, disbanding) but can never see or change members' records.
        """ALTER TABLE teams ADD COLUMN leader_user_id TEXT
               REFERENCES users(id) ON DELETE SET NULL""",
        # Students join with this code instead of picking from a list.
        "ALTER TABLE teams ADD COLUMN join_code TEXT",
        """CREATE UNIQUE INDEX IF NOT EXISTS idx_teams_join_code
               ON teams(join_code)""",
        _backfill_team_leaders_and_codes,
    ]),
]

LATEST_VERSION = MIGRATIONS[-1][0]


def current_version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _has_data(conn):
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in ("users", "footprints", "teams", "user_challenges"):
        if table in tables and conn.execute(
                "SELECT 1 FROM %s LIMIT 1" % table).fetchone():
            return True
    return False


def backup_database(conn, db_path, label):
    """Write a consistent copy of the database next to it; return its path."""
    folder = os.path.join(os.path.dirname(os.path.abspath(db_path)),
                          "backups")
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    base = os.path.splitext(os.path.basename(db_path))[0]
    target = os.path.join(folder, "%s-%s-%s.db" % (base, stamp, label))
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()
    return target


def migrate(conn, db_path):
    """Apply all pending migrations. Returns a list of what was done:
    [{"version": 1, "name": ..., "backup": path-or-None}, ...]."""
    start = current_version(conn)
    pending = [m for m in MIGRATIONS if m[0] > start]
    if not pending:
        return []
    if conn.in_transaction:
        conn.commit()
    backup = (backup_database(conn, db_path, "before-v%d" % pending[0][0])
              if _has_data(conn) else None)
    applied = []
    for version, name, statements in pending:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Another process may have migrated in the meantime.
            if current_version(conn) >= version:
                conn.rollback()
                continue
            for step in statements:
                if callable(step):       # a data step written in Python
                    step(conn)
                else:
                    conn.execute(step)
            conn.execute("PRAGMA user_version = %d" % version)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        applied.append({"version": version, "name": name,
                        "backup": backup if not applied else None})
    return applied
