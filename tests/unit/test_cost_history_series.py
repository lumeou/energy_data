"""Tests for hourly, daily and monthly historical tariff cost rows."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from custom_components.energy_data.costs.history_series import (
    calculate_tariff_cost_history,
)
from custom_components.energy_data.models import ConsumptionReading


def _readings_for_day(
    day: date, timezone: ZoneInfo, *, omit_last: bool = False
) -> list[ConsumptionReading]:
    start = datetime.combine(day, time.min, tzinfo=timezone).astimezone(UTC)
    end = datetime.combine(
        day + timedelta(days=1), time.min, tzinfo=timezone
    ).astimezone(UTC)
    hours = int((end - start).total_seconds() // 3600)
    if omit_last:
        hours -= 1
    readings = []
    for hour in range(hours):
        timestamp = start + timedelta(hours=hour)
        local_time = timestamp.astimezone(timezone)
        readings.append(
            ConsumptionReading(
                timestamp=timestamp,
                local_date=day,
                local_time=local_time.strftime("%H:%M"),
                consumption_kwh=Decimal("1"),
                measurement_quality="measured",
            )
        )
    return readings


def _prices(
    readings: list[ConsumptionReading],
) -> dict[str, dict[int, Decimal]]:
    return {
        "sensor.energy_price": {
            int(reading.timestamp.timestamp()): Decimal("0.10")
            for reading in readings
            if reading.timestamp is not None
        }
    }


def test_daily_and_hourly_rows_preserve_dst_day_and_hour_boundaries() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    day = date(2026, 3, 29)
    readings = _readings_for_day(day, timezone)
    hourly_values = _prices(readings)
    inputs = {
        "configured_entities": {"energy_price": "sensor.energy_price"},
        "start_date": day,
        "end_date": day,
    }

    daily = calculate_tariff_cost_history(
        readings, hourly_values, timezone, granularity="daily", **inputs
    )
    hourly = calculate_tariff_cost_history(
        readings, hourly_values, timezone, granularity="hourly", **inputs
    )

    assert len(hourly.rows) == 23
    assert all(row.coverage == "complete" for row in hourly.rows)
    assert daily.rows[0].days == 1
    assert daily.rows[0].consumption_kwh == Decimal(23)
    assert daily.rows[0].kwh_per_day == Decimal(23)
    assert daily.rows[0].cost_eur == Decimal("2.30")
    assert daily.rows[0].cents_per_kwh == Decimal(10)
    assert daily.rows[0].eur_per_day == Decimal("2.30")
    assert daily.rows[0].coverage == "complete"
    assert daily.rows[0].start.utcoffset() != daily.rows[0].end.utcoffset()


def test_monthly_incomplete_total_is_null_and_complete_day_subtotal_is_retained() -> (
    None
):
    timezone = ZoneInfo("Europe/Madrid")
    first = date(2026, 12, 1)
    second = date(2026, 12, 2)
    readings = _readings_for_day(first, timezone)
    readings.extend(_readings_for_day(second, timezone, omit_last=True))

    result = calculate_tariff_cost_history(
        readings,
        _prices(readings),
        timezone,
        configured_entities={"energy_price": "sensor.energy_price"},
        granularity="monthly",
        start_date=first,
        end_date=second,
    )

    row = result.rows[0]
    assert row.days == 2
    assert row.covered_days == 1
    assert row.expected_days == 2
    assert row.consumption_kwh is None
    assert row.known_consumption_kwh == Decimal(47)
    assert row.cost_eur is None
    assert row.complete_days_cost_eur == Decimal("2.40")
    assert row.coverage == "partial"
    assert row.consumption_coverage == "partial"
    assert row.cost_coverage == "partial"
    assert row.uncovered_hours == 1
    assert len(result.complete_hourly_costs) == 24
