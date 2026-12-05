"""Provider contract for normalized electricity data."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import date

    from ..models import ConsumptionReading, Contract, MaximumDemand, Supply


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
