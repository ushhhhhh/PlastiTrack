"""Plastic Impact Passport endpoint."""

from flask import Blueprint, jsonify, request

from ..database import get_db
from ..services import passport_service
from . import signed_in_user_id

bp = Blueprint("passport", __name__, url_prefix="/api")


@bp.get("/passport")
def passport():
    """Your own Impact Passport (needs sign-in)."""
    user_id = signed_in_user_id(request.args.get("user_id"))
    return jsonify(passport_service.get_passport(get_db(), user_id))
