"""
Administration commands for PlastiTrack (run on the server computer only).

    python -m backend.manage legacy-list
        Nicknames created before accounts existed, with their data counts.

    python -m backend.manage claim-code <plastitrack_id> [--days 14]
        Create a ONE-TIME code that lets the owner of that nickname attach it
        to a new account ("I already have a PlastiTrack ID" when
        registering). Hand it over in person. The code is shown only once
        and stored hashed; running the command again replaces it.

    python -m backend.manage reset-password <username> [--password P]
        Forgotten password. Without --password a random temporary password
        is generated and printed. The student is signed out everywhere.

    python -m backend.manage team-list
        Every team with its join code, leader and size.

    python -m backend.manage team-leader <team_id> <username>
        Make a member the team's leader (for teams from before leaders
        existed, or when a leader has left college).

    python -m backend.manage migrate
        Apply pending database migrations now (they also run automatically
        when the server starts). A backup is made first if data exists.

    python -m backend.manage backup
        Write a consistent copy of the database to <database folder>/
        backups/ (safe while the server is running). Old backups are never
        deleted automatically.

    python -m backend.manage check [--host 0.0.0.0]
        Deployment self-check (database, secret key, HTTPS, OneDrive,
        backups) for running the server on that address. Exit code 1 if
        there is a problem.

The database used is PLASTITRACK_DB if set, else database/plastitrack.db.
"""

import argparse
import os
import secrets
import sys

from . import deploy_check, migrations
from .app import create_app
from .database import get_db, get_db_path
from .errors import ConflictError, NotFoundError, ValidationError
from .services import auth_service, campus_service


def _temporary_password():
    alphabet = "23456789abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4))
                    for _ in range(4))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m backend.manage",
                                     description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("legacy-list", help="list nicknames without an account")
    claim = sub.add_parser("claim-code", help="one-time code for a nickname")
    claim.add_argument("plastitrack_id")
    claim.add_argument("--days", type=int,
                       default=auth_service.CLAIM_DAYS_DEFAULT)
    reset = sub.add_parser("reset-password", help="reset a forgotten password")
    reset.add_argument("username")
    reset.add_argument("--password")
    sub.add_parser("team-list", help="teams with join codes and leaders")
    leader = sub.add_parser("team-leader", help="set a team's leader")
    leader.add_argument("team_id", type=int)
    leader.add_argument("username")
    sub.add_parser("migrate", help="apply pending database migrations")
    sub.add_parser("backup", help="copy the database to the backups folder")
    check = sub.add_parser("check", help="deployment self-check")
    check.add_argument("--host", default="0.0.0.0",
                       help="address the server will listen on")
    args = parser.parse_args(argv)

    app = create_app()                 # also applies pending migrations
    with app.app_context():
        db = get_db()
        try:
            if args.command == "legacy-list":
                rows = auth_service.list_legacy_users(db)
                if not rows:
                    print("No nicknames without an account.")
                for r in rows:
                    claim_state = ("claimed" if r["claim_used"] else
                                   "code expires " + r["claim_expires"]
                                   if r["claim_expires"] else "no code yet")
                    print("%-24s footprints=%-3d challenges=%-2d team=%s  (%s)"
                          % (r["id"], r["footprints"], r["challenges"],
                             r["team"] or "-", claim_state))
            elif args.command == "claim-code":
                code, expires = auth_service.create_claim_code(
                    db, args.plastitrack_id, args.days)
                print("Claim code for '%s': %s" % (args.plastitrack_id, code))
                print("Valid once, until %s (UTC). It is not shown again."
                      % expires)
            elif args.command == "reset-password":
                password = args.password or _temporary_password()
                auth_service.reset_password(db, args.username, password)
                print("Password for '%s' reset. The student has been signed "
                      "out everywhere." % args.username)
                if not args.password:
                    print("Temporary password: %s" % password)
                    print("Ask the student to change it after signing in.")
            elif args.command == "team-list":
                rows = campus_service.admin_list_teams(db)
                if not rows:
                    print("No teams yet.")
                for r in rows:
                    print("%-4d %-30s code=%-9s leader=%-20s members=%d%s"
                          % (r["id"], r["name"], r["join_code"] or "-",
                             r["leader_username"] or "(none)",
                             r["member_count"],
                             "  [sample]" if r["is_sample"] else ""))
            elif args.command == "team-leader":
                name = campus_service.admin_set_leader(db, args.team_id,
                                                       args.username)
                print("'%s' now leads '%s'." % (args.username, name))
            elif args.command == "migrate":
                print("Database %s is up to date." % get_db_path(app))
            elif args.command == "backup":
                path = migrations.backup_database(db, get_db_path(app),
                                                  "manual")
                print("Backup written: %s (%d KB)"
                      % (path, os.path.getsize(path) // 1024))
            elif args.command == "check":
                results = deploy_check.run_checks(app, host=args.host)
                deploy_check.print_checks(results)
                if deploy_check.has_problems(results):
                    return 1
        except (ValidationError, ConflictError, NotFoundError) as exc:
            print("Error: %s" % exc.message, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
