"""Provider contract for normalized electricity data."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import date
    from zoneinfo import ZoneInfo

    from aiohttp import ClientSession

    from ..models import (
        ConsumptionReading,
        Contract,
        MaximumDemand,
        Supply,
    )


class EnergyDataProviderError(Exception):
    """Base error for provider operations."""


class EnergyDataProviderAuthenticationError(EnergyDataProviderError):
    """Provider rejected the configured credentials."""


class EnergyDataProviderConnectionError(EnergyDataProviderError):
    """Provider could not be reached or returned a failed response."""


class EnergyDataProviderRateLimitError(EnergyDataProviderConnectionError):
    """Provider rate-limited a request."""


class EnergyDataProviderInvalidResponseError(EnergyDataProviderError):
    """Provider returned a response that does not match its adapter contract."""


class EnergyDataProvider(Protocol):
    """An electricity-data provider supported by the integration."""

    async def async_authenticate(self) -> None:
        """Authenticate and raise a typed error when access is rejected."""

    async def async_get_supplies(self) -> list[Supply]:
        """Return supplies available to the account."""

    async def async_get_contracts(self, supply: Supply) -> list[Contract]:
        """Return contract history for a supply."""

    async def async_get_consumption(
        self, supply: Supply, start_date: date, end_date: date
    ) -> list[ConsumptionReading]:
        """Return hourly readings for a supply and inclusive date range."""

    async def async_get_maximum_demand(
        self, supply: Supply, start_date: date, end_date: date
    ) -> list[MaximumDemand]:
        """Return maximum-demand readings for a supply and inclusive range."""

    def oldest_supported_date(self, today: date) -> date:
        """Return the earliest date the provider allows the integration to request."""


def create_energy_data_provider(
    session: ClientSession,
    username: str,
    password: str,
    timezone: ZoneInfo,
) -> EnergyDataProvider:
    """Create the configured provider through the integration's provider boundary."""
    from .datadis.client import DatadisClient

    return DatadisClient(session, username, password, timezone)
