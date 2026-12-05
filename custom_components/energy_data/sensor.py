"""Sensors for a Datadis supply."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import homeassistant.helpers.entity_registry as er
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import CURRENCY_EURO, UnitOfEnergy, UnitOfPower
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EnergyDataCoordinator
from .costs.tariff_profiles import (
    DEFAULT_TARIFF_PROFILE_ID,
    ConfiguredTariffProfile,
)

if TYPE_CHECKING:
    from datetime import date, datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import EnergyDataConfigEntry
    from .costs.extra_charges import ConfiguredAdditionalCharge


PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EnergyDataSensorDescription(SensorEntityDescription):
    """Describe a sensor backed by the coordinator."""

    value_key: str


SENSORS: tuple[EnergyDataSensorDescription, ...] = (
    EnergyDataSensorDescription(
        key="latest_consumption",
        translation_key="latest_consumption",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_key="latest_consumption",
    ),
    EnergyDataSensorDescription(
        key="latest_generation",
        translation_key="latest_generation",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_key="latest_generation",
    ),
    EnergyDataSensorDescription(
        key="latest_self_consumption",
        translation_key="latest_self_consumption",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_key="latest_self_consumption",
    ),
    EnergyDataSensorDescription(
        key="latest_export",
        translation_key="latest_export",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=3,
        value_key="latest_export",
    ),
    EnergyDataSensorDescription(
        key="maximum_demand",
        translation_key="maximum_demand",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=3,
        value_key="maximum_demand",
    ),
    EnergyDataSensorDescription(
        key="data_quality",
        translation_key="data_quality",
        device_class=SensorDeviceClass.ENUM,
        options=["measured", "estimated", "unknown", "unresolved_time"],
        value_key="data_quality",
    ),
    EnergyDataSensorDescription(
        key="last_synced",
        translation_key="last_synced",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_key="last_synced",
    ),
    EnergyDataSensorDescription(
        key="latest_energy_cost",
        translation_key="latest_energy_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=4,
        value_key="latest_energy_cost",
    ),
    EnergyDataSensorDescription(
        key="month_energy_cost",
        translation_key="month_energy_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_energy_cost",
    ),
    EnergyDataSensorDescription(
        key="projected_month_energy_cost",
        translation_key="projected_month_energy_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="projected_month_energy_cost",
    ),
    EnergyDataSensorDescription(
        key="energy_cost_coverage",
        translation_key="energy_cost_coverage",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "complete",
            "partial",
            "no_price_history",
            "unconfigured",
            "awaiting_day",
        ],
        value_key="energy_cost_coverage",
    ),
    EnergyDataSensorDescription(
        key="energy_cost_covered_days",
        translation_key="energy_cost_covered_days",
        value_key="energy_cost_covered_days",
    ),
    EnergyDataSensorDescription(
        key="energy_cost_uncovered_hours",
        translation_key="energy_cost_uncovered_hours",
        value_key="energy_cost_uncovered_hours",
    ),
    EnergyDataSensorDescription(
        key="energy_cost_cutoff",
        translation_key="energy_cost_cutoff",
        device_class=SensorDeviceClass.DATE,
        value_key="energy_cost_cutoff",
    ),
    EnergyDataSensorDescription(
        key="latest_tariff_cost",
        translation_key="latest_tariff_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=4,
        value_key="latest_tariff_cost",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_cost",
        translation_key="month_tariff_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_cost",
    ),
    EnergyDataSensorDescription(
        key="projected_month_tariff_cost",
        translation_key="projected_month_tariff_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="projected_month_tariff_cost",
    ),
    EnergyDataSensorDescription(
        key="tariff_cost_coverage",
        translation_key="tariff_cost_coverage",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "complete",
            "partial",
            "no_price_history",
            "unconfigured",
            "awaiting_day",
        ],
        value_key="tariff_cost_coverage",
    ),
    EnergyDataSensorDescription(
        key="tariff_cost_covered_days",
        translation_key="tariff_cost_covered_days",
        value_key="tariff_cost_covered_days",
    ),
    EnergyDataSensorDescription(
        key="tariff_cost_uncovered_hours",
        translation_key="tariff_cost_uncovered_hours",
        value_key="tariff_cost_uncovered_hours",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_energy_cost",
        translation_key="month_tariff_energy_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_energy_cost",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_power_cost",
        translation_key="month_tariff_power_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_power_cost",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_fixed_cost",
        translation_key="month_tariff_fixed_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_fixed_cost",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_social_bonus_cost",
        translation_key="month_tariff_social_bonus_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_social_bonus_cost",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_export_credit",
        translation_key="month_tariff_export_credit",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_export_credit",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_taxes",
        translation_key="month_tariff_taxes",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_taxes",
    ),
    EnergyDataSensorDescription(
        key="month_tariff_additional_charges",
        translation_key="month_tariff_additional_charges",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="month_tariff_additional_charges",
    ),
    EnergyDataSensorDescription(
        key="cnmc_estimate_status",
        translation_key="cnmc_estimate_status",
        device_class=SensorDeviceClass.ENUM,
        options=["disabled", "not_calculated", "calculated"],
        value_key="cnmc_estimate_status",
    ),
    EnergyDataSensorDescription(
        key="cnmc_total_cost",
        translation_key="cnmc_total_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="cnmc_total_cost",
    ),
    EnergyDataSensorDescription(
        key="cnmc_energy_cost",
        translation_key="cnmc_energy_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="cnmc_energy_cost",
    ),
    EnergyDataSensorDescription(
        key="cnmc_power_cost",
        translation_key="cnmc_power_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="cnmc_power_cost",
    ),
    EnergyDataSensorDescription(
        key="cnmc_rent_cost",
        translation_key="cnmc_rent_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="cnmc_rent_cost",
    ),
    EnergyDataSensorDescription(
        key="cnmc_tax_cost",
        translation_key="cnmc_tax_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY_EURO,
        suggested_display_precision=2,
        value_key="cnmc_tax_cost",
    ),
)

TARIFF_SENSORS = tuple(
    description
    for description in SENSORS
    if description.value_key.startswith(
        ("latest_tariff", "month_tariff", "projected_month_tariff", "tariff_cost")
    )
)
TARIFF_SENSOR_KEYS = {description.key for description in TARIFF_SENSORS}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyDataConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up coordinator-backed sensors."""
    coordinator = entry.runtime_data
    charge_prefix = f"{coordinator.supply_id}_additional_charge_"
    profile_prefix = f"{coordinator.supply_id}_tariff_profile_"
    default_profile = coordinator.tariff_profiles[0]
    charge_unique_ids = {
        f"{charge_prefix}{charge.charge_id}"
        for charge in default_profile.additional_charges
    }
    profile_unique_ids = {
        f"{profile_prefix}{profile.profile_id}_{description.key}"
        for profile in coordinator.tariff_profiles[1:]
        for description in TARIFF_SENSORS
    }
    profile_unique_ids.update(
        f"{profile_prefix}{profile.profile_id}_additional_charge_{charge.charge_id}"
        for profile in coordinator.tariff_profiles[1:]
        for charge in profile.additional_charges
    )
    entity_registry = er.async_get(hass)
    for registry_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        is_removed_charge = (
            registry_entry.unique_id.startswith(charge_prefix)
            and registry_entry.unique_id not in charge_unique_ids
        )
        is_removed_profile_entity = (
            registry_entry.unique_id.startswith(profile_prefix)
            and registry_entry.unique_id not in profile_unique_ids
        )
        if is_removed_charge or is_removed_profile_entity:
            entity_registry.async_remove(registry_entry.entity_id)
    entities: list[SensorEntity] = [
        EnergyDataSensor(coordinator, description)
        for description in SENSORS
        if description.key not in TARIFF_SENSOR_KEYS
    ]
    entities.extend(
        EnergyDataSensor(coordinator, description, profile=default_profile)
        for description in TARIFF_SENSORS
    )
    for profile in coordinator.tariff_profiles[1:]:
        entities.extend(
            EnergyDataSensor(coordinator, description, profile=profile)
            for description in TARIFF_SENSORS
        )
    entities.extend(ContractPowerSensor(coordinator, index) for index in range(3))
    entities.extend(
        AdditionalChargeCostSensor(coordinator, charge, profile=default_profile)
        for charge in default_profile.additional_charges
    )
    for profile in coordinator.tariff_profiles[1:]:
        entities.extend(
            AdditionalChargeCostSensor(coordinator, charge, profile=profile)
            for charge in profile.additional_charges
        )
    async_add_entities(entities)


class EnergyDataSensor(CoordinatorEntity[EnergyDataCoordinator], SensorEntity):
    """Expose the latest verified Datadis reading or status."""

    entity_description: EnergyDataSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EnergyDataCoordinator,
        description: EnergyDataSensorDescription,
        *,
        profile: ConfiguredTariffProfile | None = None,
    ) -> None:
        """Initialize a supply sensor with a stable CUPS-derived identity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._tariff_profile_id = (
            profile.profile_id if profile is not None else DEFAULT_TARIFF_PROFILE_ID
        )
        if description.key in TARIFF_SENSOR_KEYS and profile is not None:
            if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID:
                self._attr_unique_id = f"{coordinator.supply_id}_{description.key}"
            else:
                self._attr_unique_id = (
                    f"{coordinator.supply_id}_tariff_profile_"
                    f"{profile.profile_id}_{description.key}"
                )
            self._attr_translation_placeholders = {
                "profile_name": profile.name,
            }
        else:
            self._attr_unique_id = f"{coordinator.supply_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.supply_id)},
            name=coordinator.config_entry.title,
            manufacturer="Datadis",
            model="Electricity supply",
        )

    @property
    def native_value(self) -> float | str | date | datetime | None:
        """Return the requested coordinator value without inventing defaults."""
        data = self.coordinator.data
        match self.entity_description.value_key:
            case "latest_consumption":
                reading = data.latest_consumption
                return float(reading.consumption_kwh) if reading else None
            case "latest_generation":
                reading = data.latest_reading
                return (
                    float(reading.generation_kwh)
                    if reading and reading.generation_kwh is not None
                    else None
                )
            case "latest_self_consumption":
                reading = data.latest_reading
                return (
                    float(reading.self_consumption_kwh)
                    if reading and reading.self_consumption_kwh is not None
                    else None
                )
            case "latest_export":
                reading = data.latest_reading
                return (
                    float(reading.surplus_kwh)
                    if reading and reading.surplus_kwh is not None
                    else None
                )
            case "maximum_demand":
                maximum_demand = data.latest_maximum_demand
                return float(maximum_demand.value_kw) if maximum_demand else None
            case "data_quality":
                latest = data.latest_reading
                if latest is None:
                    return None
                return latest.quality
            case "last_synced":
                return data.last_synced
            case "latest_energy_cost":
                value = data.energy_cost.latest_hour_eur
                return float(value) if value is not None else None
            case "month_energy_cost":
                value = data.energy_cost.month_complete_days_eur
                return float(value) if value is not None else None
            case "projected_month_energy_cost":
                value = data.energy_cost.projected_month_eur
                return float(value) if value is not None else None
            case "energy_cost_coverage":
                return data.energy_cost.coverage_state
            case "energy_cost_covered_days":
                return data.energy_cost.covered_days
            case "energy_cost_uncovered_hours":
                return data.energy_cost.uncovered_hours
            case "energy_cost_cutoff":
                return data.energy_cost.cutoff_date
            case "latest_tariff_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).latest_hour_eur
                return float(value) if value is not None else None
            case "month_tariff_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_complete_days_eur
                return float(value) if value is not None else None
            case "projected_month_tariff_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).projected_month_eur
                return float(value) if value is not None else None
            case "tariff_cost_coverage":
                return data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).coverage_state
            case "tariff_cost_covered_days":
                return data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).covered_days
            case "tariff_cost_uncovered_hours":
                return data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).uncovered_hours
            case "month_tariff_energy_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_energy_eur
                return float(value) if value is not None else None
            case "month_tariff_power_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_power_eur
                return float(value) if value is not None else None
            case "month_tariff_fixed_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_fixed_eur
                return float(value) if value is not None else None
            case "month_tariff_social_bonus_cost":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_social_bonus_eur
                return float(value) if value is not None else None
            case "month_tariff_export_credit":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_export_credit_eur
                return float(value) if value is not None else None
            case "month_tariff_taxes":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_taxes_eur
                return float(value) if value is not None else None
            case "month_tariff_additional_charges":
                value = data.tariff_cost_for_profile(
                    self._tariff_profile_id
                ).month_additional_charges_eur
                return float(value) if value is not None else None
            case "cnmc_estimate_status":
                if not self.coordinator.cnmc_enabled:
                    return "disabled"
                return "calculated" if data.cnmc_estimate else "not_calculated"
            case "cnmc_total_cost":
                estimate = data.cnmc_estimate
                return float(estimate.total_eur) if estimate else None
            case "cnmc_energy_cost":
                estimate = data.cnmc_estimate
                return (
                    float(estimate.energy_eur)
                    if estimate and estimate.energy_eur is not None
                    else None
                )
            case "cnmc_power_cost":
                estimate = data.cnmc_estimate
                return (
                    float(estimate.power_eur)
                    if estimate and estimate.power_eur is not None
                    else None
                )
            case "cnmc_rent_cost":
                estimate = data.cnmc_estimate
                return (
                    float(estimate.rent_eur)
                    if estimate and estimate.rent_eur is not None
                    else None
                )
            case "cnmc_tax_cost":
                estimate = data.cnmc_estimate
                return (
                    float(estimate.tax_eur)
                    if estimate and estimate.tax_eur is not None
                    else None
                )
        return None


class AdditionalChargeCostSensor(
    CoordinatorEntity[EnergyDataCoordinator], SensorEntity
):
    """Expose the monthly total for one configured additional charge."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY_EURO
    _attr_suggested_display_precision = 2

    def __init__(
        self,
        coordinator: EnergyDataCoordinator,
        charge: ConfiguredAdditionalCharge,
        *,
        profile: ConfiguredTariffProfile,
    ) -> None:
        """Initialize a stable entity for a configured charge ID."""
        super().__init__(coordinator)
        self._charge_id = charge.charge_id
        self._profile_id = profile.profile_id
        if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID:
            self._attr_name = charge.name
            self._attr_unique_id = (
                f"{coordinator.supply_id}_additional_charge_{charge.charge_id}"
            )
        else:
            self._attr_translation_key = "profile_additional_charge_cost"
            self._attr_translation_placeholders = {
                "profile_name": profile.name,
                "charge_name": charge.name,
            }
            self._attr_unique_id = (
                f"{coordinator.supply_id}_tariff_profile_{profile.profile_id}_"
                f"additional_charge_{charge.charge_id}"
            )
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.supply_id)},
            name=coordinator.config_entry.title,
            manufacturer="Datadis",
            model="Electricity supply",
        )

    @property
    def native_value(self) -> float | None:
        """Return the charge total from fully covered days."""
        amount = dict(
            self.coordinator.data.tariff_cost_for_profile(
                self._profile_id
            ).additional_charge_costs
        ).get(self._charge_id)
        return float(amount) if amount is not None else None


class ContractPowerSensor(CoordinatorEntity[EnergyDataCoordinator], SensorEntity):
    """Expose a contracted-power value from the active provider contract."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_suggested_display_precision = 2

    def __init__(
        self,
        coordinator: EnergyDataCoordinator,
        index: int,
    ) -> None:
        """Initialize one contract power period."""
        super().__init__(coordinator)
        self._index = index
        self._attr_translation_key = f"contracted_power_p{index + 1}"
        self._attr_unique_id = f"{coordinator.supply_id}_contracted_power_p{index + 1}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.supply_id)},
            name=coordinator.config_entry.title,
            manufacturer="Datadis",
            model="Electricity supply",
        )

    @property
    def native_value(self) -> float | None:
        """Return the active contract power."""
        contract = self.coordinator.data.current_contract
        if contract is None or self._index >= len(contract.contracted_power_kw):
            return None
        return float(contract.contracted_power_kw[self._index])
