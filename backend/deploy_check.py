"""
Deployment self-check: is this PlastiTrack set up safely for a class?

Used by ``python -m backend.manage check`` and printed by the production
server (``python -m backend.serve``) every time it starts. Each result is
(level, message):

* "ok"      - fine.
* "warn"    - works, but should be fixed before real students use it.
* "problem" - would break sign-in or data; the production server refuses
              to start until it is fixed.

Nothing here prints or logs a secret: only where things are.
"""

import glob
import os
import pathlib
import sqlite3
from datetime import datetime, timezone

from . import database, migrations

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
BACKUP_MAX_AGE_DAYS = 7


def is_local(host):
    return host in LOCAL_HOSTS


def inside_onedrive(path):
    """True if the path is inside a OneDrive (or other synced) folder."""
    full = os.path.normcase(os.path.abspath(path))
    roots = [os.environ.get(k) for k in
             ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")]
    for root in roots:
        if root and full.startswith(
                os.path.normcase(os.path.abspath(root)) + os.sep):
            return True
    # Default OneDrive folder names: "OneDrive" or "OneDrive - <Org>".
    parts = full.replace("/", os.sep).split(os.sep)
    return any(p.lower() == "onedrive" or p.lower().startswith("onedrive - ")
               for p in parts)


def latest_backup(db_path):
    """(path, age in days) of the newest backup, or (None, None)."""
    folder = os.path.join(os.path.dirname(os.path.abspath(db_path)),
                          "backups")
    files = glob.glob(os.path.join(folder, "*.db"))
    if not files:
        return None, None
    newest = max(files, key=os.path.getmtime)
    age = (datetime.now(timezone.utc).timestamp()
           - os.path.getmtime(newest)) / 86400
    return newest, age


def run_checks(app, host="0.0.0.0", https_proxy=None):
    """Check the app as it would run on `host`. https_proxy: whether an
    HTTPS proxy is in front (default: PROXY_HOPS > 0)."""
    cfg = app.config
    db_path = database.get_db_path(app)
    hops = cfg.get("PROXY_HOPS", 0)
    if https_proxy is None:
        https_proxy = hops > 0
    public = not is_local(host)
    results = []

    # Database: present, every table there, schema up to date.
    try:
        # Read-only, and never creates a missing file. as_uri() encodes
        # characters such as '#' or '?' that would otherwise cut the path.
        conn = sqlite3.connect(
            pathlib.Path(os.path.abspath(db_path)).as_uri() + "?mode=ro",
            uri=True)
        try:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = migrations.current_version(conn)
        finally:
            conn.close()
        if not database.REQUIRED_TABLES <= tables:
            results.append(("problem", "The database is missing tables: %s"
                            % db_path))
        elif version != migrations.LATEST_VERSION:
            results.append(("problem", "The database is at version %d, not "
                            "%d. Run: python -m backend.manage migrate"
                            % (version, migrations.LATEST_VERSION)))
        else:
            results.append(("ok", "Database ready (version %d): %s"
                            % (version, db_path)))
    except sqlite3.Error as exc:
        results.append(("problem", "Cannot open the database %s (%s)."
                        % (db_path, exc)))

    if inside_onedrive(db_path):
        results.append(("warn", "The database is inside a OneDrive folder. "
                        "OneDrive can lock or sync the file while the "
                        "server writes to it, which can create conflict "
                        "copies or damage it. Set PLASTITRACK_DB to a "
                        "folder outside OneDrive, e.g. "
                        "C:\\PlastiTrack-data\\plastitrack.db."))

    # Secret key that signs session cookies.
    source = cfg.get("SECRET_KEY_SOURCE", "")
    if source == "environment":
        results.append(("ok", "Secret key comes from PLASTITRACK_SECRET_KEY."))
    elif source.startswith("file:"):
        key_file = source[len("file:"):]
        if inside_onedrive(key_file):
            results.append(("warn", "The secret key file %s is inside a "
                            "OneDrive folder, so it is copied to the cloud. "
                            "Anyone who gets it can forge sign-ins. Set "
                            "PLASTITRACK_SECRET_KEY (or move the database "
                            "folder) instead." % key_file))
        elif public:
            results.append(("warn", "The secret key is kept in %s. For a "
                            "class, set PLASTITRACK_SECRET_KEY instead, so "
                            "it is not stored next to the data." % key_file))
        else:
            results.append(("ok", "Secret key file: %s" % key_file))
    else:
        results.append(("ok", "Secret key set in the app configuration."))

    # HTTPS and the session cookie.
    secure = bool(cfg.get("SESSION_COOKIE_SECURE"))
    if secure and not https_proxy:
        results.append(("problem", "PLASTITRACK_SECURE_COOKIES=1 but no "
                        "HTTPS proxy is set (PLASTITRACK_PROXY_HOPS). This "
                        "server speaks plain HTTP, so browsers would never "
                        "send the sign-in cookie and nobody could sign in."))
    elif https_proxy and not secure:
        results.append(("warn", "Behind an HTTPS proxy, also set "
                        "PLASTITRACK_SECURE_COOKIES=1 so the sign-in cookie "
                        "is never sent over plain HTTP."))
    elif public and not https_proxy:
        results.append(("warn", "Serving on %s over plain HTTP: passwords "
                        "and sign-in cookies travel unencrypted across the "
                        "network. Fine for a short demo on a trusted "
                        "network; for real use put an HTTPS proxy in front "
                        "(see README, 'Deploying for a class')." % host))
    else:
        results.append(("ok", "HTTPS proxy with Secure cookies."
                        if https_proxy else
                        "Only reachable from this computer (%s)." % host))

    if hops and public:
        results.append(("warn", "PLASTITRACK_PROXY_HOPS is set but the "
                        "server listens on %s. Listen on 127.0.0.1 so only "
                        "the proxy can reach it; otherwise anyone can fake "
                        "their address and dodge the sign-in limits."
                        % host))

    if os.environ.get("FLASK_DEBUG") == "1":
        results.append(("warn", "FLASK_DEBUG=1 is set. The production "
                        "server ignores it, but never use the development "
                        "server (python -m backend.app) for a class."))

    newest, age = latest_backup(db_path)
    if newest is None:
        results.append(("warn", "No backup yet. Run: python -m "
                        "backend.manage backup"))
    elif age > BACKUP_MAX_AGE_DAYS:
        results.append(("warn", "The newest backup is %d days old. Run: "
                        "python -m backend.manage backup" % age))
    else:
        results.append(("ok", "Newest backup: %s" % os.path.basename(newest)))
    return results


def print_checks(results, out=None):
    import sys
    out = out or sys.stdout
    marks = {"ok": "  ok     ", "warn": "  WARN   ", "problem": "  PROBLEM"}
    for level, message in results:
        print("%s %s" % (marks[level], message), file=out)


def has_problems(results):
    return any(level == "problem" for level, _ in results)
