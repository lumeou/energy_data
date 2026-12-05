"""Typed errors raised by the Datadis adapter."""

from __future__ import annotations


class DatadisError(Exception):
    """Base error for Datadis requests and responses."""


class DatadisAuthenticationError(DatadisError):
    """Datadis rejected the credentials."""


class DatadisConnectionError(DatadisError):
    """Datadis could not be reached or returned a failed response."""


class DatadisRateLimitError(DatadisError):
    """Datadis rate-limited a request."""

    def __init__(self) -> None:
        """Initialize the rate-limit error."""
        super().__init__("Datadis rate limit reached; wait before retrying.")


class DatadisInvalidResponse(DatadisError):
    """Datadis returned data that does not match the observed contract."""
