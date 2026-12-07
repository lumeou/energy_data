"""Home Assistant entity registration tests with synthetic provider data."""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import homeassistant.helpers.entity_registry as er
import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import async_get as async_get_device_registry
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.energy_data.const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
    OPT_ADDITIONAL_CHARGES,
    OPT_CNMC_ENABLED,
    OPT_CNMC_POSTAL_CODE,
    OPT_ENERGY_PRICE_ENTITY,
    OPT_POWER_CHARGE_ENTITY,
    OPT_TARIFF_PROFILES,
)
from custom_components.energy_data.models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
)

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo

    from homeassistant.core import HomeAssistant

CUPS = "ES0000000000000000AA"


class MockDatadisClient:
    """Provide one measured reading and contract without network requests."""

    def __init__(self, _session, _username, _password, timezone: ZoneInfo) -> None:
        self.timezone = timezone

    def oldest_supported_date(self, today: date) -> date:
        return today.replace(year=today.year - 1, month=1, day=1)

    async def async_get_consumption(
        self, _supply, _start_date: date, end_date: date
    ) -> list[ConsumptionReading]:
        timestamp = datetime.combine(
            end_date, time(hour=1), tzinfo=self.timezone
        ).astimezone(UTC)
        return [
            ConsumptionReading(
                timestamp=timestamp,
                local_date=end_date,
                local_time="01:00",
                consumption_kwh=Decimal("1.25"),
                measurement_quality="measured",
            )
        ]

    async def async_get_maximum_demand(
        self, _supply, _start_date: date, end_date: date
    ) -> list[MaximumDemand]:
        timestamp = datetime.combine(
            end_date, time(hour=1), tzinfo=self.timezone
        ).astimezone(UTC)
        return [MaximumDemand(timestamp, Decimal("3.7"))]

    async def async_get_contracts(self, _supply) -> list[Contract]:
        return [
            Contract(
                start_date=None,
                end_date=None,
                marketer="Test marketer",
                distributor_code="1234",
                contracted_power_kw=(Decimal("4.6"), Decimal("4.6")),
            )
        ]


async def test_setup_registers_supply_entities_and_keeps_missing_values_unknown(
    hass: HomeAssistant,
) -> None:
    """Entity registry identities are stable and absent provider data stays absent."""
    entry = ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: CUPS,
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={
            OPT_ENERGY_PRICE_ENTITY: "sensor.hourly_energy_price",
            OPT_POWER_CHARGE_ENTITY: "sensor.daily_power_charge",
            OPT_ADDITIONAL_CHARGES: [
                {
                    "id": "community_fee",
                    "name": "Community fee",
                    "entity_id": "sensor.community_fee",
                    "basis": "per_kwh",
                    "electricity_taxable": True,
                }
            ],
            OPT_TARIFF_PROFILES: [
                {
                    "id": "market-offer",
                    "name": "Market offer",
                    OPT_ENERGY_PRICE_ENTITY: "sensor.market_energy_price",
                    OPT_ADDITIONAL_CHARGES: [
                        {
                            "id": "service",
                            "name": "Service fee",
                            "entity_id": "sensor.market_service_fee",
                            "basis": "per_kwh",
                            "electricity_taxable": False,
                        }
                    ],
                }
            ],
        },
        source=SOURCE_USER,
        title="Test supply",
        unique_id="test-supply",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    history_query = AsyncMock(
        side_effect=lambda _hass, entity_ids, readings: {
            entity_id: {
                int(readings[0].timestamp.timestamp()): Decimal(
                    "0.2"
                    if entity_id == "sensor.hourly_energy_price"
                    else "0.4"
                    if entity_id == "sensor.market_energy_price"
                    else "0.24"
                )
            }
            for entity_id in entity_ids
        }
    )
    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            MockDatadisClient,
        ),
        patch(
            "custom_components.energy_data.coordinator.async_get_hourly_entity_values",
            new=history_query,
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_consumption_statistics"
        ),
        patch(
            "custom_components.energy_data.coordinator.EnergyDataCoordinator._import_tariff_cost_statistics"
        ),
    ):
        await hass.config_entries.async_add(entry)

    assert entry.state is ConfigEntryState.LOADED
    history_query.assert_awaited_once()
    assert history_query.await_args.args[1] == {
        "sensor.hourly_energy_price",
        "sensor.daily_power_charge",
        "sensor.community_fee",
        "sensor.market_energy_price",
        "sensor.market_service_fee",
    }
    supply_id = hashlib.sha256(CUPS.encode()).hexdigest()[:20]
    entity_registry = er.async_get(hass)
    consumption_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_latest_consumption"
    )
    generation_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_latest_generation"
    )
    power_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_maximum_demand"
    )
    tariff_cost_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_month_tariff_cost"
    )
    latest_tariff_cost_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_latest_tariff_cost"
    )
    tariff_coverage_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_tariff_cost_coverage"
    )
    additional_charges_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_month_tariff_additional_charges"
    )
    community_fee_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{supply_id}_additional_charge_community_fee"
    )
    cnmc_button_id = entity_registry.async_get_entity_id(
        "button", DOMAIN, f"{supply_id}_simulate_cnmc"
    )

    assert consumption_entity_id is not None
    assert hass.states.get(consumption_entity_id).state == "1.25"
    assert generation_entity_id is not None
    assert hass.states.get(generation_entity_id).state == "unknown"
    assert power_entity_id is not None
    assert hass.states.get(power_entity_id).state == "3.7"
    assert tariff_cost_entity_id is not None
    assert hass.states.get(tariff_cost_entity_id).state == "unknown"
    assert latest_tariff_cost_entity_id is not None
    assert hass.states.get(latest_tariff_cost_entity_id).state == "0.56"
    assert tariff_coverage_entity_id is not None
    assert hass.states.get(tariff_coverage_entity_id).state == "partial"
    market_cost_entity_id = entity_registry.async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{supply_id}_tariff_profile_market-offer_latest_tariff_cost",
    )
    assert market_cost_entity_id is not None
    assert hass.states.get(market_cost_entity_id).state == "0.8"
    assert (
        "Market offer"
        in hass.states.get(market_cost_entity_id).attributes["friendly_name"]
    )
    market_charge_entity_id = entity_registry.async_get_entity_id(
        "sensor",
        DOMAIN,
        f"{supply_id}_tariff_profile_market-offer_additional_charge_service",
    )
    assert market_charge_entity_id is not None
    assert additional_charges_entity_id is not None
    assert community_fee_entity_id is not None
    assert hass.states.get(community_fee_entity_id).state == "unknown"
    assert cnmc_button_id is not None
    assert hass.states.get(cnmc_button_id).state == "unavailable"
    cnmc_request = AsyncMock()
    with (
        patch.object(
            entry.runtime_data.cnmc_client,
            "async_calculate_bill",
            cnmc_request,
        ),
        pytest.raises(UpdateFailed, match="CNMC data sharing is not enabled"),
    ):
        await entry.runtime_data.async_simulate_cnmc()
    cnmc_request.assert_not_awaited()

    device_registry = async_get_device_registry(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, supply_id), entry.entry_id
    )
    assert device is not None
    assert device.config_entry_id == entry.entry_id

    hass.config_entries.async_update_entry(
        entry,
        options={
            OPT_ENERGY_PRICE_ENTITY: "sensor.hourly_energy_price",
            OPT_POWER_CHARGE_ENTITY: "sensor.daily_power_charge",
        },
    )
    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            MockDatadisClient,
        ),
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
        assert await hass.config_entries.async_reload(entry.entry_id)

    assert (
        entity_registry.async_get_entity_id(
            "sensor", DOMAIN, f"{supply_id}_additional_charge_community_fee"
        )
        is None
    )
    assert (
        entity_registry.async_get_entity_id(
            "sensor",
            DOMAIN,
            f"{supply_id}_tariff_profile_market-offer_latest_tariff_cost",
        )
        is None
    )
    assert (
        entity_registry.async_get_entity_id(
            "sensor",
            DOMAIN,
            f"{supply_id}_tariff_profile_market-offer_additional_charge_service",
        )
        is None
    )


async def test_button_actions_delegate_to_coordinator_after_opt_in(
    hass: HomeAssistant,
) -> None:
    """Button services reach their coordinator actions without live requests."""
    entry = ConfigEntry(
        domain=DOMAIN,
        data={
            CONF_USERNAME: "test-user",
            CONF_PASSWORD: "test-password",
            CONF_CUPS: CUPS,
            CONF_DISTRIBUTOR_CODE: "1234",
            CONF_POINT_TYPE: 1,
        },
        options={
            OPT_CNMC_ENABLED: True,
            OPT_CNMC_POSTAL_CODE: "28013",
        },
        source=SOURCE_USER,
        title="Test supply",
        unique_id="test-supply-buttons",
        version=1,
        minor_version=1,
        discovery_keys={},
        subentries_data=(),
    )
    with (
        patch(
            "custom_components.energy_data.async_get_clientsession",
            return_value=object(),
        ),
        patch(
            "custom_components.energy_data.create_energy_data_provider",
            MockDatadisClient,
        ),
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

    supply_id = hashlib.sha256(CUPS.encode()).hexdigest()[:20]
    registry = er.async_get(hass)
    synchronize_button_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{supply_id}_synchronize"
    )
    force_full_sync_button_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{supply_id}_force_full_sync"
    )
    reprocess_button_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{supply_id}_reprocess_statistics"
    )
    cnmc_button_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{supply_id}_simulate_cnmc"
    )
    assert synchronize_button_id is not None
    assert force_full_sync_button_id is not None
    assert reprocess_button_id is not None
    assert cnmc_button_id is not None
    cnmc_state = hass.states.get(cnmc_button_id)
    assert cnmc_state is not None
    assert cnmc_state.state != "unavailable"

    refresh = AsyncMock()
    force_full_sync = AsyncMock()
    reprocess = AsyncMock()
    simulate_cnmc = AsyncMock()
    with (
        patch.object(entry.runtime_data, "async_refresh_from_button", refresh),
        patch.object(
            entry.runtime_data,
            "async_force_full_sync_from_button",
            force_full_sync,
        ),
        patch.object(entry.runtime_data, "async_reprocess_statistics", reprocess),
        patch.object(entry.runtime_data, "async_simulate_cnmc", simulate_cnmc),
    ):
        for entity_id in (
            synchronize_button_id,
            force_full_sync_button_id,
            reprocess_button_id,
            cnmc_button_id,
        ):
            await hass.services.async_call(
                "button",
                "press",
                {"entity_id": entity_id},
                blocking=True,
            )

    refresh.assert_awaited_once_with()
    force_full_sync.assert_awaited_once_with()
    reprocess.assert_awaited_once_with()
    simulate_cnmc.assert_awaited_once_with()

    action_methods = (
        (synchronize_button_id, "async_refresh_from_button"),
        (force_full_sync_button_id, "async_force_full_sync_from_button"),
        (reprocess_button_id, "async_reprocess_statistics"),
        (cnmc_button_id, "async_simulate_cnmc"),
    )
    for entity_id, method_name in action_methods:
        with (
            patch.object(
                entry.runtime_data,
                method_name,
                new=AsyncMock(
                    side_effect=HomeAssistantError("Synthetic button failure")
                ),
            ),
            pytest.raises(HomeAssistantError, match="Synthetic button failure"),
        ):
            await hass.services.async_call(
                "button",
                "press",
                {"entity_id": entity_id},
                blocking=True,
            )

    entry.runtime_data.last_update_success = False
    with (
        patch.object(entry.runtime_data, "async_request_refresh", new=AsyncMock()),
        pytest.raises(
            HomeAssistantError, match="Unable to synchronize electricity data"
        ),
    ):
        await entry.runtime_data.async_refresh_from_button()
    with (
        patch.object(entry.runtime_data, "async_refresh", new=AsyncMock()),
        pytest.raises(
            HomeAssistantError, match="Unable to fully synchronize electricity data"
        ),
    ):
        await entry.runtime_data.async_force_full_sync_from_button()
