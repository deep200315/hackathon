"""Request errors shared by every service; app.main turns them into 400 and 404 responses."""


class BadRequest(ValueError):
    """The request names a bad time, size or range (HTTP 400)."""


class NotFound(LookupError):
    """The request names something that does not exist (HTTP 404)."""
