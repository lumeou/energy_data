"""Tests for coverage-aware hourly price history calculations."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.energy_data.costs.extra_charges import (
    ChargeBasis,
    ConfiguredAdditionalCharge,
)
from custom_components.energy_data.costs.history import (
    async_get_hourly_entity_values,
    async_get_hourly_prices,
    calculate_energy_cost_summary,
    calculate_tariff_cost_summary,
)
from custom_components.energy_data.models import ConsumptionReading


def _readings_for_day(
    day: date, timezone: ZoneInfo, hours: int
) -> list[ConsumptionReading]:
    local_midnight = datetime.combine(day, time.min, tzinfo=timezone)
    utc_midnight = local_midnight.astimezone(UTC)
    readings = []
    for hour in range(hours):
        timestamp = utc_midnight + timedelta(hours=hour)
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


def test_month_cost_and_projection_use_only_complete_days() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    readings.extend(_readings_for_day(date(2026, 12, 2), timezone, 24))
    prices = {
        int(item.timestamp.timestamp()): Decimal("0.10")
        for item in readings
        if item.timestamp is not None
    }
    missing_timestamp = int(readings[-1].timestamp.timestamp())
    del prices[missing_timestamp]

    summary = calculate_energy_cost_summary(
        readings,
        prices,
        date(2026, 12, 3),
        timezone,
        configured=True,
    )

    assert summary.covered_days == 1
    assert summary.month_complete_days_eur == Decimal("2.40")
    assert summary.projected_month_eur == Decimal("74.40")
    assert summary.uncovered_hours == 1
    assert summary.is_partial
    assert summary.cutoff_date == date(2026, 12, 2)


def test_spring_dst_day_is_complete_with_23_hourly_records() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    day = date(2026, 3, 29)
    readings = _readings_for_day(day, timezone, 23)
    prices = {
        int(item.timestamp.timestamp()): Decimal("0.10")
        for item in readings
        if item.timestamp is not None
    }

    summary = calculate_energy_cost_summary(
        readings,
        prices,
        date(2026, 3, 30),
        timezone,
        configured=True,
    )

    assert summary.covered_days == 1
    assert summary.month_complete_days_eur == Decimal("2.30")


def test_unconfigured_cost_summaries_expose_waiting_state() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    today = date(2026, 12, 1)

    energy = calculate_energy_cost_summary(
        [], {}, today, timezone, configured=False
    )
    tariff = calculate_tariff_cost_summary(
        [], {}, today, timezone, configured_entities={}
    )

    assert energy.coverage_state == "unconfigured"
    assert energy.latest_hour_eur is None
    assert energy.cutoff_date is None
    assert tariff.coverage_state == "unconfigured"
    assert tariff.elapsed_days == 0
    assert tariff.cutoff_date is None


@pytest.mark.parametrize(
    ("entity_ids", "readings"),
    [
        (set(), [_readings_for_day(date(2026, 12, 1), ZoneInfo("UTC"), 1)[0]]),
        ({"sensor.price"}, []),
    ],
)
async def test_hourly_reader_skips_recorder_when_inputs_have_no_timestamps(
    entity_ids: set[str], readings: list[ConsumptionReading]
) -> None:
    with patch(
        "custom_components.energy_data.costs.history.get_instance"
    ) as get_instance:
        assert await async_get_hourly_entity_values(
            object(), entity_ids, readings
        ) == {}

    get_instance.assert_not_called()


async def test_hourly_reader_filters_malformed_recorder_statistics() -> None:
    timestamp = datetime(2026, 12, 1, tzinfo=UTC)
    reading = ConsumptionReading(
        timestamp=timestamp,
        local_date=date(2026, 12, 1),
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    recorder = type("Recorder", (), {})()
    recorder.async_add_executor_job = AsyncMock(
        return_value={
            "sensor.price": [
                {"start": True, "mean": 1},
                {"start": float("nan"), "mean": 1},
                {"start": timestamp.timestamp(), "mean": None},
                {"start": timestamp.timestamp(), "mean": "not-a-number"},
                {"start": timestamp.timestamp(), "mean": float("nan")},
                {"start": timestamp.timestamp(), "mean": 0.125},
            ]
        }
    )
    with patch(
        "custom_components.energy_data.costs.history.get_instance",
        return_value=recorder,
    ):
        values = await async_get_hourly_entity_values(
            object(), {"sensor.price"}, [reading]
        )

    assert values == {
        "sensor.price": {int(timestamp.timestamp()): Decimal("0.125")}
    }


def test_unresolved_latest_reading_does_not_invent_an_hourly_cost() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    unresolved = ConsumptionReading(
        timestamp=None,
        local_date=date(2026, 12, 1),
        local_time="00:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )

    summary = calculate_energy_cost_summary(
        [unresolved],
        {0: Decimal("0.1")},
        date(2026, 12, 2),
        timezone,
        configured=True,
    )

    assert summary.latest_hour_eur is None
    assert summary.coverage_state == "partial"
    assert summary.uncovered_hours > 0


def test_unresolved_and_resolved_readings_can_be_ordered_on_same_day() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    day = date(2026, 12, 1)
    unresolved = ConsumptionReading(
        timestamp=None,
        local_date=day,
        local_time=None,
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    resolved = ConsumptionReading(
        timestamp=datetime(2026, 12, 1, 0, tzinfo=UTC),
        local_date=day,
        local_time="01:00",
        consumption_kwh=Decimal("2"),
        measurement_quality="measured",
    )

    energy = calculate_energy_cost_summary(
        [unresolved, resolved],
        {int(resolved.timestamp.timestamp()): Decimal("0.10")},
        date(2026, 12, 2),
        timezone,
        configured=True,
    )
    tariff = calculate_tariff_cost_summary(
        [unresolved, resolved],
        {},
        date(2026, 12, 2),
        timezone,
        configured_entities={},
    )

    assert energy.latest_hour_eur == Decimal("0.20")
    assert tariff.coverage_state == "unconfigured"


async def test_hourly_price_reader_uses_recorder_executor_and_mean_statistics() -> None:
    timestamp = datetime(2026, 12, 1, tzinfo=UTC)
    reading = ConsumptionReading(
        timestamp=timestamp,
        local_date=date(2026, 12, 1),
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    recorder = type("Recorder", (), {})()
    recorder.async_add_executor_job = AsyncMock(
        return_value={
            "sensor.hourly_price": [{"start": timestamp.timestamp(), "mean": 0.125}]
        }
    )
    with patch(
        "custom_components.energy_data.costs.history.get_instance",
        return_value=recorder,
    ):
        prices = await async_get_hourly_prices(
            object(), "sensor.hourly_price", [reading]
        )

    assert prices == {int(timestamp.timestamp()): Decimal("0.125")}
    recorder.async_add_executor_job.assert_awaited_once()


async def test_hourly_entity_reader_reads_multiple_tariff_sensors() -> None:
    timestamp = datetime(2026, 12, 1, tzinfo=UTC)
    reading = ConsumptionReading(
        timestamp=timestamp,
        local_date=date(2026, 12, 1),
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    recorder = type("Recorder", (), {})()
    recorder.async_add_executor_job = AsyncMock(
        return_value={
            "sensor.energy_price": [{"start": timestamp.timestamp(), "mean": 0.125}],
            "sensor.power_rate": [{"start": timestamp.timestamp(), "mean": 0.05}],
        }
    )
    with patch(
        "custom_components.energy_data.costs.history.get_instance",
        return_value=recorder,
    ):
        values = await async_get_hourly_entity_values(
            object(),
            {"sensor.energy_price", "sensor.power_rate"},
            [reading],
        )

    assert values == {
        "sensor.energy_price": {int(timestamp.timestamp()): Decimal("0.125")},
        "sensor.power_rate": {int(timestamp.timestamp()): Decimal("0.05")},
    }


def test_tariff_cost_summary_matches_component_costs_and_tax_bases() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = [
        replace(item, surplus_kwh=Decimal("0.1"))
        for item in _readings_for_day(date(2026, 12, 1), timezone, 24)
    ]
    hourly_values = {
        "sensor.energy": {
            int(item.timestamp.timestamp()): Decimal("0.20")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.power": {
            int(item.timestamp.timestamp()): Decimal("0.72")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.meter": {
            int(item.timestamp.timestamp()): Decimal("0.024")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.social": {
            int(item.timestamp.timestamp()): Decimal("0.048")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.electricity_tax": {
            int(item.timestamp.timestamp()): Decimal("5")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.vat": {
            int(item.timestamp.timestamp()): Decimal("21")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.export": {
            int(item.timestamp.timestamp()): Decimal("0.05")
            for item in readings
            if item.timestamp is not None
        },
    }
    configured_entities = {
        "energy_price": "sensor.energy",
        "power_charge": "sensor.power",
        "meter_rent": "sensor.meter",
        "social_bonus": "sensor.social",
        "electricity_tax": "sensor.electricity_tax",
        "vat": "sensor.vat",
        "export_compensation": "sensor.export",
    }

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities=configured_entities,
    )

    assert summary.covered_days == 1
    assert summary.month_energy_eur == Decimal("4.80")
    assert summary.month_power_eur == Decimal("0.72")
    assert summary.month_fixed_eur == Decimal("0.024")
    assert summary.month_social_bonus_eur == Decimal("0.048")
    assert summary.month_export_credit_eur == Decimal("-0.120")
    assert summary.month_taxes_eur == Decimal("1.478724")
    assert summary.month_complete_days_eur == Decimal("6.950724")
    assert summary.projected_month_eur == Decimal("215.472444")
    assert summary.coverage_state == "complete"


def test_tariff_cost_summary_supports_total_daily_power_charge() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    hourly_values = {
        "sensor.energy": {
            int(item.timestamp.timestamp()): Decimal("0.20")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.total_power": {
            int(item.timestamp.timestamp()): Decimal("0.72")
            for item in readings
            if item.timestamp is not None
        },
    }

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities={
            "energy_price": "sensor.energy",
            "power_charge": "sensor.total_power",
        },
    )

    assert summary.month_energy_eur == Decimal("4.80")
    assert summary.month_power_eur == Decimal("0.72")
    assert summary.month_complete_days_eur == Decimal("5.52")
    assert summary.month_fixed_eur is None


def test_additional_charges_support_consumption_and_daily_bases() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    timestamps = [int(item.timestamp.timestamp()) for item in readings]
    hourly_values = {
        "sensor.energy": dict.fromkeys(timestamps, Decimal("0.20")),
        "sensor.community": {
            timestamp: Decimal("0") if index == 0 else Decimal("0.001")
            for index, timestamp in enumerate(timestamps)
        },
        "sensor.daily_fee": dict.fromkeys(timestamps, Decimal("0.048")),
        "sensor.electricity_tax": dict.fromkeys(timestamps, Decimal("10")),
        "sensor.vat": dict.fromkeys(timestamps, Decimal("21")),
    }
    charges = (
        ConfiguredAdditionalCharge(
            charge_id="community",
            name="Mínimo comunitario",
            entity_id="sensor.community",
            basis=ChargeBasis.PER_KWH,
            electricity_taxable=True,
        ),
        ConfiguredAdditionalCharge(
            charge_id="daily_fee",
            name="Cargo diario",
            entity_id="sensor.daily_fee",
            basis=ChargeBasis.PER_DAY,
            electricity_taxable=False,
        ),
    )

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities={
            "energy_price": "sensor.energy",
            "electricity_tax": "sensor.electricity_tax",
            "vat": "sensor.vat",
        },
        additional_charges=charges,
    )

    assert summary.covered_days == 1
    assert summary.month_additional_charges_eur == Decimal("0.071")
    assert summary.additional_charge_costs == (
        ("community", Decimal("0.023")),
        ("daily_fee", Decimal("0.048")),
    )
    assert summary.month_taxes_eur == Decimal("1.606493")
    assert summary.month_complete_days_eur == Decimal("6.477493")


def test_missing_additional_charge_history_means_charge_does_not_apply() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    timestamps = [int(item.timestamp.timestamp()) for item in readings]
    hourly_values = {
        "sensor.energy": dict.fromkeys(timestamps, Decimal("0.20")),
    }
    charges = (
        ConfiguredAdditionalCharge(
            charge_id="community",
            name="Mínimo comunitario",
            entity_id="sensor.community",
            basis=ChargeBasis.PER_KWH,
            electricity_taxable=True,
        ),
    )

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities={"energy_price": "sensor.energy"},
        additional_charges=charges,
    )

    assert summary.covered_days == 1
    assert summary.month_additional_charges_eur == Decimal(0)
    assert summary.additional_charge_costs == (("community", Decimal(0)),)
    assert summary.month_complete_days_eur == Decimal("4.80")
    assert summary.uncovered_hours == 0
    assert not summary.is_partial


def test_charge_applying_only_to_part_of_month_does_not_make_coverage_partial() -> (
    None
):
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    readings.extend(_readings_for_day(date(2026, 12, 2), timezone, 24))
    timestamps = [int(item.timestamp.timestamp()) for item in readings]
    hourly_values = {
        "sensor.energy": dict.fromkeys(timestamps, Decimal("0.20")),
        "sensor.community": {
            timestamp: Decimal("0.001") for timestamp in timestamps[:24]
        },
    }
    charges = (
        ConfiguredAdditionalCharge(
            charge_id="community",
            name="Mínimo comunitario",
            entity_id="sensor.community",
            basis=ChargeBasis.PER_KWH,
            electricity_taxable=True,
        ),
    )

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 3),
        timezone,
        configured_entities={"energy_price": "sensor.energy"},
        additional_charges=charges,
    )

    assert summary.covered_days == 2
    assert summary.month_additional_charges_eur == Decimal("0.024")
    assert summary.month_complete_days_eur == Decimal("9.624")
    assert not summary.is_partial


def test_daily_tariff_charge_is_preserved_on_a_dst_transition_day() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 3, 29), timezone, 23)
    hourly_values = {
        "sensor.energy": {
            int(item.timestamp.timestamp()): Decimal("0.10")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.total_power": {
            int(item.timestamp.timestamp()): Decimal("0.24")
            for item in readings
            if item.timestamp is not None
        },
    }

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 3, 30),
        timezone,
        configured_entities={
            "energy_price": "sensor.energy",
            "power_charge": "sensor.total_power",
        },
    )

    assert summary.covered_days == 1
    assert summary.month_energy_eur == Decimal("2.30")
    assert summary.month_power_eur is not None
    assert summary.month_power_eur.quantize(Decimal("0.01")) == Decimal("0.24")
    assert summary.month_complete_days_eur is not None
    assert summary.month_complete_days_eur.quantize(Decimal("0.01")) == Decimal("2.54")


def test_legacy_period_power_rates_are_reported_as_partial() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    hourly_values = {
        entity_id: {
            int(item.timestamp.timestamp()): Decimal(value)
            for item in readings
            if item.timestamp is not None
        }
        for entity_id, value in (("sensor.energy", "0.20"),)
    }

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities={
            "energy_price": "sensor.energy",
        },
        legacy_power_rates_configured=True,
    )

    assert summary.covered_days == 0
    assert summary.month_complete_days_eur is None
    assert summary.uncovered_hours == 24
    assert summary.coverage_state == "partial"


def test_configured_export_requires_export_data_to_claim_complete_cost() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = [
        replace(item, surplus_kwh=Decimal("0.1"))
        for item in _readings_for_day(date(2026, 12, 1), timezone, 24)
    ]
    readings[-1] = replace(readings[-1], surplus_kwh=None)
    hourly_values = {
        "sensor.energy": {
            int(item.timestamp.timestamp()): Decimal("0.20")
            for item in readings
            if item.timestamp is not None
        },
        "sensor.export": {
            int(item.timestamp.timestamp()): Decimal("0.05")
            for item in readings
            if item.timestamp is not None
        },
    }

    summary = calculate_tariff_cost_summary(
        readings,
        hourly_values,
        date(2026, 12, 2),
        timezone,
        configured_entities={
            "energy_price": "sensor.energy",
            "export_compensation": "sensor.export",
        },
    )

    assert summary.covered_days == 0
    assert summary.month_complete_days_eur is None
    assert summary.coverage_state == "partial"
    assert summary.uncovered_hours == 1


def test_duplicate_timestamps_do_not_count_as_complete_hourly_coverage() -> None:
    timezone = ZoneInfo("Europe/Madrid")
    readings = _readings_for_day(date(2026, 12, 1), timezone, 24)
    readings[-1] = replace(readings[-1], timestamp=readings[0].timestamp)
    prices = {
        int(item.timestamp.timestamp()): Decimal("0.10")
        for item in readings
        if item.timestamp is not None
    }

    energy = calculate_energy_cost_summary(
        readings, prices, date(2026, 12, 2), timezone, configured=True
    )
    tariff = calculate_tariff_cost_summary(
        readings,
        {"sensor.energy": prices},
        date(2026, 12, 2),
        timezone,
        configured_entities={"energy_price": "sensor.energy"},
    )

    assert energy.covered_days == 0
    assert energy.is_partial
    assert tariff.covered_days == 0
    assert tariff.is_partial
