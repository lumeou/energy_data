"""Home Assistant integration for distributor-neutral electricity data."""

from __future__ import annotations

from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api.cnmc.client import CNMCClient
from .api.provider import (
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderError,
    create_energy_data_provider,
)
from .const import (
    CONF_CUPS,
    CONF_DISTRIBUTOR_CODE,
    CONF_PASSWORD,
    CONF_POINT_TYPE,
    CONF_USERNAME,
    DOMAIN,
)
from .coordinator import EnergyDataCoordinator, async_remove_entry_data
from .models import Supply
from .services import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

type EnergyDataConfigEntry = ConfigEntry[EnergyDataCoordinator]
SUPPORTED_PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up integration-wide actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EnergyDataConfigEntry) -> None:
    """Set up Energy Data from a config entry."""
    timezone = ZoneInfo(hass.config.time_zone)
    session = async_get_clientsession(hass)
    provider = create_energy_data_provider(
        session,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        timezone,
    )
    supply = Supply(
        cups=entry.data[CONF_CUPS],
        distributor_code=entry.data[CONF_DISTRIBUTOR_CODE],
        point_type=entry.data[CONF_POINT_TYPE],
    )
    cnmc_client = CNMCClient(session, timezone)
    coordinator = EnergyDataCoordinator(
        hass, entry, provider, supply, cnmc_client, timezone
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except EnergyDataProviderAuthenticationError as err:
        raise ConfigEntryAuthFailed from err
    except EnergyDataProviderError as err:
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
