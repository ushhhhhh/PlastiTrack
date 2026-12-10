"""Eco Challenge endpoints. The catalogue is public; joining, check-ins
and progress belong to the signed-in student only."""

from flask import Blueprint, jsonify, request

from ..database import get_db
from ..services import challenge_service
from . import json_body, signed_in_user_id

bp = Blueprint("challenges", __name__, url_prefix="/api/challenges")


@bp.get("")
def list_all():
    """The catalogue. When signed in, your own status and streaks are
    added. (A user_id other than your own -> 403.)"""
    user_id = signed_in_user_id(request.args.get("user_id"), required=False)
    return jsonify(challenge_service.list_challenges(get_db(), user_id))


@bp.post("/join")
def join():
    """Body: {"challenge_id": 1 or "slug"}"""
    body = json_body()
    user_id = signed_in_user_id(body.get("user_id"))
    entry, created = challenge_service.join_challenge(
        get_db(), user_id, body.get("challenge_id"))
    return jsonify(entry), 201 if created else 200


def _check_in_response():
    body = json_body()
    user_id = signed_in_user_id(body.get("user_id"))
    db = get_db()
    result = challenge_service.check_in(db, user_id, body.get("challenge_id"))
    progress = challenge_service.get_progress(db, user_id)
    return dict(result, badges=progress["badges"],
                completed_count=progress["completed_count"],
                note=challenge_service.SELF_REPORTED_NOTE)


@bp.post("/checkin")
def checkin():
    """Today's daily check-in for a joined challenge (self-reported).
    Body: {"challenge_id": 1 or "slug"}
    201 on success; 409 if not joined, already completed, or already
    checked in today (one check-in per calendar day, server date)."""
    return jsonify(_check_in_response()), 201


@bp.post("/complete")
def complete():
    """Kept for API compatibility: same as /checkin (records today's
    check-in; the challenge completes after 7 consecutive days).
    Body: {"challenge_id": 1 or "slug"}"""
    return jsonify(_check_in_response())


@bp.get("/progress")
def progress():
    """Your joined/completed challenges and badges."""
    user_id = signed_in_user_id(request.args.get("user_id"))
    return jsonify(challenge_service.get_progress(get_db(), user_id))
