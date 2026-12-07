"""Normalized electricity models with minimal adapter routing context."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from datetime import date, datetime
    from decimal import Decimal

MeasurementQuality = Literal["measured", "estimated", "unknown"]


@dataclass(frozen=True, slots=True)
class Supply:
    """Supply identity and routing metadata passed to a provider adapter."""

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
    """Hourly reading whose timestamp and local fields all identify its start.

    ``timestamp`` is the timezone-aware instant; ``local_date`` and
    ``local_time`` are that same start in local wall time. ``timestamp`` is
    ``None`` when the local start cannot be resolved. Source labels are kept
    separately when the provider reports the interval end.
    """

    timestamp: datetime | None
    local_date: date
    local_time: str | None
    consumption_kwh: Decimal
    measurement_quality: MeasurementQuality
    local_occurrence: int = 0
    surplus_kwh: Decimal | None = None
    generation_kwh: Decimal | None = None
    self_consumption_kwh: Decimal | None = None
    tariff_period: str | None = None
    source_date: date | None = None
    source_time: str | None = None

    @property
    def is_real(self) -> bool:
        """Return whether the provider labels this reading as measured."""
        return self.measurement_quality == "measured"

    @property
    def quality(self) -> str:
        """Describe only provider-observed quality and timestamp certainty."""
        if self.timestamp is None:
            return "unresolved_time"
        return self.measurement_quality


@dataclass(frozen=True, slots=True)
class MaximumDemand:
    """One reported maximum-demand reading."""

    timestamp: datetime
    value_kw: Decimal
    tariff_period: str | None = None
