"""Tests for local history merging."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.energy_data.coordinator import EnergyDataCoordinator
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
)


def _reading(
    timestamp: datetime | None, local_time: str, occurrence: int = 0
) -> ConsumptionReading:
    return ConsumptionReading(
        timestamp=timestamp,
        local_date=date(2026, 10, 25),
        local_time=local_time,
        consumption_kwh=Decimal("0.5"),
        measurement_quality="measured",
        local_occurrence=occurrence,
    )


def test_resolved_reading_replaces_old_unresolved_dst_row() -> None:
    unresolved = _reading(None, "03:00")
    resolved = _reading(datetime(2026, 10, 25, 1, tzinfo=UTC), "03:00")

    merged = EnergyDataCoordinator._merge_consumption([unresolved], [resolved])

    assert merged == [resolved]


def test_unresolved_dst_rows_replace_old_resolved_readings_for_same_hour() -> None:
    old = [
        _reading(datetime(2026, 10, 25, 0, tzinfo=UTC), "03:00"),
        _reading(datetime(2026, 10, 25, 1, tzinfo=UTC), "03:00"),
    ]
    new = [_reading(None, "03:00", 0), _reading(None, "03:00", 1)]

    merged = EnergyDataCoordinator._merge_consumption(old, new)

    assert merged == new


def test_unresolved_dst_row_is_preserved_without_replacement() -> None:
    unresolved = _reading(None, "03:00")

    merged = EnergyDataCoordinator._merge_consumption([unresolved], [])

    assert merged == [unresolved]


def test_unknown_provider_quality_is_not_reported_as_estimated() -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2026, 12, 1, tzinfo=UTC),
        local_date=date(2026, 12, 1),
        local_time="01:00",
        consumption_kwh=Decimal("0.5"),
        measurement_quality="unknown",
    )

    assert reading.quality == "unknown"


def _coordinator_with_store(
    stored: dict[str, object] | None,
) -> EnergyDataCoordinator:
    coordinator = object.__new__(EnergyDataCoordinator)
    coordinator._stored = stored
    coordinator.timezone = ZoneInfo("Europe/Madrid")
    coordinator.provider = SimpleNamespace(
        oldest_supported_date=lambda today: date(today.year - 1, 1, 1)
    )
    return coordinator


def test_provider_store_round_trips_normalized_history() -> None:
    contract = Contract(
        start_date=date(2026, 1, 1),
        end_date=None,
        marketer="Synthetic marketer",
        distributor_code="1234",
        contracted_power_kw=(Decimal("4.6"), Decimal("4.6")),
    )
    reading = ConsumptionReading(
        timestamp=datetime(2026, 12, 1, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2026, 12, 1),
        local_time="00:00",
        consumption_kwh=Decimal("0.5"),
        measurement_quality="measured",
        surplus_kwh=Decimal("0.1"),
        generation_kwh=Decimal("0.2"),
        self_consumption_kwh=Decimal("0.3"),
        tariff_period="P1",
        source_date=date(2026, 12, 1),
        source_time="01:00",
    )
    maximum = MaximumDemand(datetime(2026, 12, 1, tzinfo=UTC), Decimal("3.7"), "P1")
    serialized = EnergyDataCoordinator._serialize_components(
        [contract], [reading], [maximum]
    )
    coordinator = _coordinator_with_store(serialized)

    assert coordinator._load_contracts() == [contract]
    assert coordinator._load_consumption() == [reading]
    assert coordinator._load_maximum_demand() == [maximum]


def test_provider_store_round_trips_fold_one_interval_start() -> None:
    timestamp = datetime(
        2026, 10, 25, 2, tzinfo=ZoneInfo("Europe/Madrid"), fold=1
    )
    reading = ConsumptionReading(
        timestamp=timestamp,
        local_date=date(2026, 10, 25),
        local_time="02:00",
        consumption_kwh=Decimal("0.5"),
        measurement_quality="measured",
        source_date=date(2026, 10, 25),
        source_time="03:00",
    )
    serialized = EnergyDataCoordinator._serialize_components([], [reading], [])
    coordinator = _coordinator_with_store(serialized)

    assert coordinator._load_consumption() == [reading]


def test_legacy_provider_store_migrates_end_labels_to_interval_starts() -> None:
    reading = ConsumptionReading(
        timestamp=datetime(2025, 4, 30, 23, tzinfo=ZoneInfo("Europe/Madrid")),
        local_date=date(2025, 4, 30),
        local_time="00:00",
        consumption_kwh=Decimal("0.5"),
        measurement_quality="measured",
    )
    serialized = EnergyDataCoordinator._serialize_components([], [reading], [])
    serialized.pop("consumption_time_role")
    coordinator = _coordinator_with_store(serialized)

    restored = coordinator._load_consumption()[0]

    assert restored.timestamp is not None
    assert restored.timestamp.isoformat() == "2025-04-30T23:00:00+02:00"
    assert restored.local_time == "23:00"
    assert restored.source_date == date(2025, 4, 30)
    assert restored.source_time == "00:00"


def test_provider_store_migrates_legacy_obtain_method_quality() -> None:
    reading = _reading(datetime(2026, 10, 24, 23, tzinfo=UTC), "01:00")
    serialized = EnergyDataCoordinator._serialize_components([], [reading], [])
    stored_reading = serialized["consumption"][0]
    del stored_reading["measurement_quality"]
    stored_reading["obtain_method"] = "Real"
    coordinator = _coordinator_with_store(serialized)

    assert coordinator._load_consumption() == [reading]


def test_missing_store_loads_as_empty_and_uses_full_history_start() -> None:
    coordinator = _coordinator_with_store(None)

    assert coordinator._load_contracts() == []
    assert coordinator._load_consumption() == []
    assert coordinator._load_maximum_demand() == []
    assert coordinator._contracts_are_synced() is False
    assert coordinator._sync_cursor("consumption_synced_through") is None
    assert coordinator._sync_start_date(
        date(2026, 12, 5), "consumption_synced_through"
    ) == (date(2025, 1, 1))


@pytest.mark.parametrize(
    "value",
    [42, "not-a-date"],
)
def test_malformed_persisted_sync_cursor_is_rejected(value: object) -> None:
    coordinator = _coordinator_with_store({"consumption_synced_through": value})

    with pytest.raises(UpdateFailed, match="consumption_synced_through"):
        coordinator._sync_cursor("consumption_synced_through")


@pytest.mark.parametrize("value", [42, "not-a-datetime"])
def test_malformed_legacy_sync_date_is_rejected(value: object) -> None:
    coordinator = _coordinator_with_store({"last_synced": value})

    with pytest.raises(UpdateFailed, match="last_synced"):
        coordinator._legacy_sync_date()


def test_contract_sync_marker_supports_current_and_legacy_stores() -> None:
    explicit_true = _coordinator_with_store({"contracts_synced": True})
    explicit_false = _coordinator_with_store({"contracts_synced": False})
    legacy = _coordinator_with_store({"last_synced": "2026-12-01T00:00:00+01:00"})
    stored_contract = _coordinator_with_store(
        {
            "contracts": [
                {
                    "start_date": None,
                    "end_date": None,
                    "marketer": "Synthetic marketer",
                    "distributor_code": "1234",
                    "contracted_power_kw": ["4.6", "4.6"],
                }
            ]
        }
    )

    assert explicit_true._contracts_are_synced()
    assert explicit_false._contracts_are_synced() is False
    assert legacy._contracts_are_synced()
    assert stored_contract._contracts_are_synced()
    assert legacy._legacy_sync_date() == date(2026, 11, 30)


@pytest.mark.asyncio
async def test_partial_persistence_requires_each_successful_resource_cursor() -> None:
    coordinator = _coordinator_with_store(None)
    coordinator._store = SimpleNamespace(async_save=AsyncMock())

    with pytest.raises(ValueError, match="consumption request needs a sync cursor"):
        await coordinator._async_persist_partial(consumption=[])
    with pytest.raises(ValueError, match="maximum-demand request needs a sync cursor"):
        await coordinator._async_persist_partial(maximum_demand=[])

    coordinator._store.async_save.assert_not_awaited()
