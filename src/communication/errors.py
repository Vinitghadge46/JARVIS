"""Sanitized transport failures; no raw network exception text."""

class TransportError(Exception):
    """Base class for communication failures."""


class AuthenticationError(TransportError):
    """HTTP authentication or access rejection."""


class NetworkError(TransportError):
    """Connection or response transfer failed."""


class TransportTimeout(NetworkError):
    """A socket operation timed out."""


class ResponseTooLarge(TransportError):
    """Response exceeds the configured byte limit."""


class HTTPStatusError(TransportError):
    """Non-success HTTP status, without response body or headers."""

    def __init__(self, status: int):
        self.status = status
        super().__init__(f"HTTP request rejected (status {status})")
