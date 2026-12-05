"""Normalized, provider-independent electricity data models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date, datetime
    from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Supply:
    """A supply point available to the authenticated Datadis account."""

    cups: str
    distributor_code: str
    point_type: int
    valid_from: date | None = None
    valid_to: date | None = None


@dataclass(frozen=True, slots=True)
class Contract:
    """A historical supply contract."""

    start_date: date | None
    end_date: date | None
    marketer: str
    distributor_code: str
    contracted_power_kw: tuple[Decimal, ...]


@dataclass(frozen=True, slots=True)
class ConsumptionReading:
    """One Datadis hourly import/export reading."""

    timestamp: datetime | None
    local_date: date
    local_time: str
    consumption_kwh: Decimal
    obtain_method: str
    local_occurrence: int = 0
    surplus_kwh: Decimal | None = None
    generation_kwh: Decimal | None = None
    self_consumption_kwh: Decimal | None = None
    tariff_period: str | None = None

    @property
    def is_real(self) -> bool:
        """Return whether the provider labels this reading as measured."""
        return self.obtain_method.casefold() == "real"

    @property
    def quality(self) -> str:
        """Describe only provider-observed quality and timestamp certainty."""
        if self.timestamp is None:
            return "unresolved_time"
        match self.obtain_method.casefold():
            case "real":
                return "measured"
            case "estimated":
                return "estimated"
            case _:
                return "unknown"


@dataclass(frozen=True, slots=True)
class MaximumDemand:
    """One reported maximum-demand reading."""

    timestamp: datetime
    value_kw: Decimal
    tariff_period: str | None = None
