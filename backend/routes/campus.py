"""Campus Sustainability Challenge endpoints.

Public: the team list (names and sizes only), campus summary and
leaderboard. Everything about *your* team needs sign-in, and leader
actions need you to be that team's leader. No endpoint lists a team's
members or returns another student's records.
"""

from flask import Blueprint, jsonify

from ..database import get_db
from ..services import campus_service
from . import bool_arg, json_body, signed_in_user_id

bp = Blueprint("campus", __name__, url_prefix="/api/campus")


@bp.get("/teams")
def teams():
    return jsonify({"teams": campus_service.list_teams(get_db()),
                    "sample_note": campus_service.SAMPLE_NOTE})


@bp.post("/teams")
def create_team():
    """Body: {"name": "Green Warriors", "description": "..." (optional)}
    The signed-in student becomes the leader and first member; the
    response includes the team's join code."""
    body = json_body()
    user_id = signed_in_user_id(body.get("user_id"))
    team = campus_service.create_team(get_db(), body.get("name"),
                                      body.get("description"),
                                      leader_user_id=user_id)
    return jsonify(team), 201


@bp.post("/join")
def join():
    """Body: {"join_code": "ABCD2345"} - from the team leader.
    Joins the signed-in student only (nobody can enrol someone else)."""
    body = json_body()
    user_id = signed_in_user_id(body.get("user_id"))
    team, created = campus_service.join_with_code(get_db(), user_id,
                                                  body.get("join_code"))
    return jsonify(team), 201 if created else 200


@bp.get("/my-team")
def my_team():
    """Your own team (no member list), or {"team": null}."""
    user_id = signed_in_user_id()
    return jsonify({"team": campus_service.my_team(get_db(), user_id)})


@bp.get("/my-team/stats")
def my_team_stats():
    """Your team's aggregate figures and rank (same for leader and
    members); figures from fewer than 3 members are withheld."""
    return jsonify(campus_service.my_team_stats(get_db(),
                                                signed_in_user_id()))


@bp.post("/my-team/leave")
def leave():
    return jsonify(campus_service.leave_team(get_db(), signed_in_user_id()))


@bp.post("/my-team/new-code")
def new_code():
    """Leader only: replace the join code (the old one stops working)."""
    return jsonify(campus_service.new_code(get_db(), signed_in_user_id()))


@bp.post("/my-team/remove")
def remove_member():
    """Leader only. Body: {"username": "..."}. Also issues a new code."""
    body = json_body()
    return jsonify(campus_service.remove_member(
        get_db(), signed_in_user_id(), body.get("username")))


@bp.post("/my-team/leader")
def transfer():
    """Leader only. Body: {"username": "..."} - a member of your team."""
    body = json_body()
    return jsonify(campus_service.transfer_leadership(
        get_db(), signed_in_user_id(), body.get("username")))


@bp.post("/my-team/disband")
def disband():
    """Leader only. Body: {"confirm_name": "<the team's name>"}."""
    body = json_body()
    return jsonify(campus_service.disband_team(
        get_db(), signed_in_user_id(), body.get("confirm_name")))


@bp.get("/summary")
def summary():
    """Query: ?include_sample=false to hide sample-data teams."""
    return jsonify(campus_service.campus_summary(
        get_db(), include_sample=bool_arg("include_sample", True)))


@bp.get("/leaderboard")
def leaderboard():
    """Query: ?include_sample=false to hide sample-data teams."""
    return jsonify(campus_service.leaderboard(
        get_db(), include_sample=bool_arg("include_sample", True)))
