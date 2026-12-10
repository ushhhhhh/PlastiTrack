"""HTTP route blueprints and small request helpers shared by them."""

from flask import request

from ..errors import ValidationError


def json_body():
    """Return the request's JSON object or raise a 400 ValidationError."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError(
            "Request body must be a JSON object (send the header "
            "'Content-Type: application/json').")
    return data


def bool_arg(name, default):
    raw = request.args.get(name)
    if raw is None:
        return default
    if raw.lower() in ("1", "true", "yes"):
        return True
    if raw.lower() in ("0", "false", "no"):
        return False
    raise ValidationError("Invalid '%s'." % name,
                          {name: "must be true or false"})


def signed_in_user_id(requested=None, required=True):
    """The PlastiTrack ID of the signed-in student - the ONLY user a
    personal-data request may read or change.

    * Not signed in -> 401 (also when a user_id is named: whether that
      user exists is never revealed).
    * A user_id in the request is still accepted for compatibility, but it
      must be the signed-in student's own; anyone else's -> 403.
    * required=False lets public endpoints (the challenge catalogue) work
      for visitors: returns None when nobody is signed in and no user_id
      was named.
    """
    from ..errors import AuthenticationError, ForbiddenError
    from ..services import auth_service

    account = auth_service.current_account()
    named = requested not in (None, "")
    if account is None:
        if required or named:
            raise AuthenticationError("Please sign in to continue.")
        return None
    if named and requested != account["user_id"]:
        raise ForbiddenError("You can only access your own records.")
    return account["user_id"]
