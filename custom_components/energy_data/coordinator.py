"""Shared provider updates and Recorder statistics import."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.const import CURRENCY_EURO, UnitOfEnergy
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    HomeAssistantError,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util.unit_conversion import EnergyConverter

from .api.cnmc.client import build_consumption_csv
from .api.cnmc.exceptions import CNMCError, CNMCIncompleteConsumption
from .api.cnmc.models import CNMCBillEstimate
from .api.provider import (
    EnergyDataProvider,
    EnergyDataProviderAuthenticationError,
    EnergyDataProviderConnectionError,
    EnergyDataProviderError,
    EnergyDataProviderInvalidResponseError,
    EnergyDataProviderRateLimitError,
)
from .const import (
    DOMAIN,
    LEGACY_OPT_POWER_PRICE_P1_ENTITY,
    LEGACY_OPT_POWER_PRICE_P2_ENTITY,
    OPT_ADDITIONAL_CHARGES,
    OPT_CNMC_AUTOCONSUMPTION,
    OPT_CNMC_ENABLED,
    OPT_CNMC_POSTAL_CODE,
    OPT_CNMC_PV_INSTALLATION_DATE,
    OPT_CNMC_PV_POWER_KW,
    STORE_VERSION,
    SYNC_OVERLAP,
    UPDATE_INTERVAL,
)
from .costs.extra_charges import parse_configured_additional_charges
from .costs.history import (
    EnergyCostSummary,
    TariffCostSummary,
    async_get_hourly_entity_values,
    calculate_energy_cost_summary,
    calculate_tariff_cost_summary,
)
from .costs.history_series import (
    HistoryGranularity,
    TariffCostHistory,
    calculate_tariff_cost_history,
)
from .costs.tariff_profiles import (
    DEFAULT_TARIFF_PROFILE_ID,
    ConfiguredTariffProfile,
    parse_configured_tariff_profiles,
)
from .local_time import resolve_interval_start_from_end_label
from .models import (
    ConsumptionReading,
    Contract,
    MaximumDemand,
    MeasurementQuality,
    Supply,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from zoneinfo import ZoneInfo

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .api.cnmc.client import CNMCClient
_LOGGER = logging.getLogger(__name__)
_STORE_KEY = "electricity_data"
_STATISTICS_EARLIEST_TIME = datetime(1970, 1, 1, tzinfo=UTC)


def _profile_configured_entities(profile: ConfiguredTariffProfile) -> dict[str, str]:
    """Include the profile's separately configured additional charges."""
    entities = profile.configured_entities
    for charge in profile.additional_charges:
        entities[f"additional_charge:{charge.charge_id}"] = charge.entity_id
    return entities


def _tariff_cost_statistic_id(supply_id: str, profile_id: str) -> str:
    """Build an opaque, stable Recorder statistic ID for one tariff profile."""
    profile_hash = hashlib.sha256(profile_id.encode()).hexdigest()[:12]
    return f"{DOMAIN}:{supply_id}_{profile_hash}_tariff_cost"


def _statistics_start_time(start_date: date, timezone: ZoneInfo) -> datetime:
    """Convert a local import date to a safe UTC Recorder clear boundary."""
    if start_date == date.min:
        # Recorder subtracts the statistic period from this value while clearing.
        return _STATISTICS_EARLIEST_TIME
    return datetime.combine(start_date, time.min, tzinfo=timezone).astimezone(UTC)


def _cnmc_contract_for_period(
    contracts: tuple[Contract, ...], start_date: date, end_date: date
) -> Contract | None:
    """Return one dated contract covering the whole CNMC billing month."""
    matching = [
        contract
        for contract in contracts
        if contract.start_date is not None
        and contract.start_date <= start_date
        and (contract.end_date is None or contract.end_date >= end_date)
        and len(contract.contracted_power_kw) >= 2
    ]
    return matching[0] if len(matching) == 1 else None


def _entry_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Create the local history store for one config entry."""
    return Store(hass, STORE_VERSION, f"{DOMAIN}_{entry_id}_{_STORE_KEY}")


async def async_remove_entry_data(hass: HomeAssistant, entry_id: str) -> None:
    """Remove cached readings when their config entry is deleted."""
    await _entry_store(hass, entry_id).async_remove()


@dataclass(frozen=True, slots=True)
class TariffProfileCost:
    """Cost result associated with one non-default tariff profile."""

    profile_id: str
    name: str
    summary: TariffCostSummary


@dataclass(frozen=True, slots=True)
class TariffProfileHistory:
    """Historical rows associated with one configured tariff profile."""

    profile_id: str
    name: str
    statistic_id: str
    history: TariffCostHistory


@dataclass(frozen=True, slots=True)
class EnergyData:
    """Current and historical normalized data for one supply."""

    supply: Supply
    contracts: tuple[Contract, ...]
    consumption: tuple[ConsumptionReading, ...]
    maximum_demand: tuple[MaximumDemand, ...]
    last_synced: datetime | None
    energy_cost: EnergyCostSummary
    tariff_cost: TariffCostSummary
    as_of_date: date | None = None
    tariff_profile_costs: tuple[TariffProfileCost, ...] = ()
    cnmc_estimate: CNMCBillEstimate | None = None
    cnmc_estimates: tuple[CNMCBillEstimate, ...] = ()

    def tariff_cost_for_profile(self, profile_id: str) -> TariffCostSummary:
        """Return the calculated cost summary for a configured profile."""
        if profile_id == DEFAULT_TARIFF_PROFILE_ID:
            return self.tariff_cost
        for profile_cost in self.tariff_profile_costs:
            if profile_cost.profile_id == profile_id:
                return profile_cost.summary
        raise KeyError(f"No calculated tariff profile exists for {profile_id}")

    @property
    def latest_consumption(self) -> ConsumptionReading | None:
        """Return the newest provider reading in local calendar order."""
        return self.latest_reading

    @property
    def latest_reading(self) -> ConsumptionReading | None:
        """Return the newest reading, retaining unresolved local intervals."""
        return max(
            self.consumption,
            key=lambda item: (
                item.local_date,
                item.local_time or "",
                item.local_occurrence,
            ),
            default=None,
        )

    @property
    def latest_maximum_demand(self) -> MaximumDemand | None:
        """Return the newest maximum-demand reading."""
        return max(self.maximum_demand, key=lambda item: item.timestamp, default=None)

    @property
    def current_contract(self) -> Contract | None:
        """Return the contract active today, if the provider reports one."""
        today = self.as_of_date
        if today is None:
            if self.last_synced is None:
                return None
            today = self.last_synced.date()
        active = [
            contract
            for contract in self.contracts
            if (contract.start_date is None or contract.start_date <= today)
            and (contract.end_date is None or contract.end_date >= today)
        ]
        return max(
            active,
            key=lambda contract: contract.start_date or date.min,
            default=None,
        )


class EnergyDataCoordinator(DataUpdateCoordinator[EnergyData]):
    """Fetch provider data once and expose it to all entities."""

    config_entry: ConfigEntry[EnergyDataCoordinator]

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[EnergyDataCoordinator],
        provider: EnergyDataProvider,
        supply: Supply,
        cnmc_client: CNMCClient,
        timezone: ZoneInfo,
    ) -> None:
        """Initialize the coordinator and native HA storage."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.provider = provider
        self.cnmc_client = cnmc_client
        self.timezone = timezone
        self.supply = supply
        self.supply_id = hashlib.sha256(self.supply.cups.encode()).hexdigest()[:20]
        self._store = _entry_store(hass, entry.entry_id)
        self._stored: dict[str, Any] | None = None
        self._use_cached_store_on_startup = False
        self._force_full_sync_requested = False
        self._force_full_sync_error: str | None = None
        try:
            self.tariff_profiles = parse_configured_tariff_profiles(dict(entry.options))
        except ValueError as err:
            try:
                parse_configured_additional_charges(
                    entry.options.get(OPT_ADDITIONAL_CHARGES)
                )
            except ValueError as charges_err:
                raise ConfigEntryError(
                    "Saved additional tariff charges are invalid"
                ) from charges_err
            raise ConfigEntryError("Saved tariff profile options are invalid") from err
        self._legacy_power_rates_configured = any(
            entry.options.get(option)
            for option in (
                LEGACY_OPT_POWER_PRICE_P1_ENTITY,
                LEGACY_OPT_POWER_PRICE_P2_ENTITY,
            )
        )
        if self._legacy_power_rates_configured:
            _LOGGER.warning(
                "Period-specific power rate options are no longer supported. "
                "Configure a sensor with the total daily power charge; tariff "
                "coverage will remain partial until then."
            )

    @property
    def cnmc_enabled(self) -> bool:
        """Return whether the user explicitly enabled CNMC data sharing."""
        return self.config_entry.options.get(OPT_CNMC_ENABLED, False) is True

    async def async_refresh_from_button(self) -> None:
        """Refresh provider data and surface refresh failures to the action."""
        await self.async_request_refresh()
        if not self.last_update_success:
            raise HomeAssistantError("Unable to synchronize electricity data")

    async def async_force_full_sync_from_button(self) -> None:
        """Replace stored provider history with the provider's full available range."""
        self._force_full_sync_error = None
        self._force_full_sync_requested = True
        try:
            await self.async_refresh()
            full_sync_completed = not self._force_full_sync_requested
        finally:
            self._force_full_sync_requested = False
        if (
            self._force_full_sync_error is not None
            or not full_sync_completed
            or not self.last_update_success
        ):
            error = self._force_full_sync_error
            suffix = f": {error}" if error else ""
            raise HomeAssistantError(
                f"Unable to fully synchronize electricity data{suffix}"
            )

    def _retain_cached_data_after_full_sync_failure(
        self, force_full_sync: bool, error: str
    ) -> EnergyData | None:
        """Keep valid cached data available when an explicit full sync fails."""
        if not force_full_sync or self.data is None:
            return None
        self._force_full_sync_error = error
        _LOGGER.warning(
            "Full history resynchronization failed; keeping the last successful data"
        )
        return self.data

    async def _async_setup(self) -> None:
        """Load the cached history before the first incremental update."""
        stored = await self._store.async_load()
        if stored is not None and not isinstance(stored, dict):
            raise UpdateFailed("Stored electricity data has an invalid shape")
        self._stored = stored
        self._use_cached_store_on_startup = stored is not None

    async def _async_update_data(self) -> EnergyData:
        """Fetch new readings and update the local history."""
        force_full_sync = self._force_full_sync_requested
        self._force_full_sync_requested = False
        use_cached_store = self._use_cached_store_on_startup and not force_full_sync
        self._use_cached_store_on_startup = False
        now = datetime.now(self.timezone)
        today = now.date()
        end_date = today - timedelta(days=1)

        try:
            contracts = self._load_contracts()
            if use_cached_store:
                consumption_start = date.min
            elif force_full_sync:
                contracts = await self.provider.async_get_contracts(self.supply)
                full_sync_start = self.provider.oldest_supported_date(today)
                consumption_start = full_sync_start
                maximum_demand_start = full_sync_start
                readings = None
                if consumption_start is not None and consumption_start <= end_date:
                    readings = await self.provider.async_get_consumption(
                        self.supply, consumption_start, end_date
                    )
                maximum_demand = None
                if (
                    maximum_demand_start is not None
                    and maximum_demand_start <= end_date
                ):
                    maximum_demand = await self.provider.async_get_maximum_demand(
                        self.supply, maximum_demand_start, end_date
                    )
                await self._async_persist_partial(
                    contracts=contracts,
                    consumption=readings,
                    consumption_synced_through=(
                        end_date if readings is not None else None
                    ),
                    maximum_demand=maximum_demand,
                    maximum_demand_synced_through=(
                        end_date if maximum_demand is not None else None
                    ),
                    replace_consumption=readings is not None,
                    replace_maximum_demand=maximum_demand is not None,
                )
            else:
                if not self._contracts_are_synced():
                    contracts = await self.provider.async_get_contracts(self.supply)
                    await self._async_persist_partial(contracts=contracts)

                consumption_start = self._sync_start_date(
                    today, "consumption_synced_through"
                )
                if consumption_start <= end_date:
                    readings = await self.provider.async_get_consumption(
                        self.supply, consumption_start, end_date
                    )
                    await self._async_persist_partial(
                        consumption=readings,
                        consumption_synced_through=end_date,
                    )

                maximum_demand_start = self._sync_start_date(
                    today, "maximum_demand_synced_through"
                )
                if maximum_demand_start <= end_date:
                    maximum_demand = await self.provider.async_get_maximum_demand(
                        self.supply, maximum_demand_start, end_date
                    )
                    await self._async_persist_partial(
                        maximum_demand=maximum_demand,
                        maximum_demand_synced_through=end_date,
                    )
        except EnergyDataProviderAuthenticationError as err:
            raise ConfigEntryAuthFailed from err
        except EnergyDataProviderRateLimitError as err:
            cached_data = self._retain_cached_data_after_full_sync_failure(
                force_full_sync, "Provider rate limit reached"
            )
            if cached_data is not None:
                return cached_data
            raise UpdateFailed("Provider rate limit reached") from err
        except (
            EnergyDataProviderConnectionError,
            EnergyDataProviderInvalidResponseError,
        ) as err:
            cached_data = self._retain_cached_data_after_full_sync_failure(
                force_full_sync, "Unable to update electricity data"
            )
            if cached_data is not None:
                return cached_data
            raise UpdateFailed("Unable to update electricity data") from err
        except EnergyDataProviderError as err:
            cached_data = self._retain_cached_data_after_full_sync_failure(
                force_full_sync, "Unable to update electricity data"
            )
            if cached_data is not None:
                return cached_data
            raise UpdateFailed("Unable to update electricity data") from err

        merged_readings = self._load_consumption()
        merged_maximum = self._load_maximum_demand()
        (
            energy_cost,
            tariff_cost,
            tariff_profile_costs,
        ) = await self._async_cost_summaries(
            merged_readings,
            now,
            statistics_start=(
                date.min if self.data is None or force_full_sync else consumption_start
            ),
        )
        stored_cnmc_estimates = self._load_cnmc_estimates()
        data = EnergyData(
            supply=self.supply,
            contracts=tuple(contracts),
            consumption=tuple(merged_readings),
            maximum_demand=tuple(merged_maximum),
            last_synced=self._load_last_synced() if use_cached_store else now,
            as_of_date=today,
            energy_cost=energy_cost,
            tariff_cost=tariff_cost,
            tariff_profile_costs=tariff_profile_costs,
            cnmc_estimate=(
                self.data.cnmc_estimate
                if self.data
                else (stored_cnmc_estimates[-1] if stored_cnmc_estimates else None)
            ),
            cnmc_estimates=tuple(stored_cnmc_estimates),
        )
        if not use_cached_store:
            stored = self._serialize(data)
            await self._store.async_save(stored)
            self._stored = stored
        statistics_start = (
            date.min if force_full_sync or use_cached_store else consumption_start
        )
        self._import_reading_statistics(data, statistics_start)
        return data

    async def _async_cost_summaries(
        self,
        readings: list[ConsumptionReading],
        now: datetime,
        *,
        statistics_start: date | None = None,
    ) -> tuple[
        EnergyCostSummary,
        TariffCostSummary,
        tuple[TariffProfileCost, ...],
    ]:
        """Calculate all named tariff summaries from one Recorder query."""
        entities_by_profile: dict[str, dict[str, str]] = {}
        all_entity_ids: set[str] = set()
        for profile in self.tariff_profiles:
            configured_entities = _profile_configured_entities(profile)
            entities_by_profile[profile.profile_id] = configured_entities
            all_entity_ids.update(configured_entities.values())
        hourly_values = await async_get_hourly_entity_values(
            self.hass, all_entity_ids, readings
        )
        default_profile = self.tariff_profiles[0]
        default_entities = entities_by_profile[default_profile.profile_id]
        energy_entity_id = default_entities.get("energy_price")
        energy_cost = calculate_energy_cost_summary(
            readings,
            (
                hourly_values.get(energy_entity_id, {})
                if energy_entity_id is not None
                else {}
            ),
            now.date(),
            self.timezone,
            configured=energy_entity_id is not None,
        )
        tariff_cost: TariffCostSummary | None = None
        profile_costs: list[TariffProfileCost] = []
        for profile in self.tariff_profiles:
            summary = calculate_tariff_cost_summary(
                readings,
                hourly_values,
                now.date(),
                self.timezone,
                configured_entities=entities_by_profile[profile.profile_id],
                additional_charges=profile.additional_charges,
                legacy_power_rates_configured=(
                    self._legacy_power_rates_configured
                    if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID
                    else False
                ),
            )
            if statistics_start is not None and readings:
                history = calculate_tariff_cost_history(
                    readings,
                    hourly_values,
                    self.timezone,
                    configured_entities=entities_by_profile[profile.profile_id],
                    additional_charges=profile.additional_charges,
                    legacy_power_rates_configured=(
                        self._legacy_power_rates_configured
                        if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID
                        else False
                    ),
                    granularity="monthly",
                    start_date=min(item.local_date for item in readings),
                    end_date=max(item.local_date for item in readings),
                )
                self._import_tariff_cost_statistics(
                    profile,
                    history.complete_hourly_costs,
                    statistics_start,
                )
            if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID:
                tariff_cost = summary
            else:
                profile_costs.append(
                    TariffProfileCost(profile.profile_id, profile.name, summary)
                )
        if tariff_cost is None:
            raise ValueError("The default tariff profile is missing")
        return energy_cost, tariff_cost, tuple(profile_costs)

    async def async_get_tariff_history(
        self,
        granularity: HistoryGranularity,
        start_date: date | None,
        end_date: date | None,
        profile_id: str | None,
    ) -> tuple[date | None, date | None, tuple[TariffProfileHistory, ...]]:
        """Return historical cost rows for selected configured profiles."""
        if self.data is None:
            raise UpdateFailed("No electricity history is loaded")
        readings = list(self.data.consumption)
        resolved_start: date | None
        resolved_end: date | None
        if readings:
            resolved_start = start_date or min(item.local_date for item in readings)
            resolved_end = end_date or max(item.local_date for item in readings)
        else:
            resolved_start = start_date
            resolved_end = end_date
        if (
            resolved_start is not None
            and resolved_end is not None
            and resolved_start > resolved_end
        ):
            raise ValueError("start_date must be on or before end_date")
        selected_readings = [
            item
            for item in readings
            if resolved_start is not None
            and resolved_end is not None
            and resolved_start <= item.local_date <= resolved_end
        ]

        selected_profiles = tuple(
            profile
            for profile in self.tariff_profiles
            if profile_id is None or profile.profile_id == profile_id
        )
        if profile_id is not None and not selected_profiles:
            raise KeyError(f"No tariff profile exists for {profile_id}")
        if resolved_start is None or resolved_end is None:
            return (
                resolved_start,
                resolved_end,
                tuple(
                    TariffProfileHistory(
                        profile.profile_id,
                        profile.name,
                        _tariff_cost_statistic_id(self.supply_id, profile.profile_id),
                        TariffCostHistory((), ()),
                    )
                    for profile in selected_profiles
                ),
            )

        entities_by_profile = {
            profile.profile_id: _profile_configured_entities(profile)
            for profile in selected_profiles
        }
        entity_ids = {
            entity_id
            for entities in entities_by_profile.values()
            for entity_id in entities.values()
        }
        hourly_values = await async_get_hourly_entity_values(
            self.hass, entity_ids, selected_readings
        )
        profile_histories = tuple(
            TariffProfileHistory(
                profile.profile_id,
                profile.name,
                _tariff_cost_statistic_id(self.supply_id, profile.profile_id),
                calculate_tariff_cost_history(
                    selected_readings,
                    hourly_values,
                    self.timezone,
                    configured_entities=entities_by_profile[profile.profile_id],
                    additional_charges=profile.additional_charges,
                    legacy_power_rates_configured=(
                        self._legacy_power_rates_configured
                        if profile.profile_id == DEFAULT_TARIFF_PROFILE_ID
                        else False
                    ),
                    granularity=granularity,
                    start_date=resolved_start,
                    end_date=resolved_end,
                ),
            )
            for profile in selected_profiles
        )
        return resolved_start, resolved_end, profile_histories

    def _import_tariff_cost_statistics(
        self,
        profile: ConfiguredTariffProfile,
        hourly_costs: tuple[tuple[datetime, Decimal], ...],
        start_date: date,
    ) -> None:
        """Import covered hourly costs as long-term statistics for one profile."""
        statistic_id = _tariff_cost_statistic_id(self.supply_id, profile.profile_id)
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{profile.name} estimated cost",
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=None,
            unit_of_measurement=CURRENCY_EURO,
        )
        import_start = date.min if start_date == date.min else start_date - SYNC_OVERLAP
        start_time = _statistics_start_time(import_start, self.timezone)
        end_time = datetime.now(UTC)
        if start_time >= end_time:
            return
        get_instance(self.hass).async_clear_statistics(
            [statistic_id],
            start_time=start_time,
            end_time=end_time,
        )
        cumulative = Decimal(0)
        statistics: list[StatisticData] = []
        for timestamp, amount in sorted(
            hourly_costs, key=lambda item: item[0].timestamp()
        ):
            cumulative += amount
            if timestamp.astimezone(self.timezone).date() < import_start:
                continue
            start = timestamp.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
            statistics.append(
                StatisticData(
                    start=start,
                    state=float(amount),
                    sum=float(cumulative),
                )
            )
        if statistics:
            async_add_external_statistics(self.hass, metadata, statistics)

    def _sync_start_date(self, today: date, cursor_key: str) -> date:
        """Choose a resource-specific full-history start or correction overlap."""
        earliest = self.provider.oldest_supported_date(today)
        latest = self._sync_cursor(cursor_key)
        if latest is None:
            if cursor_key == "consumption_synced_through":
                consumption = self._load_consumption()
                latest = max((item.local_date for item in consumption), default=None)
            else:
                maximum_demand = self._load_maximum_demand()
                latest = max(
                    (
                        item.timestamp.astimezone(self.timezone).date()
                        for item in maximum_demand
                    ),
                    default=None,
                )
        if latest is None:
            latest = self._legacy_sync_date()
        if latest is None:
            return earliest
        return max(earliest, latest - SYNC_OVERLAP)

    def _sync_cursor(self, cursor_key: str) -> date | None:
        """Read a persisted endpoint cursor, rejecting malformed state."""
        if not self._stored:
            return None
        value = self._stored.get(cursor_key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise UpdateFailed(f"Stored {cursor_key} is invalid")
        try:
            return date.fromisoformat(value)
        except ValueError as err:
            raise UpdateFailed(f"Stored {cursor_key} is invalid") from err

    def _load_last_synced(self) -> datetime | None:
        """Restore the timestamp of the last successful provider update."""
        if not self._stored or "last_synced" not in self._stored:
            return None
        value = self._stored["last_synced"]
        if not isinstance(value, str):
            raise UpdateFailed("Stored last_synced is invalid")
        try:
            last_synced = datetime.fromisoformat(value)
        except ValueError as err:
            raise UpdateFailed("Stored last_synced is invalid") from err
        if last_synced.tzinfo is None or last_synced.utcoffset() is None:
            raise UpdateFailed("Stored last_synced is invalid")
        return last_synced.astimezone(self.timezone)

    def _legacy_sync_date(self) -> date | None:
        """Recover the last successful date from stores created before cursors."""
        last_synced = self._load_last_synced()
        if last_synced is None:
            return None
        return last_synced.date() - timedelta(days=1)

    def _contracts_are_synced(self) -> bool:
        """Check the persisted success marker, including legacy complete stores."""
        if not self._stored:
            return False
        synced = self._stored.get("contracts_synced")
        if isinstance(synced, bool):
            return synced
        return "last_synced" in self._stored or bool(self._load_contracts())

    def _load_contracts(self) -> list[Contract]:
        """Restore normalized contracts from native HA storage."""
        if not self._stored:
            return []
        return [
            Contract(
                start_date=date.fromisoformat(item["start_date"])
                if item["start_date"]
                else None,
                end_date=date.fromisoformat(item["end_date"])
                if item["end_date"]
                else None,
                marketer=item["marketer"],
                distributor_code=item["distributor_code"],
                contracted_power_kw=tuple(
                    Decimal(value) for value in item["contracted_power_kw"]
                ),
            )
            for item in self._stored.get("contracts", [])
        ]

    def _load_consumption(self) -> list[ConsumptionReading]:
        """Restore normalized starts, migrating stores with end-time labels."""
        if not self._stored:
            return []
        time_role = self._stored.get("consumption_time_role")
        if time_role not in (None, "interval_start"):
            raise ValueError("Stored consumption time role is invalid")
        legacy_end_labels = time_role is None
        readings: list[ConsumptionReading] = []
        for item in self._stored.get("consumption", []):
            stored_date = date.fromisoformat(item["local_date"])
            stored_time = item["local_time"]
            if legacy_end_labels:
                if not isinstance(stored_time, str):
                    raise ValueError("Stored consumption local_time is invalid")
                timestamp, _ = resolve_interval_start_from_end_label(
                    stored_date, stored_time, self.timezone
                )
                source_date = stored_date
                source_time = stored_time
                local_date = (
                    timestamp.astimezone(self.timezone).date()
                    if timestamp is not None
                    else source_date
                )
                local_time = (
                    timestamp.astimezone(self.timezone).strftime("%H:%M")
                    if timestamp is not None
                    else None
                )
            else:
                local_date = stored_date
                if stored_time is not None and not isinstance(stored_time, str):
                    raise ValueError("Stored consumption local_time is invalid")
                local_time = stored_time
                raw_timestamp = item.get("timestamp")
                if raw_timestamp is None:
                    timestamp = None
                elif isinstance(raw_timestamp, str):
                    stored_timestamp = datetime.fromisoformat(raw_timestamp)
                    if (
                        stored_timestamp.tzinfo is None
                        or stored_timestamp.utcoffset() is None
                    ):
                        raise ValueError("Stored consumption timestamp is invalid")
                    timestamp = stored_timestamp.astimezone(self.timezone)
                    local_timestamp = timestamp
                    if (
                        local_time is None
                        or local_timestamp.date() != local_date
                        or local_timestamp.strftime("%H:%M") != local_time
                    ):
                        raise ValueError(
                            "Stored consumption timestamp does not match local start"
                        )
                else:
                    raise ValueError("Stored consumption timestamp is invalid")

                raw_source_date = item.get("source_date")
                raw_source_time = item.get("source_time")
                if raw_source_date is None and raw_source_time is None:
                    source_date = None
                    source_time = None
                elif isinstance(raw_source_date, str) and isinstance(
                    raw_source_time, str
                ):
                    source_date = date.fromisoformat(raw_source_date)
                    source_time = raw_source_time
                    expected_start, _ = resolve_interval_start_from_end_label(
                        source_date, source_time, self.timezone
                    )
                    if expected_start is None:
                        timestamps_match = timestamp is None
                    else:
                        timestamps_match = (
                            timestamp is not None
                            and expected_start.astimezone(UTC)
                            == timestamp.astimezone(UTC)
                        )
                    if not timestamps_match:
                        raise ValueError(
                            "Stored source label does not match local start"
                        )
                else:
                    raise ValueError("Stored consumption source label is invalid")
            readings.append(
                ConsumptionReading(
                    timestamp=timestamp,
                    local_date=local_date,
                    local_time=local_time,
                    consumption_kwh=Decimal(item["consumption_kwh"]),
                    measurement_quality=self._stored_measurement_quality(item),
                    local_occurrence=item.get("local_occurrence", 0),
                    surplus_kwh=Decimal(item["surplus_kwh"])
                    if item["surplus_kwh"] is not None
                    else None,
                    generation_kwh=Decimal(item["generation_kwh"])
                    if item["generation_kwh"] is not None
                    else None,
                    self_consumption_kwh=Decimal(item["self_consumption_kwh"])
                    if item["self_consumption_kwh"] is not None
                    else None,
                    tariff_period=item["tariff_period"],
                    source_date=source_date,
                    source_time=source_time,
                )
            )
        return readings

    @staticmethod
    def _stored_measurement_quality(item: dict[str, Any]) -> MeasurementQuality:
        """Read normalized quality, migrating stores written before ARC-06."""
        quality = item.get("measurement_quality")
        if quality in ("measured", "estimated", "unknown"):
            return quality
        if quality is not None:
            raise ValueError("Stored consumption quality is invalid")

        obtain_method = item.get("obtain_method")
        if not isinstance(obtain_method, str):
            raise ValueError("Stored consumption quality is missing")
        match obtain_method.casefold():
            case "real":
                return "measured"
            case "estimated":
                return "estimated"
            case _:
                return "unknown"

    def _load_maximum_demand(self) -> list[MaximumDemand]:
        """Restore normalized maximum demand from native HA storage."""
        if not self._stored:
            return []
        return [
            MaximumDemand(
                timestamp=datetime.fromisoformat(item["timestamp"]),
                value_kw=Decimal(item["value_kw"]),
                tariff_period=item["tariff_period"],
            )
            for item in self._stored.get("maximum_demand", [])
        ]

    @staticmethod
    def _merge_consumption(
        old: list[ConsumptionReading], new: list[ConsumptionReading]
    ) -> list[ConsumptionReading]:
        """Replace overlapping records idempotently."""
        updated_identities = {
            EnergyDataCoordinator._consumption_identity(item) for item in new
        }
        merged = {
            EnergyDataCoordinator._consumption_key(item): item
            for item in old
            if EnergyDataCoordinator._consumption_identity(item)
            not in updated_identities
        }
        merged.update(
            {EnergyDataCoordinator._consumption_key(item): item for item in new}
        )
        return sorted(
            merged.values(),
            key=lambda item: (
                item.timestamp.timestamp() if item.timestamp else float("inf"),
                item.local_date,
                item.local_time or "",
            ),
        )

    @staticmethod
    def _consumption_key(item: ConsumptionReading) -> str:
        """Build a stable key that retains unresolved daylight-saving rows."""
        if item.timestamp is not None:
            return item.timestamp.isoformat()
        if item.source_date is not None and item.source_time is not None:
            return (
                f"unresolved:{item.source_date}:{item.source_time}:"
                f"{item.local_occurrence}"
            )
        return f"unresolved:{item.local_date}:{item.local_time}:{item.local_occurrence}"

    @staticmethod
    def _consumption_identity(item: ConsumptionReading) -> str:
        """Identify overlapping provider labels across resolved/unresolved updates."""
        if item.source_date is not None and item.source_time is not None:
            return (
                f"source:{item.source_date}:{item.source_time}:{item.local_occurrence}"
            )
        return f"local:{item.local_date}:{item.local_time}:{item.local_occurrence}"

    @staticmethod
    def _merge_maximum(
        old: list[MaximumDemand], new: list[MaximumDemand]
    ) -> list[MaximumDemand]:
        """Replace maximum-demand records by instant."""
        merged = {item.timestamp.isoformat(): item for item in old}
        merged.update({item.timestamp.isoformat(): item for item in new})
        return sorted(merged.values(), key=lambda item: item.timestamp)

    def _serialize(self, data: EnergyData) -> dict[str, Any]:
        """Serialize normalized data without provider responses or credentials."""
        stored = self._serialize_components(
            list(data.contracts),
            list(data.consumption),
            list(data.maximum_demand),
        )
        stored.update(
            {
                "contracts_synced": True,
                "consumption_synced_through": (self._stored or {}).get(
                    "consumption_synced_through"
                ),
                "maximum_demand_synced_through": (self._stored or {}).get(
                    "maximum_demand_synced_through"
                ),
                "cnmc_estimates": [
                    self._serialize_cnmc_estimate(item) for item in data.cnmc_estimates
                ],
            }
        )
        if data.last_synced is not None:
            stored["last_synced"] = data.last_synced.isoformat()
        return stored

    @staticmethod
    def _serialize_cnmc_estimate(estimate: CNMCBillEstimate) -> dict[str, str | None]:
        """Serialize a monthly CNMC result without request or account data."""
        return {
            "start_date": estimate.start_date.isoformat(),
            "end_date": estimate.end_date.isoformat(),
            "total_eur": str(estimate.total_eur),
            "energy_eur": (
                str(estimate.energy_eur) if estimate.energy_eur is not None else None
            ),
            "power_eur": (
                str(estimate.power_eur) if estimate.power_eur is not None else None
            ),
            "rent_eur": (
                str(estimate.rent_eur) if estimate.rent_eur is not None else None
            ),
            "tax_eur": (
                str(estimate.tax_eur) if estimate.tax_eur is not None else None
            ),
        }

    def _load_cnmc_estimates(self) -> list[CNMCBillEstimate]:
        """Restore saved monthly CNMC estimates from the local store."""
        if not self._stored:
            return []
        raw_estimates = self._stored.get("cnmc_estimates", [])
        if not isinstance(raw_estimates, list):
            raise ValueError("Stored CNMC estimates are invalid")
        estimates: list[CNMCBillEstimate] = []
        for item in raw_estimates:
            if not isinstance(item, dict):
                raise ValueError("Stored CNMC estimate is invalid")

            def parse_amount(
                raw_value: Any, *, required: bool = False
            ) -> Decimal | None:
                if raw_value is None and not required:
                    return None
                if not isinstance(raw_value, str):
                    raise ValueError("Stored CNMC estimate amount is invalid")
                try:
                    amount = Decimal(raw_value)
                except InvalidOperation:
                    raise ValueError("Stored CNMC estimate amount is invalid") from None
                if not amount.is_finite():
                    raise ValueError("Stored CNMC estimate amount is invalid")
                return amount

            total = parse_amount(item.get("total_eur"), required=True)
            if total is None:
                raise ValueError("Stored CNMC estimate total is missing")
            try:
                start_date = date.fromisoformat(item["start_date"])
                end_date = date.fromisoformat(item["end_date"])
            except KeyError, TypeError, ValueError:
                raise ValueError("Stored CNMC estimate period is invalid") from None
            if start_date > end_date:
                raise ValueError("Stored CNMC estimate period is invalid")
            estimates.append(
                CNMCBillEstimate(
                    start_date=start_date,
                    end_date=end_date,
                    total_eur=total,
                    energy_eur=parse_amount(item.get("energy_eur")),
                    power_eur=parse_amount(item.get("power_eur")),
                    rent_eur=parse_amount(item.get("rent_eur")),
                    tax_eur=parse_amount(item.get("tax_eur")),
                )
            )
        return sorted(estimates, key=lambda item: item.start_date)

    async def _async_persist_partial(
        self,
        *,
        contracts: list[Contract] | None = None,
        consumption: list[ConsumptionReading] | None = None,
        consumption_synced_through: date | None = None,
        maximum_demand: list[MaximumDemand] | None = None,
        maximum_demand_synced_through: date | None = None,
        replace_consumption: bool = False,
        replace_maximum_demand: bool = False,
    ) -> None:
        """Persist each successful provider resource before requesting the next."""
        if consumption is not None and consumption_synced_through is None:
            raise ValueError("A successful consumption request needs a sync cursor")
        if maximum_demand is not None and maximum_demand_synced_through is None:
            raise ValueError("A successful maximum-demand request needs a sync cursor")
        if replace_consumption and consumption is None:
            raise ValueError("Replacing consumption needs a successful response")
        if replace_maximum_demand and maximum_demand is None:
            raise ValueError("Replacing maximum demand needs a successful response")

        if replace_consumption:
            if consumption is None:
                raise ValueError("Replacing consumption needs a successful response")
            stored_consumption = consumption
        else:
            stored_consumption = self._merge_consumption(
                self._load_consumption(), consumption or []
            )
        if replace_maximum_demand:
            if maximum_demand is None:
                raise ValueError("Replacing maximum demand needs a successful response")
            stored_maximum_demand = maximum_demand
        else:
            stored_maximum_demand = self._merge_maximum(
                self._load_maximum_demand(), maximum_demand or []
            )

        stored = self._serialize_components(
            contracts if contracts is not None else self._load_contracts(),
            stored_consumption,
            stored_maximum_demand,
        )
        if self._stored and "last_synced" in self._stored:
            stored["last_synced"] = self._stored["last_synced"]
        stored["contracts_synced"] = (
            contracts is not None or self._contracts_are_synced()
        )
        stored["consumption_synced_through"] = (
            consumption_synced_through.isoformat()
            if consumption_synced_through is not None
            else (self._stored or {}).get("consumption_synced_through")
        )
        stored["maximum_demand_synced_through"] = (
            maximum_demand_synced_through.isoformat()
            if maximum_demand_synced_through is not None
            else (self._stored or {}).get("maximum_demand_synced_through")
        )
        stored["cnmc_estimates"] = (self._stored or {}).get("cnmc_estimates", [])
        await self._store.async_save(stored)
        self._stored = stored

    @staticmethod
    def _serialize_components(
        contracts: list[Contract],
        consumption: list[ConsumptionReading],
        maximum_demand: list[MaximumDemand],
    ) -> dict[str, Any]:
        """Serialize normalized provider data without credentials or raw payloads."""
        return {
            "consumption_time_role": "interval_start",
            "contracts": [
                {
                    "start_date": item.start_date.isoformat()
                    if item.start_date
                    else None,
                    "end_date": item.end_date.isoformat() if item.end_date else None,
                    "marketer": item.marketer,
                    "distributor_code": item.distributor_code,
                    "contracted_power_kw": [
                        str(value) for value in item.contracted_power_kw
                    ],
                }
                for item in contracts
            ],
            "consumption": [
                {
                    "timestamp": item.timestamp.isoformat() if item.timestamp else None,
                    "local_date": item.local_date.isoformat(),
                    "local_time": item.local_time,
                    "source_date": (
                        item.source_date.isoformat()
                        if item.source_date is not None
                        else None
                    ),
                    "source_time": item.source_time,
                    "local_occurrence": item.local_occurrence,
                    "consumption_kwh": str(item.consumption_kwh),
                    "measurement_quality": item.measurement_quality,
                    "surplus_kwh": str(item.surplus_kwh)
                    if item.surplus_kwh is not None
                    else None,
                    "generation_kwh": str(item.generation_kwh)
                    if item.generation_kwh is not None
                    else None,
                    "self_consumption_kwh": str(item.self_consumption_kwh)
                    if item.self_consumption_kwh is not None
                    else None,
                    "tariff_period": item.tariff_period,
                }
                for item in consumption
            ],
            "maximum_demand": [
                {
                    "timestamp": item.timestamp.isoformat(),
                    "value_kw": str(item.value_kw),
                    "tariff_period": item.tariff_period,
                }
                for item in maximum_demand
            ],
        }

    def _import_reading_statistics(self, data: EnergyData, start_date: date) -> None:
        """Import measured consumption, export and self-consumption statistics."""
        self._import_consumption_statistics(data, start_date)
        self._import_export_statistics(data, start_date)
        self._import_self_consumption_statistics(data, start_date)

    def _import_consumption_statistics(
        self, data: EnergyData, start_date: date
    ) -> None:
        """Import measured hourly consumption as external long-term statistics."""
        self._import_energy_statistics(
            data,
            start_date,
            statistic_suffix="consumption",
            statistic_name="imported energy",
            value_getter=lambda item: item.consumption_kwh,
        )

    def _import_export_statistics(self, data: EnergyData, start_date: date) -> None:
        """Import measured hourly exported energy as long-term statistics."""
        self._import_energy_statistics(
            data,
            start_date,
            statistic_suffix="export",
            statistic_name="exported energy",
            value_getter=lambda item: item.surplus_kwh,
        )

    def _import_self_consumption_statistics(
        self, data: EnergyData, start_date: date
    ) -> None:
        """Import measured hourly self-consumption as long-term statistics."""
        self._import_energy_statistics(
            data,
            start_date,
            statistic_suffix="self_consumption",
            statistic_name="self-consumed energy",
            value_getter=lambda item: item.self_consumption_kwh,
        )

    def _import_energy_statistics(
        self,
        data: EnergyData,
        start_date: date,
        *,
        statistic_suffix: str,
        statistic_name: str,
        value_getter: Callable[[ConsumptionReading], Decimal | None],
    ) -> None:
        """Import one measured hourly energy value as external statistics."""
        statistic_id = f"{DOMAIN}:{self.supply_id}_{statistic_suffix}"
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{self.config_entry.title} {statistic_name}",
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=EnergyConverter.UNIT_CLASS,
            unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        )
        import_start = date.min if start_date == date.min else start_date - SYNC_OVERLAP
        start_time = _statistics_start_time(import_start, self.timezone)
        end_time = datetime.now(UTC)
        if start_time >= end_time:
            return
        get_instance(self.hass).async_clear_statistics(
            [statistic_id],
            start_time=start_time,
            end_time=end_time,
        )
        measured: list[tuple[ConsumptionReading, Decimal]] = []
        for item in data.consumption:
            if not item.is_real or item.timestamp is None:
                continue
            value = value_getter(item)
            if value is not None:
                measured.append((item, value))
        measured.sort(
            key=lambda pair: (
                pair[0].timestamp.timestamp()
                if pair[0].timestamp is not None
                else float("-inf")
            )
        )
        if not measured:
            return

        cumulative = Decimal(0)
        statistics: list[StatisticData] = []
        for item, value in measured:
            assert item.timestamp is not None
            cumulative += value
            if item.local_date < import_start:
                continue
            statistics.append(
                StatisticData(
                    start=item.timestamp.replace(minute=0, second=0, microsecond=0),
                    state=float(value),
                    sum=float(cumulative),
                )
            )
        if statistics:
            async_add_external_statistics(self.hass, metadata, statistics)

    async def async_reprocess_statistics(self) -> None:
        """Replace all imported consumption statistics from the stored history."""
        if self.data is None:
            raise UpdateFailed("No electricity history is loaded")
        (
            energy_cost,
            tariff_cost,
            tariff_profile_costs,
        ) = await self._async_cost_summaries(
            list(self.data.consumption),
            datetime.now(self.timezone),
            statistics_start=date.min,
        )
        data = replace(
            self.data,
            energy_cost=energy_cost,
            tariff_cost=tariff_cost,
            tariff_profile_costs=tariff_profile_costs,
        )
        self.async_set_updated_data(data)
        self._import_reading_statistics(data, date.min)
        self._import_cnmc_statistics(data.cnmc_estimates)

    async def async_simulate_cnmc(self) -> None:
        """Recalculate all complete monthly PVPC estimates after explicit opt-in."""
        if not self.cnmc_enabled:
            raise UpdateFailed("CNMC data sharing is not enabled")
        if self.data is None:
            raise UpdateFailed("No electricity history is loaded")
        postal_code = self.config_entry.options.get(OPT_CNMC_POSTAL_CODE)
        contracts = self.data.contracts
        if (
            not isinstance(postal_code, str)
            or len(postal_code) != 5
            or not postal_code.isdigit()
            or not any(len(contract.contracted_power_kw) >= 2 for contract in contracts)
        ):
            raise UpdateFailed(
                "CNMC simulation requires postal code and two power periods"
            )

        autoconsumption_enabled = self.config_entry.options.get(
            OPT_CNMC_AUTOCONSUMPTION, False
        )
        if type(autoconsumption_enabled) is not bool:
            raise UpdateFailed(
                "CNMC autoconsumption setting is invalid"
            )
        autoconsumption_power: Decimal | None = None
        autoconsumption_start: date | None = None
        if autoconsumption_enabled:
            raw_power = self.config_entry.options.get(OPT_CNMC_PV_POWER_KW)
            raw_start = self.config_entry.options.get(
                OPT_CNMC_PV_INSTALLATION_DATE
            )
            try:
                autoconsumption_power = Decimal(str(raw_power))
            except (InvalidOperation, ValueError):
                raise UpdateFailed(
                    "CNMC autoconsumption requires valid PV power and "
                    "installation date"
                ) from None
            if (
                not autoconsumption_power.is_finite()
                or autoconsumption_power <= 0
                or not isinstance(raw_start, str)
            ):
                raise UpdateFailed(
                    "CNMC autoconsumption requires valid PV power and "
                    "installation date"
                )
            try:
                autoconsumption_start = date.fromisoformat(raw_start)
            except ValueError:
                raise UpdateFailed(
                    "CNMC autoconsumption requires valid PV power and "
                    "installation date"
                ) from None
            if autoconsumption_start.isoformat() != raw_start:
                raise UpdateFailed(
                    "CNMC autoconsumption requires valid PV power and "
                    "installation date"
                )

        today = datetime.now(self.timezone).date()
        if autoconsumption_start is not None and autoconsumption_start > today:
            raise UpdateFailed("CNMC PV installation date cannot be in the future")
        last_date = today.replace(day=1) - timedelta(days=1)
        readings = list(self.data.consumption)
        if not readings:
            raise UpdateFailed("No electricity history is loaded")
        month_start = min(item.local_date for item in readings).replace(day=1)
        estimates: list[CNMCBillEstimate] = []
        try:
            while month_start <= last_date:
                following_month = (
                    date(month_start.year + 1, 1, 1)
                    if month_start.month == 12
                    else date(month_start.year, month_start.month + 1, 1)
                )
                month_end = min(following_month - timedelta(days=1), last_date)
                period_contract = _cnmc_contract_for_period(
                    contracts, month_start, month_end
                )
                installation_transition = (
                    autoconsumption_start is not None
                    and month_start < autoconsumption_start <= month_end
                )
                period_autoconsumption = (
                    autoconsumption_enabled
                    and autoconsumption_start is not None
                    and month_start >= autoconsumption_start
                )
                try:
                    if period_contract is None or installation_transition:
                        estimate = None
                    else:
                        build_consumption_csv(
                            self.supply.cups,
                            readings,
                            month_start,
                            month_end,
                            self.timezone,
                        )
                    month_readings = [
                        item
                        for item in readings
                        if month_start <= item.local_date <= month_end
                    ]
                    has_complete_autoconsumption = (
                        not period_autoconsumption
                        or not any(
                            item.self_consumption_kwh is None
                            for item in month_readings
                        )
                    )
                    if (
                        period_contract is not None
                        and not installation_transition
                        and has_complete_autoconsumption
                    ):
                        estimate = await self.cnmc_client.async_calculate_bill(
                            self.supply.cups,
                            postal_code,
                            readings,
                            month_start,
                            month_end,
                            (
                                period_contract.contracted_power_kw[0],
                                period_contract.contracted_power_kw[1],
                            ),
                            autoconsumption=period_autoconsumption,
                            autoconsumption_power_kw=(
                                autoconsumption_power
                                if period_autoconsumption
                                else None
                            ),
                        )
                    else:
                        estimate = None
                except CNMCIncompleteConsumption:
                    estimate = None
                else:
                    if estimate is not None:
                        estimates.append(estimate)
                month_start = following_month
        except CNMCError as err:
            raise UpdateFailed("CNMC simulation failed") from err
        if not estimates:
            raise UpdateFailed(
                "CNMC requires a complete measured calendar month and contract"
            )

        estimates.sort(key=lambda item: item.start_date)
        data = replace(
            self.data,
            cnmc_estimate=estimates[-1],
            cnmc_estimates=tuple(estimates),
        )
        stored = self._serialize(data)
        await self._store.async_save(stored)
        self._stored = stored
        self.async_set_updated_data(data)
        self._import_cnmc_statistics(data.cnmc_estimates)

    def _import_cnmc_statistics(self, estimates: tuple[CNMCBillEstimate, ...]) -> None:
        """Import monthly PVPC bill totals as a separate Recorder statistic."""
        if not estimates:
            return
        statistic_id = f"{DOMAIN}:{self.supply_id}_cnmc_pvpc_total"
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{self.config_entry.title} CNMC PVPC monthly total",
            source=DOMAIN,
            statistic_id=statistic_id,
            unit_class=None,
            unit_of_measurement=CURRENCY_EURO,
        )
        now = datetime.now(UTC)
        get_instance(self.hass).async_clear_statistics(
            [statistic_id],
            start_time=_STATISTICS_EARLIEST_TIME,
            end_time=now,
        )
        cumulative = Decimal(0)
        statistics: list[StatisticData] = []
        for estimate in sorted(estimates, key=lambda item: item.end_date):
            cumulative += estimate.total_eur
            statistics.append(
                StatisticData(
                    start=datetime.combine(
                        estimate.end_date,
                        time(hour=23),
                        tzinfo=self.timezone,
                    ).astimezone(UTC),
                    state=float(estimate.total_eur),
                    sum=float(cumulative),
                )
            )
        if statistics:
            async_add_external_statistics(self.hass, metadata, statistics)
