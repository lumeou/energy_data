"""Typed errors raised by the Datadis adapter."""

from __future__ import annotations

from ..provider import (
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
)


class DatadisError(EnergyDataProviderError):
    """Base error for Datadis requests and responses."""


class DatadisAuthenticationError(
    DatadisError, EnergyDataProviderAuthenticationError
):
    """Datadis rejected the credentials."""


class DatadisConnectionError(DatadisError, EnergyDataProviderConnectionError):
    """Datadis could not be reached or returned a failed response."""


class DatadisRateLimitError(DatadisError, EnergyDataProviderRateLimitError):
    """Datadis rate-limited a request."""

    def __init__(self) -> None:
        """Initialize the rate-limit error."""
        super().__init__("Datadis rate limit reached; wait before retrying.")


class DatadisInvalidResponse(DatadisError, EnergyDataProviderInvalidResponseError):
    """Datadis returned data that does not match the observed contract."""
