"""
PlastiTrack Flask application.

Run from the project root (the folder that contains index.html):

    python -m backend.app

Then open http://127.0.0.1:5000/ for the original frontend (served
unchanged) and http://127.0.0.1:5000/api/health for the API.

This is the development server. To run PlastiTrack for a class, use the
production server instead: python -m backend.serve (see README,
"Deploying for a class").
"""

import logging
import os
import secrets
import sqlite3
from datetime import timedelta

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import database
from .calculations import DATASET_VERSION
from .errors import (AuthenticationError, ConflictError, ForbiddenError,
                     NotFoundError, RateLimitError, ValidationError)
from .routes import auth, campus, challenges, footprint, history, passport

API_VERSION = "1.0"

# Only these files from the project root are served. This keeps the
# database, backend code and .git folder private while letting the
# original frontend run from the same local server without modification.
FRONTEND_FILES = {"index.html", "style.css", "script.js",
                  "api.js", "integration.js", "integration.css",
                  "report.js", "report.css", "nav.js", "site.css"}


def create_app(config=None):
    # static_folder=None: we serve the frontend through an explicit
    # allow-list instead of exposing a whole folder.
    app = Flask(__name__, static_folder=None)
    app.config.update(
        DATABASE=os.environ.get("PLASTITRACK_DB", database.DEFAULT_DB_PATH),
        # Every legitimate request body is well under 1 KB; anything bigger
        # than 64 KB is rejected with 413 before it is parsed.
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    app.json.sort_keys = False
    app.config.update(
        # Signed session cookie: not readable by JavaScript, not sent with
        # cross-site POSTs, expires after 14 days.
        SESSION_COOKIE_NAME="plastitrack_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Set PLASTITRACK_SECURE_COOKIES=1 when the site is served over
        # HTTPS (the cookie is then never sent over plain HTTP).
        SESSION_COOKIE_SECURE=os.environ.get(
            "PLASTITRACK_SECURE_COOKIES") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
        # Extra origins allowed to send POST requests (normally none: the
        # page and the API are served by this same server).
        TRUSTED_ORIGINS=[],
        # Number of reverse proxies in front of this server (e.g. 1 for an
        # HTTPS proxy such as Caddy or nginx). 0 = none: X-Forwarded-*
        # headers are ignored, so nobody can fake their address.
        PROXY_HOPS=_int_env("PLASTITRACK_PROXY_HOPS", 0),
    )
    if config:
        app.config.update(config)
    _configure_secret_key(app)
    if app.config["PROXY_HOPS"]:
        # Trust exactly that many proxies for the client address, scheme
        # and host: per-address sign-in limits and the cross-site check
        # then see the real student and the real https:// address.
        hops = app.config["PROXY_HOPS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops,
                                x_host=hops)

    database.init_app(app)
    for module in (footprint, history, challenges, passport, campus, auth):
        app.register_blueprint(module.bp)
    _register_error_handlers(app)
    _register_origin_check(app)
    _register_frontend(app)

    @app.get("/api/health")
    def health():
        try:
            found = {r[0] for r in database.get_db().execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            db_status = ("ok" if database.REQUIRED_TABLES <= found
                         else "missing_tables")
        except Exception:  # pragma: no cover - only if the file is broken
            app.logger.exception("Database health check failed")
            db_status = "error"
        status = 200 if db_status == "ok" else 503
        return jsonify({"status": "ok" if status == 200 else "degraded",
                        "database": db_status, "api_version": API_VERSION,
                        "dataset_version": DATASET_VERSION}), status

    return app


def _configure_secret_key(app):
    """The key that signs session cookies. Order: explicit config, the
    PLASTITRACK_SECRET_KEY environment variable (use this when deploying),
    else a random key generated once and kept in a '.secret_key' file next
    to the database (handy for local use; never committed to git)."""
    if app.config.get("SECRET_KEY"):
        app.config.setdefault("SECRET_KEY_SOURCE", "config")
        return
    key = os.environ.get("PLASTITRACK_SECRET_KEY")
    if key:
        if len(key) < 32:
            raise RuntimeError("PLASTITRACK_SECRET_KEY must be at least 32 "
                               "characters long.")
        app.config["SECRET_KEY"] = key
        app.config["SECRET_KEY_SOURCE"] = "environment"
        return
    folder = os.path.dirname(os.path.abspath(database.get_db_path(app)))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, ".secret_key")
    try:
        with open(path, "r", encoding="ascii") as handle:
            key = handle.read().strip()
    except FileNotFoundError:
        key = ""
    if len(key) < 32:
        key = secrets.token_hex(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(key)
    app.config["SECRET_KEY"] = key
    app.config["SECRET_KEY_SOURCE"] = "file:" + path


def _int_env(name, default):
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError("%s must be a whole number." % name)
    if value < 0:
        raise RuntimeError("%s must not be negative." % name)
    return value


def _register_origin_check(app):
    """Cross-site request forgery protection (with SameSite=Lax cookies):
    a state-changing /api request that comes from another website's page
    (its Origin header names a different site) is refused."""
    @app.before_request
    def check_origin():
        if request.method in ("GET", "HEAD", "OPTIONS")                 or not request.path.startswith("/api/"):
            return None
        origin = request.headers.get("Origin")
        if origin is None:
            return None            # not sent by a browser page (curl, tests)
        own = request.host_url.rstrip("/")
        if origin == own or origin in app.config["TRUSTED_ORIGINS"]:
            return None
        return _error(403, "Requests from other websites are not allowed.")

    @app.after_request
    def no_store_api(response):
        # API answers can contain a student's personal records: never let a
        # shared browser or a proxy keep a copy.
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _error(status, message, details=None, reason=None):
    body = {"error": message, "status": status}
    if details:
        body["details"] = details
    if reason:
        body["reason"] = reason   # machine-readable, e.g. "account_changed"
    return jsonify(body), status


def _register_error_handlers(app):
    @app.errorhandler(ValidationError)
    def handle_validation(exc):
        return _error(400, exc.message, exc.errors)

    @app.errorhandler(NotFoundError)
    def handle_not_found(exc):
        return _error(404, exc.message)

    @app.errorhandler(ConflictError)
    def handle_conflict(exc):
        return _error(409, exc.message,
                      reason=getattr(exc, "REASON", None))

    @app.errorhandler(AuthenticationError)
    def handle_unauthenticated(exc):
        return _error(401, exc.message)

    @app.errorhandler(ForbiddenError)
    def handle_forbidden(exc):
        return _error(403, exc.message)

    @app.errorhandler(RateLimitError)
    def handle_rate_limit(exc):
        response, status = _error(429, exc.message)
        response.headers["Retry-After"] = str(exc.retry_after)
        return response, status

    @app.errorhandler(HTTPException)
    def handle_http(exc):
        return _error(exc.code, exc.description)

    # Safety nets. The services already prevent these, but if a database
    # constraint is ever hit the client gets a clear JSON answer, not a 500.
    @app.errorhandler(sqlite3.IntegrityError)
    def handle_integrity(exc):
        app.logger.warning("Integrity error: %s", exc)
        return _error(409, "The request conflicts with existing data.")

    @app.errorhandler(sqlite3.OperationalError)
    def handle_operational(exc):
        if "locked" in str(exc).lower() or "busy" in str(exc).lower():
            return _error(503, "The database is busy. Please try again.")
        app.logger.exception("Database error")
        return _error(500, "Internal server error.")

    @app.errorhandler(Exception)
    def handle_unexpected(exc):
        app.logger.exception("Unhandled error")
        return _error(500, "Internal server error.")


def _register_frontend(app):
    root = database.PROJECT_ROOT

    def make_view(filename):
        def view():
            return send_from_directory(root, filename)
        view.__name__ = "frontend_" + filename.replace(".", "_")
        return view

    # One explicit route per file (no catch-all), so unknown paths are a
    # 404 and wrong methods on /api routes are still a proper 405.
    app.add_url_rule("/", "frontend_root", make_view("index.html"),
                     methods=["GET"])
    for name in sorted(FRONTEND_FILES):
        app.add_url_rule("/" + name, view_func=make_view(name),
                         methods=["GET"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    application = create_app()
    print("PlastiTrack running at http://127.0.0.1:5000/")
    print("Database:", application.config["DATABASE"])
    # 127.0.0.1 = only reachable from this laptop.
    application.run(host="127.0.0.1", port=5000,
                    debug=os.environ.get("FLASK_DEBUG") == "1")
