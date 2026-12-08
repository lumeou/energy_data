"""Resumable provider backfill tests."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.energy_data.api.datadis.client import oldest_supported_month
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
    SYNC_OVERLAP,
)
from custom_components.energy_data.coordinator import EnergyDataCoordinator
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    Supply,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


class RateLimitedOnceClient:
    """Return consumption, then rate-limit maximum demand once."""

    def __init__(
        self,
        reading: ConsumptionReading,
        maximum_demand: MaximumDemand,
        contract: Contract,
        rate_limited_endpoint: str,
    ) -> None:
        self.reading = reading
        self.maximum_demand = maximum_demand
        self.contract = contract
        self.rate_limited_endpoint = rate_limited_endpoint
        self.contract_calls = 0
        self.consumption_ranges: list[tuple[date, date]] = []
        self.maximum_demand_ranges: list[tuple[date, date]] = []

    def oldest_supported_date(self, today: date) -> date:
        return oldest_supported_month(today)

    async def async_get_contracts(self, _supply: Supply) -> list[Contract]:
        self.contract_calls += 1
        return [self.contract]

    async def async_get_consumption(
        self, _supply: Supply, start_date: date, end_date: date
    ) -> list[ConsumptionReading]:
        self.consumption_ranges.append((start_date, end_date))
        if (
            self.rate_limited_endpoint == "consumption"
            and len(self.consumption_ranges) == 1
        ):
            raise EnergyDataProviderRateLimitError("Provider rate limit reached")
        return [self.reading]

    async def async_get_maximum_demand(
        self, _supply: Supply, start_date: date, end_date: date
    ) -> list[MaximumDemand]:
        self.maximum_demand_ranges.append((start_date, end_date))
        if (
            self.rate_limited_endpoint == "maximum_demand"
            and len(self.maximum_demand_ranges) == 1
        ):
            raise EnergyDataProviderRateLimitError("Provider rate limit reached")
        return [self.maximum_demand]


@pytest.mark.parametrize("rate_limited_endpoint", ("consumption", "maximum_demand"))
async def test_backfill_persists_successful_endpoint_and_resumes_after_rate_limit(
    hass: HomeAssistant,
    rate_limited_endpoint: str,
) -> None:
    """A later endpoint failure must not discard fetched data or its cursor."""
    timezone = ZoneInfo("Europe/Madrid")
    today = datetime.now(timezone).date()
    end_date = today - timedelta(days=1)
    timestamp = datetime.combine(
        end_date, datetime.min.time(), tzinfo=timezone
    ).astimezone(UTC)
    reading = ConsumptionReading(
        timestamp=timestamp,
        local_date=end_date,
        local_time="00:00",
        consumption_kwh=Decimal("1"),
        measurement_quality="measured",
    )
    contract = Contract(
        start_date=None,
        end_date=None,
        marketer="Test marketer",
        distributor_code="1234",
        contracted_power_kw=(Decimal("5.75"), Decimal("5.75")),
    )
    maximum_demand = MaximumDemand(timestamp, Decimal("3.7"))
    client = RateLimitedOnceClient(
        reading, maximum_demand, contract, rate_limited_endpoint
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
        options={},
        source=SOURCE_USER,
        title="Synthetic supply",
        unique_id="synthetic-supply",
        entry_id="resumable-backfill-test",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=client,
        supply=Supply("ES0000000000000000AA", "1234", 1),
        cnmc_client=object(),
        timezone=timezone,
    )
    await coordinator._async_setup()

    with (
        patch.object(coordinator, "_import_consumption_statistics"),
        patch.object(coordinator, "_import_tariff_cost_statistics"),
        pytest.raises(UpdateFailed, match="Provider rate limit reached"),
    ):
        await coordinator._async_update_data()
    assert coordinator._stored is not None
    assert coordinator._stored["contracts_synced"] is True
    assert (coordinator._stored["consumption_synced_through"] is not None) is (
        rate_limited_endpoint == "maximum_demand"
    )

    earliest = oldest_supported_month(today)
    resumed_coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=client,
        supply=Supply("ES0000000000000000AA", "1234", 1),
        cnmc_client=object(),
        timezone=timezone,
    )
    await resumed_coordinator._async_setup()
    with (
        patch.object(resumed_coordinator, "_import_consumption_statistics"),
        patch.object(resumed_coordinator, "_import_tariff_cost_statistics"),
    ):
        cached_data = await resumed_coordinator._async_update_data()
        assert cached_data.last_synced is None
        assert client.contract_calls == 1
        assert client.consumption_ranges == [(earliest, end_date)]
        assert client.maximum_demand_ranges == (
            [(earliest, end_date)]
            if rate_limited_endpoint == "maximum_demand"
            else []
        )
        if rate_limited_endpoint == "maximum_demand":
            assert cached_data.consumption == (reading,)
        else:
            assert cached_data.consumption == ()
        data = await resumed_coordinator._async_update_data()

    assert client.contract_calls == 1
    expected_consumption_ranges = [(earliest, end_date)]
    if rate_limited_endpoint == "maximum_demand":
        expected_consumption_ranges.append(
            (max(earliest, end_date - SYNC_OVERLAP), end_date)
        )
    else:
        expected_consumption_ranges.append((earliest, end_date))
    assert client.consumption_ranges == expected_consumption_ranges
    expected_maximum_demand_calls = (
        2 if rate_limited_endpoint == "maximum_demand" else 1
    )
    assert (
        client.maximum_demand_ranges
        == [(earliest, end_date)] * expected_maximum_demand_calls
    )
    assert data.consumption == (reading,)
    assert data.maximum_demand == (maximum_demand,)
    assert resumed_coordinator._stored is not None
    assert (
        resumed_coordinator._stored["consumption_synced_through"]
        == end_date.isoformat()
    )
    assert (
        resumed_coordinator._stored["maximum_demand_synced_through"]
        == end_date.isoformat()
    )


async def test_coordinator_logs_unavailable_and_recovery_transitions_once(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Repeated update failures log once until a successful refresh recovers."""
    timezone = ZoneInfo("Europe/Madrid")
    entry = ConfigEntry(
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
        title="Synthetic supply",
        unique_id="transition-log-test",
        entry_id="transition-log-test",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=object(),
        supply=Supply("ES0000000000000000AA", "1234", 1),
        cnmc_client=object(),
        timezone=timezone,
    )
    caplog.set_level(logging.INFO, logger="custom_components.energy_data.coordinator")

    with patch.object(
        coordinator,
        "_async_update_data",
        side_effect=(
            UpdateFailed("synthetic outage"),
            UpdateFailed("synthetic outage"),
            object(),
        ),
    ):
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        await coordinator.async_refresh()

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == "custom_components.energy_data.coordinator"
    ]
    assert messages.count("Error fetching energy_data data: synthetic outage") == 1
    assert messages.count("Fetching energy_data data recovered") == 1


@pytest.mark.parametrize(
    ("provider_error", "coordinator_error"),
    [
        (EnergyDataProviderAuthenticationError, ConfigEntryAuthFailed),
        (EnergyDataProviderConnectionError, UpdateFailed),
        (EnergyDataProviderInvalidResponseError, UpdateFailed),
        (EnergyDataProviderError, UpdateFailed),
    ],
)
async def test_provider_errors_map_to_home_assistant_recovery_states(
    hass: HomeAssistant,
    provider_error: type[Exception],
    coordinator_error: type[Exception],
) -> None:
    entry = ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: "synthetic-cups",
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={},
        source=SOURCE_USER,
        title="Synthetic supply",
        unique_id=f"provider-error-{provider_error.__name__}",
        entry_id=f"provider-error-{provider_error.__name__}",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    client = SimpleNamespace(
        async_get_contracts=AsyncMock(side_effect=provider_error())
    )
    coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=client,
        supply=Supply("synthetic-cups", "1234", 1),
        cnmc_client=object(),
        timezone=ZoneInfo("Europe/Madrid"),
    )

    with pytest.raises(coordinator_error):
        await coordinator._async_update_data()


async def test_future_cursors_skip_provider_requests_after_timezone_change(
    hass: HomeAssistant,
) -> None:
    timezone = ZoneInfo("Europe/Madrid")
    today = datetime.now(timezone).date()
    cursor = (today + timedelta(days=3)).isoformat()
    client = SimpleNamespace(
        async_get_contracts=AsyncMock(),
        async_get_consumption=AsyncMock(),
        async_get_maximum_demand=AsyncMock(),
        oldest_supported_date=oldest_supported_month,
    )
    entry = ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: "synthetic-cups",
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={},
        source=SOURCE_USER,
        title="Synthetic supply",
        unique_id="future-cursors",
        entry_id="future-cursors",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    coordinator = EnergyDataCoordinator(
        hass,
        entry,
        provider=client,
        supply=Supply("synthetic-cups", "1234", 1),
        cnmc_client=object(),
        timezone=timezone,
    )
    coordinator._stored = {
        "contracts": [],
        "contracts_synced": True,
        "consumption": [],
        "consumption_synced_through": cursor,
        "maximum_demand": [],
        "maximum_demand_synced_through": cursor,
    }

    with (
        patch.object(
            coordinator,
            "_async_cost_summaries",
            new=AsyncMock(return_value=(None, None, ())),
        ),
        patch.object(coordinator, "_import_consumption_statistics"),
    ):
        data = await coordinator._async_update_data()

    assert data.contracts == ()
    client.async_get_contracts.assert_not_awaited()
    client.async_get_consumption.assert_not_awaited()
    client.async_get_maximum_demand.assert_not_awaited()
