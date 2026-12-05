"""Typed errors raised by the CNMC simulator adapter."""


class CNMCError(Exception):
    """Base error for CNMC requests and responses."""


class CNMCConnectionError(CNMCError):
    """CNMC could not be reached or returned a failed response."""


class CNMCRateLimitError(CNMCError):
    """CNMC rate-limited a request."""


class CNMCInvalidResponse(CNMCError):
    """CNMC returned data that does not match the observed response shape."""


class CNMCIncompleteConsumption(CNMCError):
    """The selected billing period lacks complete measured hourly data."""
