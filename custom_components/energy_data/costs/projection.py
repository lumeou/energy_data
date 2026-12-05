"""Calendar-month projection from fully covered daily cost totals."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date


@dataclass(frozen=True, slots=True)
class MonthlyProjection:
    """Month-to-date totals and coverage-aware linear projection."""

    month: date
    accumulated_eur: Decimal
    covered_days: int
    elapsed_days: int
    days_in_month: int
    projected_eur: Decimal | None
    is_partial: bool


def project_calendar_month(
    costs_by_day: Mapping[date, Decimal | None],
    as_of: date,
    *,
    elapsed_days: int | None = None,
) -> MonthlyProjection:
    """Project the current calendar month using only complete covered days."""
    month_start = as_of.replace(day=1)
    days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]
    elapsed_days = as_of.day if elapsed_days is None else elapsed_days
    if not 0 <= elapsed_days <= days_in_month:
        raise ValueError("elapsed_days must be within the current calendar month")
    covered = [
        cost
        for day, cost in costs_by_day.items()
        if day.year == as_of.year
        and day.month == as_of.month
        and day.day <= elapsed_days
        and cost is not None
    ]
    accumulated = sum(covered, Decimal(0))
    covered_days = len(covered)
    projected = accumulated * days_in_month / covered_days if covered_days else None
    return MonthlyProjection(
        month=month_start,
        accumulated_eur=accumulated,
        covered_days=covered_days,
        elapsed_days=elapsed_days,
        days_in_month=days_in_month,
        projected_eur=projected,
        is_partial=covered_days < elapsed_days,
    )
