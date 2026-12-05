"""Home Assistant config-entry lifecycle tests with mocked provider clients."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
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
