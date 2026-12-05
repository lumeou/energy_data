"""Coverage-aware hourly, daily and monthly cost history."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from .history import TariffCostSummary, calculate_tariff_cost_summary

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from datetime import tzinfo

    from ..models import ConsumptionReading
    from .extra_charges import ConfiguredAdditionalCharge

HistoryGranularity = Literal["hourly", "daily", "monthly"]


@dataclass(frozen=True, slots=True)
class TariffHistoryRow:
    """Cost and consumption metrics for one local-time period."""

    start: datetime
    end: datetime
    days: int | None
    covered_days: int | None
    expected_days: int | None
    consumption_kwh: Decimal | None
    known_consumption_kwh: Decimal | None
    kwh_per_day: Decimal | None
    cost_eur: Decimal | None
    complete_days_cost_eur: Decimal | None
    cents_per_kwh: Decimal | None
    eur_per_day: Decimal | None
    coverage: str
    consumption_coverage: str
    cost_coverage: str
    uncovered_hours: int
    measurement_quality: str | None = None


@dataclass(frozen=True, slots=True)
class TariffCostHistory:
    """Rows for a query and hourly costs from fully covered local days."""

    rows: tuple[TariffHistoryRow, ...]
    complete_hourly_costs: tuple[tuple[datetime, Decimal], ...]


def calculate_tariff_cost_history(
    readings: list[ConsumptionReading],
    hourly_values: Mapping[str, Mapping[int, Decimal]],
    timezone: tzinfo,
    *,
    configured_entities: Mapping[str, str],
    additional_charges: tuple[ConfiguredAdditionalCharge, ...] = (),
    legacy_power_rates_configured: bool = False,
    granularity: HistoryGranularity,
    start_date: date,
    end_date: date,
) -> TariffCostHistory:
    """Calculate local periods without filling missing consumption or prices."""
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date")

    readings_by_day: dict[date, list[ConsumptionReading]] = defaultdict(list)
    readings_by_month: dict[date, list[ConsumptionReading]] = defaultdict(list)
    for reading in readings:
        if start_date <= reading.local_date <= end_date:
            readings_by_day[reading.local_date].append(reading)
            readings_by_month[reading.local_date.replace(day=1)].append(reading)

    summaries: dict[date, TariffCostSummary] = {}
    complete_hourly_costs: list[tuple[datetime, Decimal]] = []
    month_start = start_date.replace(day=1)
    range_end = end_date + timedelta(days=1)
    while month_start < range_end:
        next_month = (
            month_start.replace(day=28) + timedelta(days=4)
        ).replace(day=1)
        period_start = max(start_date, month_start)
        period_end = min(range_end, next_month)
        summary = calculate_tariff_cost_summary(
            readings_by_month.get(month_start, []),
            hourly_values,
            period_end,
            timezone,
            configured_entities=configured_entities,
            additional_charges=additional_charges,
            legacy_power_rates_configured=legacy_power_rates_configured,
            period_start=period_start,
            period_end=period_end,
        )
        summaries[month_start] = summary
        complete_hourly_costs.extend(summary.complete_hourly_costs)
        month_start = next_month

    if granularity == "hourly":
        rows = _hourly_rows(
            readings_by_day,
            summaries,
            hourly_values,
            configured_entities,
            start_date,
            end_date,
            timezone,
        )
    else:
        rows = _calendar_rows(
            readings_by_day,
            summaries,
            granularity,
            start_date,
            end_date,
            timezone,
        )
    return TariffCostHistory(
        rows=tuple(rows),
        complete_hourly_costs=tuple(
            sorted(complete_hourly_costs, key=lambda item: item[0].timestamp())
        ),
    )


def _calendar_rows(
    readings_by_day: Mapping[date, list[ConsumptionReading]],
    summaries: Mapping[date, TariffCostSummary],
    granularity: Literal["daily", "monthly"],
    start_date: date,
    end_date: date,
    timezone: tzinfo,
) -> list[TariffHistoryRow]:
    """Build daily/monthly rows from shared monthly tariff summaries."""
    rows: list[TariffHistoryRow] = []
    intervals: Iterator[tuple[date, date]]
    if granularity == "daily":
        intervals = (
            (day, day + timedelta(days=1))
            for day in _dates_inclusive(start_date, end_date)
        )
    else:
        intervals = _monthly_intervals(start_date, end_date)

    for period_start, period_end in intervals:
        days = tuple(_dates_exclusive(period_start, period_end))
        month = period_start.replace(day=1)
        summary = summaries[month]
        daily_costs = dict(summary.daily_costs)
        daily_consumption = [
            _day_consumption(day, readings_by_day.get(day, []), timezone)
            for day in days
        ]
        measured_days = sum(complete for _, complete, _ in daily_consumption)
        known_values = [
            amount for amount, _, _ in daily_consumption if amount is not None
        ]
        known_consumption = (
            sum(known_values, Decimal(0)) if known_values else None
        )
        consumption_complete = measured_days == len(days)
        consumption_total = known_consumption if consumption_complete else None
        kwh_per_day = (
            consumption_total / len(days)
            if consumption_total is not None and days
            else None
        )

        costs = [daily_costs.get(day) for day in days]
        covered_days = sum(cost is not None for cost in costs)
        complete_days_cost = (
            sum((cost for cost in costs if cost is not None), Decimal(0))
            if covered_days
            else None
        )
        cost_complete = covered_days == len(days)
        cost_total = complete_days_cost if cost_complete else None
        cost_coverage = _cost_coverage(summary, cost_complete)
        consumption_coverage = _consumption_coverage(
            measured_days, len(days), bool(known_values)
        )
        overall_coverage = _overall_coverage(cost_coverage, consumption_coverage)
        cents_per_kwh = (
            cost_total / consumption_total * Decimal(100)
            if cost_total is not None
            and consumption_total is not None
            and consumption_total != 0
            else None
        )
        eur_per_day = cost_total / len(days) if cost_total is not None else None
        start = datetime.combine(period_start, time.min, tzinfo=timezone)
        end = datetime.combine(period_end, time.min, tzinfo=timezone)
        rows.append(
            TariffHistoryRow(
                start=start,
                end=end,
                days=len(days),
                covered_days=covered_days,
                expected_days=len(days),
                consumption_kwh=consumption_total,
                known_consumption_kwh=known_consumption,
                kwh_per_day=kwh_per_day,
                cost_eur=cost_total,
                complete_days_cost_eur=complete_days_cost,
                cents_per_kwh=cents_per_kwh,
                eur_per_day=eur_per_day,
                coverage=overall_coverage,
                consumption_coverage=consumption_coverage,
                cost_coverage=cost_coverage,
                uncovered_hours=sum(
                    _day_uncovered_cost_hours(day, summary, timezone)
                    for day in days
                ),
            )
        )
    return rows


def _hourly_rows(
    readings_by_day: Mapping[date, list[ConsumptionReading]],
    summaries: Mapping[date, TariffCostSummary],
    hourly_values: Mapping[str, Mapping[int, Decimal]],
    configured_entities: Mapping[str, str],
    start_date: date,
    end_date: date,
    timezone: tzinfo,
) -> list[TariffHistoryRow]:
    """Build one row for every real local hour, including daylight-saving folds."""
    readings_by_timestamp: dict[int, list[ConsumptionReading]] = defaultdict(list)
    hourly_costs: dict[int, Decimal | None] = {}
    for readings in readings_by_day.values():
        for candidate in readings:
            if candidate.timestamp is not None:
                readings_by_timestamp[int(candidate.timestamp.timestamp())].append(
                    candidate
                )
    for summary in summaries.values():
        hourly_costs.update(
            (int(timestamp.timestamp()), cost)
            for timestamp, cost in summary.hourly_costs
        )

    price_entity = configured_entities.get("energy_price")
    prices = hourly_values.get(price_entity, {}) if price_entity else {}
    rows: list[TariffHistoryRow] = []
    for day in _dates_inclusive(start_date, end_date):
        day_start = datetime.combine(day, time.min, tzinfo=timezone).astimezone(UTC)
        next_day_start = datetime.combine(
            day + timedelta(days=1), time.min, tzinfo=timezone
        ).astimezone(UTC)
        timestamp = int(day_start.timestamp())
        end_timestamp = int(next_day_start.timestamp())
        while timestamp < end_timestamp:
            matching_readings = readings_by_timestamp.get(timestamp, [])
            reading: ConsumptionReading | None = (
                matching_readings[0] if len(matching_readings) == 1 else None
            )
            measured = reading if reading is not None and reading.is_real else None
            amount = hourly_costs.get(timestamp)
            cost_coverage = _hour_cost_coverage(
                configured=bool(configured_entities),
                has_price=timestamp in prices,
                cost=amount,
            )
            consumption_coverage = (
                "complete"
                if measured is not None
                else "partial"
                if matching_readings
                else "unavailable"
            )
            overall_coverage = _overall_coverage(
                cost_coverage, consumption_coverage
            )
            consumption = measured.consumption_kwh if measured is not None else None
            cents_per_kwh = (
                amount / consumption * Decimal(100)
                if amount is not None and consumption not in (None, Decimal(0))
                else None
            )
            start = datetime.fromtimestamp(timestamp, timezone)
            end = datetime.fromtimestamp(timestamp + 3600, timezone)
            rows.append(
                TariffHistoryRow(
                    start=start,
                    end=end,
                    days=None,
                    covered_days=None,
                    expected_days=None,
                    consumption_kwh=consumption,
                    known_consumption_kwh=consumption,
                    kwh_per_day=None,
                    cost_eur=amount,
                    complete_days_cost_eur=None,
                    cents_per_kwh=cents_per_kwh,
                    eur_per_day=None,
                    coverage=overall_coverage,
                    consumption_coverage=consumption_coverage,
                    cost_coverage=cost_coverage,
                    uncovered_hours=0 if amount is not None else 1,
                    measurement_quality=reading.quality if reading else None,
                )
            )
            timestamp += 3600
    return rows


def _day_consumption(
    day: date,
    readings: list[ConsumptionReading],
    timezone: tzinfo,
) -> tuple[Decimal | None, bool, int]:
    """Return measured subtotal, complete-day status and missing intervals."""
    start = datetime.combine(day, time.min, tzinfo=timezone).astimezone(UTC)
    end = datetime.combine(
        day + timedelta(days=1), time.min, tzinfo=timezone
    ).astimezone(UTC)
    expected_hours = int((end - start).total_seconds() // 3600)
    valid = [
        reading
        for reading in readings
        if reading.is_real and reading.timestamp is not None
    ]
    timestamps = {
        int(reading.timestamp.timestamp())
        for reading in valid
        if reading.timestamp is not None
    }
    complete = (
        len(readings) == expected_hours
        and len(valid) == expected_hours
        and len(timestamps) == expected_hours
    )
    subtotal = (
        sum((reading.consumption_kwh for reading in valid), Decimal(0))
        if valid
        else None
    )
    return subtotal, complete, max(expected_hours - len(timestamps), 0)


def _day_uncovered_cost_hours(
    day: date, summary: TariffCostSummary, timezone: tzinfo
) -> int:
    """Count unavailable hourly costs without treating gaps as zero."""
    daily_costs = dict(summary.daily_costs)
    if daily_costs.get(day) is not None:
        return 0
    expected_hours = _expected_hours(day, timezone)
    complete_hours = sum(
        amount is not None
        and timestamp.astimezone(timezone).date() == day
        for timestamp, amount in summary.hourly_costs
    )
    return max(expected_hours - complete_hours, 1)


def _expected_hours(day: date, timezone: tzinfo) -> int:
    start = datetime.combine(day, time.min, tzinfo=timezone).astimezone(UTC)
    end = datetime.combine(
        day + timedelta(days=1), time.min, tzinfo=timezone
    ).astimezone(UTC)
    return int((end - start).total_seconds() // 3600)


def _cost_coverage(summary: TariffCostSummary, complete: bool) -> str:
    if not summary.configured:
        return "unconfigured"
    if not summary.price_history_available:
        return "no_price_history"
    return "complete" if complete else "partial"


def _hour_cost_coverage(
    *, configured: bool, has_price: bool, cost: Decimal | None
) -> str:
    if not configured:
        return "unconfigured"
    if not has_price:
        return "no_price_history"
    return "complete" if cost is not None else "partial"


def _consumption_coverage(
    covered_days: int, expected_days: int, any_measured: bool
) -> str:
    if covered_days == expected_days:
        return "complete"
    return "partial" if any_measured else "unavailable"


def _overall_coverage(cost: str, consumption: str) -> str:
    if cost != "complete":
        return cost
    return consumption


def _dates_inclusive(start: date, end: date) -> Iterator[date]:
    day_count = (end - start).days + 1
    return (start + timedelta(days=offset) for offset in range(day_count))


def _dates_exclusive(start: date, end: date) -> Iterator[date]:
    day_count = (end - start).days
    return (start + timedelta(days=offset) for offset in range(day_count))


def _monthly_intervals(start: date, end: date) -> Iterator[tuple[date, date]]:
    month_start = start.replace(day=1)
    range_end = end + timedelta(days=1)
    while month_start < range_end:
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield max(start, month_start), min(range_end, next_month)
        month_start = next_month
