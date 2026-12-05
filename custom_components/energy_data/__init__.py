"""Home Assistant integration for distributor-neutral electricity data."""

from __future__ import annotations

from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api.cnmc.client import CNMCClient
from .api.datadis.client import DatadisClient
from .api.datadis.exceptions import (
    DatadisAuthenticationError,
    DatadisConnectionError,
    DatadisError,
    DatadisInvalidResponse,
    DatadisRateLimitError,
)
from .const import CONF_PASSWORD, CONF_USERNAME
from .coordinator import EnergyDataCoordinator, async_remove_entry_data

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

type EnergyDataConfigEntry = ConfigEntry[EnergyDataCoordinator]
SUPPORTED_PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: EnergyDataConfigEntry) -> None:
    """Set up Energy Data from a config entry."""
    timezone = ZoneInfo(hass.config.time_zone)
    session = async_get_clientsession(hass)
    client = DatadisClient(
        session,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        timezone,
    )
    cnmc_client = CNMCClient(session, timezone)
    coordinator = EnergyDataCoordinator(hass, entry, client, cnmc_client, timezone)
    try:
        await coordinator.async_config_entry_first_refresh()
    except DatadisAuthenticationError as err:
        raise ConfigEntryAuthFailed from err
    except (DatadisConnectionError, DatadisInvalidResponse) as err:
        raise ConfigEntryNotReady from err
    except DatadisRateLimitError as err:
        raise ConfigEntryNotReady from err
    except DatadisError as err:
        raise ConfigEntryNotReady from err

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, SUPPORTED_PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyDataConfigEntry) -> None:
    """Unload a config entry and its entity platforms."""
    await hass.config_entries.async_unload_platforms_or_raise(
        entry, SUPPORTED_PLATFORMS
    )


async def async_remove_entry(
    hass: HomeAssistant, entry: EnergyDataConfigEntry
) -> None:
    """Remove the cached provider history for a deleted config entry."""
    await async_remove_entry_data(hass, entry.entry_id)
