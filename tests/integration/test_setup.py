"""Home Assistant config-entry lifecycle tests with mocked provider clients."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, tzinfo
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.const import Platform
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers.storage import Store

from custom_components.energy_data import (
    async_remove_entry,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.energy_data.api.provider import (
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
)
from custom_components.energy_data.const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
    STORE_VERSION,
    SYNC_OVERLAP,
)
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    Supply,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _config_entry() -> ConfigEntry:
    return ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: "ES0000000000000000AA",
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={},
        source=SOURCE_USER,
        title="Test supply",
        unique_id="test-supply",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )


class _RecordingProvider:
    """Return deterministic data and record every requested synchronization range."""

    def __init__(self, timezone: ZoneInfo) -> None:
        self.timezone = timezone
        self.contract_calls = 0
        self.consumption_ranges: list[tuple[date, date]] = []
        self.maximum_demand_ranges: list[tuple[date, date]] = []
        self.consumption_response: list[ConsumptionReading] | None = None
        self.maximum_demand_response: list[MaximumDemand] | None = None
        self.consumption_error: Exception | None = None
        self.maximum_demand_error: Exception | None = None

    def oldest_supported_date(self, today: date) -> date:
        return date(today.year, 1, 1)

    async def async_get_contracts(self, _supply: Supply) -> list[Contract]:
        self.contract_calls += 1
        return [
            Contract(
                start_date=None,
                end_date=None,
                marketer="Synthetic marketer",
                distributor_code="1234",
                contracted_power_kw=(Decimal("4.6"), Decimal("4.6")),
            )
        ]

    async def async_get_consumption(
        self, _supply: Supply, start_date: date, end_date: date
    ) -> list[ConsumptionReading]:
        self.consumption_ranges.append((start_date, end_date))
        if self.consumption_error is not None:
            raise self.consumption_error
        if self.consumption_response is not None:
            return self.consumption_response
        timestamp = datetime.combine(
            end_date, time.min, tzinfo=self.timezone
        ).astimezone(UTC)
        return [
            ConsumptionReading(
                timestamp=timestamp,
                local_date=end_date,
                local_time="00:00",
                consumption_kwh=Decimal("1"),
                measurement_quality="measured",
            )
        ]

    async def async_get_maximum_demand(
        self, _supply: Supply, start_date: date, end_date: date
    ) -> list[MaximumDemand]:
        self.maximum_demand_ranges.append((start_date, end_date))
        if self.maximum_demand_error is not None:
            raise self.maximum_demand_error
        if self.maximum_demand_response is not None:
            return self.maximum_demand_response
        timestamp = datetime.combine(
            end_date, time.min, tzinfo=self.timezone
        ).astimezone(UTC)
        return [MaximumDemand(timestamp, Decimal("3.7"))]


async def test_setup_entry_refreshes_coordinator_before_forwarding_platforms(
    hass: HomeAssistant,
) -> None:
    """Setup assigns runtime data and forwards only after its first refresh."""
    entry = _config_entry()
    coordinator = MagicMock()
    coordinator.async_config_entry_first_refresh = AsyncMock()
    forward_setups = AsyncMock()
    hass.config_entries.async_forward_entry_setups = forward_setups

    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            return_value=object(),
        ),
        patch("custom_components.energy_data.CNMCClient"),
        patch(
            "custom_components.energy_data.EnergyDataCoordinator",
            return_value=coordinator,
        ),
    ):
        result = await async_setup_entry(hass, entry)

    assert result is None
    assert entry.runtime_data is coordinator
    coordinator.async_config_entry_first_refresh.assert_awaited_once()
    forward_setups.assert_awaited_once_with(entry, [Platform.SENSOR, Platform.BUTTON])


async def test_config_entry_reload_uses_store_until_requested_sync(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reload serves stored history without a provider request until requested."""

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> FrozenDateTime:
            return cls(2026, 12, 15, 12, tzinfo=tz)

    monkeypatch.setattr(
        "custom_components.energy_data.coordinator.datetime", FrozenDateTime
    )
    timezone = ZoneInfo(hass.config.time_zone)
    provider = _RecordingProvider(timezone)
    entry = _config_entry()
    forward_setups = AsyncMock()
    unload_platforms = AsyncMock()
    hass.config_entries.async_forward_entry_setups = forward_setups
    hass.config_entries.async_unload_platforms_or_raise = unload_platforms

    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            return_value=provider,
        ),
        patch("custom_components.energy_data.CNMCClient"),
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_consumption_statistics"
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_tariff_cost_statistics"
        ),
    ):
        await hass.config_entries.async_add(entry)

        assert entry.runtime_data.data is not None
        initial_coordinator = entry.runtime_data
        end_date = date(2026, 12, 14)
        earliest = date(2026, 1, 1)
        assert provider.contract_calls == 1
        assert provider.consumption_ranges == [(earliest, end_date)]
        assert provider.maximum_demand_ranges == [(earliest, end_date)]

        store = Store(
            hass,
            STORE_VERSION,
            f"{DOMAIN}_{entry.entry_id}_electricity_data",
        )
        stored = await store.async_load()
        assert stored is not None
        assert stored["consumption_synced_through"] == end_date.isoformat()
        assert stored["maximum_demand_synced_through"] == end_date.isoformat()

        assert await hass.config_entries.async_reload(entry.entry_id)

    assert entry.runtime_data is not initial_coordinator
    assert entry.runtime_data.data is not None
    assert provider.contract_calls == 1
    assert entry.runtime_data.data.last_synced == initial_coordinator.data.last_synced
    assert provider.consumption_ranges == [(earliest, end_date)]
    assert provider.maximum_demand_ranges == [(earliest, end_date)]

    with (
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=AsyncMock(return_value={}),
        ),
        patch.object(entry.runtime_data, "_import_consumption_statistics"),
        patch.object(entry.runtime_data, "_import_tariff_cost_statistics"),
    ):
        await entry.runtime_data.async_refresh_from_button()

    expected_overlap_start = end_date - SYNC_OVERLAP
    assert provider.consumption_ranges == [
        (earliest, end_date),
        (expected_overlap_start, end_date),
    ]
    assert provider.maximum_demand_ranges == [
        (earliest, end_date),
        (expected_overlap_start, end_date),
    ]
    unload_platforms.assert_awaited_once_with(
        entry, [Platform.SENSOR, Platform.BUTTON]
    )
    assert forward_setups.await_count == 2
    forward_setups.assert_awaited_with(entry, [Platform.SENSOR, Platform.BUTTON])
    assert len(entry.runtime_data.data.consumption) == 1
    assert len(entry.runtime_data.data.maximum_demand) == 1


async def test_force_full_sync_replaces_history_from_provider_limit(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full resync ignores cursors and replaces, rather than merges, provider data."""

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> FrozenDateTime:
            return cls(2026, 12, 15, 12, tzinfo=tz)

    monkeypatch.setattr(
        "custom_components.energy_data.coordinator.datetime", FrozenDateTime
    )
    timezone = ZoneInfo(hass.config.time_zone)
    provider = _RecordingProvider(timezone)
    earliest = date(2026, 1, 1)
    end_date = date(2026, 12, 14)
    old_date = date(2026, 2, 1)
    old_timestamp = datetime.combine(
        old_date, time.min, tzinfo=timezone
    ).astimezone(UTC)
    old_reading = ConsumptionReading(
        timestamp=old_timestamp,
        local_date=old_date,
        local_time="00:00",
        consumption_kwh=Decimal("2"),
        measurement_quality="measured",
    )
    new_date = date(2026, 12, 14)
    new_timestamp = datetime.combine(
        new_date, time(hour=1), tzinfo=timezone
    ).astimezone(UTC)
    new_reading = ConsumptionReading(
        timestamp=new_timestamp,
        local_date=new_date,
        local_time="01:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    old_demand = MaximumDemand(old_timestamp, Decimal("2.7"))
    new_demand = MaximumDemand(new_timestamp, Decimal("3.7"))
    provider.consumption_response = [old_reading]
    provider.maximum_demand_response = [old_demand]
    entry = _config_entry()
    hass.config_entries.async_forward_entry_setups = AsyncMock()

    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            return_value=provider,
        ),
        patch("custom_components.energy_data.CNMCClient"),
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_consumption_statistics"
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_tariff_cost_statistics"
        ),
    ):
        await hass.config_entries.async_add(entry)
        provider.consumption_response = [new_reading]
        provider.maximum_demand_response = [new_demand]

        await entry.runtime_data.async_force_full_sync_from_button()

    assert entry.runtime_data.data is not None
    assert entry.runtime_data.data.consumption == (new_reading,)
    assert entry.runtime_data.data.maximum_demand == (new_demand,)
    assert provider.contract_calls == 2
    assert provider.consumption_ranges == [(earliest, end_date)] * 2
    assert provider.maximum_demand_ranges == [(earliest, end_date)] * 2
    assert entry.runtime_data.last_update_success is True


@pytest.mark.parametrize(
    ("fail_on_maximum_demand", "expected_maximum_demand_requests"),
    [(False, 1), (True, 2)],
)
async def test_force_full_sync_preserves_snapshot_on_provider_error(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    fail_on_maximum_demand: bool,
    expected_maximum_demand_requests: int,
) -> None:
    """Any failed full-range request leaves the complete stored snapshot unchanged."""

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> FrozenDateTime:
            return cls(2026, 12, 15, 12, tzinfo=tz)

    monkeypatch.setattr(
        "custom_components.energy_data.coordinator.datetime", FrozenDateTime
    )
    timezone = ZoneInfo(hass.config.time_zone)
    provider = _RecordingProvider(timezone)
    entry = _config_entry()
    hass.config_entries.async_forward_entry_setups = AsyncMock()

    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            return_value=provider,
        ),
        patch("custom_components.energy_data.CNMCClient"),
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_consumption_statistics"
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_tariff_cost_statistics"
        ),
        pytest.raises(
            HomeAssistantError,
            match="Unable to fully synchronize.*Provider rate limit reached",
        ),
    ):
        await hass.config_entries.async_add(entry)
        store = Store(
            hass,
            STORE_VERSION,
            f"{DOMAIN}_{entry.entry_id}_electricity_data",
        )
        stored_before = await store.async_load()
        assert stored_before is not None

        provider_error = EnergyDataProviderRateLimitError(
            "Provider rate limit reached"
        )
        if fail_on_maximum_demand:
            provider.maximum_demand_error = provider_error
        else:
            provider.consumption_error = provider_error
        await entry.runtime_data.async_force_full_sync_from_button()

    stored_after = await store.async_load()
    assert stored_after is not None
    assert stored_after == stored_before
    assert entry.runtime_data.last_update_success is True
    assert entry.runtime_data.data is not None
    assert provider.consumption_ranges == [
        (date(2026, 1, 1), date(2026, 12, 14)),
        (date(2026, 1, 1), date(2026, 12, 14)),
    ]
    assert len(provider.maximum_demand_ranges) == expected_maximum_demand_requests


@pytest.mark.parametrize(
    ("provider_error", "setup_error"),
    [
        (EnergyDataProviderAuthenticationError, ConfigEntryAuthFailed),
        (EnergyDataProviderConnectionError, ConfigEntryNotReady),
        (EnergyDataProviderInvalidResponseError, ConfigEntryNotReady),
        (EnergyDataProviderRateLimitError, ConfigEntryNotReady),
        (EnergyDataProviderError, ConfigEntryNotReady),
    ],
)
async def test_setup_entry_maps_provider_errors_to_home_assistant_recovery(
    hass: HomeAssistant,
    provider_error: type[Exception],
    setup_error: type[Exception],
) -> None:
    """Invalid credentials trigger reauth; transient failures remain retryable."""
    coordinator = MagicMock()
    coordinator.async_config_entry_first_refresh = AsyncMock(
        side_effect=provider_error()
    )

    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            return_value=object(),
        ),
        patch("custom_components.energy_data.CNMCClient"),
        patch(
            "custom_components.energy_data.EnergyDataCoordinator",
            return_value=coordinator,
        ),
        pytest.raises(setup_error),
    ):
        await async_setup_entry(hass, _config_entry())


async def test_unload_entry_uses_home_assistant_unload_contract(
    hass: HomeAssistant,
) -> None:
    """Unload delegates platform cleanup and returns no success-shaped value."""
    entry = _config_entry()
    unload_platforms = AsyncMock()
    hass.config_entries.async_unload_platforms_or_raise = unload_platforms

    result = await async_unload_entry(hass, entry)

    assert result is None
    unload_platforms.assert_awaited_once_with(entry, [Platform.SENSOR, Platform.BUTTON])


async def test_remove_entry_deletes_its_persisted_history(hass: HomeAssistant) -> None:
    """Deleting one entry removes only its private synchronization cache."""
    entry = _config_entry()
    other_entry = _config_entry()
    store = Store(
        hass,
        STORE_VERSION,
        f"{DOMAIN}_{entry.entry_id}_electricity_data",
    )
    other_store = Store(
        hass,
        STORE_VERSION,
        f"{DOMAIN}_{other_entry.entry_id}_electricity_data",
    )
    await store.async_save({"consumption": [{"synthetic": True}]})
    await other_store.async_save({"consumption": [{"other_synthetic": True}]})

    await async_remove_entry(hass, entry)

    assert await store.async_load() is None
    assert await other_store.async_load() == {
        "consumption": [{"other_synthetic": True}]
    }
