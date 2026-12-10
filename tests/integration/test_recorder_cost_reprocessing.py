"""Recorder-backed cost recalculation tests."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import Statistics, StatisticsMeta
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.const import UnitOfEnergy
from homeassistant.helpers.recorder import async_initialize_recorder, session_scope
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_conversion import EnergyConverter

from custom_components.energy_data.const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
    OPT_ENERGY_PRICE_ENTITY,
    OPT_TARIFF_PROFILES,
)
from custom_components.energy_data.coordinator import EnergyData, EnergyDataCoordinator
from custom_components.energy_data.costs.history import (
    calculate_energy_cost_summary,
    calculate_tariff_cost_summary,
)
from custom_components.energy_data.models import ConsumptionReading, Supply

STATISTIC_ID = "sensor.synthetic_hourly_energy_price"
MARKET_STATISTIC_ID = "sensor.synthetic_market_hourly_energy_price"

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _readings_for_day(day: date, timezone: ZoneInfo) -> list[ConsumptionReading]:
    """Create a measured local-day curve with the correct number of hours."""
    local_midnight = datetime.combine(day, time.min, tzinfo=timezone)
    next_midnight = datetime.combine(day + timedelta(days=1), time.min, tzinfo=timezone)
    start_utc = local_midnight.astimezone(UTC)
    hours = int((next_midnight.astimezone(UTC) - start_utc).total_seconds() // 3600)
    readings = []
    for hour in range(hours):
        timestamp = start_utc + timedelta(hours=hour)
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


async def _write_price_statistics(
    hass: HomeAssistant,
    readings: list[ConsumptionReading],
    mean: float,
    *,
    statistic_id: str = STATISTIC_ID,
) -> None:
    """Insert or replace synthetic hourly sensor statistics in Recorder."""

    def write_statistics() -> None:
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.ARITHMETIC,
            has_mean=True,
            has_sum=False,
            name=f"Synthetic hourly energy price {statistic_id}",
            source="sensor",
            statistic_id=statistic_id,
            unit_class=None,
            unit_of_measurement="EUR/kWh",
        )
        with session_scope(hass=hass) as session:
            statistic_meta = (
                session.query(StatisticsMeta)
                .filter_by(statistic_id=statistic_id)
                .one_or_none()
            )
            if statistic_meta is None:
                statistic_meta = StatisticsMeta(**metadata)
                session.add(statistic_meta)
                session.flush()
            session.query(Statistics).filter_by(metadata_id=statistic_meta.id).delete()
            session.add_all(
                Statistics.from_stats(
                    statistic_meta.id,
                    {
                        "start": reading.timestamp,
                        "mean": mean,
                        "mean_weight": 1,
                    },
                )
                for reading in readings
                if reading.timestamp is not None
            )

    await get_instance(hass).async_add_executor_job(write_statistics)


async def _read_imported_cost_statistics(
    hass: HomeAssistant, statistic_id: str
) -> tuple[int, float | None]:
    """Read imported hourly cost rows after the Recorder queue completes."""

    def read_statistics() -> tuple[int, float | None]:
        with session_scope(hass=hass) as session:
            statistic_meta = (
                session.query(StatisticsMeta)
                .filter_by(statistic_id=statistic_id)
                .one_or_none()
            )
            if statistic_meta is None:
                return 0, None
            rows = (
                session.query(Statistics)
                .filter_by(metadata_id=statistic_meta.id)
                .order_by(Statistics.start)
                .all()
            )
            return len(rows), rows[-1].sum if rows else None

    recorder = get_instance(hass)
    await recorder.async_block_till_done()
    return await recorder.async_add_executor_job(read_statistics)


async def test_reprocess_reloads_recorder_prices_without_calling_provider(
    hass: HomeAssistant,
) -> None:
    """Reprocessing reads updated hourly prices from Recorder for stored usage."""
    await hass.async_start()
    async_initialize_recorder(hass)
    hass.config.components.remove("recorder")
    assert await async_setup_component(hass, "recorder", {})
    hass.config.time_zone = "Europe/Madrid"
    timezone = ZoneInfo(hass.config.time_zone)
    today = datetime.now(timezone).date()
    readings = [
        reading
        for day_offset in range(today.day - 1)
        for reading in _readings_for_day(
            today.replace(day=1) + timedelta(days=day_offset), timezone
        )
    ]
    readings = [
        replace(
            reading,
            surplus_kwh=None if index == 0 else Decimal("0.1"),
            self_consumption_kwh=None
            if index == 1
            else Decimal("0.2"),
        )
        for index, reading in enumerate(readings)
    ]
    expected_export_values = [
        reading.surplus_kwh
        for reading in readings
        if reading.surplus_kwh is not None
    ]
    expected_self_consumption_values = [
        reading.self_consumption_kwh
        for reading in readings
        if reading.self_consumption_kwh is not None
    ]
    initial_cost = Decimal(len(readings)) * Decimal("0.10")
    updated_cost = Decimal(len(readings)) * Decimal("0.20")
    initial_market_cost = Decimal(len(readings)) * Decimal("0.30")
    updated_market_cost = Decimal(len(readings)) * Decimal("0.40")
    await _write_price_statistics(hass, readings, 0.10)
    await _write_price_statistics(
        hass, readings, 0.30, statistic_id=MARKET_STATISTIC_ID
    )

    entry = ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: "ES0000000000000000AA",
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={
            OPT_ENERGY_PRICE_ENTITY: STATISTIC_ID,
            OPT_TARIFF_PROFILES: [
                {
                    "id": "market-offer",
                    "name": "Market offer",
                    OPT_ENERGY_PRICE_ENTITY: MARKET_STATISTIC_ID,
                }
            ],
        },
        source=SOURCE_USER,
        title="Synthetic supply",
        unique_id="synthetic-supply",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=object(),
        supply=Supply(
            "ES0000000000000000AA",
            "1234",
            1,
        ),
        cnmc_client=object(),
        timezone=timezone,
    )
    initial_data = EnergyData(
        supply=coordinator.supply,
        contracts=(),
        consumption=tuple(readings),
        maximum_demand=(),
        last_synced=datetime.now(timezone),
        energy_cost=calculate_energy_cost_summary(
            readings, {}, today, timezone, configured=False
        ),
        tariff_cost=calculate_tariff_cost_summary(
            readings, {}, today, timezone, configured_entities={}
        ),
    )
    coordinator.async_set_updated_data(initial_data)
    consumption_statistic_id = f"{DOMAIN}:{coordinator.supply_id}_consumption"
    export_statistic_id = f"{DOMAIN}:{coordinator.supply_id}_export"
    self_consumption_statistic_id = (
        f"{DOMAIN}:{coordinator.supply_id}_self_consumption"
    )
    async_add_external_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name="Synthetic imported consumption",
            source=DOMAIN,
            statistic_id=consumption_statistic_id,
            unit_class=EnergyConverter.UNIT_CLASS,
            unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        ),
        [
            StatisticData(
                start=datetime.now(UTC).replace(
                    minute=0, second=0, microsecond=0
                )
                - timedelta(days=60),
                state=999.0,
                sum=999.0,
            )
        ],
    )

    await coordinator.async_reprocess_statistics()

    assert coordinator.data is not None
    assert coordinator.data.energy_cost.month_complete_days_eur == initial_cost
    assert coordinator.data.tariff_cost.month_complete_days_eur == initial_cost
    assert (
        coordinator.data.tariff_cost_for_profile("market-offer").month_complete_days_eur
        == initial_market_cost
    )
    default_statistic_id = (
        f"{DOMAIN}:{coordinator.supply_id}_"
        f"{hashlib.sha256(b'default').hexdigest()[:12]}_tariff_cost"
    )
    market_statistic_id = (
        f"{DOMAIN}:{coordinator.supply_id}_"
        f"{hashlib.sha256(b'market-offer').hexdigest()[:12]}_tariff_cost"
    )
    default_count, default_sum = await _read_imported_cost_statistics(
        hass, default_statistic_id
    )
    market_count, market_sum = await _read_imported_cost_statistics(
        hass, market_statistic_id
    )
    assert default_count == market_count == len(readings)
    consumption_count, consumption_sum = await _read_imported_cost_statistics(
        hass, consumption_statistic_id
    )
    assert consumption_count == len(readings)
    export_count, export_sum = await _read_imported_cost_statistics(
        hass, export_statistic_id
    )
    self_count, self_sum = await _read_imported_cost_statistics(
        hass, self_consumption_statistic_id
    )
    assert export_count == len(expected_export_values)
    assert self_count == len(expected_self_consumption_values)
    if readings:
        assert consumption_sum == pytest.approx(float(len(readings)))
    else:
        assert consumption_sum is None
    if expected_export_values:
        assert export_sum == pytest.approx(
            float(sum(expected_export_values, Decimal(0)))
        )
    else:
        assert export_sum is None
    if expected_self_consumption_values:
        assert self_sum == pytest.approx(
            float(sum(expected_self_consumption_values, Decimal(0)))
        )
    else:
        assert self_sum is None
    if readings:
        assert default_sum == pytest.approx(float(initial_cost))
        assert market_sum == pytest.approx(float(initial_market_cost))
    else:
        assert default_sum is market_sum is None

    await _write_price_statistics(hass, readings, 0.20)
    await _write_price_statistics(
        hass, readings, 0.40, statistic_id=MARKET_STATISTIC_ID
    )
    await coordinator.async_reprocess_statistics()

    assert coordinator.data is not None
    assert coordinator.data.energy_cost.month_complete_days_eur == updated_cost
    assert coordinator.data.tariff_cost.month_complete_days_eur == updated_cost
    assert (
        coordinator.data.tariff_cost_for_profile("market-offer").month_complete_days_eur
        == updated_market_cost
    )
    _, default_sum = await _read_imported_cost_statistics(hass, default_statistic_id)
    _, market_sum = await _read_imported_cost_statistics(hass, market_statistic_id)
    consumption_count, consumption_sum = await _read_imported_cost_statistics(
        hass, consumption_statistic_id
    )
    export_count, export_sum = await _read_imported_cost_statistics(
        hass, export_statistic_id
    )
    self_count, self_sum = await _read_imported_cost_statistics(
        hass, self_consumption_statistic_id
    )
    assert consumption_count == len(readings)
    assert export_count == len(expected_export_values)
    assert self_count == len(expected_self_consumption_values)
    if readings:
        assert consumption_sum == pytest.approx(float(len(readings)))
    else:
        assert consumption_sum is None
    if expected_export_values:
        assert export_sum == pytest.approx(
            float(sum(expected_export_values, Decimal(0)))
        )
    else:
        assert export_sum is None
    if expected_self_consumption_values:
        assert self_sum == pytest.approx(
            float(sum(expected_self_consumption_values, Decimal(0)))
        )
    else:
        assert self_sum is None
    if readings:
        assert default_sum == pytest.approx(float(updated_cost))
        assert market_sum == pytest.approx(float(updated_market_cost))
    else:
        assert default_sum is market_sum is None
