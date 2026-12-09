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
