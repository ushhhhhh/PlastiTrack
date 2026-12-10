"""Application error types. Each one maps to an HTTP status in app.py."""

from .calculations import ValidationError  # noqa: F401  (400 Bad Request)


class NotFoundError(LookupError):
    """404 Not Found."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class ConflictError(RuntimeError):
    """409 Conflict - the request clashes with the current state."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class AuthenticationError(RuntimeError):
    """401 Unauthorized - not signed in, or wrong username/password."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class ForbiddenError(RuntimeError):
    """403 Forbidden - signed in (or not), but this request is not allowed."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class RateLimitError(RuntimeError):
    """429 Too Many Requests - e.g. too many failed sign-in attempts."""

    def __init__(self, message, retry_after_seconds):
        super().__init__(message)
        self.message = message
        self.retry_after = max(1, int(retry_after_seconds))


class AccountChangedError(ConflictError):
    """409 Conflict with reason "account_changed": the page says it shows
    one student (X-PlastiTrack-User header) but the browser is now signed
    in as another, e.g. after signing in as someone else in another tab.
    Nothing is read or changed; the page reloads the current account."""

    REASON = "account_changed"
