"""Student account endpoints: register, sign in, sign out, who am I,
change password. See services/auth_service.py for the rules."""

from flask import Blueprint, jsonify

from ..database import get_db
from ..services import auth_service
from . import json_body

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.after_request
def no_store(response):
    # Account responses must never be cached by the browser or a proxy.
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/register")
def register():
    """Body: {"username", "password", "display_name" (optional),
              "claim_id" + "claim_code" (optional: take over an existing
              nickname with a one-time code from the coordinator)}
    201 + signed in. 400 invalid, 403 bad claim, 409 username taken,
    429 too many attempts."""
    body = json_body()
    row = auth_service.register(
        get_db(), body.get("username"), body.get("password"),
        display_name=body.get("display_name"),
        claim_id=body.get("claim_id"), claim_code=body.get("claim_code"))
    auth_service.start_session(row)
    return jsonify({"authenticated": True,
                    "user": auth_service.user_to_public(row)}), 201


@bp.post("/login")
def login():
    """Body: {"username", "password"}. 401 wrong details, 429 rate limit."""
    body = json_body()
    row = auth_service.authenticate(get_db(), body.get("username"),
                                    body.get("password"))
    auth_service.start_session(row)
    return jsonify({"authenticated": True,
                    "user": auth_service.user_to_public(row)})


@bp.post("/logout")
def logout():
    """Signs this account out everywhere (all older session cookies stop
    working). Safe to call when not signed in."""
    auth_service.sign_out()
    return jsonify({"authenticated": False})


@bp.get("/me")
def me():
    """Who is signed in? Always 200, so pages can check quietly."""
    row = auth_service.current_account()
    return jsonify({"authenticated": row is not None,
                    "user": auth_service.user_to_public(row) if row else None})


@bp.post("/password")
@auth_service.login_required
def change_password():
    """Body: {"current_password", "new_password"}. Other devices are signed
    out; this one stays signed in."""
    body = json_body()
    row = auth_service.change_password(
        get_db(), auth_service.current_account()["user_id"],
        body.get("current_password"), body.get("new_password"))
    auth_service.start_session(row)
    return jsonify({"authenticated": True,
                    "user": auth_service.user_to_public(row),
                    "message": "Password changed. Other devices have been "
                               "signed out."})
