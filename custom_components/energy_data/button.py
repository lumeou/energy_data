"""Manual synchronization and statistics controls."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EnergyDataCoordinator

PARALLEL_UPDATES = 1


if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import EnergyDataConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyDataConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up per-supply control buttons."""
    async_add_entities(
        [
            SynchronizeButton(entry.runtime_data),
            ForceFullSyncButton(entry.runtime_data),
            ReprocessButton(entry.runtime_data),
            CNMCButton(entry.runtime_data),
        ]
    )


class EnergyDataButton(CoordinatorEntity[EnergyDataCoordinator], ButtonEntity):
    """Base class for per-supply buttons."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EnergyDataCoordinator, key: str) -> None:
        """Initialize a button with the supply's stable identity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.supply_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.supply_id)},
            name=coordinator.config_entry.title,
            manufacturer="Datadis",
            model="Electricity supply",
        )


class SynchronizeButton(EnergyDataButton):
    """Request a coordinated API update."""

    _attr_translation_key = "synchronize"

    def __init__(self, coordinator: EnergyDataCoordinator) -> None:
        """Initialize the synchronization button."""
        super().__init__(coordinator, "synchronize")

    async def async_press(self) -> None:
        """Request a provider refresh."""
        await self.coordinator.async_refresh_from_button()


class ForceFullSyncButton(EnergyDataButton):
    """Replace the local provider history with its full available range."""

    _attr_translation_key = "force_full_sync"

    def __init__(self, coordinator: EnergyDataCoordinator) -> None:
        """Initialize the full synchronization button."""
        super().__init__(coordinator, "force_full_sync")

    async def async_press(self) -> None:
        """Request a full provider synchronization."""
        await self.coordinator.async_force_full_sync_from_button()


class ReprocessButton(EnergyDataButton):
    """Rebuild long-term statistics from locally stored readings."""

    _attr_translation_key = "reprocess_statistics"

    def __init__(self, coordinator: EnergyDataCoordinator) -> None:
        """Initialize the statistics reprocessing button."""
        super().__init__(coordinator, "reprocess_statistics")

    async def async_press(self) -> None:
        """Recalculate costs and reimport statistics without a Datadis request."""
        await self.coordinator.async_reprocess_statistics()


class CNMCButton(EnergyDataButton):
    """Request a PVPC estimate from CNMC after explicit opt-in."""

    _attr_translation_key = "simulate_cnmc"

    def __init__(self, coordinator: EnergyDataCoordinator) -> None:
        """Initialize the opt-in CNMC action."""
        super().__init__(coordinator, "simulate_cnmc")

    @property
    def available(self) -> bool:
        """Only enable data sharing after the user configured CNMC consent."""
        return super().available and self.coordinator.cnmc_enabled

    async def async_press(self) -> None:
        """Send the selected period's curve to CNMC for PVPC simulation."""
        await self.coordinator.async_simulate_cnmc()
