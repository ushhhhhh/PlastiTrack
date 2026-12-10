"""Weekly footprint history endpoints. All of them need a signed-in
student and only ever touch that student's own records."""

from flask import Blueprint, jsonify, request

from ..database import get_db
from ..services import footprint_service
from . import json_body, signed_in_user_id

bp = Blueprint("history", __name__, url_prefix="/api/history")


@bp.post("")
def save():
    """Body: {"quantities": {...}, "display_name": "Riya" (optional),
              "user_id": own PlastiTrack ID (optional, legacy)}
    Saved for the signed-in student. The server recalculates the
    footprint itself before saving."""
    body = json_body()
    user_id = signed_in_user_id(body.get("user_id"))
    record, result = footprint_service.save_calculation(
        get_db(), user_id, body.get("quantities"),
        display_name=body.get("display_name"))
    return jsonify({"record": record, "calculation": result}), 201


@bp.get("")
def history():
    """Query: ?limit=50 (newest first). Your own records only."""
    user_id = signed_in_user_id(request.args.get("user_id"))
    return jsonify(footprint_service.get_history(
        get_db(), user_id, request.args.get("limit")))


@bp.get("/comparison")
def comparison():
    """Your latest vs. previous footprint."""
    user_id = signed_in_user_id(request.args.get("user_id"))
    return jsonify(footprint_service.compare_latest(get_db(), user_id))
